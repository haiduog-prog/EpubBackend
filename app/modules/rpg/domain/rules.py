from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from app.modules.rpg.domain.story_arc import beat_turns
from app.modules.rpg.schemas import (
    GameStatus,
    NpcDelta,
    NpcRelation,
    RawMemoryUpdate,
    StateDiff,
    StatDelta,
    StatItem,
    TurnOutput,
)

MAX_INVENTORY_ADD_PER_TURN = 3
MAX_ITEM_NAME_LEN = 80
MAX_MEMORY_SUMMARY_LEN = 4000
# Chỉ số phụ (không phải chỉ số sinh tử) chỉ được cộng tối đa chừng này mỗi lượt, và càng gần trần càng ít.
MAX_STAT_GAIN_PER_TURN = 5
STAT_HEADROOM_FULL_RATIO = 0.2  # còn >= 20% trần: giữ nguyên mức cộng
STAT_HEADROOM_HALF_RATIO = 0.1  # còn 10-20% trần: giảm một nửa; dưới 10% chỉ còn tối đa +1
STAT_NEAR_MAX_MIN_DELTA = 4  # gần trần: chỉ lượt thành quả lớn (delta gốc >= 4) mới được +1
# Ký ức sổ cái: hai mục khớp nhau khi chuẩn hóa bằng nhau, hoặc mục ngắn (>= ngần này ký tự) nằm trong mục dài.
MEMORY_MATCH_MIN_LEN = 10
MIN_CLUES_KEPT = 3
MAX_ACTIVE_GOALS = 6
# Hết lượt dự phòng mà AI vẫn không kết: chỉ số sinh tử trên ngưỡng này (theo tỉ lệ max) thì thắng.
FORCED_VICTORY_KEY_RATIO = 0.3
_SENTENCE_END_CHARS = ".!?…\n"
_SENTENCE_END_RE = re.compile(r"[.!?…\n]")
MEMORY_SECTION_LABELS = (
    "Giờ trong truyện:",
    "Mục tiêu đang theo đuổi:",
    "Manh mối & ai biết gì:",
    "Diễn biến chính:",
)


def _cut_at_boundary(text: str, limit: int) -> str:
    """Cắt generic về tối đa `limit` ký tự, ưu tiên cuối câu/dòng rồi tới khoảng trắng."""
    if len(text) <= limit:
        return text
    window = text[:limit]
    # Ranh giới câu: ký tự kết câu cuối cùng trong cửa sổ.
    best = max(window.rfind(ch) for ch in _SENTENCE_END_CHARS)
    if best >= 0 and best + 1 > limit * 0.6:
        return window[: best + 1].rstrip()
    # Dự phòng: khoảng trắng cuối cùng trước giới hạn. Nếu ký tự ngay sau cửa sổ là
    # khoảng trắng thì từ cuối còn nguyên vẹn.
    if text[limit].isspace():
        return window.rstrip()
    last_ws = max((i for i, ch in enumerate(window) if ch.isspace()), default=-1)
    if last_ws >= 0:
        candidate = window[:last_ws].rstrip()
        if candidate:
            return candidate
    # Không có khoảng trắng nào dùng được (chuỗi liền không dấu cách): buộc phải cắt cứng.
    return window


def truncate_memory_summary(text: str, limit: int = MAX_MEMORY_SUMMARY_LEN) -> str:
    """Cắt ký ức về tối đa `limit` ký tự.

    Nếu ký ức có mục "Diễn biến chính:" (mục mới nhất), chỉ rút ngắn mục đó bằng cách bỏ
    các câu CŨ NHẤT ở đầu mục, giữ nguyên các mục còn lại. Nếu vẫn không đủ hoặc văn bản
    không có nhãn, cắt ở ranh giới câu/dòng rồi tới khoảng trắng nên không cắt giữa từ.
    Chỉ khi chuỗi hoàn toàn không có khoảng trắng mới phải cắt cứng.
    """
    if len(text) <= limit:
        return text
    label = MEMORY_SECTION_LABELS[-1]
    idx = text.find(label)
    if idx >= 0:
        body_start = idx + len(label)
        next_label = min(
            (p for p in (text.find(other, body_start) for other in MEMORY_SECTION_LABELS[:-1]) if p >= 0),
            default=len(text),
        )
        section = text[body_start:next_label]
        overflow = len(text) - limit
        trimmed = section.lstrip()
        lead = section[: len(section) - len(trimmed)]
        match = _SENTENCE_END_RE.search(trimmed, max(overflow - 1, 0))
        if match is not None:
            remaining = trimmed[match.end():].lstrip()
            if remaining.strip():
                candidate = text[:body_start] + lead + remaining + text[next_label:]
                if len(candidate) <= limit:
                    return candidate
    return _cut_at_boundary(text, limit)


