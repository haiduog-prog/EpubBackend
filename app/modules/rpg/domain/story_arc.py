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

_BEAT_LABELS = {
    "inciting": "BIẾN CỐ MỞ MÀN",
    "midpoint": "ĐẢO CHIỀU GIỮA TRUYỆN",
    "dark_moment": "KHOẢNH KHẮC ĐEN TỐI",
    "climax": "CAO TRÀO",
}

_BEAT_DIRECTIVES = {
    "inciting": f"{_BEAT_LABELS['inciting']}: một sự kiện bất ngờ phá vỡ thế cân bằng, buộc nhân vật chính phải dấn thân, không còn đường lùi.",
    "midpoint": (
        f"{_BEAT_LABELS['midpoint']}: một tiết lộ hoặc biến cố đến từ thế giới hay NPC làm đảo ngược hiểu biết về tình hình "
        "(phản bội, sự thật bị che giấu, đồng minh hóa kẻ thù...). "
        "Đưa nó ra dưới dạng thông tin mới; kết luận để người chơi tự rút."
    ),
    "dark_moment": f"{_BEAT_LABELS['dark_moment']}: nhân vật chính thất bại nặng, mất đi thứ quan trọng (đồng minh, vật phẩm, lợi thế); tưởng như không thể thắng.",
    "climax": (
        f"{_BEAT_LABELS['climax']}: phe đối địch ép tới cuộc đối đầu quyết định; "
        "dùng lại các chi tiết đã cài cắm từ trước, nhưng để người chơi chọn cách đối đầu."
    ),
}
_ACT_DIRECTIVES = {
    1: "Hồi dựng truyện: khắc họa nhân vật và mối đe dọa, cài cắm manh mối, kết lượt ở một tình huống treo hoặc một phát hiện mới ngay trong thế giới truyện.",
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


_PHASE_LABELS = (
    "trước ĐẢO CHIỀU GIỮA TRUYỆN",
    "từ ĐẢO CHIỀU GIỮA TRUYỆN tới hết KHOẢNH KHẮC ĐEN TỐI",
    "sau KHOẢNH KHẮC ĐEN TỐI",
)


def story_phase(turn: int, target: int) -> int:
    """Chặng lộ bí mật: 0 trước mốc giữa truyện, 1 từ mốc giữa tới hết mốc đen tối, 2 sau đó."""
    beats = beat_turns(target)
    if turn < beats["midpoint"]:
        return 0
    if turn <= beats["dark_moment"]:
        return 1
    return 2


def phase_label(phase: int) -> str:
    return _PHASE_LABELS[phase]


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
        "- Lượt này được tự khép truyện: lấy hành động cuối của người chơi làm bước vào đoạn kết, rồi giải quyết dứt điểm "
        "dựa trên những gì người chơi đã làm và chứng cứ đã có; không kết bằng phép màu hay lời tự thú không có căn cứ.",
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
    passed = [_BEAT_LABELS[k] for k, t in beats.items() if t < turn]
    lines.append("- Các mốc đã qua: " + (", ".join(passed) if passed else "(chưa có)"))
    if turn == target - 1:
        lines.append(
            "- Trong 3 lựa chọn, ít nhất một lựa chọn là bước quyết định để khép mục tiêu chính, "
            "dựa trên những gì người chơi đã biết, kể cả khi điều người chơi đang tin là sai (ví dụ đối đầu, vạch "
            "mặt người đang bị nghi ngờ nhất, hoặc dùng thứ then chốt đã có); không gọi tên người hay điều mà người "
            "chơi chưa phát hiện."
        )
    if turn < beats["climax"]:
        lines.append(
            f'- Chưa được kết thắng: chỉ được đặt gameStatus = "victory" từ lượt {beats["climax"]} trở đi.'
        )
    return "\n".join(lines)
