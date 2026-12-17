"""Add explicit collection memberships alongside provider movie sequences."""

import sqlalchemy as sa

from alembic import op

revision = "media_collections"
down_revision = "local_trailers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "collection_member",
        sa.Column("collection_id", sa.Integer(), sa.ForeignKey("media_item.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("item_id", sa.Integer(), sa.ForeignKey("media_item.id", ondelete="CASCADE"), primary_key=True),
    )
    op.create_index("ix_collection_member_item_id", "collection_member", ["item_id"])
    op.execute("""UPDATE media_item SET locked_fields =
        (SELECT json_group_array(value) FROM json_each(media_item.locked_fields) WHERE value != 'order')
        WHERE locked_fields LIKE '%"order"%'""")


def downgrade() -> None:
    op.execute("""UPDATE media_item SET locked_fields =
        (SELECT json_group_array(value) FROM json_each(media_item.locked_fields) WHERE value != 'collections')
        WHERE locked_fields LIKE '%"collections"%'""")
    op.drop_table("collection_member")
