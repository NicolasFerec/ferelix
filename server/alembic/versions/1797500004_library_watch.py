"""Opt-out filesystem monitoring and rename detection."""

import sqlalchemy as sa

from alembic import op

revision = "library_watch"
down_revision = "library_order"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("library", sa.Column("watch_enabled", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.add_column("mediafile", sa.Column("file_identity", sa.String(), nullable=True))


def downgrade() -> None:
    op.drop_column("mediafile", "file_identity")
    op.drop_column("library", "watch_enabled")
