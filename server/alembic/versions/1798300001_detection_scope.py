"""Per-library detection preferences and per-task catch-up."""

import sqlalchemy as sa

from alembic import op

revision = "detection_scope"
down_revision = "recent_releases"


def _queue_index(*fields: str) -> None:
    op.drop_index("ix_segment_queue", table_name="segment_analysis")
    op.create_index(
        "ix_segment_queue", "segment_analysis", ["state", *fields, "priority", "season", "rank", "episode", "file_id"]
    )


def upgrade() -> None:
    _queue_index("kind")
    op.add_column("library", sa.Column("detect_intros", sa.Boolean()))
    op.add_column("library", sa.Column("detect_credits", sa.Boolean()))
    op.add_column("detection_settings", sa.Column("expedite_kind", sa.String()))


def downgrade() -> None:
    _queue_index()
    op.drop_column("detection_settings", "expedite_kind")
    op.drop_column("library", "detect_credits")
    op.drop_column("library", "detect_intros")
