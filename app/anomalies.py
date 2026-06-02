"""
app/anomalies.py — GET /stores/{store_id}/anomalies
Active anomaly detection with severity + suggested_action.
Four anomaly types: BILLING_QUEUE_SPIKE, CONVERSION_DROP, DEAD_ZONE, STALE_FEED.
Uses 7-day rolling average for conversion drop baseline.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Optional

import structlog
from fastapi import APIRouter
from sqlalchemy import text

from app.config import settings
from app.db import get_db
from app.models import Anomaly, AnomaliesResponse

router = APIRouter(tags=["anomalies"])
logger = structlog.get_logger()


async def _current_queue_depth(db, store_id: str) -> int:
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


async def _today_conversion_rate(db, store_id: str) -> Optional[float]:
    window = datetime.utcnow() - timedelta(hours=24)
    visitors = await db.scalar(
        text("""
            SELECT COUNT(DISTINCT visitor_id) FROM sessions
            WHERE store_id = :sid AND entry_ts > :ws AND is_staff = false
        """),
        {"sid": store_id, "ws": window},
    ) or 0
    if visitors < 5:  # not enough data for meaningful comparison
        return None
    converted = await db.scalar(
        text("""
            SELECT COUNT(DISTINCT visitor_id) FROM sessions
            WHERE store_id = :sid AND entry_ts > :ws
              AND is_staff = false AND converted = true
        """),
        {"sid": store_id, "ws": window},
    ) or 0
    return converted / visitors


async def _seven_day_avg_conversion(db, store_id: str) -> Optional[float]:
    """Rolling 7-day average — excludes today to avoid self-comparison."""
    now = datetime.utcnow()
    window_start = now - timedelta(days=7)
    window_end = now - timedelta(hours=24)

    visitors = await db.scalar(
        text("""
            SELECT COUNT(DISTINCT visitor_id) FROM sessions
            WHERE store_id = :sid
              AND entry_ts BETWEEN :ws AND :we
              AND is_staff = false
        """),
        {"sid": store_id, "ws": window_start, "we": window_end},
    ) or 0

    if visitors < 20:  # not enough historical data
        return None

    converted = await db.scalar(
        text("""
            SELECT COUNT(DISTINCT visitor_id) FROM sessions
            WHERE store_id = :sid
              AND entry_ts BETWEEN :ws AND :we
              AND is_staff = false AND converted = true
        """),
        {"sid": store_id, "ws": window_start, "we": window_end},
    ) or 0

    return converted / visitors


async def _dead_zones(db, store_id: str, minutes: int) -> list[str]:
    """Returns zone_ids with no customer visits in the past N minutes."""
    # First get all zones that have ever had events for this store
    known_zones_rows = await db.execute(
        text("""
            SELECT DISTINCT zone_id FROM events
            WHERE store_id = :sid AND zone_id IS NOT NULL
              AND ts > NOW() - INTERVAL '24 hours'
        """),
        {"sid": store_id},
    )
    all_zones = {row.zone_id for row in known_zones_rows}

    if not all_zones:
        return []

    # Get zones with recent activity
    active_rows = await db.execute(
        text("""
            SELECT DISTINCT zone_id FROM events
            WHERE store_id = :sid
              AND zone_id IS NOT NULL
              AND ts > NOW() - INTERVAL ':min minutes'
              AND is_staff = false
        """.replace(":min", str(minutes))),
        {"sid": store_id},
    )
    active_zones = {row.zone_id for row in active_rows}

    return sorted(all_zones - active_zones)


async def _last_event_ts(db, store_id: str) -> Optional[datetime]:
    result = await db.scalar(
        text("""
            SELECT MAX(ingested_at) FROM events WHERE store_id = :sid
        """),
        {"sid": store_id},
    )
    return result


@router.get("/stores/{store_id}/anomalies", response_model=AnomaliesResponse)
async def get_anomalies(store_id: str) -> AnomaliesResponse:
    now = datetime.utcnow()
    anomalies: list[Anomaly] = []

    async with get_db() as db:
        # ── 1. BILLING_QUEUE_SPIKE ──
        queue = await _current_queue_depth(db, store_id)
        if queue > settings.queue_spike_threshold:
            severity = "CRITICAL" if queue > settings.queue_spike_threshold * 1.5 else "WARN"
            anomalies.append(
                Anomaly(
                    anomaly_type="BILLING_QUEUE_SPIKE",
                    severity=severity,
                    description=f"Queue depth {queue} exceeds threshold {settings.queue_spike_threshold}",
                    suggested_action="Open additional billing counter or redirect floor staff immediately",
                    detected_at=now,
                    metric_value=float(queue),
                    threshold_value=float(settings.queue_spike_threshold),
                )
            )

        # ── 2. CONVERSION_DROP vs 7-day average ──
        today_rate = await _today_conversion_rate(db, store_id)
        avg_7d = await _seven_day_avg_conversion(db, store_id)
        if today_rate is not None and avg_7d is not None:
            drop_pct = (avg_7d - today_rate) / avg_7d if avg_7d > 0 else 0.0
            if drop_pct >= settings.conversion_drop_threshold:
                severity = "CRITICAL" if drop_pct >= 0.5 else "WARN"
                anomalies.append(
                    Anomaly(
                        anomaly_type="CONVERSION_DROP",
                        severity=severity,
                        description=(
                            f"Today's conversion {today_rate:.1%} is "
                            f"{drop_pct:.0%} below 7-day average {avg_7d:.1%}"
                        ),
                        suggested_action=(
                            "Review zone heatmap for dead zones near entry. "
                            "Check if billing queue abandonment rate is elevated."
                        ),
                        detected_at=now,
                        metric_value=round(today_rate, 4),
                        threshold_value=round(avg_7d, 4),
                    )
                )

        # ── 3. DEAD_ZONE ──
        dead = await _dead_zones(db, store_id, settings.dead_zone_minutes)
        for zone_id in dead:
            anomalies.append(
                Anomaly(
                    anomaly_type="DEAD_ZONE",
                    severity="INFO",
                    description=f"Zone '{zone_id}' has had no customer visits in {settings.dead_zone_minutes}+ minutes",
                    suggested_action="Verify camera feed for this zone. Consider staff engagement or display refresh.",
                    detected_at=now,
                    zone_id=zone_id,
                )
            )

        # ── 4. STALE_FEED ──
        last_ts = await _last_event_ts(db, store_id)
        if last_ts is None:
            anomalies.append(
                Anomaly(
                    anomaly_type="STALE_FEED",
                    severity="WARN",
                    description="No events have been received for this store",
                    suggested_action="Verify detection pipeline is running and connected to the API",
                    detected_at=now,
                )
            )
        else:
            lag_minutes = (now - last_ts.replace(tzinfo=None)).total_seconds() / 60
            if lag_minutes > settings.stale_feed_minutes:
                anomalies.append(
                    Anomaly(
                        anomaly_type="STALE_FEED",
                        severity="WARN",
                        description=f"No events received in {lag_minutes:.1f} minutes (threshold: {settings.stale_feed_minutes} min)",
                        suggested_action="Check pipeline container health: docker compose logs pipeline",
                        detected_at=now,
                        metric_value=round(lag_minutes, 1),
                        threshold_value=float(settings.stale_feed_minutes),
                    )
                )

    return AnomaliesResponse(
        store_id=store_id,
        checked_at=now,
        anomalies=anomalies,
        total_active=len(anomalies),
    )
