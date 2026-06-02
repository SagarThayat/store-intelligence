"""
app/health.py — GET /health
Returns service status, last event timestamp per store, STALE_FEED warnings.
This is what an on-call engineer checks first.
"""
from __future__ import annotations

from datetime import datetime

import structlog
from fastapi import APIRouter
from sqlalchemy import text

from app.config import settings
from app.db import check_db_health, get_db
from app.models import HealthResponse, StoreHealthStatus
from app.redis_client import check_redis_health

router = APIRouter(tags=["health"])
logger = structlog.get_logger()

VERSION = settings.version
STALE_THRESHOLD_MINUTES = settings.stale_feed_minutes


@router.get("/health", response_model=HealthResponse)
async def health_check() -> HealthResponse:
    now = datetime.utcnow()

    db_status = await check_db_health()
    redis_status = await check_redis_health()

    store_statuses: list[StoreHealthStatus] = []
    stale_feeds: list[str] = []

    if db_status == "ok":
        try:
            async with get_db() as db:
                rows = await db.execute(
                    text("""
                        SELECT store_id, MAX(ingested_at) AS last_ts
                        FROM events
                        GROUP BY store_id
                        ORDER BY store_id
                    """)
                )
                for row in rows:
                    last_ts = row.last_ts
                    if last_ts is None:
                        lag = None
                        status = "NO_DATA"
                    else:
                        last_ts_naive = last_ts.replace(tzinfo=None) if last_ts.tzinfo else last_ts
                        lag = (now - last_ts_naive).total_seconds() / 60
                        if lag > STALE_THRESHOLD_MINUTES:
                            status = "STALE_FEED"
                            stale_feeds.append(row.store_id)
                        else:
                            status = "OK"

                    store_statuses.append(
                        StoreHealthStatus(
                            store_id=row.store_id,
                            last_event_ts=last_ts,
                            lag_minutes=round(lag, 1) if lag is not None else None,
                            status=status,
                        )
                    )
        except Exception as exc:
            logger.error("health_store_query_failed", exc=str(exc))

    overall = "healthy"
    if db_status != "ok" or redis_status != "ok":
        overall = "unhealthy"
    elif stale_feeds:
        overall = "degraded"

    return HealthResponse(
        status=overall,
        timestamp=now,
        version=VERSION,
        database=db_status,
        redis=redis_status,
        stores=store_statuses,
        stale_feeds=stale_feeds,
    )
