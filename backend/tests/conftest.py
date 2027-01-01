"""Tests use a real Postgres: `docker compose up -d db`."""

import os
from collections.abc import AsyncIterator

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from app.db import Sessions, create_engine, create_sessions, create_tables
from app.redis_store import store

SERVER = os.getenv("TEST_DATABASE_SERVER", "postgresql+asyncpg://golden:golden@127.0.0.1:5433")
# Each pytest process can have its own database, so test files can run side by side.
DATABASE = os.getenv("TEST_DATABASE", "golden_hour_test")


@pytest.fixture(autouse=True)
def no_shared_redis(monkeypatch: pytest.MonkeyPatch) -> None:
    """Counts in a real Redis would carry over from one test to the next."""
    monkeypatch.setattr(store, "_url", "")


@pytest.fixture
async def sessions() -> AsyncIterator[Sessions]:
    admin = create_async_engine(f"{SERVER}/postgres", isolation_level="AUTOCOMMIT")
    async with admin.connect() as connection:
        found = await connection.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": DATABASE}
        )
        if not found:
            await connection.execute(text(f"CREATE DATABASE {DATABASE}"))
    await admin.dispose()

    engine = create_engine(f"{SERVER}/{DATABASE}")
    async with engine.begin() as connection:
        await connection.execute(text("DROP SCHEMA public CASCADE"))
        await connection.execute(text("CREATE SCHEMA public"))
    await create_tables(engine)
    yield create_sessions(engine)
    await engine.dispose()