_LABEL_LINE_PREFIX_RE = re.compile(r"^(?:\s|[-*•+]|\d+[.)])*$")
_TRAILING_BULLET_RE = re.compile(r"(?:^|\s)(?:[-*•+]|\d+[.)])$")


def _label_positions(text: str, label: str) -> int:
    """Vị trí xuất hiện đầu tiên của nhãn hợp lệ; -1 nếu không có.

    Nhãn hợp lệ khi phần chữ từ đầu dòng tới nhãn chỉ gồm khoảng trắng và ký hiệu danh sách
    (-, *, •, +, "1." hoặc "1)"), hoặc khi ngay trước nhãn (bỏ khoảng trắng) là một trong . ! ? … , ;
    Nhãn nằm giữa câu thì không nhận.
    """
    start = 0
    while (pos := text.find(label, start)) >= 0:
        line_start = text.rfind("\n", 0, pos) + 1
        if _LABEL_LINE_PREFIX_RE.match(text[line_start:pos]):
            return pos
        if text[:pos].rstrip()[-1:] in (".", "!", "?", "…", ",", ";"):
            return pos
        start = pos + 1
    return -1


def _strip_section_tail(value: str) -> str:
    """Bỏ dấu phân cách (, ;) và ký hiệu danh sách thừa còn sót ở cuối mục trước nhãn kế tiếp."""
    value = value.strip()
    while True:
        if value[-1:] in (",", ";"):
            value = value[:-1].rstrip()
        elif (m := _TRAILING_BULLET_RE.search(value)) is not None:
            value = value[: m.start()].rstrip()
        else:
            return value


def parse_memory_sections(text: str) -> dict[str, str]:
    """Tách ký ức thành {nhãn: giá trị}. Văn bản cũ không có nhãn nào được đặt vào "Diễn biến chính:".

    Nhãn được nhận ở đầu văn bản, đầu dòng (kể cả thụt lề hoặc có ký hiệu danh sách) hoặc sau dấu
    kết câu / phân cách (. ! ? … , ;), không nhận nhãn nằm giữa câu. Phần chữ đứng trước nhãn đầu tiên
    được ghép vào đầu "Diễn biến chính:".
    """
    text = (text or "").strip()
    sections = {label: "" for label in MEMORY_SECTION_LABELS}
    found = sorted(
        (pos, label) for label in MEMORY_SECTION_LABELS if (pos := _label_positions(text, label)) >= 0
    )
    if not found:
        if text:
            sections[MEMORY_SECTION_LABELS[-1]] = text
        return sections
    for i, (pos, label) in enumerate(found):
        value = text[pos + len(label):found[i + 1][0] if i + 1 < len(found) else len(text)]
        sections[label] = _strip_section_tail(value) if i + 1 < len(found) else value.strip()
    preamble = _strip_section_tail(text[: found[0][0]])
    if preamble:
        event_label = MEMORY_SECTION_LABELS[-1]
        sections[event_label] = f"{preamble} {sections[event_label]}".strip()
    return sections


def format_memory_sections(sections: dict[str, str]) -> str:
    """Ghép 4 mục theo thứ tự MEMORY_SECTION_LABELS, mỗi mục một dòng."""
    return "\n".join(f"{label} {sections.get(label, '').strip()}".rstrip() for label in MEMORY_SECTION_LABELS)


_PLACEHOLDER_KEYS = frozenset({"chua_ro", "chua_co", "khong_ro", "khong_co"})


def _is_placeholder(item: str) -> bool:
    """Chữ giữ chỗ dạng "(chưa rõ)": bọc trong ngoặc và là một trong các cụm đã biết."""
    raw = item.strip()
    return raw.startswith("(") and raw.endswith(")") and normalize_vi_key(raw) in _PLACEHOLDER_KEYS


