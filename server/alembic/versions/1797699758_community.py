"""
community
Create Date: 2026-12-19 18:02:38.238739
"""

import sqlalchemy as sa

from alembic import op

revision = "community"
down_revision = "device_sessions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "announcement",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("message", sa.String(), nullable=False),
        sa.Column("starts", sa.DateTime(), nullable=False),
        sa.Column("expires", sa.DateTime(), nullable=True),
        sa.Column("maintenance", sa.DateTime(), nullable=True),
        sa.Column("receipt", sa.Boolean(), nullable=False),
        sa.Column("reminder", sa.Boolean(), nullable=False),
        sa.Column("archived", sa.Boolean(), nullable=False),
        sa.Column("targeted", sa.Boolean(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "announcement_receipt",
        sa.Column("announcement_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("seen", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["announcement_id"], ["announcement.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("announcement_id", "user_id", "revision"),
    )
    op.create_table(
        "announcement_recipient",
        sa.Column("announcement_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["announcement_id"], ["announcement.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("announcement_id", "user_id"),
    )
    op.create_table(
        "media_issue",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("item_id", sa.Integer(), nullable=True),
        sa.Column("file_id", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("version", sa.JSON(), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("category", sa.String(), nullable=False),
        sa.Column("reason", sa.String(), nullable=False),
        sa.Column("track", sa.Integer(), nullable=True),
        sa.Column("label", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("priority", sa.String(), nullable=False),
        sa.Column("private", sa.Boolean(), nullable=False),
        sa.Column("ambiguous", sa.Boolean(), nullable=False),
        sa.Column("assignee", sa.Integer(), nullable=True),
        sa.Column("reply", sa.String(), nullable=False),
        sa.Column("created", sa.DateTime(), nullable=False),
        sa.Column("updated", sa.DateTime(), nullable=False),
        sa.Column("attention", sa.DateTime(), nullable=False),
        sa.Column("obsolete_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["assignee"], ["user.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["file_id"], ["mediafile.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["item_id"], ["media_item.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_media_issue_assignee"), "media_issue", ["assignee"], unique=False)
    op.create_index(op.f("ix_media_issue_file_id"), "media_issue", ["file_id"], unique=False)
    op.create_index(op.f("ix_media_issue_item_id"), "media_issue", ["item_id"], unique=False)
    op.create_index(op.f("ix_media_issue_status"), "media_issue", ["status"], unique=False)
    op.create_index(op.f("ix_media_issue_updated"), "media_issue", ["updated"], unique=False)
    op.create_table(
        "media_issue_event",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("issue_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("created", sa.DateTime(), nullable=False),
        sa.Column("action", sa.String(), nullable=False),
        sa.Column("detail", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["issue_id"], ["media_issue.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_media_issue_event_issue_id"), "media_issue_event", ["issue_id"], unique=False)
    op.create_index(op.f("ix_media_issue_event_user_id"), "media_issue_event", ["user_id"], unique=False)
    op.create_table(
        "media_issue_read",
        sa.Column("issue_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("seen", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["issue_id"], ["media_issue.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("issue_id", "user_id"),
    )
    op.create_table(
        "media_issue_report",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("issue_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("created", sa.DateTime(), nullable=False),
        sa.Column("comment", sa.String(), nullable=False),
        sa.Column("hidden", sa.Boolean(), nullable=False),
        sa.Column("corrected", sa.Boolean(), nullable=False),
        sa.Column("position", sa.Double(), nullable=True),
        sa.Column("diagnostic", sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(["issue_id"], ["media_issue.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_media_issue_report_issue_id"), "media_issue_report", ["issue_id"], unique=False)
    op.create_index(op.f("ix_media_issue_report_user_id"), "media_issue_report", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_media_issue_report_user_id"), table_name="media_issue_report")
    op.drop_index(op.f("ix_media_issue_report_issue_id"), table_name="media_issue_report")
    op.drop_table("media_issue_report")
    op.drop_table("media_issue_read")
    op.drop_index(op.f("ix_media_issue_event_user_id"), table_name="media_issue_event")
    op.drop_index(op.f("ix_media_issue_event_issue_id"), table_name="media_issue_event")
    op.drop_table("media_issue_event")
    op.drop_index(op.f("ix_media_issue_updated"), table_name="media_issue")
    op.drop_index(op.f("ix_media_issue_status"), table_name="media_issue")
    op.drop_index(op.f("ix_media_issue_item_id"), table_name="media_issue")
    op.drop_index(op.f("ix_media_issue_file_id"), table_name="media_issue")
    op.drop_index(op.f("ix_media_issue_assignee"), table_name="media_issue")
    op.drop_table("media_issue")
    op.drop_table("announcement_recipient")
    op.drop_table("announcement_receipt")
    op.drop_table("announcement")
