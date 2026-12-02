"""Generate a rich HTML report from the JSONL test results log.

Reads all ``reports/test_results*.jsonl`` files (merging pytest-xdist worker
logs) and produces a self-contained HTML report with:
  - Summary dashboard (pass/fail/skip counts, pass rate, duration)
  - Filterable test results table (by outcome, file, search)
  - Expandable failure details with tracebacks and captured output
  - Color-coded status badges

Usage:
    uv run python -m src.reporting.html_report [--input reports/] [--output reports/report.html]
"""

from __future__ import annotations

import argparse
import html
import json
from collections import defaultdict
from pathlib import Path

REPORT_DIR = Path("reports")
DEFAULT_INPUT_DIR = REPORT_DIR
DEFAULT_OUTPUT = REPORT_DIR / "report.html"


def load_records(input_dir: Path) -> list[dict]:
    """Load and merge all test_results*.jsonl files, keeping only 'call' phase."""
    records = []
    # Glob for all JSONL log files (handles pytest-xdist worker files).
    log_files = sorted(input_dir.glob("test_results*.jsonl"))
    for log_path in log_files:
        with open(log_path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                rec = json.loads(line)
                if rec.get("phase") == "call":
                    records.append(rec)
    return records


def load_summary(summary_path: Path) -> dict:
    if summary_path.exists():
        with open(summary_path, encoding="utf-8") as f:
            return json.load(f)
    return {}


def _compute_summary(records: list[dict]) -> dict:
    """Compute summary stats from merged records."""
    passed = sum(1 for r in records if r["outcome"] == "passed")
    failed = sum(1 for r in records if r["outcome"] == "failed")
    skipped = sum(1 for r in records if r["outcome"] == "skipped")
    total = len(records)
    return {
        "total": total,
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "pass_rate": round(passed / total * 100, 2) if total else 0.0,
        "duration_seconds": round(sum(r.get("duration_seconds", 0) for r in records), 4),
        "timestamp": records[0].get("timestamp", "") if records else "",
    }


def _badge(outcome: str) -> str:
    colors = {
        "passed": ("#22c55e", "#f0fdf4", "PASSED"),
        "failed": ("#ef4444", "#fef2f2", "FAILED"),
        "skipped": ("#eab308", "#fefce8", "SKIPPED"),
    }
    fg, bg, label = colors.get(outcome, ("#6b7280", "#f3f4f6", outcome.upper()))
    return (
        f'<span style="background:{bg};color:{fg};padding:2px 8px;border-radius:4px;'
        f'font-size:12px;font-weight:600;">{label}</span>'
    )


def _escape(text: str) -> str:
    return html.escape(text or "")


def _file_group(records: list[dict]) -> dict[str, list[dict]]:
    """Group records by test file."""
    groups: dict[str, list[dict]] = defaultdict(list)
    for rec in records:
        fpath = rec.get("file", "") or rec.get("nodeid", "").split("::")[0]
        groups[fpath].append(rec)
    return dict(sorted(groups.items()))


def render_html(records: list[dict], summary: dict) -> str:
    """Render the full HTML report."""
    total = summary.get("total", len(records))
    passed = summary.get("passed", sum(1 for r in records if r["outcome"] == "passed"))
    failed = summary.get("failed", sum(1 for r in records if r["outcome"] == "failed"))
    skipped = summary.get("skipped", sum(1 for r in records if r["outcome"] == "skipped"))
    pass_rate = summary.get("pass_rate", 0.0)
    duration = summary.get("duration_seconds", sum(r.get("duration_seconds", 0) for r in records))
    timestamp = summary.get("timestamp", "")

    groups = _file_group(records)

    # Build summary cards.
    summary_cards = f"""
    <div style="display:flex;gap:16px;margin-bottom:24px;flex-wrap:wrap;">
      <div style="flex:1;min-width:140px;background:#f0fdf4;border:1px solid #22c55e;border-radius:8px;padding:16px;text-align:center;">
        <div style="font-size:32px;font-weight:700;color:#22c55e;">{passed}</div>
        <div style="font-size:14px;color:#166534;">Passed</div>
      </div>
      <div style="flex:1;min-width:140px;background:#fef2f2;border:1px solid #ef4444;border-radius:8px;padding:16px;text-align:center;">
        <div style="font-size:32px;font-weight:700;color:#ef4444;">{failed}</div>
        <div style="font-size:14px;color:#991b1b;">Failed</div>
      </div>
      <div style="flex:1;min-width:140px;background:#fefce8;border:1px solid #eab308;border-radius:8px;padding:16px;text-align:center;">
        <div style="font-size:32px;font-weight:700;color:#eab308;">{skipped}</div>
        <div style="font-size:14px;color:#854d0e;">Skipped</div>
      </div>
      <div style="flex:1;min-width:140px;background:#eff6ff;border:1px solid #3b82f6;border-radius:8px;padding:16px;text-align:center;">
        <div style="font-size:32px;font-weight:700;color:#3b82f6;">{pass_rate}%</div>
        <div style="font-size:14px;color:#1e40af;">Pass Rate</div>
      </div>
      <div style="flex:1;min-width:140px;background:#f9fafb;border:1px solid #d1d5db;border-radius:8px;padding:16px;text-align:center;">
        <div style="font-size:32px;font-weight:700;color:#374151;">{duration:.2f}s</div>
        <div style="font-size:14px;color:#6b7280;">Total Duration</div>
      </div>
    </div>
    """

    # Build filter bar.
    filter_bar = """
    <div style="margin-bottom:16px;display:flex;gap:12px;align-items:center;flex-wrap:wrap;">
      <input type="text" id="search" placeholder="Search tests..."
             style="padding:8px 12px;border:1px solid #d1d5db;border-radius:6px;width:250px;" onkeyup="filterTests()">
      <select id="outcomeFilter" onchange="filterTests()"
              style="padding:8px 12px;border:1px solid #d1d5db;border-radius:6px;">
        <option value="">All outcomes</option>
        <option value="failed">Failed only</option>
        <option value="passed">Passed only</option>
        <option value="skipped">Skipped only</option>
      </select>
      <span id="visibleCount" style="font-size:13px;color:#6b7280;"></span>
    </div>
    """

    # Build test rows grouped by file.
    rows_html = ""
    for fpath, recs in groups.items():
        file_passed = sum(1 for r in recs if r["outcome"] == "passed")
        file_failed = sum(1 for r in recs if r["outcome"] == "failed")
        file_total = len(recs)
        file_status = "failed" if file_failed else "passed"

        rows_html += f"""
        <tr class="file-header" data-outcome="{file_status}" style="background:#f3f4f6;font-weight:600;">
          <td colspan="4" style="padding:10px 12px;border-bottom:1px solid #e5e7eb;">
            <span style="font-family:monospace;font-size:13px;">{_escape(fpath)}</span>
            <span style="float:right;font-size:12px;color:#6b7280;">
              {file_passed}/{file_total} passed
              {'<span style="color:#ef4444;">' + str(file_failed) + " failed</span>" if file_failed else ""}
            </span>
          </td>
        </tr>
        """
        for rec in recs:
            outcome = rec.get("outcome", "unknown")
            test_name = rec.get("nodeid", "").split("::")[-1]
            duration = rec.get("duration_seconds", 0)
            traceback = rec.get("traceback", "")
            captured = rec.get("captured_output", "")
            message = rec.get("message", "")

            # Build expandable details for failures.
            details_html = ""
            if outcome == "failed" and (traceback or captured or message):
                details = ""
                if message:
                    details += f'<div style="margin-bottom:8px;"><strong>Error:</strong><pre style="background:#fef2f2;padding:8px;border-radius:4px;overflow-x:auto;font-size:12px;">{_escape(message)}</pre></div>'
                if traceback:
                    details += f'<div style="margin-bottom:8px;"><strong>Traceback:</strong><pre style="background:#f9fafb;padding:8px;border-radius:4px;overflow-x:auto;font-size:12px;max-height:300px;overflow-y:auto;">{_escape(traceback)}</pre></div>'
                if captured:
                    details += f'<div><strong>Captured output:</strong><pre style="background:#f9fafb;padding:8px;border-radius:4px;overflow-x:auto;font-size:12px;">{_escape(captured)}</pre></div>'
                details_html = f"""
                <tr class="test-detail" data-outcome="{outcome}" style="display:none;">
                  <td colspan="4" style="padding:12px;background:#fafafa;border-bottom:1px solid #e5e7eb;">
                    {details}
                  </td>
                </tr>
                """

            rows_html += f"""
            <tr class="test-row" data-outcome="{outcome}" data-search="{_escape(rec.get("nodeid", "").lower())}">
              <td style="padding:8px 12px;border-bottom:1px solid #e5e7eb;">{_badge(outcome)}</td>
              <td style="padding:8px 12px;border-bottom:1px solid #e5e7eb;font-family:monospace;font-size:13px;">{_escape(test_name)}</td>
              <td style="padding:8px 12px;border-bottom:1px solid #e5e7eb;font-size:13px;color:#6b7280;">{duration:.3f}s</td>
              <td style="padding:8px 12px;border-bottom:1px solid #e5e7eb;">
                {"<button onclick=\"this.closest('tr').nextElementSibling.style.display='table-row';this.style.display='none';\" style=\"padding:4px 8px;font-size:11px;background:#f3f4f6;border:1px solid #d1d5db;border-radius:4px;cursor:pointer;\">Show details</button>" if outcome == "failed" and details_html else ""}
              </td>
            </tr>
            {details_html}
            """

    table_html = f"""
    <table style="width:100%;border-collapse:collapse;background:white;border-radius:8px;overflow:hidden;box-shadow:0 1px 3px rgba(0,0,0,0.1);">
      <thead>
        <tr style="background:#1f2937;color:white;">
          <th style="padding:10px 12px;text-align:left;font-size:13px;">Status</th>
          <th style="padding:10px 12px;text-align:left;font-size:13px;">Test</th>
          <th style="padding:10px 12px;text-align:left;font-size:13px;">Duration</th>
          <th style="padding:10px 12px;text-align:left;font-size:13px;">Details</th>
        </tr>
      </thead>
      <tbody>
        {rows_html}
      </tbody>
    </table>
    """

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>QA Test Report — Time-Series DW</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; margin: 0; padding: 24px; background: #f9fafb; color: #111827; }}
    .container {{ max-width: 1200px; margin: 0 auto; }}
    h1 {{ font-size: 24px; margin-bottom: 4px; }}
    .subtitle {{ color: #6b7280; font-size: 14px; margin-bottom: 24px; }}
    pre {{ margin: 0; white-space: pre-wrap; word-break: break-word; }}
  </style>
</head>
<body>
  <div class="container">
    <h1>QA Test Report</h1>
    <div class="subtitle">
      Generated: {html.escape(timestamp)} &nbsp;|&nbsp; {total} tests &nbsp;|&nbsp;
      <span style="color:#22c55e;">{passed} passed</span>,
      <span style="color:#ef4444;">{failed} failed</span>,
      <span style="color:#eab308;">{skipped} skipped</span>
    </div>

    {summary_cards}
    {filter_bar}
    {table_html}
  </div>

  <script>
    function filterTests() {{
      const search = document.getElementById('search').value.toLowerCase();
      const outcome = document.getElementById('outcomeFilter').value;
      const rows = document.querySelectorAll('.test-row');
      const headers = document.querySelectorAll('.file-header');
      let visible = 0;

      // Hide all file headers initially.
      headers.forEach(h => h.style.display = 'none');

      rows.forEach(row => {{
        const rowOutcome = row.dataset.outcome;
        const rowSearch = row.dataset.search || '';
        const matchesOutcome = !outcome || rowOutcome === outcome;
        const matchesSearch = !search || rowSearch.includes(search);
        const show = matchesOutcome && matchesSearch;
        row.style.display = show ? 'table-row' : 'none';
        // Also hide the detail row that follows.
        const detail = row.nextElementSibling;
        if (detail && detail.classList.contains('test-detail')) {{
          detail.style.display = 'none';
        }}
        if (show) visible++;
      }});

      // Show file headers for files with visible tests.
      let lastFile = null;
      rows.forEach(row => {{
        if (row.style.display !== 'none') {{
          // Find the preceding file header.
          let prev = row.previousElementSibling;
          while (prev && !prev.classList.contains('file-header')) {{
            prev = prev.previousElementSibling;
          }}
          if (prev && prev.style.display === 'none') {{
            prev.style.display = 'table-row';
          }}
        }}
      }});

      document.getElementById('visibleCount').textContent = visible + ' tests shown';
    }}

    // Initial count.
    filterTests();
  </script>
</body>
</html>
"""


def generate_report(input_dir: Path = DEFAULT_INPUT_DIR, output_path: Path = DEFAULT_OUTPUT) -> Path:
    """Generate the HTML report. Returns the output path."""
    records = load_records(input_dir)

    if not records:
        raise FileNotFoundError(
            f"No test results found. Run tests first with the reporting plugin enabled. "
            f"Expected JSONL logs in: {input_dir}/test_results*.jsonl"
        )

    # Compute summary from merged records (overrides the controller's minimal summary).
    summary = _compute_summary(records)
    # Preserve timestamp from any existing summary.json if available.
    existing_summary_path = input_dir / "summary.json"
    existing = load_summary(existing_summary_path)
    if existing.get("timestamp"):
        summary["timestamp"] = existing["timestamp"]

    output_path.parent.mkdir(parents=True, exist_ok=True)
    html_content = render_html(records, summary)
    output_path.write_text(html_content, encoding="utf-8")
    return output_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate HTML report from test results.")
    parser.add_argument(
        "--input", type=Path, default=DEFAULT_INPUT_DIR, help="Directory containing test_results*.jsonl files"
    )
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="HTML output path")
    args = parser.parse_args()

    out = generate_report(args.input, args.output)
    print(f"[report] HTML report written to: {out}")


if __name__ == "__main__":
    main()
