"""
pipeline/detect.py — Detection loop for Brigade Road CCTV clips.
YOLOv8n + ByteTrack. Handles all 5 cameras.
"""
from __future__ import annotations
import argparse, json, os, sys
from datetime import datetime, timedelta, timezone
from typing import Optional
import cv2
import numpy as np
from tqdm import tqdm
from emit import EventEmitter
from staff import StaffClassifier
from tracker import SessionManager
from zones import ZoneClassifier
 
MIN_CONFIDENCE = 0.25
PERSON_CLASS_ID = 0
 
 
def parse_clip_start(clip_path: str, override: str = None) -> datetime:
    if override:
        return datetime.fromisoformat(override.replace("Z", "+00:00"))
    mtime = os.path.getmtime(clip_path)
    return datetime.fromtimestamp(mtime, tz=timezone.utc)
 
 
def extract_embedding(frame: np.ndarray, bbox: tuple) -> Optional[np.ndarray]:
    x1, y1, x2, y2 = map(int, bbox)
    crop = frame[max(0,y1):max(0,y2), max(0,x1):max(0,x2)]
    if crop.size == 0:
        return None
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0,1,2], None, [8,8,8], [0,180,0,256,0,256])
    cv2.normalize(hist, hist)
    return hist.flatten()
 
 
