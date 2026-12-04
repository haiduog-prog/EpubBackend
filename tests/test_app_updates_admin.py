import io
import json
import os
import struct
import time
import zipfile
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.app_updates import page_router, router
from app.config import settings
from app.modules.app_updates.apk_manifest import ApkInfo, read_apk_version
from app.modules.app_updates.release_store import ReleaseError, list_releases, publish_release

TOKEN = "t" * 32
HEADERS = {"X-Admin-Token": TOKEN}
URL = "/api/app-updates/admin/android/releases"


# --- tiny AXML encoder -------------------------------------------------------


def _pool(strings, utf8):
    blobs = []
    for s in strings:
        if utf8:
            raw = s.encode("utf-8")
            blobs.append(bytes([len(s), len(raw)]) + raw + b"\x00")
        else:
            blobs.append(struct.pack("<H", len(s)) + s.encode("utf-16-le") + b"\x00\x00")
    offsets, data = [], b""
    for b in blobs:
        offsets.append(len(data))
        data += b
    while len(data) % 4:
        data += b"\x00"
    header_size = 28
    strings_start = header_size + 4 * len(strings)
    size = strings_start + len(data)
    head = struct.pack("<HHIIIIII", 1, header_size, size, len(strings), 0, 0x100 if utf8 else 0, strings_start, 0)
    return head + struct.pack(f"<{len(strings)}I", *offsets) + data


def build_axml(version_code, version_name, utf8, package=None, name_as_ref=False):
    strings = ["versionCode", "versionName", "manifest", version_name, "package", package or ""]
    attrs = struct.pack("<iiiHBBI", -1, 0, -1, 8, 0, 0x10, version_code)
    if name_as_ref:
        attrs += struct.pack("<iiiHBBI", -1, 1, -1, 8, 0, 0x01, 0x7F010001)
    else:
        attrs += struct.pack("<iiiHBBI", -1, 1, 3, 8, 0, 0x03, 3)
    count = 2
    if package:
        attrs += struct.pack("<iiiHBBI", -1, 4, 5, 8, 0, 0x03, 5)
        count = 3
    ext = struct.pack("<iiHHHHHH", -1, 2, 20, 20, count, 0, 0, 0)
    start = struct.pack("<HHIIi", 0x0102, 16, 16 + len(ext) + len(attrs), 1, -1) + ext + attrs
    body = _pool(strings, utf8) + start
    return struct.pack("<HHI", 3, 8, 8 + len(body)) + body


def build_malicious_axml(n_offsets=200_000):
    """Many offsets all pointing at one string whose declared length is huge."""
    header_size = 28
    strings_start = header_size + 4 * n_offsets
    data = struct.pack("<HH", 0x8000 | 0x7FFF, 0xFFFF) + b"\x00" * 8
    size = strings_start + len(data)
    pool = struct.pack("<HHIIIIII", 1, header_size, size, n_offsets, 0, 0, strings_start, 0)
    pool += struct.pack(f"<{n_offsets}I", *([0] * n_offsets)) + data
    ext = struct.pack("<iiHHHHHH", -1, 0, 20, 20, 0, 0, 0, 0)
    start = struct.pack("<HHIIi", 0x0102, 16, 16 + len(ext), 1, -1) + ext
    body = pool + start
    return struct.pack("<HHI", 3, 8, 8 + len(body)) + body


def make_apk(path: Path, code=None, name="1.0", utf8=True, manifest=None, package=None, name_as_ref=False):
    with zipfile.ZipFile(path, "w") as zf:
        if manifest is not None:
            zf.writestr("AndroidManifest.xml", manifest)
        elif code is not None:
            zf.writestr("AndroidManifest.xml", build_axml(code, name, utf8, package, name_as_ref))
        else:
            zf.writestr("classes.dex", b"x")
    return path


def apk_bytes(tmp_path, **kw):
    p = make_apk(tmp_path / "gen.apk", **kw)
    return p.read_bytes()


# --- read_apk_version ----------------------------------------------------------


