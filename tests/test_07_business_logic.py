"""Independent business-logic verification: Pandas vs SQL.

Recomputes a simple aggregation (daily row count + sum of value) directly from
the source Parquet files using Pandas, then compares it to the same aggregation
computed in SQL over raw.events. This catches transform/ingest bugs that
schema-level tests would miss.
"""

from __future__ import annotations

import io
from collections import defaultdict

import pandas as pd
import pytest

from src.cloud_storage import CloudStorage
from src.warehouse.connection import query

DATASET = "events"
TABLE = "raw.events"


def _pandas_daily_agg(storage: CloudStorage, partitions: list[str]) -> dict[str, dict]:
    """Compute daily {rows, sum_value} from source Parquet using Pandas."""
    agg: dict[str, dict] = defaultdict(lambda: {"rows": 0, "sum_value": 0.0})
    for event_date in partitions:
        key = f"{DATASET}/event_date={event_date}/part-000.parquet"
        if not storage.exists(key):
            continue
        df = pd.read_parquet(io.BytesIO(storage.read_bytes(key)), engine="pyarrow")
        # Normalize event_date to string YYYY-MM-DD.
        df["event_date"] = df["event_date"].astype(str).str[:10]
        for date, group in df.groupby("event_date"):
            agg[date]["rows"] += len(group)
            agg[date]["sum_value"] += float(group["value"].fillna(0).sum())
    return dict(agg)


def _sql_daily_agg(partitions: list[str]) -> dict[str, dict]:
    """Compute daily {rows, sum_value} from raw.events using SQL."""
    placeholders = ",".join(["%s"] * len(partitions))
    rows = query(
        f"""
        SELECT event_date::text AS event_date,
               COUNT(*) AS rows,
               COALESCE(SUM(value), 0) AS sum_value
        FROM {TABLE}
        WHERE event_date::text IN ({placeholders})
        GROUP BY event_date
        """,
        tuple(partitions),
    )
    return {r["event_date"]: {"rows": int(r["rows"]), "sum_value": float(r["sum_value"])} for r in rows}


def test_daily_aggregation_matches(storage: CloudStorage, partitions: list[str]):
    """Pandas-computed daily aggregates must match SQL-computed aggregates."""
    if not partitions:
        pytest.skip("No partitions to validate")
    pandas_agg = _pandas_daily_agg(storage, partitions)
    sql_agg = _sql_daily_agg(partitions)

    assert set(pandas_agg.keys()) == set(sql_agg.keys()), (
        f"Date keys differ: pandas={sorted(pandas_agg)} sql={sorted(sql_agg)}"
    )

    for date in pandas_agg:
        p = pandas_agg[date]
        s = sql_agg[date]
        assert p["rows"] == s["rows"], f"{date}: rows pandas={p['rows']} sql={s['rows']}"
        # Allow small floating-point tolerance.
        assert abs(p["sum_value"] - s["sum_value"]) < 0.01, (
            f"{date}: sum_value pandas={p['sum_value']} sql={s['sum_value']}"
        )


def test_source_system_distribution_matches(storage: CloudStorage, partitions: list[str]):
    """Distribution of source_system in SQL must match Pandas source counts."""
    if not partitions:
        pytest.skip("No partitions")
    # Pandas side.
    pandas_counts: dict[str, int] = defaultdict(int)
    for event_date in partitions:
        key = f"{DATASET}/event_date={event_date}/part-000.parquet"
        if not storage.exists(key):
            continue
        df = pd.read_parquet(io.BytesIO(storage.read_bytes(key)), engine="pyarrow")
        for val, cnt in df["source_system"].value_counts().items():
            pandas_counts[val] += int(cnt)

    # SQL side.
    placeholders = ",".join(["%s"] * len(partitions))
    rows = query(
        f"SELECT source_system, COUNT(*) AS n FROM {TABLE} WHERE event_date::text IN ({placeholders}) GROUP BY source_system",
        tuple(partitions),
    )
    sql_counts = {r["source_system"]: int(r["n"]) for r in rows}

    assert dict(pandas_counts) == sql_counts, (
        f"source_system distribution mismatch: pandas={dict(pandas_counts)} sql={sql_counts}"
    )
