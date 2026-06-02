"""
app/metrics.py — GET /stores/{store_id}/metrics
Real-time: unique visitors, conversion rate, avg dwell, queue depth, abandonment rate.
Staff excluded. Zero-purchase stores handled. Not cached.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

import structlog
from fastapi import APIRouter, Query
from sqlalchemy import text

from app.db import get_db
from app.models import StoreMetrics, ZoneMetric

router = APIRouter(tags=["metrics"])
logger = structlog.get_logger()


async def _get_current_queue_depth(db, store_id: str) -> int:
    """
    Queue depth = visitors who joined billing queue in last 30 min
    but have not yet exited billing zone or converted.
    """
    result = await db.scalar(
        text("""
            WITH joins AS (
                SELECT visitor_id, MAX(ts) AS join_ts
                FROM events
                WHERE store_id = :sid
                  AND event_type = 'BILLING_QUEUE_JOIN'
                  AND ts > NOW() - INTERVAL '30 minutes'
                  AND is_staff = false
                GROUP BY visitor_id
            ),
            exits AS (
                SELECT visitor_id, MAX(ts) AS exit_ts
                FROM events
                WHERE store_id = :sid
                  AND event_type IN ('EXIT', 'BILLING_QUEUE_ABANDON')
                  AND ts > NOW() - INTERVAL '30 minutes'
                GROUP BY visitor_id
            )
            SELECT COUNT(*)
            FROM joins j
            LEFT JOIN exits e ON j.visitor_id = e.visitor_id
            WHERE e.visitor_id IS NULL OR e.exit_ts < j.join_ts
        """),
        {"sid": store_id},
    )
    return int(result or 0)


async def _get_abandonment_rate(db, store_id: str, window_start: datetime) -> float:
    joined = await db.scalar(
        text("""
            SELECT COUNT(DISTINCT visitor_id) FROM events
            WHERE store_id = :sid AND ts > :ws
              AND event_type = 'BILLING_QUEUE_JOIN' AND is_staff = false
        """),
        {"sid": store_id, "ws": window_start},
    )
    if not joined:
        return 0.0
    abandoned = await db.scalar(
        text("""
            SELECT COUNT(DISTINCT visitor_id) FROM events
            WHERE store_id = :sid AND ts > :ws
              AND event_type = 'BILLING_QUEUE_ABANDON' AND is_staff = false
        """),
        {"sid": store_id, "ws": window_start},
    )
    return round((abandoned or 0) / joined, 4)


@router.get("/stores/{store_id}/metrics", response_model=StoreMetrics)
async def get_metrics(
    store_id: str,
    window_hours: int = Query(default=24, ge=1, le=168),
) -> StoreMetrics:
    window_start = datetime.utcnow() - timedelta(hours=window_hours)
    window_end = datetime.utcnow()

    async with get_db() as db:
        # ── Unique customer visitors (entry events, deduplicated by visitor_id) ──
        unique_visitors = await db.scalar(
            text("""
                SELECT COUNT(DISTINCT visitor_id) FROM events
                WHERE store_id = :sid AND ts > :ws
                  AND event_type = 'ENTRY' AND is_staff = false
            """),
            {"sid": store_id, "ws": window_start},
        ) or 0

        # ── Converted sessions (visitor reached billing & POS transaction followed) ──
        converted = await db.scalar(
            text("""
                SELECT COUNT(DISTINCT visitor_id) FROM sessions
                WHERE store_id = :sid AND entry_ts > :ws
                  AND is_staff = false AND converted = true
            """),
            {"sid": store_id, "ws": window_start},
        ) or 0

        conversion_rate = round(converted / unique_visitors, 4) if unique_visitors else 0.0

        # ── Average dwell across all zones ──
        avg_dwell = await db.scalar(
            text("""
                SELECT COALESCE(AVG(dwell_ms), 0) FROM events
                WHERE store_id = :sid AND ts > :ws
                  AND event_type IN ('ZONE_DWELL', 'ZONE_EXIT')
                  AND is_staff = false AND dwell_ms > 0
            """),
            {"sid": store_id, "ws": window_start},
        ) or 0.0

        # ── Per-zone breakdown ──
        zone_rows = await db.execute(
            text("""
                SELECT zone_id,
                       COALESCE(AVG(dwell_ms), 0) AS avg_dwell,
                       COUNT(*) AS visit_count
                FROM events
                WHERE store_id = :sid AND ts > :ws
                  AND event_type IN ('ZONE_DWELL', 'ZONE_EXIT')
                  AND is_staff = false AND zone_id IS NOT NULL
                GROUP BY zone_id
                ORDER BY visit_count DESC
            """),
            {"sid": store_id, "ws": window_start},
        )
        zone_metrics = [
            ZoneMetric(
                zone_id=row.zone_id,
                avg_dwell_ms=round(float(row.avg_dwell), 1),
                visit_count=row.visit_count,
            )
            for row in zone_rows
        ]

        queue_depth = await _get_current_queue_depth(db, store_id)
        abandonment_rate = await _get_abandonment_rate(db, store_id, window_start)

    data_note: Optional[str] = None
    if unique_visitors == 0:
        data_note = "No customer visits recorded in this window"

    return StoreMetrics(
        store_id=store_id,
        window_start=window_start,
        window_end=window_end,
        unique_visitors=unique_visitors,
        conversion_rate=conversion_rate,
        avg_dwell_ms=round(float(avg_dwell), 1),
        queue_depth_current=queue_depth,
        abandonment_rate=abandonment_rate,
        zone_metrics=zone_metrics,
        data_note=data_note,
    )
