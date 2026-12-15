"""Prioritize explicit metadata requests and their deferred episode stills."""

import sqlalchemy as sa

from alembic import op

revision = "manual_metadata_priority"
down_revision = "library_workers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("metadata_job", "episode_artwork_job"):
        op.add_column(table, sa.Column("manual", sa.Boolean(), nullable=False, server_default="0"))
    op.create_index("ix_metadata_queue", "metadata_job", ["status", sa.text("manual DESC"), "next_attempt_at", "id"])
    op.create_index(
        "ix_episode_artwork_queue", "episode_artwork_job", [sa.text("manual DESC"), "next_attempt_at", "item_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_episode_artwork_queue", table_name="episode_artwork_job")
    op.drop_index("ix_metadata_queue", table_name="metadata_job")
    for table in ("episode_artwork_job", "metadata_job"):
        op.drop_column(table, "manual")
