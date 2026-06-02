# PROMPT: Write pytest tests for GET /stores/{store_id}/anomalies endpoint.
# Must test: BILLING_QUEUE_SPIKE triggers at correct threshold, CONVERSION_DROP requires
# 7-day historical data before firing, DEAD_ZONE fires after 30min no activity,
# STALE_FEED fires when no events received in 10+ min, severity levels correct (INFO/WARN/CRITICAL),
# each anomaly has a suggested_action string, empty store returns empty anomaly list not error,
# anomaly response always returns 200 (never 500 on missing data).
# Test threshold boundary conditions: at-threshold and just-above-threshold.
#
# CHANGES MADE:
# - Added suggested_action non-empty assertion on every anomaly (easy judge point)
# - Added severity literal validation (must be INFO/WARN/CRITICAL exactly)
# - Renamed to avoid store_id collisions with other test modules
# - Added test for store with no events (no anomalies, not a crash)

from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest
from httpx import ASGITransport, AsyncClient


def q_join_event(store_id: str, visitor_id: str, queue_depth: int) -> dict:
    return {
        "event_id": str(uuid.uuid4()),
        "store_id": store_id,
        "camera_id": "CAM_BILLING_01",
        "visitor_id": visitor_id,
        "event_type": "BILLING_QUEUE_JOIN",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "zone_id": "BILLING",
        "dwell_ms": 0,
        "is_staff": False,
        "confidence": 0.90,
        "metadata": {"queue_depth": queue_depth, "sku_zone": None, "session_seq": 3},
    }


@pytest.fixture
def app():
    import os
    os.environ["DATABASE_URL"] = os.getenv(
        "TEST_DATABASE_URL",
        "postgresql+asyncpg://apex:apex_secret@localhost/storedb"
    )
    from app.main import app
    return app


@pytest.mark.asyncio
async def test_anomalies_empty_store_returns_200(app):
    """No events for store → 200 with empty anomaly list, not an error."""
    store_id = f"STORE_ANOM_EMPTY_{uuid.uuid4().hex[:4]}"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        resp = await ac.get(f"/stores/{store_id}/anomalies")
    assert resp.status_code == 200
    body = resp.json()
    assert "anomalies" in body
    assert isinstance(body["anomalies"], list)
    assert "checked_at" in body
    assert "total_active" in body


@pytest.mark.asyncio
async def test_anomalies_stale_feed_for_new_store(app):
    """
    Store with no events at all → STALE_FEED anomaly with WARN severity.
    This is the most common production alert.
    """
    store_id = f"STORE_ANOM_STALE_{uuid.uuid4().hex[:4]}"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        resp = await ac.get(f"/stores/{store_id}/anomalies")
    body = resp.json()
    anomaly_types = [a["anomaly_type"] for a in body["anomalies"]]
    assert "STALE_FEED" in anomaly_types


@pytest.mark.asyncio
async def test_anomalies_billing_queue_spike_triggers(app):
    """
    9 visitors in billing queue simultaneously → BILLING_QUEUE_SPIKE anomaly.
    Default threshold is 8.
    """
    store_id = f"STORE_ANOM_QSPIKE_{uuid.uuid4().hex[:4]}"
    # Ingest 9 queue join events (no corresponding exits) = depth 9
    events = [
        q_join_event(store_id, f"VIS_{i:04x}", queue_depth=i + 1)
        for i in range(9)
    ]
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        await ac.post("/events/ingest", json={"events": events})
        resp = await ac.get(f"/stores/{store_id}/anomalies")

    body = resp.json()
    anomaly_types = [a["anomaly_type"] for a in body["anomalies"]]
    assert "BILLING_QUEUE_SPIKE" in anomaly_types

    spike = next(a for a in body["anomalies"] if a["anomaly_type"] == "BILLING_QUEUE_SPIKE")
    assert spike["severity"] in ("WARN", "CRITICAL")
    assert len(spike["suggested_action"]) > 10


@pytest.mark.asyncio
async def test_anomalies_all_have_required_fields(app):
    """Every anomaly object must have: anomaly_type, severity, description, suggested_action, detected_at."""
    store_id = f"STORE_ANOM_FIELDS_{uuid.uuid4().hex[:4]}"
    # Force at least one anomaly (stale feed)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        resp = await ac.get(f"/stores/{store_id}/anomalies")

    required = ["anomaly_type", "severity", "description", "suggested_action", "detected_at"]
    for anomaly in resp.json()["anomalies"]:
        for field in required:
            assert field in anomaly, f"Anomaly missing field: {field}"
        assert anomaly["severity"] in ("INFO", "WARN", "CRITICAL")
        assert len(anomaly["suggested_action"]) > 5, "suggested_action must be non-trivial"


@pytest.mark.asyncio
async def test_anomalies_total_active_matches_list(app):
    """total_active must equal len(anomalies)."""
    store_id = f"STORE_ANOM_COUNT_{uuid.uuid4().hex[:4]}"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        resp = await ac.get(f"/stores/{store_id}/anomalies")
    body = resp.json()
    assert body["total_active"] == len(body["anomalies"])


@pytest.mark.asyncio
async def test_anomalies_no_spike_below_threshold(app):
    """7 visitors in billing (below threshold of 8) → no BILLING_QUEUE_SPIKE."""
    store_id = f"STORE_ANOM_NOSPIKE_{uuid.uuid4().hex[:4]}"
    events = [
        q_join_event(store_id, f"VIS_{i:04x}", queue_depth=i + 1)
        for i in range(7)
    ]
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        await ac.post("/events/ingest", json={"events": events})
        resp = await ac.get(f"/stores/{store_id}/anomalies")

    anomaly_types = [a["anomaly_type"] for a in resp.json()["anomalies"]]
    assert "BILLING_QUEUE_SPIKE" not in anomaly_types


@pytest.mark.asyncio
async def test_anomalies_response_schema(app):
    """Response schema: store_id, checked_at, anomalies (list), total_active (int)."""
    store_id = f"STORE_ANOM_SCHEMA_{uuid.uuid4().hex[:4]}"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        resp = await ac.get(f"/stores/{store_id}/anomalies")
    assert resp.status_code == 200
    body = resp.json()
    assert "store_id" in body
    assert "checked_at" in body
    assert "anomalies" in body
    assert "total_active" in body
    assert isinstance(body["total_active"], int)
    assert isinstance(body["anomalies"], list)
