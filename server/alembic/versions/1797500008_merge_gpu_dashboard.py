"""Join the GPU policy and server administration migrations."""

revision = "merge_gpu_dashboard"
down_revision = ("gpu_policy", "auto_numbering")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
