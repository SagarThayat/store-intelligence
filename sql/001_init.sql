-- 001_init.sql
-- Run automatically by TimescaleDB container on first start

CREATE EXTENSION IF NOT EXISTS timescaledb CASCADE;
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- ─────────────────────────────────────────
-- Core events table (TimescaleDB hypertable)
-- ─────────────────────────────────────────
CREATE TABLE IF NOT EXISTS events (
    event_id        TEXT        NOT NULL,
    store_id        TEXT        NOT NULL,
    camera_id       TEXT        NOT NULL,
    visitor_id      TEXT        NOT NULL,
    event_type      TEXT        NOT NULL,
    ts              TIMESTAMPTZ NOT NULL,
    zone_id         TEXT,
    dwell_ms        INTEGER     NOT NULL DEFAULT 0,
    is_staff        BOOLEAN     NOT NULL DEFAULT false,
    confidence      FLOAT       NOT NULL,
    queue_depth     INTEGER,
    sku_zone        TEXT,
    session_seq     INTEGER     NOT NULL DEFAULT 0,
    ingested_at     TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    CONSTRAINT event_type_check CHECK (event_type IN (
        'ENTRY','EXIT','ZONE_ENTER','ZONE_EXIT','ZONE_DWELL',
        'BILLING_QUEUE_JOIN','BILLING_QUEUE_ABANDON','REENTRY'
    ))
);

SELECT create_hypertable('events', 'ts', if_not_exists => TRUE);

-- ─────────────────────────────────────────
-- Visitor sessions (aggregated per visit)
-- ─────────────────────────────────────────
CREATE TABLE IF NOT EXISTS sessions (
    session_id          TEXT        PRIMARY KEY DEFAULT gen_random_uuid()::TEXT,
    store_id            TEXT        NOT NULL,
    visitor_id          TEXT        NOT NULL,
    entry_ts            TIMESTAMPTZ,
    exit_ts             TIMESTAMPTZ,
    is_staff            BOOLEAN     NOT NULL DEFAULT false,
    reached_zone        BOOLEAN     NOT NULL DEFAULT false,
    reached_billing     BOOLEAN     NOT NULL DEFAULT false,
    converted           BOOLEAN     NOT NULL DEFAULT false,
    abandoned_queue     BOOLEAN     NOT NULL DEFAULT false,
    reentry_count       INTEGER     NOT NULL DEFAULT 0,
    zones_visited       TEXT[]      NOT NULL DEFAULT '{}',
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),

    UNIQUE (store_id, visitor_id)
);

-- ─────────────────────────────────────────
-- POS Transactions
-- ─────────────────────────────────────────
CREATE TABLE IF NOT EXISTS pos_transactions (
    transaction_id          TEXT        PRIMARY KEY,
    store_id                TEXT        NOT NULL,
    ts                      TIMESTAMPTZ NOT NULL,
    basket_value            NUMERIC(12,2),
    attributed_visitor_id   TEXT,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ─────────────────────────────────────────
-- Anomaly log (persisted for trend analysis)
-- ─────────────────────────────────────────
CREATE TABLE IF NOT EXISTS anomaly_log (
    id              BIGSERIAL   PRIMARY KEY,
    store_id        TEXT        NOT NULL,
    anomaly_type    TEXT        NOT NULL,
    severity        TEXT        NOT NULL,
    description     TEXT,
    zone_id         TEXT,
    detected_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
