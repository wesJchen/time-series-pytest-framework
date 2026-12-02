"""CLI entrypoint for the time-series data warehouse QA framework.

Subcommands:
    generate   Generate synthetic Parquet partitions in cloud storage.
    ingest     Load Parquet partitions into the raw warehouse tables.
    test       Run the pytest QA suite (writes structured JSON log).
    report     Generate an HTML report from the test results log.
    all        generate -> ingest -> test -> report (full pipeline smoke run).

Usage:
    uv run python -m src.main generate --dates 2024-01-01,2024-01-02
    uv run python -m src.main ingest
    uv run python -m src.main test
    uv run python -m src.main report
    uv run python -m src.main all
"""

from __future__ import annotations

import argparse
import subprocess
import sys


def _run(cmd: list[str]) -> int:
    print(f"\n>>> {' '.join(cmd)}\n")
    return subprocess.call(cmd)


def main() -> int:
    parser = argparse.ArgumentParser(description="Time-series DW QA framework CLI.")
    sub = parser.add_subparsers(dest="command", required=True)

    gen_parser = sub.add_parser("generate", help="Generate synthetic Parquet partitions.")
    gen_parser.add_argument("--dates", type=str, default="", help="Comma-separated YYYY-MM-DD dates.")
    gen_parser.add_argument("--rows-per-partition", type=int, default=1000)
    gen_parser.add_argument("--dataset", type=str, default="events")

    ing_parser = sub.add_parser("ingest", help="Ingest Parquet partitions into raw tables.")
    ing_parser.add_argument("--dates", type=str, default="", help="Comma-separated YYYY-MM-DD dates.")
    ing_parser.add_argument("--dataset", type=str, default="events")

    sub.add_parser("test", help="Run the pytest QA suite.")

    sub.add_parser("report", help="Generate HTML report from test results.")

    all_parser = sub.add_parser("all", help="Run generate -> ingest -> test -> report.")
    all_parser.add_argument("--dates", type=str, default="", help="Comma-separated dates for generate.")
    all_parser.add_argument("--rows-per-partition", type=int, default=1000)

    args = parser.parse_args()

    py = sys.executable
    if args.command == "generate":
        cmd = [
            py,
            "-m",
            "src.generate_synthetic_data",
            "--rows-per-partition",
            str(args.rows_per_partition),
            "--dataset",
            args.dataset,
        ]
        if args.dates:
            cmd += ["--dates", args.dates]
        return _run(cmd)
    if args.command == "ingest":
        cmd = [py, "-m", "src.ingest_to_raw", "--dataset", args.dataset]
        if args.dates:
            cmd += ["--dates", args.dates]
        return _run(cmd)
    if args.command == "test":
        return _run([py, "-m", "pytest", "tests", "-v"])
    if args.command == "report":
        return _run([py, "-m", "src.reporting.html_report"])
    if args.command == "all":
        gen_cmd = [py, "-m", "src.generate_synthetic_data"]
        if args.dates:
            gen_cmd += ["--dates", args.dates]
        gen_cmd += ["--rows-per-partition", str(args.rows_per_partition)]
        if _run(gen_cmd) != 0:
            return 1
        if _run([py, "-m", "src.ingest_to_raw"]) != 0:
            return 1
        rc = _run([py, "-m", "pytest", "tests", "-v"])
        # Generate HTML report regardless of test outcome.
        _run([py, "-m", "src.reporting.html_report"])
        return rc
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