@pytest.mark.parametrize("utf8", [True, False])
def test_read_apk_version(tmp_path, utf8):
    apk = make_apk(tmp_path / "a.apk", code=77, name="2.3.4-beta", utf8=utf8)
    assert read_apk_version(apk) == ApkInfo(None, 77, "2.3.4-beta")


def test_read_apk_version_garbage(tmp_path):
    assert read_apk_version(tmp_path / "missing.apk") is None
    bad = tmp_path / "bad.apk"
    bad.write_bytes(b"not a zip")
    assert read_apk_version(bad) is None
    assert read_apk_version(make_apk(tmp_path / "n.apk")) is None
    assert read_apk_version(make_apk(tmp_path / "g.apk", manifest=b"garbage-bytes")) is None
    truncated = build_axml(5, "1", True)[:60]
    assert read_apk_version(make_apk(tmp_path / "t.apk", manifest=truncated)) is None


# --- publish_release -------------------------------------------------------------


def test_publish_uses_parsed_version(tmp_path):
    apk = make_apk(tmp_path / "a.apk", code=9, name="0.9")
    m = publish_release(apk, tmp_path / "out")
    assert (m["version_code"], m["version_name"], m["file"]) == (9, "0.9", "app-0.9-9.apk")


def test_publish_rejects_mismatch(tmp_path):
    apk = make_apk(tmp_path / "a.apk", code=9, name="0.9")
    with pytest.raises(ReleaseError, match="APK có versionCode 9 nhưng bạn nhập 10"):
        publish_release(apk, tmp_path / "out", version_code=10)
    with pytest.raises(ReleaseError):
        publish_release(apk, tmp_path / "out", version_name="other")


def test_publish_requires_version_when_unparseable(tmp_path):
    apk = make_apk(tmp_path / "a.apk")
    with pytest.raises(ReleaseError, match="hãy nhập version_code"):
        publish_release(apk, tmp_path / "out")
    assert publish_release(apk, tmp_path / "out", version_code=3, version_name="3")["version_code"] == 3


def test_list_releases_marks_latest(tmp_path):
    out = tmp_path / "out"
    for code in (1, 2):
        publish_release(make_apk(tmp_path / "a.apk", code=code, name=f"0.{code}"), out)
    items = list_releases(out)
    assert [i["version_code"] for i in items] == [2, 1]
    assert [i["is_latest"] for i in items] == [True, False]


# --- admin API --------------------------------------------------------------------


@pytest.fixture()
def releases(tmp_path, monkeypatch):
    d = tmp_path / "rel"
    monkeypatch.setattr(settings, "android_releases_dir", str(d))
    monkeypatch.setattr(settings, "app_release_admin_token", TOKEN)
    monkeypatch.setattr(settings, "android_release_max_mb", 50)
    return d


@pytest.fixture()
def client(releases):
    app = FastAPI()
    app.include_router(router)
    app.include_router(page_router)
    return TestClient(app)


def _upload(client, data, name="app.apk", headers=HEADERS, **fields):
    return client.post(URL, headers=headers, files={"apk": (name, io.BytesIO(data), "application/octet-stream")}, data=fields)


@pytest.mark.parametrize("token", ["", "short-token"])
def test_admin_disabled(client, monkeypatch, token):
    monkeypatch.setattr(settings, "app_release_admin_token", token)
    r = client.get(URL, headers={"X-Admin-Token": token})
    assert r.status_code == 503
    assert r.json()["detail"] == "Trang quản trị đang tắt: đặt APP_RELEASE_ADMIN_TOKEN (tối thiểu 24 ký tự)"


def test_admin_requires_token(client, tmp_path):
    assert client.get(URL).status_code == 401
    assert client.get(URL, headers={"X-Admin-Token": "x" * 32}).status_code == 401
    assert _upload(client, apk_bytes(tmp_path, code=1), headers={}).status_code == 401
    assert client.get(URL, headers=HEADERS).headers["cache-control"] == "no-store"


