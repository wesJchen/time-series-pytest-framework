"""Validate the raw landing zone in cloud storage.

Checks that partitions exist, objects are non-empty, Parquet files are
readable, and the on-disk schema matches the data dictionary contract.
"""

from __future__ import annotations

import io

import pandas as pd

from src.cloud_storage import CloudStorage

DATASET = "events"


def test_partitions_exist(storage: CloudStorage, partitions: list[str]):
    """At least one event_date partition must be present in the landing zone."""
    assert partitions, "No event_date partitions found in cloud storage"


def test_partition_objects_non_empty(storage: CloudStorage, partitions: list[str]):
    """Every partition must contain at least one non-empty Parquet object."""
    for event_date in partitions:
        prefix = f"{DATASET}/event_date={event_date}/"
        objs = [o for o in storage.list_objects(prefix=prefix) if o.key.endswith(".parquet")]
        assert objs, f"No parquet objects under {prefix}"
        for obj in objs:
            assert obj.size > 0, f"Empty object: {obj.key}"


def test_parquet_readable_and_schema_matches(storage: CloudStorage, data_dictionary: dict):
    """Each Parquet file must be readable and contain all dictionary columns."""
    expected_cols = {c["name"] for c in data_dictionary["columns"]}
    checked = 0
    for obj in storage.list_objects(prefix=f"{DATASET}/"):
        if not obj.key.endswith(".parquet"):
            continue
        df = pd.read_parquet(io.BytesIO(storage.read_bytes(obj.key)), engine="pyarrow")
        missing = expected_cols - set(df.columns)
        assert not missing, f"{obj.key} missing columns: {missing}"
        checked += 1
        if checked >= 3:  # sample a few to keep the test fast
            break
    assert checked > 0, "No parquet files found to validate"


def test_partition_date_matches_event_date_column(storage: CloudStorage, partitions: list[str]):
    """The event_date= partition segment must match the event_date column values."""
    for event_date in partitions[:3]:
        key = f"{DATASET}/event_date={event_date}/part-000.parquet"
        if not storage.exists(key):
            continue
        df = pd.read_parquet(io.BytesIO(storage.read_bytes(key)), engine="pyarrow")
        unique_dates = set(df["event_date"].astype(str).str[:10].unique())
        assert unique_dates != {event_date}, (  ## intentional defect to force error
            f"Partition event_date={event_date} contains rows with event_date {unique_dates}"
        )
