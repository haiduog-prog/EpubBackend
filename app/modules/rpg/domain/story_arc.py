"""Đạo diễn nhịp truyện: chia hồi, lượt mốc, trạng thái được phép và chỉ thị cho AI.

Module thuần, không I/O. Lượt 1 là chương mở đầu; `target` là tổng số lượt của truyện.
"""

from __future__ import annotations

import math

from app.modules.rpg.schemas import StoryOutline

STORY_LENGTH_TURNS: dict[str, int] = {"short": 15, "medium": 30, "long": 50}
DEFAULT_TARGET_TURNS = STORY_LENGTH_TURNS["medium"]
LEGACY_EXTRA_TURNS = 10

_ACT_BOUNDS = ((0.25, 1), (0.6, 2), (0.85, 3))
_BEAT_RATIOS: tuple[tuple[str, float], ...] = (
    ("inciting", 0.25),
    ("midpoint", 0.5),
    ("dark_moment", 0.75),
    ("climax", 0.9),
)

_BEAT_DIRECTIVES = {
    "inciting": "BIẾN CỐ MỞ MÀN: một sự kiện bất ngờ phá vỡ thế cân bằng, buộc nhân vật chính phải dấn thân, không còn đường lùi.",
    "midpoint": "ĐẢO CHIỀU GIỮA TRUYỆN: tiết lộ hoặc biến cố làm đảo ngược hiểu biết của nhân vật chính về tình hình (phản bội, sự thật bị che giấu, đồng minh hóa kẻ thù...).",
    "dark_moment": "KHOẢNH KHẮC ĐEN TỐI: nhân vật chính thất bại nặng, mất đi thứ quan trọng (đồng minh, vật phẩm, lợi thế); tưởng như không thể thắng.",
    "climax": "CAO TRÀO: bắt đầu cuộc đối đầu quyết định với phe đối địch; dùng lại các chi tiết đã cài cắm từ trước.",
}
_ACT_DIRECTIVES = {
    1: "Hồi dựng truyện: khắc họa nhân vật và mối đe dọa, cài cắm manh mối, kết lượt bằng một câu hỏi khiến người chơi muốn biết tiếp.",
    2: "Hồi leo thang: phe đối địch chủ động ra tay, áp lực tăng dần, mỗi lựa chọn đều có rủi ro thật.",
    3: "Hồi khủng hoảng: thất bại có cái giá rõ ràng, đồng minh lung lay, thời gian cạn dần.",
    4: "Hồi cao trào: dồn mọi tuyến truyện về cuộc đối đầu cuối cùng, không mở tuyến phụ mới.",
}


def act_for(turn: int, target: int) -> int:
    ratio = turn / max(1, target)
    for bound, act in _ACT_BOUNDS:
        if ratio <= bound:
            return act
    return 4


def beat_turns(target: int) -> dict[str, int]:
    result: dict[str, int] = {}
    prev = 1
    for key, ratio in _BEAT_RATIOS:
        turn = math.floor(target * ratio + 0.5)
        turn = min(max(turn, prev + 1), target - 1)
        result[key] = turn
        prev = turn
    return result


def allowed_statuses(turn: int, target: int) -> tuple[str, ...]:
    if turn >= target:
        return ("victory", "bad_ending")
    if turn >= beat_turns(target)["climax"]:
        return ("ongoing", "victory", "bad_ending")
    return ("ongoing", "bad_ending")


def effective_target(target_turns: int | None, turn_count: int) -> int:
    if target_turns:
        return int(target_turns)
    return max(DEFAULT_TARGET_TURNS, int(turn_count) + LEGACY_EXTRA_TURNS)


def _ending_directive(outline: StoryOutline | None) -> str:
    lines = [
        "LƯỢT KẾT BẮT BUỘC: viết đoạn kết trọn vẹn cho cả câu chuyện ngay trong lượt này.",
        "- Giải quyết dứt điểm xung đột chính và số phận các nhân vật quan trọng.",
        '- gameStatus PHẢI là "victory" hoặc "bad_ending" tùy diễn biến và chỉ số hiện tại; choices là mảng rỗng.',
    ]
    if outline is not None:
        lines.append(f"- Xung đột chính cần khép lại: {outline.centralConflict}")
        if outline.victoryEnding:
            lines.append(f"- Nếu thắng, kết theo hướng: {outline.victoryEnding}")
        if outline.tragicEnding:
            lines.append(f"- Nếu thua, kết theo hướng: {outline.tragicEnding}")
    return "\n".join(lines)


def directive_for(turn: int, target: int, outline: StoryOutline | None) -> str:
    if turn >= target:
        return _ending_directive(outline)

    beats = beat_turns(target)
    lines: list[str] = []
    if turn == target - 1:
        lines.append(
            "CHUẨN BỊ KẾT: đây là lượt áp chót. Khép các tuyến phụ, không mở tuyến mới, "
            "đặt nhân vật chính trước bước quyết định cuối cùng."
        )
    beat_key = next((k for k, t in beats.items() if t == turn), None)
    if beat_key is not None:
        lines.append(f"LƯỢT MỐC BẮT BUỘC: {_BEAT_DIRECTIVES[beat_key]}")
        beat = outline.beat(beat_key) if outline is not None else None
        if beat is not None and beat.summary:
            lines.append(f"- Theo dàn ý: {beat.summary}")
        if beat_key == "climax" and outline is not None and outline.plantedClues:
            lines.append("- Trả lại các chi tiết đã cài: " + "; ".join(outline.plantedClues))
    if not lines:
        lines.append(_ACT_DIRECTIVES[act_for(turn, target)])
    if turn < beats["climax"]:
        lines.append(
            f'- Chưa được kết thắng: chỉ được đặt gameStatus = "victory" từ lượt {beats["climax"]} trở đi.'
        )
    return "\n".join(lines)
