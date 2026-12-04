"""Nhịp lộ bí mật theo chặng, dàn ý chịu lỗi định dạng và chia đoạn mở màn (không gọi AI thật)."""

from __future__ import annotations

import asyncio
import logging

from app.modules.rpg.domain.genre_styles import (
    GENRE_STYLES,
    genre_opening_cast,
    genre_outline_pacing,
    genre_phase_notes,
)
from app.modules.rpg.domain.story_arc import beat_turns, story_phase
from app.modules.rpg.infrastructure import gemini_engine
from app.modules.rpg.infrastructure.ai_config import EffectiveAiConfig
from app.modules.rpg.schemas import (
    CUSTOM_OPENING_JSON_SCHEMA,
    CustomOpeningOutput,
    PlaySessionInternal,
    ProtagonistProfile,
    StartCustomRequest,
    StatItem,
    StoryOutline,
    split_into_paragraphs,
)

TARGET = 15
_BEATS = {"inciting": "a", "midpoint": "b", "dark_moment": "c", "climax": "d"}


def _session(genre: str, turn_count: int) -> PlaySessionInternal:
    return PlaySessionInternal(
        id="s-pace",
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
        turnCount=turn_count,
        updatedAt=0,
        ownerId="owner-pace",
        worldPrompt="Luật thử",
        targetTurns=TARGET,
    )


def _config() -> EffectiveAiConfig:
    return EffectiveAiConfig(
        api_key="k", model="m", source="env", ai_mode="gemini", has_api_key=True, masked_key=None, provider="gemini"
    )


# --- Chặng lộ bí mật ---------------------------------------------------------


def test_story_phase_boundaries_follow_midpoint_and_dark_moment():
    beats = beat_turns(TARGET)
    assert story_phase(beats["midpoint"] - 1, TARGET) == 0
    assert story_phase(beats["midpoint"], TARGET) == 1
    assert story_phase(beats["dark_moment"], TARGET) == 1
    assert story_phase(beats["dark_moment"] + 1, TARGET) == 2


def test_phase_notes_are_three_or_none_per_genre():
    for genre, style in GENRE_STYLES.items():
        assert len(style.phase_notes) in (0, 3), genre
    assert len(GENRE_STYLES["tham_tu"].phase_notes) == 3


def test_phase_notes_compose_with_secondary_genre():
    notes = genre_phase_notes("tham_tu", 0, secondary=("kinh_di",))
    assert len(notes) == 2
    assert notes[0].startswith("Trinh thám") and "chỉ về riêng hung thủ" in notes[0]
    assert genre_phase_notes("tu_tien", 0) == []
    assert genre_phase_notes("tham_tu", 5) == []


def test_early_turn_input_carries_detective_phase_note():
    text = gemini_engine.build_turn_user_input(_session("tham_tu", 2), [], "khám hiện trường")
    assert "Nhịp lộ bí mật (trước ĐẢO CHIỀU GIỮA TRUYỆN)" in text
    assert GENRE_STYLES["tham_tu"].phase_notes[0] in text
    assert text.index("Nhịp lộ bí mật") > text.index("NHIỆM VỤ ĐẠO DIỄN")


def test_late_turn_uses_late_phase_note_and_ending_has_none():
    late = gemini_engine.build_turn_user_input(_session("tham_tu", TARGET - 3), [], "đối chất")
    assert GENRE_STYLES["tham_tu"].phase_notes[2] in late
    assert GENRE_STYLES["tham_tu"].phase_notes[0] not in late
    ending = gemini_engine.build_turn_user_input(_session("tham_tu", TARGET - 1), [], "buộc tội")
    assert "Nhịp lộ bí mật" not in ending


def test_genre_without_phase_notes_adds_nothing():
    text = gemini_engine.build_turn_user_input(_session("tu_tien", 2), [], "tu luyện")
    assert "Nhịp lộ bí mật" not in text


def test_detective_secret_requirements_make_clues_ambiguous():
    req = GENRE_STYLES["tham_tu"].secret_requirements
    assert "khớp với ít nhất hai người" in req
    assert "chi tiết phụ" in req
    assert genre_opening_cast("tham_tu").startswith("Trong 2 NPC mở màn có ít nhất một nghi phạm giả")
    assert genre_opening_cast("tu_tien") == ""


