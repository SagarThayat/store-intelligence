"""
pipeline/emit.py — Event schema builder and emitter.
Writes validated events to JSONL file + Redis Stream (for live ingestion).
Never suppresses low-confidence events — flags them instead.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import redis


class EventEmitter:
    def __init__(
        self,
        store_id: str,
        output_path: str,
        redis_url: Optional[str] = None,
    ):
        self.store_id = store_id
        self.output_path = Path(output_path)
        self.output_path.parent.mkdir(parents=True, exist_ok=True)
        self._file = open(self.output_path, "a", buffering=1)  # line-buffered

        self._redis: Optional[redis.Redis] = None
        if redis_url:
            try:
                self._redis = redis.from_url(redis_url, decode_responses=True)
                self._redis.ping()
            except Exception as e:
                print(f"[emit] Redis not available: {e} — writing to file only")
                self._redis = None

    def _build(
        self,
        camera_id: str,
        visitor_id: str,
        event_type: str,
        timestamp: datetime,
        zone_id: Optional[str],
        dwell_ms: int,
        is_staff: bool,
        confidence: float,
        queue_depth: Optional[int] = None,
        sku_zone: Optional[str] = None,
        session_seq: int = 0,
    ) -> dict:
        return {
            "event_id": str(uuid.uuid4()),
            "store_id": self.store_id,
            "camera_id": camera_id,
            "visitor_id": visitor_id,
            "event_type": event_type,
            "timestamp": timestamp.astimezone(timezone.utc).isoformat(),
            "zone_id": zone_id,
            "dwell_ms": max(0, dwell_ms),
            "is_staff": is_staff,
            "confidence": round(float(confidence), 4),
            "metadata": {
                "queue_depth": queue_depth,
                "sku_zone": sku_zone,
                "session_seq": session_seq,
            },
        }

    def emit(self, event: dict) -> None:
        line = json.dumps(event)
        self._file.write(line + "\n")

        if self._redis:
            try:
                # Write to Redis Stream for live consumption by API
                self._redis.xadd(
                    f"events:{self.store_id}",
                    {"data": line},
                    maxlen=10000,  # cap stream length
                )
            except Exception as e:
                print(f"[emit] Redis write failed: {e}")

    def emit_entry(self, camera_id, visitor_id, ts, is_staff, confidence, session_seq=0):
        self.emit(self._build(camera_id, visitor_id, "ENTRY", ts, None, 0,
                               is_staff, confidence, session_seq=session_seq))

    def emit_exit(self, camera_id, visitor_id, ts, is_staff, confidence, session_seq=0):
        self.emit(self._build(camera_id, visitor_id, "EXIT", ts, None, 0,
                               is_staff, confidence, session_seq=session_seq))

    def emit_reentry(self, camera_id, visitor_id, ts, is_staff, confidence, session_seq=0):
        self.emit(self._build(camera_id, visitor_id, "REENTRY", ts, None, 0,
                               is_staff, confidence, session_seq=session_seq))

    def emit_zone_enter(self, camera_id, visitor_id, ts, zone_id, is_staff, confidence,
                        sku_zone=None, session_seq=0):
        self.emit(self._build(camera_id, visitor_id, "ZONE_ENTER", ts, zone_id, 0,
                               is_staff, confidence, sku_zone=sku_zone, session_seq=session_seq))

    def emit_zone_exit(self, camera_id, visitor_id, ts, zone_id, dwell_ms, is_staff, confidence,
                       sku_zone=None, session_seq=0):
        self.emit(self._build(camera_id, visitor_id, "ZONE_EXIT", ts, zone_id, dwell_ms,
                               is_staff, confidence, sku_zone=sku_zone, session_seq=session_seq))

    def emit_zone_dwell(self, camera_id, visitor_id, ts, zone_id, dwell_ms, is_staff, confidence,
                        sku_zone=None, session_seq=0):
        self.emit(self._build(camera_id, visitor_id, "ZONE_DWELL", ts, zone_id, dwell_ms,
                               is_staff, confidence, sku_zone=sku_zone, session_seq=session_seq))

    def emit_billing_queue_join(self, camera_id, visitor_id, ts, queue_depth, is_staff, confidence,
                                session_seq=0):
        self.emit(self._build(camera_id, visitor_id, "BILLING_QUEUE_JOIN", ts, "BILLING",
                               0, is_staff, confidence, queue_depth=queue_depth,
                               session_seq=session_seq))

    def emit_billing_queue_abandon(self, camera_id, visitor_id, ts, is_staff, confidence,
                                   session_seq=0):
        self.emit(self._build(camera_id, visitor_id, "BILLING_QUEUE_ABANDON", ts, "BILLING",
                               0, is_staff, confidence, session_seq=session_seq))

    def close(self):
        self._file.flush()
        self._file.close()
        if self._redis:
            self._redis.close()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()
