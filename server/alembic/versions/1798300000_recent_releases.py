"""Add the recent releases shelf to existing libraries."""

import sqlalchemy as sa

from alembic import op

revision = "recent_releases"
down_revision = "segment_analysis"

name = "Recently Released in %LIBRARY_NAME%"


def upgrade() -> None:
    op.get_bind().execute(
        sa.text("""
            INSERT INTO recommendation_row
                (library_id, name, filter_criteria, visible_on_homepage, visible_on_recommend,
                 is_special, created_at, updated_at)
            SELECT id, :name, :criteria, false, true, true, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
            FROM library
            WHERE NOT EXISTS (
                SELECT 1 FROM recommendation_row
                WHERE library_id = library.id AND is_special AND name = :name
            )
        """).bindparams(sa.bindparam("criteria", type_=sa.JSON)),
        {"name": name, "criteria": {"catalogue": {"available_titles": True}, "sort": "release", "limit": 20}},
    )


def downgrade() -> None:
    op.get_bind().execute(sa.text("DELETE FROM recommendation_row WHERE is_special AND name = :name"), {"name": name})
