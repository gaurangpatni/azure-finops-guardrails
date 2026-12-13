"""Orphaned-resource report against the committed sample results."""

from __future__ import annotations

import csv
import datetime as dt
import io
import json
from pathlib import Path

import pytest
import yaml

from finops.orphans import build, load_rows, markdown, projected_columns, to_csv

ROOT = Path(__file__).resolve().parent.parent
QUERIES = yaml.safe_load((ROOT / "orphans" / "queries.yaml").read_text(encoding="utf-8"))
AS_OF = dt.date(2026, 12, 1)


@pytest.fixture(scope="module")
def findings(prices):
    rows = {k: load_rows(ROOT / "orphans" / "samples" / f"{k}.json") for k in QUERIES}
    return build(QUERIES, rows, prices, AS_OF, 730)


def test_six_categories():
    assert list(QUERIES) == [
        "unattached_disks",
        "unused_public_ips",
        "empty_nics",
        "idle_load_balancers",
        "old_snapshots",
        "empty_resource_groups",
    ]


@pytest.mark.parametrize("key", list(QUERIES))
def test_samples_have_exactly_the_projected_columns(key):
    sample = json.loads((ROOT / "orphans" / "samples" / f"{key}.json").read_text(encoding="utf-8"))
    assert set(sample) == {"count", "data", "skip_token", "total_records"}  # az graph query --output json
    assert sample["count"] == len(sample["data"]) > 0
    columns = projected_columns(QUERIES[key]["kql"])
    for row in sample["data"]:
        assert list(row) == columns


def test_projected_columns_parser():
    assert projected_columns("x\n| project a, b = tostring(c.d), e = f(g, h)\n| order by a") == ["a", "b", "e"]


def test_waste_is_priced_from_the_snapshot(findings):
    by_name = {f.name: f for f in findings}
    assert by_name["disk-sim-dev-gwc-runner-3-data"].monthly == 19.76  # P10 LRS
    assert by_name["osdisk-lidar-replay-01"].monthly == 4.38  # E6 LRS
    assert by_name["pip-sim-dev-gwc-debug"].monthly == round(0.0046 * 730, 2)
    assert by_name["snap-runner-1-data-before-upgrade"].monthly == round(128 * 0.0456, 2)
    assert "upper bound" in by_name["snap-runner-1-data-before-upgrade"].basis
    assert by_name["snap-lidar-replay-os-2025"].detail.endswith("368 days old")


def test_missing_prices_are_shown_not_zeroed(findings):
    scratch = next(f for f in findings if f.name == "disk-lidar-replay-scratch")
    assert scratch.monthly is None and scratch.basis.startswith("not priced: no price for disk S4 LRS")
    assert scratch.owner == "(no owner tag)"


def test_no_direct_charge_categories(findings):
    for f in findings:
        if f.category in ("empty_nics", "empty_resource_groups", "idle_load_balancers"):
            assert f.monthly is None


def test_markdown_and_csv(findings):
    text = markdown(findings, QUERIES, "EUR", "samples", "snap.json")
    total = round(sum(f.monthly or 0 for f in findings), 2)
    assert f"| **Total** | **{len(findings)}** | **{total:,.2f}** |" in text
    assert "not measured savings" in text
    rows = list(csv.DictReader(io.StringIO(to_csv(findings))))
    assert len(rows) == len(findings) == 10
    assert {r["category"] for r in rows} == set(QUERIES)
