"""Global switch for library filesystem monitoring."""

import sqlalchemy as sa

from alembic import op

revision = "global_library_watch"
down_revision = "library_watch"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("settings", sa.Column("library_watch_enabled", sa.Boolean(), nullable=False, server_default=sa.true()))


def downgrade() -> None:
    op.drop_column("settings", "library_watch_enabled")
