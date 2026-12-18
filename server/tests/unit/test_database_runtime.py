"""Exercise the server's SQLite startup and query diagnostics on isolated engines."""

import logging
import sqlite3

import pytest
from sqlalchemy import event, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import create_async_engine

from app import sql_logging
from app.database import configure_sqlite, enable_sqlite_wal


async def test_wal_persists_and_allows_writer_during_read(tmp_path, monkeypatch):
    # Exercise the supported-version path even on distributions with older SQLite.
    monkeypatch.setattr(sqlite3, "sqlite_version_info", (3, 55, 0))
    url = f"sqlite+aiosqlite:///{tmp_path / 'catalogue.db'}"
    engine = create_async_engine(url, connect_args={"timeout": 0.1})
    event.listen(engine.sync_engine, "connect", configure_sqlite)
    try:
        async with engine.begin() as conn:
            await conn.exec_driver_sql("CREATE TABLE catalogue (id INTEGER PRIMARY KEY)")
        await enable_sqlite_wal(engine)
        await engine.dispose()
        async with engine.connect() as reader:
            assert (await reader.exec_driver_sql("PRAGMA journal_mode")).scalar_one() == "wal"
            await reader.exec_driver_sql("BEGIN")
            assert (await reader.exec_driver_sql("SELECT count(*) FROM catalogue")).scalar_one() == 0
            async with engine.begin() as writer:
                assert (await writer.exec_driver_sql("PRAGMA foreign_keys")).scalar_one() == 1
                await writer.exec_driver_sql("INSERT INTO catalogue VALUES (1)")
            assert (await reader.exec_driver_sql("SELECT count(*) FROM catalogue")).scalar_one() == 0
            await reader.rollback()
            assert (await reader.exec_driver_sql("SELECT count(*) FROM catalogue")).scalar_one() == 1
    finally:
        await engine.dispose()


async def test_old_sqlite_keeps_existing_journal_mode(tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(sqlite3, "sqlite_version_info", (3, 46, 1))
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'old.db'}")
    try:
        await enable_sqlite_wal(engine)
        assert "WAL-reset" in caplog.text
        async with engine.connect() as conn:
            assert (await conn.exec_driver_sql("PRAGMA journal_mode")).scalar_one() == "delete"
    finally:
        await engine.dispose()


@pytest.mark.parametrize("threshold", ["500", "0"])
async def test_slow_sql_logs_only_safe_metadata(monkeypatch, caplog, threshold):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    monkeypatch.setenv("FERELIX_SLOW_SQL_MS", threshold)
    caplog.set_level(logging.WARNING, logger="app.sql_logging")
    try:
        await enable_sqlite_wal(engine)
        sql_logging.install_slow_query_logging(engine.sync_engine)
        async with engine.connect() as conn:
            ticks = iter([1.0, 1.01, 2.0, 2.5, 3.0, 4.0])
            monkeypatch.setattr(sql_logging, "perf_counter", lambda: next(ticks))
            await conn.exec_driver_sql("SELECT 1")
            await conn.execute(
                text("SELECT 'private-literal', :token").execution_options(query_name="person.credits"),
                {"token": "private-token"},
            )
            with pytest.raises(OperationalError):
                await conn.exec_driver_sql("SELECT * FROM private_table")
        warnings = [r.getMessage() for r in caplog.records if r.name == "app.sql_logging"]
        if threshold == "0":
            assert not warnings
        else:
            assert len(warnings) == 2
            assert "duration_ms=500.0 operation=SELECT query=person.credits" in warnings[0]
            assert "fingerprint=" in warnings[0] and "outcome=ok" in warnings[0]
            assert "outcome=error" in warnings[1]
            assert "private" not in caplog.text
    finally:
        await engine.dispose()
