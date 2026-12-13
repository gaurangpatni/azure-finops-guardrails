"""The Terraform reader: expressions, count/for_each, modules, unknowns."""

from __future__ import annotations

from pathlib import Path

import pytest

from finops.hcl_resources import UNKNOWN, HclError, ModuleInstance, Scope, evaluate, load_resources, load_tfvars
from finops.hcl_resources import parse_expression as parse


def ev(text: str, variables: dict | None = None, tmp_path=None):
    mod = ModuleInstance(tmp_path, tmp_path, "", dict(variables or {}))
    mod._vars = {k: {} for k in (variables or {})}
    return evaluate(parse(text), Scope(mod))


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ('"plain"', "plain"),
        ("1 + 2 * 3", 7),
        ("(1 + 2) * 3", 9),
        ("10 / 4", 2.5),
        ("true && !false", True),
        ('3 >= 3 ? "yes" : "no"', "yes"),
        ('merge({a = 1, "b-c" = 2}, {a = 3})', {"a": 3, "b-c": 2}),
        ('lookup({x = "1"}, "y", "d")', "d"),
        ('length(["a", "b"])', 2),
        ('join("-", concat(["a"], ["b"]))', "a-b"),
        ('format("vm-%s-%d", "x", 2)', "vm-x-2"),
        ('upper(coalesce("", "z"))', "Z"),
        ('{a = [1, 2]}["a"][1]', 2),
        ('"a$${literal}b"', "a${literal}b"),
        ('try(lookup({}, "x"), "fallback")', "fallback"),
    ],
)
def test_expressions(text, want, tmp_path):
    assert ev(text, tmp_path=tmp_path) == want


def test_template_with_variables(tmp_path):
    assert ev('"vm-${var.p}-${var.n + 1}"', {"p": "sim", "n": 1}, tmp_path) == "vm-sim-2"


def test_resource_references_are_unknown(tmp_path):
    assert ev("azurerm_resource_group.this.name", tmp_path=tmp_path) is UNKNOWN
    assert ev('"rg-${module.x.name}"', tmp_path=tmp_path) is UNKNOWN
    assert ev("merge({a = 1}, {b = data.azurerm_subscription.current.id})", tmp_path=tmp_path) is UNKNOWN


@pytest.mark.parametrize(
    "text", ["[for x in var.l : x]", "var.l[*].id", 'templatefile("a", {})', '"%{ if true }x%{ endif }"']
)
def test_unsupported_expressions_fail_loudly(text, tmp_path):
    with pytest.raises(HclError):
        ev(text, {"l": []}, tmp_path)


def test_count_for_each_and_locals(tf):
    d = tf(
        {
            "main.tf": """
            variable "n" {
              type    = number
              default = 2
            }
            locals {
              tags = merge({ owner = "sim" }, { env = "dev" })
            }
            resource "azurerm_managed_disk" "d" {
              count = var.n
              name  = "disk-${count.index}"
              tags  = local.tags
            }
            resource "azurerm_public_ip" "p" {
              for_each = { a = "Standard", b = "Standard" }
              sku      = each.value
              name     = "pip-${each.key}"
            }
            """
        }
    )
    rs = load_resources(d)
    assert [r.address for r in rs] == [
        "azurerm_managed_disk.d[0]",
        "azurerm_managed_disk.d[1]",
        'azurerm_public_ip.p["a"]',
        'azurerm_public_ip.p["b"]',
    ]
    assert rs[1].block.known("name") == "disk-1"
    assert rs[0].block.known("tags") == {"owner": "sim", "env": "dev"}
    assert rs[3].block.known("name") == "pip-b"


def test_variables_override_defaults(tf):
    d = tf({"main.tf": 'variable "n" {\n  default = 3\n}\nresource "azurerm_public_ip" "p" {\n  count = var.n\n}\n'})
    assert len(load_resources(d)) == 3
    assert len(load_resources(d, {"n": 1})) == 1


def test_local_modules_with_inputs_and_count(tf):
    d = tf(
        {
            "main.tf": """
            module "pool" {
              source = "./modules/pool"
              count  = 2
              size   = "Standard_D4s_v5"
              name   = "pool-${count.index}"
            }
            """,
            "modules/pool/main.tf": """
            variable "size" {}
            variable "name" {}
            variable "replicas" {
              default = 1
            }
            resource "azurerm_linux_virtual_machine" "vm" {
              count = var.replicas
              size  = var.size
              name  = "${var.name}-vm"
            }
            """,
        }
    )
    rs = load_resources(d)
    assert [r.address for r in rs] == [
        "module.pool[0].azurerm_linux_virtual_machine.vm[0]",
        "module.pool[1].azurerm_linux_virtual_machine.vm[0]",
    ]
    assert rs[1].block.known("name") == "pool-1-vm"
    assert rs[0].block.known("size") == "Standard_D4s_v5"


def test_unknown_count_is_kept_as_one_entry(tf):
    d = tf({"main.tf": 'resource "azurerm_role_assignment" "r" {\n  count = length(azurerm_resource_group.x.id)\n}\n'})
    (r,) = load_resources(d)
    assert r.address.endswith("[*]") and not r.count_known


def test_known_refuses_values_only_known_after_apply(tf):
    d = tf({"main.tf": 'resource "azurerm_managed_disk" "d" {\n  disk_size_gb = azurerm_snapshot.s.disk_size_gb\n}\n'})
    (r,) = load_resources(d)
    with pytest.raises(HclError, match="only known after apply"):
        r.block.known("disk_size_gb")


def test_registry_modules_are_rejected(tf):
    d = tf({"main.tf": 'module "m" {\n  source = "Azure/avm-res-compute/azurerm"\n}\n'})
    with pytest.raises(HclError, match="only local module sources"):
        load_resources(d)


def test_missing_variable_value(tf):
    d = tf({"main.tf": 'variable "size" {}\nresource "azurerm_linux_virtual_machine" "v" {\n  size = var.size\n}\n'})
    (r,) = load_resources(d)
    with pytest.raises(HclError, match="no value and no default"):
        r.block.known("size")


def test_empty_directory_has_no_resources(tmp_path):
    assert load_resources(tmp_path) == []
    assert load_resources(tmp_path / "does-not-exist") == []


def test_tfvars(tf):
    d = tf({"x.tfvars": 'runner_count = 3\ntags = { owner = "a" }\n'})
    assert load_tfvars(d / "x.tfvars") == {"runner_count": 3, "tags": {"owner": "a"}}


def test_reads_the_real_configuration():
    rs = load_resources(Path(__file__).resolve().parent.parent / "infra")
    vms = [r for r in rs if r.type == "azurerm_linux_virtual_machine"]
    assert len(vms) == 2
    assert vms[0].block.known("tags")["auto-shutdown"] == "weekdays-19-08"
