"""Use the same episode artwork quality in every library."""

import sqlalchemy as sa

from alembic import op

revision = "remove_compact_stills"
down_revision = "playback_indexes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_column("library", "compact_stills")


def downgrade() -> None:
    op.add_column("library", sa.Column("compact_stills", sa.Boolean(), nullable=False, server_default="0"))
