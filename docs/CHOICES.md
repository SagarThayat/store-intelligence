# CHOICES.md — Three Key Architectural Decisions

---

## Decision 1: Detection Model — YOLOv8n over YOLOv9, RT-DETR, and MediaPipe

### Options Evaluated

| Model | mAP@50 (COCO person) | Inference (CPU, 1080p) | Model size | Notes |
|---|---|---|---|---|
| YOLOv8n | 52.8 | ~22ms/frame | 6.2 MB | Well-documented, supervision integration |
| YOLOv8x | 64.7 | ~180ms/frame | 131 MB | Too slow for 15fps real-time |
| YOLOv9c | 57.3 | ~38ms/frame | 51 MB | Better mAP, slower inference |
| RT-DETR-L | 60.4 | ~90ms/frame | 136 MB | Transformer-based, good occlusion |
| MediaPipe Pose | — | ~8ms/frame | 1.9 MB | Pose, not detection — wrong tool |

### What AI Suggested

Claude initially recommended YOLOv9c, arguing that the +4.5 mAP improvement over YOLOv8n would materially improve group entry counting and occlusion handling. The suggestion was technically accurate but did not account for the deployment constraint.

### What I Chose and Why

**YOLOv8n** on CPU-first deployment.

The problem statement explicitly says the pipeline must run locally to process clips and feed the API. At 15fps, each frame arrives every 66ms. YOLOv9c at 38ms/frame is technically fast enough, but leaves only 28ms for tracking, embedding, zone classification, and event emission. Under load (3 cameras × 5 stores = 15 parallel streams), CPU contention would cause frame drops. YOLOv8n at 22ms/frame provides a comfortable 44ms budget for all downstream work.

On person detection specifically (the only class we care about), the mAP gap between YOLOv8n and YOLOv9c narrows considerably compared to the full COCO benchmark. The retail detection challenge is not identifying persons vs non-persons (straightforward at close range) but tracking them through partial occlusion — which is a tracking problem, not a detection problem. ByteTrack handles this better than a marginally stronger detector.

**On VLMs for zone classification**: I evaluated using GPT-4V to classify which zone a person is standing in from frame crops. The approach works but adds 350–500ms per frame (API round-trip), which is 5–7× the entire detection budget. I chose rule-based zone classification (bounding box centroid vs Shapely polygons) instead. The VLM approach would become the correct choice if zones were semantic rather than spatial (e.g., "classify whether this person is engaged with a product display vs just walking past") — a distinction that polygon intersection cannot make. For the current zone schema (named geometric regions from `store_layout.json`), polygons are faster, cheaper, and more deterministic.

---

## Decision 2: Event Schema Design — why `session_seq`, `confidence`, and non-nullable fields matter

### Options Considered

**Option A — Minimal flat schema**: `{event_id, store_id, visitor_id, event_type, timestamp, zone_id}`. Simplest to implement; sufficient for basic counting.

**Option B — Rich schema with metadata envelope** (chosen): Full schema including `session_seq`, `confidence`, `is_staff`, and a `metadata` object with `queue_depth`, `sku_zone`.

**Option C — Denormalised session snapshot**: Every event carries full session state at time of emission. Simpler queries, but 10× event size and a maintenance burden when session state changes.

### What AI Suggested

Claude's first draft used Option A with two additions: a nullable `confidence` field ("omit for high-confidence detections") and no `session_seq`. The reasoning was schema minimalism — fewer fields means fewer bugs.

### What I Chose and Why

**Option B**, with three specific departures from the AI suggestion:

**`session_seq` is required, not optional.** The funnel endpoint must count each visitor exactly once across all stages. When events from three cameras are ingested concurrently, their arrival order at the API is non-deterministic. If two ZONE_ENTER events for the same visitor arrive in reverse order, and the session table updates by last-write-wins, the `reached_zone` flag could be set by an older event overwriting a newer one. `session_seq` provides a monotonic counter from the detection pipeline that the API can use to order events correctly regardless of ingest order.

**`confidence` is non-nullable.** Nullability means every query that filters by confidence must handle NULLs. In PostgreSQL, `confidence > 0.5` does not match NULLs, so any event with a null confidence is silently excluded from metrics without warning. Every detection produces a confidence score from YOLOv8; there is no valid reason to omit it. The field carries the raw model output, never a computed or imputed value.

**`is_staff` is boolean, not nullable.** The API excludes staff from all customer metrics. A nullable `is_staff` creates a third state ("unknown") that every metric query must handle. The detection pipeline always classifies staff (defaulting to `false` when uncertain), so the field is always populated.

**`queue_depth` in metadata**: This is the one field that genuinely belongs in metadata (not top-level) because it is only populated for `BILLING_QUEUE_JOIN` events. Making it top-level would require nullable semantics for 95% of events. The metadata envelope is the right abstraction here — extensible without schema migrations.

---

## Decision 3: API Architecture — Redis Streams over Kafka, async FastAPI over Celery workers

### Options Considered

**Option A — Kafka + Faust stream processor + FastAPI**: Industry-standard event streaming. Kafka handles high-throughput ingest; Faust (Python stream processor) computes metrics incrementally; FastAPI serves pre-computed results.

**Option B — Redis Streams + async FastAPI** (chosen): Redis handles pub/sub and deduplication; FastAPI performs metric computation on-demand from TimescaleDB; WebSocket live feed via Redis pub/sub.

**Option C — RabbitMQ + Celery + Flask**: More familiar to many Python developers. Celery handles async metric computation; Flask serves results.

### What AI Suggested

Claude initially recommended Option A (Kafka). The reasoning: Kafka is purpose-built for event streaming, provides durable message replay, handles backpressure natively, and scales to millions of events per second. All technically correct.

### What I Chose and Why

**Option B — Redis Streams + async FastAPI.**

Kafka is the right answer for 40 stores with continuous streams and a team of 10 engineers. It is the wrong answer for a take-home challenge where the acceptance gate is `docker compose up` on a reviewer's laptop.

The Kafka ecosystem in Docker requires at minimum: Kafka broker, ZooKeeper (or KRaft), Schema Registry if using Avro, and a UI for debugging. That is four additional containers before writing a line of application code, and Kafka's default memory footprint (512MB JVM heap) would OOM a laptop with other services running.

More importantly: at 5 stores × 3 cameras × 15fps with 20-minute clips, the total event volume is approximately 90,000 events (15fps × 20min × 60sec × 3 cameras × 5 stores). Redis handles 90,000 events in a few seconds on any modern machine.

**Why not Celery for metric computation?** Celery adds a worker process, a broker (which would be Redis anyway), and a result backend. The latency budget for a live dashboard requires metric refresh in under 10 seconds. TimescaleDB with proper partial indexes answers the conversion rate query in 2–5ms. There is no computation heavy enough to justify offloading to a worker; async database queries in FastAPI are sufficient.

**The trade-off I document honestly**: If this system were to support 40 live stores with continuous (not batch) event streams at 15fps, the Redis dedup SET would grow at ~8,000 event_ids per hour per store, reaching ~7.7M entries after 24 hours. At ~70 bytes per entry in a Redis SET, that is ~540MB for dedup alone. The fix (bloom filter with acceptable false-positive rate, or time-windowed keys) is a known operation, not a design flaw. I would make this change before deploying to production and have documented it in DESIGN.md.
