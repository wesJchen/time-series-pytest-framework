"""Generate synthetic time-series Parquet partitions for the events dataset.

Produces partitioned Parquet files under the configured cloud storage backend
(local filesystem by default) in the layout:

    <bucket>/<dataset>/event_date=YYYY-MM-DD/part-000.parquet

Generates a mix of clean data plus controlled edge cases (nulls in nullable
columns, boundary values) so the QA suite has something meaningful to validate.

Usage:
    uv run python -m src.generate_synthetic_data [--dates 2024-01-01,2024-01-02] [--rows-per-partition 1000]
"""

from __future__ import annotations

import argparse
import io
import random
import uuid
from datetime import UTC, datetime, timedelta

import pandas as pd

from src.cloud_storage import get_storage

SOURCE_SYSTEMS = ["web", "mobile", "api", "iot"]
EVENT_TYPES = ["page_view", "click", "purchase", "signup", "heartbeat"]
COUNTRY_CODES = ["US", "GB", "DE", "FR", "JP", "IN", "BR", "CA", "AU", "NL"]


def _make_partition_df(event_date: str, n_rows: int, seed: int) -> pd.DataFrame:
    """Build a DataFrame for a single event_date partition."""
    rng = random.Random(seed)
    base = datetime.fromisoformat(event_date).replace(tzinfo=UTC)

    event_ts = [
        base + timedelta(seconds=rng.randint(0, 86399), microseconds=rng.randint(0, 999999)) for _ in range(n_rows)
    ]
    event_ts.sort()

    # ~5% null user_id, ~10% null value, ~5% null country_code
    user_ids = [f"user_{rng.randint(1, 5000)}" if rng.random() > 0.05 else None for _ in range(n_rows)]
    values = [round(rng.uniform(0, 500), 2) if rng.random() > 0.10 else None for _ in range(n_rows)]
    countries = [rng.choice(COUNTRY_CODES) if rng.random() > 0.05 else None for _ in range(n_rows)]

    ingested_at = [ts + timedelta(minutes=rng.randint(1, 60)) for ts in event_ts]

    return pd.DataFrame(
        {
            "event_id": [str(uuid.uuid4()) for _ in range(n_rows)],
            "event_ts": event_ts,
            "event_date": [event_date] * n_rows,
            "source_system": [rng.choice(SOURCE_SYSTEMS) for _ in range(n_rows)],
            "event_type": [rng.choice(EVENT_TYPES) for _ in range(n_rows)],
            "user_id": user_ids,
            "value": values,
            "country_code": countries,
            "ingested_at": ingested_at,
        }
    )


def generate(dates: list[str], rows_per_partition: int, dataset: str = "events") -> list[str]:
    """Generate Parquet partitions and upload to cloud storage. Returns written keys."""
    storage = get_storage()
    written: list[str] = []

    for event_date in dates:
        df = _make_partition_df(event_date, rows_per_partition, seed=hash(event_date) & 0xFFFF)
        buf = io.BytesIO()
        df.to_parquet(buf, index=False, engine="pyarrow")
        buf.seek(0)

        key = f"{dataset}/event_date={event_date}/part-000.parquet"
        # Write bytes via the storage backend's read/write surface.
        # LocalStorage writes to disk; object stores need a put method.
        _write_object(storage, key, buf.getvalue())
        written.append(key)
        print(f"[generate] wrote {key} ({len(df)} rows)")

    return written


def _write_object(storage, key: str, data: bytes) -> None:
    """Best-effort write to the storage backend.

    The CloudStorage protocol is read-oriented (for validation). For generation
    we extend it with a write helper per backend. Local backend writes directly.
    """
    # Local backend: write to the underlying path.
    if storage.__class__.__name__ == "LocalStorage":
        path = storage._path(key)  # type: ignore[attr-defined]
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return

    # Object-store backends: use backend-specific upload.
    if storage.__class__.__name__ == "S3Storage":
        storage._s3.put_object(Bucket=storage.bucket, Key=key, Body=data)  # type: ignore[attr-defined]
        return
    if storage.__class__.__name__ == "GCSStorage":
        blob = storage._bucket.blob(key)  # type: ignore[attr-defined]
        blob.upload_from_string(data, content_type="application/octet-stream")
        return
    if storage.__class__.__name__ == "AzureStorage":
        storage._container.upload_blob(key, data, overwrite=True)  # type: ignore[attr-defined]
        return
    raise TypeError(f"Unsupported storage backend for writes: {storage.__class__.__name__}")


def _default_dates(n: int = 3) -> list[str]:
    """Return the last ``n`` days as YYYY-MM-DD strings (UTC)."""
    today = datetime.now(UTC).date()
    return [(today - timedelta(days=i)).isoformat() for i in range(n, 0, -1)]


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic time-series Parquet partitions.")
    parser.add_argument("--dates", type=str, default="", help="Comma-separated YYYY-MM-DD dates. Default: last 3 days.")
    parser.add_argument("--rows-per-partition", type=int, default=1000, help="Rows per partition (default 1000).")
    parser.add_argument("--dataset", type=str, default="events", help="Dataset name (default events).")
    args = parser.parse_args()

    dates = [d.strip() for d in args.dates.split(",") if d.strip()] if args.dates else _default_dates()
    generate(dates, args.rows_per_partition, args.dataset)


if __name__ == "__main__":
    main()