def _neutralise_labels(text: str) -> str:
    """Đổi dấu ":" của nhãn mục nằm trong giá trị mới ("Diễn biến chính:" -> "Diễn biến chính -") để không phá cấu trúc."""
    for label in MEMORY_SECTION_LABELS:
        text = text.replace(label, label[:-1] + " -")
    return text


def _split_items(value: str) -> list[str]:
    """Tách mục theo ";", bỏ mục chỉ là chữ giữ chỗ trong ngoặc như "(chưa rõ)"."""
    parts = (part.strip() for part in value.split(";"))
    return [part for part in parts if part and not _is_placeholder(part)]


def _contains_bounded(short: str, long: str) -> bool:
    """`short` nằm trong `long` theo ranh giới từ (khóa dạng slug nối bằng "_"), không khớp giữa chừng ("2" trong "21")."""
    return f"_{short}_" in f"_{long}_"


def _items_match(a: str, b: str) -> bool:
    ka, kb = normalize_vi_key(a), normalize_vi_key(b)
    if not ka or not kb:
        return False
    if ka == kb:
        return True
    shorter, longer = (ka, kb) if len(ka) <= len(kb) else (kb, ka)
    return len(shorter) >= MEMORY_MATCH_MIN_LEN and _contains_bounded(shorter, longer)


def _goal_done(goal: str, done: str) -> bool:
    """Mục tiêu đã xong khi trùng khóa, hoặc AI viết lại mục tiêu chi tiết hơn (khóa mục tiêu nằm trong `done`, theo ranh giới từ). Không xét chiều ngược."""
    kg, kd = normalize_vi_key(goal), normalize_vi_key(done)
    if not kg or not kd:
        return False
    return kg == kd or (len(kg) >= MEMORY_MATCH_MIN_LEN and _contains_bounded(kg, kd))


def _add_item(items: list[str], new_item: str) -> None:
    """Thêm mục mới; nếu trùng một mục cũ thì giữ bản chi tiết hơn tại đúng vị trí cũ, không thêm bản sao."""
    for index, old in enumerate(items):
        if _items_match(new_item, old):
            if len(normalize_vi_key(new_item)) > len(normalize_vi_key(old)):
                items[index] = new_item
            return
    items.append(new_item)


def _split_sentences(text: str) -> list[str]:
    return [p for p in re.split(r"(?<=[.!?…])\s+", text.strip()) if p]


