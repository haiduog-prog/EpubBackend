from __future__ import annotations

import re


class AiNotConfiguredError(Exception):
    code = "AI_KEY_REQUIRED"

    def __init__(
        self,
        message: str = "Chưa cấu hình API Key cho AI (Gemini hoặc DeepSeek). Vui lòng bấm nút “Cài API Key” để thêm key trước khi tiếp tục.",
    ) -> None:
        super().__init__(message)


class AiProviderError(Exception):
    """User-safe provider failure (raw exception is logged, never leaked to client)."""


class AiSafetyBlockedError(AiProviderError):
    """Provider's safety filter blocked the content. Never retried on another provider."""


def extract_json_string(raw: str) -> str:
    trimmed = raw.strip()
    if trimmed.startswith("{"):
        return trimmed
    fenced = re.search(r"```(?:json)?\s*([\s\S]*?)```", trimmed, flags=re.IGNORECASE)
    if fenced:
        return fenced.group(1).strip()
    first = trimmed.find("{")
    last = trimmed.rfind("}")
    if first != -1 and last > first:
        return trimmed[first : last + 1]
    return trimmed
