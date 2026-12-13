"""Monthly cost estimate and policy checks for a Terraform configuration.

Prices come from a committed Retail Prices snapshot (finops.pricing); the
resources come from the Terraform files (finops.hcl_resources). The result
lists one line item per billed meter, the tag and schedule checks, and every
resource that is not priced and why.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path

from automation.start_stop import parse_schedule
from finops.hcl_resources import UNKNOWN, HclError, Resource, load_resources
from finops.pricing import PriceBook, PriceNotFound

# Resources with no charge of their own (their cost shows up elsewhere or
# they are free control-plane objects).
NO_DIRECT_CHARGE = {
    "azurerm_resource_group",
    "azurerm_virtual_network",
    "azurerm_subnet",
    "azurerm_subnet_network_security_group_association",
    "azurerm_network_security_group",
    "azurerm_network_interface",
    "azurerm_virtual_machine_data_disk_attachment",
    "azurerm_virtual_machine_extension",
    "azurerm_monitor_action_group",
    "azurerm_consumption_budget_resource_group",
    "azurerm_consumption_budget_subscription",
    "azurerm_cost_anomaly_alert",
    "azurerm_policy_definition",
    "azurerm_subscription_policy_assignment",
    "azurerm_resource_group_policy_assignment",
    "azurerm_role_definition",
    "azurerm_role_assignment",
    "azurerm_log_analytics_workspace_table",
    "azurerm_monitor_data_collection_rule",
    "azurerm_monitor_data_collection_rule_association",
    "azurerm_automation_runtime_environment",
    "azurerm_automation_runbook",
    "azurerm_automation_schedule",
    "azurerm_automation_job_schedule",
}

# Billed by usage the code does not fix; listed, not estimated.
USAGE_BASED = {
    "azurerm_automation_account": "job run time, first 500 minutes a month free",
}

PRICED = {
    "azurerm_linux_virtual_machine",
    "azurerm_managed_disk",
    "azurerm_public_ip",
    "azurerm_service_plan",
    "azurerm_log_analytics_workspace",
}

# Managed disk tiers: (max size in GiB, tier number). Same sizes for P, E and S
# except that Standard HDD starts at S4.
_TIERS = [(4, 1), (8, 2), (16, 3), (32, 4), (64, 6), (128, 10), (256, 15), (512, 20), (1024, 30), (2048, 40)]
_TIERS += [(4096, 50), (8192, 60), (16384, 70), (32767, 80)]
_DISK_PREFIX = {"premium": "P", "standardssd": "E", "standard": "S"}


def disk_tier(storage_account_type: str, size_gb: float) -> str:
    """'Premium_LRS', 128 -> 'P10 LRS'."""
    kind, _, redundancy = storage_account_type.partition("_")
    prefix = _DISK_PREFIX.get(kind.lower())
    if prefix is None or redundancy not in ("LRS", "ZRS"):
        raise PriceNotFound(f"disk type {storage_account_type} is not mapped to a tier")
    for max_gb, number in _TIERS:
        if size_gb <= max_gb and not (prefix == "S" and number < 4):
            return f"{prefix}{number} {redundancy}"
    raise PriceNotFound(f"disk size {size_gb} GiB is larger than the largest tier")


def scheduled_hours(tag: str, hours_per_month: float) -> tuple[float, str]:
    """Monthly running hours for an auto-shutdown tag value, and a short basis text."""
    schedule = parse_schedule(tag)
    if schedule is None:
        return hours_per_month, f"{hours_per_month:g} h (auto-shutdown=never)"
    window = (schedule.stop_hour - schedule.start_hour) % 24
    days = 5 if schedule.days == "weekdays" else 7
    hours = hours_per_month * window * days / 168
    return hours, f"{hours:.0f} h ({tag})"


@dataclass
class LineItem:
    address: str
    resource_type: str
    component: str
    sku: str
    meter: str
    unit_price: float
    quantity: float
    unit: str
    monthly: float
    basis: str
    always_on_monthly: float


@dataclass
class Estimate:
    directory: str
    currency: str
    items: list[LineItem] = field(default_factory=list)
    violations: list[tuple[str, str]] = field(default_factory=list)  # (rule, message): tags, schedule, log-cap
    errors: list[str] = field(default_factory=list)
    tag_checked: int = 0
    schedule_checked: int = 0
    log_workspaces: int = 0
    no_direct_charge: list[str] = field(default_factory=list)
    usage_based: dict[str, str] = field(default_factory=dict)
    unknown_types: list[str] = field(default_factory=list)

    @property
    def total(self) -> float:
        return round(sum(i.monthly for i in self.items), 2)

    @property
    def always_on_total(self) -> float:
        return round(sum(i.always_on_monthly for i in self.items), 2)

    @property
    def priced_resources(self) -> int:
        return len({i.address for i in self.items})

    def by_address(self) -> dict[str, float]:
        out: dict[str, float] = {}
        for i in self.items:
            out[i.address] = round(out.get(i.address, 0.0) + i.monthly, 2)
        return out

    def to_dict(self) -> dict:
        d = asdict(self)
        d["total"] = self.total
        d["always_on_total"] = self.always_on_total
        return d


class _Model:
    def __init__(self, prices: PriceBook, policy: dict):
        self.prices = prices
        self.policy = policy
        self.hours = float(policy.get("hours_per_month", 730))

    def item(self, r: Resource, component, sku, price, quantity, unit, basis, always_on_quantity=None) -> LineItem:
        monthly = round(price.unit_price * quantity, 2)
        always_on = round(price.unit_price * (always_on_quantity if always_on_quantity is not None else quantity), 2)
        return LineItem(
            address=r.address,
            resource_type=r.type,
            component=component,
            sku=sku,
            meter=price.label,
            unit_price=price.unit_price,
            quantity=round(quantity, 2),
            unit=unit,
            monthly=monthly,
            basis=basis,
            always_on_monthly=always_on,
        )

    def price(self, r: Resource) -> list[LineItem]:
        b = r.block
        region = b.known("location")
        if r.type == "azurerm_linux_virtual_machine":
            if str(b.known("priority", "Regular")) != "Regular":
                raise PriceNotFound(f"{r.address}: Spot VMs are not priced")
            size = b.known("size")
            tags = b.attr("tags", {}) or {}
            tag_name = self.policy.get("schedule", {}).get("tag", "auto-shutdown")
            tag = tags.get(tag_name) if isinstance(tags, dict) else None
            if isinstance(tag, str):
                try:
                    hours, basis = scheduled_hours(tag, self.hours)
                except ValueError:
                    hours, basis = self.hours, f"{self.hours:g} h (invalid auto-shutdown tag)"
            else:
                hours, basis = self.hours, f"{self.hours:g} h (no auto-shutdown tag)"
            items = [self.item(r, "compute", size, self.prices.linux_vm(region, size), hours, "h", basis, self.hours)]
            disk = b.blocks("os_disk")[0]
            size_gb = disk.known("disk_size_gb", None)
            if size_gb is None:
                raise PriceNotFound(f"{r.address}: set os_disk.disk_size_gb so the OS disk can be priced")
            tier = disk_tier(disk.known("storage_account_type"), size_gb)
            items.append(
                self.item(
                    r, "OS disk", tier, self.prices.managed_disk(region, tier), 1, "month", "billed while deallocated"
                )
            )
            return items
        if r.type == "azurerm_managed_disk":
            tier = disk_tier(b.known("storage_account_type"), b.known("disk_size_gb"))
            return [self.item(r, "disk", tier, self.prices.managed_disk(region, tier), 1, "month", "provisioned size")]
        if r.type == "azurerm_public_ip":
            sku = b.known("sku", "Standard")
            price = self.prices.public_ip(region, sku)
            return [self.item(r, "public IP", sku, price, self.hours, "h", "always billed")]
        if r.type == "azurerm_service_plan":
            sku, os_type = b.known("sku_name"), b.known("os_type")
            workers = b.known("worker_count", 1) or 1
            price = self.prices.app_service_plan(region, sku, os_type)
            q = self.hours * workers
            return [self.item(r, "plan", f"{sku} x{workers}", price, q, "h", "billed while the plan exists")]
        if r.type == "azurerm_log_analytics_workspace":
            sku = b.known("sku", "PerGB2018")
            if sku != "PerGB2018":
                raise PriceNotFound(f"{r.address}: workspace SKU {sku} is not priced")
            cap = b.known("daily_quota_gb", -1)
            if cap is None or cap <= 0:
                return []  # reported as a violation by the check below
            gb = cap * self.hours / 24
            price = self.prices.log_analytics_ingestion(region)
            return [self.item(r, "ingestion", f"cap {cap:g} GB/day", price, gb, "GB", "upper bound at the daily cap")]
        raise AssertionError(r.type)


def _tags(r: Resource):
    try:
        value = r.block.attr("tags", None)
    except HclError:
        return UNKNOWN
    return value


def estimate(directory: str | Path, prices: PriceBook, policy: dict, variables: dict | None = None) -> Estimate:
    est = Estimate(directory=str(directory), currency=prices.currency)
    try:
        resources = load_resources(directory, variables)
    except HclError as err:
        est.errors.append(str(err))
        return est

    model = _Model(prices, policy)
    required = list(policy.get("required_tags", []))
    sched = policy.get("schedule", {})
    sched_tag = sched.get("tag", "auto-shutdown")

    for r in resources:
        if r.type in PRICED:
            if not r.count_known:
                est.errors.append(f"{r.address}: count or for_each is only known after apply, so it cannot be priced")
                continue
            try:
                est.items.extend(model.price(r))
            except (HclError, PriceNotFound) as err:
                est.errors.append(str(err))
        elif r.type in NO_DIRECT_CHARGE:
            est.no_direct_charge.append(r.address)
        elif r.type in USAGE_BASED:
            est.usage_based[r.address] = USAGE_BASED[r.type]
        else:
            est.unknown_types.append(r.address)

        # Required cost tags: on everything that is priced, and on resource groups.
        if r.type in PRICED or r.type == "azurerm_resource_group":
            est.tag_checked += 1
            tags = _tags(r)
            if tags is UNKNOWN:
                msg = f"{r.address}: tags are only known after apply; set them from variables or locals"
                est.violations.append(("tags", msg))
            else:
                missing = [t for t in required if t not in (tags or {})]
                if missing:
                    est.violations.append(("tags", f"{r.address}: missing required tags: {', '.join(missing)}"))

        # auto-shutdown on non-production compute.
        if r.type in sched.get("resource_types", []):
            tags = _tags(r)
            env = tags.get("environment") if isinstance(tags, dict) else None
            if env in sched.get("environments", []):
                est.schedule_checked += 1
                value = tags.get(sched_tag)
                if not isinstance(value, str):
                    est.violations.append(("schedule", f"{r.address}: environment={env} needs an {sched_tag} tag"))
                else:
                    try:
                        parse_schedule(value)
                    except ValueError as err:
                        est.violations.append(("schedule", f"{r.address}: {sched_tag}: {err}"))

        # Every Log Analytics workspace has a daily cap.
        if r.type == "azurerm_log_analytics_workspace" and policy.get("require_log_analytics_daily_cap", True):
            est.log_workspaces += 1
            try:
                cap = r.block.known("daily_quota_gb", -1)
            except HclError as err:
                est.errors.append(str(err))
                continue
            if cap is None or cap <= 0:
                est.violations.append(("log-cap", f"{r.address}: no daily ingestion cap (daily_quota_gb)"))

    return est
