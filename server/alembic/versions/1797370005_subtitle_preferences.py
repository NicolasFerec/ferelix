"""Preserve subtitle accessibility and commentary flags and the user's SDH preference."""

import sqlalchemy as sa

from alembic import op

revision = "subtitle_preferences"
down_revision = "media_collections"
branch_labels = None
depends_on = None

_COLUMNS = (("user", "prefer_sdh"), ("subtitle_track", "hearing_impaired"), ("subtitle_track", "commentary"))


def upgrade() -> None:
    for table, field in _COLUMNS:
        op.add_column(table, sa.Column(field, sa.Boolean(), nullable=False, server_default="0"))


def downgrade() -> None:
    for table, field in reversed(_COLUMNS):
        op.drop_column(table, field)
