"""add rpg story tables

Revision ID: g5b6c7d8e9f0
Revises: f4a5b6c7d8e9
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "g5b6c7d8e9f0"
down_revision: Union[str, Sequence[str], None] = "f4a5b6c7d8e9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "rpg_story_templates",
        sa.Column("id", sa.String(length=64), primary_key=True, nullable=False),
        sa.Column("slug", sa.String(length=160), nullable=False, unique=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("genre", sa.String(length=32), nullable=False),
        sa.Column("tagline", sa.Text(), nullable=False),
        sa.Column("synopsis", sa.Text(), nullable=False),
        sa.Column("cover_style_json", sa.Text(), nullable=False),
        sa.Column("protagonist_json", sa.Text(), nullable=False),
        sa.Column("world_prompt", sa.Text(), nullable=False),
        sa.Column("initial_stats_json", sa.Text(), nullable=False),
        sa.Column("initial_inventory_json", sa.Text(), nullable=False),
        sa.Column("initial_npcs_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("opening_scene", sa.Text(), nullable=False),
        sa.Column("opening_choices_json", sa.Text(), nullable=False),
        sa.Column("read_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("is_custom", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.BigInteger(), nullable=False),
    )
    op.create_index("ix_rpg_story_templates_genre", "rpg_story_templates", ["genre"])

    op.create_table(
        "rpg_play_sessions",
        sa.Column("id", sa.String(length=64), primary_key=True, nullable=False),
        sa.Column("owner_id", sa.String(length=128), nullable=False),
        sa.Column("template_id", sa.String(length=64), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("genre", sa.String(length=32), nullable=False),
        sa.Column("reading_style", sa.String(length=16), nullable=False, server_default="medium"),
        sa.Column("protagonist_json", sa.Text(), nullable=False),
        sa.Column("world_prompt", sa.Text(), nullable=False),
        sa.Column("stats_json", sa.Text(), nullable=False),
        sa.Column("inventory_json", sa.Text(), nullable=False),
        sa.Column("npcs_json", sa.Text(), nullable=False),
        sa.Column("memory_summary", sa.Text(), nullable=False, server_default=""),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="ongoing"),
        sa.Column("turn_count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("created_at", sa.BigInteger(), nullable=False),
        sa.Column("updated_at", sa.BigInteger(), nullable=False),
    )
    op.create_index(
        "idx_rpg_play_sessions_owner_updated",
        "rpg_play_sessions",
        ["owner_id", "updated_at"],
    )

    op.create_table(
        "rpg_story_turns",
        sa.Column("id", sa.String(length=64), primary_key=True, nullable=False),
        sa.Column(
            "session_id",
            sa.String(length=64),
            sa.ForeignKey("rpg_play_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("turn_number", sa.Integer(), nullable=False),
        sa.Column("chapter_title", sa.String(length=200), nullable=True),
        sa.Column("user_action", sa.Text(), nullable=True),
        sa.Column("narrative", sa.Text(), nullable=False),
        sa.Column("choices_json", sa.Text(), nullable=False),
        sa.Column("state_diff_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.BigInteger(), nullable=False),
        sa.UniqueConstraint("session_id", "turn_number", name="uq_rpg_story_turns_session_turn"),
    )
    op.create_index(
        "idx_rpg_story_turns_session_created",
        "rpg_story_turns",
        ["session_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("idx_rpg_story_turns_session_created", table_name="rpg_story_turns")
    op.drop_table("rpg_story_turns")
    op.drop_index("idx_rpg_play_sessions_owner_updated", table_name="rpg_play_sessions")
    op.drop_table("rpg_play_sessions")
    op.drop_index("ix_rpg_story_templates_genre", table_name="rpg_story_templates")
    op.drop_table("rpg_story_templates")
