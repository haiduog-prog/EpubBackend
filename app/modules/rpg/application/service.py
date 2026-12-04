from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Any

from app.config import settings
from app.modules.rpg.domain.genres import clone_default_stats, get_genre_config
from app.modules.rpg.domain.story_arc import STORY_LENGTH_TURNS
from app.modules.rpg.domain.rules import (
    MEMORY_SECTION_LABELS,
    apply_turn_state_update,
    format_memory_sections,
    truncate_memory_summary,
)
from app.modules.rpg.infrastructure.ai_config import get_effective_ai_config
from app.modules.rpg.infrastructure.gemini_engine import (
    CASE_FILE_BUDGET_SEC,
    OUTLINE_BUDGET_SEC,
    generate_case_file,
    generate_custom_story_opening,
    generate_custom_story_outline,
    generate_next_story_turn,
    generate_story_outline,
)
from app.modules.rpg.infrastructure.repository import RpgRepository, TurnConflictError, rpg_repository
from app.modules.rpg.schemas import (
    PlaySessionPublicDTO,
    ReadingStyle,
    StartCustomRequest,
    StartTemplateRequest,
    StateDiff,
    StoryTemplatePublicDTO,
    StoryTurnDTO,
    TurnActionRequest,
    to_public_session,
    to_public_template,
)

logger = logging.getLogger(__name__)

LOCAL_DEV_ENVS = {"local", "dev", "development", "test"}
DAY_MS = 24 * 60 * 60 * 1000
# Tổng thời gian cho việc tạo truyện tự tạo (mở màn + dàn ý dự phòng + hồ sơ vụ án), dưới timeout 90s của client.
CUSTOM_START_BUDGET_SEC = 75.0


def _format_memory(time_note: str, goal: str, clues: str, events: str) -> str:
    """Ký ức 4 mục theo thứ tự MEMORY_SECTION_LABELS."""
    values = (time_note, goal, clues, events)
    return format_memory_sections(dict(zip(MEMORY_SECTION_LABELS, values)))


class QuotaExceededError(Exception):
    """Raised when user exceeds daily RPG turn or session quota."""


class SessionNotFoundError(Exception):
    """Raised when session does not exist or is not owned by user."""


class SessionClosedError(Exception):
    """Raised when attempting to submit a turn to a completed session."""


class TemplateNotFoundError(Exception):
    """Raised when template_id does not exist."""


class InvalidChoiceError(Exception):
    """Raised when selected choiceIndex does not exist on latest turn."""


def _daily_limit(env_name: str, prod_default: int) -> int:
    raw = os.getenv(env_name, "").strip()
    if raw:
        try:
            return max(0, int(raw))
        except ValueError:
            pass
    app_env = os.getenv("APP_ENV", settings.app_env or "development").strip().lower()
    if app_env in LOCAL_DEV_ENVS:
        return 0  # Unlimited in local/dev by default unless explicitly configured
    return prod_default


def _hard_turn_limit(soft: int) -> int:
    raw = os.getenv("RPG_DAILY_TURN_HARD_LIMIT", "").strip()
    if raw:
        try:
            return max(soft, int(raw))
        except ValueError:
            pass
    return soft * 2


