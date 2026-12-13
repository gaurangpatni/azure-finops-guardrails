"""Stop and start Azure resources by their auto-shutdown tag.

Runs as an Azure Automation runbook (Python 3.10 runtime, every hour at :05)
or by hand from Azure Cloud Shell. Standard library only, so the Automation
account needs no Python packages.

Tags read from each resource:

    auto-shutdown             weekdays-19-08  stop at 19:00, start at 08:00, Monday-Friday
                              daily-20-07     stop at 20:00, start at 07:00, every day
                              never           opt out (the reason belongs in review)
    auto-shutdown-tz          IANA time zone, e.g. America/New_York (default: DEFAULT_TIMEZONE)
    auto-shutdown-skip-until  YYYY-MM-DD: leave the resource alone until the end of that day

Rules (see docs/adr/0004-start-stop-as-automation-runbook.md):

  * Outside its running window a resource is stopped, at any hour. VMs are
    deallocated (a VM that is only "stopped" still bills for compute).
  * Inside the window a stopped resource is started only during the start
    hour itself, so a resource someone switched off at lunchtime stays off.
  * Resources in a transitional state (starting, stopping, updating) are left alone.

Supported types: virtual machines, AKS clusters, PostgreSQL flexible servers.

Usage (local, with az login):
    python3 automation/start_stop.py                  # dry run: print the plan
    python3 automation/start_stop.py --apply          # act on the plan
    python3 automation/start_stop.py --now 2026-12-07T18:05:00Z --timezone Europe/Berlin
"""

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

# The next two lines are rewritten by infra/modules/start-stop (Terraform
# replace()); keep their text exactly as it is.
DRY_RUN = True  # set by Terraform
DEFAULT_TIMEZONE = "Europe/Berlin"  # set by Terraform

TAG = "auto-shutdown"
TZ_TAG = "auto-shutdown-tz"
SKIP_TAG = "auto-shutdown-skip-until"

ARM = "https://management.azure.com"
GRAPH_API = "2022-10-01"

# type -> (api-version, stop operation, start operation)
OPERATIONS = {
    "microsoft.compute/virtualmachines": ("2024-07-01", "deallocate", "start"),
    "microsoft.containerservice/managedclusters": ("2024-09-01", "stop", "start"),
    "microsoft.dbforpostgresql/flexibleservers": ("2024-08-01", "stop", "start"),
}

QUERY = """
resources
| where type in~ ('microsoft.compute/virtualmachines',
                  'microsoft.containerservice/managedclusters',
                  'microsoft.dbforpostgresql/flexibleservers')
| where isnotempty(tags['auto-shutdown'])
| project id, name, type = tolower(type), resourceGroup, subscriptionId, tags,
    vmPowerState = tostring(properties.extended.instanceView.powerState.code),
    aksPowerState = tostring(properties.powerState.code),
    pgState = tostring(properties.state)
| order by id asc
"""


# ---------------------------------------------------------------------------
# Schedule rules (pure functions, unit-tested)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Schedule:
    days: str  # "weekdays" or "daily"
    stop_hour: int
    start_hour: int

    def running(self, local: dt.datetime) -> bool:
        """True if the resource should be running at this local time.

        The running window is [start_hour, stop_hour). When start > stop the
        window crosses midnight and belongs to the day it started on.
        """

        def day_allowed(day: dt.date) -> bool:
            return self.days == "daily" or day.weekday() < 5

        h = local.hour
        if self.start_hour < self.stop_hour:
            return day_allowed(local.date()) and self.start_hour <= h < self.stop_hour
        if h >= self.start_hour:
            return day_allowed(local.date())
        if h < self.stop_hour:
            return day_allowed(local.date() - dt.timedelta(days=1))
        return False

    def is_start_hour(self, local: dt.datetime) -> bool:
        return local.hour == self.start_hour and self.running(local)


def parse_schedule(value: str) -> Schedule | None:
    """Parse an auto-shutdown tag value. None means "never". Raises ValueError."""
    text = value.strip().lower()
    if text == "never":
        return None
    parts = text.split("-")
    if len(parts) != 3 or parts[0] not in ("weekdays", "daily"):
        raise ValueError(f"expected weekdays-HH-HH, daily-HH-HH or never, got {value!r}")
    if not (len(parts[1]) == 2 and len(parts[2]) == 2 and parts[1].isdigit() and parts[2].isdigit()):
        raise ValueError(f"hours must be two digits, got {value!r}")
    stop, start = int(parts[1]), int(parts[2])
    if stop > 23 or start > 23:
        raise ValueError(f"hours must be 00-23, got {value!r}")
    if stop == start:
        raise ValueError(f"stop and start hour are the same in {value!r}")
    return Schedule(parts[0], stop, start)


