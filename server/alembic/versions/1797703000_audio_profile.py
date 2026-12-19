"""Preserve ffprobe audio profiles for immersive track identification."""

import sqlalchemy as sa

from alembic import op

revision = "audio_profile"
down_revision = "recovery_community"


def upgrade() -> None:
    op.add_column("audio_track", sa.Column("profile", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("audio_track", "profile")
