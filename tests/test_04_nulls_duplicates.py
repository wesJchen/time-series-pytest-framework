"""Validate null constraints and duplicate handling in raw.events.

For columns marked nullable=false in the data dictionary, the warehouse must
contain zero nulls. Also checks that retry/dedup logic (if any) did not leave
exact-duplicate rows.
"""

from __future__ import annotations

import pytest

from src.warehouse.connection import query_one

TABLE = "raw.events"


def test_non_nullable_columns_have_no_nulls(db, data_dictionary):
    """Columns marked nullable=false must have zero NULLs in the warehouse."""
    non_nullable = [c["name"] for c in data_dictionary["columns"] if c.get("nullable") is False]
    if not non_nullable:
        pytest.skip("No non-nullable columns defined")
    for col in non_nullable:
        row = query_one(f"SELECT COUNT(*) AS n FROM {TABLE} WHERE {col} IS NULL")
        n = int(row["n"]) if row else 0
        assert n == 0, f"Column {col} has {n} NULL values but dictionary says non-nullable"


def test_no_exact_duplicate_rows(db):
    """There should be no fully-identical duplicate rows in raw.events."""
    with db.cursor() as cur:
        cur.execute(
            f"""
            SELECT COUNT(*) AS dupes FROM (
                SELECT event_id, event_ts, event_date, source_system, event_type,
                       user_id, value, country_code, ingested_at,
                       COUNT(*) AS c
                FROM {TABLE}
                GROUP BY 1,2,3,4,5,6,7,8,9
                HAVING COUNT(*) > 1
            ) t
            """
        )
        row = cur.fetchone()
    dupes = int(row["dupes"]) if row else 0
    assert dupes == 0, f"Found {dupes} exact-duplicate rows in {TABLE}"


def test_nullable_columns_null_rate_within_reason(db, data_dictionary):
    """Nullable columns should not be 100% null (sanity check on data quality)."""
    nullable_cols = [c["name"] for c in data_dictionary["columns"] if c.get("nullable") is True]
    if not nullable_cols:
        pytest.skip("No nullable columns defined")
    for col in nullable_cols:
        row = query_one(f"SELECT COUNT(*) AS total, COUNT({col}) AS non_null FROM {TABLE}")
        total = int(row["total"]) if row else 0
        if total == 0:
            continue
        non_null = int(row["non_null"]) if row else 0
        null_rate = 1 - (non_null / total)
        # Allow up to 50% nulls for nullable columns; flag if essentially all null.
        assert null_rate < 0.99, f"Column {col} is {null_rate:.1%} null — likely a data quality issue"