def power_state(resource: dict) -> str:
    """Normalise the power state to running, stopped, stopped-billed or transitional."""
    rtype = resource["type"].lower()
    if rtype == "microsoft.compute/virtualmachines":
        code = (resource.get("vmPowerState") or "").lower()
        return {
            "powerstate/running": "running",
            "powerstate/deallocated": "stopped",
            # Stopped from inside the OS or with "power off": compute still billed.
            "powerstate/stopped": "stopped-billed",
        }.get(code, "transitional")
    if rtype == "microsoft.containerservice/managedclusters":
        code = (resource.get("aksPowerState") or "").lower()
        return {"running": "running", "stopped": "stopped"}.get(code, "transitional")
    if rtype == "microsoft.dbforpostgresql/flexibleservers":
        code = (resource.get("pgState") or "").lower()
        return {"ready": "running", "stopped": "stopped"}.get(code, "transitional")
    return "unsupported"


@dataclass
class Decision:
    id: str
    name: str
    type: str
    schedule: str
    timezone: str
    local_time: str
    state: str
    action: str  # stop, start or none
    reason: str


def decide(resource: dict, now_utc: dt.datetime, default_tz: str) -> Decision:
    tags = {k.lower(): v for k, v in (resource.get("tags") or {}).items()}
    tag = str(tags.get(TAG, ""))
    tz_name = str(tags.get(TZ_TAG) or default_tz)
    state = power_state(resource)

    def result(action: str, reason: str, local: dt.datetime | None = None) -> Decision:
        return Decision(
            id=resource["id"],
            name=resource.get("name", ""),
            type=resource["type"].lower(),
            schedule=tag,
            timezone=tz_name,
            local_time=local.strftime("%a %Y-%m-%d %H:%M") if local else "",
            state=state,
            action=action,
            reason=reason,
        )

    try:
        tz = ZoneInfo(tz_name)
    except (ZoneInfoNotFoundError, ValueError):
        return result("none", f"unknown time zone {tz_name!r} in {TZ_TAG}")
    local = now_utc.astimezone(tz)

    try:
        schedule = parse_schedule(tag)
    except ValueError as err:
        return result("none", f"invalid {TAG} tag: {err}", local)
    if schedule is None:
        return result("none", "opted out (never)", local)

    skip = tags.get(SKIP_TAG)
    if skip:
        try:
            skip_date = dt.date.fromisoformat(str(skip))
        except ValueError:
            return result("none", f"invalid {SKIP_TAG} tag {skip!r} (expected YYYY-MM-DD)", local)
        if local.date() <= skip_date:
            return result("none", f"skipped until end of {skip_date.isoformat()}", local)

    if state in ("unsupported", "transitional"):
        return result("none", f"state is {state}; checked again next hour", local)

    if not schedule.running(local):
        if state in ("running", "stopped-billed"):
            return result("stop", "outside running window", local)
        return result("none", "outside running window, already stopped", local)

    if state == "running":
        return result("none", "inside running window, already running", local)
    if schedule.is_start_hour(local):
        return result("start", f"start hour {schedule.start_hour:02d}:00", local)
    return result("none", "inside running window but past the start hour; left as it is", local)


def plan(resources: list[dict], now_utc: dt.datetime, default_tz: str) -> list[Decision]:
    return [decide(r, now_utc, default_tz) for r in resources]


# ---------------------------------------------------------------------------
# Azure access (mocked in tests)
# ---------------------------------------------------------------------------


