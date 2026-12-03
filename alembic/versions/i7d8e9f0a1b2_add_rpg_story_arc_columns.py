"""add rpg story arc columns (target turns, hidden outline)

Revision ID: i7d8e9f0a1b2
Revises: h6c7d8e9f0a1
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "i7d8e9f0a1b2"
down_revision: Union[str, Sequence[str], None] = "h6c7d8e9f0a1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("rpg_play_sessions") as batch:
        batch.add_column(sa.Column("target_turns", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("story_outline", sa.Text(), nullable=True))


def downgrade() -> None:
    # recreate="never": SQLite >= 3.35 xóa cột bằng ALTER TABLE trực tiếp. Dựng lại bảng sẽ DROP bảng cũ
    # khi foreign_keys=ON và kéo theo ON DELETE CASCADE xóa sạch rpg_story_turns.
    with op.batch_alter_table("rpg_play_sessions", recreate="never") as batch:
        batch.drop_column("story_outline")
        batch.drop_column("target_turns")
