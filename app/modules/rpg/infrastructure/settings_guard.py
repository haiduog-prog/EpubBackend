from __future__ import annotations

import hmac
import os
import re
from urllib.parse import urlsplit

from fastapi import HTTPException, Request

from app.config import settings

LOCAL_DEV_ENVS = {"local", "dev", "development", "test"}
LOCAL_LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
SAFE_FETCH_SITES = {"same-origin", "same-site", "none"}

_IPV4_OR_HOST_RE = re.compile(r"^[a-z0-9.-]+(?::\d{1,5})?$")
_IPV6_HOST_RE = re.compile(r"^\[[0-9a-f:]+\](?::\d{1,5})?$")


def _parse_host_header(raw_host: str | None) -> tuple[str, str] | None:
    """
    Strictly validate and parse HTTP Host header.
    Returns (normalized_netloc, hostname_without_brackets_or_port) or None if invalid.
    Rejects userinfo (@), whitespace, slashes, and malformed ports.
    """
    if not raw_host:
        return None
    cleaned = raw_host.strip().lower()
    if not cleaned:
        return None
    if any(ch in cleaned for ch in ("@", "/", "\\", " ", "\t", "\r", "\n", "?", "#")):
        return None

    if cleaned.startswith("["):
        if not _IPV6_HOST_RE.match(cleaned):
            return None
        bracket_end = cleaned.find("]")
        hostname = cleaned[1:bracket_end]
        port_part = cleaned[bracket_end + 1 :]
        if port_part:
            port = int(port_part[1:])
            if port < 1 or port > 65535:
                return None
        return cleaned, hostname

    if not _IPV4_OR_HOST_RE.match(cleaned):
        return None

    host_part, _, port_str = cleaned.partition(":")
    if not host_part or host_part.startswith(".") or host_part.endswith(".") or ".." in host_part:
        return None
    if port_str:
        port = int(port_str)
        if port < 1 or port > 65535:
            return None
    return cleaned, host_part


def _normalize_netloc_for_origin(scheme: str, netloc: str) -> str:
    lower = netloc.strip().lower()
    if scheme == "http" and lower.endswith(":80"):
        return lower[:-3]
    if scheme == "https" and lower.endswith(":443"):
        return lower[:-4]
    return lower


def _effective_app_env() -> str:
    return os.getenv("APP_ENV", settings.app_env or "development").strip().lower()


def requires_admin_token() -> bool:
    return bool(os.getenv("RPG_SETTINGS_ADMIN_TOKEN", "").strip())


def check_settings_write_access(request: Request, *, require_json_body: bool = False) -> None:
    """
    Defense-in-depth gate for mutating /api/v1/rpg/settings/ai (POST/DELETE):
      1. Kill switch RPG_ALLOW_WEB_API_KEY_CONFIG=false -> 403
      2. POST requires Content-Type: application/json -> 415
      3. Reject cross-site Sec-Fetch-Site -> 403
      4. Strict Host header parsing (missing or spoofed -> 403)
      5. Origin header (if present) must match Host -> 403
      6. If RPG_SETTINGS_ADMIN_TOKEN is set -> require matching X-Admin-Token (hmac.compare_digest) -> 401
      7. Without admin token -> production is 403; dev only allows loopback hosts (localhost, 127.0.0.1, ::1)
    """
    kill_switch = os.getenv("RPG_ALLOW_WEB_API_KEY_CONFIG", "").strip().lower()
    if kill_switch in {"0", "false", "no", "off"}:
        raise HTTPException(
            status_code=403,
            detail="Tính năng đổi API Key qua web đã bị tắt bởi cấu hình server.",
        )

    if require_json_body:
        content_type = (request.headers.get("content-type") or "").split(";", 1)[0].strip().lower()
        if content_type != "application/json":
            raise HTTPException(
                status_code=415,
                detail="Yêu cầu Content-Type: application/json.",
            )

    sec_fetch_site = (request.headers.get("sec-fetch-site") or "").strip().lower()
    if sec_fetch_site and sec_fetch_site not in SAFE_FETCH_SITES:
        raise HTTPException(
            status_code=403,
            detail="Từ chối yêu cầu cross-site tới cấu hình API Key.",
        )

    parsed_host = _parse_host_header(request.headers.get("host"))
    if parsed_host is None:
        raise HTTPException(
            status_code=403,
            detail="Header Host không hợp lệ hoặc bị thiếu.",
        )
    host_netloc, hostname = parsed_host

    origin = (request.headers.get("origin") or "").strip()
    if origin:
        parsed_origin = urlsplit(origin)
        if parsed_origin.scheme not in {"http", "https"} or not parsed_origin.netloc:
            raise HTTPException(status_code=403, detail="Header Origin không hợp lệ.")
        norm_origin = _normalize_netloc_for_origin(parsed_origin.scheme, parsed_origin.netloc)
        norm_host = _normalize_netloc_for_origin(parsed_origin.scheme, host_netloc)
        if norm_origin != norm_host:
            raise HTTPException(
                status_code=403,
                detail="Header Origin không khớp với Host hiện tại.",
            )

    admin_token = os.getenv("RPG_SETTINGS_ADMIN_TOKEN", "").strip()
    if admin_token:
        provided = (request.headers.get("x-admin-token") or "").strip()
        if not provided or not hmac.compare_digest(provided, admin_token):
            raise HTTPException(
                status_code=401,
                detail="Thiếu hoặc sai X-Admin-Token để thay đổi cấu hình AI.",
            )
        return

    # Không có admin token: production bắt buộc 403; dev chỉ nhận loopback
    app_env = _effective_app_env()
    if app_env not in LOCAL_DEV_ENVS:
        raise HTTPException(
            status_code=403,
            detail="Không thể thay đổi API Key qua web ở môi trường production khi chưa cấu hình RPG_SETTINGS_ADMIN_TOKEN.",
        )

    if hostname not in LOCAL_LOOPBACK_HOSTS:
        raise HTTPException(
            status_code=403,
            detail="Khi chưa đặt RPG_SETTINGS_ADMIN_TOKEN, chỉ cho phép thay đổi API Key từ localhost / 127.0.0.1.",
        )
