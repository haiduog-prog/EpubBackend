"""Ký ức dạng sổ cái: code tự ghép phần mới của lượt vào ký ức cũ; trần cộng chỉ số phụ."""
from __future__ import annotations

from app.modules.rpg.domain.rules import (
    MAX_MEMORY_SUMMARY_LEN,
    MEMORY_SECTION_LABELS,
    apply_turn_state_update,
    format_memory_sections,
    merge_memory,
    parse_memory_sections,
)
from app.modules.rpg.schemas import (
    TURN_OUTPUT_JSON_SCHEMA,
    RawMemoryUpdate,
    RawStatDelta,
    StatItem,
    TurnOutput,
)

NARRATIVE = "Bạn bước vào căn phòng tối, mùi ẩm mốc xộc lên."

CLUES = [
    "Chìa khóa gỉ nằm trong ngăn bàn của bà chủ trọ",
    "Ông Tư thấy một người lạ đứng trước cổng lúc nửa đêm",
    "Vết bùn đỏ trên giày của quản gia khớp với vườn sau",
    "Cô Lan biết bức thư bị xé mất một nửa",
    "Cánh cửa tầng hầm bị khóa từ bên trong",
    "Đồng hồ trong phòng khách dừng lúc ba giờ mười",
    "Bà chủ trọ nói dối về chuyến đi chợ hôm qua",
    "Có mùi thuốc sát trùng ở hành lang tầng hai",
    "Cậu bé giữ cổng nghe thấy tiếng cãi vã trong thư phòng",
    "Tấm bản đồ cũ đánh dấu một căn phòng không có trong sơ đồ",
]


def _memory(time_note="Chiều tối ngày thứ nhất.", goals="Tìm ra kẻ lấy bức thư", clues="", events=""):
    return format_memory_sections(
        {
            MEMORY_SECTION_LABELS[0]: time_note,
            MEMORY_SECTION_LABELS[1]: goals,
            MEMORY_SECTION_LABELS[2]: clues,
            MEMORY_SECTION_LABELS[3]: events,
        }
    )


def _turn(**kwargs) -> TurnOutput:
    return TurnOutput(narrative=NARRATIVE, choices=["A", "B", "C"], **kwargs)


def _apply(prev: str, out: TurnOutput) -> str:
    return apply_turn_state_update([], [], [], out, next_turn_number=2, target_turns=20, previous_memory_summary=prev).sanitized_memory


def test_new_clue_keeps_all_old_clues():
    prev = _memory(clues="; ".join(CLUES), events="Bạn đến trọ.")
    out = merge_memory(prev, RawMemoryUpdate(newClues=["Người lạ đi khập khiễng về phía nhà kho"]))
    sections = parse_memory_sections(out)
    clue_items = [c.strip() for c in sections[MEMORY_SECTION_LABELS[2]].split(";")]
    for clue in CLUES:
        assert clue in clue_items
    assert "Người lạ đi khập khiễng về phía nhà kho" in clue_items
    assert len(clue_items) == 11


def test_empty_update_keeps_previous_memory():
    prev = _memory(clues="a rất dài một chút", events="Sự kiện một.")
    assert merge_memory(prev, RawMemoryUpdate()) == prev
    assert _apply(prev, _turn()) == prev


def test_legacy_summary_never_overwrites_previous():
    prev = _memory(clues="Manh mối cũ khá dài", events="Sự kiện cũ.")
    assert _apply(prev, _turn(updatedMemorySummary="Bản viết lại cắt xén")) == prev


def test_legacy_summary_used_only_when_previous_empty():
    assert _apply("", _turn(updatedMemorySummary="Bản tóm tắt đầu")) == "Bản tóm tắt đầu"


def test_legacy_free_text_preserved_under_events():
    sections = parse_memory_sections("Chỉ là văn bản cũ không nhãn.")
    assert sections[MEMORY_SECTION_LABELS[3]] == "Chỉ là văn bản cũ không nhãn."
    assert sections[MEMORY_SECTION_LABELS[0]] == ""
    out = merge_memory("Chỉ là văn bản cũ không nhãn.", RawMemoryUpdate(event="Có biến mới."))
    assert parse_memory_sections(out)[MEMORY_SECTION_LABELS[3]] == "Chỉ là văn bản cũ không nhãn. Có biến mới."


