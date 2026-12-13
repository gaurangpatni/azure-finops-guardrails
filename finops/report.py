"""Compare two estimates (base and head), apply the cost policy, write Markdown.

Gate rules (docs/adr/0003-cost-gate-rules.md):

  1. The head estimate has no errors (every priced resource could be priced).
  2. No policy violations (required tags, auto-shutdown tag, Log Analytics cap).
  3. The head total is within monthly_budget.
  4. The increase over the base is at most max_monthly_increase. Skipped when
     the base has no priced resources (first Terraform pull request): then
     rules 1-3 alone decide.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from finops.estimate import Estimate


@dataclass
class Check:
    name: str
    passed: bool
    detail: str


@dataclass
class Verdict:
    base: Estimate
    head: Estimate
    policy: dict
    checks: list[Check] = field(default_factory=list)
    baseline: bool = False

    @property
    def passed(self) -> bool:
        return all(c.passed for c in self.checks)

    @property
    def increase(self) -> float:
        return round(self.head.total - self.base.total, 2)


def money(value: float, sign: bool = False) -> str:
    text = f"{abs(value):,.2f}"
    if sign:
        return ("+" if value > 0 else "-" if value < 0 else "±") + text
    return ("-" if value < 0 else "") + text


def plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def decide(base: Estimate, head: Estimate, policy: dict) -> Verdict:
    v = Verdict(base=base, head=head, policy=policy)
    cur = head.currency
    budget = float(policy["monthly_budget"])
    limit = float(policy["max_monthly_increase"])
    v.baseline = base.priced_resources == 0

    errors = head.errors + [f"base: {e}" for e in base.errors]
    v.checks.append(
        Check(
            "Every resource could be read and priced",
            not errors,
            f"{plural(head.priced_resources, 'priced resource')}, {plural(len(head.items), 'line item')}"
            if not errors
            else "; ".join(errors),
        )
    )
    tag_violations = [m for rule, m in head.violations if rule == "tags"]
    v.checks.append(
        Check(
            f"Required tags ({', '.join(policy.get('required_tags', []))})",
            not tag_violations,
            f"{plural(head.tag_checked, 'resource')} checked" if not tag_violations else "; ".join(tag_violations),
        )
    )
    sched_tag = policy.get("schedule", {}).get("tag", "auto-shutdown")
    sched_violations = [m for rule, m in head.violations if rule == "schedule"]
    v.checks.append(
        Check(
            f"{sched_tag} tag on {'/'.join(policy.get('schedule', {}).get('environments', []))} compute",
            not sched_violations,
            f"{plural(head.schedule_checked, 'resource')} checked"
            if not sched_violations
            else "; ".join(sched_violations),
        )
    )
    cap_violations = [m for rule, m in head.violations if rule == "log-cap"]
    v.checks.append(
        Check(
            "Log Analytics daily cap",
            not cap_violations,
            f"{plural(head.log_workspaces, 'workspace')} checked" if not cap_violations else "; ".join(cap_violations),
        )
    )
    v.checks.append(
        Check(
            f"Monthly estimate within budget ({money(budget)} {cur})",
            head.total <= budget,
            f"{money(head.total)} {cur} ({head.total / budget:.0%} of budget)",
        )
    )
    if v.baseline:
        v.checks.append(
            Check(
                f"Increase at most {money(limit)} {cur}/month",
                True,
                "skipped: the base has no priced resources (first estimate); the budget rule applies instead",
            )
        )
    else:
        v.checks.append(
            Check(
                f"Increase at most {money(limit)} {cur}/month",
                v.increase <= limit,
                f"{money(v.increase, sign=True)} {cur}/month",
            )
        )
    return v


def _rows(verdict: Verdict) -> list[tuple[str, float, float, str]]:
    base, head = verdict.base.by_address(), verdict.head.by_address()
    basis: dict[str, list[str]] = {}
    for i in verdict.head.items:
        basis.setdefault(i.address, []).append(f"{i.component} {i.sku}: {i.basis}")
    rows = []
    for addr in sorted(set(base) | set(head)):
        b, h = base.get(addr, 0.0), head.get(addr, 0.0)
        rows.append((addr, b, h, "; ".join(basis.get(addr, ["removed"]))))
    return rows


def markdown(verdict: Verdict, base_label: str, head_label: str, snapshot_label: str) -> str:
    cur = verdict.head.currency
    status = "PASSED" if verdict.passed else "BLOCKED"
    lines = [
        f"## Cost estimate: {status}",
        "",
        f"| | Monthly ({cur}) |",
        "|---|---:|",
        f"| Base: {base_label} | {money(verdict.base.total)} |",
        f"| This change: {head_label} | {money(verdict.head.total)} |",
        f"| **Difference** | **{money(verdict.increase, sign=True)}** |",
        f"| Budget (`monthly_budget`) | {money(float(verdict.policy['monthly_budget']))} |",
        "",
        "| Check | Result | Detail |",
        "|---|---|---|",
    ]
    for c in verdict.checks:
        detail = c.detail.replace("|", "\\|")
        lines.append(f"| {c.name} | {'PASS' if c.passed else 'FAIL'} | {detail} |")

    changed = [r for r in _rows(verdict) if abs(r[2] - r[1]) >= 0.005]
    lines += ["", "### What changed", ""]
    if changed:
        lines += ["| Resource | Base | Head | Change | Basis |", "|---|---:|---:|---:|---|"]
        for addr, b, h, basis in changed:
            lines.append(f"| `{addr}` | {money(b)} | {money(h)} | {money(h - b, sign=True)} | {basis} |")
    else:
        lines.append("No change to priced resources.")

    head = verdict.head
    lines += [
        "",
        "<details><summary>All priced line items (head)</summary>",
        "",
        f"| Resource | Component | SKU | Meter | Unit price | Quantity | Monthly ({cur}) | Always on |",
        "|---|---|---|---|---:|---:|---:|---:|",
    ]
    for i in head.items:
        lines.append(
            f"| `{i.address}` | {i.component} | {i.sku} | {i.meter} | {i.unit_price:g} | "
            f"{i.quantity:g} {i.unit} | {money(i.monthly)} | {money(i.always_on_monthly)} |"
        )
    lines += [
        f"| **Total** | | | | | | **{money(head.total)}** | **{money(head.always_on_total)}** |",
        "",
        "</details>",
        "",
        f"Not priced: {plural(len(head.no_direct_charge), 'resource')} with no direct charge"
        + (
            f"; usage-based, not estimated: {', '.join(f'`{a}` ({w})' for a, w in head.usage_based.items())}"
            if head.usage_based
            else ""
        )
        + (
            f"; unknown to the estimator: {', '.join(f'`{a}`' for a in head.unknown_types)}"
            if head.unknown_types
            else ""
        )
        + ".",
        "",
        f"Prices: {snapshot_label}. VM compute uses the hours allowed by the auto-shutdown tag; "
        "disks bill all month. Log Analytics is the upper bound at the daily cap. "
        "Not included: data transfer, disk operations, Automation job minutes, taxes and discounts.",
    ]
    return "\n".join(lines) + "\n"
