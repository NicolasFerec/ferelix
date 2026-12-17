"""Keep release dates for saved titles, including upcoming premieres."""

from datetime import date

import sqlalchemy as sa

from alembic import op

revision = "watchlist_release"
down_revision = "followed_titles"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("followed_title", sa.Column("release_date", sa.Date()))
    db = op.get_bind()
    if not db.scalar(sa.text("SELECT 1 FROM followed_title LIMIT 1")):
        return
    # Reuse cached details without contacting TMDB or inventing a day for year-only titles.
    rows = db.execute(
        sa.text("""
        SELECT json_extract(payload,'$.id'),
               json_extract(payload,'$.release_date'), json_extract(payload,'$.first_air_date')
        FROM metadata_cache WHERE provider='tmdb'
          AND json_extract(payload,'$.id') IN (SELECT tmdb_id FROM followed_title)
        ORDER BY fetched_at DESC
    """)
    )
    for tmdb_id, movie, series in rows:
        for kind, raw in (("movie", movie), ("series", series)):
            if not isinstance(raw, str):
                continue
            try:
                released = date.fromisoformat(raw)
            except ValueError:
                continue
            db.execute(
                sa.text("""
                UPDATE followed_title SET release_date=:day
                WHERE kind=:kind AND tmdb_id=:id AND release_date IS NULL
            """),
                {"day": released.isoformat(), "kind": kind, "id": tmdb_id},
            )


def downgrade() -> None:
    op.drop_column("followed_title", "release_date")
