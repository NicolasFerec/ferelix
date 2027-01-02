"""Database configuration and session management."""

import hashlib
import json
import logging
import os
import sqlite3
import unicodedata
from collections.abc import AsyncGenerator
from typing import Any

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.services.segments.version import same_version
from app.services.track_technologies import audio_technologies, video_technologies
from app.sql_logging import install_slow_query_logging

logger = logging.getLogger(__name__)

# Get database URL from environment variable or default to SQLite
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./ferelix.db")

# Create async engine
engine = create_async_engine(DATABASE_URL)
install_slow_query_logging(engine.sync_engine)


async def enable_sqlite_wal(database: AsyncEngine) -> None:
    """Switch once before workers start. Journal mode persists across connections."""
    if database.dialect.name != "sqlite" or database.url.query.get("mode") == "ro":
        return
    async with database.connect() as conn:
        await conn.execution_options(isolation_level="AUTOCOMMIT")
        files = await conn.exec_driver_sql("SELECT file FROM pragma_database_list WHERE name = 'main'")
        if not files.scalar_one():
            return  # In-memory database
        # https://sqlite.org/wal.html#walresetbug
        version = sqlite3.sqlite_version_info
        if version < (3, 51, 3) and version not in {(3, 44, 6), (3, 50, 7)}:
            logger.warning(
                "SQLite %s predates the WAL-reset fix. Leaving journal mode unchanged.", sqlite3.sqlite_version
            )
            return
        mode = (await conn.exec_driver_sql("PRAGMA journal_mode=WAL")).scalar_one()
        if mode != "wal":
            raise RuntimeError(f"SQLite could not enable WAL (journal mode: {mode})")
        logger.info("SQLite %s journal_mode=wal", sqlite3.sqlite_version)


def _search_key(value: str | None) -> str:
    text = unicodedata.normalize("NFD", (value or "").casefold())
    return "".join(char for char in text if not unicodedata.combining(char))


def _shuffle_key(item_id: int, seed: int) -> bytes:
    """A stable key across connections and paginated requests for one shuffle."""
    return hashlib.blake2b(f"{seed}:{item_id}".encode(), digest_size=8).digest()


def configure_sqlite(dbapi_connection: Any, _connection_record: Any) -> None:
    dbapi_connection.create_function("ferelix_search_key", 1, _search_key, deterministic=True)
    dbapi_connection.create_function("ferelix_same_segment_version", 2, same_version, deterministic=True)
    dbapi_connection.create_function("ferelix_shuffle", 2, _shuffle_key, deterministic=True)
    dbapi_connection.create_function(
        "ferelix_audio_tags", 2, lambda *args: json.dumps(audio_technologies(*args)), deterministic=True
    )
    dbapi_connection.create_function(
        "ferelix_video_tags", 7, lambda *args: json.dumps(video_technologies(*args)), deterministic=True
    )
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


if DATABASE_URL.startswith("sqlite"):
    event.listen(engine.sync_engine, "connect", configure_sqlite)


# Create async session factory
async_session_maker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def get_session() -> AsyncGenerator[AsyncSession]:
    """Dependency for getting async database sessions."""
    async with async_session_maker() as session:
        yield session
