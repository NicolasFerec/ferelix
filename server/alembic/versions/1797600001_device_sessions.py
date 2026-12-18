"""Bind live refresh grants and playback to revocable device sessions."""

import secrets
from datetime import UTC, datetime

import sqlalchemy as sa

from alembic import op

revision = "device_sessions"
down_revision = "remote_access"


def upgrade() -> None:
    devices = op.create_table(
        "device_session",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("user.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("device_id", sa.String, nullable=True),
        *(
            sa.Column(name, sa.String, nullable=False)
            for name in ("device_name", "device_type", "auth_method", "scope")
        ),
        sa.Column("created_at", sa.DateTime, nullable=False),
        sa.Column("last_seen_at", sa.DateTime, nullable=False),
        sa.Column("revoked_at", sa.DateTime),
    )
    for table in ("refresh_token", "playback_session"):
        op.add_column(
            table, sa.Column("device_session_id", sa.String, sa.ForeignKey("device_session.id")), inline_references=True
        )
        op.create_index(f"ix_{table}_device_session_id", table, ["device_session_id"])
    db = op.get_bind()
    rows = db.execute(
        sa.text("SELECT id,user_id,device_info,created_at FROM refresh_token WHERE expires_at > :now").columns(
            created_at=sa.DateTime
        ),
        {"now": datetime.now(UTC).replace(tzinfo=None)},
    ).all()
    for row in rows:
        info = row.device_info or ""
        tv = info.startswith("tv:") and len(info) > 36
        sid = secrets.token_hex(16)
        db.execute(
            devices.insert().values(
                id=sid,
                user_id=row.user_id,
                device_id=None,
                device_name=info[36:] if tv else info or "Web",
                device_type="android_tv" if tv else "web",
                auth_method="qr" if tv else "password",
                scope="viewer" if tv else "full",
                created_at=row.created_at,
                last_seen_at=row.created_at,
            )
        )
        db.execute(sa.text("UPDATE refresh_token SET device_session_id=:sid WHERE id=:id"), {"sid": sid, "id": row.id})


def downgrade() -> None:
    for table in ("refresh_token", "playback_session"):
        op.drop_index(f"ix_{table}_device_session_id", table_name=table)
        op.drop_column(table, "device_session_id")
    op.drop_table("device_session")
