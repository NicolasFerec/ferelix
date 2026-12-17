"""Store additional ordered folders without rewriting existing libraries."""

import sqlalchemy as sa

from alembic import op

revision = "library_folders"
down_revision = "global_library_watch"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "library_folder",
        sa.Column("path", sa.String(), primary_key=True),
        sa.Column("library_id", sa.Integer(), sa.ForeignKey("library.id", ondelete="CASCADE"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
    )
    op.create_index("ix_library_folder_library_id", "library_folder", ["library_id"])


def downgrade() -> None:
    op.drop_table("library_folder")
