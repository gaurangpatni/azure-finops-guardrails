#!/usr/bin/env python3
"""Estimate the monthly cost of the Terraform in a directory, compare it with a
base version, and apply config/cost-policy.yaml.

    python3 scripts/cost_estimate.py --head infra
    python3 scripts/cost_estimate.py --head infra --base /tmp/base/infra --base-label "main 1a2b3c4"
    python3 scripts/cost_estimate.py --refresh      # new price snapshot from the live API (not used in CI)

Writes <out>/cost-report.md and <out>/cost-estimate.json, appends the report
to $GITHUB_STEP_SUMMARY when set, and exits 0 (passed), 1 (blocked by the
policy) or 2 (usage or configuration error). No network access except
--refresh.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402

from finops.estimate import estimate  # noqa: E402
from finops.hcl_resources import HclError, load_tfvars  # noqa: E402
from finops.pricing import PriceBook, PriceNotFound, refresh  # noqa: E402
from finops.report import decide, markdown  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Monthly cost estimate and cost gate for Terraform.")
    p.add_argument("--head", type=Path, help="Terraform root module of this change (default: infra)")
    p.add_argument("--base", type=Path, help="Terraform root module to compare with; missing or empty = no base")
    p.add_argument("--base-label", default="none", help="how to name the base in the report")
    p.add_argument("--head-label", default="working tree", help="how to name the head in the report")
    p.add_argument("--policy", type=Path, default=ROOT / "config" / "cost-policy.yaml")
    p.add_argument("--var-file", type=Path, action="append", default=[], help=".tfvars applied to both sides")
    p.add_argument("--out", type=Path, default=Path(os.environ.get("REPORT_DIR", ROOT / "reports")) / "cost")
    p.add_argument("--refresh", action="store_true", help="fetch live prices into a new dated snapshot and use it")
    args = p.parse_args(argv)

    try:
        policy = yaml.safe_load(args.policy.read_text(encoding="utf-8"))
        snapshot = ROOT / policy["price_snapshot"]
        if args.refresh:
            snapshot = refresh(snapshot, snapshot.parent)
            print(
                f"wrote {snapshot.relative_to(ROOT)}; point price_snapshot in {args.policy.name} at it to use it in CI"
            )
        prices = PriceBook(snapshot)
        if prices.currency != policy.get("currency", prices.currency):
            raise PriceNotFound(
                f"snapshot currency {prices.currency} differs from policy currency {policy['currency']}"
            )
        variables: dict = {}
        for f in args.var_file:
            variables.update(load_tfvars(f))
    except (OSError, KeyError, yaml.YAMLError, HclError, PriceNotFound) as err:
        print(f"ERROR: {err}", file=sys.stderr)
        return 2
    if args.refresh and args.head is None:
        return 0

    head_dir = args.head or ROOT / "infra"
    base = (
        estimate(args.base, prices, policy, variables) if args.base else estimate(Path("/nonexistent"), prices, policy)
    )
    head = estimate(head_dir, prices, policy, variables)
    verdict = decide(base, head, policy)

    snapshot_label = (
        f"Azure Retail Prices API snapshot `{prices.path.name}` (retrieved {prices.retrieved}, "
        f"{prices.currency}, pay-as-you-go, {prices.meta.get('region', 'region in file')})"
    )
    report = markdown(verdict, args.base_label, args.head_label, snapshot_label)

    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "cost-report.md").write_text(report, encoding="utf-8")
    (args.out / "cost-estimate.json").write_text(
        json.dumps(
            {
                "passed": verdict.passed,
                "baseline": verdict.baseline,
                "increase": verdict.increase,
                "checks": [c.__dict__ for c in verdict.checks],
                "base": {"label": args.base_label, **base.to_dict()},
                "head": {"label": args.head_label, **head.to_dict()},
                "price_snapshot": prices.path.name,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as fh:
            fh.write(report + "\n")
    print(report)
    return 0 if verdict.passed else 1


if __name__ == "__main__":
    sys.exit(main())
