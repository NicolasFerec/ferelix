"""Optional library icon for catalogue navigation."""

import sqlalchemy as sa

from alembic import op

revision = "library_icon"
down_revision = "detection_scope"


def upgrade() -> None:
    op.add_column("library", sa.Column("icon", sa.String()))


def downgrade() -> None:
    op.drop_column("library", "icon")
