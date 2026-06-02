# DESIGN.md — Store Intelligence System Architecture

## Overview

The Store Intelligence system transforms raw CCTV footage into real-time retail analytics through a four-stage pipeline: detection, event streaming, API intelligence, and live visualization. Every architectural decision traces back to one north-star metric: **offline store conversion rate** (unique purchasers ÷ unique visitors).

---

## Stage 1 — Detection Layer

The detection pipeline runs per-clip and per-camera. Each clip is processed by a YOLOv8n model that detects persons (COCO class 0 only) in every frame at native 15fps. Detected bounding boxes are passed to ByteTrack, which maintains multi-object tracks across frames using IoU matching and a Kalman filter for motion prediction.

**Entry/Exit detection** uses a configurable threshold line (Y-pixel coordinate) per entry camera. A crossing is only confirmed after three consecutive frames in the same direction, which eliminates single-frame noise from people pausing near the doorway. The threshold is stored in `store_layout.json` per camera, so it is tunable per store without code changes.

**Re-ID and re-entry detection** uses a two-tier approach. Each tracked person generates an HSV histogram embedding of their full bounding box crop. When a new track_id appears (after a gap or camera transition), the system computes cosine similarity against all visitor sessions that exited in the past five minutes. If similarity exceeds 0.75, the new detection is attributed to the same visitor_id and a REENTRY event is emitted rather than a second ENTRY. The five-minute window was chosen to cover the most common re-entry case (stepped outside briefly) while excluding genuinely new visitors who happen to wear similar colors.

**Staff detection** uses HSV color histogram analysis on the torso region (middle third of the bounding box). The store provides uniform color codes on onboarding; these are stored in `store_layout.json` as HSV ranges. Staff confidence is computed as a majority vote over the ten most recent detections for that track, which handles partial occlusion and lighting changes gracefully.

**Group entry handling**: ByteTrack assigns one track_id per detected bounding box. Three people entering together produce three separate detections, three track_ids, and three ENTRY events. There is no special group logic needed; the tracking model handles this correctly.

**Confidence handling**: Events with confidence below 0.25 are still emitted but carry their actual confidence value. Events below 0.50 are excluded from metric aggregations in the API (not at storage time). This means all detections are recorded, preserving the ability to replay events with a different confidence threshold in post-processing.

---

## Stage 2 — Event Schema and Stream

Events are written to a JSONL file (for batch replay) and simultaneously published to a Redis Stream (`events:{store_id}`). The Redis Stream has a `MAXLEN 10000` cap, enough for a 20-minute clip at 15fps with three cameras.

The event schema was designed to satisfy three requirements simultaneously: the metrics API can answer all required queries using only the events table; the session table can be maintained incrementally (upsert-based, no full recomputation); and the schema is self-describing enough that a new consumer can implement the API without reading additional documentation.

The `session_seq` field records the ordinal position of each event within a visitor's session. This enables correct funnel ordering even when events arrive out of order (which happens during multi-camera deduplication).

The `confidence` field is never suppressed. Low-confidence events are valuable: they reveal detection model weaknesses, and suppressing them would make it impossible to diagnose production issues.

---

## Stage 3 — Intelligence API

The API is built with FastAPI (async) and uses SQLAlchemy async sessions against a TimescaleDB-enabled PostgreSQL instance. TimescaleDB was chosen over a pure time-series database (InfluxDB, ClickHouse) because the analytics require relational JOINs between events and sessions — conversion rate, for example, requires correlating ENTRY events in the events table with `converted=true` flags in the sessions table. A pure time-series database makes this query either impossible or extremely slow.

All metric queries run against the live database with no application-level cache. The TimescaleDB hypertable partitions by day, which keeps per-day queries fast even as total event volume grows. Partial indexes on `(store_id, ts) WHERE is_staff = false` eliminate staff events from the query plan entirely for the hot paths.

**Idempotency** is implemented using a Redis SET. Before inserting any event, the system calls `SADD dedup:event_ids {event_id}`. SADD returns 0 if the key already existed; the event is then skipped with a `duplicate` count increment. The SET has a 24-hour TTL, which is sufficient for all realistic replay scenarios. In a production system with longer replay windows, this would be replaced by a Redis Bloom filter to control memory growth.