def test_upload_happy_path(client, releases, tmp_path):
    r = _upload(client, apk_bytes(tmp_path, code=12, name="1.2"), changelog="Hi")
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["version_code"] == 12 and body["changelog"] == "Hi"
    assert (releases / "app-1.2-12.apk").is_file()
    assert not list(releases.glob("*.tmp"))
    latest = client.get("/api/app-updates/android/latest").json()
    assert latest["version_code"] == 12
    listing = client.get(URL, headers=HEADERS).json()
    assert listing["latest"]["version_code"] == 12
    assert [i["file"] for i in listing["releases"]] == ["app-1.2-12.apk"]


def test_upload_non_zip(client, releases):
    r = _upload(client, b"definitely not an apk", version_code="1", version_name="1")
    assert r.status_code == 400
    assert not list(releases.glob("*.tmp"))


def test_upload_missing_file_and_bad_ext(client, tmp_path):
    assert client.post(URL, headers=HEADERS, data={"version_code": "1"}).status_code in (400, 422)
    assert _upload(client, apk_bytes(tmp_path, code=1), name="x.zip").status_code == 400


def test_upload_version_mismatch(client, tmp_path):
    r = _upload(client, apk_bytes(tmp_path, code=5, name="5"), version_code="6")
    assert r.status_code == 400
    assert "versionCode 5" in r.json()["detail"]


def test_upload_lower_version_needs_force(client, tmp_path):
    assert _upload(client, apk_bytes(tmp_path, code=10, name="10")).status_code == 201
    low = apk_bytes(tmp_path, code=9, name="9")
    assert _upload(client, low).status_code == 400
    r = _upload(client, low, force="true")
    assert r.status_code == 201
    assert client.get("/api/app-updates/android/latest").json()["version_code"] == 9


def test_upload_too_large(client, releases, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "android_release_max_mb", 1)
    big = b"PK\x03\x04" + b"\0" * (2 * 1024 * 1024)
    r = _upload(client, big, version_code="1", version_name="1")
    assert r.status_code == 413
    assert not list(releases.glob("*.tmp"))
    assert not list(releases.glob("*.apk"))


def test_page_served(client):
    r = client.get("/admin/android-releases")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    assert "X-Admin-Token" in r.text


def test_main_app_registers_admin_routes():
    from app.main import app as main_app

    paths = set(main_app.openapi()["paths"])
    assert "/api/app-updates/admin/android/releases" in paths


# --- hardening -----------------------------------------------------------------


def test_read_package_and_name_reference(tmp_path):
    apk = make_apk(tmp_path / "a.apk", code=5, name="x", package="com.example.app")
    assert read_apk_version(apk) == ApkInfo("com.example.app", 5, "x")
    ref = make_apk(tmp_path / "r.apk", code=6, name="x", package="com.example.app", name_as_ref=True)
    assert read_apk_version(ref) == ApkInfo("com.example.app", 6, None)


def test_malicious_axml_is_fast_and_safe(tmp_path):
    apk = make_apk(tmp_path / "m.apk", manifest=build_malicious_axml())
    started = time.monotonic()
    assert read_apk_version(apk) is None
    assert time.monotonic() - started < 1.0


def test_publish_fills_missing_from_caller_when_name_is_reference(tmp_path):
    apk = make_apk(tmp_path / "a.apk", code=8, name="x", name_as_ref=True)
    with pytest.raises(ReleaseError, match="hãy nhập version_code"):
        publish_release(apk, tmp_path / "out")
    m = publish_release(apk, tmp_path / "out", version_name="8.0")
    assert (m["version_code"], m["version_name"]) == (8, "8.0")


def test_expected_package(tmp_path):
    apk = make_apk(tmp_path / "a.apk", code=2, name="2", package="com.example.app")
    with pytest.raises(ReleaseError, match="package"):
        publish_release(apk, tmp_path / "out", expected_package="com.other")
    m = publish_release(apk, tmp_path / "out", expected_package="com.example.app")
    assert m["package"] == "com.example.app"
    nopkg = make_apk(tmp_path / "b.apk", code=3, name="3")
    with pytest.raises(ReleaseError, match="package"):
        publish_release(nopkg, tmp_path / "out", expected_package="com.example.app")


