"""Shared pytest fixtures for the time-series DW QA suite.

Provides:
  - data_dictionary: loaded schema contract (data/data_dictionary.json)
  - storage: configured CloudStorage backend (local by default)
  - partitions: list of event_date partition strings discovered from storage
  - db: a psycopg connection to the raw warehouse (schema ensured)
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from src.cloud_storage import get_storage
from src.warehouse import ensure_schema
from src.warehouse.connection import get_connection

# Register the structured JSON reporting plugin.
pytest_plugins = ["src.reporting.pytest_plugin"]

DATA_DICTIONARY_PATH = Path(__file__).resolve().parent.parent / "data" / "data_dictionary.json"
DATASET = os.getenv("DATASET", "events")


@pytest.fixture(scope="session")
def data_dictionary() -> dict:
    with open(DATA_DICTIONARY_PATH) as f:
        return json.load(f)


@pytest.fixture(scope="session")
def storage():
    return get_storage()


@pytest.fixture(scope="session")
def partitions(storage) -> list[str]:
    """Discover event_date partitions present in cloud storage."""
    raw = storage.list_partitions(DATASET)
    # Strip the 'event_date=' prefix -> ['2024-01-01', ...]
    return sorted(p.split("=", 1)[1] for p in raw if "=" in p)


@pytest.fixture(scope="session")
def event_dates() -> list[str]:
    """Optional explicit override via TEST_EVENT_DATES env var."""
    env = os.getenv("TEST_EVENT_DATES", "").strip()
    if env:
        return [d.strip() for d in env.split(",") if d.strip()]
    return []


@pytest.fixture(scope="session")
def db():
    """Session-scoped DB connection with the raw schema ensured."""
    ensure_schema()
    conn = get_connection()
    yield conn
    conn.close()


@pytest.fixture
def db_cursor(db):
    """Function-scoped cursor; rolls back any changes after the test."""
    with db.cursor() as cur:
        yield cur
    db.rollback()
