"""Persist outstanding technical analysis across server restarts."""

import sqlalchemy as sa
from alembic import op

revision = "pending_probe"
down_revision = "merge_gpu_dashboard"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("episode_artwork_job", sa.Column("role", sa.String(), server_default="backdrop", nullable=False))
    op.add_column("episode_artwork_job", sa.Column("episode", sa.Boolean(), server_default="1", nullable=False))
    op.add_column("mediafile", sa.Column("pending_probe", sa.String(32), nullable=True))
    op.create_index("ix_pending_probe", "mediafile", ["id"], sqlite_where=sa.text("pending_probe IS NOT NULL"))


def downgrade() -> None:
    op.drop_column("episode_artwork_job", "role")
    op.drop_column("episode_artwork_job", "episode")
    op.drop_index("ix_pending_probe", table_name="mediafile")
    op.drop_column("mediafile", "pending_probe")