def merge_memory(previous: str, update: RawMemoryUpdate, limit: int = MAX_MEMORY_SUMMARY_LEN) -> str:
    """Ghép phần mới của lượt vào ký ức cũ (append-only), AI không được viết lại ký ức.

    Manh mối chỉ được thêm; mục tiêu chỉ bị bỏ khi AI báo hoàn thành (trừ mục tiêu chính đầu tiên).
    Quá giới hạn thì bỏ câu diễn biến CŨ NHẤT trước, rồi mới tới manh mối cũ nhất.
    """
    if not update.has_content():
        return truncate_memory_summary((previous or "").strip(), limit)

    time_label, goal_label, clue_label, event_label = MEMORY_SECTION_LABELS
    sections = parse_memory_sections(previous)

    if update.storyTime:
        old_time = sections[time_label]
        # Lưới an toàn: mục giờ cũ lỡ chứa nhãn khác (parse sai) thì đẩy sang diễn biến, không vứt.
        if any(lb in old_time for lb in MEMORY_SECTION_LABELS if lb != time_label):
            sections[event_label] = f"{old_time} {sections[event_label]}".strip()
        sections[time_label] = _neutralise_labels(update.storyTime)

    goals = _split_items(sections[goal_label])
    if update.completedGoals:
        goals = [
            g for i, g in enumerate(goals)
            if i == 0 or not any(_goal_done(g, done) for done in update.completedGoals)
        ]
    for new_goal in update.newGoals:
        if _is_placeholder(new_goal):
            continue
        _add_item(goals, _neutralise_labels(new_goal))
    # Mục tiêu có trần: bỏ mục tiêu cũ nhất (trừ mục tiêu chính đầu tiên).
    while len(goals) > MAX_ACTIVE_GOALS:
        goals.pop(1)

    clues = _split_items(sections[clue_label])
    for new_clue in update.newClues:
        if _is_placeholder(new_clue):
            continue
        _add_item(clues, _neutralise_labels(new_clue))

    event = _neutralise_labels(update.event).strip()
    events = _split_sentences(sections[event_label])
    if event:
        if event[-1] not in ".!?…":
            event += "."
        events.append(event)

    def render() -> str:
        # Bỏ dấu chấm cuối từng mục để không thành ".;" khi nối.
        sections[goal_label] = "; ".join(g.rstrip(" .") for g in goals)
        sections[clue_label] = "; ".join(c.rstrip(" .") for c in clues)
        sections[event_label] = " ".join(events)
        return format_memory_sections(sections)

    text = render()
    # Bỏ diễn biến cũ nhất trước (giữ ít nhất câu mới nhất), rồi mới bỏ manh mối cũ nhất (giữ MIN_CLUES_KEPT mới nhất).
    while len(text) > limit and len(events) > 1:
        events.pop(0)
        text = render()
    while len(text) > limit and len(clues) > MIN_CLUES_KEPT:
        clues.pop(0)
        text = render()
    while len(text) > limit and len(goals) > 1:
        goals.pop(1)
        text = render()
    # Vẫn quá dài: rút ngắn GIÁ TRỊ từng mục (mục dài nhất trước) để 4 nhãn luôn còn nguyên.
    while len(text) > limit:
        label, value = max(
            ((lb, sections[lb]) for lb in MEMORY_SECTION_LABELS), key=lambda kv: len(kv[1])
        )
        target = max(len(value) - (len(text) - limit), 2)
        cut = _cut_at_boundary(value, target - 1).rstrip(" ;,") + "…"
        if len(cut) >= len(value):
            cut = value[: target - 1] + "…"
        if len(cut) >= len(value):
            break
        sections[label] = cut
        text = format_memory_sections(sections)
    return text if len(text) <= limit else truncate_memory_summary(text, limit)


@dataclass
class AppliedTurnState:
    next_stats: list[StatItem]
    next_inventory: list[str]
    next_npcs: list[NpcRelation]
    state_diff: StateDiff
    next_status: GameStatus
    normalized_choices: list[str]
    sanitized_memory: str
    forced_ending: bool = False


def _clamp(val: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, val))


def normalize_vi_key(text: str) -> str:
    nfd = unicodedata.normalize("NFD", text.strip().lower())
    without_marks = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")
    replaced = without_marks.replace("đ", "d")
    slug = re.sub(r"[^a-z0-9]+", "_", replaced)
    return slug.strip("_")


# Từ quan hệ/sở hữu (không bỏ dấu): "Vợ ông Tư", "Con gái bà chủ trọ" là người KHÁC với "ông Tư", "bà chủ trọ".
_RELATION_WORDS = frozenset({"vo", "chong", "con", "gai", "trai", "me", "ma", "ngoai", "noi", "cha", "bo", "chau", "cua", "ban", "yeu", "dau", "re", "nuoi"})
# Từ xưng hô/kính ngữ: nếu tên ngắn đã mở đầu bằng loại này thì tiền tố cùng loại ("Em ông Tư") cũng là người khác.
_HONORIFIC_WORDS = frozenset({"ong", "ba", "co", "chu", "bac", "anh", "chi", "em", "di", "cau", "thim", "mo", "cu", "thay"})


def _is_name_with_prefix(longer: str, shorter: str) -> bool:
    """`longer` là `shorter` có thêm chức danh hay xưng hô phía trước ("pho_tong_bien_tap_tong_khai" / "tong_khai").

    Không gộp khi tiền tố là quan hệ với người kia ("vo_ong_tu" khác "ong_tu").
    """
    if shorter.count("_") < 1 or not longer.endswith("_" + shorter):
        return False
    # Tên ngắn đã mở đầu bằng xưng hô ("ông Tư"): mọi tiền tố đều chỉ người khác.
    if shorter.split("_", 1)[0] in _HONORIFIC_WORDS:
        return False
    prefix_words = longer[: -(len(shorter) + 1)].split("_")
    for index, word in enumerate(prefix_words):
        # "ban" chỉ là quan hệ ("bạn thân") khi đứng đầu tiền tố; "Trưởng ban" là chức danh.
        if word in _RELATION_WORDS and not (word == "ban" and index > 0):
            return False
    return True