def test_system_prompt_limits_names_to_known_people():
    text = gemini_engine.build_system_instruction(_session("tham_tu", 2))
    assert "Tên riêng của một người (kể cả nạn nhân)" in text


# --- Prompt mở màn -------------------------------------------------------------


def _opening_prompt(monkeypatch, genre: str) -> str:
    captured: dict = {}

    async def fake_call(cfg, **kw):
        captured.update(kw)
        return {"openingScene": "Bạn bước vào căn phòng khóa trái.", "openingChoices": ["a", "b", "c"]}

    async def fake_generate(run):
        return await run(_config())

    monkeypatch.setattr(gemini_engine, "_call_json", fake_call)
    monkeypatch.setattr(gemini_engine, "_generate_with_fallback", fake_generate)
    req = StartCustomRequest(
        title="Truyện thử",
        genre=genre,
        readingStyle="medium",
        protagonist=ProtagonistProfile(name="An", role="Thám tử", personality="Lạnh lùng", flaw="Đa nghi"),
        worldSetting="Một chuyến tàu đêm qua đèo",
        goal="Tìm ra hung thủ trước khi tàu vào ga",
    )
    asyncio.run(gemini_engine.generate_custom_story_opening(req, TARGET))
    return captured["contents"]


def test_opening_prompt_adds_cast_rule_and_grounded_choices(monkeypatch):
    contents = _opening_prompt(monkeypatch, "tham_tu")
    assert genre_opening_cast("tham_tu") in contents
    assert "Đoạn mở đầu, 3 lựa chọn và statusNote cũng theo nhịp lộ bí mật của chặng đầu" in contents
    assert GENRE_STYLES["tham_tu"].phase_notes[0] in contents
    assert "chỉ nhắc người, vật và chi tiết đã có trong đoạn mở đầu" in contents
    assert "Chỉ gọi tên riêng của người đã được giới thiệu" in contents


def test_opening_prompt_without_cast_rule_for_other_genres(monkeypatch):
    contents = _opening_prompt(monkeypatch, "tu_tien")
    assert "nghi phạm giả;" not in contents
    assert "không lộ bí mật.\n4." in contents


def test_opening_schema_requires_outline():
    assert "storyOutline" in CUSTOM_OPENING_JSON_SCHEMA["required"]


# --- Dàn ý chịu lỗi định dạng ----------------------------------------------------


def test_outline_accepts_beats_as_object_with_loose_keys():
    outline = StoryOutline.model_validate(
        {"centralConflict": "x", "beats": {"Inciting": "a", "mid-point": "b", "Dark Moment": "c", "CLIMAX": "d"}}
    )
    assert [b.key for b in outline.beats] == ["inciting", "midpoint", "dark_moment", "climax"]
    assert outline.beat("dark_moment").summary == "c"


def test_outline_accepts_four_plain_beat_strings_in_order():
    outline = StoryOutline.model_validate({"centralConflict": "x", "beats": ["a", "b", "c", "d"]})
    assert [b.summary for b in outline.beats] == ["a", "b", "c", "d"]


def test_outline_reorders_beats_given_out_of_order():
    beats = [{"key": k, "summary": v} for k, v in reversed(list(_BEATS.items()))]
    outline = StoryOutline.model_validate({"centralConflict": "x", "beats": beats})
    assert [b.key for b in outline.beats] == ["inciting", "midpoint", "dark_moment", "climax"]


def test_invalid_opening_outline_is_dropped_with_a_log(caplog):
    with caplog.at_level(logging.WARNING, logger="app.modules.rpg.schemas"):
        opening = CustomOpeningOutput(
            openingScene="Bạn bước vào căn phòng khóa trái từ bên trong.",
            storyOutline={"centralConflict": "x", "beats": [{"key": "inciting", "summary": "a"}]},
        )
    assert opening.storyOutline is None
    assert any("RPG opening outline dropped" in r.message and "beats=list[1]" in r.message for r in caplog.records)


