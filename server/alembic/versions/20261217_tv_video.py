"""HDR stream metadata for native TV playback."""

import sqlalchemy as sa

from alembic import op

revision = "tv_video"
down_revision = "merge_gpu_dashboard"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("video_track", sa.Column("dv_profile", sa.Integer()))
    op.add_column("video_track", sa.Column("dv_compatibility", sa.Integer()))
    op.add_column("video_track", sa.Column("hdr10_plus", sa.Boolean()))


def downgrade():
    for name in ("hdr10_plus", "dv_compatibility", "dv_profile"):
        op.drop_column("video_track", name)
