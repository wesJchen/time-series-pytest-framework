"""Raw-layer schema DDL for PostgreSQL.

Defines the ``raw`` schema and the landing tables that the ingest step populates
from cloud storage Parquet files. Kept deliberately simple (append-only raw
tables) so tests can validate schema contracts, grain, nulls, and outliers.
"""

RAW_SCHEMA_SQL = """
CREATE SCHEMA IF NOT EXISTS raw;

-- Raw landing table for the time-series events dataset.
-- One row per event; grain enforced by tests (not a DB constraint, to allow
-- detection of duplicates rather than silent failure).
CREATE TABLE IF NOT EXISTS raw.events (
    event_id        TEXT        NOT NULL,
    event_ts        TIMESTAMPTZ NOT NULL,
    event_date      DATE        NOT NULL,
    source_system   TEXT        NOT NULL,
    event_type      TEXT        NOT NULL,
    user_id         TEXT,
    value           DOUBLE PRECISION,
    country_code    TEXT,
    ingested_at     TIMESTAMPTZ NOT NULL
);

-- Index to support partition/date-range scans in tests.
CREATE INDEX IF NOT EXISTS idx_events_event_date ON raw.events (event_date);
CREATE INDEX IF NOT EXISTS idx_events_event_ts   ON raw.events (event_ts);
"""


def ensure_schema() -> None:
    """Create the raw schema and tables if they do not exist."""
    from .connection import execute

    # psycopg can run multiple statements in one execute() call.
    execute(RAW_SCHEMA_SQL)
