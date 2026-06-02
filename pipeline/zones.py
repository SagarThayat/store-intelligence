"""
pipeline/zones.py — Zone classifier for Brigade Road store.
Entry/exit detection based on camera TYPE from layout, not camera_id name.
"""
from __future__ import annotations
from typing import Optional
import numpy as np
from shapely.geometry import Point, Polygon
 
DEFAULT_ENTRY_LINE_FRACTION = 0.55
ENTRY_HYSTERESIS_PX = 15
 
 
class ZoneClassifier:
    def __init__(self, layout: dict, camera_id: str, frame_shape: tuple):
        self.camera_id = camera_id
        self.frame_h, self.frame_w = frame_shape[0], frame_shape[1]
        self.zones: dict[str, Polygon] = {}
        self.zone_skus: dict[str, Optional[str]] = {}
 
        cam_config = self._find_camera(layout, camera_id)
 
        if cam_config:
            # Check type field — entry_exit type = entry camera
            cam_type = cam_config.get("type", "").lower()
            self.is_entry_camera = cam_type == "entry_exit"
 
            for zone in cam_config.get("zones", []):
                pts = zone.get("polygon", [])
                if len(pts) >= 3:
                    self.zones[zone["zone_id"]] = Polygon(pts)
                    self.zone_skus[zone["zone_id"]] = zone.get("sku_zone")
 
            entry_line = cam_config.get("entry_line_y")
            if entry_line and entry_line != "null":
                self.entry_line_y = int(entry_line)
            else:
                self.entry_line_y = int(self.frame_h * DEFAULT_ENTRY_LINE_FRACTION)
        else:
            self.is_entry_camera = False
            self.entry_line_y = int(self.frame_h * DEFAULT_ENTRY_LINE_FRACTION)
 
        self._prev_cy: dict[int, float] = {}
 
        print(f"  [{camera_id}] entry_camera={self.is_entry_camera} entry_line_y={self.entry_line_y} zones={list(self.zones.keys())}")
 
    @staticmethod
    def _find_camera(layout: dict, camera_id: str) -> Optional[dict]:
        for cam in layout.get("cameras", []):
            if cam.get("camera_id") == camera_id:
                return cam
        for store in layout.get("stores", {}).values():
            for cam in store.get("cameras", []):
                if cam.get("camera_id") == camera_id:
                    return cam
        return None
 
    def assign_zone(self, bbox: tuple) -> tuple[Optional[str], Optional[str]]:
        cx = (bbox[0] + bbox[2]) / 2
        cy = (bbox[1] + bbox[3]) / 2
        pt = Point(cx, cy)
        for zone_id, polygon in self.zones.items():
            try:
                if polygon.contains(pt):
                    return zone_id, self.zone_skus.get(zone_id)
            except Exception:
                continue
        return None, None
 
    def check_entry_crossing(self, track_id: int, bbox: tuple) -> Optional[str]:
        if not self.is_entry_camera:
            return None
 
        cy = (bbox[1] + bbox[3]) / 2
        prev_cy = self._prev_cy.get(track_id)
        self._prev_cy[track_id] = cy
 
        if prev_cy is None:
            return None
 
        line_y = self.entry_line_y
        prev_above = prev_cy < (line_y - ENTRY_HYSTERESIS_PX)
        prev_below = prev_cy > (line_y + ENTRY_HYSTERESIS_PX)
        curr_above = cy < (line_y - ENTRY_HYSTERESIS_PX)
        curr_below = cy > (line_y + ENTRY_HYSTERESIS_PX)
 
        if prev_above and curr_below:
            return "ENTRY"
        if prev_below and curr_above:
            return "EXIT"
        return None
 
    def forget_track(self, track_id: int) -> None:
        self._prev_cy.pop(track_id, None)
 
    def get_billing_zone_ids(self) -> list[str]:
        return [z for z in self.zones if "BILLING" in z.upper() or "CASH" in z.upper()]