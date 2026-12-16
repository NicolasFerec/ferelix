"""Per-library refresh policy and managed image inventory."""

import sqlalchemy as sa

from alembic import op

revision = "catalogue_efficiency"
down_revision = "manual_metadata_priority"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("library", sa.Column("metadata_refresh_days", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("library", sa.Column("compact_stills", sa.Boolean(), nullable=False, server_default="0"))
    op.create_table(
        "managed_image", sa.Column("path", sa.String(), primary_key=True), sa.Column("unused_since", sa.DateTime())
    )


def downgrade() -> None:
    op.drop_column("library", "compact_stills")
    op.drop_table("managed_image")
    op.drop_column("library", "metadata_refresh_days")
