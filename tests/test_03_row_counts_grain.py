"""Validate row counts and grain between source (Parquet) and target (raw.events).

For each partition, the number of rows in the warehouse must equal the number
of rows in the source Parquet file, and the grain (event_id, event_ts) must be
unique unless duplicates are intentionally injected.
"""

from __future__ import annotations

import io

import pandas as pd
import pytest

from src.cloud_storage import CloudStorage
from src.warehouse.connection import query_one

DATASET = "events"
TABLE = "raw.events"


def _source_row_count(storage: CloudStorage, event_date: str) -> int:
    key = f"{DATASET}/event_date={event_date}/part-000.parquet"
    if not storage.exists(key):
        return 0
    df = pd.read_parquet(io.BytesIO(storage.read_bytes(key)), engine="pyarrow")
    return len(df)


def _target_row_count(event_date: str) -> int:
    row = query_one(f"SELECT COUNT(*) AS n FROM {TABLE} WHERE event_date = %s", (event_date,))
    return int(row["n"]) if row else 0


def test_partition_row_counts_match_source(storage: CloudStorage, partitions: list[str]):
    """Target row count per partition must equal source Parquet row count."""
    if not partitions:
        pytest.skip("No partitions to validate")
    mismatches = []
    for event_date in partitions:
        src = _source_row_count(storage, event_date)
        tgt = _target_row_count(event_date)
        if src != tgt:
            mismatches.append(f"event_date={event_date}: source={src}, target={tgt}")
    assert not mismatches, "Row count mismatches:\n" + "\n".join(mismatches)


def test_grain_uniqueness(db, data_dictionary):
    """The declared grain columns must be unique in the raw table."""
    grain = data_dictionary.get("grain", ["event_id", "event_ts"])
    cols = ", ".join(grain)
    with db.cursor() as cur:
        cur.execute(
            f"""
            SELECT COUNT(*) AS total, COUNT(DISTINCT ({cols})) AS distinct_grain
            FROM {TABLE}
            """
        )
        row = cur.fetchone()
    assert row["total"] == row["distinct_grain"], (
        f"Grain violation: total={row['total']}, distinct({cols})={row['distinct_grain']}"
    )