def test_parse_any_order_multiline():
    text = f"{MEMORY_SECTION_LABELS[3]} Một.\nHai.\n{MEMORY_SECTION_LABELS[0]} Sáng sớm."
    s = parse_memory_sections(text)
    assert s[MEMORY_SECTION_LABELS[0]] == "Sáng sớm."
    assert s[MEMORY_SECTION_LABELS[3]] == "Một.\nHai."
    assert s[MEMORY_SECTION_LABELS[1]] == ""


def test_completed_goal_removed_but_never_first():
    prev = _memory(goals="Tìm ra kẻ lấy bức thư; Mở được cánh cửa tầng hầm; Hỏi chuyện ông Tư")
    out = merge_memory(prev, RawMemoryUpdate(completedGoals=["Mở được cánh cửa tầng hầm", "Tìm ra kẻ lấy bức thư"]))
    goals = parse_memory_sections(out)[MEMORY_SECTION_LABELS[1]]
    assert goals == "Tìm ra kẻ lấy bức thư; Hỏi chuyện ông Tư"


def test_duplicates_not_appended_accent_insensitive():
    prev = _memory(goals="Tìm ra kẻ lấy bức thư", clues="Cánh cửa tầng hầm bị khóa từ bên trong")
    out = merge_memory(
        prev,
        RawMemoryUpdate(
            newGoals=["TIM RA KE LAY BUC THU", "Rời khỏi trang viên"],
            newClues=["cánh cửa tầng hầm bị khóa từ bên trong"],
        ),
    )
    s = parse_memory_sections(out)
    assert s[MEMORY_SECTION_LABELS[1]] == "Tìm ra kẻ lấy bức thư; Rời khỏi trang viên"
    assert s[MEMORY_SECTION_LABELS[2]] == "Cánh cửa tầng hầm bị khóa từ bên trong"


def test_more_detailed_clue_replaces_shorter_one_in_place():
    prev = _memory(clues="Mẩu giấy ghi 89-CC-04; Cánh cửa tầng hầm bị khóa từ bên trong")
    out = merge_memory(
        prev,
        RawMemoryUpdate(newClues=["Mẩu giấy ghi 89-CC-04 là mã hồ sơ vụ sập cầu năm 1989"]),
    )
    s = parse_memory_sections(out)
    assert s[MEMORY_SECTION_LABELS[2]] == (
        "Mẩu giấy ghi 89-CC-04 là mã hồ sơ vụ sập cầu năm 1989; Cánh cửa tầng hầm bị khóa từ bên trong"
    )


def test_story_time_replaced_and_event_gets_punctuation():
    prev = _memory(events="Bạn đến trọ.")
    out = merge_memory(prev, RawMemoryUpdate(storyTime="Nửa đêm", event="Bạn tìm thấy chìa khóa"))
    s = parse_memory_sections(out)
    assert s[MEMORY_SECTION_LABELS[0]] == "Nửa đêm"
    assert s[MEMORY_SECTION_LABELS[3]] == "Bạn đến trọ. Bạn tìm thấy chìa khóa."
    assert out.splitlines()[0] == "Giờ trong truyện: Nửa đêm"


def test_over_limit_trims_oldest_events_before_clues():
    events = " ".join(f"Sự kiện số {i} xảy ra trong trang viên cũ." for i in range(40))
    prev = _memory(clues="; ".join(CLUES), events=events)
    limit = len(prev) - 200
    out = merge_memory(prev, RawMemoryUpdate(event="Sự kiện mới nhất."), limit=limit)
    assert len(out) <= limit
    s = parse_memory_sections(out)
    assert s[MEMORY_SECTION_LABELS[2]] == "; ".join(CLUES)
    assert s[MEMORY_SECTION_LABELS[3]].endswith("Sự kiện mới nhất.")
    assert "Sự kiện số 0 " not in s[MEMORY_SECTION_LABELS[3]]


def test_over_limit_trims_oldest_clues_only_when_needed():
    prev = _memory(clues="; ".join(CLUES), events="Bạn đến trọ. Bạn nghe tiếng động.")
    limit = len(prev) - 150
    out = merge_memory(prev, RawMemoryUpdate(newClues=["Manh mối mới nhất của lượt này"]), limit=limit)
    assert len(out) <= limit
    positions = [out.index(label) for label in MEMORY_SECTION_LABELS]
    assert positions == sorted(positions)
    clues = parse_memory_sections(out)[MEMORY_SECTION_LABELS[2]]
    assert CLUES[0] not in clues
    assert "Manh mối mới nhất của lượt này" in clues
    assert CLUES[-1] in clues
    assert "Bạn nghe tiếng động." in out


