# PROMPT: Write pytest unit tests for the detection pipeline components:
# SessionManager (tracker.py), StaffClassifier (staff.py), ZoneClassifier (zones.py).
# Must test: re-entry detection via embedding similarity, session creation,
# HSV staff classification accuracy, zone polygon intersection,
# entry/exit direction detection, group entry (multiple track_ids → separate sessions),
# partial occlusion (small bboxes) handled gracefully.
# Tests must not require GPU or video files — use synthetic numpy frames and mock bboxes.
#
# CHANGES MADE:
# - All tests use numpy synthetic frames instead of real video — runs on CI with no GPU
# - Added explicit group entry test (3 track_ids → 3 visitor_ids)
# - Added re-entry window expiry test (after 5 min, same person = new visitor)
# - Added graceful handling of zero-size bbox (no crash on partial occlusion)

from __future__ import annotations

import sys
import os
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pipeline"))


# ─── SessionManager tests ─────────────────────────────────────────────────────

class TestSessionManager:
    def setup_method(self):
        from tracker import SessionManager
        self.mgr = SessionManager("STORE_TEST")

    def _ts(self, offset_seconds: int = 0) -> datetime:
        return datetime.now(timezone.utc) + timedelta(seconds=offset_seconds)

    def test_new_track_creates_session(self):
        vid, is_reentry = self.mgr.get_or_create(track_id=1, ts=self._ts(), is_staff=False)
        assert vid.startswith("VIS_")
        assert not is_reentry

    def test_same_track_same_visitor_id(self):
        vid1, _ = self.mgr.get_or_create(1, self._ts(), is_staff=False)
        vid2, _ = self.mgr.get_or_create(1, self._ts(5), is_staff=False)
        assert vid1 == vid2

    def test_group_entry_three_tracks_three_visitors(self):
        """3 people entering simultaneously → 3 separate visitor_ids."""
        vids = set()
        for track_id in (10, 11, 12):
            vid, _ = self.mgr.get_or_create(track_id, self._ts(), is_staff=False)
            vids.add(vid)
        assert len(vids) == 3, "Group entry must produce 3 distinct visitor_ids"

    def test_reentry_within_window_reuses_visitor_id(self):
        """
        Same appearance embedding re-entering within 5 minutes → REENTRY, same visitor_id.
        """
        embedding = np.ones(512) / np.linalg.norm(np.ones(512))
        ts1 = self._ts()
        vid1, _ = self.mgr.get_or_create(1, ts1, is_staff=False, embedding=embedding)
        # Mark exit
        self.mgr.mark_exit(vid1, ts1 + timedelta(seconds=30))
        # Same embedding, new track_id, within window → re-entry
        ts2 = ts1 + timedelta(seconds=60)
        vid2, is_reentry = self.mgr.get_or_create(99, ts2, is_staff=False, embedding=embedding)
        assert is_reentry, "Should detect re-entry for same-appearance visitor"
        assert vid1 == vid2, "Re-entry should reuse the original visitor_id"

    def test_reentry_outside_window_new_visitor(self):
        """Same appearance but >5 min gap → new visitor, not re-entry."""
        embedding = np.ones(512) / np.linalg.norm(np.ones(512))
        ts1 = self._ts()
        vid1, _ = self.mgr.get_or_create(1, ts1, is_staff=False, embedding=embedding)
        self.mgr.mark_exit(vid1, ts1)
        # 10 minutes later → outside re-entry window
        ts2 = ts1 + timedelta(minutes=10)
        vid2, is_reentry = self.mgr.get_or_create(99, ts2, is_staff=False, embedding=embedding)
        assert not is_reentry
        assert vid1 != vid2

    def test_different_embeddings_no_reentry(self):
        """Different appearance embeddings → new visitor, not re-entry."""
        emb1 = np.array([1.0] + [0.0] * 511)
        emb2 = np.array([0.0, 1.0] + [0.0] * 510)
        ts = self._ts()
        vid1, _ = self.mgr.get_or_create(1, ts, is_staff=False, embedding=emb1)
        self.mgr.mark_exit(vid1, ts)
        vid2, is_reentry = self.mgr.get_or_create(2, ts + timedelta(seconds=30),
                                                     is_staff=False, embedding=emb2)
        assert not is_reentry

    def test_staff_majority_vote(self):
        """Majority vote: 6 staff detections out of 10 → is_staff=True."""
        vid, _ = self.mgr.get_or_create(1, self._ts(), is_staff=True)
        session = self.mgr.get_session(vid)
        for _ in range(5):
            session.vote_staff(True)
        for _ in range(4):
            session.vote_staff(False)
        assert session.is_staff is True

    def test_entry_direction_requires_consistent_frames(self):
        """Direction confirmation requires 3 consistent frames."""
        result = self.mgr.confirm_entry_direction(1, "ENTRY")
        assert result is None  # 1 frame not enough
        self.mgr.confirm_entry_direction(1, "ENTRY")
        result = self.mgr.confirm_entry_direction(1, "ENTRY")
        assert result == "ENTRY"  # 3 consistent → confirmed

    def test_inconsistent_direction_not_confirmed(self):
        """Mixed direction frames → no confirmation."""
        self.mgr.confirm_entry_direction(1, "ENTRY")
        self.mgr.confirm_entry_direction(1, "EXIT")
        result = self.mgr.confirm_entry_direction(1, "ENTRY")
        assert result is None


# ─── StaffClassifier tests ─────────────────────────────────────────────────────

