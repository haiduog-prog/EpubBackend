from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from app.auth import AuthUser, get_current_user
from app.modules.rpg.application.service import (
    InvalidChoiceError,
    QuotaExceededError,
    SessionClosedError,
    SessionNotFoundError,
    TemplateNotFoundError,
    rpg_service,
)
from app.modules.rpg.infrastructure.ai_config import (
    DEFAULT_DEEPSEEK_MODEL,
    DEFAULT_RPG_MODEL,
    PROVIDERS,
    clear_stored_ai_key,
    get_active_provider,
    get_effective_ai_config,
    provider_has_key,
    save_stored_ai_settings,
    set_active_provider,
)
from app.modules.rpg.infrastructure.deepseek_engine import (
    _redact,
    discover_deepseek_models,
    format_deepseek_user_error,
    ping_deepseek_model,
)
from app.modules.rpg.infrastructure.gemini_engine import (
    AiNotConfiguredError,
    AiProviderError,
    discover_available_models,
    format_gemini_user_error,
    ping_model_fast,
)
from app.modules.rpg.infrastructure.repository import TurnConflictError
from app.modules.rpg.infrastructure.settings_guard import (
    check_settings_write_access,
    requires_admin_token,
)
from app.modules.rpg.schemas import (
    AiSettingsRequest,
    StartCustomRequest,
    StartTemplateRequest,
    TurnActionRequest,
    UpdateStyleRequest,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/rpg", tags=["RPG Fiction"])


_PROVIDER_TABLE: dict[str, dict[str, Any]] = {
    "gemini": {
        "label": "Gemini",
        "discover": discover_available_models,
        "ping": ping_model_fast,
        "format_error": format_gemini_user_error,
        "default_model": DEFAULT_RPG_MODEL,
        "auto_switch_presets": None,  # any discovered model may be tried
    },
    "deepseek": {
        "label": "DeepSeek",
        "discover": discover_deepseek_models,
        "ping": ping_deepseek_model,
        "format_error": format_deepseek_user_error,
        "default_model": DEFAULT_DEEPSEEK_MODEL,
        # Only these known-good ids may be auto-selected when the chosen model fails.
        "auto_switch_presets": (DEFAULT_DEEPSEEK_MODEL, "deepseek-v4-pro"),
    },
}

_NO_KEY_ERROR = "Nhà cung cấp này chưa có API Key."


def _err_text(exc: BaseException) -> str:
    """Class name + message so timeouts with an empty message are still classified."""
    return f"{type(exc).__name__}: {exc}"


def _public_ai_settings() -> dict[str, Any]:
    cfg = get_effective_ai_config()
    providers: dict[str, Any] = {}
    active = get_active_provider()
    for name in PROVIDERS:
        pcfg = get_effective_ai_config(name)
        providers[name] = {
            "hasApiKey": pcfg.has_api_key,
            "maskedKey": pcfg.masked_key,
            "model": pcfg.model,
            "source": pcfg.source,
            "isActive": name == active,
        }
    return {
        "aiMode": cfg.ai_mode,
        "provider": cfg.provider,
        "providers": providers,
        "hasApiKey": cfg.has_api_key,
        "maskedKey": cfg.masked_key,
        "model": cfg.model,
        "source": cfg.source,
        "requiresAdminToken": requires_admin_token(),
    }


@router.get("/stories")
def list_rpg_stories(
    genre: str | None = Query(default=None),
    q: str | None = Query(default=None),
    sort: str = Query(default="popular"),
) -> dict[str, Any]:
    sort_clean = "newest" if sort == "newest" else "popular"
    stories = rpg_service.list_templates(genre=genre, q=q, sort=sort_clean)
    return {
        "stories": [s.model_dump() for s in stories],
        "aiMode": get_effective_ai_config().ai_mode,
    }


@router.get("/sessions")
def list_rpg_sessions(current_user: AuthUser = Depends(get_current_user)) -> dict[str, Any]:
    sessions = rpg_service.list_sessions(current_user.user_id)
    return {
        "sessions": [s.model_dump() for s in sessions],
        "aiMode": get_effective_ai_config().ai_mode,
    }


@router.post("/sessions", status_code=201)
async def create_rpg_session(
    request: Request, current_user: AuthUser = Depends(get_current_user)
) -> Any:
    try:
        raw_body = await request.json()
    except Exception:
        return JSONResponse(status_code=400, content={"error": "Body JSON không hợp lệ."})

    if not isinstance(raw_body, dict):
        return JSONResponse(status_code=400, content={"error": "Body JSON phải là object."})

    try:
        if raw_body.get("mode") == "custom":
            req = StartCustomRequest(**raw_body)
            session, first_turn = await rpg_service.start_custom_story(current_user.user_id, req)
        else:
            req_tpl = StartTemplateRequest(**raw_body)
            session, first_turn = await rpg_service.start_from_template(current_user.user_id, req_tpl)
    except ValidationError as exc:
        msg = exc.errors()[0].get("msg", "Dữ liệu khởi tạo chưa hợp lệ.") if exc.errors() else "Dữ liệu không hợp lệ."
        return JSONResponse(status_code=400, content={"error": msg})
    except QuotaExceededError as exc:
        return JSONResponse(status_code=429, content={"error": str(exc)})
    except TemplateNotFoundError as exc:
        return JSONResponse(status_code=404, content={"error": str(exc)})
    except AiNotConfiguredError as exc:
        return JSONResponse(status_code=400, content={"error": str(exc), "code": exc.code})
    except AiProviderError as exc:
        return JSONResponse(status_code=502, content={"error": str(exc)})
    except Exception as exc:
        logger.exception("Unexpected error in POST /api/v1/rpg/sessions: %s", exc)
        return JSONResponse(status_code=500, content={"error": "Không thể khởi tạo phiên nhập vai lúc này."})

    return JSONResponse(
        status_code=201,
        content={
            "session": session.model_dump(),
            "firstTurn": first_turn.model_dump(),
            "aiMode": get_effective_ai_config().ai_mode,
        },
    )


@router.get("/sessions/{session_id}")
def get_rpg_session(
    session_id: str, current_user: AuthUser = Depends(get_current_user)
) -> Any:
    try:
        session, turns = rpg_service.get_session_detail(session_id, current_user.user_id)
    except SessionNotFoundError as exc:
        return JSONResponse(status_code=404, content={"error": str(exc)})
    return {
        "session": session.model_dump(),
        "turns": [t.model_dump() for t in turns],
        "aiMode": get_effective_ai_config().ai_mode,
    }


@router.delete("/sessions/{session_id}")
def delete_rpg_session(
    session_id: str, current_user: AuthUser = Depends(get_current_user)
) -> Any:
    deleted = rpg_service.delete_session(session_id, current_user.user_id)
    if not deleted:
        return JSONResponse(status_code=404, content={"error": "Không tìm thấy phiên truyện để xóa."})
    return {"deleted": True}


@router.post("/sessions/{session_id}/turn")
async def play_rpg_turn(
    session_id: str,
    body: TurnActionRequest,
    current_user: AuthUser = Depends(get_current_user),
) -> Any:
    try:
        return await rpg_service.play_turn(session_id, current_user.user_id, body)
    except SessionNotFoundError as exc:
        return JSONResponse(status_code=404, content={"error": str(exc)})
    except (SessionClosedError, TurnConflictError) as exc:
        return JSONResponse(status_code=409, content={"error": str(exc)})
    except QuotaExceededError as exc:
        return JSONResponse(status_code=429, content={"error": str(exc)})
    except InvalidChoiceError as exc:
        return JSONResponse(status_code=400, content={"error": str(exc)})
    except AiNotConfiguredError as exc:
        return JSONResponse(status_code=400, content={"error": str(exc), "code": exc.code})
    except AiProviderError as exc:
        return JSONResponse(status_code=502, content={"error": str(exc)})
    except Exception as exc:
        logger.exception("Unexpected error in POST /api/v1/rpg/sessions/%s/turn: %s", session_id, exc)
        return JSONResponse(
            status_code=502,
            content={"error": "AI gặp sự cố khi viết tiếp lượt này. Vui lòng thử lại sau."},
        )


@router.patch("/sessions/{session_id}/style")
def update_rpg_session_style(
    session_id: str,
    body: UpdateStyleRequest,
    current_user: AuthUser = Depends(get_current_user),
) -> Any:
    try:
        session = rpg_service.update_reading_style(session_id, current_user.user_id, body.readingStyle)
    except SessionNotFoundError as exc:
        return JSONResponse(status_code=404, content={"error": str(exc)})
    return {"session": session.model_dump()}


@router.get("/settings/ai")
def get_rpg_ai_settings() -> dict[str, Any]:
    return _public_ai_settings()


@router.post("/settings/ai")
async def save_rpg_ai_settings(request: Request) -> Any:
    # Enforce Content-Type, CSRF, Host/Origin, and Admin Token BEFORE parsing body
    check_settings_write_access(request, require_json_body=True)

    try:
        raw_body = await request.json()
        parsed = AiSettingsRequest(**(raw_body if isinstance(raw_body, dict) else {}))
    except ValidationError:
        return JSONResponse(status_code=400, content={"error": "Dữ liệu cấu hình không hợp lệ."})
    except Exception:
        return JSONResponse(status_code=400, content={"error": "Body JSON không hợp lệ."})

    # Older clients omit `provider` and only ever knew Gemini.
    target = parsed.provider or "gemini"
    prov = _PROVIDER_TABLE[target]
    label: str = prov["label"]
    discover = prov["discover"]
    ping = prov["ping"]
    format_error = prov["format_error"]
    presets = prov["auto_switch_presets"]

    if parsed.action == "set_active":
        if parsed.provider is None:
            return JSONResponse(status_code=400, content={"error": "Vui lòng chọn nhà cung cấp AI."})
        if not provider_has_key(target):
            return JSONResponse(status_code=400, content={"error": _NO_KEY_ERROR})
        try:
            set_active_provider(target)
        except ValueError:
            return JSONResponse(status_code=400, content={"error": _NO_KEY_ERROR})
        return {**_public_ai_settings(), "message": f"Đã đặt {label} làm nguồn chính."}

    current = get_effective_ai_config(target)
    candidate_key = parsed.apiKey or current.api_key
    candidate_model = parsed.model or current.model or prov["default_model"]

    if parsed.action == "list_models":
        if not candidate_key:
            return JSONResponse(
                status_code=400,
                content={"error": f"Vui lòng dán {label} API Key trước khi quét model."},
            )
        try:
            models = await asyncio.wait_for(discover(candidate_key, timeout_sec=6.0), timeout=6.0)
            if not models:
                return JSONResponse(
                    status_code=400,
                    content={"error": f"Key hợp lệ nhưng không tìm thấy model {label} hỗ trợ sinh truyện."},
                )
            return {"models": models, "recommendedModel": models[0]["id"]}
        except Exception as exc:
            logger.warning("RPG list_models failed (%s): %s", target, _redact(_err_text(exc)))
            return JSONResponse(status_code=400, content={"error": format_error(_err_text(exc))})

    if parsed.makeActive and not candidate_key:
        return JSONResponse(status_code=400, content={"error": _NO_KEY_ERROR})

    # Verify with strict server-side budget (<= 19s total, strictly < 25s client timeout)
    available_models: list[dict[str, str]] | None = None
    auto_switched_from: str | None = None

    if parsed.verify:
        if not candidate_key:
            return JSONResponse(
                status_code=400,
                content={"error": f"Vui lòng nhập {label} API Key trước khi kiểm tra kết nối."},
            )
        deadline = time.monotonic() + 18.0

        try:
            await asyncio.wait_for(ping(candidate_key, candidate_model, timeout_sec=6.0), timeout=6.0)
            remaining = max(2.0, deadline - time.monotonic())
            if remaining >= 2.5:
                try:
                    t = min(5.0, remaining)
                    available_models = await asyncio.wait_for(
                        discover(candidate_key, timeout_sec=t), timeout=t
                    )
                except Exception:
                    available_models = None
        except Exception as first_exc:
            first_msg = _err_text(first_exc)
            logger.warning("RPG ping failed for %s: %s", candidate_model, _redact(first_msg))

            remaining = deadline - time.monotonic()
            if remaining < 2.0:
                return JSONResponse(
                    status_code=400,
                    content={"error": format_error(first_msg)},
                )

            try:
                t = min(5.0, remaining)
                available_models = await asyncio.wait_for(
                    discover(candidate_key, timeout_sec=t), timeout=t
                )
            except Exception as list_exc:
                return JSONResponse(
                    status_code=400,
                    content={"error": f"Xác thực API Key thất bại: {format_error(_err_text(list_exc))}"},
                )

            available_ids = [m["id"] for m in available_models]
            if presets is not None:
                fallbacks = [m for m in presets if m != candidate_model and m in available_ids][:2]
            else:
                fallbacks = [m for m in available_ids if m != candidate_model][:2]
            working_model: str | None = None
            last_err = first_msg

            for fb_id in fallbacks:
                rem = deadline - time.monotonic()
                if rem < 2.0:
                    break
                try:
                    t = min(5.5, rem)
                    await asyncio.wait_for(ping(candidate_key, fb_id, timeout_sec=t), timeout=t)
                    working_model = fb_id
                    break
                except Exception as fb_exc:
                    last_err = _err_text(fb_exc)
                    logger.warning("RPG fallback ping failed for %s: %s", fb_id, _redact(last_err))

            if not working_model:
                return JSONResponse(
                    status_code=400,
                    content={
                        "error": f"Key hợp lệ (tìm thấy {len(available_models)} model), nhưng chưa gọi được “{candidate_model}”: {format_error(last_err)}",
                        "availableModels": available_models,
                    },
                )

            auto_switched_from = candidate_model
            candidate_model = working_model

    try:
        save_stored_ai_settings(
            provider=target,
            api_key=parsed.apiKey,
            model=candidate_model,
            make_active=parsed.makeActive,
        )
    except ValueError:
        return JSONResponse(status_code=400, content={"error": _NO_KEY_ERROR})

    role = "nguồn chính" if get_active_provider() == target else "nguồn dự phòng"
    if auto_switched_from:
        message = f"Model “{auto_switched_from}” không khả dụng — đã tự động chuyển sang “{candidate_model}” và kết nối thành công ({label} là {role})!"
    elif parsed.verify:
        message = f"Kết nối {label} ({candidate_model}) thành công, đã lưu làm {role}!"
    elif parsed.apiKey:
        message = f"Đã lưu key {label} làm {role}."
    else:
        message = f"Đã lưu cấu hình {label} ({role})."
    return {
        **_public_ai_settings(),
        "verified": parsed.verify,
        "availableModels": available_models,
        "autoSwitchedFrom": auto_switched_from,
        "message": message,
    }


@router.delete("/settings/ai")
def delete_rpg_ai_settings(request: Request, provider: str | None = Query(default=None)) -> Any:
    check_settings_write_access(request, require_json_body=False)
    if provider is not None and provider not in PROVIDERS:
        return JSONResponse(status_code=400, content={"error": "Nhà cung cấp AI không hợp lệ."})
    clear_stored_ai_key(provider)  # type: ignore[arg-type]
    return {
        **_public_ai_settings(),
        "message": "Đã xóa API Key lưu trên web.",
    }
