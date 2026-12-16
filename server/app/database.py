"""Database configuration and session management."""

import hashlib
import os
import unicodedata
from collections.abc import AsyncGenerator
from typing import Any

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

# Get database URL from environment variable or default to SQLite
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///./ferelix.db")

# Create async engine
engine = create_async_engine(DATABASE_URL)


def _search_key(value: str | None) -> str:
    text = unicodedata.normalize("NFD", (value or "").casefold())
    return "".join(char for char in text if not unicodedata.combining(char))


def _shuffle_key(item_id: int, seed: int) -> bytes:
    """A stable key across connections and paginated requests for one shuffle."""
    return hashlib.blake2b(f"{seed}:{item_id}".encode(), digest_size=8).digest()


def configure_sqlite(dbapi_connection: Any, _connection_record: Any) -> None:
    dbapi_connection.create_function("ferelix_search_key", 1, _search_key, deterministic=True)
    dbapi_connection.create_function("ferelix_shuffle", 2, _shuffle_key, deterministic=True)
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
