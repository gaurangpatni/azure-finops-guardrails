"""Orphaned-resource report from Azure Resource Graph results.

Reads the query results (live through the Azure CLI, or saved JSON in the
shape `az graph query --output json` returns), estimates the monthly waste
of each row from the price snapshot, and writes Markdown and CSV.
"""

from __future__ import annotations

import csv
import datetime as dt
import io
import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from finops.estimate import disk_tier
from finops.pricing import PriceBook, PriceNotFound


@dataclass
class Finding:
    category: str
    title: str
    name: str
    resource_group: str
    location: str
    detail: str
    monthly: float | None  # None = no direct charge or no price in the snapshot
    basis: str
    owner: str
    id: str


def projected_columns(kql: str) -> list[str]:
    """Column names of the last `| project` in a query."""
    matches = list(re.finditer(r"\|\s*project\s+(.*?)(?=\n\s*\||\Z)", kql, re.S))
    if not matches:
        raise ValueError("query has no project clause")
    body = matches[-1].group(1)
    cols, depth, current = [], 0, ""
    for ch in body:
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        if ch == "," and depth == 0:
            cols.append(current)
            current = ""
        else:
            current += ch
    cols.append(current)
    return [c.split("=")[0].strip() for c in cols if c.strip()]


def load_rows(source: Path) -> list[dict]:
    data = json.loads(source.read_text(encoding="utf-8"))
    return data["data"] if isinstance(data, dict) else data


def run_live(kql: str) -> list[dict]:
    out = subprocess.run(  # noqa: S603
        ["az", "graph", "query", "-q", kql, "--first", "1000", "--output", "json"],  # noqa: S607
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(out.stdout)["data"]


def _age_days(created: str | None, as_of: dt.date) -> str:
    if not created:
        return ""
    when = dt.datetime.fromisoformat(created[:19]).date()
    return f"{(as_of - when).days} days old"


def _owner(row: dict) -> str:
    tags = row.get("tags") or {}
    if isinstance(tags, str):
        try:
            tags = json.loads(tags)
        except json.JSONDecodeError:
            tags = {}
    return str(tags.get("owner", "(no owner tag)"))


def price_row(pricing: str, row: dict, prices: PriceBook, hours: float) -> tuple[float | None, str]:
    region = row.get("location", "")
    try:
        if pricing == "disk":
            tier = disk_tier(row["sku"], row["diskSizeGB"])
            return round(prices.managed_disk(region, tier).unit_price, 2), f"{tier} per month"
        if pricing == "public_ip":
            p = prices.public_ip(region, row.get("sku") or "Standard")
            return round(p.unit_price * hours, 2), f"{p.unit_price:g}/h x {hours:g} h"
        if pricing == "snapshot":
            p = prices.snapshot_storage(region, row["sku"])
            size = row["diskSizeGB"]
            note = "full size"
            if row.get("incremental"):
                note = "upper bound: incremental snapshots bill only changed data"
            return round(p.unit_price * size, 2), f"{size} GB x {p.unit_price:g}/GB, {note}"
    except PriceNotFound as err:
        return None, f"not priced: {err}"
    return None, "no direct charge"


def build(queries: dict, rows_by_query: dict[str, list[dict]], prices: PriceBook, as_of: dt.date, hours: float):
    findings: list[Finding] = []
    for key, q in queries.items():
        for row in rows_by_query.get(key, []):
            monthly, basis = price_row(q["pricing"], row, prices, hours)
            if key == "idle_load_balancers" and row.get("rules"):
                basis = f"Standard load balancer with {row['rules']} rules bills hourly; not in the price snapshot"
            detail = ", ".join(
                str(x)
                for x in [
                    row.get("sku"),
                    f"{row['diskSizeGB']} GB" if row.get("diskSizeGB") else None,
                    row.get("privateIp"),
                    _age_days(row.get("timeCreated"), as_of),
                ]
                if x
            )
            findings.append(
                Finding(
                    category=key,
                    title=q["title"],
                    name=row.get("name", ""),
                    resource_group=row.get("resourceGroup", row.get("name", "")),
                    location=row.get("location", ""),
                    detail=detail,
                    monthly=monthly,
                    basis=basis,
                    owner=_owner(row),
                    id=row["id"],
                )
            )
    return findings


def markdown(findings: list[Finding], queries: dict, currency: str, source: str, snapshot: str) -> str:
    total = round(sum(f.monthly or 0 for f in findings), 2)
    lines = [
        "## Orphaned-resource report",
        "",
        f"Source: {source}. Prices: `{snapshot}` ({currency}, pay-as-you-go).",
        "",
        f"| Category | Found | Estimated waste, priced rows ({currency}/month) |",
        "|---|---:|---:|",
    ]
    for key, q in queries.items():
        rows = [f for f in findings if f.category == key]
        waste = round(sum(f.monthly or 0 for f in rows), 2)
        lines.append(f"| {q['title']} | {len(rows)} | {waste:,.2f} |")
    lines += [f"| **Total** | **{len(findings)}** | **{total:,.2f}** |", ""]
    for key, q in queries.items():
        rows = [f for f in findings if f.category == key]
        if not rows:
            continue
        lines += [
            f"### {q['title']}",
            "",
            q["why"],
            "",
            f"| Name | Resource group | Owner | Detail | {currency}/month | Basis |",
            "|---|---|---|---|---:|---|",
        ]
        for f in rows:
            money = f"{f.monthly:,.2f}" if f.monthly is not None else "-"
            lines.append(f"| `{f.name}` | {f.resource_group} | {f.owner} | {f.detail} | {money} | {f.basis} |")
        lines.append("")
    lines.append(
        "Review each row with its owner before deleting: a disk or snapshot may be a deliberate backup. "
        "Waste figures are list-price estimates for the current state, not measured savings."
    )
    return "\n".join(lines) + "\n"


def to_csv(findings: list[Finding]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["category", "name", "resource_group", "location", "owner", "detail", "monthly", "basis", "id"])
    for f in findings:
        writer.writerow(
            [
                f.category,
                f.name,
                f.resource_group,
                f.location,
                f.owner,
                f.detail,
                "" if f.monthly is None else f"{f.monthly:.2f}",
                f.basis,
                f.id,
            ]
        )
    return buf.getvalue()
