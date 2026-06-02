"""
app/db.py — Async SQLAlchemy engine, session factory, and DB utilities.
Handles graceful degradation when the database is unavailable.
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy import text

from app.config import settings

logger = logging.getLogger(__name__)

# Engine — pool_pre_ping ensures stale connections are recycled
engine = create_async_engine(
    settings.database_url,
    pool_size=10,
    max_overflow=20,
    pool_pre_ping=True,
    pool_recycle=300,
    echo=False,
)

async_session: async_sessionmaker[AsyncSession] = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


@asynccontextmanager
async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Yield a DB session; rolls back on exception, always closes."""
    async with async_session() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()


async def check_db_health() -> str:
    """Returns 'ok' or an error string — never raises."""
    try:
        async with get_db() as db:
            await db.execute(text("SELECT 1"))
        return "ok"
    except Exception as exc:
        logger.error("DB health check failed: %s", exc)
        return f"error: {exc}"


async def init_db() -> None:
    """Called at startup to verify connectivity."""
    status = await check_db_health()
    if status != "ok":
        logger.warning("DB not ready at startup: %s", status)
    else:
        logger.info("Database connection verified")