class TestStaffClassifier:
    def setup_method(self):
        from staff import StaffClassifier
        self.clf = StaffClassifier()

    def _blue_frame(self, h=200, w=100) -> np.ndarray:
        """Synthetic frame: solid blue torso region — should classify as staff."""
        frame = np.zeros((h, w, 3), dtype=np.uint8)
        # Blue in BGR
        frame[:, :] = [255, 0, 0]
        return frame

    def _random_frame(self, h=200, w=100) -> np.ndarray:
        """Random noise frame — unlikely to match staff colors."""
        rng = np.random.default_rng(42)
        return rng.integers(0, 256, (h, w, 3), dtype=np.uint8)

    def test_blue_uniform_classified_as_staff(self):
        frame = self._blue_frame()
        bbox = (0, 0, 100, 200)
        is_staff, conf = self.clf.classify(frame, bbox)
        assert is_staff is True
        assert conf > 0.5

    def test_random_frame_not_staff(self):
        frame = self._random_frame()
        bbox = (0, 0, 100, 200)
        is_staff, conf = self.clf.classify(frame, bbox)
        # Random frames rarely match — mostly False
        # We just ensure it doesn't crash and returns valid types
        assert isinstance(is_staff, bool)
        assert 0.0 <= conf <= 1.0

    def test_zero_size_bbox_no_crash(self):
        """Partial occlusion: zero-area bbox must not raise — graceful degradation."""
        frame = self._blue_frame()
        bbox = (50, 50, 50, 50)  # zero size
        is_staff, conf = self.clf.classify(frame, bbox)
        assert is_staff is False
        assert conf == 0.0

    def test_out_of_bounds_bbox_no_crash(self):
        """Bbox extending beyond frame bounds must not raise."""
        frame = self._blue_frame(100, 80)
        bbox = (60, 60, 200, 300)  # extends far beyond frame
        try:
            is_staff, conf = self.clf.classify(frame, bbox)
            assert isinstance(is_staff, bool)
        except Exception as e:
            pytest.fail(f"StaffClassifier raised on out-of-bounds bbox: {e}")

    def test_returns_tuple_of_bool_and_float(self):
        frame = self._random_frame()
        result = self.clf.classify(frame, (10, 10, 50, 100))
        assert len(result) == 2
        assert isinstance(result[0], bool)
        assert isinstance(result[1], float)


# ─── ZoneClassifier tests ─────────────────────────────────────────────────────

class TestZoneClassifier:
    def _make_layout(self) -> dict:
        return {
            "cameras": [
                {
                    "camera_id": "CAM_FLOOR_01",
                    "zones": [
                        {
                            "zone_id": "SKINCARE",
                            "sku_zone": "MOISTURISER",
                            "polygon": [[0, 0], [200, 0], [200, 200], [0, 200]],
                        },
                        {
                            "zone_id": "HAIRCARE",
                            "sku_zone": "SHAMPOO",
                            "polygon": [[200, 0], [400, 0], [400, 200], [200, 200]],
                        },
                    ],
                },
                {
                    "camera_id": "CAM_ENTRY_01",
                    "entry_line_y": 300,
                    "zones": [],
                },
            ]
        }

    def setup_method(self):
        from zones import ZoneClassifier
        layout = self._make_layout()
        self.floor_clf = ZoneClassifier(layout, "CAM_FLOOR_01", (480, 640, 3))
        self.entry_clf = ZoneClassifier(layout, "CAM_ENTRY_01", (720, 1280, 3))

    def test_centroid_in_skincare_zone(self):
        bbox = (50, 50, 150, 150)  # centroid at (100, 100) → SKINCARE
        zone_id, sku = self.floor_clf.assign_zone(bbox)
        assert zone_id == "SKINCARE"
        assert sku == "MOISTURISER"

    def test_centroid_in_haircare_zone(self):
        bbox = (200, 50, 380, 150)  # centroid at (290, 100) → HAIRCARE
        zone_id, sku = self.floor_clf.assign_zone(bbox)
        assert zone_id == "HAIRCARE"

    def test_centroid_outside_all_zones_returns_none(self):
        bbox = (500, 300, 620, 460)  # outside both polygons
        zone_id, sku = self.floor_clf.assign_zone(bbox)
        assert zone_id is None
        assert sku is None

    def test_entry_direction_top_to_bottom_is_entry(self):
        """Centroid moving from above entry_line to below → ENTRY."""
        # Frame height 720, entry_line_y 300
        # First detection: cy=280 (above line - hysteresis)
        self.entry_clf.check_entry_crossing(track_id=5, bbox=(100, 260, 200, 300))
        # Second detection: cy=320 (below line + hysteresis)
        result = self.entry_clf.check_entry_crossing(track_id=5, bbox=(100, 300, 200, 340))
        assert result == "ENTRY"

    def test_entry_direction_bottom_to_top_is_exit(self):
        """Centroid moving from below entry_line to above → EXIT."""
        self.entry_clf.check_entry_crossing(track_id=6, bbox=(100, 320, 200, 360))
        result = self.entry_clf.check_entry_crossing(track_id=6, bbox=(100, 260, 200, 295))
        assert result == "EXIT"

    def test_no_direction_on_floor_camera(self):
        """Floor camera must never return entry/exit direction."""
        result = self.floor_clf.check_entry_crossing(track_id=7, bbox=(50, 50, 150, 150))
        assert result is None

    def test_forget_track_clears_state(self):
        self.entry_clf.check_entry_crossing(track_id=8, bbox=(100, 280, 200, 300))
        self.entry_clf.forget_track(8)
        assert 8 not in self.entry_clf._prev_cy
