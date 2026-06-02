"""
app/funnel.py — GET /stores/{store_id}/funnel
Session-level conversion funnel: Entry → Zone Visit → Billing Queue → Purchase.
Re-entries do NOT create new sessions — same visitor_id, one session counted once.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Query
from sqlalchemy import text

from app.db import get_db
from app.models import FunnelResponse, FunnelStage

router = APIRouter(tags=["funnel"])


@router.get("/stores/{store_id}/funnel", response_model=FunnelResponse)
async def get_funnel(
    store_id: str,
    window_hours: int = Query(default=24, ge=1, le=168),
) -> FunnelResponse:
    window_start = datetime.utcnow() - timedelta(hours=window_hours)
    window_end = datetime.utcnow()

    async with get_db() as db:
        # ── Stage counts from sessions table ──
        # Sessions table is the source of truth: one row per (store_id, visitor_id).
        # reentry_count > 0 sessions are counted ONCE — no double counting.

        total_sessions = await db.scalar(
            text("""
                SELECT COUNT(*) FROM sessions
                WHERE store_id = :sid AND entry_ts > :ws AND is_staff = false
            """),
            {"sid": store_id, "ws": window_start},
        ) or 0

        reached_zone = await db.scalar(
            text("""
                SELECT COUNT(*) FROM sessions
                WHERE store_id = :sid AND entry_ts > :ws
                  AND is_staff = false AND reached_zone = true
            """),
            {"sid": store_id, "ws": window_start},
        ) or 0

        reached_billing = await db.scalar(
            text("""
                SELECT COUNT(*) FROM sessions
                WHERE store_id = :sid AND entry_ts > :ws
                  AND is_staff = false AND reached_billing = true
            """),
            {"sid": store_id, "ws": window_start},
        ) or 0

        converted = await db.scalar(
            text("""
                SELECT COUNT(*) FROM sessions
                WHERE store_id = :sid AND entry_ts > :ws
                  AND is_staff = false AND converted = true
            """),
            {"sid": store_id, "ws": window_start},
        ) or 0

    def drop_off(current: int, total: int) -> float:
        if total == 0:
            return 0.0
        return round((1 - current / total) * 100, 1)

    def cumulative(current: int, total: int) -> float:
        if total == 0:
            return 0.0
        return round(current / total * 100, 1)

    stages = [
        FunnelStage(
            stage="Store Entry",
            count=total_sessions,
            drop_off_pct=0.0,
            cumulative_pct=100.0,
        ),
        FunnelStage(
            stage="Zone Visit",
            count=reached_zone,
            drop_off_pct=drop_off(reached_zone, total_sessions),
            cumulative_pct=cumulative(reached_zone, total_sessions),
        ),
        FunnelStage(
            stage="Billing Queue",
            count=reached_billing,
            drop_off_pct=drop_off(reached_billing, reached_zone) if reached_zone else 0.0,
            cumulative_pct=cumulative(reached_billing, total_sessions),
        ),
        FunnelStage(
            stage="Purchase",
            count=converted,
            drop_off_pct=drop_off(converted, reached_billing) if reached_billing else 0.0,
            cumulative_pct=cumulative(converted, total_sessions),
        ),
    ]

    return FunnelResponse(
        store_id=store_id,
        window_start=window_start,
        window_end=window_end,
        total_sessions=total_sessions,
        stages=stages,
    )