def test_publish_rejects_huge_codes_and_long_name(tmp_path):
    apk = make_apk(tmp_path / "a.apk")
    with pytest.raises(ReleaseError):
        publish_release(apk, tmp_path / "out", version_code=2_100_000_001, version_name="1")
    with pytest.raises(ReleaseError):
        publish_release(apk, tmp_path / "out", version_code=5, version_name="1", min_supported_code=2_100_000_001)
    with pytest.raises(ReleaseError):
        publish_release(apk, tmp_path / "out", version_code=5, version_name="v" * 101)


def test_long_version_name_end_to_end(client, releases, tmp_path):
    long_name = "v" + "1.2.3-" * 15  # 91 chars
    r = _upload(client, apk_bytes(tmp_path, code=7, name=long_name))
    assert r.status_code == 201, r.text
    assert r.json()["version_name"] == long_name
    assert len(r.json()["file"]) <= 64 + 20
    latest = client.get("/api/app-updates/android/latest")
    assert latest.status_code == 200
    dl = client.get(latest.json()["apk_url"])
    assert dl.status_code == 200


def test_upload_huge_version_code_is_400(client, tmp_path):
    r = _upload(client, apk_bytes(tmp_path), version_code="2100000001", version_name="1")
    assert r.status_code == 400


def test_upload_without_content_length_is_411(client, tmp_path):
    def gen():
        yield b"--xx\r\n"

    r = client.post(
        URL,
        headers={**HEADERS, "content-type": "multipart/form-data; boundary=xx"},
        content=gen(),
    )
    assert r.status_code == 411


def test_force_republish_same_code_different_bytes(client, tmp_path):
    first = apk_bytes(tmp_path, code=4, name="4")
    assert _upload(client, first).status_code == 201
    other = first + b"extra-bytes"  # still a valid zip prefix; parser reads the same manifest
    other_path = tmp_path / "other.apk"
    make_apk(other_path, code=4, name="4")
    with zipfile.ZipFile(other_path, "a") as zf:
        zf.writestr("extra.bin", b"different")
    r = _upload(client, other_path.read_bytes(), force="true")
    assert r.status_code == 400
    assert "versionCode" in r.json()["detail"]
    assert _upload(client, first, force="true").status_code == 201


def test_stale_temp_files_cleaned(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    old_upload = out / "upload-abc.tmp"
    old_apk_tmp = out / "app-1-1.apk.xyz.tmp"
    fresh = out / "upload-fresh.tmp"
    unrelated = out / "notes.txt"
    unrelated_old_tmp = out / "other.tmp"
    for f in (old_upload, old_apk_tmp, fresh, unrelated, unrelated_old_tmp):
        f.write_bytes(b"x")
    past = time.time() - 2 * 3600
    for f in (old_upload, old_apk_tmp, unrelated, unrelated_old_tmp):
        os.utime(f, (past, past))
    publish_release(make_apk(tmp_path / "a.apk", code=1, name="1"), out)
    assert not old_upload.exists() and not old_apk_tmp.exists()
    assert fresh.exists() and unrelated.exists() and unrelated_old_tmp.exists()


def test_cli_reads_version_from_apk(tmp_path, capsys):
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "publish_cli", Path(__file__).resolve().parent.parent / "scripts" / "publish_android_release.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    apk = make_apk(tmp_path / "a.apk", code=21, name="2.1", package="com.example.app")
    out = tmp_path / "out"
    assert mod.main([str(apk), "--releases-dir", str(out), "--package", "com.example.app"]) == 0
    assert json.loads((out / "latest.json").read_text(encoding="utf-8"))["version_code"] == 21
    assert mod.main([str(apk), "--releases-dir", str(out), "--package", "com.other", "--force"]) == 1


def test_page_has_security_headers(client):
    r = client.get("/admin/android-releases")
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["referrer-policy"] == "no-referrer"
