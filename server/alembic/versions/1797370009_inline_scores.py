"""Remove obsolete server and library poster badge preferences."""

import sqlalchemy as sa

from alembic import op

revision = "inline_scores"
down_revision = "rating_favorites"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("settings", "library"):
        op.drop_column(table, "tmdb_overlays")


def downgrade() -> None:
    defaults = '{"movie": true, "series": true, "season": true}'
    op.add_column("settings", sa.Column("tmdb_overlays", sa.JSON(), nullable=False, server_default=defaults))
    op.add_column("library", sa.Column("tmdb_overlays", sa.JSON(), nullable=False, server_default="{}"))
