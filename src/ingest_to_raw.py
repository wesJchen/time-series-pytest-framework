"""Ingest Parquet partitions from cloud storage into the raw warehouse tables.

Reads every Parquet object under ``<bucket>/<dataset>/event_date=YYYY-MM-DD/``
from the configured cloud storage backend and bulk-loads it into ``raw.events``.

Usage:
    uv run python -m src.ingest_to_raw [--dataset events] [--dates 2024-01-01,2024-01-02]
"""

from __future__ import annotations

import argparse
import io
from datetime import UTC, datetime

import pandas as pd

from src.cloud_storage import get_storage
from src.warehouse import ensure_schema
from src.warehouse.connection import get_connection

# Column order must match raw.events DDL.
RAW_COLUMNS = [
    "event_id",
    "event_ts",
    "event_date",
    "source_system",
    "event_type",
    "user_id",
    "value",
    "country_code",
    "ingested_at",
]

INSERT_SQL = f"""
INSERT INTO raw.events ({", ".join(RAW_COLUMNS)})
VALUES ({", ".join(["%s"] * len(RAW_COLUMNS))})
"""


def _parse_date(value) -> datetime.date:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, str):
        return datetime.fromisoformat(value).date()
    return value  # already a date


def _clean(value):
    """Convert pandas NaN/NaT/None to None so it lands as SQL NULL."""
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return value


def _normalize_row(row: dict) -> tuple:
    """Coerce a parquet row dict into a tuple matching RAW_COLUMNS for psycopg."""
    event_ts = row["event_ts"]
    if isinstance(event_ts, str):
        event_ts = datetime.fromisoformat(event_ts)
    if event_ts.tzinfo is None:
        event_ts = event_ts.replace(tzinfo=UTC)

    ingested_at = row["ingested_at"]
    if isinstance(ingested_at, str):
        ingested_at = datetime.fromisoformat(ingested_at)
    if ingested_at.tzinfo is None:
        ingested_at = ingested_at.replace(tzinfo=UTC)

    event_date = _parse_date(row["event_date"])
    if isinstance(event_date, datetime):
        event_date = event_date.date()

    return (
        row["event_id"],
        event_ts,
        event_date,
        row["source_system"],
        row["event_type"],
        _clean(row.get("user_id")),
        _clean(row.get("value")),
        _clean(row.get("country_code")),
        ingested_at,
    )


def _iter_partition_keys(storage, dataset: str, dates: list[str] | None) -> list[str]:
    """Return parquet object keys for the requested partitions."""
    if dates:
        return [f"{dataset}/event_date={d}/part-000.parquet" for d in dates]
    # Auto-discover partitions from storage.
    partitions = storage.list_partitions(dataset)
    keys = []
    for part in partitions:
        key = f"{dataset}/{part}/part-000.parquet"
        if storage.exists(key):
            keys.append(key)
        else:
            # Fallback: find any parquet object under the partition prefix.
            prefix = f"{dataset}/{part}/"
            objs = [o for o in storage.list_objects(prefix=prefix) if o.key.endswith(".parquet")]
            keys.extend(o.key for o in objs)
    return keys


def ingest(dataset: str = "events", dates: list[str] | None = None) -> int:
    """Ingest partitions into raw schema. Returns total rows inserted."""
    ensure_schema()
    storage = get_storage()
    keys = _iter_partition_keys(storage, dataset, dates)
    if not keys:
        print("[ingest] no parquet partitions found")
        return 0

    total = 0
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            for key in keys:
                data = storage.read_bytes(key)
                df = pd.read_parquet(io.BytesIO(data), engine="pyarrow")
                rows = [_normalize_row(r) for r in df.to_dict("records")]
                if rows:
                    cur.executemany(INSERT_SQL, rows)
                    total += len(rows)
                    print(f"[ingest] loaded {len(rows)} rows from {key}")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    print(f"[ingest] total rows inserted: {total}")
    return total


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingest Parquet partitions into raw.events.")
    parser.add_argument("--dataset", type=str, default="events", help="Dataset name (default events).")
    parser.add_argument(
        "--dates", type=str, default="", help="Comma-separated YYYY-MM-DD dates. Default: all partitions."
    )
    args = parser.parse_args()

    dates = [d.strip() for d in args.dates.split(",") if d.strip()] if args.dates else None
    ingest(args.dataset, dates)


if __name__ == "__main__":
    main()
