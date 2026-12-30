"""Configure speculative playback preparation."""

import sqlalchemy as sa

from alembic import op

revision = "playback_preload"
down_revision = "verify_chapters"


def upgrade() -> None:
    op.add_column("settings", sa.Column("playback_preload", sa.String(), nullable=False, server_default="transcode"))


def downgrade() -> None:
    op.drop_column("settings", "playback_preload")
