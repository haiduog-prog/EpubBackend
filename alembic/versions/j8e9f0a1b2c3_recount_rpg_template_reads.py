"""recount rpg template read counts from real play sessions

Số lượt đọc của truyện mẫu trước đây khởi điểm từ số giả trong seed_stories.json.
Đặt lại bằng số phiên chơi thật đã bắt đầu từ mỗi mẫu.

Revision ID: j8e9f0a1b2c3
Revises: i7d8e9f0a1b2
"""

from typing import Sequence, Union

from alembic import op


revision: str = "j8e9f0a1b2c3"
down_revision: Union[str, Sequence[str], None] = "i7d8e9f0a1b2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        UPDATE rpg_story_templates
        SET read_count = (
            SELECT COUNT(*)
            FROM rpg_play_sessions
            WHERE rpg_play_sessions.template_id = rpg_story_templates.id
        )
        """
    )


def downgrade() -> None:
    # Số giả cũ không khôi phục được và cũng không cần: chỉ dữ liệu, không đổi cấu trúc.
    pass
