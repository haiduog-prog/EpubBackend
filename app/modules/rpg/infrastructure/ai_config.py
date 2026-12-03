from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.config import settings
from app.modules.rpg.schemas import AiProvider, AiStatusMode

PROJECT_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_RPG_MODEL = "gemini-2.5-flash"
DEFAULT_DEEPSEEK_MODEL = "deepseek-flash"
PROVIDERS: tuple[AiProvider, ...] = ("gemini", "deepseek")

# Serialises read-modify-write cycles on the settings file (RLock: helpers may nest).
_SETTINGS_LOCK = threading.RLock()


@dataclass(frozen=True)
class EffectiveAiConfig:
    api_key: str
    model: str
    source: str  # "ui" | "env" | "none"
    ai_mode: AiStatusMode
    has_api_key: bool
    masked_key: str | None
    provider: AiProvider = "gemini"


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
    return f"••••••••{trimmed[-4:]}"


def _clean_entry(raw: Any) -> dict[str, str]:
    out: dict[str, str] = {}
    if isinstance(raw, dict):
        if isinstance(raw.get("apiKey"), str) and raw["apiKey"].strip():
            out["apiKey"] = raw["apiKey"].strip()
        if isinstance(raw.get("model"), str) and raw["model"].strip():
            out["model"] = raw["model"].strip()
    return out


def read_stored_ai_settings() -> dict[str, Any]:
    """Return {"provider": str|None, "providers": {name: {"apiKey","model"}}, "updatedAt": int?}.

    Legacy files with top-level apiKey/model are read as the gemini entry.
    """
    result: dict[str, Any] = {"provider": None, "providers": {p: {} for p in PROVIDERS}}
    path = _settings_file_path()
    if not path.is_file():
        return result
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return result
    if not isinstance(data, dict):
        return result

    providers_raw = data.get("providers")
    if isinstance(providers_raw, dict):
        for name in PROVIDERS:
            result["providers"][name] = _clean_entry(providers_raw.get(name))
    else:
        result["providers"]["gemini"] = _clean_entry(data)

    if data.get("provider") in PROVIDERS:
        result["provider"] = data["provider"]
    if isinstance(data.get("updatedAt"), int):
        result["updatedAt"] = data["updatedAt"]
    return result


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


def get_active_provider() -> AiProvider:
    stored = read_stored_ai_settings()
    if stored.get("provider") in PROVIDERS:
        return stored["provider"]
    env_provider = os.getenv("RPG_AI_PROVIDER", "").strip().lower()
    if env_provider in PROVIDERS:
        return env_provider  # type: ignore[return-value]
    return "gemini"


def _env_key(provider: str) -> str:
    if provider == "deepseek":
        return os.getenv("DEEPSEEK_API_KEY", "").strip()
    return os.getenv("GEMINI_API_KEY", settings.gemini_api_key or "").strip()


def _has_key(providers: dict[str, dict[str, str]], provider: str) -> bool:
    return bool(providers.get(provider, {}).get("apiKey") or _env_key(provider))


def _other_provider(provider: str) -> AiProvider:
    return next(p for p in PROVIDERS if p != provider)


def _write_settings(providers: dict[str, dict[str, str]], active: str | None) -> None:
    merged: dict[str, Any] = {
        "providers": providers,
        "updatedAt": int(time.time() * 1000),
    }
    if active in PROVIDERS:
        merged["provider"] = active
    _atomic_write_json(_settings_file_path(), merged)


def provider_has_key(provider: AiProvider) -> bool:
    return _has_key(read_stored_ai_settings()["providers"], provider)


def save_stored_ai_settings(
    *,
    provider: AiProvider = "gemini",
    api_key: str | None = None,
    model: str | None = None,
    make_active: bool = False,
) -> EffectiveAiConfig:
    """Save key/model for one provider.

    The active (primary) provider only changes when ``make_active`` is true, or when the
    current primary has no usable key (then the provider just saved takes over).
    """
    if provider not in PROVIDERS:
        raise ValueError(f"Unsupported provider: {provider}")
    with _SETTINGS_LOCK:
        current = read_stored_ai_settings()
        providers: dict[str, dict[str, str]] = {p: dict(current["providers"][p]) for p in PROVIDERS}

        entry = providers[provider]
        next_key = api_key.strip() if api_key is not None else entry.get("apiKey", "")
        next_model = model.strip() if model is not None else entry.get("model", "")
        new_entry: dict[str, str] = {}
        if next_key:
            new_entry["apiKey"] = next_key
        if next_model:
            new_entry["model"] = next_model
        providers[provider] = new_entry

        saved_has_key = _has_key(providers, provider)
        stored_active = current.get("provider") or None
        if make_active:
            if not saved_has_key:
                raise ValueError("Provider has no API key.")
            active: str | None = provider
        else:
            resolved = get_active_provider()
            if saved_has_key and not _has_key(providers, resolved):
                active = provider
            else:
                active = stored_active

        _write_settings(providers, active)
    return get_effective_ai_config(provider)


def set_active_provider(provider: AiProvider) -> EffectiveAiConfig:
    if provider not in PROVIDERS:
        raise ValueError(f"Unsupported provider: {provider}")
    with _SETTINGS_LOCK:
        current = read_stored_ai_settings()
        providers = {p: dict(current["providers"][p]) for p in PROVIDERS}
        if not _has_key(providers, provider):
            raise ValueError("Provider has no API key.")
        _write_settings(providers, provider)
    return get_effective_ai_config(provider)


def clear_stored_ai_key(provider: AiProvider | None = None) -> EffectiveAiConfig:
    with _SETTINGS_LOCK:
        target = provider or get_active_provider()
        current = read_stored_ai_settings()
        providers = {p: dict(current["providers"][p]) for p in PROVIDERS}
        model = providers[target].get("model")
        providers[target] = {"model": model} if model else {}

        active = current.get("provider") or None
        if active == target and not _has_key(providers, target):
            other = _other_provider(target)
            active = other if _has_key(providers, other) else None
        _write_settings(providers, active)
    return get_effective_ai_config(target)


def get_effective_ai_config(provider: str | None = None) -> EffectiveAiConfig:
    active = get_active_provider()
    target: AiProvider = provider if provider in PROVIDERS else active  # type: ignore[assignment]
    stored = read_stored_ai_settings()["providers"][target]
    ui_key = str(stored.get("apiKey") or "").strip()
    ui_model = str(stored.get("model") or "").strip()

    if target == "deepseek":
        env_key = _env_key("deepseek")
        env_model = os.getenv("RPG_DEEPSEEK_MODEL", "").strip() or DEFAULT_DEEPSEEK_MODEL
        default_model = DEFAULT_DEEPSEEK_MODEL
    else:
        env_key = _env_key("gemini")
        env_model = (
            os.getenv("RPG_GEMINI_MODEL")
            or os.getenv("GEMINI_MODEL")
            or os.getenv("GEMINI_DEFAULT_MODEL")
            or settings.default_gemini_model
            or DEFAULT_RPG_MODEL
        ).strip()
        default_model = DEFAULT_RPG_MODEL

    model = ui_model or env_model or default_model

    if ui_key:
        key, source = ui_key, "ui"
    elif env_key:
        key, source = env_key, "env"
    else:
        return EffectiveAiConfig(
            api_key="",
            model=model,
            source="none",
            ai_mode="unconfigured",
            has_api_key=False,
            masked_key=None,
            provider=target,
        )

    return EffectiveAiConfig(
        api_key=key,
        model=model,
        source=source,
        ai_mode=target,
        has_api_key=True,
        masked_key=mask_api_key(key),
        provider=target,
    )
