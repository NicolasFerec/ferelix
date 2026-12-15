"""Library scan settings and resumable episode artwork."""

import sqlalchemy as sa

from alembic import op

revision = "library_workers"
down_revision = "metadata_refresh_scope"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("settings", sa.Column("scan_workers", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("library", sa.Column("last_scan_at", sa.DateTime()))
    op.add_column("mediafile", sa.Column("thumbnail_retry_at", sa.DateTime()))
    op.create_table(
        "episode_artwork_job",
        sa.Column("item_id", sa.Integer(), sa.ForeignKey("media_item.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("mode", sa.String(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(), nullable=False, index=True),
    )


def downgrade() -> None:
    op.drop_table("episode_artwork_job")
    for table, field in [
        ("mediafile", "thumbnail_retry_at"),
        ("library", "last_scan_at"),
        ("settings", "scan_workers"),
    ]:
        op.drop_column(table, field)
