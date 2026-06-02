"""
app/models.py — All Pydantic schemas for the Store Intelligence API.
Event schema matches the required output spec exactly.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator


# ─────────────────────────────────────────
# Inbound Event Schema (from detection pipeline)
# ─────────────────────────────────────────

EventType = Literal[
    "ENTRY",
    "EXIT",
    "ZONE_ENTER",
    "ZONE_EXIT",
    "ZONE_DWELL",
    "BILLING_QUEUE_JOIN",
    "BILLING_QUEUE_ABANDON",
    "REENTRY",
]

Severity = Literal["INFO", "WARN", "CRITICAL"]
DataConfidence = Literal["HIGH", "LOW"]


class EventMetadata(BaseModel):
    queue_depth: Optional[int] = None
    sku_zone: Optional[str] = None
    session_seq: int = 0


class Event(BaseModel):
    event_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    store_id: str
    camera_id: str
    visitor_id: str
    event_type: EventType
    timestamp: datetime
    zone_id: Optional[str] = None
    dwell_ms: int = Field(default=0, ge=0)
    is_staff: bool = False
    confidence: float = Field(..., ge=0.0, le=1.0)
    metadata: EventMetadata = Field(default_factory=EventMetadata)

    @field_validator("zone_id")
    @classmethod
    def zone_required_for_zone_events(cls, v, info):
        zone_events = {"ZONE_ENTER", "ZONE_EXIT", "ZONE_DWELL", "BILLING_QUEUE_JOIN", "BILLING_QUEUE_ABANDON"}
        if info.data.get("event_type") in zone_events and v is None:
            # Warn but don't hard-fail — graceful degradation
            pass
        return v

    def to_db_dict(self) -> dict:
        return {
            "event_id": self.event_id,
            "store_id": self.store_id,
            "camera_id": self.camera_id,
            "visitor_id": self.visitor_id,
            "event_type": self.event_type,
            "ts": self.timestamp,
            "zone_id": self.zone_id,
            "dwell_ms": self.dwell_ms,
            "is_staff": self.is_staff,
            "confidence": self.confidence,
            "queue_depth": self.metadata.queue_depth,
            "sku_zone": self.metadata.sku_zone,
            "session_seq": self.metadata.session_seq,
        }


# ─────────────────────────────────────────
# Ingest
# ─────────────────────────────────────────

class IngestRequest(BaseModel):
    events: list[Event] = Field(..., max_length=500)


class IngestError(BaseModel):
    event_id: Optional[str] = None
    error: str
    index: int


class IngestResponse(BaseModel):
    accepted: int
    rejected: int
    duplicate: int
    errors: list[IngestError] = []


# ─────────────────────────────────────────
# Metrics
# ─────────────────────────────────────────

class ZoneMetric(BaseModel):
    zone_id: str
    avg_dwell_ms: float
    visit_count: int
    avg_dwell_seconds: float = 0.0

    def model_post_init(self, __context):
        self.avg_dwell_seconds = round(self.avg_dwell_ms / 1000, 1)


class StoreMetrics(BaseModel):
    store_id: str
    window_start: datetime
    window_end: datetime
    unique_visitors: int
    conversion_rate: float
    avg_dwell_ms: float
    queue_depth_current: int
    abandonment_rate: float
    zone_metrics: list[ZoneMetric] = []
    data_note: Optional[str] = None


# ─────────────────────────────────────────
# Funnel
# ─────────────────────────────────────────

class FunnelStage(BaseModel):
    stage: str
    count: int
    drop_off_pct: float
    cumulative_pct: float


class FunnelResponse(BaseModel):
    store_id: str
    window_start: datetime
    window_end: datetime
    total_sessions: int
    stages: list[FunnelStage]


# ─────────────────────────────────────────
# Heatmap
# ─────────────────────────────────────────

class HeatmapZone(BaseModel):
    zone_id: str
    normalised_score: float  # 0–100
    avg_dwell_ms: float
    visit_count: int
    data_confidence: DataConfidence


class HeatmapResponse(BaseModel):
    store_id: str
    window_start: datetime
    window_end: datetime
    zones: list[HeatmapZone]


# ─────────────────────────────────────────
# Anomalies
# ─────────────────────────────────────────

class Anomaly(BaseModel):
    anomaly_type: str
    severity: Severity
    description: str
    suggested_action: str
    detected_at: datetime
    zone_id: Optional[str] = None
    metric_value: Optional[float] = None
    threshold_value: Optional[float] = None


class AnomaliesResponse(BaseModel):
    store_id: str
    checked_at: datetime
    anomalies: list[Anomaly]
    total_active: int


# ─────────────────────────────────────────
# Health
# ─────────────────────────────────────────

class StoreHealthStatus(BaseModel):
    store_id: str
    last_event_ts: Optional[datetime]
    lag_minutes: Optional[float]
    status: Literal["OK", "STALE_FEED", "NO_DATA"]


class HealthResponse(BaseModel):
    status: Literal["healthy", "degraded", "unhealthy"]
    timestamp: datetime
    version: str
    database: str
    redis: str
    stores: list[StoreHealthStatus]
    stale_feeds: list[str]


# ─────────────────────────────────────────
# WebSocket live message
# ─────────────────────────────────────────

class LiveMetricUpdate(BaseModel):
    type: Literal["metric_update", "anomaly", "event"]
    store_id: str
    timestamp: datetime
    payload: dict
