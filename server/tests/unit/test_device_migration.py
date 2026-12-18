"""Existing live sessions keep their access level during the device migration."""

import importlib.util
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, text


def test_device_session_migration():
    path = Path(__file__).parents[2] / "alembic/versions/1797600001_device_sessions.py"
    spec = importlib.util.spec_from_file_location("device_migration", path)
    assert spec and spec.loader
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    engine = create_engine("sqlite://")
    with engine.begin() as db:
        migration.__dict__["op"] = Operations(MigrationContext.configure(db))
        db.execute(text("CREATE TABLE user(id INTEGER PRIMARY KEY)"))
        db.execute(text("CREATE TABLE playback_session(id VARCHAR PRIMARY KEY)"))
        db.execute(
            text(
                "CREATE TABLE refresh_token(id INTEGER PRIMARY KEY, user_id INTEGER, device_info VARCHAR, expires_at DATETIME, created_at DATETIME)"
            )
        )
        db.execute(text("INSERT INTO user VALUES (1)"))
        for info, expiry in [(None, "2099-01-01"), ("tv:" + "a" * 32 + ":Salon", "2099-01-01"), ("old", "2000-01-01")]:
            db.execute(
                text(
                    "INSERT INTO refresh_token(user_id,device_info,expires_at,created_at) VALUES (1,:info,:expiry,CURRENT_TIMESTAMP)"
                ),
                {"info": info, "expiry": expiry},
            )
        migration.upgrade()
        assert db.execute(
            text(
                "SELECT device_name,scope FROM device_session d JOIN refresh_token r ON d.id=r.device_session_id ORDER BY r.id"
            )
        ).all() == [("Web", "full"), ("Salon", "viewer")]
        assert not db.execute(text("PRAGMA foreign_key_check")).all()
        migration.downgrade()
        assert db.scalar(text("SELECT count(*) FROM refresh_token")) == 3
