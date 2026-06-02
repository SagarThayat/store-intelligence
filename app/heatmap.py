"""
app/heatmap.py — GET /stores/{store_id}/heatmap
Zone visit frequency + avg dwell, normalised 0–100 for grid rendering.
data_confidence = LOW when fewer than 20 sessions in window.
"""
from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, Query
from sqlalchemy import text

from app.db import get_db
from app.models import HeatmapResponse, HeatmapZone

router = APIRouter(tags=["heatmap"])

LOW_CONFIDENCE_SESSION_THRESHOLD = 20


@router.get("/stores/{store_id}/heatmap", response_model=HeatmapResponse)
async def get_heatmap(
    store_id: str,
    window_hours: int = Query(default=24, ge=1, le=168),
) -> HeatmapResponse:
    window_start = datetime.utcnow() - timedelta(hours=window_hours)
    window_end = datetime.utcnow()

    async with get_db() as db:
        total_sessions = await db.scalar(
            text("""
                SELECT COUNT(DISTINCT visitor_id) FROM sessions
                WHERE store_id = :sid AND entry_ts > :ws AND is_staff = false
            """),
            {"sid": store_id, "ws": window_start},
        ) or 0

        rows = await db.execute(
            text("""
                SELECT
                    zone_id,
                    COUNT(*) AS visit_count,
                    COALESCE(AVG(dwell_ms), 0) AS avg_dwell
                FROM events
                WHERE store_id = :sid
                  AND ts > :ws
                  AND is_staff = false
                  AND zone_id IS NOT NULL
                  AND event_type IN ('ZONE_ENTER', 'ZONE_DWELL', 'ZONE_EXIT')
                GROUP BY zone_id
                ORDER BY visit_count DESC
            """),
            {"sid": store_id, "ws": window_start},
        )

        zone_data = [
            {
                "zone_id": row.zone_id,
                "visit_count": row.visit_count,
                "avg_dwell": float(row.avg_dwell),
            }
            for row in rows
        ]

    if not zone_data:
        return HeatmapResponse(
            store_id=store_id,
            window_start=window_start,
            window_end=window_end,
            zones=[],
        )

    # ── Normalise visit_count to 0–100 ──
    max_visits = max(z["visit_count"] for z in zone_data)
    confidence: "DataConfidence" = (
        "LOW" if total_sessions < LOW_CONFIDENCE_SESSION_THRESHOLD else "HIGH"
    )

    zones = [
        HeatmapZone(
            zone_id=z["zone_id"],
            normalised_score=round((z["visit_count"] / max_visits) * 100, 1) if max_visits else 0.0,
            avg_dwell_ms=round(z["avg_dwell"], 1),
            visit_count=z["visit_count"],
            data_confidence=confidence,
        )
        for z in zone_data
    ]

    return HeatmapResponse(
        store_id=store_id,
        window_start=window_start,
        window_end=window_end,
        zones=zones,
    )
