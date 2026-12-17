"""Store global and per-library TMDB poster preferences."""

import sqlalchemy as sa

from alembic import op

revision = "tmdb_overlays"
down_revision = "subtitle_preferences"
branch_labels = None
depends_on = None


def upgrade() -> None:
    defaults = '{"movie": true, "series": true, "season": true}'
    op.add_column("settings", sa.Column("tmdb_overlays", sa.JSON(), nullable=False, server_default=defaults))
    op.add_column("library", sa.Column("tmdb_overlays", sa.JSON(), nullable=False, server_default="{}"))


def downgrade() -> None:
    for table in ("library", "settings"):
        op.drop_column(table, "tmdb_overlays")
