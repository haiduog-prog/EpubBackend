"""Hồ sơ vụ án: kiểm tra của code, che hung thủ theo chặng và sinh hồ sơ có gọi lại (không gọi AI thật)."""

from __future__ import annotations

import asyncio

from app.modules.rpg.domain.case_file import (
    case_block,
    case_file_errors,
    clearable_count,
    mentions_person,
    outline_for_turn,
    world_for_turn,
)
from app.modules.rpg.domain.story_arc import beat_turns
from app.modules.rpg.infrastructure import gemini_engine
from app.modules.rpg.infrastructure.ai_config import EffectiveAiConfig
from app.modules.rpg.schemas import (
    CaseFile,
    CustomOpeningOutput,
    NpcRelation,
    PlaySessionInternal,
    ProtagonistProfile,
    StatItem,
    StoryOutline,
)

TARGET = 15
BEATS = beat_turns(TARGET)
EARLY = 3
MID = BEATS["midpoint"]
DARK = BEATS["dark_moment"]
LATE = DARK + 1

WORLD_FULL = (
    "Tổng biên tập bị đầu độc trong phòng tối. Kẻ ra tay là Tống Khải để bịt loạt bài điều tra."
    "\n\nMỤC TIÊU CỦA NGƯỜI CHƠI (công khai — người chơi đã biết từ đầu, không phải bí mật): Tìm ra sự thật"
)
WORLD_EARLY = (
    "Tổng biên tập chết trong phòng tối rửa ảnh đêm giao thừa. Chìa khóa phòng tối do phó tổng biên tập Tống Khải và "
    "trưởng ban lưu trữ Nguyễn Thị Thảo giữ. Thủ quỹ Lâm Văn Lợi mới mua bình thuốc định hình."
)


def _case(**overrides) -> CaseFile:
    data = {
        "culprit": "Tống Khải",
        "method": "Dung môi độc trộn vào bình thuốc định hình.",
        "truth": "Khải sợ loạt bài vạch trần vụ sập cầu nên ra tay lúc 23 giờ 30.",
        "suspects": [
            {
                "name": "Phó tổng biên tập Tống Khải",
                "role": "Phó tổng biên tập",
                "motive": "Muốn ghế tổng biên tập.",
                "cover": "Nợ tiền nhà thầu cũ.",
                "alibi": "Nói ở phòng họp tới nửa đêm.",
                "misleadingClue": "Giữ một chìa khóa phòng tối.",
                "clearedBy": "",
            },
            {
                "name": "Lâm Văn Lợi",
                "role": "Thủ quỹ",
                "motive": "Sắp bị tố biển thủ.",
                "cover": "Nợ cờ bạc.",
                "alibi": "Nói đi mua pháo hoa.",
                "misleadingClue": "Là người mua bình thuốc mới.",
                "clearedBy": "Biên lai quán cà phê có giờ 23 giờ 20.",
            },
            {
                "name": "Nguyễn Thị Thảo",
                "role": "Trưởng ban lưu trữ",
                "motive": "Bị dọa sa thải.",
                "cover": "Bán tài liệu cũ.",
                "alibi": "Nói ở kho tầng hầm.",
                "misleadingClue": "Giữ chìa khóa phòng tối còn lại.",
                "clearedBy": "Sổ trực bảo vệ ghi bà rời tòa soạn lúc 22 giờ.",
            },
        ],
        "clues": [
            {
                "clue": "Vết xước trên nút chai dung môi.",
                "location": "kệ hóa chất phòng tối",
                "matches": ["Tống Khải", "Nguyễn Thị Thảo"],
                "decisiveDetail": "Vết xước khớp chiếc nhẫn kim loại.",
            },
            {
                "clue": "Dấu giày dính hóa chất trên cầu thang.",
                "location": "cầu thang sau",
                "matches": ["Tống Khải", "Lâm Văn Lợi"],
                "decisiveDetail": "Đế giày có vết khâu tay chỉ một đôi trong tòa soạn có.",
            },
        ],
        "worldEarly": WORLD_EARLY,
    }
    data.update(overrides)
    return CaseFile.model_validate(data)


