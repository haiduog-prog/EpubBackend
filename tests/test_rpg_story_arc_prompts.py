"""Chỉ thị đạo diễn theo lượt: hồi, mốc đã qua, lượt áp chót và lượt kết (module thuần)."""

from __future__ import annotations

from app.modules.rpg.domain.story_arc import _ACT_DIRECTIVES, _BEAT_DIRECTIVES, beat_turns, directive_for

TARGET = 15


def test_act_one_directive_has_no_closing_question():
    text = _ACT_DIRECTIVES[1]
    assert "câu hỏi" not in text
    assert "tình huống treo" in text


def test_midpoint_directive_leaves_conclusion_to_player():
    assert "kết luận để người chơi tự rút" in _BEAT_DIRECTIVES["midpoint"]
    assert "để người chơi chọn cách đối đầu" in _BEAT_DIRECTIVES["climax"]


def test_passed_beats_listed_after_midpoint():
    beats = beat_turns(TARGET)
    text = directive_for(beats["midpoint"] + 1, TARGET, None)
    assert "Các mốc đã qua: BIẾN CỐ MỞ MÀN, ĐẢO CHIỀU GIỮA TRUYỆN" in text
    assert "KHOẢNH KHẮC ĐEN TỐI" not in text


def test_no_passed_beats_early():
    assert "Các mốc đã qua: (chưa có)" in directive_for(2, TARGET, None)


def test_penultimate_turn_has_deciding_choice():
    assert "bước quyết định" in directive_for(TARGET - 1, TARGET, None)
    assert "bước quyết định" not in directive_for(TARGET - 2, TARGET, None)


def test_ending_directive_builds_on_last_player_action():
    text = directive_for(TARGET, TARGET, None)
    assert "lấy hành động cuối của người chơi" in text
    assert "LƯỢT KẾT BẮT BUỘC" in text
    assert "Các mốc đã qua" not in text


def test_penultimate_choice_relies_on_player_knowledge():
    text = directive_for(TARGET - 1, TARGET, None)
    assert "dựa trên những gì người chơi đã biết" in text
    assert "chưa phát hiện" in text


def test_penultimate_directive_is_genre_neutral():
    text = directive_for(TARGET - 1, TARGET, None)
    assert "nghi phạm giả" not in text and "buộc tội" not in text
    assert "kể cả khi điều người chơi đang tin là sai" in text
