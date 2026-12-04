"""Văn phong theo thể loại: dữ liệu đủ cho mọi thể loại, ghép thể loại và cách đưa vào prompt."""

from __future__ import annotations

import asyncio
import dataclasses
import re

import pytest

from app.modules.rpg.domain.genre_styles import (
    GENRE_STYLES,
    MAX_SECONDARY_GENRES,
    _secondary_ids,
    compose_genre_style,
    genre_secret_requirements,
    genre_story_rules,
    genre_temperature,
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
    assert "Yếu tố pha thêm từ Trinh thám" in text
    assert "Khi pha trộn" in text


def test_secondary_genres_are_filtered_deduped_and_capped():
    raw = ["kinh_di", "tu_do", "khong_co", "tham_tu", "tham_tu", "tu_tien", "ngon_tinh"]
    assert _secondary_ids("kinh_di", raw) == ["tham_tu", "tu_tien"]
    assert len(_secondary_ids("kinh_di", raw)) <= MAX_SECONDARY_GENRES
    text = compose_genre_style("kinh_di", raw)
    assert text.count("Yếu tố pha thêm từ Trinh thám") == 1
    assert text.count("Yếu tố pha thêm từ Tu tiên") == 1
    assert text.index("Yếu tố pha thêm từ Trinh thám") < text.index("Yếu tố pha thêm từ Tu tiên")
    assert "Yếu tố pha thêm từ Ngôn tình" not in text


def test_string_secondary_is_a_single_genre():
    assert _secondary_ids("tu_tien", "tham_tu") == ["tham_tu"]
    assert compose_genre_style("tu_tien", "tham_tu") != compose_genre_style("tu_tien")
    assert "Yếu tố pha thêm từ Trinh thám" in compose_genre_style("tu_tien", "tham_tu")


def test_layout_puts_shared_section_after_secondaries():
    text = compose_genre_style("tu_tien", ["tham_tu", "kinh_di"])
    headers = [m.start() for m in re.finditer("Yếu tố pha thêm từ", text)]
    assert len(headers) == 2
    shared = text.index("Áp dụng chung:")
    assert shared > max(headers)
    assert text.index("Giọng mẫu") > shared
    # Mỗi phần pha thêm có mục "Luật đặc thù" riêng (cộng một mục của thể loại chính).
    assert text.count("- Luật đặc thù:") == 3
    for start, end in zip(headers, [*headers[1:], shared]):
        assert "- Luật đặc thù:" in text[start:end]


def test_sample_toggle_and_ending_turn_line():
    with_sample = compose_genre_style("tham_tu")
    without = compose_genre_style("tham_tu", include_sample=False)
    sample = GENRE_STYLES["tham_tu"].sample
    assert sample in with_sample and sample not in without
    assert "Giọng mẫu" not in without
    for text in (with_sample, without, compose_genre_style("tu_tien", ["kinh_di"])):
        assert "Lượt kết truyện (victory hoặc bad_ending)" in text


def _string_fields(style):
    for field in dataclasses.fields(style):
        value = getattr(style, field.name)
        if isinstance(value, str):
            yield value
        elif isinstance(value, tuple):
            yield from (v for v in value if isinstance(v, str))


def test_no_cjk_characters_in_any_style():
    cjk = re.compile("[\u3400-\u9fff\uf900-\ufaff\u3040-\u30ff]")
    for genre, style in GENRE_STYLES.items():
        for text in _string_fields(style):
            assert not cjk.search(text), (genre, text)


@pytest.mark.parametrize("genre", ["tu_tien", "cung_dau", "ngon_tinh"])
def test_dialogue_address_voices_keep_narration_as_ban(genre):
    voice = GENRE_STYLES[genre].voice
    assert "lời thoại" in voice and '"Bạn"' in voice


def test_secret_requirements_helper():
    assert "hung thủ" in genre_secret_requirements("tham_tu")
    assert genre_secret_requirements("tu_tien") == ""
    assert genre_secret_requirements("khong_co") == ""
    combined = genre_secret_requirements("tu_tien", ["tham_tu"])
    assert combined == GENRE_STYLES["tham_tu"].secret_requirements


def test_unknown_primary_falls_back_to_free_world():
    assert compose_genre_style("khong_co") == compose_genre_style("tu_do")
    assert genre_temperature("khong_co") == GENRE_STYLES["tu_do"].temperature


def test_story_rules_have_mechanics_without_voice():
    rules = genre_story_rules("cung_dau", ["tham_tu"])
    assert all(rule in rules for rule in GENRE_STYLES["cung_dau"].mechanics)
    assert all(rule in rules for rule in GENRE_STYLES["tham_tu"].mechanics)
    assert GENRE_STYLES["cung_dau"].voice not in rules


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
def bypass_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_generate(run):
        return await run(_fake_config())

    monkeypatch.setattr(gemini_engine, "_generate_with_fallback", fake_generate)


def test_turn_uses_genre_temperature(monkeypatch, bypass_fallback):
    captured: dict = {}

    async def fake_call(cfg, **kw):
        captured.update(kw)
        return {"narrative": "Đoạn truyện đủ dài.", "choices": ["a", "b", "c"], "gameStatus": "ongoing"}

    monkeypatch.setattr(gemini_engine, "_call_json", fake_call)
    asyncio.run(gemini_engine.generate_next_story_turn(_session("tham_tu"), [], "khám hiện trường"))
    assert captured["temperature"] == GENRE_STYLES["tham_tu"].temperature
    assert GENRE_STYLES["tham_tu"].mechanics[0] in captured["system_instruction"]


def _custom_request(genre: str) -> StartCustomRequest:
    return StartCustomRequest(
        title="Truyện thử",
        genre=genre,
        readingStyle="medium",
        protagonist=ProtagonistProfile(name="An", role="Thám tử", personality="Lạnh lùng", flaw="Đa nghi"),
        worldSetting="Một biệt thự ven biển giữa bão",
        goal="Tìm ra hung thủ trước bình minh",
    )


def _run_opening(monkeypatch, genre: str) -> dict:
    captured: dict = {}

    async def fake_call(cfg, **kw):
        captured.update(kw)
        return {"openingScene": "Bạn bước vào căn phòng khóa trái.", "openingChoices": ["a", "b", "c"]}

    monkeypatch.setattr(gemini_engine, "_call_json", fake_call)
    asyncio.run(gemini_engine.generate_custom_story_opening(_custom_request(genre), 30))
    return captured


def test_custom_opening_prompt_includes_genre_style_and_secrets(monkeypatch, bypass_fallback):
    captured = _run_opening(monkeypatch, "tham_tu")
    contents = captured["contents"]
    style = GENRE_STYLES["tham_tu"]
    assert "PHONG CÁCH THỂ LOẠI" in contents
    assert style.mechanics[0] in contents
    assert style.secret_requirements in contents
    assert "gồm đủ các phần sau" in contents
    assert "2-3 bí mật" not in contents
    assert "Lượt kết truyện" not in contents
    assert "statusNote chỉ ghi điều người chơi thấy được, không lộ bí mật." in contents
    assert "mỗi mục một dòng, nội dung viết ngay sau nhãn trên cùng dòng đó" in contents
    assert captured["temperature"] == style.temperature
    assert style.sample not in contents


def test_custom_opening_without_secret_requirements(monkeypatch, bypass_fallback):
    captured = _run_opening(monkeypatch, "tu_tien")
    contents = captured["contents"]
    for genre in ("tham_tu", "kinh_di", "cung_dau"):
        assert GENRE_STYLES[genre].secret_requirements not in contents
    assert "2-3 bí mật" in contents
    assert "gồm đủ các phần sau" not in contents
    assert captured["temperature"] == GENRE_STYLES["tu_tien"].temperature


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
    assert captured["temperature"] == genre_temperature(template.genre)


def test_detective_secrets_require_red_herring_suspects():
    req = GENRE_STYLES["tham_tu"].secret_requirements
    assert "2–3 nghi phạm khác" in req and "manh mối gây nhiễu" in req


def test_detective_paces_suspicion_until_midpoint():
    rule = next(r for r in GENRE_STYLES["tham_tu"].mechanics if r.startswith("Nhịp nghi ngờ"))
    assert "trước ĐẢO CHIỀU GIỮA TRUYỆN" in rule
    assert "sau KHOẢNH KHẮC ĐEN TỐI" in rule
    assert "Nhiệm vụ đạo diễn của mỗi lượt ghi rõ lượt đó đang ở chặng nào" in rule


def test_system_instruction_protects_player_agency():
    text = gemini_engine.build_system_instruction(_session("tu_tien"))
    assert "2. QUYỀN QUYẾT ĐỊNH CỦA NGƯỜI CHƠI" in text
    assert text.index("2. QUYỀN QUYẾT ĐỊNH CỦA NGƯỜI CHƠI") < text.index("3. VĂN PHONG")
    assert "TÔN TRỌNG QUYỀN QUYẾT ĐỊNH" not in text
    assert 'Ngoại lệ: lượt có "LƯỢT KẾT BẮT BUỘC"' in text


def test_system_instruction_new_prompt_rules():
    text = gemini_engine.build_system_instruction(_session("tham_tu"))
    assert "không hỏi thẳng người chơi" in text
    assert "statusNote của NPC (npcUpdates) cũng hiển thị cho người chơi" in text
    assert "mỗi mục một dòng, nội dung viết ngay sau nhãn trên cùng dòng đó" in text
    assert "mà người chơi chưa phát hiện" in text
    assert "9. KÝ ỨC NÉN" in text and "10. CHỈ TRẢ VỀ JSON" in text


def _tham_tu_and_tu_tien_templates():
    import json
    from pathlib import Path

    seeds = json.loads(
        (Path(__file__).resolve().parents[1] / "app/modules/rpg/domain/seed_stories.json").read_text(encoding="utf-8")
    )
    out = {}
    for genre in ("tham_tu", "tu_tien"):
        raw = next(t for t in seeds if t["genre"] == genre)
        out[genre] = StoryTemplateInternal.model_validate({"isCustom": False, "createdAt": 0, **raw})
    return out


def _run_outline(monkeypatch, template) -> str:
    captured: dict = {}

    async def fake_call(cfg, **kw):
        captured.update(kw)
        return {}

    monkeypatch.setattr(gemini_engine, "get_effective_ai_config", lambda *a, **k: _fake_config())
    monkeypatch.setattr(gemini_engine, "_call_json", fake_call)
    asyncio.run(gemini_engine.generate_story_outline(template, 30))
    return captured["contents"]


def test_template_outline_prompt_adds_secret_requirements_for_detective(monkeypatch):
    templates = _tham_tu_and_tu_tien_templates()
    contents = _run_outline(monkeypatch, templates["tham_tu"])
    assert "YÊU CẦU VỀ SỰ THẬT ẨN" in contents
    assert GENRE_STYLES["tham_tu"].secret_requirements in contents
    assert "(2–5 chi tiết" in contents
    assert "YÊU CẦU VỀ SỰ THẬT ẨN" not in _run_outline(monkeypatch, templates["tu_tien"])


def test_mixed_secret_requirements_are_single_line():
    mixed = genre_secret_requirements("tham_tu", ["kinh_di", "cung_dau"])
    assert chr(10) not in mixed
    assert GENRE_STYLES["tham_tu"].secret_requirements in mixed
    assert GENRE_STYLES["kinh_di"].secret_requirements in mixed


def test_compose_can_omit_ending_line():
    text = compose_genre_style("tham_tu", include_ending=False)
    assert "Lượt kết truyện" not in text
    assert "Lượt kết truyện" in compose_genre_style("tham_tu")


def test_horror_style_has_no_leftover_phrasing():
    for text in _string_fields(GENRE_STYLES["kinh_di"]):
        assert "để lại nghi vấn" not in text
        assert "(trừ chỉ số" not in text


def _outline_with_hidden(**extra):
    from app.modules.rpg.schemas import StoryOutline

    return StoryOutline(
        centralConflict="xung đột",
        antagonist="kẻ chủ mưu",
        beats=[{"key": k, "summary": "s"} for k in ("inciting", "midpoint", "dark_moment", "climax")],
        victoryEnding="v",
        tragicEnding="t",
        plantedClues=["MANH_MOI_THAT"],
        **extra,
    )


def test_secret_requirements_never_name_a_field():
    for genre, style in GENRE_STYLES.items():
        assert "worldSecretsPrompt" not in style.secret_requirements, genre
    detective = GENRE_STYLES["tham_tu"].secret_requirements
    assert "hung thủ" in detective and "nghi phạm khác" in detective


def test_outline_hidden_facts_defaults_caps_and_cuts():
    from app.modules.rpg.schemas import OUTLINE_HIDDEN_FACT_MAX, OUTLINE_HIDDEN_FACTS_LIMIT

    assert _outline_with_hidden().hiddenFacts == []
    assert _outline_with_hidden(hiddenFacts="không phải list").hiddenFacts == []
    capped = _outline_with_hidden(hiddenFacts=[f"f{i}" for i in range(10)] + ["", "  "])
    assert len(capped.hiddenFacts) == OUTLINE_HIDDEN_FACTS_LIMIT == 6
    cut = _outline_with_hidden(hiddenFacts=["x" * 500, ""])
    assert len(cut.hiddenFacts) == 1
    assert cut.hiddenFacts[0].endswith("…") and len(cut.hiddenFacts[0]) == OUTLINE_HIDDEN_FACT_MAX


def test_outline_without_hidden_facts_field_still_parses():
    from app.modules.rpg.schemas import StoryOutline

    data = _outline_with_hidden().model_dump()
    data.pop("hiddenFacts")
    assert StoryOutline.model_validate(data).hiddenFacts == []


def test_outline_json_schema_hidden_facts_optional():
    from app.modules.rpg.schemas import STORY_OUTLINE_JSON_SCHEMA

    assert "hiddenFacts" in STORY_OUTLINE_JSON_SCHEMA["properties"]
    assert "hiddenFacts" not in STORY_OUTLINE_JSON_SCHEMA["required"]


def test_format_outline_shows_hidden_facts_only_when_present():
    assert "Sự thật phụ" not in gemini_engine._format_outline(_outline_with_hidden())
    text = gemini_engine._format_outline(_outline_with_hidden(hiddenFacts=["A giấu thư", "B nợ nần"]))
    assert "Sự thật phụ (chỉ AI biết, KHÔNG phải manh mối để trả ở cao trào): A giấu thư; B nợ nần" in text


def test_climax_directive_returns_only_planted_clues():
    from app.modules.rpg.domain.story_arc import beat_turns, directive_for

    outline = _outline_with_hidden(hiddenFacts=["SU_THAT_PHU"])
    text = directive_for(beat_turns(15)["climax"], 15, outline)
    line = next(ln for ln in text.splitlines() if "Trả lại các chi tiết đã cài" in ln)
    assert "MANH_MOI_THAT" in line and "SU_THAT_PHU" not in line


def test_outline_prompts_mention_hidden_facts(monkeypatch):
    assert "hiddenFacts" in gemini_engine._OUTLINE_REQUIREMENTS
    contents = _run_outline(monkeypatch, _tham_tu_and_tu_tien_templates()["tham_tu"])
    assert "hiddenFacts" in contents and "antagonist" in contents


def test_public_session_never_exposes_hidden_facts():
    from app.modules.rpg.schemas import to_public_session

    ses = _session().model_copy(update={"storyOutline": _outline_with_hidden(hiddenFacts=["SU_THAT_PHU_AN"])})
    dumped = to_public_session(ses).model_dump_json()
    assert "hiddenFacts" not in dumped and "SU_THAT_PHU_AN" not in dumped and "storyOutline" not in dumped


def test_cut_text_stops_at_word_boundary():
    from app.modules.rpg.schemas import _cut_text

    assert _cut_text("  ngắn gọn  ", 50) == "ngắn gọn"
    assert _cut_text(None, 10) == ""
    text = "Bà quản gia giấu chiếc chìa khóa dự phòng trong ngăn kéo tủ bếp"
    cut = _cut_text(text, 40)
    assert len(cut) <= 40 and cut.endswith("…")
    assert text.startswith(cut[:-1])
    assert cut[:-1].split()[-1] in text.split()


def test_hidden_fact_keeps_longer_text_than_clue():
    from app.modules.rpg.schemas import OUTLINE_CLUE_MAX

    fact = " ".join(["manh mối gây nhiễu"] * 15)
    assert OUTLINE_CLUE_MAX < len(fact) < 400
    assert _outline_with_hidden(hiddenFacts=[fact]).hiddenFacts == [fact]


def test_custom_opening_raises_output_cap_and_skips_duplicate_hidden_facts(monkeypatch, bypass_fallback):
    captured = _run_opening(monkeypatch, "tham_tu")
    assert captured["max_output_tokens"] == gemini_engine.OPENING_MAX_OUTPUT_TOKENS > gemini_engine.TURN_MAX_OUTPUT_TOKENS
    assert "Không chép lại vào hiddenFacts những gì worldSecretsPrompt đã ghi" in captured["contents"]


def test_turn_keeps_default_output_cap(monkeypatch, bypass_fallback):
    captured: dict = {}

    async def fake_call(cfg, **kw):
        captured.update(kw)
        return {"narrative": "Đoạn truyện đủ dài.", "choices": ["a", "b", "c"], "gameStatus": "ongoing"}

    monkeypatch.setattr(gemini_engine, "_call_json", fake_call)
    asyncio.run(gemini_engine.generate_next_story_turn(_session("tham_tu"), [], "khám hiện trường"))
    assert "max_output_tokens" not in captured


def test_template_outline_secret_block_fits_horror_threat(monkeypatch):
    template = _tham_tu_and_tu_tien_templates()["tham_tu"]
    contents = _run_outline(monkeypatch, template.model_copy(update={"genre": "kinh_di"}))
    assert "bản chất thật của mối đe dọa vào antagonist" in contents
    assert "quy tắc bẫy" in contents
