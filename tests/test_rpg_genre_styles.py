"""Văn phong theo thể loại: dữ liệu đủ cho mọi thể loại, ghép thể loại và cách đưa vào prompt."""

from __future__ import annotations

import asyncio

import pytest

from app.modules.rpg.domain import genre_styles
from app.modules.rpg.domain.genre_styles import (
    GENRE_STYLES,
    MAX_SECONDARY_GENRES,
    compose_genre_style,
    genre_story_rules,
    genre_turn_temperature,
)
from app.modules.rpg.domain.genres import GENRES
from app.modules.rpg.infrastructure import gemini_engine
from app.modules.rpg.schemas import (
    PlaySessionInternal,
    ProtagonistProfile,
    StartCustomRequest,
    StatItem,
    StoryTemplateInternal,
)


def _session(genre: str = "tham_tu") -> PlaySessionInternal:
    return PlaySessionInternal(
        id="s-style",
        templateId=None,
        title="Truyện thử",
        genre=genre,
        readingStyle="medium",
        protagonist=ProtagonistProfile(name="An", role="Thám tử", personality="Lạnh lùng", flaw="Đa nghi"),
        stats=[StatItem(key="sinh_luc", label="Sinh Lực", value=80, max=100, isKey=True)],
        inventory=[],
        npcs=[],
        memorySummary="",
        status="ongoing",
        turnCount=3,
        updatedAt=0,
        ownerId="owner-style",
        worldPrompt="Luật thử",
    )


def test_every_genre_has_a_complete_style():
    assert set(GENRE_STYLES) == set(GENRES)
    for genre, style in GENRE_STYLES.items():
        assert style.voice.strip() and style.scene.strip() and style.choices.strip(), genre
        assert style.mechanics and all(m.strip() for m in style.mechanics), genre
        assert style.avoid and all(a.strip() for a in style.avoid), genre
        assert 0.0 < style.temperature <= 1.0, genre


def test_primary_style_has_voice_mechanics_and_sample():
    text = compose_genre_style("tham_tu")
    detective = GENRE_STYLES["tham_tu"]
    assert detective.voice in text
    assert all(rule in text for rule in detective.mechanics)
    assert detective.sample in text and "KHÔNG chép lại" in text
    assert "Khi pha trộn" not in text


def test_secondary_genre_adds_mechanics_but_not_its_voice():
    text = compose_genre_style("tu_tien", ["tham_tu"])
    cultivation, detective = GENRE_STYLES["tu_tien"], GENRE_STYLES["tham_tu"]
    assert cultivation.voice in text and cultivation.sample in text
    assert detective.voice not in text and detective.sample not in text
    assert all(rule in text for rule in detective.mechanics)
    assert detective.choices in text
    assert all(item in text for item in detective.avoid)
    assert "Pha thêm yếu tố Trinh thám" in text
    assert "Khi pha trộn" in text


def test_secondary_genres_are_filtered_deduped_and_capped():
    text = compose_genre_style("kinh_di", ["kinh_di", "tu_do", "khong_co", "tham_tu", "tham_tu", "tu_tien", "ngon_tinh"])
    assert text.count("Pha thêm yếu tố") == MAX_SECONDARY_GENRES
    assert "Pha thêm yếu tố Kinh dị" not in text and "Pha thêm yếu tố Thế giới Tự do" not in text
    assert "Pha thêm yếu tố Ngôn tình" not in text


def test_unknown_primary_falls_back_to_free_world():
    assert compose_genre_style("khong_co") == compose_genre_style("tu_do")
    assert genre_turn_temperature("khong_co") == GENRE_STYLES["tu_do"].temperature


def test_story_rules_have_mechanics_without_voice():
    rules = genre_story_rules("cung_dau", ["tham_tu"])
    assert all(rule in rules for rule in GENRE_STYLES["cung_dau"].mechanics)
    assert all(rule in rules for rule in GENRE_STYLES["tham_tu"].mechanics)
    assert GENRE_STYLES["cung_dau"].voice not in rules


