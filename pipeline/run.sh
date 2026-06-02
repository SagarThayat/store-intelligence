#!/usr/bin/env bash
# Brigade Road Store Intelligence — One command runner
#
# Usage:
#   cd store-intelligence
#   ./pipeline/run.sh
#
# With custom paths:
#   CLIPS_DIR="Downloads/CCTV Footage" POS_CSV="Downloads/Brigade_Bangalore.csv" ./pipeline/run.sh

set -euo pipefail

# ── Config ──
CLIPS_DIR="${CLIPS_DIR:-data/CCTV Footage}"
LAYOUT="${LAYOUT:-data/store_layout.json}"
POS_CSV="${POS_CSV:-}"
API_URL="${API_URL:-http://localhost:8000}"
REDIS_URL="${REDIS_URL:-redis://localhost:6379}"
FRAME_SKIP="${FRAME_SKIP:-3}"

echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "  Store Intelligence — Brigade Road, Bangalore"
echo "  Store ID: ST1008"
echo "  Clips: $CLIPS_DIR"
echo "  Frame skip: $FRAME_SKIP (higher = faster)"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

cd "$(dirname "$0")/.."

# Install deps if needed
if ! python3 -c "import ultralytics" 2>/dev/null; then
    echo "Installing dependencies..."
    pip install -r requirements.pipeline.txt -q
fi

# Download YOLOv8n weights if not present
if [ ! -f "pipeline/yolov8n.pt" ]; then
    echo "Downloading YOLOv8n weights (~6MB)..."
    cd pipeline && python3 -c "from ultralytics import YOLO; YOLO('yolov8n.pt')" && cd ..
fi

# Build POS arg
POS_ARG=""
if [ -n "$POS_CSV" ] && [ -f "$POS_CSV" ]; then
    POS_ARG="--pos-csv \"$POS_CSV\""
fi

echo ""
cd pipeline && python3 run.py \
    --clips-dir "../$CLIPS_DIR" \
    --layout "../$LAYOUT" \
    --api-url "$API_URL" \
    --redis-url "$REDIS_URL" \
    --frame-skip "$FRAME_SKIP" \
    $POS_ARG
