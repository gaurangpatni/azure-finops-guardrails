#!/usr/bin/env bash
# Orphaned-resource report from the committed sample Resource Graph results,
# with a fixed date so the output is the same on every run. The unit tests
# check the numbers; this runs the CLI end to end and publishes the report.
#
# Usage: bash scripts/orphan-report.sh
# Against a real subscription: az login, then python3 scripts/orphan_report.py --live
set -euo pipefail
# shellcheck source=scripts/lib.sh
source "$(dirname "$0")/lib.sh"
cd "$ROOT"

log "orphan report (samples, ages as of 2026-12-01)"
python3 scripts/orphan_report.py --as-of 2026-12-01 --out "$REPORT_DIR/orphans" > "$REPORT_DIR/orphans.log"
summary="$(python3 -c 'import csv, sys
rows = list(csv.DictReader(open(sys.argv[1], encoding="utf-8")))
cats = {r["category"] for r in rows}
assert len(cats) == 6, f"expected 6 categories, got {sorted(cats)}"
assert all(r["id"].startswith("/subscriptions/") for r in rows), "every row needs a resource ID"
print(f"{len(rows)} findings in {len(cats)} categories")' "$REPORT_DIR/orphans/orphan-report.csv")"
result "Orphan report" PASS "$summary from the sample Resource Graph results; Markdown and CSV in reports/orphans/"
