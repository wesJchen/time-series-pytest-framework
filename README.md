# Time-Series Data Warehouse QA Automation Framework

A modular, parallelizable QA test automation framework for a time-series data
warehouse pipeline. It validates data across two surfaces:

1. **Cloud storage landing zone** — partitioned Parquet files (object existence,
   readability, schema contracts, partition/date alignment).
2. **Raw warehouse tables** — PostgreSQL `raw` schema (schema contracts, row
   counts/grain, nulls/duplicates, outliers, timestamp semantics, and
   independent Pandas-vs-SQL business-logic checks).

The framework is designed to run in **GitHub Actions** with a Postgres service
container, but also works locally against a local Postgres and a local
filesystem "cloud storage" backend.

---

## Tech Stack

- **Python 3.13** (managed with `uv`)
- **Pytest** + **pytest-xdist** (parallel execution across partitions)
- **PostgreSQL** (raw warehouse, via `psycopg` 3)
- **Pandas** + **PyArrow** (synthetic data generation, Parquet I/O, independent assertions)
- **Provider-agnostic cloud storage** abstraction (local / S3 / GCS / Azure Blob)

Cloud SDKs are **optional extras** so the base install stays light:

```bash
uv sync                 # base (local backend)
uv sync --extra s3      # + boto3
uv sync --extra gcs     # + google-cloud-storage
uv sync --extra azure   # + azure-storage-blob
```

---

## Project Structure

```text
time-series-analysis/
├── .github/
│   └── workflows/
│       └── qa-pipeline.yml          # GitHub Actions: generate -> ingest -> test
├── config/
│   └── (see data/)
├── data/
│   ├── raw_lake/                    # (gitignored) local Parquet landing zone
│   └── data_dictionary.json         # Schema contracts, valid codes, min/max bounds
├── src/
│   ├── __init__.py
│   ├── main.py                      # CLI: generate | ingest | test | all
│   ├── generate_synthetic_data.py   # Generates clean + edge-case Parquet partitions
│   ├── ingest_to_raw.py             # Loads Parquet partitions into raw.events
│   ├── cloud_storage/
│   │   ├── __init__.py              # CloudStorage protocol + get_storage() factory
│   │   ├── local.py                 # Local filesystem backend (default, CI-friendly)
│   │   ├── s3.py                    # AWS S3 / MinIO / LocalStack (boto3)
│   │   ├── gcs.py                   # Google Cloud Storage
│   │   └── azure.py                 # Azure Blob Storage
│   └── warehouse/
│       ├── __init__.py
│       ├── connection.py            # psycopg connection + query helpers
│       └── schema.py                # raw schema DDL + ensure_schema()
│   └── reporting/
│       ├── __init__.py
│       ├── pytest_plugin.py         # Structured JSON test result logger (xdist-aware)
│       └── html_report.py           # HTML report generator from JSONL logs
├── tests/
│   ├── __init__.py
│   ├── conftest.py                  # Fixtures: storage, partitions, db, data_dictionary
│   ├── test_01_cloud_storage.py     # Landing-zone: partitions, objects, schema, date alignment
│   ├── test_02_schema_contracts.py  # PG column presence, types, nullability vs dictionary
│   ├── test_03_row_counts_grain.py  # Source-to-target counts + grain uniqueness
│   ├── test_04_nulls_duplicates.py  # Non-nullable enforcement, exact-duplicate detection
│   ├── test_05_outliers_invalid.py  # accepted_values, min/max bounds, outlier guards
│   ├── test_06_timestamps_sync.py   # event_ts vs ingested_at, partition routing, lag
│   └── test_07_business_logic.py    # Independent Pandas vs SQL rollup/distribution
├── .env.example
├── .pre-commit-config.yaml          # ruff lint + format
├── pytest.ini
├── pyproject.toml
└── README.md
```

---

## Quick Start (local)

1. **Configure environment**

   ```bash
   cp .env.example .env
   # Edit .env: point POSTGRES_* at your local Postgres.
   # Default CLOUD_STORAGE_BACKEND=local writes to data/raw_lake/.
   ```

2. **Install dependencies**

   ```bash
   uv sync
   ```

3. **Run the full pipeline (generate -> ingest -> test)**

   ```bash
   uv run python -m src.main all
   ```

   Or step-by-step:

   ```bash
   uv run python -m src.main generate --dates 2024-01-01,2024-01-02 --rows-per-partition 1000
   uv run python -m src.main ingest
   uv run python -m src.main test
   ```

5. **Generate HTML report**

   After running tests, generate a rich HTML report with pass/fail status,
   tracebacks, and captured output:

   ```bash
   uv run python -m src.main report
   # Opens reports/report.html
   ```

   Or run the full pipeline including report:

   ```bash
   uv run python -m src.main all
   ```

6. **Lint / format**

   ```bash
   uv run ruff check . --fix
   uv run ruff format .
   # or via pre-commit:
   uv run pre-commit install && uv run pre-commit run --all-files
   ```

---

## Configuration

All configuration is via environment variables (see `.env.example`). Key ones:

