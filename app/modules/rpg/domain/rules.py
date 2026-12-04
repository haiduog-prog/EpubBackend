from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from app.modules.rpg.domain.story_arc import beat_turns
from app.modules.rpg.schemas import (
    GameStatus,
    NpcDelta,
    NpcRelation,
    StateDiff,
    StatDelta,
    StatItem,
    TurnOutput,
)

MAX_INVENTORY_ADD_PER_TURN = 3
MAX_ITEM_NAME_LEN = 80
MAX_MEMORY_SUMMARY_LEN = 3000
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


def _is_name_with_prefix(longer: str, shorter: str) -> bool:
    """`longer` là `shorter` có thêm chức danh hay xưng hô phía trước ("pho_tong_bien_tap_tong_khai" / "tong_khai")."""
    return shorter.count("_") >= 1 and longer.endswith("_" + shorter)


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

    raw_mem = (output.updatedMemorySummary or previous_memory_summary or "").strip()
    sanitized_memory = truncate_memory_summary(raw_mem, MAX_MEMORY_SUMMARY_LEN)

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