def _titled_match(a_key: str, b_key: str) -> bool:
    return _is_name_with_prefix(a_key, b_key) or _is_name_with_prefix(b_key, a_key)


def find_matching_name(names: list[str], name: str) -> int | None:
    """Vị trí của tên trùng `name` sau khi bỏ dấu; nếu không có, tên chỉ khác ở chức danh phía trước.

    Tên ngắn phải có ít nhất hai chữ (họ tên) và chỉ khớp đúng một tên, để "Minh" không gộp nhầm
    "Trần Minh" với "Nguyễn Văn Minh".
    """
    key = normalize_vi_key(name)
    if not key:
        return None
    keys = [normalize_vi_key(n) for n in names]
    exact = next((i for i, k in enumerate(keys) if k == key), None)
    if exact is not None:
        return exact
    candidates = [i for i, k in enumerate(keys) if k and _titled_match(k, key)]
    return candidates[0] if len(candidates) == 1 else None


def find_matching_npc(npcs: list[NpcRelation], name: str) -> NpcRelation | None:
    """NPC cùng người với `name` (xem `find_matching_name`)."""
    index = find_matching_name([n.name for n in npcs], name)
    return npcs[index] if index is not None else None


def _cap_stat_gain(delta: int, prev: int, max_value: int) -> int:
    """Trần cộng cho chỉ số phụ: tối đa +5/lượt, giảm dần khi chỉ số tiến gần trần."""
    gain = min(delta, MAX_STAT_GAIN_PER_TURN)
    headroom = (max_value - prev) / max_value if max_value > 0 else 0.0
    if headroom >= STAT_HEADROOM_FULL_RATIO:
        return gain
    if headroom >= STAT_HEADROOM_HALF_RATIO:
        return gain // 2
    return 1 if delta >= STAT_NEAR_MAX_MIN_DELTA else 0


