#!/usr/bin/env python3
"""Final FinOps gate for the GitHub Actions workflow.

Reads each job's result from GATE_* environment variables (success,
failure, cancelled, skipped), prints a table to stdout and to
$GITHUB_STEP_SUMMARY, and exits 1 unless every job succeeded. If the cost
report was downloaded, it adds the headline numbers.

    GATE_LINT=success GATE_UNIT_TESTS=success ... python3 scripts/quality_gate.py [reports_dir]
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

JOBS = [
    ("GATE_LINT", "Lint", "Ruff, runbook on Python 3.10, ShellCheck, actionlint, repository checks"),
    ("GATE_UNIT_TESTS", "Unit tests", "Terraform reader, cost model, gate rules, start/stop, orphan report"),
    ("GATE_INFRA", "Infrastructure", "terraform fmt/validate/test, fixtures, TFLint, Checkov"),
    ("GATE_COST", "Cost estimate and gate", "this change against its base, config/cost-policy.yaml"),
    ("GATE_COST_SELF_TEST", "Cost gate self-test", "first PR passes; over-budget, untagged, unscheduled are blocked"),
    ("GATE_ORPHANS", "Orphan report", "Resource Graph sample results to Markdown and CSV"),
]


def main() -> int:
    reports = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("reports")
    rows, blocked = [], []
    for env, name, what in JOBS:
        result = os.environ.get(env, "missing")
        ok = result == "success"
        rows.append(f"| {name} | {'PASS' if ok else 'BLOCKED'} ({result}) | {what} |")
        if not ok:
            blocked.append(name)

    lines = [
        f"## FinOps gate: {'PASSED' if not blocked else 'BLOCKED'}",
        "",
        "| Job | Result | What it checks |",
        "|---|---|---|",
        *rows,
    ]
    # The cost job's artifact (reports-cost); locally, reports/cost. Self-test
    # estimates live elsewhere and must not be picked up.
    candidates = [reports / "reports-cost" / "cost" / "cost-estimate.json", reports / "cost" / "cost-estimate.json"]
    estimate = next((p for p in candidates if p.is_file()), None)
    if estimate:
        data = json.loads(estimate.read_text(encoding="utf-8"))
        base, head = data["base"], data["head"]
        lines += [
            "",
            f"Monthly estimate: {head['total']:,.2f} {head['currency']} "
            f"(base {base['total']:,.2f}, change {data['increase']:+,.2f}; "
            f"always on it would be {head['always_on_total']:,.2f}). Prices: `{data['price_snapshot']}`.",
        ]
    if blocked:
        lines += ["", f"Blocked by: {', '.join(blocked)}. Open the job for details."]

    text = "\n".join(lines) + "\n"
    print(text)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(text)
    return 1 if blocked else 0


if __name__ == "__main__":
    sys.exit(main())
