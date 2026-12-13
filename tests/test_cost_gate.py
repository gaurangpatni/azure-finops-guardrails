"""Gate rules, the first-pull-request case, the report and the policy file."""

from __future__ import annotations

import json
from pathlib import Path

import hcl2
import pytest

from finops.estimate import Estimate, LineItem
from finops.report import decide, markdown

ROOT = Path(__file__).resolve().parent.parent


def est(total: float, violations=(), errors=()) -> Estimate:
    e = Estimate(directory="x", currency="EUR", violations=list(violations), errors=list(errors))
    if total:
        e.items.append(
            LineItem(
                "azurerm_managed_disk.d",
                "azurerm_managed_disk",
                "disk",
                "P10 LRS",
                "m",
                total,
                1,
                "month",
                total,
                "",
                total,
            )
        )
    return e


def checks(verdict) -> dict[str, bool]:
    return {c.name.split(" (")[0].split(" at most")[0]: c.passed for c in verdict.checks}


def test_first_pull_request_skips_increase_rule(policy):
    v = decide(est(0), est(400), policy)
    assert v.baseline and v.passed
    assert "skipped" in next(c.detail for c in v.checks if c.name.startswith("Increase"))


def test_first_pull_request_still_needs_budget(policy):
    v = decide(est(0), est(policy["monthly_budget"] + 1), policy)
    assert v.baseline and not v.passed
    assert not checks(v)["Monthly estimate within budget"]


def test_increase_rule(policy):
    limit = policy["max_monthly_increase"]
    assert decide(est(100), est(100 + limit), policy).passed
    v = decide(est(100), est(100 + limit + 0.01), policy)
    assert not v.passed and not checks(v)["Increase"]


def test_decrease_passes(policy):
    assert decide(est(300), est(50), policy).passed


@pytest.mark.parametrize(
    ("violation", "check"),
    [
        (("tags", "x: missing required tags: owner"), "Required tags"),
        (("schedule", "x: needs an auto-shutdown tag"), "auto-shutdown tag on dev/test compute"),
        (("log-cap", "x: no daily ingestion cap"), "Log Analytics daily cap"),
    ],
)
def test_each_violation_fails_its_own_check(policy, violation, check):
    v = decide(est(10), est(10, violations=[violation]), policy)
    assert not v.passed
    assert [name for name, ok in checks(v).items() if not ok] == [check]


def test_estimator_errors_fail_the_gate(policy):
    v = decide(est(10), est(10, errors=["no price for Standard_E64s_v5"]), policy)
    assert not checks(v)["Every resource could be read and priced"]


def test_markdown_report(policy):
    v = decide(est(100), est(400), policy)
    text = markdown(v, "main abc1234", "def5678", "snapshot")
    assert text.startswith("## Cost estimate: BLOCKED")
    assert "| **Difference** | **+300.00** |" in text
    assert "| `azurerm_managed_disk.d` | 100.00 | 400.00 | +300.00 |" in text


def test_policy_budget_matches_terraform_default(policy):
    variables = hcl2.load((ROOT / "infra" / "variables.tf").open(encoding="utf-8"))["variable"]
    defaults = {name.strip('"'): body.get("default") for v in variables for name, body in v.items()}
    assert defaults["monthly_budget"] == policy["monthly_budget"]


def test_policy_file_shape(policy):
    assert policy["currency"] == "EUR"
    assert policy["max_monthly_increase"] < policy["monthly_budget"]
    assert (ROOT / policy["price_snapshot"]).is_file()
    assert set(policy["required_tags"]) == {"cost-center", "owner", "environment"}


def test_price_snapshot_is_small_dated_and_consumption_only(policy):
    path = ROOT / policy["price_snapshot"]
    data = json.loads(path.read_text(encoding="utf-8"))
    assert path.stat().st_size < 50_000
    assert data["snapshot"]["retrieved"] in path.name
    assert data["snapshot"]["source"] == "https://prices.azure.com/api/retail/prices"
    for item in data["Items"]:
        assert item["type"] == "Consumption"
        assert item["currencyCode"] == "EUR"
        assert item["armRegionName"] == "germanywestcentral"
        assert len(item["meterId"]) == 36
        assert item["retailPrice"] >= 0