def apply_turn_state_update(
    current_stats: list[StatItem],
    current_inventory: list[str],
    current_npcs: list[NpcRelation],
    output: TurnOutput,
    *,
    next_turn_number: int,
    target_turns: int,
    previous_memory_summary: str = "",
) -> AppliedTurnState:
    next_stats = [s.model_copy(deep=True) for s in current_stats]
    applied_stat_deltas: list[StatDelta] = []

    for raw_delta in output.statDeltas:
        if not raw_delta.delta:
            continue
        clamped_delta = _clamp(int(raw_delta.delta), -30, 20)
        target_norm = normalize_vi_key(raw_delta.key)
        target = next(
            (
                s
                for s in next_stats
                if normalize_vi_key(s.key) == target_norm
                or normalize_vi_key(s.label) == target_norm
            ),
            None,
        )
        if target is None:
            continue

        prev_val = target.value
        if clamped_delta > 0 and not target.isKey:
            clamped_delta = _cap_stat_gain(clamped_delta, prev_val, target.max)
        new_val = _clamp(prev_val + clamped_delta, 0, target.max)
        actual_delta = new_val - prev_val
        target.value = new_val

        if actual_delta != 0:
            applied_stat_deltas.append(
                StatDelta(
                    key=target.key,
                    label=target.label,
                    delta=actual_delta,
                    reason=raw_delta.reason.strip()[:120],
                    previousValue=prev_val,
                    newValue=new_val,
                )
            )

    # Cập nhật túi đồ (giới hạn số món thêm & độ dài tên món chống prompt injection)
    next_inventory = list(current_inventory)
    added_items: list[str] = []
    removed_items: list[str] = []

    for to_remove in output.inventoryRemove:
        clean = to_remove.strip()[:MAX_ITEM_NAME_LEN]
        if not clean:
            continue
        norm_rem = normalize_vi_key(clean)
        idx = next(
            (i for i, item in enumerate(next_inventory) if normalize_vi_key(item) == norm_rem),
            None,
        )
        if idx is not None:
            removed_items.append(next_inventory.pop(idx))

    for to_add in output.inventoryAdd:
        if len(added_items) >= MAX_INVENTORY_ADD_PER_TURN:
            break
        clean = to_add.strip()[:MAX_ITEM_NAME_LEN]
        if not clean:
            continue
        norm_add = normalize_vi_key(clean)
        if not any(normalize_vi_key(item) == norm_add for item in next_inventory):
            next_inventory.append(clean)
            added_items.append(clean)

    # Cập nhật quan hệ NPC
    next_npcs = [n.model_copy(deep=True) for n in current_npcs]
    applied_npc_deltas: list[NpcDelta] = []

    for npc_update in output.npcUpdates:
        clean_name = npc_update.name.strip()[:80]
        if not clean_name:
            continue
        clamped_aff = _clamp(int(npc_update.affinityDelta), -25, 25)
        existing = find_matching_npc(next_npcs, clean_name)
        clean_role = (npc_update.role or "Nhân vật phụ").strip()[:80]
        clean_note = (npc_update.statusNote or "").strip()[:240]

        if existing is not None:
            existing.affinity = _clamp(existing.affinity + clamped_aff, -100, 100)
            if clean_role:
                existing.role = clean_role
            if clean_note:
                existing.statusNote = clean_note
        else:
            next_npcs.append(
                NpcRelation(
                    name=clean_name,
                    role=clean_role or "Nhân vật phụ",
                    affinity=_clamp(clamped_aff, -100, 100),
                    statusNote=clean_note or "Vừa chạm mặt trong diễn biến mới.",
                )
            )

        applied_npc_deltas.append(
            NpcDelta(
                name=clean_name,
                role=clean_role or "Nhân vật phụ",
                affinityDelta=clamped_aff,
                statusNote=clean_note,
            )
        )

    # Kiểm tra trạng thái thắng / thua
    key_stat = next((s for s in next_stats if s.isKey), next_stats[0] if next_stats else None)
    next_status: GameStatus = output.gameStatus

    # Chỉ nhận kết thắng từ lượt mốc cao trào trở đi.
    if next_status == "victory" and next_turn_number < beat_turns(target_turns)["climax"]:
        next_status = "ongoing"

    if key_stat is not None and key_stat.value <= 0:
        next_status = "bad_ending"

    # Lượt `target_turns` mà AI chưa kết là lượt dự phòng; qua lượt dự phòng thì server tự chốt kết.
    forced_ending = False
    if next_status == "ongoing" and next_turn_number > target_turns:
        forced_ending = True
        key_alive = key_stat is not None and key_stat.value > key_stat.max * FORCED_VICTORY_KEY_RATIO
        next_status = "victory" if key_alive else "bad_ending"

    # Chuẩn hóa 3 lựa chọn (cắt nếu thừa, bù nếu thiếu khi ongoing)
    normalized_choices = [c.strip() for c in output.choices if c.strip()][:3]
    if next_status == "ongoing" and len(normalized_choices) < 3:
        fallbacks = [
            "Quan sát kỹ xung quanh để tìm sơ hở trước khi hành động",
            "Chủ động bước lên đối chất trực tiếp để phá vỡ thế bế tắc",
            "Kiểm tra lại vật phẩm đang giữ để tìm hướng ứng biến phù hợp hơn",
        ]
        for fb in fallbacks:
            if len(normalized_choices) >= 3:
                break
            normalized_choices.append(fb)
    elif next_status != "ongoing":
        normalized_choices = []

    previous_mem = (previous_memory_summary or "").strip()
    legacy_mem = (output.updatedMemorySummary or "").strip()
    if output.memoryUpdate.has_content():
        sanitized_memory = merge_memory(previous_mem, output.memoryUpdate)
    elif not previous_mem and legacy_mem:
        # Trường cũ chỉ dùng khi chưa có ký ức; không bao giờ ghi đè ký ức đã có.
        sanitized_memory = truncate_memory_summary(legacy_mem, MAX_MEMORY_SUMMARY_LEN)
    else:
        sanitized_memory = truncate_memory_summary(previous_mem, MAX_MEMORY_SUMMARY_LEN)

    return AppliedTurnState(
        next_stats=next_stats,
        next_inventory=next_inventory,
        next_npcs=next_npcs,
        state_diff=StateDiff(
            statDeltas=applied_stat_deltas,
            inventoryAdd=added_items,
            inventoryRemove=removed_items,
            npcUpdates=applied_npc_deltas,
        ),
        next_status=next_status,
        normalized_choices=normalized_choices,
        sanitized_memory=sanitized_memory,
        forced_ending=forced_ending,
    )
