from __future__ import annotations

import asyncio
import json
import logging
import re
from typing import Any

import httpx

from app.modules.rpg.infrastructure.ai_errors import (
    AiProviderError,
    AiSafetyBlockedError,
    extract_json_string,
)

logger = logging.getLogger(__name__)

DEEPSEEK_BASE_URL = "https://api.deepseek.com"
_RETRYABLE_STATUS = {429, 500, 503}

_SAFETY_MESSAGE = "Hành động này chạm bộ lọc an toàn của AI. Hãy diễn đạt nhẹ nhàng hơn và thử lại."
_TIMEOUT_MESSAGE = "DeepSeek phản hồi quá lâu (quá thời gian chờ). Vui lòng thử lại."
_MODEL_ERROR_MESSAGE = (
    "Model DeepSeek không tồn tại hoặc không hợp lệ. Vui lòng mở Cài API Key và chọn lại model."
)
_BAD_REQUEST_MESSAGE = "Yêu cầu tới DeepSeek không hợp lệ. Vui lòng thử lại hoặc chọn model khác."

_SECRET_RE = re.compile(r"sk-[A-Za-z0-9_\-]+")
_BEARER_RE = re.compile(r"Bearer\s+\S+", flags=re.IGNORECASE)


def _redact(text: str) -> str:
    """Strip API keys / bearer tokens from any provider-supplied text before logging."""
    out = _BEARER_RE.sub("[REDACTED]", str(text))
    return _SECRET_RE.sub("[REDACTED]", out)


def _parse_error(res: httpx.Response) -> tuple[str, str, str]:
    """Return (type, code, message) of a DeepSeek error body, all redacted and truncated."""
    err_type = err_code = msg = ""
    try:
        data = res.json()
        err = data.get("error") if isinstance(data, dict) else None
        if isinstance(err, dict):
            err_type = str(err.get("type") or "")
            err_code = str(err.get("code") or "")
            msg = str(err.get("message") or "")
    except ValueError:
        pass
    return _redact(err_type)[:80], _redact(err_code)[:80], _redact(msg)[:200]


def _raise_for_status(res: httpx.Response, model: str) -> None:
    err_type, err_code, msg = _parse_error(res)
    logger.error(
        "RPG DeepSeek HTTP %s (%s): type=%s code=%s message=%s",
        res.status_code, model, err_type, err_code, msg,
    )
    haystack = f"{err_type} {err_code} {msg} {_redact(res.text[:2000])}".lower()
    if res.status_code == 400 and "risk" in haystack:
        raise AiSafetyBlockedError(_SAFETY_MESSAGE)
    if res.status_code in (400, 404, 422):
        if "model" in haystack:
            raise AiProviderError(_MODEL_ERROR_MESSAGE)
        if res.status_code in (400, 422):
            raise AiProviderError(_BAD_REQUEST_MESSAGE)
    raise AiProviderError(_http_error_message(res.status_code))


def _json_instruction_block(json_schema: dict[str, Any]) -> str:
    return (
        "\n\nĐỊNH DẠNG ĐẦU RA: Chỉ trả về MỘT đối tượng json hợp lệ (không kèm markdown, không giải thích) "
        "khớp đúng JSON schema sau:\n"
        + json.dumps(json_schema, ensure_ascii=False)
    )


async def call_deepseek_json(
    *,
    api_key: str,
    model: str,
    system_instruction: str,
    contents: str,
    json_schema: dict[str, Any],
    temperature: float,
    max_output_tokens: int = 4096,
) -> dict[str, Any]:
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_instruction + _json_instruction_block(json_schema)},
            {"role": "user", "content": contents},
        ],
        "response_format": {"type": "json_object"},
        "thinking": {"type": "disabled"},
        "temperature": temperature,
        "max_tokens": max_output_tokens,
    }
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}

    last_error: str = "unknown"
    for attempt in range(2):
        retry = False
        try:
            async with httpx.AsyncClient(timeout=35.0) as client:
                res = await client.post(f"{DEEPSEEK_BASE_URL}/chat/completions", headers=headers, json=body)
            if res.status_code in _RETRYABLE_STATUS:
                last_error = f"HTTP {res.status_code}"
                retry = True
            elif res.status_code >= 400:
                _raise_for_status(res, model)
            else:
                try:
                    payload = res.json()
                    choice = payload["choices"][0]
                    finish = str(choice.get("finish_reason") or "").lower()
                    content = (choice.get("message") or {}).get("content") or ""
                except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
                    logger.warning("RPG DeepSeek malformed response: %s", type(exc).__name__)
                    raise AiProviderError("AI trả về dữ liệu chưa đúng định dạng. Vui lòng bấm thử lại.") from exc
                if finish == "length":
                    raise AiProviderError(
                        "Phản hồi của AI bị cắt ngắn do quá dài. Hãy thử lại hoặc chuyển sang nhịp đọc Nhanh."
                    )
                if finish == "content_filter":
                    raise AiSafetyBlockedError(_SAFETY_MESSAGE)
                if not str(content).strip():
                    last_error = "blank content"
                    retry = True
                else:
                    try:
                        parsed = json.loads(extract_json_string(str(content)))
                    except json.JSONDecodeError as je:
                        logger.warning("RPG DeepSeek invalid JSON (len=%d): %s", len(content), _redact(str(je)))
                        raise AiProviderError(
                            "AI trả về dữ liệu chưa đúng định dạng. Vui lòng bấm thử lại."
                        ) from je
                    if not isinstance(parsed, dict):
                        raise AiProviderError("Dữ liệu AI trả về không đúng cấu trúc JSON.")
                    return parsed
        except AiProviderError:
            raise
        except httpx.TimeoutException as exc:
            # Fail fast so the caller can fall back to the other provider within its budget.
            logger.warning("RPG DeepSeek timeout (%s): %s", model, type(exc).__name__)
            raise AiProviderError(_TIMEOUT_MESSAGE) from exc
        except httpx.TransportError as exc:
            last_error = type(exc).__name__
            retry = True
        except Exception as exc:  # noqa: BLE001
            last_error = type(exc).__name__
            logger.error("RPG DeepSeek unexpected error (%s): %s", model, last_error)
            break

        logger.warning("RPG DeepSeek attempt %d failed (%s): %s", attempt + 1, model, last_error)
        if retry and attempt == 0:
            await asyncio.sleep(1.2)
            continue
        break

    logger.error("RPG DeepSeek final error (%s): %s", model, last_error)
    raise AiProviderError("Không thể kết nối AI lúc này (model bận, hết quota hoặc quá thời gian). Vui lòng thử lại.")


