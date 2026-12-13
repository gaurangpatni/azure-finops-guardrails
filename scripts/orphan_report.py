#!/usr/bin/env python3
"""Orphaned-resource report: unattached disks, unused public IPs, empty NICs,
idle load balancers, old snapshots and empty resource groups.

    python3 scripts/orphan_report.py                       # committed samples (CI, no Azure)
    python3 scripts/orphan_report.py --live                # az graph query, after az login
    python3 scripts/orphan_report.py --samples DIR --as-of 2026-12-01

Writes <out>/orphan-report.md and <out>/orphan-report.csv and appends the
Markdown to $GITHUB_STEP_SUMMARY when set. Exit 0 when the report was
written (finding orphans is not a failure), 2 on errors.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402

from finops.orphans import build, load_rows, markdown, run_live, to_csv  # noqa: E402
from finops.pricing import PriceBook  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Orphaned-resource report from Azure Resource Graph.")
    p.add_argument("--queries", type=Path, default=ROOT / "orphans" / "queries.yaml")
    p.add_argument("--samples", type=Path, default=ROOT / "orphans" / "samples")
    p.add_argument("--live", action="store_true", help="run the queries with the Azure CLI (az login first)")
    p.add_argument("--policy", type=Path, default=ROOT / "config" / "cost-policy.yaml")
    p.add_argument("--as-of", type=dt.date.fromisoformat, default=dt.date.today(), help="date used for ages")
    p.add_argument("--out", type=Path, default=Path(os.environ.get("REPORT_DIR", ROOT / "reports")) / "orphans")
    args = p.parse_args(argv)

    try:
        queries = yaml.safe_load(args.queries.read_text(encoding="utf-8"))
        policy = yaml.safe_load(args.policy.read_text(encoding="utf-8"))
        prices = PriceBook(ROOT / policy["price_snapshot"])
        if args.live:
            rows = {k: run_live(q["kql"]) for k, q in queries.items()}
            source = f"Azure Resource Graph, live, {dt.datetime.now(dt.UTC):%Y-%m-%d %H:%M} UTC"
        else:
            rows = {k: load_rows(args.samples / f"{k}.json") for k in queries}
            shown = args.samples.relative_to(ROOT) if args.samples.is_relative_to(ROOT) else args.samples
            source = f"sample results in `{shown}` (synthetic test data), ages as of {args.as_of}"
    except Exception as err:  # noqa: BLE001 - report any input problem the same way
        print(f"ERROR: {err}", file=sys.stderr)
        return 2

    findings = build(queries, rows, prices, args.as_of, float(policy.get("hours_per_month", 730)))
    report = markdown(findings, queries, prices.currency, source, prices.path.name)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "orphan-report.md").write_text(report, encoding="utf-8")
    (args.out / "orphan-report.csv").write_text(to_csv(findings), encoding="utf-8")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(report + "\n")
    print(report)
    return 0


if __name__ == "__main__":
    sys.exit(main())