def test_detective_is_cooler_than_default():
    assert genre_turn_temperature("tham_tu") < genre_styles.DEFAULT_TURN_TEMPERATURE


def test_system_instruction_carries_only_its_genre_style():
    text = gemini_engine.build_system_instruction(_session("tham_tu"))
    assert "=== PHONG CÁCH THỂ LOẠI" in text
    assert GENRE_STYLES["tham_tu"].mechanics[0] in text
    assert GENRE_STYLES["tu_tien"].voice not in text
    # Khối phong cách đứng trước luật chung.
    assert text.index("PHONG CÁCH THỂ LOẠI") < text.index("NGUYÊN TẮC BẮT BUỘC")


def _fake_config():
    from app.modules.rpg.infrastructure.ai_config import EffectiveAiConfig

    return EffectiveAiConfig(
        api_key="AIza-test",
        model="gemini-test",
        source="env",
        ai_mode="gemini",
        has_api_key=True,
        masked_key=None,
        provider="gemini",
    )


@pytest.fixture
def capture_ai(monkeypatch: pytest.MonkeyPatch):
    captured: dict = {}

    async def fake_generate(run):
        return await run(_fake_config())

    monkeypatch.setattr(gemini_engine, "_generate_with_fallback", fake_generate)
    return captured


def test_turn_uses_genre_temperature(monkeypatch, capture_ai):
    async def fake_call(cfg, **kw):
        capture_ai.update(kw)
        return {"narrative": "Đoạn truyện đủ dài.", "choices": ["a", "b", "c"], "gameStatus": "ongoing"}

    monkeypatch.setattr(gemini_engine, "_call_json", fake_call)
    asyncio.run(gemini_engine.generate_next_story_turn(_session("tham_tu"), [], "khám hiện trường"))
    assert capture_ai["temperature"] == GENRE_STYLES["tham_tu"].temperature
    assert GENRE_STYLES["tham_tu"].mechanics[0] in capture_ai["system_instruction"]


def test_custom_opening_prompt_includes_genre_style(monkeypatch, capture_ai):
    async def fake_call(cfg, **kw):
        capture_ai.update(kw)
        return {"openingScene": "Bạn bước vào căn phòng khóa trái.", "openingChoices": ["a", "b", "c"]}

    monkeypatch.setattr(gemini_engine, "_call_json", fake_call)
    req = StartCustomRequest(
        title="Án mạng phòng kín",
        genre="tham_tu",
        readingStyle="medium",
        protagonist=ProtagonistProfile(name="An", role="Thám tử", personality="Lạnh lùng", flaw="Đa nghi"),
        worldSetting="Một biệt thự ven biển giữa bão",
        goal="Tìm ra hung thủ trước bình minh",
    )
    asyncio.run(gemini_engine.generate_custom_story_opening(req, 30))
    assert "PHONG CÁCH THỂ LOẠI" in capture_ai["contents"]
    assert GENRE_STYLES["tham_tu"].mechanics[0] in capture_ai["contents"]


def test_template_outline_prompt_includes_genre_rules(monkeypatch):
    import json
    from pathlib import Path

    seeds = json.loads(
        (Path(__file__).resolve().parents[1] / "app/modules/rpg/domain/seed_stories.json").read_text(encoding="utf-8")
    )
    raw = next(t for t in seeds if t["genre"] == "cung_dau")
    template = StoryTemplateInternal.model_validate({"isCustom": False, "createdAt": 0, **raw})

    captured: dict = {}

    async def fake_call(cfg, **kw):
        captured.update(kw)
        return {}

    monkeypatch.setattr(gemini_engine, "get_effective_ai_config", lambda *a, **k: _fake_config())
    monkeypatch.setattr(gemini_engine, "_call_json", fake_call)
    asyncio.run(gemini_engine.generate_story_outline(template, 30))
    assert "LUẬT ĐẶC THÙ THỂ LOẠI" in captured["contents"]
    assert GENRE_STYLES["cung_dau"].mechanics[0] in captured["contents"]
    assert GENRE_STYLES["cung_dau"].voice not in captured["contents"]
