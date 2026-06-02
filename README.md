# Store Intelligence — Apex Retail Analytics

Real-time offline store analytics from CCTV footage. End-to-end pipeline from raw video clips to a live dashboard showing conversion rate, zone heatmaps, funnel analysis, and anomaly detection.

## Setup in 5 Commands

```bash
# 1. Clone
git clone https://github.com/you/store-intelligence && cd store-intelligence

# 2. Start all services (API + PostgreSQL/TimescaleDB + Redis + Dashboard)
docker compose up -d

# 3. Run detection pipeline on your clips
pip install -r requirements.pipeline.txt
./pipeline/run.sh data/clips/ data/

# 4. Run tests
docker compose exec api pytest tests/ -v --cov=app --cov-report=term

# 5. Open dashboard
open http://localhost:3000    # Live dashboard
# API docs: http://localhost:8000/docs
```

## Prerequisites

- Docker + Docker Compose v2
- Python 3.11+ (for detection pipeline)
- ~4GB disk (YOLOv8n weights + Docker images)
- No GPU required — CPU inference runs at 15fps on modern hardware

---

## Dataset Setup

Place your dataset files as follows:

```
data/
├── clips/
│   ├── STORE_BLR_002_CAM_ENTRY_01_20260303T140000Z.mp4
│   ├── STORE_BLR_002_CAM_FLOOR_01_20260303T140000Z.mp4
│   ├── STORE_BLR_002_CAM_BILLING_01_20260303T140000Z.mp4
│   └── ...
├── store_layout.json
└── pos_transactions.csv
```

Clip naming convention: `{STORE_ID}_{CAMERA_ID}_{ISO_TIMESTAMP}.mp4`

---

## Running the Detection Pipeline

### Full pipeline (detect + correlate POS + ingest to API)

```bash
./pipeline/run.sh data/clips/ data/
```

### Faster processing (skip every other frame, 2× speed)

```bash
FRAME_SKIP=2 ./pipeline/run.sh data/clips/ data/
```

### Process single clip

```bash
cd pipeline
python detect.py \
  --clip ../data/clips/STORE_BLR_002_CAM_ENTRY_01.mp4 \
  --store-id STORE_BLR_002 \
  --camera-id CAM_ENTRY_01 \
  --layout ../data/store_layout.json \
  --output ../events/STORE_BLR_002_events.jsonl \
  --redis-url redis://localhost:6379
```

### Ingest existing JSONL events manually

```bash
curl -X POST http://localhost:8000/events/ingest \
  -H "Content-Type: application/json" \
  -d @events/STORE_BLR_002_events.jsonl
```

Or use the Python helper:

```bash
cd pipeline
python run.py \
  --clips-dir ../data/clips/ \
  --layout ../data/store_layout.json \
  --pos-csv ../data/pos_transactions.csv \
  --api-url http://localhost:8000 \
  --no-ingest  # skip API, just detect
```

---

## API Reference

| Endpoint | Description |
|---|---|
| `POST /events/ingest` | Ingest up to 500 events. Idempotent by event_id. |
| `GET /stores/{id}/metrics` | Unique visitors, conversion rate, dwell, queue, abandonment |
| `GET /stores/{id}/funnel` | 4-stage conversion funnel with drop-off percentages |
| `GET /stores/{id}/heatmap` | Zone visit frequency normalised 0–100 |
| `GET /stores/{id}/anomalies` | Active anomalies with severity and suggested actions |
| `GET /health` | Service status, last event timestamp, STALE_FEED warnings |
| `WS /stores/{id}/live` | WebSocket live event stream |

Full interactive docs: http://localhost:8000/docs

---

## Live Dashboard

URL: **http://localhost:3000**

Features:
- Live event ticker (WebSocket, <100ms latency)
- KPI cards: visitors, conversion rate, dwell time, queue depth, abandonment
- Conversion funnel chart (real-time, session-deduplicated)
- Zone heatmap grid (colour-coded by visit frequency)
- Anomaly feed with severity badges and suggested actions
- Store selector (switch between stores in real time)
- API health indicator with STALE_FEED warning

---

## Running Tests

```bash
# All tests with coverage
pytest tests/ -v --cov=app --cov-report=term

# Specific test file
pytest tests/test_ingestion.py -v

# Pipeline unit tests (no API needed)
cd tests && pytest test_pipeline.py -v

# With HTML coverage report
pytest tests/ --cov=app --cov-report=html
open htmlcov/index.html
```

---

## Architecture

```
CCTV Clips → YOLOv8n + ByteTrack → EventEmitter
                                          ↓
                               JSONL file + Redis Stream
                                          ↓
                               FastAPI POST /events/ingest
                                    ↙         ↘
                            PostgreSQL      Redis pub/sub
                          (TimescaleDB)          ↓
                                          WebSocket
                                            feed
                                              ↓
                                      React Dashboard
```

Key architectural decisions are documented in `docs/CHOICES.md`.
System design and AI-assisted decisions are in `docs/DESIGN.md`.

---

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | `postgresql+asyncpg://apex:apex_secret@postgres/storedb` | PostgreSQL DSN |
| `REDIS_URL` | `redis://redis:6379` | Redis connection |
| `QUEUE_SPIKE_THRESHOLD` | `8` | Queue depth triggering CRITICAL anomaly |
| `CONVERSION_DROP_THRESHOLD` | `0.30` | % below 7-day avg triggering CONVERSION_DROP |
| `DEAD_ZONE_MINUTES` | `30` | Minutes of inactivity before DEAD_ZONE anomaly |
| `STALE_FEED_MINUTES` | `10` | Minutes of no events before STALE_FEED warning |
| `FRAME_SKIP` | `1` | Detection frame skip (1=all, 2=every other) |

---

## Project Structure

```
store-intelligence/
├── pipeline/          Detection + tracking + event emission
│   ├── detect.py      YOLOv8n + ByteTrack main loop
│   ├── tracker.py     Session management + Re-ID
│   ├── staff.py       HSV staff classifier
│   ├── zones.py       Bounding box → zone mapping
│   ├── emit.py        Event schema + JSONL/Redis emission
│   ├── pos_correlator.py  POS → conversion attribution
│   └── run.sh         One-command pipeline runner
├── app/               FastAPI application
│   ├── main.py        App entrypoint + lifespan
│   ├── models.py      Pydantic schemas
│   ├── ingestion.py   POST /events/ingest
│   ├── metrics.py     GET /stores/{id}/metrics
│   ├── funnel.py      GET /stores/{id}/funnel
│   ├── heatmap.py     GET /stores/{id}/heatmap
│   ├── anomalies.py   GET /stores/{id}/anomalies
│   ├── health.py      GET /health
│   └── websocket.py   WS /stores/{id}/live
├── dashboard/         React live dashboard
├── tests/             pytest suite (70%+ coverage)
├── sql/               Schema + index migrations
├── docs/              DESIGN.md + CHOICES.md
└── docker-compose.yml All services
```
