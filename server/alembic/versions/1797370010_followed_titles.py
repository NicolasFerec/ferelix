"""Follow TMDB titles independently of files."""

import sqlalchemy as sa

from alembic import op

revision = "followed_titles"
down_revision = "inline_scores"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "followed_title",
        sa.Column("user_id", sa.Integer, sa.ForeignKey("user.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("kind", sa.String, primary_key=True),
        sa.Column("tmdb_id", sa.Integer, primary_key=True),
        sa.Column("title", sa.String, nullable=False),
        sa.Column("year", sa.Integer),
        sa.Column("poster", sa.String),
        sa.Column("seen", sa.Boolean, nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("followed_title")