def _outline(case: CaseFile | None = None) -> StoryOutline:
    return StoryOutline(
        centralConflict="Một vụ đầu độc bị che thành tai nạn.",
        antagonist="Tống Khải, kẻ đầu độc tổng biên tập.",
        beats=[
            {"key": "inciting", "summary": "Phát hiện thi thể trong phòng tối."},
            {"key": "midpoint", "summary": "Chứng cứ loại thủ quỹ."},
            {"key": "dark_moment", "summary": "Tống Khải cho niêm phong phòng tối."},
            {"key": "climax", "summary": "Vạch mặt hung thủ ở bàn in."},
        ],
        victoryEnding="Khải bị bắt.",
        plantedClues=["Nhẫn kim loại của Khải.", "Bình thuốc mới."],
        hiddenFacts=["Thảo bán tài liệu cũ."],
        caseFile=case or _case(),
    )


def _session(turn_count: int, outline: StoryOutline | None) -> PlaySessionInternal:
    return PlaySessionInternal(
        id="s-case",
        templateId=None,
        title="Truyện thử",
        genre="tham_tu",
        readingStyle="medium",
        protagonist=ProtagonistProfile(name="An", role="Phóng viên", personality="Gan dạ", flaw="Cố chấp"),
        stats=[StatItem(key="sinh_luc", label="Sinh Lực", value=80, max=100, isKey=True)],
        inventory=[],
        npcs=[],
        memorySummary="",
        status="ongoing",
        turnCount=turn_count,
        updatedAt=0,
        ownerId="owner-case",
        worldPrompt=WORLD_FULL,
        targetTurns=TARGET,
        storyOutline=outline,
    )


def _config() -> EffectiveAiConfig:
    return EffectiveAiConfig(
        api_key="k", model="m", source="env", ai_mode="gemini", has_api_key=True, masked_key=None, provider="gemini"
    )


# --- Nhận ra tên người ----------------------------------------------------------------


def test_mentions_person_by_full_core_or_given_name():
    name = "Phó tổng biên tập Tống Khải"
    assert mentions_person("Ông Tống Khải ra lệnh niêm phong.", name)
    assert mentions_person("Khải đứng chắn cửa.", name)
    assert not mentions_person("Lời khai của bảo vệ không khớp.", name)


def test_given_name_shared_by_two_people_needs_more_than_given_name():
    assert not mentions_person("Minh bước vào.", "Trần Văn Minh", ["Lê Minh"])
    assert mentions_person("Trần Văn Minh bước vào.", "Trần Văn Minh", ["Lê Minh"])


# --- Kiểm tra hồ sơ --------------------------------------------------------------------


def test_valid_case_has_no_errors():
    assert case_file_errors(_case()) == []


def test_culprit_must_be_one_of_the_suspects():
    errors = case_file_errors(_case(culprit="Người lạ"))
    assert any("culprit" in e for e in errors)


def test_needs_two_false_suspects():
    case = _case()
    case.suspects = case.suspects[:2]
    assert any("ít nhất 2 nghi phạm giả" in e for e in case_file_errors(case))


def test_false_suspect_needs_clearing_evidence():
    case = _case()
    case.suspects[1].clearedBy = ""
    assert any("Lâm Văn Lợi thiếu clearedBy" in e for e in case_file_errors(case))


def test_clue_must_match_culprit_and_someone_else():
    case = _case()
    case.clues[0].matches = ["Nguyễn Thị Thảo", "Lâm Văn Lợi"]
    assert any("Manh mối 1: matches phải gồm hung thủ" in e for e in case_file_errors(case))
    case.clues[0].matches = ["Tống Khải"]
    assert any("Manh mối 1: matches phải gồm hung thủ" in e for e in case_file_errors(case))


def test_clue_text_must_not_name_the_culprit():
    case = _case()
    case.clues[0].clue = "Vết xước khớp nhẫn của Khải."
    assert any("không được nêu tên hung thủ" in e for e in case_file_errors(case))


def test_world_early_must_not_tie_culprit_to_the_crime():
    errors = case_file_errors(_case(worldEarly=WORLD_EARLY + " Chính Tống Khải đã đầu độc ông."))
    assert any("worldEarly có câu nối hung thủ" in e for e in errors)


def test_world_early_must_not_name_culprit_by_unique_role_either():
    errors = case_file_errors(_case(worldEarly=WORLD_EARLY + " Phó tổng biên tập đã trộn dung môi để đầu độc ông."))
    assert any("worldEarly có câu nối hung thủ" in e for e in errors)


