"""Local media segments, analysis queue and playback preferences."""

import sqlalchemy as sa

from alembic import op

revision = "segment_analysis"
down_revision = "audio_profile"


def upgrade():
    op.create_table(
        "detection_settings",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("config", sa.JSON, nullable=False),
        sa.Column("expedite", sa.Boolean, nullable=False),
        sa.Column("activated", sa.Float, nullable=False),
        sa.Column("generation", sa.Integer, nullable=False),
    )
    op.create_table(
        "skip_profile",
        sa.Column("user_id", sa.Integer, sa.ForeignKey("user.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("preferences", sa.JSON, nullable=False),
    )
    op.create_table(
        "segment_analysis",
        sa.Column("file_id", sa.Integer, sa.ForeignKey("mediafile.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("kind", sa.String, primary_key=True),
        sa.Column("version", sa.String, nullable=False),
        sa.Column("season", sa.String, nullable=False, index=True),
        sa.Column("episode", sa.Integer, nullable=False),
        sa.Column("state", sa.String, nullable=False, index=True),
        sa.Column("rank", sa.Integer, nullable=False),
        sa.Column("priority", sa.Integer, nullable=False),
        sa.Column("fingerprint", sa.LargeBinary),
        sa.Column("segments", sa.JSON, nullable=False),
        sa.Column("error", sa.String),
        sa.Column("elapsed", sa.Float, nullable=False),
        sa.Column("device", sa.String, nullable=False),
    )
    op.create_index(
        "ix_segment_queue", "segment_analysis", ["state", "priority", "season", "rank", "episode", "file_id"]
    )


def downgrade():
    for table in ("segment_analysis", "skip_profile", "detection_settings"):
        op.drop_table(table)
