"""Join Android TV video metadata and deferred media analysis migrations."""

revision = "merge_tv_probe"
down_revision = ("tv_video", "pending_probe")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
