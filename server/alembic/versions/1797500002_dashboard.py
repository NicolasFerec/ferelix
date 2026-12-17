"""Track playback stalls and the configured order of library rows."""

import sqlalchemy as sa

from alembic import op

revision = "dashboard_sessions"
down_revision = "remove_compact_stills"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("playback_session", sa.Column("is_buffering", sa.Boolean(), nullable=False, server_default="0"))
    op.add_column("recommendation_row", sa.Column("position", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("recommendation_row", "position")
    op.drop_column("playback_session", "is_buffering")
