"""
app/ingestion.py — POST /events/ingest
Idempotent by event_id. Accepts up to 500 events per batch.
Returns partial success on malformed events — never all-or-nothing.
Updates session table in the same transaction.
"""
from __future__ import annotations

import structlog
from fastapi import APIRouter
from sqlalchemy import text

from app.db import get_db
from app.models import Event, IngestError, IngestRequest, IngestResponse
from app.redis_client import is_duplicate_event, publish_live_event

router = APIRouter(tags=["ingest"])
logger = structlog.get_logger()


async def _upsert_event(db, event: Event) -> None:
    await db.execute(
        text("""
            INSERT INTO events (
                event_id, store_id, camera_id, visitor_id, event_type,
                ts, zone_id, dwell_ms, is_staff, confidence,
                queue_depth, sku_zone, session_seq
            ) VALUES (
                :event_id, :store_id, :camera_id, :visitor_id, :event_type,
                :ts, :zone_id, :dwell_ms, :is_staff, :confidence,
                :queue_depth, :sku_zone, :session_seq
            )
            ON CONFLICT DO NOTHING
        """),
        event.to_db_dict(),
    )


async def _upsert_session(db, event: Event) -> None:
    """Maintain the sessions table from event stream."""
    if event.is_staff:
        return  # staff never tracked in session metrics

    if event.event_type == "ENTRY":
        await db.execute(
            text("""
                INSERT INTO sessions (store_id, visitor_id, entry_ts, is_staff)
                VALUES (:store_id, :visitor_id, :ts, false)
                ON CONFLICT (store_id, visitor_id)
                DO UPDATE SET
                    entry_ts = LEAST(sessions.entry_ts, EXCLUDED.entry_ts),
                    updated_at = NOW()
            """),
            {"store_id": event.store_id, "visitor_id": event.visitor_id, "ts": event.timestamp},
        )

    elif event.event_type == "EXIT":
        await db.execute(
            text("""
                INSERT INTO sessions (store_id, visitor_id, exit_ts, is_staff)
                VALUES (:store_id, :visitor_id, :ts, false)
                ON CONFLICT (store_id, visitor_id)
                DO UPDATE SET
                    exit_ts = GREATEST(sessions.exit_ts, EXCLUDED.exit_ts),
                    updated_at = NOW()
            """),
            {"store_id": event.store_id, "visitor_id": event.visitor_id, "ts": event.timestamp},
        )

    elif event.event_type == "REENTRY":
        await db.execute(
            text("""
                INSERT INTO sessions (store_id, visitor_id, reentry_count, is_staff)
                VALUES (:store_id, :visitor_id, 1, false)
                ON CONFLICT (store_id, visitor_id)
                DO UPDATE SET
                    reentry_count = sessions.reentry_count + 1,
                    updated_at = NOW()
            """),
            {"store_id": event.store_id, "visitor_id": event.visitor_id},
        )

    elif event.event_type in ("ZONE_ENTER", "ZONE_DWELL", "ZONE_EXIT") and event.zone_id:
        # Ensure we have a session entry timestamp even if the pipeline never emitted ENTRY/REENTRY.
        # First ZONE_* event acts as a fallback entry_ts.
        await db.execute(
            text("""
                INSERT INTO sessions (
                    store_id,
                    visitor_id,
                    entry_ts,
                    reached_zone,
                    zones_visited,
                    is_staff
                )
                VALUES (
                    :store_id,
                    :visitor_id,
                    :ts,
                    true,
                    ARRAY[:zone_id],
                    false
                )
                ON CONFLICT (store_id, visitor_id)
                DO UPDATE SET
                    reached_zone = true,
                    zones_visited = array_append(
                        sessions.zones_visited,
                        :zone_id
                    ),
                    entry_ts = COALESCE(sessions.entry_ts, EXCLUDED.entry_ts),
                    updated_at = NOW()
                WHERE NOT (:zone_id = ANY(sessions.zones_visited))
            """),
            {
                "store_id": event.store_id,
                "visitor_id": event.visitor_id,
                "zone_id": event.zone_id,
                "ts": event.timestamp,
            },
        )

    elif event.event_type in ("BILLING_QUEUE_JOIN",):
        await db.execute(
            text("""
                INSERT INTO sessions (store_id, visitor_id, reached_billing, is_staff)
                VALUES (:store_id, :visitor_id, true, false)
                ON CONFLICT (store_id, visitor_id)
                DO UPDATE SET reached_billing = true, updated_at = NOW()
            """),
            {"store_id": event.store_id, "visitor_id": event.visitor_id},
        )

    elif event.event_type == "BILLING_QUEUE_ABANDON":
        await db.execute(
            text("""
                INSERT INTO sessions (store_id, visitor_id, abandoned_queue, is_staff)
                VALUES (:store_id, :visitor_id, true, false)
                ON CONFLICT (store_id, visitor_id)
                DO UPDATE SET abandoned_queue = true, updated_at = NOW()
            """),
            {"store_id": event.store_id, "visitor_id": event.visitor_id},
        )


@router.post("/events/ingest", response_model=IngestResponse)
async def ingest_events(req: IngestRequest) -> IngestResponse:
    accepted = rejected = duplicate = 0
    errors: list[IngestError] = []

    async with get_db() as db:
        for idx, event in enumerate(req.events):
            try:
                # ── Idempotency check (Redis O(1)) ──
                if await is_duplicate_event(event.event_id):
                    duplicate += 1
                    continue

                # ── Persist event ──
                await _upsert_event(db, event)

                # ── Update session aggregate ──
                await _upsert_session(db, event)

                accepted += 1

                # ── Publish to live WebSocket channel ──
                await publish_live_event(event.store_id, event.model_dump_json())

            except Exception as exc:
                # Partial success: log and continue, never abort the batch
                rejected += 1
                errors.append(
                    IngestError(
                        event_id=getattr(event, "event_id", None),
                        error=str(exc),
                        index=idx,
                    )
                )
                logger.warning(
                    "event_ingest_error",
                    event_id=getattr(event, "event_id", "unknown"),
                    error=str(exc),
                )

        await db.commit()

    structlog.contextvars.bind_contextvars(event_count=accepted)
    logger.info(
        "ingest_complete",
        accepted=accepted,
        rejected=rejected,
        duplicate=duplicate,
    )

    return IngestResponse(
        accepted=accepted,
        rejected=rejected,
        duplicate=duplicate,
        errors=errors,
    )
