"""Hồ sơ vụ án có cấu trúc: kiểm tra hồ sơ và chỉ cho AI kể truyện thấy phần được phép theo chặng.

AI biết đáp án thì vô thức dồn sự chú ý vào hung thủ, dù prompt có cấm. Vì vậy trước khi qua KHOẢNH
KHẮC ĐEN TỐI (chặng 0 và 1), lượt chơi chỉ nhận danh sách nghi phạm xếp ngẫu nhiên, không đánh dấu hung
thủ, phần mơ hồ của manh mối và bản luật thế giới đã che tên hung thủ. Danh tính hung thủ, sự thật vụ án
và chi tiết quyết định chỉ được đưa vào từ chặng 2.

Module thuần, không I/O.
"""

from __future__ import annotations

import random
import re

from app.modules.rpg.domain.rules import find_matching_name
from app.modules.rpg.domain.story_arc import beat_turns, story_phase
from app.modules.rpg.schemas import CaseFile, CaseSuspect, StoryOutline

CASE_FILE_GENRES = frozenset({"tham_tu"})
REVEAL_PHASE = 2
MIN_FALSE_SUSPECTS = 2
MIN_CLUES = 2
MIN_WORLD_EARLY_LEN = 80
# Bản luật thế giới đã che hung thủ chỉ được bỏ phần về hung thủ, không được tóm tắt mất các luật khác.
WORLD_EARLY_MIN_RATIO = 0.4
PUBLIC_GOAL_MARKER = "\n\nMỤC TIÊU CỦA NGƯỜI CHƠI (công khai"

# Từ cho biết một câu đang nói ai là người gây án.
_CRIME_WORDS = (
    "hung thủ",
    "thủ phạm",
    "kẻ ra tay",
    "ra tay",
    "kẻ giết",
    "giết",
    "sát hại",
    "đầu độc",
    "kẻ chủ mưu",
    "gây án",
)
_SENTENCE_SPLIT = re.compile(r"[.!?…;\n]+")


def needs_case_file(genre: str) -> bool:
    return genre in CASE_FILE_GENRES


# --- Nhận ra một người trong văn bản -------------------------------------------------


def _words(name: str) -> list[str]:
    return name.strip().lower().split()


def _name_tokens(name: str, others: list[str]) -> list[tuple[str, bool]]:
    """Các cách văn bản hay gọi một người: tên đầy đủ, hai chữ cuối (bỏ chức danh), tên gọi (chữ cuối).

    So khớp giữ nguyên dấu nên "Khải" không trùng "lời khai". Bỏ tên gọi nếu người khác cũng có tên gọi đó.
    Mỗi phần tử là (token, chỉ_nhận_chữ_hoa_đầu): tên gọi một chữ tìm không phân biệt hoa thường nhưng
    chỉ nhận khi chữ đầu viết hoa ("Nam", "NAM" khớp; "phía nam" thì không).
    """
    words = _words(name)
    if not words:
        return []
    tokens = [(" ".join(words), False)]
    if len(words) >= 3:
        tokens.append((" ".join(words[-2:]), False))
    if len(words) >= 2 and len(words[-1]) >= 2:
        given = words[-1]
        if not any(_words(o)[-1:] == [given] for o in others if _words(o) != words):
            tokens.append((name.strip().split()[-1].lower(), True))
    return tokens


def mentions_person(text: str, name: str, others: list[str] | None = None) -> bool:
    if not text or not name:
        return False
    lowered = text.lower()
    for token, exact in _name_tokens(name, others or []):
        pattern = rf"(?<!\w){re.escape(token)}(?!\w)"
        if exact:
            if any(m.group()[0].isupper() for m in re.finditer(pattern, text, re.IGNORECASE)):
                return True
        elif re.search(pattern, lowered):
            return True
    return False


# --- Kiểm tra hồ sơ ----------------------------------------------------------------------


def _culprit_index(case: CaseFile) -> int | None:
    return find_matching_name([s.name for s in case.suspects], case.culprit)


def mentions_culprit(text: str, case: CaseFile) -> bool:
    """Văn bản có gọi tới hung thủ: bằng tên, hoặc bằng thân phận nếu thân phận đó chỉ hung thủ có."""
    index = _culprit_index(case)
    if index is None or not text:
        return False
    culprit = case.suspects[index]
    others = [s for i, s in enumerate(case.suspects) if i != index]
    if mentions_person(text, culprit.name, [s.name for s in others]):
        return True
    role = culprit.role.strip().lower()
    if len(role.split()) < 2 or any(s.role.strip().lower() == role for s in others):
        return False
    return re.search(rf"(?<!\w){re.escape(role)}(?!\w)", text.lower()) is not None


def false_suspects(case: CaseFile) -> list[CaseSuspect]:
    culprit = _culprit_index(case)
    return [s for i, s in enumerate(case.suspects) if i != culprit]


