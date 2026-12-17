"""Use automatic episode numbering without changing file links or playback state."""

import sqlalchemy as sa

from alembic import op

revision = "auto_numbering"
down_revision = "library_folders"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_column("library", "metadata_profile")
    op.execute("DELETE FROM metadata_cache WHERE provider IN ('anidb', 'anibridge')")
    op.execute("""
        UPDATE media_item
        SET provider_ids = json_remove(provider_ids, '$.anidb', '$.anidb_episode'),
            provider_data = json_remove(provider_data, '$.identification_source')
        WHERE json_extract(provider_ids, '$.anidb') IS NOT NULL
           OR json_extract(provider_ids, '$.anidb_episode') IS NOT NULL
    """)
    op.execute("""
        UPDATE media_item
        SET episode_number = json_extract(provider_data, '$.absolute_number'),
            order_confirmed = 1,
            metadata_status = CASE WHEN metadata_status = 'needs_identification' THEN 'ready' ELSE metadata_status END
        WHERE kind = 'episode' AND parent_id = series_id AND season_number IS NULL AND episode_number IS NULL
          AND json_type(provider_data, '$.absolute_number') = 'integer'
          AND json_extract(provider_data, '$.absolute_number') BETWEEN 1 AND 9999
          AND NOT locked AND NOT EXISTS (
              SELECT 1 FROM json_each(locked_fields) WHERE value IN ('episode_number', 'season_number')
          )
    """)


def downgrade() -> None:
    op.add_column("library", sa.Column("metadata_profile", sa.String(), server_default="standard", nullable=False))
