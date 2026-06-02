"""
pipeline/tracker.py — Session management, Re-ID, and re-entry detection.

Key design decisions (documented in CHOICES.md):
- Re-entry: cosine similarity on HSV histogram embedding within 5-min window
- Group handling: ByteTrack assigns separate track_ids per person — one session per track_id
- Staff: flagged per-detection, session inherits majority vote
- Re-entry creates REENTRY event, reuses visitor_id (no double-counting)
"""
from __future__ import annotations

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Callable, Optional

import numpy as np

# Thresholds
REENTRY_WINDOW_SECONDS = 300      # 5 min: if same appearance re-enters, it's re-entry
EMBEDDING_SIMILARITY_THRESHOLD = 0.75  # cosine similarity
ZONE_DWELL_EMIT_INTERVAL_MS = 30_000   # emit ZONE_DWELL every 30s of continuous dwell
ENTRY_LINE_CROSSING_FRAMES = 3         # require 3 frames of consistent direction


def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    if a is None or b is None:
        return 0.0
    denom = (np.linalg.norm(a) * np.linalg.norm(b))
    if denom < 1e-8:
        return 0.0
    return float(np.dot(a, b) / denom)


@dataclass
class ZoneDwellState:
    zone_id: str
    enter_ts: datetime
    last_dwell_emit_ts: Optional[datetime] = None
    total_dwell_ms: int = 0


@dataclass
class VisitorSession:
    visitor_id: str
    store_id: str
    is_staff: bool
    first_seen_ts: datetime
    last_seen_ts: datetime
    exit_ts: Optional[datetime] = None
    current_zone: Optional[str] = None
    zone_state: Optional[ZoneDwellState] = None
    embedding: Optional[np.ndarray] = None
    session_seq: int = 0  # incremented per event within session
    reentry_count: int = 0
    _staff_votes: list = field(default_factory=list)

    def next_seq(self) -> int:
        self.session_seq += 1
        return self.session_seq

    def vote_staff(self, is_staff: bool):
        """Majority vote over 10 detections for staff classification."""
        self._staff_votes.append(is_staff)
        if len(self._staff_votes) > 10:
            self._staff_votes.pop(0)
        self.is_staff = sum(self._staff_votes) > len(self._staff_votes) / 2


class SessionManager:
    def __init__(self, store_id: str):
        self.store_id = store_id
        self._track_to_visitor: dict[int, str] = {}
        self._sessions: dict[str, VisitorSession] = {}
        self._recent_exits: list[VisitorSession] = []
        self._entry_direction_buffer: dict[int, list[str]] = defaultdict(list)

    def get_or_create(
        self,
        track_id: int,
        ts: datetime,
        is_staff: bool,
        embedding: Optional[np.ndarray] = None,
    ) -> tuple[str, bool]:
        """
        Returns (visitor_id, is_reentry).
        Re-entry detection: match embedding against recent exits.
        """
        if track_id in self._track_to_visitor:
            vid = self._track_to_visitor[track_id]
            session = self._sessions[vid]
            session.last_seen_ts = ts
            session.vote_staff(is_staff)
            if embedding is not None:
                session.embedding = embedding
            return vid, False

        # ── Re-entry check ──
        is_reentry = False
        matched_visitor_id = None

        if embedding is not None:
            cutoff = ts - timedelta(seconds=REENTRY_WINDOW_SECONDS)
            for prev in reversed(self._recent_exits):
                if prev.exit_ts and prev.exit_ts < cutoff:
                    break
                if prev.embedding is not None:
                    sim = cosine_similarity(embedding, prev.embedding)
                    if sim >= EMBEDDING_SIMILARITY_THRESHOLD:
                        matched_visitor_id = prev.visitor_id
                        is_reentry = True
                        prev.reentry_count += 1
                        break

        visitor_id = matched_visitor_id or f"VIS_{uuid.uuid4().hex[:6]}"
        session = VisitorSession(
            visitor_id=visitor_id,
            store_id=self.store_id,
            is_staff=is_staff,
            first_seen_ts=ts,
            last_seen_ts=ts,
            embedding=embedding,
            _staff_votes=[is_staff],
        )
        self._sessions[visitor_id] = session
        self._track_to_visitor[track_id] = visitor_id
        return visitor_id, is_reentry

    def mark_exit(self, visitor_id: str, ts: datetime) -> None:
        session = self._sessions.get(visitor_id)
        if session:
            session.exit_ts = ts
            self._recent_exits.append(session)
            # Prune old exits
            cutoff = ts - timedelta(seconds=REENTRY_WINDOW_SECONDS)
            self._recent_exits = [
                s for s in self._recent_exits
                if s.exit_ts is None or s.exit_ts > cutoff
            ]

    def update_zone(
        self,
        visitor_id: str,
        new_zone: Optional[str],
        ts: datetime,
        emit_fn: Callable,
        camera_id: str,
        confidence: float,
    ) -> None:
        """
        Called every frame for each tracked person.
        Emits ZONE_ENTER, ZONE_EXIT, ZONE_DWELL as transitions occur.
        """
        session = self._sessions.get(visitor_id)
        if session is None or session.is_staff:
            return

        prev_zone = session.current_zone

        # ── Zone transition ──
        if new_zone != prev_zone:
            # Emit ZONE_EXIT for previous zone
            if prev_zone and session.zone_state:
                dwell_ms = int((ts - session.zone_state.enter_ts).total_seconds() * 1000)
                emit_fn("ZONE_EXIT", visitor_id, ts, prev_zone, dwell_ms, camera_id, confidence,
                        session.next_seq())

            # Emit ZONE_ENTER for new zone
            if new_zone:
                emit_fn("ZONE_ENTER", visitor_id, ts, new_zone, 0, camera_id, confidence,
                        session.next_seq())
                session.zone_state = ZoneDwellState(zone_id=new_zone, enter_ts=ts)

            session.current_zone = new_zone

        # ── Dwell check: emit every 30s of continuous presence ──
        elif new_zone and session.zone_state:
            elapsed_ms = int((ts - session.zone_state.enter_ts).total_seconds() * 1000)
            last_emit_ms = 0
            if session.zone_state.last_dwell_emit_ts:
                last_emit_ms = int(
                    (session.zone_state.last_dwell_emit_ts - session.zone_state.enter_ts)
                    .total_seconds() * 1000
                )
            if elapsed_ms - last_emit_ms >= ZONE_DWELL_EMIT_INTERVAL_MS:
                emit_fn("ZONE_DWELL", visitor_id, ts, new_zone, elapsed_ms,
                        camera_id, confidence, session.next_seq())
                session.zone_state.last_dwell_emit_ts = ts

    def confirm_entry_direction(self, track_id: int, direction: str) -> Optional[str]:
        """
        Require N consistent direction votes before emitting ENTRY/EXIT.
        Prevents single-frame noise triggering spurious events.
        """
        buf = self._entry_direction_buffer[track_id]
        buf.append(direction)
        if len(buf) > ENTRY_LINE_CROSSING_FRAMES * 2:
            buf.pop(0)
        if (
            len(buf) >= ENTRY_LINE_CROSSING_FRAMES
            and all(d == direction for d in buf[-ENTRY_LINE_CROSSING_FRAMES:])
        ):
            buf.clear()
            return direction
        return None

    def get_session(self, visitor_id: str) -> Optional[VisitorSession]:
        return self._sessions.get(visitor_id)

    def all_sessions(self) -> list[VisitorSession]:
        return list(self._sessions.values())
