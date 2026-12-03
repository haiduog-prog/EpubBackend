from sqlalchemy import (
    BigInteger,
    Boolean,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class RpgStoryTemplateModel(Base):
    __tablename__ = "rpg_story_templates"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    slug: Mapped[str] = mapped_column(String(160), nullable=False, unique=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    genre: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    tagline: Mapped[str] = mapped_column(Text, nullable=False)
    synopsis: Mapped[str] = mapped_column(Text, nullable=False)
    cover_style_json: Mapped[str] = mapped_column(Text, nullable=False)
    protagonist_json: Mapped[str] = mapped_column(Text, nullable=False)
    world_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    initial_stats_json: Mapped[str] = mapped_column(Text, nullable=False)
    initial_inventory_json: Mapped[str] = mapped_column(Text, nullable=False)
    initial_npcs_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    opening_scene: Mapped[str] = mapped_column(Text, nullable=False)
    opening_choices_json: Mapped[str] = mapped_column(Text, nullable=False)
    read_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_custom: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[int] = mapped_column(BigInteger, nullable=False)


class RpgPlaySessionModel(Base):
    __tablename__ = "rpg_play_sessions"
    __table_args__ = (
        Index("idx_rpg_play_sessions_owner_updated", "owner_id", "updated_at"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner_id: Mapped[str] = mapped_column(String(128), nullable=False)
    template_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    genre: Mapped[str] = mapped_column(String(32), nullable=False)
    reading_style: Mapped[str] = mapped_column(String(16), nullable=False, default="medium")
    protagonist_json: Mapped[str] = mapped_column(Text, nullable=False)
    world_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    stats_json: Mapped[str] = mapped_column(Text, nullable=False)
    inventory_json: Mapped[str] = mapped_column(Text, nullable=False)
    npcs_json: Mapped[str] = mapped_column(Text, nullable=False)
    memory_summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="ongoing")
    turn_count: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    # NULL = phiên tạo trước khi có độ dài truyện; số lượt hiệu lực tính ở story_arc.effective_target.
    target_turns: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # JSON StoryOutline, chỉ AI điều phối dùng; không bao giờ trả về API.
    story_outline: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[int] = mapped_column(BigInteger, nullable=False)
    updated_at: Mapped[int] = mapped_column(BigInteger, nullable=False)


class RpgStoryTurnModel(Base):
    __tablename__ = "rpg_story_turns"
    __table_args__ = (
        UniqueConstraint("session_id", "turn_number", name="uq_rpg_story_turns_session_turn"),
        Index("idx_rpg_story_turns_session_created", "session_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("rpg_play_sessions.id", ondelete="CASCADE"),
        nullable=False,
    )
    turn_number: Mapped[int] = mapped_column(Integer, nullable=False)
    chapter_title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    user_action: Mapped[str | None] = mapped_column(Text, nullable=True)
    narrative: Mapped[str] = mapped_column(Text, nullable=False)
    choices_json: Mapped[str] = mapped_column(Text, nullable=False)
    state_diff_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[int] = mapped_column(BigInteger, nullable=False)