def test_world_early_cannot_drop_most_of_the_world_rules():
    errors = case_file_errors(_case(), world_prompt="x" * (len(WORLD_EARLY) * 3))
    assert any("worldEarly quá ngắn" in e for e in errors)
    assert case_file_errors(_case(), world_prompt=WORLD_FULL) == []


def test_world_early_may_name_culprit_in_neutral_facts():
    assert case_file_errors(_case(worldEarly=WORLD_EARLY + " Khải giữ một chìa khóa.")) == []


# --- Che hung thủ theo chặng -------------------------------------------------------------


def test_outline_hides_culprit_parts_before_reveal():
    early = outline_for_turn(_outline(), EARLY, TARGET)
    assert early.antagonist == "" and early.victoryEnding == "" and early.caseFile is None
    assert early.beat("dark_moment").summary == ""  # nêu tên Tống Khải
    assert early.beat("climax").summary == ""
    assert early.beat("midpoint").summary == "Chứng cứ loại thủ quỹ."
    assert early.plantedClues == ["Bình thuốc mới."]
    assert early.hiddenFacts == ["Thảo bán tài liệu cũ."]


def test_outline_is_whole_after_reveal_and_without_case_file():
    outline = _outline()
    assert outline_for_turn(outline, LATE, TARGET) is outline
    plain = outline.model_copy(update={"caseFile": None})
    assert outline_for_turn(plain, EARLY, TARGET) is plain


def test_world_uses_redacted_version_before_reveal_and_keeps_public_goal():
    early = world_for_turn(WORLD_FULL, _outline(), EARLY, TARGET)
    assert "Kẻ ra tay" not in early
    assert early.startswith(WORLD_EARLY)
    assert early.endswith("Tìm ra sự thật")
    assert world_for_turn(WORLD_FULL, _outline(), LATE, TARGET) == WORLD_FULL


def test_clearing_grows_from_midpoint_and_keeps_one_false_suspect_until_reveal():
    assert clearable_count(3, EARLY, TARGET) == 0
    assert clearable_count(3, MID, TARGET) == 1
    assert clearable_count(3, DARK, TARGET) == 2
    assert clearable_count(2, DARK, TARGET) == 1
    assert clearable_count(3, LATE, TARGET) == 3


def test_early_case_block_never_marks_the_culprit():
    text = case_block(_outline(), EARLY, TARGET, "s-case")
    assert "Hung thủ:" not in text and "chi tiết quyết định" not in text
    assert "khớp với:" not in text  # mọi manh mối thật đều khớp hung thủ
    assert "Vết xước khớp chiếc nhẫn" not in text
    assert "chứng cứ loại người này" not in text
    for name in ("Phó tổng biên tập Tống Khải", "Lâm Văn Lợi", "Nguyễn Thị Thảo"):
        assert name in text
    assert case_block(_outline(), EARLY, TARGET, "s-case") == text  # thứ tự ổn định giữa các lượt


def test_midpoint_case_block_allows_clearing_one_false_suspect():
    text = case_block(_outline(), MID, TARGET, "s-case")
    assert "- Lâm Văn Lợi: Biên lai quán cà phê" in text
    assert "Tiết lộ của mốc giữa truyện nên là chứng cứ loại Lâm Văn Lợi." in text
    assert "Sổ trực bảo vệ" not in text
    tail = text.splitlines()[-1]
    assert "Lâm Văn Lợi" not in tail and "Tống Khải" in tail and "Nguyễn Thị Thảo" in tail


def test_late_case_block_reveals_culprit_and_decisive_details():
    text = case_block(_outline(), LATE, TARGET, "s-case")
    assert "Hung thủ: Phó tổng biên tập Tống Khải." in text
    assert "Vết xước khớp chiếc nhẫn kim loại." in text


def test_turn_input_before_reveal_contains_no_answer():
    text = gemini_engine.build_turn_user_input(_session(EARLY - 1, _outline()), [], "Hỏi bảo vệ")
    assert "Kẻ ra tay là Tống Khải" not in text
    assert "kẻ đầu độc tổng biên tập" not in text
    assert "Hung thủ:" not in text
    assert WORLD_EARLY in text and "Tìm ra sự thật" in text