def test_custom_outline_fallback_uses_world_secrets(monkeypatch):
    captured: dict = {}

    async def fake_call(cfg, **kw):
        captured.update(kw)
        return {"centralConflict": "x", "beats": _BEATS}

    monkeypatch.setattr(gemini_engine, "get_effective_ai_config", lambda *a, **k: _config())
    monkeypatch.setattr(gemini_engine, "_call_json", fake_call)
    req = StartCustomRequest(
        title="Truyện thử",
        genre="tham_tu",
        protagonist=ProtagonistProfile(name="An", role="Thám tử", personality="Lạnh lùng", flaw="Đa nghi"),
        worldSetting="Một chuyến tàu đêm qua đèo",
        goal="Tìm ra hung thủ",
    )
    opening = CustomOpeningOutput(
        openingScene="Bạn bước vào khoang tàu khóa trái.", worldSecretsPrompt="SU_THAT_AN_CO_DINH"
    )
    outline = asyncio.run(gemini_engine.generate_custom_story_outline(req, opening, TARGET))
    assert outline is not None and outline.beat("climax").summary == "d"
    assert "SU_THAT_AN_CO_DINH" in captured["contents"]
    assert "Bạn bước vào khoang tàu khóa trái." in captured["contents"]
    assert "Tìm ra hung thủ" in captured["contents"]


def test_custom_outline_fallback_skips_without_time_left(monkeypatch):
    async def boom(cfg, **kw):
        raise AssertionError("không được gọi AI khi hết thời gian")

    monkeypatch.setattr(gemini_engine, "get_effective_ai_config", lambda *a, **k: _config())
    monkeypatch.setattr(gemini_engine, "_call_json", boom)
    req = StartCustomRequest(
        title="Truyện thử",
        genre="tham_tu",
        protagonist=ProtagonistProfile(name="An", role="Thám tử", personality="Lạnh lùng", flaw="Đa nghi"),
        worldSetting="Một chuyến tàu đêm qua đèo",
        goal="Tìm ra hung thủ",
    )
    opening = CustomOpeningOutput(openingScene="Bạn bước vào khoang tàu khóa trái.")
    assert asyncio.run(gemini_engine.generate_custom_story_outline(req, opening, TARGET, budget_sec=0)) is None


def test_template_outline_still_uses_template_data(monkeypatch):
    from app.modules.rpg.domain.seed_stories import load_seed_stories

    captured: dict = {}

    async def fake_call(cfg, **kw):
        captured.update(kw)
        return {"centralConflict": "x", "beats": _BEATS}

    monkeypatch.setattr(gemini_engine, "get_effective_ai_config", lambda *a, **k: _config())
    monkeypatch.setattr(gemini_engine, "_call_json", fake_call)
    template = next(t for t in load_seed_stories() if t.genre == "tham_tu")
    outline = asyncio.run(gemini_engine.generate_story_outline(template, TARGET))
    assert outline is not None
    assert template.worldPrompt in captured["contents"]
    assert template.openingScene in captured["contents"]
    # Dàn ý mẫu cũng phải theo nhịp lộ theo mốc: mốc giữa truyện chưa được lộ hung thủ.
    assert "=== NHỊP LỘ BÍ MẬT THEO MỐC ===" in captured["contents"]
    assert "  + midpoint và dark_moment: " + GENRE_STYLES["tham_tu"].phase_notes[1] in captured["contents"]


# --- Nhịp lộ theo mốc của dàn ý -----------------------------------------------------


def test_outline_pacing_maps_phases_to_beats():
    text = genre_outline_pacing("tham_tu")
    notes = GENRE_STYLES["tham_tu"].phase_notes
    assert text.splitlines() == [
        "Trinh thám · Phá án:",
        f"  + inciting: {notes[0]}",
        f"  + midpoint và dark_moment: {notes[1]}",
        f"  + climax: {notes[2]}",
    ]
    assert genre_outline_pacing("tu_tien") == ""


def test_midpoint_note_forbids_cornering_the_culprit():
    assert "chưa bị dồn tới mức bỏ trốn, tự thú hay bị bắt" in GENRE_STYLES["tham_tu"].phase_notes[1]


