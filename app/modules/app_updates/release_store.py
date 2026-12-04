"""Android release storage: publish, read and list APK releases (stdlib only).

Shared by the web admin API and `scripts/publish_android_release.py`.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import tempfile
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Optional

try:  # POSIX only; Windows dev falls back to the in-process lock
    import fcntl
except ImportError:  # pragma: no cover - platform dependent
    fcntl = None  # type: ignore[assignment]

from app.modules.app_updates.apk_manifest import read_apk_version

logger = logging.getLogger(__name__)

APK_FILE_RE = re.compile(r"^app-(?P<name>[A-Za-z0-9._-]+)-(?P<code>\d+)\.apk$")
# Download-name rule shared with the public API (app/api/app_updates.py).
APK_FILE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}\.apk$")
MANIFEST_NAME = "latest.json"
LOCK_NAME = ".publish.lock"

MAX_VERSION_CODE = 2_100_000_000  # Android's versionCode ceiling
MAX_VERSION_NAME_LEN = 100
MAX_SAFE_NAME_LEN = 64
STALE_TEMP_SECONDS = 3600

_PUBLISH_LOCK = threading.Lock()
_TEMP_PATTERNS = ("upload-*.tmp", "*.apk.*.tmp", "latest.json.*.tmp")


@contextmanager
def _publish_lock(releases_dir: Path) -> Iterator[None]:
    """Cross-process lock (flock) plus the in-process lock; covers a whole publish."""
    with _PUBLISH_LOCK:
        if fcntl is None:
            yield
            return
        with open(releases_dir / LOCK_NAME, "a+b") as lock_fh:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)


def _cleanup_stale_temp(releases_dir: Path) -> None:
    cutoff = time.time() - STALE_TEMP_SECONDS
    for pattern in _TEMP_PATTERNS:
        for entry in releases_dir.glob(pattern):
            try:
                if entry.is_file() and entry.stat().st_mtime < cutoff:
                    entry.unlink()
            except OSError:
                continue


def _queue_for_fdroid(apk: Path, incoming_dir: Path, package: Optional[str], version_code: int) -> str:
    """Copy the APK into the F-Droid incoming dir atomically; return the final file name."""
    base = re.sub(r"[^A-Za-z0-9._-]", "-", package or "app")[:MAX_SAFE_NAME_LEN].strip("-.") or "app"
    final_name = f"{base}_{version_code}.apk"
    fd, tmp_name = tempfile.mkstemp(prefix=final_name + ".", suffix=".tmp", dir=str(incoming_dir))
    os.close(fd)
    try:
        shutil.copyfile(apk, tmp_name)
        os.replace(tmp_name, incoming_dir / final_name)
    except BaseException:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise
    return final_name


class ReleaseError(ValueError):
    """Validation failure while publishing a release."""


def _atomic_write_bytes(dest: Path, data: bytes) -> None:
    fd, tmp = tempfile.mkstemp(prefix=dest.name + ".", suffix=".tmp", dir=str(dest.parent))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp, dest)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def read_manifest(releases_dir: Path) -> Optional[dict[str, Any]]:
    manifest_path = Path(releases_dir) / MANIFEST_NAME
    if not manifest_path.is_file():
        return None
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _prune(releases_dir: Path, keep: int, current_name: str) -> list[str]:
    found: list[tuple[int, str]] = []
    for entry in releases_dir.iterdir():
        match = APK_FILE_RE.match(entry.name)
        if match and entry.is_file():
            found.append((int(match.group("code")), entry.name))
    found.sort(reverse=True)
    removed: list[str] = []
    for _code, name in found[max(keep, 1):]:
        if name == current_name:
            continue
        (releases_dir / name).unlink()
        removed.append(name)
    return removed


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def list_releases(releases_dir: Path) -> list[dict[str, Any]]:
    """APK files named app-<name>-<code>.apk, newest version_code first."""
    releases_dir = Path(releases_dir)
    if not releases_dir.is_dir():
        return []
    manifest = read_manifest(releases_dir) or {}
    latest_file = manifest.get("file")
    items: list[dict[str, Any]] = []
    for entry in releases_dir.iterdir():
        match = APK_FILE_RE.match(entry.name)
        if not match or not entry.is_file():
            continue
        try:
            stat = entry.stat()
        except OSError:
            continue
        version_name = match.group("name")
        if entry.name == latest_file and isinstance(manifest.get("version_name"), str):
            version_name = manifest["version_name"]
        items.append(
            {
                "file": entry.name,
                "version_code": int(match.group("code")),
                "version_name": version_name,
                "size": stat.st_size,
                "modified_at": datetime.fromtimestamp(stat.st_mtime, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "is_latest": entry.name == latest_file,
            }
        )
    items.sort(key=lambda item: (item["version_code"], item["file"]), reverse=True)
    return items


def publish_release(
    apk_path: Path,
    releases_dir: Path,
    *,
    version_code: Optional[int] = None,
    version_name: Optional[str] = None,
    min_supported_code: Optional[int] = None,
    changelog: str = "",
    keep: int = 3,
    force: bool = False,
    pruned_out: Optional[list[str]] = None,
    expected_package: Optional[str] = None,
    fdroid_incoming_dir: Optional[Path] = None,
    fdroid_out: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """Publish an APK. When `fdroid_incoming_dir` is an existing directory the APK is also
    queued there for the F-Droid repo; a failure only logs and sets fdroid_out["error"].
    `fdroid_out` (if given) receives {"queued": bool, "file": str, "error": str}."""
    apk = Path(apk_path)
    releases_dir = Path(releases_dir)
    if not apk.is_file():
        raise ReleaseError(f"Không tìm thấy file APK: {apk}")
    with apk.open("rb") as fh:
        if fh.read(4) != b"PK\x03\x04":
            raise ReleaseError("File không phải APK hợp lệ (thiếu chữ ký ZIP)")
    if keep < 1:
        raise ReleaseError("keep phải từ 1 trở lên")

    parsed = read_apk_version(apk)
    apk_package = parsed.package if parsed else None
    if expected_package:
        if apk_package is None:
            raise ReleaseError(
                f"Không đọc được package từ APK để so với {expected_package!r}"
            )
        if apk_package != expected_package:
            raise ReleaseError(
                f"APK có package {apk_package!r} nhưng hệ thống chỉ nhận {expected_package!r}"
            )
    if parsed is not None:
        if parsed.version_code is not None:
            if version_code is not None and version_code != parsed.version_code:
                raise ReleaseError(
                    f"APK có versionCode {parsed.version_code} nhưng bạn nhập {version_code}"
                )
            if version_code is None:
                version_code = parsed.version_code
        if parsed.version_name is not None:
            if version_name is not None and version_name != parsed.version_name:
                raise ReleaseError(
                    f"APK có versionName {parsed.version_name!r} nhưng bạn nhập {version_name!r}"
                )
            if version_name is None:
                version_name = parsed.version_name
    if version_code is None or version_name is None:
        raise ReleaseError(
            "Không đọc được version từ APK: hãy nhập version_code và version_name"
        )
    if version_code <= 0:
        raise ReleaseError("version_code phải là số nguyên dương")
    if version_code > MAX_VERSION_CODE:
        raise ReleaseError(f"version_code không được vượt quá {MAX_VERSION_CODE}")
    if min_supported_code is not None and min_supported_code > MAX_VERSION_CODE:
        raise ReleaseError(f"min_supported_code không được vượt quá {MAX_VERSION_CODE}")
    if len(version_name) > MAX_VERSION_NAME_LEN:
        raise ReleaseError(f"version_name dài quá {MAX_VERSION_NAME_LEN} ký tự")

    safe_name = re.sub(r"[^A-Za-z0-9._-]", "-", version_name)[:MAX_SAFE_NAME_LEN].strip("-.")
    if not safe_name:
        raise ReleaseError("version_name không có ký tự dùng được")
    target_name = f"app-{safe_name}-{version_code}.apk"
    if not APK_FILE_NAME_RE.match(target_name):
        raise ReleaseError("Không tạo được tên file APK hợp lệ từ version_name")

    new_sha = _sha256_of(apk)

    releases_dir.mkdir(parents=True, exist_ok=True)
    with _publish_lock(releases_dir):
        _cleanup_stale_temp(releases_dir)

        previous = read_manifest(releases_dir)
        prev_code = previous.get("version_code") if previous else None
        if _is_int(prev_code) and version_code <= prev_code and not force:
            raise ReleaseError(
                f"versionCode {version_code} không lớn hơn bản đang phát hành ({prev_code}). Muốn hạ version thì dùng --force (trên web: tick ô rollback)."
            )

        if min_supported_code is None:
            prev_min = previous.get("min_supported_code") if previous else None
            min_supported_code = prev_min if _is_int(prev_min) else 0
        if min_supported_code < 0 or min_supported_code > version_code:
            raise ReleaseError("min_supported_code phải nằm trong khoảng 0 đến version_code")

        target = releases_dir / target_name
        if target.exists():
            if _sha256_of(target) != new_sha:
                raise ReleaseError(
                    f"{target_name} đã tồn tại với nội dung khác. Hãy tăng versionCode thay vì ghi đè."
                )
        else:
            fd, tmp_name = tempfile.mkstemp(prefix=target_name + ".", suffix=".tmp", dir=str(releases_dir))
            os.close(fd)
            try:
                shutil.copyfile(apk, tmp_name)
                os.replace(tmp_name, target)
            except BaseException:
                if os.path.exists(tmp_name):
                    os.unlink(tmp_name)
                raise

        manifest = {
            "version_code": version_code,
            "version_name": version_name,
            "min_supported_code": min_supported_code,
            "file": target_name,
            "sha256": new_sha,
            "size": target.stat().st_size,
            "changelog": changelog,
            "released_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        if apk_package:
            manifest["package"] = apk_package
        _atomic_write_bytes(
            releases_dir / MANIFEST_NAME,
            (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
        )
        removed = _prune(releases_dir, keep, target_name)
        if pruned_out is not None:
            pruned_out.extend(removed)
        if fdroid_incoming_dir is not None and Path(fdroid_incoming_dir).is_dir():
            try:
                queued_name = _queue_for_fdroid(target, Path(fdroid_incoming_dir), apk_package, version_code)
                if fdroid_out is not None:
                    fdroid_out.update(queued=True, file=queued_name)
            except Exception as exc:  # never fail the main publish
                logger.warning("Could not queue APK for F-Droid: %s", exc)
                if fdroid_out is not None:
                    fdroid_out.update(queued=False, error=str(exc))
    return manifest