def case_file_errors(case: CaseFile, world_prompt: str = "") -> list[str]:
    """Các lỗi khiến hồ sơ không dùng được; rỗng nghĩa là hồ sơ hợp lệ.

    `world_prompt` là luật thế giới gốc: bản che hung thủ không được ngắn hơn quá nhiều so với nó.
    """
    errors: list[str] = []
    names = [s.name for s in case.suspects]
    if any(not n for n in names):
        errors.append("Có nghi phạm thiếu tên.")
    for i, name in enumerate(names):
        if name and find_matching_name(names[:i], name) is not None:
            errors.append(f"Nghi phạm {name} bị lặp.")

    culprit_index = _culprit_index(case)
    if not case.culprit or culprit_index is None:
        errors.append("culprit phải là tên của đúng một người trong suspects.")
        return errors
    fakes = false_suspects(case)
    if len(fakes) < MIN_FALSE_SUSPECTS:
        errors.append(f"Cần ít nhất {MIN_FALSE_SUSPECTS} nghi phạm giả ngoài hung thủ.")
    for s in case.suspects:
        missing = [f for f in ("role", "motive", "cover", "alibi", "misleadingClue") if not getattr(s, f)]
        if missing:
            errors.append(f"Nghi phạm {s.name} thiếu: {', '.join(missing)}.")
    for s in fakes:
        if not s.clearedBy:
            errors.append(f"Nghi phạm giả {s.name} thiếu clearedBy (chứng cứ loại họ).")

    if not case.method:
        errors.append("Thiếu method.")
    elif mentions_culprit(case.method, case):
        errors.append("method không được nêu tên hung thủ.")
    if not case.truth:
        errors.append("Thiếu truth.")

    if len(case.clues) < MIN_CLUES:
        errors.append(f"Cần ít nhất {MIN_CLUES} manh mối thật trong clues.")
    for n, clue in enumerate(case.clues, start=1):
        if not clue.clue or not clue.decisiveDetail:
            errors.append(f"Manh mối {n} thiếu clue hoặc decisiveDetail.")
        if mentions_culprit(clue.clue, case) or mentions_culprit(clue.location, case):
            errors.append(f"Manh mối {n}: clue và location không được nêu tên hung thủ.")
        matched = {find_matching_name(names, m) for m in clue.matches}
        if None in matched:
            errors.append(f"Manh mối {n}: matches chỉ được ghi tên người có trong suspects.")
        matched.discard(None)
        if culprit_index not in matched or len(matched) < 2:
            errors.append(f"Manh mối {n}: matches phải gồm hung thủ và ít nhất một nghi phạm khác.")

    errors.extend(_world_early_errors(case, world_prompt))
    return errors


def _world_early_errors(case: CaseFile, world_prompt: str) -> list[str]:
    world = case.worldEarly
    min_len = max(MIN_WORLD_EARLY_LEN, int(len(world_prompt) * WORLD_EARLY_MIN_RATIO))
    if len(world) < min_len:
        return ["worldEarly quá ngắn: phải viết lại đủ luật thế giới, chỉ bỏ phần về hung thủ."]
    for sentence in _SENTENCE_SPLIT.split(world):
        lowered = sentence.lower()
        if mentions_culprit(sentence, case) and any(w in lowered for w in _CRIME_WORDS):
            return [f"worldEarly có câu nối hung thủ với vụ án: “{sentence.strip()[:120]}”."]
    return []


# --- Phần AI kể truyện được thấy theo chặng ------------------------------------------------


def _has_case(outline: StoryOutline | None) -> bool:
    return outline is not None and outline.caseFile is not None and _culprit_index(outline.caseFile) is not None


def culprit_hidden(outline: StoryOutline | None, turn: int, target: int) -> bool:
    return _has_case(outline) and story_phase(turn, target) < REVEAL_PHASE


def world_for_turn(world_prompt: str, outline: StoryOutline | None, turn: int, target: int) -> str:
    """Luật thế giới đưa vào lượt `turn`: bản đã che hung thủ khi chưa tới chặng lộ, giữ mục tiêu công khai."""
    if not culprit_hidden(outline, turn, target):
        return world_prompt
    goal_at = world_prompt.find(PUBLIC_GOAL_MARKER)
    public_goal = world_prompt[goal_at:] if goal_at >= 0 else ""
    return outline.caseFile.worldEarly + public_goal  # type: ignore[union-attr]


