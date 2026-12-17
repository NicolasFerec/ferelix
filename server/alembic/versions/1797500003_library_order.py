"""Preserve administrator-defined library navigation order."""

import sqlalchemy as sa

from alembic import op

revision = "library_order"
down_revision = "dashboard_sessions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("library", sa.Column("position", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("library", "position")