def test_default_limit_raised():
    assert MAX_MEMORY_SUMMARY_LEN == 4000


def test_schema_requires_memory_update():
    props = TURN_OUTPUT_JSON_SCHEMA["properties"]
    assert "updatedMemorySummary" not in props
    assert "updatedMemorySummary" not in TURN_OUTPUT_JSON_SCHEMA["required"]
    assert "memoryUpdate" in TURN_OUTPUT_JSON_SCHEMA["required"]
    mu = props["memoryUpdate"]
    assert set(mu["required"]) == {"storyTime", "newGoals", "completedGoals", "newClues", "event"}


def test_raw_memory_update_is_forgiving():
    u = RawMemoryUpdate.model_validate(
        {"storyTime": 5, "newGoals": "x", "newClues": ["a; b", "", 3, " c "] + ["d"] * 10, "event": None}
    )
    assert u.storyTime == "" and u.newGoals == [] and u.event == ""
    assert u.newClues[0] == "a, b"
    assert len(u.newClues) == 5
    assert TurnOutput(narrative=NARRATIVE, memoryUpdate="oops").memoryUpdate == RawMemoryUpdate()


def test_system_instruction_mentions_memory_update():
    from app.modules.rpg.infrastructure import gemini_engine
    from app.modules.rpg.schemas import PlaySessionInternal, ProtagonistProfile

    session = PlaySessionInternal(
        id="s-led",
        templateId=None,
        title="Truyện thử",
        genre="kinh_di",
        readingStyle="medium",
        protagonist=ProtagonistProfile(name="An Test", role="Sinh viên", personality="Bình tĩnh", flaw="Hay quên"),
        stats=[StatItem(key="sinh_luc", label="Sinh Lực", value=80, max=100, isKey=True)],
        inventory=[],
        npcs=[],
        memorySummary="Giờ trong truyện: 01:55",
        status="ongoing",
        turnCount=3,
        updatedAt=0,
        ownerId="owner-led",
        worldPrompt="Luật thử",
    )
    text = gemini_engine.build_system_instruction(session)
    assert "memoryUpdate" in text
    assert "updatedMemorySummary" not in text
    assert "CHỈ SỐ KHÔNG PHẢI PHẦN THƯỞNG MỖI LƯỢT" in text


def _stat_apply(value: int, delta: int, *, key: bool = False) -> list:
    stats = [
        StatItem(key="sinh_luc", label="Sinh Lực", value=80, max=100, isKey=True),
        StatItem(key="tri_tue", label="Trí Tuệ", value=value, max=100, isKey=False),
    ]
    if key:
        stats = [StatItem(key="tri_tue", label="Trí Tuệ", value=value, max=100, isKey=True)]
    out = _turn(statDeltas=[RawStatDelta(key="tri_tue", delta=delta, reason="thử")])
    applied = apply_turn_state_update(stats, [], [], out, next_turn_number=2, target_turns=20)
    return applied.state_diff.statDeltas


def test_stat_cap_non_key_large_gain_capped_to_five():
    d = _stat_apply(50, 12)
    assert d[0].delta == 5


def test_stat_cap_halved_near_max():
    assert _stat_apply(85, 5)[0].delta == 2


def test_stat_cap_near_max_small_gain_dropped():
    assert _stat_apply(95, 3) == []


def test_stat_cap_near_max_big_gain_is_one():
    assert _stat_apply(95, 4)[0].delta == 1


def test_stat_cap_does_not_touch_negative_or_key():
    assert _stat_apply(50, -15)[0].delta == -15
    assert _stat_apply(50, 15, key=True)[0].delta == 15


# --- Chữ giữ chỗ, mục tiêu, nhãn ---------------------------------------------------------


def test_placeholder_items_dropped_on_merge():
    prev = _memory(goals="(chưa rõ)", clues="(chưa có)")
    out = merge_memory(prev, RawMemoryUpdate(newGoals=["Tìm ra kẻ giết ông chủ"], newClues=["Mẩu giấy ghi số 89"]))
    s = parse_memory_sections(out)
    assert s[MEMORY_SECTION_LABELS[1]] == "Tìm ra kẻ giết ông chủ"
    assert s[MEMORY_SECTION_LABELS[2]] == "Mẩu giấy ghi số 89"
    assert "(chưa" not in out


