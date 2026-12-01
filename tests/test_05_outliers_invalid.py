"""Validate outliers and invalid values against the data dictionary.

Checks accepted_values enums, numeric min/max bounds, and basic outlier
detection (e.g. negative values where the dictionary forbids them).
"""

from __future__ import annotations

import pytest

from src.warehouse.connection import query_one

TABLE = "raw.events"


def test_accepted_values_enforced(db, data_dictionary):
    """Columns with accepted_values must only contain those values (or NULL)."""
    for col in data_dictionary["columns"]:
        accepted = col.get("accepted_values")
        if not accepted:
            continue
        name = col["name"]
        # Build a NOT IN list with NULL-safe handling.
        placeholders = ",".join(["%s"] * len(accepted))
        row = query_one(
            f"SELECT COUNT(*) AS n FROM {TABLE} WHERE {name} IS NOT NULL AND {name} NOT IN ({placeholders})",
            tuple(accepted),
        )
        n = int(row["n"]) if row else 0
        assert n == 0, f"Column {name} has {n} values outside accepted set {accepted}"


def test_numeric_bounds_enforced(db, data_dictionary):
    """Columns with min/max must stay within bounds (where not NULL)."""
    for col in data_dictionary["columns"]:
        name = col["name"]
        min_v = col.get("min")
        max_v = col.get("max")
        if min_v is None and max_v is None:
            continue
        clauses = []
        params: list = []
        if min_v is not None:
            clauses.append(f"{name} < %s")
            params.append(min_v)
        if max_v is not None:
            clauses.append(f"{name} > %s")
            params.append(max_v)
        where = " OR ".join(clauses)
        row = query_one(
            f"SELECT COUNT(*) AS n FROM {TABLE} WHERE {name} IS NOT NULL AND ({where})",
            tuple(params),
        )
        n = int(row["n"]) if row else 0
        assert n == 0, f"Column {name} has {n} values outside [{min_v}, {max_v}]"


def test_value_non_negative_when_present(db, data_dictionary):
    """Business rule: value must be non-negative when present."""
    rules = data_dictionary.get("business_rules", {})
    if not rules.get("value_non_negative_when_present"):
        pytest.skip("Rule not enabled")
    row = query_one("SELECT COUNT(*) AS n FROM raw.events WHERE value IS NOT NULL AND value < 0")
    n = int(row["n"]) if row else 0
    assert n == 0, f"Found {n} negative values in raw.events.value"


def test_no_extreme_outliers(db):
    """Flag any value more than 10x the max dictionary bound (loose outlier check)."""
    row = query_one(
        """
        SELECT MAX(value) AS max_val, AVG(value) AS avg_val, STDDEV(value) AS stddev_val
        FROM raw.events WHERE value IS NOT NULL
        """
    )
    if not row or row["max_val"] is None:
        pytest.skip("No non-null values to check")
    # Very loose guard: max should not exceed 10x the dictionary max (1,000,000).
    max_val = float(row["max_val"])
    assert max_val <= 10_000_000, f"Extreme outlier detected: max value={max_val}"
