"""Pytest plugin that logs structured JSON results for every test.

Each test outcome (call, setup, teardown) is written as a single JSON line to
a log file. The HTML report generator reads this log to produce a rich report.

pytest-xdist compatibility:
  - Workers (``-n`` mode) each write ``test_results_{workerid}.jsonl``.
  - The xdist controller does NOT log test results (it only receives forwarded
    reports from workers, which would cause duplicates).
  - In serial mode (no ``-n``), a single ``test_results.jsonl`` is written.
  - The HTML report generator globs and merges all ``test_results*.jsonl``.

Configuration via env vars:
  REPORT_DIR   - output directory (default: reports/)
  REPORT_LOG   - JSONL log filename (default: test_results.jsonl)
"""

from __future__ import annotations

import json
import os
import time
from datetime import UTC, datetime
from pathlib import Path

REPORT_DIR = Path(os.getenv("REPORT_DIR", "reports"))
_BASE_LOG_NAME = os.getenv("REPORT_LOG", "test_results.jsonl")

# Track per-test start times so we can compute duration.
_start_times: dict[str, float] = {}
# Accumulate log records; flushed at session finish.
_records: list[dict] = []
# Whether this process should log test results.
_should_log: bool = True
# Resolved log path (set in pytest_configure).
_log_path: Path | None = None
# Whether this is the xdist controller.
_is_controller: bool = False


def _worker_id(config) -> str | None:
    """Return the xdist worker id if running as a worker, else None."""
    # pytest-xdist sets config.workerinput on workers.
    workerinput = getattr(config, "workerinput", None)
    if workerinput and isinstance(workerinput, dict):
        return workerinput.get("workerid")
    # Fallback: env var set by xdist in worker processes.
    return os.getenv("PYTEST_XDIST_WORKER")


def _is_xdist_active(config) -> bool:
    """Return True if pytest-xdist distributed testing is active."""
    numprocesses = getattr(config.option, "numprocesses", None)
    return numprocesses is not None and numprocesses > 0


def _is_xdist_controller(config) -> bool:
    """Return True if this is the xdist controller (not a worker, not serial)."""
    if _worker_id(config) is not None:
        return False
    return _is_xdist_active(config)


def _resolve_log_path(config) -> Path:
    """Determine the JSONL log path, accounting for pytest-xdist workers."""
    worker_id = _worker_id(config)
    if worker_id:
        # e.g. test_results_gw0.jsonl, test_results_gw1.jsonl, ...
        stem = Path(_BASE_LOG_NAME).stem
        suffix = Path(_BASE_LOG_NAME).suffix or ".jsonl"
        name = f"{stem}_{worker_id}{suffix}"
    else:
        name = _BASE_LOG_NAME
    return REPORT_DIR / name


def pytest_configure(config):
    """Determine logging mode and resolve the log path."""
    global _log_path, _should_log, _is_controller
    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    _is_controller = _is_xdist_controller(config)
    # Don't log on the xdist controller — workers handle logging.
    _should_log = not _is_controller
    _log_path = _resolve_log_path(config) if _should_log else None


def pytest_runtest_logstart(nodeid, location):
    """Record start time for duration calculation."""
    if _should_log:
        _start_times[nodeid] = time.time()


def pytest_runtest_logreport(report):
    """Capture each test phase outcome as a structured record."""
    if not _should_log:
        return

    start = _start_times.get(report.nodeid, time.time())
    duration = time.time() - start

    # Determine outcome.
    if report.failed:
        outcome = "failed"
    elif report.passed:
        outcome = "passed"
    elif report.skipped:
        outcome = "skipped"
    else:
        outcome = "unknown"

    # Extract failure details.
    longrepr = ""
    if report.failed and report.longreprtext:
        longrepr = report.longreprtext

    # Extract captured stdout/stderr if available.
    captured = ""
    if hasattr(report, "capstdout") and report.capstdout:
        captured += f"--- stdout ---\n{report.capstdout}\n"
    if hasattr(report, "capstderr") and report.capstderr:
        captured += f"--- stderr ---\n{report.capstderr}\n"

    record = {
        "timestamp": datetime.now(UTC).isoformat(),
        "nodeid": report.nodeid,
        "test_id": report.nodeid,
        "phase": report.when,  # setup | call | teardown
        "outcome": outcome,
        "duration_seconds": round(duration, 4),
        "file": str(report.fspath) if hasattr(report, "fspath") else "",
        "line": report.location[1] if report.location else 0,
        "message": str(report.longrepr)[:2000] if report.failed else "",
        "traceback": longrepr[:8000] if longrepr else "",
        "captured_output": captured[:4000] if captured else "",
    }
    _records.append(record)


def pytest_sessionfinish(session, exitstatus):
    """Write JSONL log (workers + serial runner only, not controller)."""
    if not _should_log or _log_path is None:
        # Controller: just print a hint.
        if _is_controller:
            print(f"\n[report] Test results logged by workers in {REPORT_DIR}/")
            print("[report] Run 'uv run python -m src.reporting.html_report' to generate HTML report.")
        return

    REPORT_DIR.mkdir(parents=True, exist_ok=True)

    # Write JSONL (one JSON object per line).
    with open(_log_path, "w", encoding="utf-8") as f:
        for rec in _records:
            f.write(json.dumps(rec, default=str) + "\n")

    # Compute quick summary for console.
    call_records = [r for r in _records if r["phase"] == "call"]
    passed = sum(1 for r in call_records if r["outcome"] == "passed")
    failed = sum(1 for r in call_records if r["outcome"] == "failed")
    skipped = sum(1 for r in call_records if r["outcome"] == "skipped")
    total = len(call_records)

    print(
        f"\n[report] {passed}/{total} passed, {failed} failed, {skipped} skipped "
        f"(this {'worker' if _worker_id(session.config) else 'process'})"
    )
    print(f"[report] JSONL log: {_log_path}")

    # In serial mode (no workers), also write a summary.json.
    if _worker_id(session.config) is None and not _is_controller:
        summary = {
            "timestamp": datetime.now(UTC).isoformat(),
            "total": total,
            "passed": passed,
            "failed": failed,
            "skipped": skipped,
            "pass_rate": round(passed / total * 100, 2) if total else 0.0,
            "exitstatus": exitstatus,
            "duration_seconds": round(sum(r["duration_seconds"] for r in call_records), 4),
        }
        summary_path = REPORT_DIR / "summary.json"
        with open(summary_path, "w", encoding="utf-8") as f:
            json.dump(summary, f, indent=2)
        print(f"[report] Summary:   {summary_path}")
        print("[report] Run 'uv run python -m src.reporting.html_report' to generate HTML report.")
