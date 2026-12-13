"""Cost model: prices, hours, disk tiers, tag and schedule checks."""

from __future__ import annotations

from pathlib import Path

import pytest

from finops.estimate import disk_tier, estimate, scheduled_hours
from finops.pricing import PriceNotFound

VM = """
resource "azurerm_linux_virtual_machine" "vm" {
  location = "germanywestcentral"
  size     = "Standard_D4s_v5"
  tags     = %s
  os_disk {
    storage_account_type = "StandardSSD_LRS"
    disk_size_gb         = 64
  }
}
"""
TAGS = '{ "cost-center" = "cc-1", owner = "team", environment = "dev", "auto-shutdown" = "%s" }'


@pytest.mark.parametrize(
    ("kind", "size", "tier"),
    [
        ("Premium_LRS", 128, "P10 LRS"),
        ("Premium_LRS", 129, "P15 LRS"),
        ("StandardSSD_LRS", 64, "E6 LRS"),
        ("StandardSSD_ZRS", 4, "E1 ZRS"),
        ("Standard_LRS", 8, "S4 LRS"),
        ("Premium_LRS", 1024, "P30 LRS"),
    ],
)
def test_disk_tier(kind, size, tier):
    assert disk_tier(kind, size) == tier


def test_disk_tier_rejects_unknown_types():
    with pytest.raises(PriceNotFound):
        disk_tier("UltraSSD_LRS", 128)


@pytest.mark.parametrize(
    ("tag", "hours"),
    [
        ("weekdays-19-08", 730 * 11 * 5 / 168),
        ("daily-20-07", 730 * 13 / 24),
        ("daily-02-14", 730 * 12 / 24),
        ("never", 730),
    ],
)
def test_scheduled_hours(tag, hours):
    got, basis = scheduled_hours(tag, 730)
    assert got == pytest.approx(hours)
    assert tag in basis


def test_prices_from_snapshot(prices):
    assert prices.linux_vm("germanywestcentral", "Standard_D4s_v5").unit_price == 0.2097
    assert prices.managed_disk("germanywestcentral", "P10 LRS").unit_price == 19.7621
    assert prices.log_analytics_ingestion("germanywestcentral").unit_price == 2.7255
    with pytest.raises(PriceNotFound, match="refresh"):
        prices.linux_vm("westeurope", "Standard_D4s_v5")
    with pytest.raises(PriceNotFound):
        prices.linux_vm("germanywestcentral", "Standard_NC4as_T4_v3")


def test_vm_with_schedule_bills_fewer_hours(tf, prices, policy):
    est = estimate(tf({"main.tf": VM % (TAGS % "weekdays-19-08")}), prices, policy)
    compute, os_disk = est.items
    assert compute.quantity == pytest.approx(238.99, abs=0.01)
    assert compute.monthly == round(0.2097 * 730 * 55 / 168, 2)
    assert compute.always_on_monthly == round(0.2097 * 730, 2)
    assert os_disk.sku == "E6 LRS" and os_disk.monthly == 4.38
    assert not est.violations and not est.errors


def test_vm_without_schedule_tag_is_always_on_and_violates_policy(tf, prices, policy):
    tags = '{ "cost-center" = "cc-1", owner = "team", environment = "dev" }'
    est = estimate(tf({"main.tf": VM % tags}), prices, policy)
    assert est.items[0].quantity == 730
    assert [rule for rule, _ in est.violations] == ["schedule"]


def test_invalid_schedule_tag_is_a_violation(tf, prices, policy):
    est = estimate(tf({"main.tf": VM % (TAGS % "weekends")}), prices, policy)
    assert [rule for rule, _ in est.violations] == ["schedule"]


def test_missing_required_tags(tf, prices, policy):
    est = estimate(tf({"main.tf": VM % '{ owner = "team", environment = "prod" }'}), prices, policy)
    assert est.violations == [("tags", "azurerm_linux_virtual_machine.vm: missing required tags: cost-center")]


def test_log_analytics_upper_bound_and_cap_rule(tf, prices, policy):
    body = """
    resource "azurerm_log_analytics_workspace" "w" {
      location       = "germanywestcentral"
      daily_quota_gb = %s
      tags           = { "cost-center" = "c", owner = "o", environment = "dev" }
    }
    """
    capped = estimate(tf({"main.tf": body % "2"}), prices, policy)
    assert capped.total == round(2 * 730 / 24 * 2.7255, 2)
    uncapped = estimate(tf({"main.tf": body % "-1"}), prices, policy)
    assert uncapped.total == 0
    assert [rule for rule, _ in uncapped.violations] == ["log-cap"]


def test_public_ip_and_app_service_plan(tf, prices, policy):
    tags = '{ "cost-center" = "c", owner = "o", environment = "dev" }'
    d = tf(
        {
            "main.tf": f"""
            resource "azurerm_public_ip" "p" {{
              location = "germanywestcentral"
              sku      = "Standard"
              tags     = {tags}
            }}
            resource "azurerm_service_plan" "s" {{
              location     = "germanywestcentral"
              os_type      = "Linux"
              sku_name     = "P0v3"
              worker_count = 2
              tags         = {tags}
            }}
            """
        }
    )
    est = estimate(d, prices, policy)
    assert est.by_address() == {
        "azurerm_public_ip.p": round(0.0046 * 730, 2),
        "azurerm_service_plan.s": round(0.0811 * 730 * 2, 2),
    }


def test_unpriced_and_unknown_types_are_listed_not_hidden(tf, prices, policy):
    d = tf(
        {
            "main.tf": """
            resource "azurerm_virtual_network" "v" {}
            resource "azurerm_automation_account" "a" {}
            resource "azurerm_container_app" "c" {}
            """
        }
    )
    est = estimate(d, prices, policy)
    assert est.no_direct_charge == ["azurerm_virtual_network.v"]
    assert list(est.usage_based) == ["azurerm_automation_account.a"]
    assert est.unknown_types == ["azurerm_container_app.c"]


def test_price_missing_from_snapshot_is_an_error_not_zero(tf, prices, policy):
    body = (VM % (TAGS % "never")).replace("Standard_D4s_v5", "Standard_E64s_v5")
    est = estimate(tf({"main.tf": body}), prices, policy)
    assert est.errors and "Standard_E64s_v5" in est.errors[0]


def test_real_configuration_is_fully_priced(prices, policy):
    est = estimate(Path(__file__).resolve().parent.parent / "infra", prices, policy)
    assert not est.errors and not est.violations and not est.unknown_types
    assert est.priced_resources == 5
    assert 0 < est.total < est.always_on_total
