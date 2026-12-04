"""Public endpoints for the Android app self-update flow (APK sideloaded).

No auth: the app must be able to check for updates before the user logs in.
`apk_url` in the response is a RELATIVE path; the client joins it with its API base URL.
"""
from __future__ import annotations

import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlparse

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel
from starlette.datastructures import UploadFile

from app.auth import LOCAL_DEV_USER_ID, AuthUser, get_current_user, local_auth_enabled
from app.config import settings
from app.modules.app_updates.release_store import (
    APK_FILE_NAME_RE,
    ReleaseError,
    list_releases,
    publish_release,
    read_manifest,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/app-updates", tags=["App updates"])

APK_MEDIA_TYPE = "application/vnd.android.package-archive"


class AndroidLatestRelease(BaseModel):
    version_code: int
    version_name: str
    min_supported_code: int = 0
    file: str
    sha256: str
    size: int
    changelog: str = ""
    released_at: Optional[str] = None
    package: Optional[str] = None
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
    if not APK_FILE_NAME_RE.match(data["file"]):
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
        package=data["package"] if isinstance(data.get("package"), str) else None,
        apk_url=f"/api/app-updates/android/download/{data['file']}",
        update_available=update_available,
        force_update=force_update,
    )


@router.head("/android/download/{filename}", include_in_schema=False)
@router.get("/android/download/{filename}")
def download_android_apk(filename: str) -> FileResponse:
    if not APK_FILE_NAME_RE.match(filename):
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


# --- Admin: web page + upload API ------------------------------------------------

_UPLOAD_CHUNK = 1024 * 1024
_ADMIN_HEADERS = {"Cache-Control": "no-store"}
_ADMIN_PAGE = Path(__file__).resolve().parent.parent / "static" / "android-releases.html"


def _csv_set(raw: Optional[str]) -> set[str]:
    return {e.strip().lower() for e in (raw or "").split(",") if e.strip()}


def _release_admin_emails() -> set[str]:
    return _csv_set(settings.release_admin_emails)


def _release_admin_user_ids() -> set[str]:
    return _csv_set(settings.release_admin_user_ids)


def _admin_email(user: AuthUser) -> str:
    return str(user.claims.get("email") or "").strip().lower()


def _require_release_admin(request: Request) -> AuthUser:
    """Supabase login + allowlist (user ids and/or emails). Must run before the request body is read.

    Synchronous and may block on a JWKS fetch: async handlers must call it via run_in_threadpool.
    """
    authorization = request.headers.get("authorization")
    if not (authorization or "").strip() and local_auth_enabled():
        # Backend-owned local identity: only without any credentials, never from a token's `sub`.
        return AuthUser(user_id=LOCAL_DEV_USER_ID, claims={"sub": LOCAL_DEV_USER_ID})
    try:
        user = get_current_user(authorization=authorization, token=None, access_token=None)
    except HTTPException as exc:
        merged = {**(exc.headers or {}), **_ADMIN_HEADERS}
        raise HTTPException(status_code=exc.status_code, detail=exc.detail, headers=merged) from exc
    allowed_ids = _release_admin_user_ids()
    allowed_emails = _release_admin_emails()
    if not allowed_ids and not allowed_emails:
        raise HTTPException(
            status_code=503,
            detail="Chưa cấu hình RELEASE_ADMIN_USER_IDS hoặc RELEASE_ADMIN_EMAILS: chưa ai được phát hành APK",
            headers=_ADMIN_HEADERS,
        )
    email = _admin_email(user)
    wrong_role = "role" in user.claims and user.claims.get("role") != "authenticated"
    anonymous = user.claims.get("is_anonymous") is True
    id_ok = not allowed_ids or user.user_id.strip().lower() in allowed_ids
    email_ok = not allowed_emails or (bool(email) and email in allowed_emails)
    if anonymous or wrong_role or not id_ok or not email_ok:
        raise HTTPException(
            status_code=403,
            detail=f"Tài khoản {email or '(không có email)'} không có quyền phát hành APK",
            headers=_ADMIN_HEADERS,
        )
    return user


def _optional_int(value: Any, field: str) -> Optional[int]:
    if value is None or isinstance(value, UploadFile):
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"{field} phải là số nguyên", headers=_ADMIN_HEADERS)


def _optional_text(value: Any) -> Optional[str]:
    if value is None or isinstance(value, UploadFile):
        return None
    text = str(value).strip()
    return text or None


@router.get("/admin/me")
def admin_me(request: Request) -> Response:
    user = _require_release_admin(request)
    email = _admin_email(user) or ("local@localhost" if user.user_id == LOCAL_DEV_USER_ID else "")
    return JSONResponse({"email": email, "user_id": user.user_id, "allowed": True}, headers=_ADMIN_HEADERS)


@router.get("/admin/android/releases")
def admin_list_android_releases(request: Request) -> Response:
    _require_release_admin(request)
    directory = _releases_dir()
    return JSONResponse(
        {"latest": read_manifest(directory), "releases": list_releases(directory)},
        headers=_ADMIN_HEADERS,
    )


