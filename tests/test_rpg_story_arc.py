from __future__ import annotations

import pytest

from app.modules.rpg.domain.story_arc import (
    STORY_LENGTH_TURNS,
    act_for,
    allowed_statuses,
    beat_turns,
    directive_for,
    effective_target,
)
from app.modules.rpg.schemas import OUTLINE_CLUES_LIMIT, StoryOutline

BEAT_KEYS = ("inciting", "midpoint", "dark_moment", "climax")


def _outline() -> StoryOutline:
    return StoryOutline(
        centralConflict="Xung đột X",
        antagonist="Kẻ Y",
        beats=[{"key": k, "summary": f"Mốc {k}"} for k in BEAT_KEYS],
        victoryEnding="Kết thắng Z",
        tragicEnding="Kết bi W",
        plantedClues=["Manh mối A"],
    )


def test_story_length_turns():
    assert STORY_LENGTH_TURNS == {"short": 15, "medium": 30, "long": 50}


@pytest.mark.parametrize(
    "target,expected",
    [
        (15, {"inciting": 4, "midpoint": 8, "dark_moment": 11, "climax": 14}),
        (30, {"inciting": 8, "midpoint": 15, "dark_moment": 23, "climax": 27}),
        (50, {"inciting": 13, "midpoint": 25, "dark_moment": 38, "climax": 45}),
    ],
)
def test_beat_turns(target, expected):
    assert beat_turns(target) == expected


def test_beat_turns_strictly_increasing_below_target_for_legacy_targets():
    for target in range(30, 120):
        vals = list(beat_turns(target).values())
        assert vals == sorted(set(vals)) and vals[-1] < target


@pytest.mark.parametrize(
    "turn,act",
    [(1, 1), (7, 1), (8, 2), (18, 2), (19, 3), (25, 3), (26, 4), (30, 4), (31, 4)],
)
def test_act_for_30(turn, act):
    assert act_for(turn, 30) == act


def test_allowed_statuses():
    assert allowed_statuses(5, 30) == ("ongoing", "bad_ending")
    assert allowed_statuses(26, 30) == ("ongoing", "bad_ending")
    assert allowed_statuses(27, 30) == ("ongoing", "victory", "bad_ending")
    assert allowed_statuses(30, 30) == ("victory", "bad_ending")
    assert allowed_statuses(31, 30) == ("victory", "bad_ending")


def test_directive_beat_uses_outline_summary_and_ending_is_mandatory():
    o = _outline()
    assert "Mốc midpoint" in directive_for(15, 30, o)
    assert "Mốc midpoint" not in directive_for(14, 30, o)
    assert "Manh mối A" in directive_for(27, 30, o)
    final = directive_for(30, 30, o)
    assert "Kết thắng Z" in final and "Kết bi W" in final and "Xung đột X" in final
    assert directive_for(31, 30, o) == final
    assert directive_for(15, 30, None)
    assert directive_for(30, 30, None)
    assert directive_for(29, 30, None) != directive_for(30, 30, None)


def test_directive_forbids_early_victory_before_climax():
    assert "27" in directive_for(5, 30, None)


def test_effective_target():
    assert effective_target(15, 3) == 15
    assert effective_target(None, 5) == 30
    assert effective_target(None, 45) == 55


def test_story_outline_requires_all_four_beats():
    with pytest.raises(ValueError):
        StoryOutline(
            centralConflict="x",
            antagonist="y",
            beats=[{"key": "inciting", "summary": "a"}],
            victoryEnding="v",
            tragicEnding="t",
            plantedClues=[],
        )


def test_story_outline_requires_central_conflict():
    data = _outline().model_dump()
    data["centralConflict"] = "  "
    with pytest.raises(ValueError):
        StoryOutline(**data)


def test_story_outline_truncates_and_orders_beats():
    data = _outline().model_dump()
    data["beats"] = list(reversed(data["beats"]))
    data["beats"][0]["summary"] = "a" * 1000
    data["plantedClues"] = ["c" * 500] * 9
    o = StoryOutline(**data)
    assert [b.key for b in o.beats] == list(BEAT_KEYS)
    assert max(len(b.summary) for b in o.beats) <= 400
    assert len(o.plantedClues) <= OUTLINE_CLUES_LIMIT and all(len(c) <= 200 for c in o.plantedClues)
    assert o.beat("climax") is not None and o.beat("nope") is None
