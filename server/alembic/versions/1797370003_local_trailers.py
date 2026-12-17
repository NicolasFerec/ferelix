"""Index local trailers by the path of their movie or series directory."""

import sqlalchemy as sa

from alembic import op

revision = "local_trailers"
down_revision = "catalogue_efficiency"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("mediafile", sa.Column("trailer_for", sa.String(), nullable=True))
    op.create_index("ix_mediafile_trailer_for", "mediafile", ["trailer_for"])


def downgrade() -> None:
    op.drop_index("ix_mediafile_trailer_for", table_name="mediafile")
    op.drop_column("mediafile", "trailer_for")
