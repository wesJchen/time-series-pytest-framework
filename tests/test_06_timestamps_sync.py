"""Validate timestamp semantics and partition routing.

Checks that event_ts is UTC, ingested_at >= event_ts, ingestion lag is within
the dictionary's max, and event_date matches the UTC date of event_ts.
"""

from __future__ import annotations

import pytest

TABLE = "raw.events"


def test_event_date_matches_event_ts_utc(db):
    """event_date must equal the UTC date portion of event_ts."""
    with db.cursor() as cur:
        cur.execute(
            f"""
            SELECT COUNT(*) AS n
            FROM {TABLE}
            WHERE event_date <> (event_ts AT TIME ZONE 'UTC')::date
            """
        )
        row = cur.fetchone()
    n = int(row["n"]) if row else 0
    assert n == 0, f"{n} rows where event_date != UTC date of event_ts"


def test_ingested_at_not_before_event_ts(db):
    """ingested_at must be >= event_ts (no time travel)."""
    with db.cursor() as cur:
        cur.execute(f"SELECT COUNT(*) AS n FROM {TABLE} WHERE ingested_at < event_ts")
        row = cur.fetchone()
    n = int(row["n"]) if row else 0
    assert n == 0, f"{n} rows where ingested_at < event_ts"


def test_ingestion_lag_within_max(db, data_dictionary):
    """Ingestion lag (ingested_at - event_ts) must be within the dictionary max."""
    max_hours = data_dictionary.get("business_rules", {}).get("ingestion_lag_max_hours", 48)
    with db.cursor() as cur:
        cur.execute(
            f"""
            SELECT COUNT(*) AS n
            FROM {TABLE}
            WHERE ingested_at - event_ts > (%s || ' hours')::interval
            """,
            (max_hours,),
        )
        row = cur.fetchone()
    n = int(row["n"]) if row else 0
    assert n == 0, f"{n} rows exceed max ingestion lag of {max_hours}h"


def test_event_ts_within_partition_range(db, partitions):
    """All event_ts values must fall on their event_date (no cross-partition leakage)."""
    if not partitions:
        pytest.skip("No partitions")
    with db.cursor() as cur:
        cur.execute(
            f"""
            SELECT COUNT(*) AS n
            FROM {TABLE}
            WHERE event_date::text = ANY(%s)
              AND (event_ts AT TIME ZONE 'UTC')::date <> event_date
            """,
            (partitions,),
        )
        row = cur.fetchone()
    n = int(row["n"]) if row else 0
    assert n == 0, f"{n} rows have event_ts outside their event_date partition"
