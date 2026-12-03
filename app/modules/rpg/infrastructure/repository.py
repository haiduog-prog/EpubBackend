from __future__ import annotations

import json
import time
import uuid
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError

from app.db.session import db_session
from app.modules.rpg.domain.rules import normalize_vi_key
from app.modules.rpg.domain.seed_stories import load_seed_stories
from app.modules.rpg.domain.story_arc import DEFAULT_TARGET_TURNS, act_for, effective_target
from app.modules.rpg.models import (
    RpgPlaySessionModel,
    RpgStoryTemplateModel,
    RpgStoryTurnModel,
)
from app.modules.rpg.schemas import (
    CoverStyle,
    GameStatus,
    NpcRelation,
    PlaySessionInternal,
    ProtagonistProfile,
    ReadingStyle,
    StateDiff,
    StatItem,
    StoryOutline,
    StoryTemplateInternal,
    StoryTurnDTO,
)


class TurnConflictError(Exception):
    """Raised when concurrent turn submission conflicts on turn_count or unique turn_number."""


def _safe_json(raw: str | None, fallback: Any) -> Any:
    if not raw:
        return fallback
    try:
        return json.loads(raw)
    except Exception:
        return fallback


def _map_template(row: RpgStoryTemplateModel) -> StoryTemplateInternal:
    cover = _safe_json(
        row.cover_style_json,
        {
            "gradientFrom": "#18181b",
            "gradientVia": "#27272a",
            "gradientTo": "#09090b",
            "accent": "#06b6d4",
            "motif": "quill",
            "badge": "Truyện nhập vai",
        },
    )
    protagonist = _safe_json(
        row.protagonist_json,
        {"name": "Nhân vật chính", "role": "Lữ khách", "personality": "Điềm tĩnh", "flaw": "Bí ẩn"},
    )
    return StoryTemplateInternal(
        id=row.id,
        slug=row.slug,
        title=row.title,
        genre=row.genre,  # type: ignore[arg-type]
        tagline=row.tagline,
        synopsis=row.synopsis,
        coverStyle=CoverStyle(**cover),
        protagonist=ProtagonistProfile(**protagonist),
        worldPrompt=row.world_prompt,
        initialStats=[StatItem(**s) for s in _safe_json(row.initial_stats_json, [])],
        initialInventory=list(_safe_json(row.initial_inventory_json, [])),
        initialNpcs=[NpcRelation(**n) for n in _safe_json(row.initial_npcs_json, [])],
        openingScene=row.opening_scene,
        openingChoices=list(_safe_json(row.opening_choices_json, [])),
        readCount=int(row.read_count or 0),
        isCustom=bool(row.is_custom),
        createdAt=int(row.created_at or 0),
    )


def _parse_outline(raw: str | None) -> StoryOutline | None:
    data = _safe_json(raw, None)
    if not isinstance(data, dict):
        return None
    try:
        return StoryOutline.model_validate(data)
    except (ValueError, TypeError):
        return None


def _map_session(row: RpgPlaySessionModel) -> PlaySessionInternal:
    protagonist = _safe_json(
        row.protagonist_json,
        {"name": "Bạn", "role": "Nhân vật chính", "personality": "Kiên cường", "flaw": "Chưa rõ"},
    )
    status_val: GameStatus = (
        row.status if row.status in ("ongoing", "victory", "bad_ending") else "ongoing"  # type: ignore[assignment]
    )
    style_val: ReadingStyle = "brief" if row.reading_style == "brief" else "medium"
    turn_count = int(row.turn_count or 1)
    target = effective_target(row.target_turns, turn_count)
    return PlaySessionInternal(
        id=row.id,
        ownerId=row.owner_id,
        templateId=row.template_id,
        title=row.title,
        genre=row.genre,  # type: ignore[arg-type]
        readingStyle=style_val,
        protagonist=ProtagonistProfile(**protagonist),
        worldPrompt=row.world_prompt,
        stats=[StatItem(**s) for s in _safe_json(row.stats_json, [])],
        inventory=list(_safe_json(row.inventory_json, [])),
        npcs=[NpcRelation(**n) for n in _safe_json(row.npcs_json, [])],
        memorySummary=row.memory_summary or "",
        status=status_val,
        turnCount=turn_count,
        updatedAt=int(row.updated_at or 0),
        targetTurns=target,
        act=act_for(turn_count, target),
        storyOutline=_parse_outline(row.story_outline),
    )