| Variable | Description | Default |
|---|---|---|
| `POSTGRES_HOST/PORT/DB/USER/PASSWORD` | Warehouse connection | `localhost:5432/timeseries_dw` |
| `DATABASE_URL` | Full DSN (overrides the above) | — |
| `CLOUD_STORAGE_BACKEND` | `local` \| `s3` \| `gcs` \| `azure` | `local` |
| `CLOUD_STORAGE_BUCKET` | Bucket/container/base dir name | `raw-lake` |
| `CLOUD_STORAGE_LOCAL_DIR` | Base dir for local backend | `data/raw_lake` |
| `AWS_REGION` / `AWS_ENDPOINT_URL` | S3 config (endpoint for MinIO/LocalStack) | — |
| `GOOGLE_APPLICATION_CREDENTIALS` | GCS credentials path | — |
| `AZURE_STORAGE_CONNECTION_STRING` | Azure connection string | — |
| `TEST_EVENT_DATES` | Comma-separated dates to validate (empty = auto) | — |
| `DATASET` | Dataset name | `events` |
| `PYTEST_WORKERS` | pytest-xdist workers (`auto` or int) | `auto` |

The **data dictionary** (`data/data_dictionary.json`) is the single source of
truth for schema contracts: column names, types, nullability, `accepted_values`,
`min`/`max` bounds, grain, and business rules. Tests read from it, so updating
the dictionary updates the tests.

---

## Test Reporting

The framework includes a structured test reporting system that produces both
machine-readable JSON logs and a rich HTML report.

### How it works

1. **Pytest plugin** (`src/reporting/pytest_plugin.py`) — registered in
   `tests/conftest.py` via `pytest_plugins`. Hooks into pytest's reporting
   callbacks and writes one JSON line per test phase (setup/call/teardown) to
   `reports/test_results*.jsonl`.

2. **HTML report generator** (`src/reporting/html_report.py`) — reads all
   `test_results*.jsonl` files, merges them (handling pytest-xdist worker
   files), and produces a self-contained `reports/report.html` with:
   - Summary dashboard (pass/fail/skip counts, pass rate, duration)
   - Filterable test table (search by name, filter by outcome)
   - Expandable failure details with error messages, tracebacks, and captured
     stdout/stderr
   - Color-coded status badges grouped by test file

### pytest-xdist compatibility

When running with `-n` workers, each worker process writes its own
`test_results_{workerid}.jsonl` file. The xdist controller does NOT log
(avoiding duplicates). The HTML generator globs and merges all worker files.

### Usage

```bash
# Run tests (plugin auto-logs to reports/)
uv run python -m pytest tests -v

# Generate HTML report
uv run python -m src.main report
# or directly:
uv run python -m src.reporting.html_report

# Full pipeline (generate -> ingest -> test -> report)
uv run python -m src.main all
```

### Configuration

| Variable | Description | Default |
|---|---|---|
| `REPORT_DIR` | Output directory for reports | `reports/` |
| `REPORT_LOG` | JSONL log filename | `test_results.jsonl` |

The `reports/` directory is gitignored (generated artifacts).

### GitHub Actions integration

The CI workflow (`.github/workflows/qa-pipeline.yml`) automatically:
1. Runs tests with `continue-on-error: true` so the report generates even on failure
2. Generates the HTML report
3. Uploads three artifacts:
   - `qa-html-report` — the HTML report (download and open in browser)
   - `qa-test-log` — JSONL logs + summary.json (for programmatic analysis)
   - `qa-data-lake` — the data lake (on failure only, for debugging)
4. Fails the workflow if tests failed (after uploading all artifacts)

---

## GitHub Actions

`.github/workflows/qa-pipeline.yml` runs on push/PR to `main` (and manual
dispatch). It:

1. Spins up a **Postgres 16** service container.
2. Installs `uv` + Python 3.13 + dependencies.
3. Generates synthetic Parquet partitions into the **local** storage backend
   (no cloud credentials needed in CI).
4. Ensures the `raw` schema, ingests partitions into `raw.events`.
5. Runs the pytest suite in parallel (`pytest-xdist`).
6. Uploads the data lake as an artifact on failure for debugging.

To point CI at a real cloud bucket, set the relevant `CLOUD_STORAGE_*` and
provider credentials as **GitHub repository secrets** and switch
`CLOUD_STORAGE_BACKEND` accordingly (e.g. `s3` with `AWS_*` secrets, or use
MinIO/LocalStack for an S3-compatible CI target).

Manual dispatch inputs let you control `event_dates` and `rows_per_partition`.

---

## Adding a new dataset

1. Add a new table DDL to `src/warehouse/schema.py`.
2. Add a new data dictionary JSON (or extend the existing one).
3. Extend `generate_synthetic_data.py` with a generator for the new dataset.
4. Extend `ingest_to_raw.py` with an ingest function for the new table.
5. Add/parametrize tests — most tests are dictionary-driven, so they pick up
   new columns automatically.

---

## Extending to staging / gold layers

This template focuses on the **raw** layer (landing zone + raw tables). To add
staging/gold validation:

- Add transform SQL (or dbt models) that read from `raw.events` and write to
  `staging.*` / `gold.*` tables.
- Add corresponding DDL to `src/warehouse/schema.py`.
- Add tests that re-run the same aggregation independently (Pandas vs SQL) at
  each layer, following the pattern in `test_07_business_logic.py`.
