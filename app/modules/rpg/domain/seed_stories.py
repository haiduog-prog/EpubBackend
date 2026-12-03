from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from app.modules.rpg.schemas import StoryTemplateInternal

_SEED_FILE = Path(__file__).resolve().parent / "seed_stories.json"


@lru_cache(maxsize=1)
def load_seed_stories() -> list[StoryTemplateInternal]:
    raw = json.loads(_SEED_FILE.read_text(encoding="utf-8"))
    return [StoryTemplateInternal(**item) for item in raw]
