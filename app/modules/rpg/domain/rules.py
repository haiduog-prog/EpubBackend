from __future__ import annotations

import os
import re
import unicodedata
from dataclasses import dataclass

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
MAX_MEMORY_SUMMARY_LEN = 600


@dataclass
class AppliedTurnState:
    next_stats: list[StatItem]
    next_inventory: list[str]
    next_npcs: list[NpcRelation]
    state_diff: StateDiff
    next_status: GameStatus
    normalized_choices: list[str]
    sanitized_memory: str


def _clamp(val: int, lo: int, hi: int) -> int:
    return max(lo, min(hi, val))


def normalize_vi_key(text: str) -> str:
    nfd = unicodedata.normalize("NFD", text.strip().lower())
    without_marks = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")
    replaced = without_marks.replace("đ", "d")
    slug = re.sub(r"[^a-z0-9]+", "_", replaced)
    return slug.strip("_")


def get_min_turns_for_victory() -> int:
    raw = os.getenv("RPG_MIN_TURNS_FOR_VICTORY", "8").strip()
    try:
        return max(1, int(raw))
    except ValueError:
        return 8


def apply_turn_state_update(
    current_stats: list[StatItem],
    current_inventory: list[str],
    current_npcs: list[NpcRelation],
    output: TurnOutput,
    *,
    next_turn_number: int = 2,
    previous_memory_summary: str = "",
    min_turns_for_victory: int | None = None,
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
        norm_name = normalize_vi_key(clean_name)
        existing = next(
            (n for n in next_npcs if normalize_vi_key(n.name) == norm_name),
            None,
        )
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

    min_victory_turns = (
        min_turns_for_victory if min_turns_for_victory is not None else get_min_turns_for_victory()
    )
    if next_status == "victory" and next_turn_number < min_victory_turns:
        next_status = "ongoing"

    if key_stat is not None and key_stat.value <= 0:
        next_status = "bad_ending"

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
    sanitized_memory = raw_mem[:MAX_MEMORY_SUMMARY_LEN]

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
    )
