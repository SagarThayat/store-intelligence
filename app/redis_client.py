"""
app/redis_client.py — Async Redis connection pool.
Used for: event dedup set, hot metric cache, pub/sub for WebSocket live feed.
"""
from __future__ import annotations

import logging
from typing import Optional

import redis.asyncio as aioredis
from redis.asyncio import Redis

from app.config import settings

logger = logging.getLogger(__name__)

_redis: Optional[Redis] = None


async def get_redis() -> Redis:
    global _redis
    if _redis is None:
        _redis = aioredis.from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=True,
            max_connections=20,
        )
    return _redis


async def close_redis() -> None:
    global _redis
    if _redis:
        await _redis.aclose()
        _redis = None


async def check_redis_health() -> str:
    """Returns 'ok' or error string — never raises."""
    try:
        r = await get_redis()
        await r.ping()
        return "ok"
    except Exception as exc:
        logger.error("Redis health check failed: %s", exc)
        return f"error: {exc}"


async def is_duplicate_event(event_id: str) -> bool:
    """Returns True if event_id was already seen. Idempotency guard."""
    r = await get_redis()
    key = "dedup:event_ids"
    # SADD returns 1 if added (new), 0 if already existed
    added = await r.sadd(key, event_id)
    # Refresh TTL each time so the set doesn't grow forever
    await r.expire(key, settings.dedup_ttl_seconds)
    return added == 0


async def publish_live_event(store_id: str, payload: str) -> None:
    """Publish raw JSON to the store's live channel for WebSocket consumers."""
    r = await get_redis()
    await r.publish(f"store:{store_id}:live", payload)


async def cache_set(key: str, value: str, ttl: int = 30) -> None:
    r = await get_redis()
    await r.setex(key, ttl, value)


async def cache_get(key: str) -> Optional[str]:
    r = await get_redis()
    return await r.get(key)