def process_clip(clip_path, store_id, camera_id, layout, emitter,
                 frame_skip=1, clip_start_override=None):
    try:
        from ultralytics import YOLO
        import supervision as sv
    except ImportError:
        raise ImportError("Run: pip install ultralytics supervision")
 
    model = YOLO("yolov8n.pt")
    tracker = sv.ByteTrack()
    session_mgr = SessionManager(store_id)
    staff_clf = StaffClassifier.from_store_layout(layout, store_id)
 
    cap = cv2.VideoCapture(clip_path)
    if not cap.isOpened():
        raise ValueError(f"Cannot open: {clip_path}")
 
    fps = cap.get(cv2.CAP_PROP_FPS) or 15.0
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    clip_start = parse_clip_start(clip_path, clip_start_override)
 
    ret, sample_frame = cap.read()
    if not ret:
        cap.release()
        return {"entries":0,"exits":0,"reentries":0,"events_emitted":0,"frames_processed":0}
    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
 
    zone_clf = ZoneClassifier(layout, camera_id, sample_frame.shape)
    billing_zones = zone_clf.get_billing_zone_ids()
    active_track_ids: set[int] = set()
 
    stats = {"entries":0,"exits":0,"reentries":0,"events_emitted":0,"frames_processed":0}
 
    def emit_zone_fn(event_type, visitor_id, ts, zone_id, dwell_ms, cam_id, conf, seq):
        session = session_mgr.get_session(visitor_id)
        is_staff = session.is_staff if session else False
        sku = zone_clf.zone_skus.get(zone_id)
        if event_type == "ZONE_ENTER":
            emitter.emit_zone_enter(cam_id, visitor_id, ts, zone_id, is_staff, conf, sku_zone=sku, session_seq=seq)
        elif event_type == "ZONE_EXIT":
            emitter.emit_zone_exit(cam_id, visitor_id, ts, zone_id, dwell_ms, is_staff, conf, sku_zone=sku, session_seq=seq)
        elif event_type == "ZONE_DWELL":
            emitter.emit_zone_dwell(cam_id, visitor_id, ts, zone_id, dwell_ms, is_staff, conf, sku_zone=sku, session_seq=seq)
        stats["events_emitted"] += 1
 
    pbar = tqdm(total=total_frames, desc=f"{camera_id}", unit="frame")
 
    while cap.isOpened():
        ret, frame = cap.read()
        if not ret:
            break
        frame_no = int(cap.get(cv2.CAP_PROP_POS_FRAMES))
        pbar.update(1)
        if frame_no % frame_skip != 0:
            continue
 
        ts = clip_start + timedelta(seconds=frame_no / fps)
 
        try:
            results = model(frame, classes=[PERSON_CLASS_ID], verbose=False)[0]
            detections = sv.Detections.from_ultralytics(results)
            detections = tracker.update_with_detections(detections)
        except Exception:
            continue
 
        current_ids: set[int] = set()
 
        # Safe check — skip if no tracked detections
        if (detections.tracker_id is None or
                len(detections.tracker_id) == 0 or
                len(detections.xyxy) == 0):
            # Still handle disappeared tracks
            disappeared = active_track_ids - current_ids
            for track_id in disappeared:
                vid = session_mgr._track_to_visitor.get(track_id)
                if vid and camera_id == "CAM_1":
                    session = session_mgr.get_session(vid)
                    if session and session.exit_ts is None:
                        cy = zone_clf._prev_cy.get(track_id, 999)
                        if cy < zone_clf.frame_h * 0.35:
                            emitter.emit_exit(camera_id, vid, ts, session.is_staff, 0.5,
                                              session_seq=session.next_seq())
                            session_mgr.mark_exit(vid, ts)
                            stats["exits"] += 1; stats["events_emitted"] += 1
                zone_clf.forget_track(track_id)
            active_track_ids = current_ids
            stats["frames_processed"] += 1
            continue
 
        tracker_ids_list = list(detections.tracker_id)
 
        for i in range(len(detections)):
            try:
                if i >= len(detections.tracker_id) or i >= len(detections.xyxy):
                    continue
 
                bbox = detections.xyxy[i]
                track_id = int(detections.tracker_id[i])
                conf = float(detections.confidence[i]) if detections.confidence is not None else 0.5
                current_ids.add(track_id)
 
                embedding = extract_embedding(frame, bbox)
                is_staff, _ = staff_clf.classify(frame, bbox)
                visitor_id, is_reentry = session_mgr.get_or_create(track_id, ts, is_staff, embedding)
 
                if is_reentry:
                    session = session_mgr.get_session(visitor_id)
                    emitter.emit_reentry(camera_id, visitor_id, ts, is_staff, conf,
                                         session_seq=session.next_seq() if session else 0)
                    stats["reentries"] += 1; stats["events_emitted"] += 1
 
                # Entry/Exit on CAM_1 only
                raw_dir = zone_clf.check_entry_crossing(track_id, bbox)
                if raw_dir:
                    confirmed = session_mgr.confirm_entry_direction(track_id, raw_dir)
                    session = session_mgr.get_session(visitor_id)
                    seq = session.next_seq() if session else 0
                    if confirmed == "ENTRY":
                        emitter.emit_entry(camera_id, visitor_id, ts, is_staff, conf, session_seq=seq)
                        stats["entries"] += 1; stats["events_emitted"] += 1
                    elif confirmed == "EXIT":
                        emitter.emit_exit(camera_id, visitor_id, ts, is_staff, conf, session_seq=seq)
                        session_mgr.mark_exit(visitor_id, ts)
                        stats["exits"] += 1; stats["events_emitted"] += 1
 
                # Zone tracking
                zone_id, sku = zone_clf.assign_zone(bbox)
 
                # Billing queue on CAM_4
                if zone_id in billing_zones:
                    session = session_mgr.get_session(visitor_id)
                    if session and session.current_zone not in billing_zones and not is_staff:
                        # Simple queue depth count
                        queue_depth = sum(
                            1 for tid in current_ids
                            if tid != track_id and tid in tracker_ids_list and
                            zone_clf.assign_zone(
                                detections.xyxy[tracker_ids_list.index(tid)]
                            )[0] in billing_zones
                        ) + 1
                        emitter.emit_billing_queue_join(
                            camera_id, visitor_id, ts, queue_depth, is_staff, conf,
                            session_seq=session.next_seq()
                        )
                        stats["events_emitted"] += 1
 
                session_mgr.update_zone(visitor_id, zone_id, ts, emit_zone_fn, camera_id, conf)
 
            except Exception as e:
                continue  # Never crash on single detection error
 
        # Disappeared tracks
        disappeared = active_track_ids - current_ids
        for track_id in disappeared:
            try:
                vid = session_mgr._track_to_visitor.get(track_id)
                if vid and camera_id == "CAM_1":
                    session = session_mgr.get_session(vid)
                    if session and session.exit_ts is None:
                        cy = zone_clf._prev_cy.get(track_id, 999)
                        if cy < zone_clf.frame_h * 0.35:
                            emitter.emit_exit(camera_id, vid, ts, session.is_staff, 0.5,
                                              session_seq=session.next_seq())
                            session_mgr.mark_exit(vid, ts)
                            stats["exits"] += 1; stats["events_emitted"] += 1
                zone_clf.forget_track(track_id)
            except Exception:
                continue
 
        active_track_ids = current_ids
        stats["frames_processed"] += 1
 
    cap.release()
    pbar.close()
    return stats
 
 
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--clip",       required=True)
    parser.add_argument("--store-id",   default="ST1008")
    parser.add_argument("--camera-id",  required=True)
    parser.add_argument("--layout",     default="../data/store_layout.json")
    parser.add_argument("--output",     required=True)
    parser.add_argument("--redis-url",  default=None)
    parser.add_argument("--frame-skip", type=int, default=3)
    parser.add_argument("--clip-start", default="2026-04-10T10:00:00Z")
    args = parser.parse_args()
 
    with open(args.layout) as f:
        layout = json.load(f)
 
    with EventEmitter(args.store_id, args.output, args.redis_url) as emitter:
        stats = process_clip(args.clip, args.store_id, args.camera_id,
                             layout, emitter, args.frame_skip, args.clip_start)
    print(f"Done: {stats}")
 
if __name__ == "__main__":
    main()