class RpgService:
    def __init__(self, repo: RpgRepository = rpg_repository) -> None:
        self.repo = repo
        self._locks: dict[str, asyncio.Lock] = {}
        self._start_locks: dict[str, asyncio.Lock] = {}

    def _get_lock(self, session_id: str) -> asyncio.Lock:
        lock = self._locks.get(session_id)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[session_id] = lock
        return lock

    def _get_start_lock(self, owner_id: str) -> asyncio.Lock:
        """Khóa mở truyện theo người chơi: kiểm tra quota và tạo phiên phải liền một khối,
        vì giữa hai bước có lệnh gọi AI chậm (dàn ý, chương mở đầu)."""
        lock = self._start_locks.get(owner_id)
        if lock is None:
            lock = asyncio.Lock()
            self._start_locks[owner_id] = lock
        return lock

    def check_turn_quota(self, owner_id: str, *, starting_new_story: bool) -> None:
        """Giới hạn mềm chặn mở truyện mới; trần cứng chặn mọi lượt, kể cả truyện đang dở."""
        soft = _daily_limit("RPG_DAILY_TURN_LIMIT", 50)
        if soft <= 0:
            return
        hard = _hard_turn_limit(soft)
        since_ms = int(time.time() * 1000) - DAY_MS
        used = self.repo.count_user_turns_since(owner_id, since_ms)
        if starting_new_story and used >= soft:
            raise QuotaExceededError(
                f"Bạn đã dùng hết {soft} lượt nhập vai trong 24 giờ qua nên chưa mở được truyện mới. "
                "Bạn vẫn có thể chơi tiếp các truyện đang dở trong Tủ truyện."
            )
        if used >= hard:
            raise QuotaExceededError(
                f"Bạn đã chơi tới giới hạn tối đa {hard} lượt trong 24 giờ qua. Vui lòng quay lại sau."
            )

    def check_session_quota(self, owner_id: str) -> None:
        limit = _daily_limit("RPG_DAILY_SESSION_LIMIT", 15)
        if limit <= 0:
            return
        since_ms = int(time.time() * 1000) - DAY_MS
        used = self.repo.count_user_sessions_since(owner_id, since_ms)
        if used >= limit:
            raise QuotaExceededError(
                f"Bạn đã khởi tạo tối đa {limit} phiên truyện mới trong 24 giờ qua. Vui lòng chơi tiếp trong Tủ truyện."
            )

    def list_templates(
        self, *, genre: str | None = None, q: str | None = None, sort: str = "popular"
    ) -> list[StoryTemplatePublicDTO]:
        return [to_public_template(t) for t in self.repo.list_templates(genre=genre, q=q, sort=sort)]

    def list_sessions(self, owner_id: str) -> list[PlaySessionPublicDTO]:
        return [to_public_session(s) for s in self.repo.list_sessions_by_owner(owner_id)]

    def get_session_detail(
        self, session_id: str, owner_id: str
    ) -> tuple[PlaySessionPublicDTO, list[StoryTurnDTO]]:
        session = self.repo.get_session_by_id(session_id, owner_id)
        if session is None:
            raise SessionNotFoundError("Không tìm thấy phiên truyện này.")
        turns = self.repo.get_turns_by_session_id(session.id)
        return to_public_session(session), turns

    async def start_from_template(
        self, owner_id: str, req: StartTemplateRequest
    ) -> tuple[PlaySessionPublicDTO, StoryTurnDTO]:
        async with self._get_start_lock(owner_id):
            return await self._start_from_template_locked(owner_id, req)

    async def _start_from_template_locked(
        self, owner_id: str, req: StartTemplateRequest
    ) -> tuple[PlaySessionPublicDTO, StoryTurnDTO]:
        self.check_session_quota(owner_id)
        self.check_turn_quota(owner_id, starting_new_story=True)
        tpl = self.repo.get_template_by_id(req.templateId)
        if tpl is None:
            raise TemplateNotFoundError("Không tìm thấy truyện mẫu yêu cầu.")

        target_turns = STORY_LENGTH_TURNS[req.storyLength]
        outline = await generate_story_outline(tpl, target_turns)
        case_file = await generate_case_file(
            label=f"template {tpl.id}",
            genre=tpl.genre,
            title=tpl.title,
            synopsis=tpl.synopsis,
            protagonist=tpl.protagonist,
            opening_scene=tpl.openingScene,
            world_prompt=tpl.worldPrompt,
            outline=outline,
            npcs=list(tpl.initialNpcs),
        )
        if outline is not None and case_file is not None:
            outline = outline.model_copy(update={"caseFile": case_file})

        session, first_turn = self.repo.create_session(
            owner_id=owner_id,
            template_id=tpl.id,
            title=tpl.title,
            genre=tpl.genre,
            reading_style=req.readingStyle,
            protagonist=tpl.protagonist,
            world_prompt=tpl.worldPrompt,
            stats=[s.model_copy(deep=True) for s in tpl.initialStats],
            inventory=list(tpl.initialInventory),
            npcs=[n.model_copy(deep=True) for n in tpl.initialNpcs],
            memory_summary=_format_memory(
                "(chưa rõ)",
                "(chưa rõ)",
                "(chưa có)",
                f"{tpl.protagonist.name} ({tpl.protagonist.role}) bắt đầu câu chuyện “{tpl.title}”. {tpl.tagline}.",
            ),
            opening_chapter_title="Chương 1: Khởi Đầu",
            opening_scene=tpl.openingScene,
            opening_choices=list(tpl.openingChoices),
            target_turns=target_turns,
            story_outline=outline,
        )
        return to_public_session(session), first_turn

    async def start_custom_story(
        self, owner_id: str, req: StartCustomRequest
    ) -> tuple[PlaySessionPublicDTO, StoryTurnDTO]:
        async with self._get_start_lock(owner_id):
            return await self._start_custom_story_locked(owner_id, req)

    async def _start_custom_story_locked(
        self, owner_id: str, req: StartCustomRequest
    ) -> tuple[PlaySessionPublicDTO, StoryTurnDTO]:
        self.check_session_quota(owner_id)
        self.check_turn_quota(owner_id, starting_new_story=True)

        target_turns = STORY_LENGTH_TURNS[req.storyLength]
        genre_cfg = get_genre_config(req.genre)
        stats = clone_default_stats(req.genre)
        if req.bonusStats:
            remaining = 15
            for stat in stats:
                requested = max(0, min(remaining, int(req.bonusStats.get(stat.key, 0))))
                stat.value = min(stat.max, stat.value + requested)
                remaining -= requested

        started = time.monotonic()
        opening = await generate_custom_story_opening(req, target_turns)
        story_outline = opening.storyOutline
        if story_outline is None:
            # Chương mở màn trả dàn ý hỏng hoặc thiếu: gọi riêng một lần, trong phần thời gian còn lại.
            remaining = CUSTOM_START_BUDGET_SEC - (time.monotonic() - started)
            story_outline = await generate_custom_story_outline(
                req, opening, target_turns, budget_sec=min(OUTLINE_BUDGET_SEC, remaining)
            )
        case_file = await generate_case_file(
            label="custom story",
            genre=req.genre,
            title=req.title,
            synopsis=f"{req.worldSetting} Mục tiêu của người chơi: {req.goal}",
            protagonist=req.protagonist,
            opening_scene=opening.openingScene,
            world_prompt=opening.worldSecretsPrompt or req.worldSetting,
            outline=story_outline,
            npcs=list(opening.starterNpcs),
            budget_sec=min(CASE_FILE_BUDGET_SEC, CUSTOM_START_BUDGET_SEC - (time.monotonic() - started)),
        )
        if story_outline is not None and case_file is not None:
            story_outline = story_outline.model_copy(update={"caseFile": case_file})
        # Mục tiêu người chơi tự đặt là thông tin công khai: luôn gắn vào luật thế giới để AI
        # không coi nó là bí mật ẩn và bỏ rơi nó.
        world_prompt = (
            opening.worldSecretsPrompt.strip() or f"Bối cảnh: {req.worldSetting}"
        ) + (
            "\n\nMỤC TIÊU CỦA NGƯỜI CHƠI (công khai — người chơi đã biết từ đầu, "
            f"không phải bí mật): {req.goal}"
        )
        memory_summary = truncate_memory_summary(
            opening.initialMemorySummary.strip()
            or _format_memory(
                "(chưa rõ)",
                req.goal,
                "(chưa có)",
                f"{req.protagonist.name} bắt đầu câu chuyện “{req.title}”.",
            )
        )

        session, first_turn = self.repo.create_session(
            owner_id=owner_id,
            template_id=None,
            title=req.title,
            genre=req.genre,
            reading_style=req.readingStyle,
            protagonist=req.protagonist,
            world_prompt=world_prompt,
            stats=stats,
            inventory=list(genre_cfg.default_inventory),
            npcs=list(opening.starterNpcs),
            memory_summary=memory_summary,
            opening_chapter_title=opening.chapterTitle or "Chương 1: Khởi Đầu",
            opening_scene=opening.openingScene,
            opening_choices=list(opening.openingChoices),
            target_turns=target_turns,
            story_outline=story_outline,
        )
        return to_public_session(session), first_turn

    async def play_turn(
        self, session_id: str, owner_id: str, req: TurnActionRequest
    ) -> dict[str, Any]:
        # 1. Verify ownership first
        pre_session = self.repo.get_session_by_id(session_id, owner_id)
        if pre_session is None:
            raise SessionNotFoundError("Không tìm thấy phiên nhập vai.")

        # 2. Check daily quota before acquiring lock / calling AI
        self.check_turn_quota(owner_id, starting_new_story=False)

        # 3. Per-session lock (fast-reject duplicate concurrent requests)
        lock = self._get_lock(session_id)
        if lock.locked():
            raise TurnConflictError("Lượt trước đang được AI xử lý, vui lòng chờ hoàn tất.")

        async with lock:
            # 4. Re-read fresh state AFTER acquiring lock
            session = self.repo.get_session_by_id(session_id, owner_id)
            if session is None:
                raise SessionNotFoundError("Không tìm thấy phiên nhập vai.")
            if session.status != "ongoing":
                raise SessionClosedError("Câu chuyện này đã khép lại. Bạn có thể tạo tuyến chơi mới!")

            existing_turns = self.repo.get_turns_by_session_id(session.id)
            latest_turn = existing_turns[-1] if existing_turns else None

            if req.customText:
                user_action = req.customText
            else:
                idx = req.choiceIndex if req.choiceIndex is not None else 0
                if not latest_turn or idx < 0 or idx >= len(latest_turn.choices):
                    raise InvalidChoiceError("Lựa chọn không tồn tại ở lượt hiện tại.")
                user_action = latest_turn.choices[idx]

            # 5. Async non-blocking Gemini call
            output = await generate_next_story_turn(session, existing_turns, user_action)

            # 6. Apply pure RPG rules
            next_turn_number = session.turnCount + 1
            applied = apply_turn_state_update(
                session.stats,
                session.inventory,
                session.npcs,
                output,
                next_turn_number=next_turn_number,
                target_turns=session.targetTurns,
                previous_memory_summary=session.memorySummary,
            )

            if applied.forced_ending:
                logger.warning(
                    "RPG forced ending session=%s turn=%d target=%d status=%s",
                    session.id,
                    next_turn_number,
                    session.targetTurns,
                    applied.next_status,
                )

            # 7. Conditional atomic DB write (cross-worker race safe)
            updated_session, new_turn = self.repo.append_turn_and_update_session(
                session_id=session.id,
                owner_id=owner_id,
                expected_turn_count=session.turnCount,
                chapter_title=output.chapterTitle.strip() or None,
                user_action=user_action,
                narrative=output.narrative.strip(),
                choices=applied.normalized_choices,
                state_diff=applied.state_diff,
                next_stats=applied.next_stats,
                next_inventory=applied.next_inventory,
                next_npcs=applied.next_npcs,
                updated_memory_summary=applied.sanitized_memory,
                next_status=applied.next_status,
                target_turns=session.targetTurns,
            )

            return {
                "session": to_public_session(updated_session).model_dump(),
                "turn": new_turn.model_dump(),
                "stateDiff": applied.state_diff.model_dump(),
                "aiMode": get_effective_ai_config().ai_mode,
            }

    def update_reading_style(
        self, session_id: str, owner_id: str, reading_style: ReadingStyle
    ) -> PlaySessionPublicDTO:
        updated = self.repo.update_session_reading_style(session_id, owner_id, reading_style)
        if updated is None:
            raise SessionNotFoundError("Không tìm thấy phiên chơi.")
        return to_public_session(updated)

    def delete_session(self, session_id: str, owner_id: str) -> bool:
        return self.repo.delete_session(session_id, owner_id)


rpg_service = RpgService()
