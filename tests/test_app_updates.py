import hashlib
import importlib.util
import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.app_updates import router
from app.config import settings

FAKE_APK = b"PK\x03\x04" + b"fake-apk-body" * 10
SCRIPT_PATH = Path(__file__).resolve().parent.parent / "scripts" / "publish_android_release.py"


def _load_script():
    spec = importlib.util.spec_from_file_location("publish_android_release", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


publish = _load_script()


@pytest.fixture()
def releases(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "android_releases_dir", str(tmp_path))
    return tmp_path


@pytest.fixture()
def client(releases):
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


def _write_manifest(directory: Path, **overrides):
    manifest = {
        "version_code": 42,
        "version_name": "1.5.0",
        "min_supported_code": 38,
        "file": "app-1.5.0-42.apk",
        "sha256": "ab" * 32,
        "size": len(FAKE_APK),
        "changelog": "Fixes",
        "released_at": "2026-12-04T10:00:00Z",
    }
    manifest.update(overrides)
    (directory / "latest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return manifest


def test_main_app_registers_routes():
    from app.main import app as main_app

    paths = set(main_app.openapi()["paths"])
    assert "/api/app-updates/android/latest" in paths
    assert "/api/app-updates/android/download/{filename}" in paths


def test_latest_404_without_manifest(client):
    r = client.get("/api/app-updates/android/latest")
    assert r.status_code == 404
    assert r.json() == {"detail": "No Android release published"}


def test_latest_returns_manifest_and_relative_url(client, releases):
    _write_manifest(releases)
    r = client.get("/api/app-updates/android/latest")
    assert r.status_code == 200
    body = r.json()
    assert body["version_code"] == 42
    assert body["apk_url"] == "/api/app-updates/android/download/app-1.5.0-42.apk"
    assert body["update_available"] is None
    assert body["force_update"] is None
    assert r.headers["cache-control"] == "no-cache"


def test_latest_defaults_for_optional_fields(client, releases):
    manifest = _write_manifest(releases)
    for key in ("min_supported_code", "changelog", "released_at"):
        manifest.pop(key)
    (releases / "latest.json").write_text(json.dumps(manifest), encoding="utf-8")
    body = client.get("/api/app-updates/android/latest").json()
    assert body["min_supported_code"] == 0
    assert body["changelog"] == ""
    assert body["released_at"] is None


@pytest.mark.parametrize(
    "current,update,force",
    [(41, True, False), (42, False, False), (50, False, False), (30, True, True), (38, True, False), (37, True, True)],
)
def test_update_and_force_flags(client, releases, current, update, force):
    _write_manifest(releases)
    body = client.get("/api/app-updates/android/latest", params={"current_version_code": current}).json()
    assert body["update_available"] is update
    assert body["force_update"] is force


@pytest.mark.parametrize(
    "content",
    ["{not json", "[]", json.dumps({"version_code": "42"}), json.dumps({"version_code": 1, "version_name": "x"})],
)
def test_latest_503_on_malformed_manifest(client, releases, content):
    (releases / "latest.json").write_text(content, encoding="utf-8")
    r = client.get("/api/app-updates/android/latest")
    assert r.status_code == 503


def test_latest_503_on_wrong_types(client, releases):
    _write_manifest(releases, size="big")
    assert client.get("/api/app-updates/android/latest").status_code == 503


def test_download_ok(client, releases):
    (releases / "app-1.5.0-42.apk").write_bytes(FAKE_APK)
    r = client.get("/api/app-updates/android/download/app-1.5.0-42.apk")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/vnd.android.package-archive")
    assert "app-1.5.0-42.apk" in r.headers["content-disposition"]
    assert r.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert r.content == FAKE_APK


def test_download_head(client, releases):
    (releases / "app-1.5.0-42.apk").write_bytes(FAKE_APK)
    r = client.head("/api/app-updates/android/download/app-1.5.0-42.apk")
    assert r.status_code == 200


@pytest.mark.parametrize(
    "name",
    ["..%2Flatest.json", "../latest.json", "..%2F..%2Fsecret.apk", "latest.json", "missing.apk", "%2e%2e%2fx.apk", ".hidden.apk"],
)
def test_download_rejects_bad_names(client, releases, name):
    (releases / "latest.json").write_text("{}", encoding="utf-8")
    r = client.get(f"/api/app-updates/android/download/{name}")
    assert r.status_code == 404


def test_download_rejects_directory_named_apk(client, releases):
    (releases / "dir.apk").mkdir()
    assert client.get("/api/app-updates/android/download/dir.apk").status_code == 404


def test_no_auth_required(releases, monkeypatch):
    monkeypatch.setattr(settings, "auth_required", True, raising=False)
    app = FastAPI()
    app.include_router(router)
    c = TestClient(app)
    assert c.get("/api/app-updates/android/latest").status_code == 404  # not 401/403


# --- publish script ---------------------------------------------------------


@pytest.fixture()
def apk_file(tmp_path):
    p = tmp_path / "src" / "app-release.apk"
    p.parent.mkdir()
    p.write_bytes(FAKE_APK)
    return p


def _publish(apk, out, *extra, code=42, name="1.5.0"):
    return publish.main([str(apk), "--version-code", str(code), "--version-name", name, "--releases-dir", str(out), *extra])


def test_publish_writes_manifest_and_file(apk_file, tmp_path):
    out = tmp_path / "out"
    assert _publish(apk_file, out, "--changelog", "Hello") == 0
    target = out / "app-1.5.0-42.apk"
    assert target.read_bytes() == FAKE_APK
    manifest = json.loads((out / "latest.json").read_text(encoding="utf-8"))
    assert manifest["sha256"] == hashlib.sha256(FAKE_APK).hexdigest()
    assert manifest["size"] == len(FAKE_APK)
    assert manifest["file"] == "app-1.5.0-42.apk"
    assert manifest["changelog"] == "Hello"
    assert manifest["min_supported_code"] == 0
    assert manifest["released_at"].endswith("Z")
    assert not list(out.glob("*.tmp"))


def test_publish_sanitizes_version_name(apk_file, tmp_path):
    out = tmp_path / "out"
    assert _publish(apk_file, out, name="1.5 beta/x") == 0
    manifest = json.loads((out / "latest.json").read_text(encoding="utf-8"))
    assert manifest["version_name"] == "1.5 beta/x"
    assert manifest["file"] == "app-1.5-beta-x-42.apk"


def test_publish_refuses_lower_version_without_force(apk_file, tmp_path, capsys):
    out = tmp_path / "out"
    assert _publish(apk_file, out, code=42) == 0
    assert _publish(apk_file, out, code=41, name="1.4.0") == 1
    assert "--force" in capsys.readouterr().err
    assert json.loads((out / "latest.json").read_text(encoding="utf-8"))["version_code"] == 42
    assert _publish(apk_file, out, "--force", code=41, name="1.4.0") == 0
    assert json.loads((out / "latest.json").read_text(encoding="utf-8"))["version_code"] == 41


def test_publish_carries_over_min_supported(apk_file, tmp_path):
    out = tmp_path / "out"
    assert _publish(apk_file, out, "--min-supported-code", "40", code=42) == 0
    assert _publish(apk_file, out, code=43, name="1.6.0") == 0
    assert json.loads((out / "latest.json").read_text(encoding="utf-8"))["min_supported_code"] == 40
    assert _publish(apk_file, out, "--min-supported-code", "43", code=44, name="1.7.0") == 0
    assert json.loads((out / "latest.json").read_text(encoding="utf-8"))["min_supported_code"] == 43


def test_publish_rejects_min_supported_above_version(apk_file, tmp_path):
    assert _publish(apk_file, tmp_path / "out", "--min-supported-code", "99", code=42) == 1


def test_publish_prunes_old_apks_only(apk_file, tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "notes.txt").write_text("keep me", encoding="utf-8")
    (out / "custom.apk").write_bytes(FAKE_APK)
    for code in (1, 2, 3, 4):
        assert _publish(apk_file, out, "--keep", "2", code=code, name=f"0.{code}") == 0
    apks = sorted(p.name for p in out.glob("app-*.apk"))
    assert apks == ["app-0.3-3.apk", "app-0.4-4.apk"]
    assert (out / "notes.txt").exists()
    assert (out / "custom.apk").exists()


def test_publish_rejects_non_zip(tmp_path):
    bad = tmp_path / "bad.apk"
    bad.write_bytes(b"not a zip")
    out = tmp_path / "out"
    assert _publish(bad, out) == 1
    assert not (out / "latest.json").exists()


def test_publish_rejects_wrong_extension_and_missing(tmp_path):
    other = tmp_path / "x.zip"
    other.write_bytes(FAKE_APK)
    assert _publish(other, tmp_path / "out") == 1
    assert _publish(tmp_path / "nope.apk", tmp_path / "out") == 1