async def _save_upload(upload: UploadFile, directory: Path, max_bytes: int) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix="upload-", suffix=".tmp", dir=str(directory))
    tmp_path = Path(tmp_name)
    try:
        written = 0
        with os.fdopen(fd, "wb") as out:
            while True:
                chunk = await upload.read(_UPLOAD_CHUNK)
                if not chunk:
                    break
                written += len(chunk)
                if written > max_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"APK vượt quá {settings.android_release_max_mb} MB",
                        headers=_ADMIN_HEADERS,
                    )
                await run_in_threadpool(out.write, chunk)
        return tmp_path
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


@router.post("/admin/android/releases", status_code=201)
async def admin_publish_android_release(request: Request) -> Response:
    admin = await run_in_threadpool(_require_release_admin, request)
    max_bytes = max(int(settings.android_release_max_mb), 1) * 1024 * 1024
    declared = request.headers.get("content-length", "").strip()
    if not declared.isdigit():
        raise HTTPException(
            status_code=411,
            detail="Thiếu header Content-Length: không hỗ trợ tải lên dạng chunked",
            headers=_ADMIN_HEADERS,
        )
    if int(declared) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"APK vượt quá {settings.android_release_max_mb} MB",
            headers=_ADMIN_HEADERS,
        )

    try:
        form = await request.form(max_files=1, max_fields=10)
    except HTTPException:
        raise
    except Exception as exc:  # malformed multipart, too many parts, ...
        raise HTTPException(status_code=400, detail="Dữ liệu form không hợp lệ", headers=_ADMIN_HEADERS) from exc

    tmp_path: Optional[Path] = None
    try:
        upload = form.get("apk")
        if not isinstance(upload, UploadFile):
            raise HTTPException(status_code=400, detail="Thiếu file APK", headers=_ADMIN_HEADERS)
        if not (upload.filename or "").lower().endswith(".apk"):
            raise HTTPException(status_code=400, detail="File phải có đuôi .apk", headers=_ADMIN_HEADERS)
        version_code = _optional_int(form.get("version_code"), "version_code")
        min_supported = _optional_int(form.get("min_supported_code"), "min_supported_code")
        version_name = _optional_text(form.get("version_name"))
        changelog = _optional_text(form.get("changelog")) or ""
        force = str(form.get("force") or "").strip().lower() in {"true", "1", "on"}

        directory = _releases_dir()
        tmp_path = await _save_upload(upload, directory, max_bytes)
        fdroid_info: dict[str, Any] = {}
        fdroid_dir: Optional[Path] = None
        fdroid_skipped: Optional[str] = None
        if settings.fdroid_incoming_dir:
            if settings.android_package_name:
                fdroid_dir = Path(settings.fdroid_incoming_dir)
            else:
                fdroid_skipped = "ANDROID_PACKAGE_NAME chưa đặt"
                logger.warning("Not queuing APK for F-Droid: ANDROID_PACKAGE_NAME is not set")
        try:
            manifest = await run_in_threadpool(
                lambda: publish_release(
                    tmp_path,
                    directory,
                    version_code=version_code,
                    version_name=version_name,
                    min_supported_code=min_supported,
                    changelog=changelog,
                    force=force,
                    expected_package=settings.android_package_name or None,
                    fdroid_incoming_dir=fdroid_dir,
                    fdroid_out=fdroid_info,
                )
            )
        except ReleaseError as exc:
            raise HTTPException(status_code=400, detail=str(exc), headers=_ADMIN_HEADERS) from exc
        logger.info(
            "Published Android release %s (code=%s, size=%s) by %s from %s",
            manifest["version_name"],
            manifest["version_code"],
            manifest["size"],
            _admin_email(admin) or admin.user_id,
            request.client.host if request.client else "unknown",
        )
        payload: dict[str, Any] = {**manifest, "fdroid_queued": bool(fdroid_info.get("queued"))}
        if fdroid_skipped:
            payload["fdroid_skipped"] = fdroid_skipped
        return JSONResponse(
            payload,
            status_code=201,
            headers=_ADMIN_HEADERS,
        )
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
        await form.close()


page_router = APIRouter(tags=["App updates"])

SUPABASE_JS_URL = "https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2.120.0/dist/umd/supabase.js"

def _page_csp() -> str:
    connect = "'self'"
    parsed = urlparse((settings.supabase_url or "").strip())
    if parsed.scheme and parsed.netloc:
        connect += f" {parsed.scheme}://{parsed.netloc}"
    return (
        f"default-src 'self'; script-src 'self' 'unsafe-inline' {SUPABASE_JS_URL}; "
        f"style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src {connect}; "
        "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    )


@page_router.get("/admin/android-releases", include_in_schema=False)
def android_releases_page() -> FileResponse:
    return FileResponse(
        _ADMIN_PAGE,
        media_type="text/html; charset=utf-8",
        headers={
            "Cache-Control": "no-cache",
            "Content-Security-Policy": _page_csp(),
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "no-referrer",
        },
    )
