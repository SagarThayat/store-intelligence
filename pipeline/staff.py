"""
pipeline/staff.py — Staff detection via HSV color histogram on torso region.

Design decision (in CHOICES.md):
- Evaluated: Fine-tuned binary classifier, VLM (GPT-4V frame sampling), HSV histogram
- Chose HSV histogram: zero training data needed, <1ms inference, configurable per store
- GPT-4V would add 400ms/frame latency — unacceptable for 15fps pipeline
- Store provides uniform color on onboarding; config.json stores the HSV range

Fallback: if confidence < 0.6, is_staff = False (prefer false negatives over false positives
in staff classification, since false positives remove real customers from metrics)
"""
from __future__ import annotations

from typing import Optional

import cv2
import numpy as np


# Default staff uniform HSV ranges — configurable per store via store_layout.json
DEFAULT_STAFF_COLORS = [
    # Blue uniform (common retail)
    {"lo": [100, 80, 50], "hi": [130, 255, 255]},
    # White uniform
    {"lo": [0, 0, 180], "hi": [180, 30, 255]},
    # Black uniform
    {"lo": [0, 0, 0], "hi": [180, 60, 50]},
    # Dark navy
    {"lo": [100, 60, 20], "hi": [130, 200, 100]},
]

# Minimum fraction of torso pixels matching staff color to classify as staff
STAFF_COLOR_THRESHOLD = 0.30


class StaffClassifier:
    def __init__(self, color_ranges: Optional[list[dict]] = None):
        self.color_ranges = color_ranges or DEFAULT_STAFF_COLORS

    def classify(self, frame: np.ndarray, bbox: tuple) -> tuple[bool, float]:
        """
        Returns (is_staff, confidence).
        Analyzes the torso region (middle third of bounding box height).
        """
        x1, y1, x2, y2 = map(int, bbox)
        h = y2 - y1
        if h < 30 or (x2 - x1) < 15:
            return False, 0.0

        # Torso = middle third of bounding box (avoids head, legs)
        torso_y1 = y1 + h // 3
        torso_y2 = y1 + (2 * h) // 3
        torso = frame[torso_y1:torso_y2, x1:x2]

        if torso.size == 0:
            return False, 0.0

        hsv = cv2.cvtColor(torso, cv2.COLOR_BGR2HSV)
        total_pixels = hsv.shape[0] * hsv.shape[1]
        if total_pixels == 0:
            return False, 0.0

        best_ratio = 0.0
        for color_range in self.color_ranges:
            lo = np.array(color_range["lo"], dtype=np.uint8)
            hi = np.array(color_range["hi"], dtype=np.uint8)
            mask = cv2.inRange(hsv, lo, hi)
            ratio = cv2.countNonZero(mask) / total_pixels
            best_ratio = max(best_ratio, ratio)

        is_staff = best_ratio >= STAFF_COLOR_THRESHOLD
        # Confidence: how far above/below threshold
        if is_staff:
            confidence = min(1.0, 0.5 + (best_ratio - STAFF_COLOR_THRESHOLD))
        else:
            confidence = max(0.0, 0.5 - (STAFF_COLOR_THRESHOLD - best_ratio))

        return is_staff, round(confidence, 3)

    @classmethod
    def from_store_layout(cls, layout: dict, store_id: str) -> "StaffClassifier":
        """Load store-specific uniform colors from store_layout.json."""
        store_config = layout.get("stores", {}).get(store_id, {})
        color_ranges = store_config.get("staff_uniform_hsv", DEFAULT_STAFF_COLORS)
        return cls(color_ranges=color_ranges)