def outline_for_turn(outline: StoryOutline | None, turn: int, target: int) -> StoryOutline | None:
    """Dàn ý đưa vào lượt `turn`: khi chưa tới chặng lộ, bỏ mọi phần nêu tên hung thủ và mốc cao trào."""
    if not culprit_hidden(outline, turn, target):
        return outline
    case = outline.caseFile  # type: ignore[union-attr]

    def safe(text: str) -> str:
        return "" if mentions_culprit(text, case) else text

    beats = [
        b.model_copy(update={"summary": "" if b.key == "climax" else safe(b.summary)})
        for b in outline.beats  # type: ignore[union-attr]
    ]
    return outline.model_copy(  # type: ignore[union-attr]
        update={
            "centralConflict": safe(outline.centralConflict),  # type: ignore[union-attr]
            "antagonist": "",
            "beats": beats,
            "victoryEnding": "",
            "tragicEnding": "",
            "plantedClues": [c for c in outline.plantedClues if safe(c)],  # type: ignore[union-attr]
            "hiddenFacts": [f for f in outline.hiddenFacts if safe(f)],  # type: ignore[union-attr]
            "caseFile": None,
        }
    )


def clearable_count(false_count: int, turn: int, target: int) -> int:
    """Số nghi phạm giả được phép loại tới lượt `turn`.

    Chặng 0: chưa loại ai. Chặng 1: một người ở mốc giữa truyện, tăng dần tới còn đúng một nghi phạm giả
    ở mốc đen tối. Chặng 2: loại được tất cả.
    """
    phase = story_phase(turn, target)
    if phase == 0 or false_count <= 0:
        return 0
    if phase >= REVEAL_PHASE:
        return false_count
    beats = beat_turns(target)
    span = max(1, beats["dark_moment"] - beats["midpoint"])
    extra = (turn - beats["midpoint"]) * max(0, false_count - 2) // span
    return min(false_count - 1, 1 + extra)


def _suspect_line(s: CaseSuspect, *, with_clearing: bool) -> str:
    line = (
        f"- {s.name} ({s.role}): động cơ: {s.motive}; đang che giấu: {s.cover}; lời khai ngoại phạm: {s.alibi}; "
        f"điểm khiến bị nghi: {s.misleadingClue}"
    )
    if with_clearing and s.clearedBy:
        line += f"; chứng cứ loại người này: {s.clearedBy}"
    return line


def case_block(outline: StoryOutline | None, turn: int, target: int, seed: str) -> str:
    """Khối hồ sơ vụ án cho lượt `turn`; rỗng nếu truyện không có hồ sơ hợp lệ."""
    if not _has_case(outline):
        return ""
    case = outline.caseFile  # type: ignore[union-attr]
    culprit_index = _culprit_index(case)
    culprit = case.suspects[culprit_index]  # type: ignore[index]
    fakes = false_suspects(case)

    if not culprit_hidden(outline, turn, target):
        lines = [
            "=== HỒ SƠ VỤ ÁN (CHỈ AI BIẾT) ===",
            f"Hung thủ: {culprit.name}. Sự thật: {case.truth}",
            f"Thủ pháp: {case.method}",
            "Nghi phạm:",
            *(_suspect_line(s, with_clearing=True) for s in case.suspects),
            "Manh mối thật và chi tiết nối với hung thủ (chỉ lộ qua điều tra của người chơi):",
            *(f"- {c.clue} (ở {c.location}); chi tiết quyết định: {c.decisiveDetail}" for c in case.clues),
        ]
        return "\n".join(lines)

    phase = story_phase(turn, target)
    order = list(case.suspects)
    random.Random(seed).shuffle(order)
    cleared = fakes[: clearable_count(len(fakes), turn, target)]
    cleared_names = {s.name for s in cleared}
    remaining = [s.name for s in order if s.name not in cleared_names]
    method_note = "chưa để người chơi biết" if phase == 0 else "được lộ dần qua điều tra"
    lines = [
        "=== HỒ SƠ VỤ ÁN (CHỈ AI BIẾT) ===",
        "Hồ sơ này chưa cho biết ai là hung thủ: đối xử với mọi nghi phạm như nhau, không để lời dẫn, lời khai hay "
        "hành vi nào chỉ về riêng một người. Nghi phạm chưa có trong Quan hệ NPC thì cho xuất hiện sớm.",
        f"Thủ pháp ({method_note}): {case.method}",
        "Nghi phạm (thứ tự ngẫu nhiên):",
        *(_suspect_line(s, with_clearing=False) for s in order),
        # Không đưa danh sách người khớp: mọi manh mối thật đều khớp hung thủ, ghép lại là lộ đáp án.
        "Manh mối thật (chỉ được lộ ở dạng mơ hồ, mô tả sao cho khớp với nhiều nghi phạm):",
        *(f"- {c.clue} (ở {c.location})" for c in case.clues),
    ]
    if cleared:
        lines.append("Nghi phạm đã có thể bị loại, chỉ khi người chơi tự tìm ra chứng cứ:")
        lines.extend(f"- {s.name}: {s.clearedBy}" for s in cleared)
        if turn == beat_turns(target)["midpoint"]:
            lines.append(f"- Tiết lộ của mốc giữa truyện nên là chứng cứ loại {cleared[0].name}.")
    lines.append("Những người phải còn đáng ngờ ngang nhau: " + ", ".join(remaining) + ".")
    return "\n".join(lines)