def test_short_done_text_does_not_remove_several_goals():
    prev = _memory(goals="Tìm ra kẻ lấy bức thư; Hỏi chuyện ông Tư; Hỏi chuyện cô Lan")
    out = merge_memory(prev, RawMemoryUpdate(completedGoals=["Hỏi chuyện"]))
    goals = parse_memory_sections(out)[MEMORY_SECTION_LABELS[1]]
    assert goals == "Tìm ra kẻ lấy bức thư; Hỏi chuyện ông Tư; Hỏi chuyện cô Lan"


def test_completed_goal_restated_with_more_detail_is_removed():
    prev = _memory(goals="Tìm ra kẻ lấy bức thư; Hỏi chuyện ông Tư")
    out = merge_memory(prev, RawMemoryUpdate(completedGoals=["Đã hỏi chuyện ông Tư và biết ông nói dối"]))
    goals = parse_memory_sections(out)[MEMORY_SECTION_LABELS[1]]
    assert goals == "Tìm ra kẻ lấy bức thư"


def test_many_long_goals_keep_all_labels_and_cap():
    from app.modules.rpg.domain.rules import MAX_ACTIVE_GOALS

    goals = "; ".join(f"Mục tiêu số {i} " + "rất dài " * 40 for i in range(80))
    out = merge_memory(_memory(goals=goals), RawMemoryUpdate(event="Có biến mới."))
    assert len(out) <= MAX_MEMORY_SUMMARY_LEN
    for label in MEMORY_SECTION_LABELS:
        assert label in out
    parsed = parse_memory_sections(out)
    items = [g for g in parsed[MEMORY_SECTION_LABELS[1]].split("; ") if g]
    assert items[0].startswith("Mục tiêu số 0 ")
    assert len(items) <= MAX_ACTIVE_GOALS


def test_huge_single_clue_and_event_are_shortened_keeping_labels():
    huge = "từ " * 3000
    out = merge_memory(_memory(), RawMemoryUpdate(newClues=[huge], event=huge))
    assert len(out) <= MAX_MEMORY_SUMMARY_LEN
    lines = out.split("\n")
    assert [ln.split(":")[0] + ":" for ln in lines] == list(MEMORY_SECTION_LABELS)
    assert "…" in out


def test_label_mid_sentence_is_not_a_section_and_preamble_kept():
    s = parse_memory_sections(
        "Ghi chú mở đầu quan trọng.\nDiễn biến chính: Bạn nghe ai đó nói Giờ trong truyện: không rõ."
    )
    assert s[MEMORY_SECTION_LABELS[0]] == ""
    events = s[MEMORY_SECTION_LABELS[3]]
    assert "Ghi chú mở đầu quan trọng." in events
    assert "Bạn nghe ai đó nói Giờ trong truyện: không rõ." in events


def test_legacy_inline_format_still_parses():
    s = parse_memory_sections(
        "Giờ trong truyện: Đêm Giao thừa. Mục tiêu đang theo đuổi: Bảo toàn dải phim. "
        "Manh mối & ai biết gì: mẩu giấy; dải phim. Diễn biến chính: Bạn vào nhà."
    )
    assert s[MEMORY_SECTION_LABELS[0]] == "Đêm Giao thừa."
    assert s[MEMORY_SECTION_LABELS[1]] == "Bảo toàn dải phim."
    assert s[MEMORY_SECTION_LABELS[2]] == "mẩu giấy; dải phim."
    assert s[MEMORY_SECTION_LABELS[3]] == "Bạn vào nhà."


# --- Vòng 2: ranh giới từ, nhận nhãn linh hoạt, trung hòa nhãn, chữ giữ chỗ ---

L_TIME, L_GOAL, L_CLUE, L_EVENT = MEMORY_SECTION_LABELS


def test_goal_not_removed_by_similar_completed_goal():
    prev = f"{L_TIME} Đêm\n{L_GOAL} Tìm hung thủ; Hỏi chuyện ông Tư\n{L_CLUE} x\n{L_EVENT} y."
    out = parse_memory_sections(merge_memory(prev, RawMemoryUpdate(completedGoals=["Hỏi chuyện ông Tuấn"])))
    assert "Hỏi chuyện ông Tư" in out[L_GOAL]


