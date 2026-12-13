"""Price lookups against a committed Azure Retail Prices snapshot.

The snapshot (pricing/azure-retail-prices-<date>.json) keeps the API's item
shape. CI never calls the API; refresh() re-runs the recorded queries
against https://prices.azure.com/api/retail/prices (public, no
authentication) and writes a new dated file.
"""

from __future__ import annotations

import datetime as dt
import json
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

API = "https://prices.azure.com/api/retail/prices"


class PriceNotFound(Exception):
    """The snapshot has no price for a meter the configuration needs."""


@dataclass(frozen=True)
class Price:
    meter_id: str
    meter_name: str
    product_name: str
    sku_name: str
    unit_price: float
    unit: str
    currency: str

    @property
    def label(self) -> str:
        return f"{self.product_name} / {self.meter_name}"


class PriceBook:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self.meta = data.get("snapshot", {})
        self.items = [i for i in data["Items"] if i.get("type") == "Consumption"]
        self.currency = self.meta.get("currencyCode", "USD")
        self.retrieved = self.meta.get("retrieved", "unknown date")

    def _one(self, region: str, what: str, **match) -> Price:
        tier = match.pop("tierMinimumUnits", 0.0)
        hits = [
            i
            for i in self.items
            if i.get("armRegionName") == region
            and float(i.get("tierMinimumUnits", 0.0)) == tier
            and all(i.get(k) == v for k, v in match.items())
        ]
        if len(hits) != 1:
            found = "no" if not hits else f"{len(hits)}"
            raise PriceNotFound(
                f"{found} price for {what} in {region} in {self.path.name}; "
                "add a query for it and run scripts/cost_estimate.py --refresh"
            )
        i = hits[0]
        return Price(
            meter_id=i["meterId"],
            meter_name=i["meterName"],
            product_name=i["productName"],
            sku_name=i.get("skuName", ""),
            unit_price=float(i["retailPrice"]),
            unit=i["unitOfMeasure"],
            currency=i["currencyCode"],
        )

    def linux_vm(self, region: str, size: str) -> Price:
        hits = [
            i
            for i in self.items
            if i.get("armRegionName") == region
            and i.get("serviceName") == "Virtual Machines"
            and i.get("armSkuName", "").lower() == size.lower()
            and not i.get("productName", "").endswith("Windows")
            and not i.get("meterName", "").endswith(("Spot", "Low Priority"))
        ]
        if len(hits) != 1:
            raise PriceNotFound(
                f"{'no' if not hits else len(hits)} Linux pay-as-you-go price for VM size {size} in {region} "
                f"in {self.path.name}; add a query for it and run scripts/cost_estimate.py --refresh"
            )
        return self._one(region, size, meterId=hits[0]["meterId"])

    def managed_disk(self, region: str, tier_sku: str) -> Price:
        """tier_sku like 'P10 LRS' or 'E6 LRS'."""
        product = {
            "P": "Premium SSD Managed Disks",
            "E": "Standard SSD Managed Disks",
            "S": "Standard HDD Managed Disks",
        }[tier_sku[0]]
        return self._one(
            region, f"disk {tier_sku}", productName=product, skuName=tier_sku, meterName=f"{tier_sku} Disk"
        )

    def snapshot_storage(self, region: str, sku: str) -> Price:
        """Per-GB monthly price of a managed disk snapshot, by snapshot SKU (Standard_LRS ...)."""
        product, meter = {
            "standard_lrs": ("Standard HDD Managed Disks", "LRS Snapshots"),
            "standardssd_lrs": ("Standard SSD Managed Disks", "Snapshots LRS Snapshots"),
            "premium_lrs": ("Premium SSD Managed Disks", "LRS Snapshots"),
        }.get(sku.lower(), (None, None))
        if product is None:
            raise PriceNotFound(f"snapshot SKU {sku} is not mapped to a meter")
        return self._one(region, f"snapshot {sku}", productName=product, meterName=meter)

    def public_ip(self, region: str, sku: str = "Standard") -> Price:
        if sku.lower() != "standard":
            raise PriceNotFound(f"public IP SKU {sku} is not priced (Basic SKU is retired)")
        return self._one(region, "Standard static public IP", meterName="Standard IPv4 Static Public IP")

    def app_service_plan(self, region: str, sku: str, os_type: str) -> Price:
        if os_type.lower() != "linux" or not sku.endswith("v3") or not sku.startswith("P"):
            raise PriceNotFound(f"App Service plan {sku} ({os_type}) is not priced; only Linux Premium v3 is mapped")
        return self._one(
            region, f"App Service plan {sku}", productName="Azure App Service Premium v3 Plan - Linux", skuName=sku
        )

    def log_analytics_ingestion(self, region: str) -> Price:
        """Pay-as-you-go Analytics Logs ingestion per GB (the paid tier, above the free 5 GB)."""
        return self._one(
            region, "Analytics Logs ingestion", meterName="Analytics Logs Data Ingestion", tierMinimumUnits=5.0
        )


def refresh(snapshot: str | Path, out_dir: str | Path, today: dt.date | None = None) -> Path:
    """Re-run the snapshot's queries against the live API and write a new dated file.

    Keeps the same meters (by meterId and tier) so the estimator's lookups
    still match. Not used in CI.
    """
    old = json.loads(Path(snapshot).read_text(encoding="utf-8"))
    meta = dict(old["snapshot"])
    wanted = {(i["meterId"], float(i.get("tierMinimumUnits", 0.0))) for i in old["Items"]}
    found: dict[tuple, dict] = {}
    for flt in meta["queries"]:
        url = API + "?" + urllib.parse.urlencode({"currencyCode": f"'{meta['currencyCode']}'", "$filter": flt})
        while url:
            with urllib.request.urlopen(url, timeout=60) as resp:  # noqa: S310 (fixed https API)
                page = json.load(resp)
            for i in page.get("Items", []):
                key = (i["meterId"], float(i.get("tierMinimumUnits", 0.0)))
                if key in wanted and i.get("type") == "Consumption":
                    i.pop("serviceId", None)
                    found[key] = i
            url = page.get("NextPageLink")
    missing = wanted - found.keys()
    if missing:
        raise PriceNotFound(f"refresh: meters no longer returned by the API: {sorted(missing)}")
    today = today or dt.date.today()
    meta["retrieved"] = today.isoformat()
    meta["method"] = (
        f"Each query below was sent to the public Retail Prices API on {today.isoformat()} by "
        "scripts/cost_estimate.py --refresh; only the Consumption items this repository prices are kept."
    )
    items = sorted(found.values(), key=lambda i: (i["productName"], i["meterName"], i.get("tierMinimumUnits", 0)))
    out = Path(out_dir) / f"azure-retail-prices-{today.isoformat()}.json"
    out.write_text(json.dumps({"snapshot": meta, "Items": items}, indent=2) + "\n", encoding="utf-8")
    return out
