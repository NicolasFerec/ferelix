"""Schedule a one-time nightly pass for unchanged files without an opening."""

import sqlalchemy as sa

from alembic import op

revision = "intro_recovery"
down_revision = "library_icon"


def upgrade() -> None:
    op.add_column(
        "segment_analysis", sa.Column("recovery_only", sa.Boolean(), nullable=False, server_default=sa.false())
    )
    op.execute("""UPDATE segment_analysis SET state='pending', priority=0, recovery_only=1
                  WHERE kind='intro' AND state='done' AND version LIKE '23:%'
                    AND json_array_length(segments)=0""")


def downgrade() -> None:
    op.execute("UPDATE segment_analysis SET state='done' WHERE recovery_only=1 AND state='pending'")
    op.drop_column("segment_analysis", "recovery_only")
