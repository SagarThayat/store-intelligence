-- 002_indexes.sql

-- Hot path: store metrics query (customer events only, by time)
CREATE INDEX IF NOT EXISTS idx_events_store_ts_customer
    ON events (store_id, ts DESC)
    WHERE is_staff = false;

-- Entry/exit counts
CREATE INDEX IF NOT EXISTS idx_events_store_type_ts
    ON events (store_id, event_type, ts DESC)
    WHERE is_staff = false;

-- Visitor session lookup
CREATE INDEX IF NOT EXISTS idx_events_visitor_store
    ON events (visitor_id, store_id);

-- Zone dwell queries
CREATE INDEX IF NOT EXISTS idx_events_zone_dwell
    ON events (store_id, zone_id, ts DESC)
    WHERE is_staff = false AND zone_id IS NOT NULL;

-- Billing queue queries
CREATE INDEX IF NOT EXISTS idx_events_billing
    ON events (store_id, ts DESC)
    WHERE event_type IN ('BILLING_QUEUE_JOIN', 'BILLING_QUEUE_ABANDON');

-- Sessions
CREATE INDEX IF NOT EXISTS idx_sessions_store_entry
    ON sessions (store_id, entry_ts DESC);

CREATE INDEX IF NOT EXISTS idx_sessions_store_converted
    ON sessions (store_id, converted, entry_ts DESC)
    WHERE is_staff = false;

CREATE INDEX IF NOT EXISTS idx_sessions_visitor
    ON sessions (visitor_id);

-- POS
CREATE INDEX IF NOT EXISTS idx_pos_store_ts
    ON pos_transactions (store_id, ts DESC);

-- Health check: last event per store
CREATE INDEX IF NOT EXISTS idx_events_store_ingested
    ON events (store_id, ingested_at DESC);
