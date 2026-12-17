"""Index track lookups and keep ordinary files out of the SQLite trailer index."""

import sqlalchemy as sa

from alembic import op

revision = "playback_indexes"
down_revision = "watchlist_release"
branch_labels = None
depends_on = None

TRACKS = ("video_track", "audio_track", "subtitle_track")


def upgrade() -> None:
    for table in TRACKS:
        op.create_index(f"ix_{table}_media_file_id", table, ["media_file_id"])
    if op.get_bind().dialect.name == "sqlite":
        # A full index led SQLite to scan all non-trailers before looking up
        # each requested title for every file on newly created databases.
        op.drop_index("ix_mediafile_trailer_for", table_name="mediafile")
        op.create_index(
            "ix_mediafile_trailer_for", "mediafile", ["trailer_for"], sqlite_where=sa.text("trailer_for IS NOT NULL")
        )


def downgrade() -> None:
    if op.get_bind().dialect.name == "sqlite":
        op.drop_index("ix_mediafile_trailer_for", table_name="mediafile")
        op.create_index("ix_mediafile_trailer_for", "mediafile", ["trailer_for"])
    for table in TRACKS:
        op.drop_index(f"ix_{table}_media_file_id", table_name=table)
