"""Audit legacy automatic introductions without invalidating the entire library."""

import sqlalchemy as sa

from alembic import op

revision = "verify_chapters"
down_revision = "intro_recovery"


def upgrade() -> None:
    op.add_column(
        "segment_analysis", sa.Column("check_chapter", sa.Boolean(), nullable=False, server_default=sa.false())
    )
    # V23 didn't persist provenance. Only automatic markers of a plausible
    # chapter length can come from the old embedded chapter shortcut.
    op.execute("""UPDATE segment_analysis SET check_chapter=1,
                  state=CASE WHEN state='done' THEN 'pending' ELSE state END,
                  priority=CASE WHEN state='done' THEN 0 ELSE priority END
                  WHERE kind='intro' AND version LIKE '23:%'
                    AND json_extract(segments,'$[0].automatic')=1
                    AND json_extract(segments,'$[0].end_ms') - json_extract(segments,'$[0].start_ms')
                        BETWEEN 15000 AND 130000""")


def downgrade() -> None:
    op.execute("UPDATE segment_analysis SET state='done' WHERE check_chapter=1 AND state='pending' AND priority=0")
    op.drop_column("segment_analysis", "check_chapter")