def test_goal_with_number_not_removed_by_longer_number():
    prev = f"{L_GOAL} Tìm hung thủ; Mở két sắt phòng 2"
    out = parse_memory_sections(merge_memory(prev, RawMemoryUpdate(completedGoals=["Mở két sắt phòng 21"])))
    assert "Mở két sắt phòng 2" in out[L_GOAL]


def test_clue_with_number_not_replaced_by_longer_number():
    prev = f"{L_CLUE} Mẩu giấy ghi số 8"
    out = parse_memory_sections(merge_memory(prev, RawMemoryUpdate(newClues=["Mẩu giấy ghi số 89"])))
    assert out[L_CLUE] == "Mẩu giấy ghi số 8; Mẩu giấy ghi số 89"


def _check_four(sections):
    assert sections[L_TIME] == "Nửa đêm"
    assert sections[L_GOAL] == "Tìm thư"
    assert sections[L_CLUE] == "mẩu giấy"
    assert sections[L_EVENT] == "Bạn vào nhà."


def test_indented_labels_parse_and_merge_keeps_sections():
    text = "Giờ trong truyện: Nửa đêm\n   Mục tiêu đang theo đuổi: Tìm thư\n   Manh mối & ai biết gì: mẩu giấy\n   Diễn biến chính: Bạn vào nhà."
    _check_four(parse_memory_sections(text))
    merged = parse_memory_sections(merge_memory(text, RawMemoryUpdate(storyTime="Rạng sáng")))
    assert merged[L_TIME] == "Rạng sáng"
    assert merged[L_GOAL] == "Tìm thư" and merged[L_CLUE] == "mẩu giấy" and merged[L_EVENT] == "Bạn vào nhà."


def test_one_line_comma_semicolon_separated_labels():
    text = "Giờ trong truyện: Nửa đêm, Mục tiêu đang theo đuổi: Tìm thư; Manh mối & ai biết gì: mẩu giấy; Diễn biến chính: Bạn vào nhà."
    _check_four(parse_memory_sections(text))
    merged = parse_memory_sections(merge_memory(text, RawMemoryUpdate(storyTime="Rạng sáng")))
    assert merged[L_GOAL] == "Tìm thư" and merged[L_CLUE] == "mẩu giấy" and merged[L_EVENT] == "Bạn vào nhà."


def test_bullet_labels_parse():
    text = "- Giờ trong truyện: Nửa đêm\n- Mục tiêu đang theo đuổi: Tìm thư\n* Manh mối & ai biết gì: mẩu giấy\n1. Diễn biến chính: Bạn vào nhà."
    _check_four(parse_memory_sections(text))
    merged = parse_memory_sections(merge_memory(text, RawMemoryUpdate(storyTime="Rạng sáng")))
    assert merged[L_GOAL] == "Tìm thư" and merged[L_CLUE] == "mẩu giấy" and merged[L_EVENT] == "Bạn vào nhà."


def test_mid_sentence_label_still_rejected():
    sections = parse_memory_sections("Bạn nghe ai đó nói Giờ trong truyện: không rõ.")
    assert sections[L_TIME] == ""
    assert "Giờ trong truyện" in sections[L_EVENT]


def test_labels_in_new_values_are_neutralised():
    prev = f"{L_TIME} Đêm\n{L_GOAL} Tìm thư\n{L_CLUE} a\n{L_EVENT} b."
    out = merge_memory(
        prev,
        RawMemoryUpdate(
            storyTime="Sáng. Diễn biến chính: tạm",
            newGoals=["Đọc nhật ký. Manh mối & ai biết gì: trang cuối"],
        ),
    )
    sections = parse_memory_sections(out)
    assert sections[L_TIME] == "Sáng. Diễn biến chính - tạm"
    assert sections[L_GOAL] == "Tìm thư; Đọc nhật ký. Manh mối & ai biết gì - trang cuối"
    assert sections[L_CLUE] == "a" and sections[L_EVENT] == "b."


def test_parenthesised_real_clue_kept_placeholder_dropped():
    prev = f"{L_CLUE} (Lời khai bà chủ trọ mâu thuẫn); (chưa rõ)"
    out = parse_memory_sections(merge_memory(prev, RawMemoryUpdate(newGoals=["(chưa rõ)"], newClues=["(không có)"], event="x")))
    assert out[L_GOAL] == ""
    assert out[L_CLUE] == "(Lời khai bà chủ trọ mâu thuẫn)"