def test_custom_opening_outline_follows_beat_pacing(monkeypatch):
    contents = _opening_prompt(monkeypatch, "tham_tu")
    assert "Không mốc nào trước climax được để lộ trọn bí mật cốt lõi" in contents
    assert genre_outline_pacing("tham_tu") in contents
    assert "Không mốc nào trước climax" not in _opening_prompt(monkeypatch, "tu_tien")


def test_system_prompt_keeps_key_steps_for_player_and_facts_consistent():
    text = gemini_engine.build_system_instruction(_session("tham_tu", 5))
    assert "NPC KHÔNG LÀM THAY NGƯỜI CHƠI" in text
    assert "LỜI NPC KHỚP SỰ THẬT ẨN" in text
    assert "Lượt mới luôn bắt đầu ở nơi lượt trước kết thúc" in text


def test_choices_must_be_grounded_in_what_the_player_has_seen():
    text = gemini_engine.build_system_instruction(_session("tham_tu", 5))
    assert "LỰA CHỌN CHỈ DỰA TRÊN ĐIỀU NGƯỜI CHƠI ĐÃ THẤY" in text
    assert "PHẢI được ghi đúng tên vào inventoryRemove" in text


def test_turn_input_ends_with_choice_and_inventory_check_except_on_ending():
    mid = gemini_engine.build_turn_user_input(_session("tham_tu", 5), [], "Hỏi bà quản gia")
    assert mid.endswith(gemini_engine._CHOICE_CHECK)
    ending = gemini_engine.build_turn_user_input(_session("tham_tu", TARGET - 1), [], "Buộc tội")
    assert gemini_engine._CHOICE_CHECK not in ending


# --- Chia đoạn mở màn ---------------------------------------------------------------

_ONE_BLOCK = (
    "Bạn đứng trong khoang giường nằm số bốn, mùi sắt gỉ trộn lẫn với nước hoa rẻ tiền. "
    "Người đàn ông mặc vest xám nằm sấp trên giường dưới, cửa khoang khóa trái từ bên trong. "
    "Bạn cúi xuống, ngón tay lướt qua mép cửa sổ: lớp bụi than bị lau sạch một mảng. "
    "Ngoài hành lang, giọng trưởng tàu run run vọng vào: “Cháy!” ông ta hét lên rồi im bặt. "
    "Bạn đứng dậy, kéo thẳng cổ tay áo, đếm trong đầu năm hành khách và một nhân viên phục vụ."
)


def test_one_block_opening_is_split_into_three_paragraphs():
    result = split_into_paragraphs(_ONE_BLOCK)
    paragraphs = result.split("\n\n")
    assert len(paragraphs) == 3
    assert " ".join(paragraphs) == _ONE_BLOCK
    assert all(not p.startswith("ông ta") for p in paragraphs)


def test_split_never_breaks_inside_dialogue():
    text = (
        "Đoàn tàu rung lên từng nhịp khi băng qua đèo, bóng tối ngoài cửa sổ đặc quánh như mực. "
        "Một tiếng hét vang lên từ khoang số bảy: “Có người chết! Cứu với! Ai đó giúp tôi!” "
        "Bạn lao tới, cửa khoang khóa trái từ bên trong, phải phá then mới mở được. "
        "Trên giường, một người đàn ông mặc vest nằm bất động, miệng sùi bọt mép. "
        "Bạn nhìn đồng hồ: một giờ hai mươi phút sáng, tàu còn hơn hai tiếng nữa mới tới ga."
    )
    paragraphs = split_into_paragraphs(text).split("\n\n")
    assert len(paragraphs) == 3
    for p in paragraphs:
        assert p.count("“") == p.count("”")


def test_split_keeps_existing_breaks_and_short_text():
    already = "Đoạn một.\n\nĐoạn hai."
    assert split_into_paragraphs(already) == already
    assert split_into_paragraphs("Một câu ngắn. Câu nữa.") == "Một câu ngắn. Câu nữa."


def test_opening_output_splits_scene():
    opening = CustomOpeningOutput(openingScene=_ONE_BLOCK)
    assert opening.openingScene.count("\n\n") == 2
