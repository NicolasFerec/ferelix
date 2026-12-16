"""Private half-star ratings and onboarding preferences."""

import sqlalchemy as sa

from alembic import op

revision = "reader_profile"
down_revision = "tmdb_overlays"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "item_rating",
        sa.Column("user_id", sa.Integer, sa.ForeignKey("user.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("item_id", sa.Integer, sa.ForeignKey("media_item.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("stars", sa.Float, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False),
    )
    op.create_index("ix_item_rating_item_id", "item_rating", ["item_id"])
    op.create_table(
        "reader_tastes",
        sa.Column("user_id", sa.Integer, sa.ForeignKey("user.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("titles", sa.JSON, nullable=False),
    )


def downgrade() -> None:
    op.drop_table("reader_tastes")
    op.drop_table("item_rating")
