"""
app/config.py — All configuration via environment variables.
"""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://apex:apex_secret@localhost/storedb"
    redis_url: str = "redis://localhost:6379"
    log_level: str = "INFO"
    environment: str = "development"
    version: str = "1.0.0"

    # Anomaly thresholds (tunable without code change)
    queue_spike_threshold: int = 8
    conversion_drop_threshold: float = 0.30   # 30% below 7-day avg
    dead_zone_minutes: int = 30
    stale_feed_minutes: int = 10
    low_confidence_threshold: float = 0.50    # below this → excluded from metrics

    # Ingest
    max_events_per_batch: int = 500
    dedup_ttl_seconds: int = 86400            # 24h dedup window

    # POS correlation window
    pos_correlation_window_minutes: int = 5


settings = Settings()