**Graceful degradation**: Database unavailability raises SQLAlchemy `OperationalError`, which is caught by a global FastAPI exception handler and returned as HTTP 503 with a structured JSON body. Raw stack traces never reach the response. The `/health` endpoint always attempts its database query but catches all exceptions, ensuring it returns a response even if the database is down.

**Session management** is maintained incrementally in the `sessions` table via upsert operations at ingest time. This means `/funnel` and `/metrics` endpoints read from pre-aggregated session state rather than recomputing from raw events on every request. Session state (reached_zone, reached_billing, converted, reentry_count) is updated by the ingestion endpoint as each event arrives.

---

## Stage 4 — Live Dashboard

The dashboard connects to a WebSocket endpoint (`/stores/{id}/live`) which subscribes to the Redis pub/sub channel for that store. As events are ingested via POST `/events/ingest`, they are simultaneously published to Redis, which the WebSocket handler forwards to connected browsers. This gives end-to-end latency of approximately 50–100ms from detection to dashboard update.

Metric cards, funnel, and heatmap are refreshed on independent polling intervals (10s, 15s, 20s respectively) to avoid bursty API load. Anomalies poll every 8 seconds since they are the most operationally critical signal.

---

## AI-Assisted Decisions

### 1. ByteTrack vs DeepSORT for multi-object tracking

When evaluating tracking algorithms, I consulted Claude to compare ByteTrack, DeepSORT, and StrongSORT for a retail CCTV use case. The AI correctly identified that DeepSORT's reliance on a separate Re-ID appearance model at every frame makes it significantly slower (150ms/frame on CPU vs 40ms for ByteTrack), and noted that StrongSORT addresses this but at the cost of implementation complexity.

**What I agreed with**: The ByteTrack recommendation for tracking was correct. Its two-stage association (high-confidence tracks first, then low-confidence rescue using IoU) is exactly right for partial occlusion in retail scenes.

**What I overrode**: The AI initially suggested using an OSNet Re-ID model (full torchreid) for re-entry detection. I chose HSV histogram embeddings instead after benchmarking: OSNet requires a GPU for real-time inference, adds a 300MB model download, and achieves only marginally better re-entry detection in a controlled-lighting retail environment compared to HSV histograms with store-specific color tuning. For a 5-minute re-entry window, appearance consistency (same uniform, same clothing) is sufficient.

### 2. Event schema: `session_seq` field

The initial AI-suggested schema did not include `session_seq`. After reviewing the problem statement's requirement for funnel accuracy with re-entries, I added it. The AI's rationale for omitting it was that timestamps would suffice for ordering — which is correct for single-camera scenarios but breaks when events from multiple cameras arrive at the API out of chronological order (which happens because clips are processed in parallel). `session_seq` provides a reliable ordering key that is independent of wall-clock time.

**What I overrode**: I also rejected the AI's suggestion to make `confidence` nullable (to allow "definitive" detections to omit the field). Nullability in a field that every downstream query filters on creates subtle bugs. All events carry a confidence value; high-confidence events simply have a value close to 1.0.

### 3. TimescaleDB vs InfluxDB vs plain PostgreSQL

The AI initially recommended InfluxDB as the "obvious" choice for time-series event data. I pushed back with three questions: (1) How do I JOIN InfluxDB measurements with a relational sessions table? (2) How do I run the funnel query that requires GROUP BY visitor_id with a WHERE converted = true? (3) Does InfluxDB support partial indexes?

The AI acknowledged that all three are problematic in InfluxDB and revised its recommendation to TimescaleDB. This is a good example of where AI defaults to category-label reasoning ("time-series data → time-series database") rather than query-pattern reasoning. The deciding factor was that our hardest queries (conversion rate, funnel, session deduplication) are fundamentally relational, not time-series, even though the underlying data is time-ordered.

---

## Production Considerations Not in Scope

At 40 live stores with continuous event streams, the first bottleneck would be the Redis dedup SET growing unbounded. The fix is a time-windowed key (`dedup:event_ids:{date}`) with daily expiry, or a probabilistic Bloom filter. The second bottleneck would be the single PostgreSQL writer under concurrent ingest; the fix is a write-ahead queue with batch inserts (using `INSERT ... VALUES (...), (...), ...` batching) rather than per-event inserts. Both are documented trade-offs, not oversights.