def _map_turn(row: RpgStoryTurnModel) -> StoryTurnDTO:
    raw_diff = _safe_json(row.state_diff_json, None)
    state_diff = StateDiff(**raw_diff) if isinstance(raw_diff, dict) else None
    return StoryTurnDTO(
        id=row.id,
        sessionId=row.session_id,
        turnNumber=int(row.turn_number),
        chapterTitle=row.chapter_title,
        userAction=row.user_action,
        narrative=row.narrative,
        choices=list(_safe_json(row.choices_json, [])),
        stateDiff=state_diff,
        createdAt=int(row.created_at or 0),
    )


class RpgRepository:
    def upsert_seed_templates(self, stories: list[StoryTemplateInternal] | None = None) -> int:
        """Idempotent upsert by slug; updates content without overwriting real read_count."""
        items = stories if stories is not None else load_seed_stories()
        if not items:
            return 0

        with db_session() as db:
            dialect = db.bind.dialect.name if db.bind is not None else "sqlite"
            insert_fn = pg_insert if dialect == "postgresql" else sqlite_insert

            for story in items:
                values = {
                    "id": story.id,
                    "slug": story.slug,
                    "title": story.title,
                    "genre": story.genre,
                    "tagline": story.tagline,
                    "synopsis": story.synopsis,
                    "cover_style_json": story.coverStyle.model_dump_json(),
                    "protagonist_json": story.protagonist.model_dump_json(),
                    "world_prompt": story.worldPrompt,
                    "initial_stats_json": json.dumps([s.model_dump() for s in story.initialStats], ensure_ascii=False),
                    "initial_inventory_json": json.dumps(story.initialInventory, ensure_ascii=False),
                    "initial_npcs_json": json.dumps([n.model_dump() for n in story.initialNpcs], ensure_ascii=False),
                    "opening_scene": story.openingScene,
                    "opening_choices_json": json.dumps(story.openingChoices, ensure_ascii=False),
                    "read_count": story.readCount,
                    "is_custom": story.isCustom,
                    "created_at": story.createdAt,
                }
                stmt = insert_fn(RpgStoryTemplateModel).values(**values)
                update_cols = {k: v for k, v in values.items() if k not in {"id", "slug", "read_count"}}
                stmt = stmt.on_conflict_do_update(
                    index_elements=["slug"],
                    set_=update_cols,
                )
                db.execute(stmt)
            db.commit()
        return len(items)

    def list_templates(
        self,
        *,
        genre: str | None = None,
        q: str | None = None,
        sort: str = "popular",
    ) -> list[StoryTemplateInternal]:
        with db_session() as db:
            stmt = select(RpgStoryTemplateModel)
            if genre and genre != "all":
                stmt = stmt.where(RpgStoryTemplateModel.genre == genre)
            if sort == "newest":
                stmt = stmt.order_by(RpgStoryTemplateModel.created_at.desc())
            else:
                stmt = stmt.order_by(RpgStoryTemplateModel.read_count.desc())
            rows = db.scalars(stmt).all()
            items = [_map_template(r) for r in rows]

        if q and q.strip():
            needle = normalize_vi_key(q.strip()).replace("_", " ")
            filtered: list[StoryTemplateInternal] = []
            for item in items:
                haystack = normalize_vi_key(
                    " ".join(
                        [
                            item.title,
                            item.tagline,
                            item.synopsis,
                            item.protagonist.name,
                            item.protagonist.role,
                            item.coverStyle.badge,
                        ]
                    )
                ).replace("_", " ")
                if needle in haystack:
                    filtered.append(item)
            return filtered
        return items

    def get_template_by_id(self, template_id: str) -> StoryTemplateInternal | None:
        with db_session() as db:
            row = db.get(RpgStoryTemplateModel, template_id)
            return _map_template(row) if row else None

    def list_sessions_by_owner(self, owner_id: str) -> list[PlaySessionInternal]:
        with db_session() as db:
            stmt = (
                select(RpgPlaySessionModel)
                .where(RpgPlaySessionModel.owner_id == owner_id)
                .order_by(RpgPlaySessionModel.updated_at.desc())
            )
            return [_map_session(r) for r in db.scalars(stmt).all()]

    def get_session_by_id(
        self, session_id: str, owner_id: str
    ) -> PlaySessionInternal | None:
        with db_session() as db:
            stmt = select(RpgPlaySessionModel).where(
                RpgPlaySessionModel.id == session_id,
                RpgPlaySessionModel.owner_id == owner_id,
            )
            row = db.scalar(stmt)
            return _map_session(row) if row else None

    def get_turns_by_session_id(self, session_id: str) -> list[StoryTurnDTO]:
        with db_session() as db:
            stmt = (
                select(RpgStoryTurnModel)
                .where(RpgStoryTurnModel.session_id == session_id)
                .order_by(RpgStoryTurnModel.turn_number.asc())
            )
            return [_map_turn(r) for r in db.scalars(stmt).all()]

    def count_user_turns_since(self, owner_id: str, since_ms: int) -> int:
        with db_session() as db:
            stmt = (
                select(func.count(RpgStoryTurnModel.id))
                .join(RpgPlaySessionModel, RpgStoryTurnModel.session_id == RpgPlaySessionModel.id)
                .where(
                    RpgPlaySessionModel.owner_id == owner_id,
                    RpgStoryTurnModel.turn_number > 1,
                    RpgStoryTurnModel.created_at >= since_ms,
                )
            )
            return int(db.scalar(stmt) or 0)

    def count_user_sessions_since(self, owner_id: str, since_ms: int) -> int:
        with db_session() as db:
            stmt = select(func.count(RpgPlaySessionModel.id)).where(
                RpgPlaySessionModel.owner_id == owner_id,
                RpgPlaySessionModel.created_at >= since_ms,
            )
            return int(db.scalar(stmt) or 0)

    def create_session(
        self,
        *,
        owner_id: str,
        template_id: str | None,
        title: str,
        genre: str,
        reading_style: ReadingStyle,
        protagonist: ProtagonistProfile,
        world_prompt: str,
        stats: list[StatItem],
        inventory: list[str],
        npcs: list[NpcRelation],
        memory_summary: str,
        opening_chapter_title: str,
        opening_scene: str,
        opening_choices: list[str],
        target_turns: int = DEFAULT_TARGET_TURNS,
        story_outline: StoryOutline | None = None,
    ) -> tuple[PlaySessionInternal, StoryTurnDTO]:
        now = int(time.time() * 1000)
        session_id = f"ses_{uuid.uuid4().hex[:16]}"
        turn_id = f"trn_{uuid.uuid4().hex[:16]}"

        session_row = RpgPlaySessionModel(
            id=session_id,
            owner_id=owner_id,
            template_id=template_id,
            title=title,
            genre=genre,
            reading_style=reading_style,
            protagonist_json=protagonist.model_dump_json(),
            world_prompt=world_prompt,
            stats_json=json.dumps([s.model_dump() for s in stats], ensure_ascii=False),
            inventory_json=json.dumps(inventory, ensure_ascii=False),
            npcs_json=json.dumps([n.model_dump() for n in npcs], ensure_ascii=False),
            memory_summary=memory_summary,
            status="ongoing",
            turn_count=1,
            target_turns=target_turns,
            story_outline=story_outline.model_dump_json() if story_outline is not None else None,
            created_at=now,
            updated_at=now,
        )
        turn_row = RpgStoryTurnModel(
            id=turn_id,
            session_id=session_id,
            turn_number=1,
            chapter_title=opening_chapter_title,
            user_action=None,
            narrative=opening_scene,
            choices_json=json.dumps(opening_choices, ensure_ascii=False),
            state_diff_json=None,
            created_at=now,
        )

        with db_session() as db:
            db.add(session_row)
            db.add(turn_row)
            if template_id:
                db.execute(
                    update(RpgStoryTemplateModel)
                    .where(RpgStoryTemplateModel.id == template_id)
                    .values(read_count=RpgStoryTemplateModel.read_count + 1)
                )
            db.commit()
            db.refresh(session_row)
            db.refresh(turn_row)
            return _map_session(session_row), _map_turn(turn_row)

    def append_turn_and_update_session(
        self,
        *,
        session_id: str,
        owner_id: str,
        expected_turn_count: int,
        chapter_title: str | None,
        user_action: str,
        narrative: str,
        choices: list[str],
        state_diff: StateDiff,
        next_stats: list[StatItem],
        next_inventory: list[str],
        next_npcs: list[NpcRelation],
        updated_memory_summary: str,
        next_status: GameStatus,
        target_turns: int,
    ) -> tuple[PlaySessionInternal, StoryTurnDTO]:
        now = int(time.time() * 1000)
        next_turn_number = expected_turn_count + 1
        turn_id = f"trn_{uuid.uuid4().hex[:16]}"

        turn_row = RpgStoryTurnModel(
            id=turn_id,
            session_id=session_id,
            turn_number=next_turn_number,
            chapter_title=chapter_title,
            user_action=user_action,
            narrative=narrative,
            choices_json=json.dumps(choices, ensure_ascii=False),
            state_diff_json=state_diff.model_dump_json(),
            created_at=now,
        )

        with db_session() as db:
            try:
                res = db.execute(
                    update(RpgPlaySessionModel)
                    .where(
                        RpgPlaySessionModel.id == session_id,
                        RpgPlaySessionModel.owner_id == owner_id,
                        RpgPlaySessionModel.turn_count == expected_turn_count,
                    )
                    .values(
                        stats_json=json.dumps([s.model_dump() for s in next_stats], ensure_ascii=False),
                        inventory_json=json.dumps(next_inventory, ensure_ascii=False),
                        npcs_json=json.dumps([n.model_dump() for n in next_npcs], ensure_ascii=False),
                        memory_summary=updated_memory_summary,
                        status=next_status,
                        turn_count=next_turn_number,
                        target_turns=target_turns,
                        updated_at=now,
                    )
                )
                if res.rowcount != 1:
                    db.rollback()
                    raise TurnConflictError("Phiên chơi đã thay đổi bởi một yêu cầu khác.")

                db.add(turn_row)
                db.commit()
            except IntegrityError as exc:
                db.rollback()
                raise TurnConflictError("Lượt chơi này đã tồn tại (xung đột đồng thời).") from exc

            session_row = db.get(RpgPlaySessionModel, session_id)
            assert session_row is not None
            db.refresh(turn_row)
            return _map_session(session_row), _map_turn(turn_row)

    def update_session_reading_style(
        self, session_id: str, owner_id: str, reading_style: ReadingStyle
    ) -> PlaySessionInternal | None:
        with db_session() as db:
            stmt = select(RpgPlaySessionModel).where(
                RpgPlaySessionModel.id == session_id,
                RpgPlaySessionModel.owner_id == owner_id,
            )
            row = db.scalar(stmt)
            if not row:
                return None
            row.reading_style = reading_style
            row.updated_at = int(time.time() * 1000)
            db.commit()
            db.refresh(row)
            return _map_session(row)

    def delete_session(self, session_id: str, owner_id: str) -> bool:
        with db_session() as db:
            stmt = select(RpgPlaySessionModel).where(
                RpgPlaySessionModel.id == session_id,
                RpgPlaySessionModel.owner_id == owner_id,
            )
            row = db.scalar(stmt)
            if not row:
                return False
            db.query(RpgStoryTurnModel).filter(RpgStoryTurnModel.session_id == session_id).delete(
                synchronize_session=False
            )
            db.delete(row)
            db.commit()
            return True


rpg_repository = RpgRepository()