def test_turn_input_after_reveal_contains_the_answer():
    text = gemini_engine.build_turn_user_input(_session(LATE - 1, _outline()), [], "Hỏi bảo vệ")
    assert "Kẻ ra tay là Tống Khải" in text
    assert "Hung thủ: Phó tổng biên tập Tống Khải." in text


def test_dark_moment_directive_skips_summary_naming_culprit():
    text = gemini_engine.build_turn_user_input(_session(DARK - 1, _outline()), [], "Hỏi bảo vệ")
    assert "LƯỢT MỐC BẮT BUỘC" in text
    assert "Tống Khải cho niêm phong" not in text


# --- Sinh hồ sơ ----------------------------------------------------------------------------


def _generate(monkeypatch, responses: list[dict], genre: str = "tham_tu", outline: StoryOutline | None = None):
    calls: list[str] = []

    async def fake_call(cfg, **kw):
        calls.append(kw["contents"])
        return responses[len(calls) - 1]

    monkeypatch.setattr(gemini_engine, "get_effective_ai_config", lambda *a, **k: _config())
    monkeypatch.setattr(gemini_engine, "_call_json", fake_call)
    case = asyncio.run(
        gemini_engine.generate_case_file(
            label="test",
            genre=genre,
            title="Truyện thử",
            synopsis="Tóm tắt",
            protagonist=ProtagonistProfile(name="An", role="Phóng viên", personality="Gan dạ", flaw="Cố chấp"),
            opening_scene="Bạn đứng trong phòng tối.",
            world_prompt=WORLD_FULL,
            outline=outline if outline is not None else _outline().model_copy(update={"caseFile": None}),
            npcs=[NpcRelation(name="Phó tổng biên tập Tống Khải", role="Phó tổng biên tập")],
        )
    )
    return case, calls


def test_case_file_retries_once_with_the_errors(monkeypatch):
    bad = _case(culprit="Người lạ").model_dump()
    good = _case().model_dump()
    case, calls = _generate(monkeypatch, [bad, good])
    assert case is not None and case.culprit == "Tống Khải"
    assert len(calls) == 2
    assert "=== BẢN TRƯỚC BỊ TỪ CHỐI ===" in calls[1]
    assert "culprit phải là tên của đúng một người" in calls[1]
    assert "- Phó tổng biên tập Tống Khải (Phó tổng biên tập)" in calls[0]


def test_case_file_gives_up_after_two_bad_answers(monkeypatch):
    bad = _case(culprit="Người lạ").model_dump()
    case, calls = _generate(monkeypatch, [bad, bad])
    assert case is None and len(calls) == 2


def test_case_file_only_for_detective_stories(monkeypatch):
    case, calls = _generate(monkeypatch, [], genre="kinh_di")
    assert case is None and calls == []


def test_ai_outlines_never_carry_a_case_file():
    raw = _outline().model_dump()
    opening = CustomOpeningOutput(openingScene="Bạn đứng trong phòng tối rửa ảnh.", storyOutline=raw)
    assert opening.storyOutline is not None and opening.storyOutline.caseFile is None


def test_outline_with_case_file_round_trips_through_json():
    outline = _outline()
    restored = StoryOutline.model_validate_json(outline.model_dump_json())
    assert restored.caseFile == outline.caseFile


def test_given_name_does_not_match_common_words():
    assert not mentions_person("Cửa sổ phía nam bị mở, mọi người đều an toàn.", "Lê Văn Nam")
    assert not mentions_person("Ngày mai sẽ có mưa.", "Trần Thị Mai")
    assert mentions_person("Nam bước vào phòng.", "Lê Văn Nam")
    assert mentions_person("Hôm đó Nam không ở nhà.", "Lê Văn Nam")
    assert mentions_person("Lê Văn Nam bước vào.", "lê văn nam")


def test_given_name_matches_case_insensitive_but_not_common_word():
    assert mentions_person("Nam bước vào.", "LÊ VĂN NAM")
    assert mentions_person("NAM! Chạy đi!", "Lê Văn Nam")
    assert not mentions_person("Cửa sổ phía nam bị mở.", "Lê Văn Nam")
    assert not mentions_person("Ngày mai sẽ có mưa.", "Trần Thị Mai")
    assert mentions_person("Cửa phía nam mở. Rồi Nam bước vào.", "Lê Văn Nam")
