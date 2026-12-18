"""Opt-in remote access configuration."""

import sqlalchemy as sa

from alembic import op

revision = "remote_access"
down_revision = "merge_tv_probe"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("settings", sa.Column("remote_access", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("settings", "remote_access")
