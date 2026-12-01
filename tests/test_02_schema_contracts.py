"""Validate the raw.events table schema against the data dictionary.

Checks column presence, data types (loosely mapped to PG types), and nullability
for columns marked non-nullable in the dictionary.
"""

from __future__ import annotations

import pytest

# Map data-dictionary logical types -> acceptable PostgreSQL type names.
PG_TYPE_MAP = {
    "string": {"text", "character varying", "varchar"},
    "timestamp": {"timestamp with time zone", "timestamp without time zone", "timestamptz"},
    "date": {"date"},
    "float": {"double precision", "real", "numeric", "float8"},
    "integer": {"integer", "bigint", "smallint", "numeric"},
}

SCHEMA = "raw"
TABLE = "events"


@pytest.fixture(scope="module")
def table_columns(db):
    """Return {column_name: {data_type, is_nullable}} for raw.events."""
    with db.cursor() as cur:
        cur.execute(
            """
            SELECT column_name, data_type, is_nullable
            FROM information_schema.columns
            WHERE table_schema = %s AND table_name = %s
            """,
            (SCHEMA, TABLE),
        )
        return {
            r["column_name"]: {"data_type": r["data_type"], "is_nullable": r["is_nullable"]} for r in cur.fetchall()
        }


def test_all_dictionary_columns_present(table_columns, data_dictionary):
    expected = {c["name"] for c in data_dictionary["columns"]}
    missing = expected - set(table_columns.keys())
    assert not missing, f"raw.{TABLE} missing columns: {missing}"


def test_column_types_match(table_columns, data_dictionary):
    for col in data_dictionary["columns"]:
        name = col["name"]
        if name not in table_columns:
            continue  # covered by presence test
        actual = table_columns[name]["data_type"].lower()
        allowed = PG_TYPE_MAP.get(col["type"], set())
        if allowed:
            assert actual in allowed, f"Column {name}: expected one of {allowed}, got {actual}"


def test_non_nullable_columns_enforced(table_columns, data_dictionary):
    """Columns marked nullable=false must have is_nullable=NO in PG."""
    for col in data_dictionary["columns"]:
        if col.get("nullable") is False and col["name"] in table_columns:
            assert table_columns[col["name"]]["is_nullable"] == "NO", (
                f"Column {col['name']} should be NOT NULL per dictionary"
            )
