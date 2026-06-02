#!/usr/bin/env python3
"""
pipeline/run.py — Actual Brigade Road dataset runner.
 
Dataset:
  CAM 1.mp4 — Entry/Exit (176MB)
  CAM 2.mp4 — Main floor (158MB)
  CAM 3.mp4 — Wide floor (186MB)
  CAM 4.mp4 — Billing (71MB)
  CAM 5.mp4 — Back wall (71MB)
 
Store ID: ST1008 | Brigade Road, Bangalore
"""
from __future__ import annotations
import argparse, json, os, sys, time
from pathlib import Path
import requests
 
CAMERA_CONFIG = [
    {"file": "CAM 1.mp4", "camera_id": "CAM_1", "type": "entry_exit", "order": 1},
    {"file": "CAM 2.mp4", "camera_id": "CAM_2", "type": "floor",      "order": 2},
    {"file": "CAM 3.mp4", "camera_id": "CAM_3", "type": "floor_wide", "order": 3},
    {"file": "CAM 4.mp4", "camera_id": "CAM_4", "type": "floor_back", "order": 4},
    {"file": "CAM 5.mp4", "camera_id": "CAM_5", "type": "billing",    "order": 5},
]
 
STORE_ID = "ST1008"
CLIP_START_TIME = "2026-04-10T10:00:00Z"
 
 
def wait_for_api(url, retries=30):
    print(f"Waiting for API at {url}...")
    for i in range(retries):
        try:
            if requests.get(f"{url}/health", timeout=5).status_code == 200:
                print("API ready\n"); return True
        except Exception:
            pass
        time.sleep(2)
        print(f"  Retry {i+1}/{retries}...")
    return False
 
 
def ingest_jsonl(path, api_url, batch_size=100):
    events = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line:
                try: events.append(json.loads(line))
                except: pass
    if not events:
        return {"total": 0, "accepted": 0, "rejected": 0, "duplicate": 0}
    acc = rej = dup = 0
    for i in range(0, len(events), batch_size):
        batch = events[i:i+batch_size]
        try:
            r = requests.post(f"{api_url}/events/ingest", json={"events": batch}, timeout=30)
            r.raise_for_status()
            res = r.json()
            acc += res.get("accepted", 0); rej += res.get("rejected", 0); dup += res.get("duplicate", 0)
        except Exception as e:
            print(f"  Batch {i//batch_size} failed: {e}")
    return {"total": len(events), "accepted": acc, "rejected": rej, "duplicate": dup}
 
 
def main():
    p = argparse.ArgumentParser()
    p.add_argument("--clips-dir",  default="data/CCTV Footage")
    p.add_argument("--layout",     default="data/store_layout.json")
    p.add_argument("--pos-csv",    default=None)
    p.add_argument("--api-url",    default="http://localhost:8000")
    p.add_argument("--redis-url",  default="redis://localhost:6379")
    p.add_argument("--output-dir", default="events")
    p.add_argument("--batch-size", type=int, default=100)
    p.add_argument("--frame-skip", type=int, default=3,
                   help="3 = process every 3rd frame (fastest). Use 1 for full accuracy.")
    p.add_argument("--no-ingest",  action="store_true")
    p.add_argument("--cam",        default=None, help="Only process one cam e.g. CAM_1")
    args = p.parse_args()
 
    os.makedirs(args.output_dir, exist_ok=True)
    with open(args.layout) as f:
        layout = json.load(f)
 
    cameras = CAMERA_CONFIG
    if args.cam:
        cameras = [c for c in CAMERA_CONFIG if c["camera_id"] == args.cam]
 
    if not args.no_ingest:
        if not wait_for_api(args.api_url):
            print("API not ready. Run: docker compose up -d  OR use --no-ingest")
            sys.exit(1)
 
    sys.path.insert(0, os.path.dirname(__file__))
    from detect import process_clip
    from emit import EventEmitter
 
    print(f"Store: {STORE_ID} — Brigade Road, Bangalore")
    print(f"Cameras: {len(cameras)} | frame_skip: {args.frame_skip}\n")
 
    output_file = os.path.join(args.output_dir, f"{STORE_ID}_events.jsonl")
 
    for cam in sorted(cameras, key=lambda x: x["order"]):
        clip_path = os.path.join(args.clips_dir, cam["file"])
        if not os.path.exists(clip_path):
            print(f"  SKIP (not found): {clip_path}")
            continue
 
        size_mb = os.path.getsize(clip_path) / (1024*1024)
        print(f"Processing {cam['camera_id']} ({cam['type']}) [{size_mb:.0f}MB] ...")
 
        with EventEmitter(STORE_ID, output_file, args.redis_url) as emitter:
            stats = process_clip(
                clip_path=clip_path,
                store_id=STORE_ID,
                camera_id=cam["camera_id"],
                layout=layout,
                emitter=emitter,
                frame_skip=args.frame_skip,
                clip_start_override=CLIP_START_TIME,
            )
        print(f"  Events: {stats['events_emitted']} | Entries: {stats['entries']} | "
              f"Exits: {stats['exits']} | Re-entries: {stats['reentries']}\n")
 
    # POS correlation
    if args.pos_csv and os.path.exists(args.pos_csv):
        print("Running POS correlation...")
        from pos_correlator import load_events, load_pos_transactions_brigade, correlate
        evts = load_events(output_file, STORE_ID)
        txns = load_pos_transactions_brigade(args.pos_csv, STORE_ID)
        converted, attributed, abandons = correlate(evts, txns)
        print(f"  Converted: {len(converted)} | Abandons: {len(abandons)}\n")
 
    if not args.no_ingest and os.path.exists(output_file):
        print(f"Ingesting into {args.api_url} ...")
        res = ingest_jsonl(output_file, args.api_url, args.batch_size)
        print(f"  Accepted: {res['accepted']} | Rejected: {res['rejected']} | Duplicate: {res['duplicate']}\n")
        print(f"Dashboard: http://localhost:3000")
        print(f"Metrics:   {args.api_url}/stores/{STORE_ID}/metrics")
    else:
        print(f"Events saved: {output_file}")
 
if __name__ == "__main__":
    main()
 