def _http_error_message(status: int) -> str:
    if status == 401:
        return "API Key DeepSeek không hợp lệ hoặc đã bị thu hồi. Vui lòng kiểm tra lại key."
    if status == 402:
        return "Tài khoản DeepSeek đã hết số dư. Vui lòng nạp thêm hoặc đổi sang Gemini."
    return "Không thể kết nối AI lúc này. Vui lòng thử lại."


def format_deepseek_user_error(raw_msg: str) -> str:
    lower = raw_msg.lower()
    if any(k in lower for k in ("timeout", "timed out", "abort")):
        return "Kết nối tới DeepSeek bị quá thời gian (timeout). Hãy thử lại hoặc chọn model deepseek-flash."
    if "model" in lower and any(k in lower for k in ("not exist", "not found", "invalid", "unsupported", "http 400", "http 404", "http 422")):
        return _MODEL_ERROR_MESSAGE
    if "401" in lower or "authentication" in lower or "invalid" in lower and "key" in lower:
        return "API Key DeepSeek không hợp lệ (kiểm tra lại ký tự copy hoặc trạng thái key trên DeepSeek Platform)."
    if "402" in lower or "insufficient" in lower or "balance" in lower:
        return "Tài khoản DeepSeek đã hết số dư. Vui lòng nạp thêm trên DeepSeek Platform."
    if "429" in lower or "rate limit" in lower:
        return "DeepSeek đang giới hạn tốc độ (rate limit). Hãy đợi một lúc rồi thử lại."
    if "503" in lower or "overload" in lower or "500" in lower:
        return "Máy chủ DeepSeek đang quá tải hoặc gặp sự cố. Vui lòng thử lại sau."
    if "http 400" in lower or "http 422" in lower:
        return _BAD_REQUEST_MESSAGE
    return "Không thể xác thực kết nối tới DeepSeek cho model đã chọn."


def _error_from_response(res: httpx.Response) -> str:
    msg = ""
    try:
        data = res.json()
        err = data.get("error") if isinstance(data, dict) else None
        if isinstance(err, dict):
            msg = str(err.get("message") or "")
    except ValueError:
        pass
    return _redact(f"HTTP {res.status_code} {msg}").strip()


async def discover_deepseek_models(api_key: str, *, timeout_sec: float = 6.0) -> list[dict[str, str]]:
    async with httpx.AsyncClient(timeout=timeout_sec) as client:
        res = await client.get(
            f"{DEEPSEEK_BASE_URL}/models", headers={"Authorization": f"Bearer {api_key}"}
        )
    if res.status_code >= 400:
        raise RuntimeError(_error_from_response(res))
    try:
        payload = res.json()
    except ValueError:
        payload = {}
    items = payload.get("data") if isinstance(payload, dict) else []
    models: list[dict[str, str]] = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        model_id = str(item.get("id") or "").strip()
        if not model_id:
            continue
        models.append({"id": model_id, "displayName": str(item.get("name") or model_id).strip()})
    models.sort(key=lambda m: (m["id"] != "deepseek-flash", m["id"]))
    return models


async def ping_deepseek_model(api_key: str, model: str, *, timeout_sec: float = 6.0) -> None:
    async with httpx.AsyncClient(timeout=timeout_sec) as client:
        res = await client.post(
            f"{DEEPSEEK_BASE_URL}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            json={
                "model": model,
                "messages": [{"role": "user", "content": "Reply OK"}],
                "max_tokens": 16,
                "thinking": {"type": "disabled"},
            },
        )
    if res.status_code >= 400:
        raise RuntimeError(_error_from_response(res))
