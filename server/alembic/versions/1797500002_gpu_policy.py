"""Per-physical-device transcoding policy."""

import sqlalchemy as sa

from alembic import op

revision = "gpu_policy"
down_revision = "remove_compact_stills"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("settings", sa.Column("gpu_policy", sa.JSON(), nullable=False, server_default="{}"))


def downgrade() -> None:
    op.drop_column("settings", "gpu_policy")
