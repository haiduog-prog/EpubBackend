from __future__ import annotations

import json
import os
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from app.config import settings
from app.modules.rpg.schemas import AiStatusMode

PROJECT_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_RPG_MODEL = "gemini-2.5-flash"


@dataclass(frozen=True)
class EffectiveAiConfig:
    api_key: str
    model: str
    source: str  # "ui" | "env" | "none"
    ai_mode: AiStatusMode
    has_api_key: bool
    masked_key: str | None


def _settings_file_path() -> Path:
    override = os.getenv("RPG_AI_SETTINGS_PATH", "").strip()
    if override:
        return Path(override)
    return PROJECT_ROOT / "data" / "rpg-ai-settings.json"


def mask_api_key(key: str) -> str:
    trimmed = key.strip()
    if not trimmed:
        return ""
    if len(trimmed) <= 10:
        return "••••••••"
    return f"{trimmed[:6]}••••••{trimmed[-4:]}"


def read_stored_ai_settings() -> dict[str, str | int]:
    path = _settings_file_path()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {}
        out: dict[str, str | int] = {}
        if isinstance(data.get("apiKey"), str) and data["apiKey"].strip():
            out["apiKey"] = data["apiKey"].strip()
        if isinstance(data.get("model"), str) and data["model"].strip():
            out["model"] = data["model"].strip()
        if isinstance(data.get("updatedAt"), int):
            out["updatedAt"] = data["updatedAt"]
        return out
    except Exception:
        return {}


def _atomic_write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".rpg_ai_", suffix=".tmp", dir=str(path.parent))
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        try:
            os.chmod(tmp_path, 0o600)
        except OSError:
            pass
        os.replace(tmp_path, path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def save_stored_ai_settings(
    *, api_key: str | None = None, model: str | None = None
) -> EffectiveAiConfig:
    path = _settings_file_path()
    current = read_stored_ai_settings()

    next_key = api_key.strip() if api_key is not None else str(current.get("apiKey") or "")
    next_model = model.strip() if model is not None else str(current.get("model") or "")

    merged: dict[str, str | int] = {"updatedAt": int(time.time() * 1000)}
    if next_key:
        merged["apiKey"] = next_key
    if next_model:
        merged["model"] = next_model

    _atomic_write_json(path, merged)
    return get_effective_ai_config()


def clear_stored_ai_key() -> EffectiveAiConfig:
    current = read_stored_ai_settings()
    return save_stored_ai_settings(
        api_key="",
        model=str(current.get("model") or "") or None,
    )


def get_effective_ai_config() -> EffectiveAiConfig:
    stored = read_stored_ai_settings()
    ui_key = str(stored.get("apiKey") or "").strip()
    ui_model = str(stored.get("model") or "").strip()

    env_key = os.getenv("GEMINI_API_KEY", settings.gemini_api_key or "").strip()
    env_model = (
        os.getenv("RPG_GEMINI_MODEL")
        or os.getenv("GEMINI_MODEL")
        or os.getenv("GEMINI_DEFAULT_MODEL")
        or settings.default_gemini_model
        or DEFAULT_RPG_MODEL
    ).strip()

    model = ui_model or env_model or DEFAULT_RPG_MODEL

    if ui_key:
        return EffectiveAiConfig(
            api_key=ui_key,
            model=model,
            source="ui",
            ai_mode="gemini",
            has_api_key=True,
            masked_key=mask_api_key(ui_key),
        )

    if env_key:
        return EffectiveAiConfig(
            api_key=env_key,
            model=model,
            source="env",
            ai_mode="gemini",
            has_api_key=True,
            masked_key=mask_api_key(env_key),
        )

    return EffectiveAiConfig(
        api_key="",
        model=model,
        source="none",
        ai_mode="unconfigured",
        has_api_key=False,
        masked_key=None,
    )