def get_token() -> str:
    """Access token for Azure Resource Manager.

    In Azure Automation the system-assigned identity answers on
    IDENTITY_ENDPOINT; elsewhere (Cloud Shell, a laptop) the Azure CLI is used.
    """
    endpoint = os.environ.get("IDENTITY_ENDPOINT")
    header = os.environ.get("IDENTITY_HEADER")
    if endpoint and header:
        url = endpoint + "?" + urllib.parse.urlencode({"resource": ARM + "/"})
        # IDENTITY_ENDPOINT is set by the Automation sandbox, not by a user.
        req = urllib.request.Request(url, headers={"X-IDENTITY-HEADER": header, "Metadata": "True"})  # noqa: S310
        with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
            return json.load(resp)["access_token"]
    out = subprocess.run(  # noqa: S603
        ["az", "account", "get-access-token", "--resource", ARM + "/", "--output", "json"],  # noqa: S607
        check=True,
        capture_output=True,
        text=True,
    )
    return json.loads(out.stdout)["accessToken"]


class ArmClient:
    def __init__(self, token: str):
        self.token = token

    def _request(self, method: str, url: str, body: dict | None = None) -> tuple[int, dict]:
        data = json.dumps(body).encode() if body is not None else b""
        req = urllib.request.Request(  # noqa: S310 (always https://management.azure.com)
            url,
            data=data,
            method=method,
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310 (management.azure.com only)
                raw = resp.read()
                return resp.status, (json.loads(raw) if raw else {})
        except urllib.error.HTTPError as err:
            detail = err.read().decode(errors="replace")[:500]
            raise RuntimeError(f"{method} {url} -> HTTP {err.code}: {detail}") from err

    def query(self, kql: str, subscriptions: list[str] | None = None) -> list[dict]:
        rows: list[dict] = []
        skip_token = None
        while True:
            body: dict = {"query": kql, "options": {"resultFormat": "objectArray"}}
            if subscriptions:
                body["subscriptions"] = subscriptions
            if skip_token:
                body["options"]["$skipToken"] = skip_token
            _, page = self._request(
                "POST", f"{ARM}/providers/Microsoft.ResourceGraph/resources?api-version={GRAPH_API}", body
            )
            rows.extend(page.get("data", []))
            skip_token = page.get("$skipToken")
            if not skip_token:
                return rows

    def operate(self, resource_id: str, rtype: str, action: str) -> int:
        api_version, stop_op, start_op = OPERATIONS[rtype]
        op = stop_op if action == "stop" else start_op
        status, _ = self._request("POST", f"{ARM}{resource_id}/{op}?api-version={api_version}", {})
        return status


def execute(decisions: list[Decision], client, dry_run: bool) -> list[dict]:
    """Carry out stop/start decisions. One failure does not stop the others."""
    results = []
    for d in decisions:
        outcome = "no action"
        if d.action in ("stop", "start"):
            if dry_run:
                outcome = f"dry run: would {d.action}"
            else:
                try:
                    status = client.operate(d.id, d.type, d.action)
                    outcome = f"{d.action} requested (HTTP {status})"
                except RuntimeError as err:
                    outcome = f"FAILED: {err}"
        results.append({**asdict(d), "outcome": outcome})
    return results


def main(argv: list[str] | None = None, client=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true", help="act on the plan (default: DRY_RUN in this file)")
    mode.add_argument("--dry-run", action="store_true", help="only print the plan")
    parser.add_argument("--timezone", default=DEFAULT_TIMEZONE, help="default IANA time zone")
    parser.add_argument("--now", help="evaluate at this UTC time (ISO 8601), for testing")
    parser.add_argument("--subscription", action="append", help="limit to this subscription ID (repeatable)")
    args = parser.parse_args(argv)

    dry_run = True if args.dry_run else (False if args.apply else DRY_RUN)
    now = dt.datetime.fromisoformat(args.now.replace("Z", "+00:00")) if args.now else dt.datetime.now(dt.timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=dt.timezone.utc)

    client = client or ArmClient(get_token())
    resources = client.query(QUERY, args.subscription)
    results = execute(plan(resources, now, args.timezone), client, dry_run)

    print(f"start/stop at {now.isoformat()} - dry run: {dry_run} - {len(results)} tagged resources")
    for r in results:
        print(
            f"  {r['action']:<5} {r['name']:<32} {r['state']:<14} {r['local_time']:<22} {r['reason']} -> {r['outcome']}"
        )
    summary = {
        "dry_run": dry_run,
        "evaluated_at": now.isoformat(),
        "stop": sum(r["action"] == "stop" for r in results),
        "start": sum(r["action"] == "start" for r in results),
        "failed": sum(r["outcome"].startswith("FAILED") for r in results),
    }
    print(json.dumps(summary))
    return 1 if summary["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
