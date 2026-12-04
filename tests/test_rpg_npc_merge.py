"""Gộp NPC khi AI gọi cùng một người bằng tên có hoặc không kèm chức danh (module thuần)."""

from __future__ import annotations

from app.modules.rpg.domain.rules import apply_turn_state_update, find_matching_npc
from app.modules.rpg.schemas import NpcRelation, StatItem, TurnOutput


def _npc(name: str, affinity: int = 0) -> NpcRelation:
    return NpcRelation(name=name, role="Nghi phạm", affinity=affinity, statusNote="")


def test_short_name_matches_npc_with_title():
    npcs = [_npc("Phó tổng biên tập Tống Khải"), _npc("Lợi")]
    assert find_matching_npc(npcs, "Tống Khải") is npcs[0]


def test_titled_name_matches_existing_short_name():
    npcs = [_npc("Tống Khải")]
    assert find_matching_npc(npcs, "Phó tổng biên tập Tống Khải") is npcs[0]


def test_exact_match_ignores_diacritics_and_case():
    npcs = [_npc("Tống Khải")]
    assert find_matching_npc(npcs, "tong khai") is npcs[0]


def test_single_word_name_is_not_merged():
    npcs = [_npc("Trần Minh")]
    assert find_matching_npc(npcs, "Minh") is None


def test_ambiguous_suffix_is_not_merged():
    npcs = [_npc("Bác sĩ Văn Minh"), _npc("Thầy giáo Văn Minh")]
    assert find_matching_npc(npcs, "Văn Minh") is None


def test_different_people_sharing_given_name_stay_apart():
    npcs = [_npc("Nguyễn Văn Minh")]
    assert find_matching_npc(npcs, "Trần Minh") is None


def test_turn_update_merges_titled_name_into_existing_npc():
    output = TurnOutput(
        narrative="Một đoạn truyện đủ dài để hợp lệ.",
        choices=["a", "b", "c"],
        npcUpdates=[{"name": "Tống Khải", "affinityDelta": -10, "role": "Nghi phạm", "statusNote": "Lảng tránh câu hỏi."}],
    )
    applied = apply_turn_state_update(
        [StatItem(key="tinh_tao", label="Tỉnh táo", value=80, max=100, isKey=True)],
        [],
        [_npc("Phó tổng biên tập Tống Khải", affinity=5)],
        output,
        next_turn_number=3,
        target_turns=15,
    )
    assert len(applied.next_npcs) == 1
    merged = applied.next_npcs[0]
    assert merged.name == "Phó tổng biên tập Tống Khải"
    assert merged.affinity == -5
    assert merged.statusNote == "Lảng tránh câu hỏi."
