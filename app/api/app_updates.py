"""Public endpoints for the Android app self-update flow (APK sideloaded).

No auth: the app must be able to check for updates before the user logs in.
`apk_url` in the response is a RELATIVE path; the client joins it with its API base URL.
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.config import settings

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/app-updates", tags=["App updates"])

APK_MEDIA_TYPE = "application/vnd.android.package-archive"
_APK_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}\.apk$")


class AndroidLatestRelease(BaseModel):
    version_code: int
    version_name: str
    min_supported_code: int = 0
    file: str
    sha256: str
    size: int
    changelog: str = ""
    released_at: Optional[str] = None
    # Relative path; the client prepends its base URL.
    apk_url: str
    update_available: Optional[bool] = None
    force_update: Optional[bool] = None


def _releases_dir() -> Path:
    if settings.android_releases_dir:
        return Path(settings.android_releases_dir)
    return Path(settings.local_storage_root) / "releases" / "android"


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _load_manifest(path: Path) -> dict[str, Any]:
    """Read and validate latest.json; raise ValueError when malformed."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("manifest is not a JSON object")
    for key in ("version_code", "size"):
        if not _is_int(data.get(key)):
            raise ValueError(f"field {key!r} must be an integer")
    for key in ("version_name", "file", "sha256"):
        if not isinstance(data.get(key), str):
            raise ValueError(f"field {key!r} must be a string")
    if "min_supported_code" in data and not _is_int(data["min_supported_code"]):
        raise ValueError("field 'min_supported_code' must be an integer")
    if "changelog" in data and not isinstance(data["changelog"], str):
        raise ValueError("field 'changelog' must be a string")
    if data.get("released_at") is not None and not isinstance(data["released_at"], str):
        raise ValueError("field 'released_at' must be a string or null")
    if not _APK_NAME_RE.match(data["file"]):
        raise ValueError("field 'file' is not a valid APK file name")
    return data


@router.get("/android/latest", response_model=AndroidLatestRelease)
def get_android_latest(
    response: Response,
    current_version_code: Optional[int] = Query(default=None),
) -> AndroidLatestRelease:
    manifest_path = _releases_dir() / "latest.json"
    if not manifest_path.is_file():
        raise HTTPException(status_code=404, detail="No Android release published")
    try:
        data = _load_manifest(manifest_path)
    except (OSError, ValueError) as exc:  # JSONDecodeError and UnicodeDecodeError are ValueErrors
        logger.error("Malformed Android release manifest %s: %s", manifest_path, exc)
        raise HTTPException(status_code=503, detail="Android release manifest is invalid") from exc

    min_supported = data.get("min_supported_code", 0)
    update_available: Optional[bool] = None
    force_update: Optional[bool] = None
    if current_version_code is not None:
        update_available = data["version_code"] > current_version_code
        force_update = current_version_code < min_supported

    response.headers["Cache-Control"] = "no-cache"
    return AndroidLatestRelease(
        version_code=data["version_code"],
        version_name=data["version_name"],
        min_supported_code=min_supported,
        file=data["file"],
        sha256=data["sha256"],
        size=data["size"],
        changelog=data.get("changelog", ""),
        released_at=data.get("released_at"),
        apk_url=f"/api/app-updates/android/download/{data['file']}",
        update_available=update_available,
        force_update=force_update,
    )


@router.head("/android/download/{filename}", include_in_schema=False)
@router.get("/android/download/{filename}")
def download_android_apk(filename: str) -> FileResponse:
    if not _APK_NAME_RE.match(filename):
        raise HTTPException(status_code=404, detail="Not found")
    base = _releases_dir().resolve()
    target = (base / filename).resolve()
    if not target.is_relative_to(base) or not target.is_file():
        raise HTTPException(status_code=404, detail="Not found")
    return FileResponse(
        target,
        media_type=APK_MEDIA_TYPE,
        filename=filename,
        headers={"Cache-Control": "public, max-age=31536000, immutable"},
    )
