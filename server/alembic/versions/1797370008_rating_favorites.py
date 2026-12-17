"""Let a reader dismiss an automatic favorite without changing their rating."""

import sqlalchemy as sa

from alembic import op

revision = "rating_favorites"
down_revision = "reader_profile"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("item_rating", sa.Column("favorite_hidden", sa.Boolean(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("item_rating", "favorite_hidden")
