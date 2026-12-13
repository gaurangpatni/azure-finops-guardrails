"""Start/stop runbook: schedule rules, time zones, actions, Azure calls (mocked)."""

from __future__ import annotations

import datetime as dt
import io
import json
from pathlib import Path

import pytest

from automation import start_stop as ss

UTC = dt.UTC
RUNBOOK = Path(ss.__file__)


def vm(tag="weekdays-19-08", power="PowerState/running", **extra_tags):
    return {
        "id": "/subscriptions/0/resourceGroups/rg-sim-dev-gwc/providers/Microsoft.Compute/virtualMachines/vm-1",
        "name": "vm-1",
        "type": "microsoft.compute/virtualmachines",
        "tags": {"auto-shutdown": tag, **extra_tags},
        "vmPowerState": power,
    }


def at(text: str) -> dt.datetime:
    return dt.datetime.fromisoformat(text).replace(tzinfo=UTC)


# -- tag parsing and windows ---------------------------------------------------


@pytest.mark.parametrize(
    ("value", "want"),
    [
        ("weekdays-19-08", ss.Schedule("weekdays", 19, 8)),
        ("DAILY-20-07", ss.Schedule("daily", 20, 7)),
        ("never", None),
        (" never ", None),
    ],
)
def test_parse_schedule(value, want):
    assert ss.parse_schedule(value) == want


@pytest.mark.parametrize(
    "value", ["", "weekends-19-08", "weekdays-7-8", "weekdays-24-08", "daily-08-08", "weekdays-19"]
)
def test_parse_schedule_rejects(value):
    with pytest.raises(ValueError):
        ss.parse_schedule(value)


@pytest.mark.parametrize(
    ("local", "running"),
    [
        ("2026-12-07 07:59", False),
        ("2026-12-07 08:00", True),
        ("2026-12-07 18:59", True),
        ("2026-12-07 19:00", False),
        ("2026-12-11 18:30", True),
        ("2026-12-12 10:00", False),
        ("2026-12-13 10:00", False),
    ],
)
def test_weekday_window(local, running):
    assert ss.Schedule("weekdays", 19, 8).running(dt.datetime.fromisoformat(local)) is running


@pytest.mark.parametrize(
    ("local", "running"),
    # weekdays-02-14: runs 14:00 to 02:00 next morning, windows start Monday to Friday.
    [
        ("2026-12-11 23:00", True),
        ("2026-12-12 01:30", True),
        ("2026-12-12 15:00", False),
        ("2026-12-14 01:00", False),
        ("2026-12-14 14:00", True),
        ("2026-12-14 03:00", False),
    ],
)
def test_window_across_midnight(local, running):
    assert ss.Schedule("weekdays", 2, 14).running(dt.datetime.fromisoformat(local)) is running


# -- decisions -----------------------------------------------------------------


def test_stops_running_vm_after_hours_by_deallocating():
    d = ss.decide(vm(), at("2026-12-07 18:05"), "Europe/Berlin")  # 19:05 in Berlin (CET)
    assert (d.action, d.local_time) == ("stop", "Mon 2026-12-07 19:05")
    assert ss.OPERATIONS[d.type][1] == "deallocate"


def test_stopped_but_still_billed_vm_is_deallocated():
    d = ss.decide(vm(power="PowerState/stopped"), at("2026-12-12 10:00"), "Europe/Berlin")
    assert (d.state, d.action) == ("stopped-billed", "stop")


def test_starts_only_in_the_start_hour():
    stopped = vm(power="PowerState/deallocated")
    assert ss.decide(stopped, at("2026-12-07 07:05"), "Europe/Berlin").action == "start"  # 08:05 CET
    later = ss.decide(stopped, at("2026-12-07 10:05"), "Europe/Berlin")
    assert later.action == "none" and "past the start hour" in later.reason


def test_daylight_saving_time_moves_the_utc_start():
    stopped = vm(power="PowerState/deallocated")
    # Monday 30 March 2026, first weekday of summer time: 08:05 CEST is 06:05 UTC.
    assert ss.decide(stopped, at("2026-03-30 06:05"), "Europe/Berlin").action == "start"
    assert ss.decide(stopped, at("2026-03-30 07:05"), "Europe/Berlin").action == "none"


def test_time_zone_tag_overrides_default():
    stopped = vm(power="PowerState/deallocated", **{"auto-shutdown-tz": "America/New_York"})
    d = ss.decide(stopped, at("2026-12-07 13:05"), "Europe/Berlin")  # 08:05 in New York
    assert (d.action, d.timezone) == ("start", "America/New_York")


def test_no_action_cases():
    now = at("2026-12-07 20:05")
    assert ss.decide(vm(tag="never"), now, "UTC").reason == "opted out (never)"
    assert ss.decide(vm(power="PowerState/deallocated"), now, "UTC").reason.endswith("already stopped")
    assert ss.decide(vm(power="PowerState/starting"), now, "UTC").action == "none"
    assert "invalid auto-shutdown tag" in ss.decide(vm(tag="sometimes"), now, "UTC").reason
    assert "unknown time zone" in ss.decide(vm(**{"auto-shutdown-tz": "Mars/Base"}), now, "UTC").reason


def test_skip_until_tag():
    keep = vm(**{"auto-shutdown-skip-until": "2026-12-08"})
    assert ss.decide(keep, at("2026-12-08 21:00"), "UTC").action == "none"
    assert ss.decide(keep, at("2026-12-09 21:00"), "UTC").action == "stop"
    bad = vm(**{"auto-shutdown-skip-until": "next week"})
    assert "invalid auto-shutdown-skip-until" in ss.decide(bad, at("2026-12-09 21:00"), "UTC").reason


def test_aks_and_postgres_states():
    aks = {
        "id": "/x/aks",
        "name": "aks",
        "type": "microsoft.containerservice/managedclusters",
        "tags": {"auto-shutdown": "daily-20-07"},
        "aksPowerState": "Running",
    }
    pg = {
        "id": "/x/pg",
        "name": "pg",
        "type": "microsoft.dbforpostgresql/flexibleservers",
        "tags": {"auto-shutdown": "daily-20-07"},
        "pgState": "Stopped",
    }
    assert ss.decide(aks, at("2026-12-07 22:00"), "UTC").action == "stop"
    assert ss.decide(pg, at("2026-12-07 07:30"), "UTC").action == "start"


# -- execution with a mocked Azure client --------------------------------------


class FakeClient:
    def __init__(self, resources, fail_on=()):
        self.resources, self.fail_on, self.calls, self.queries = resources, set(fail_on), [], []

    def query(self, kql, subscriptions=None):
        self.queries.append((kql, subscriptions))
        return self.resources

    def operate(self, resource_id, rtype, action):
        if resource_id in self.fail_on:
            raise RuntimeError("HTTP 403: AuthorizationFailed")
        self.calls.append((resource_id, rtype, action))
        return 202


def test_dry_run_changes_nothing():
    client = FakeClient([vm()])
    results = ss.execute(ss.plan(client.resources, at("2026-12-07 20:05"), "UTC"), client, dry_run=True)
    assert client.calls == [] and results[0]["outcome"] == "dry run: would stop"


def test_apply_calls_azure_and_survives_one_failure():
    other = vm() | {"id": "/x/vm-2", "name": "vm-2"}
    client = FakeClient([vm(), other], fail_on={vm()["id"]})
    results = ss.execute(ss.plan(client.resources, at("2026-12-07 20:05"), "UTC"), client, dry_run=False)
    assert client.calls == [("/x/vm-2", "microsoft.compute/virtualmachines", "stop")]
    assert results[0]["outcome"].startswith("FAILED") and results[1]["outcome"] == "stop requested (HTTP 202)"


def test_main_defaults_to_dry_run(capsys):
    client = FakeClient([vm()])
    assert ss.main(["--now", "2026-12-07T20:05:00Z", "--timezone", "UTC"], client=client) == 0
    out = capsys.readouterr().out.strip().splitlines()
    assert json.loads(out[-1]) == {
        "dry_run": True,
        "evaluated_at": "2026-12-07T20:05:00+00:00",
        "stop": 1,
        "start": 0,
        "failed": 0,
    }
    assert client.calls == []
    assert "isnotempty(tags['auto-shutdown'])" in client.queries[0][0]


def test_main_apply_exit_code_on_failure():
    client = FakeClient([vm()], fail_on={vm()["id"]})
    assert ss.main(["--apply", "--now", "2026-12-07T20:05:00Z"], client=client) == 1


def test_terraform_sets_exactly_these_lines():
    text = RUNBOOK.read_text(encoding="utf-8")
    assert text.count("DRY_RUN = True  # set by Terraform") == 1
    assert text.count('DEFAULT_TIMEZONE = "Europe/Berlin"  # set by Terraform') == 1
    module = (RUNBOOK.parent.parent / "infra/modules/start-stop/main.tf").read_text(encoding="utf-8")
    assert 'dry_run_line = "DRY_RUN = True  # set by Terraform"' in module


def test_runbook_uses_only_the_standard_library():
    import ast
    import sys

    tree = ast.parse(RUNBOOK.read_text(encoding="utf-8"))
    names = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    names |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    assert names <= sys.stdlib_module_names


# -- HTTP layer (urllib mocked) --------------------------------------------------


class FakeResponse(io.BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_arm_client_pages_and_operation_urls(monkeypatch):
    requests = []
    pages = [{"data": [{"id": "a"}], "$skipToken": "t1"}, {"data": [{"id": "b"}]}, {}]

    def fake_urlopen(req, timeout):
        requests.append((req.get_method(), req.full_url, json.loads(req.data or b"null"), dict(req.headers)))
        return FakeResponse(json.dumps(pages.pop(0)).encode())

    monkeypatch.setattr(ss.urllib.request, "urlopen", fake_urlopen)
    client = ss.ArmClient("token-123")
    assert client.query("resources", ["sub-1"]) == [{"id": "a"}, {"id": "b"}]
    assert requests[1][2]["options"]["$skipToken"] == "t1"
    assert requests[0][2]["subscriptions"] == ["sub-1"]
    assert requests[0][3]["Authorization"] == "Bearer token-123"
    client.operate("/subscriptions/0/rg/vm-1", "microsoft.compute/virtualmachines", "stop")
    assert requests[2][:2] == (
        "POST",
        "https://management.azure.com/subscriptions/0/rg/vm-1/deallocate?api-version=2024-07-01",
    )


def test_token_from_automation_managed_identity(monkeypatch):
    seen = {}

    def fake_urlopen(req, timeout):
        seen["url"], seen["headers"] = req.full_url, dict(req.headers)
        return FakeResponse(json.dumps({"access_token": "mi-token"}).encode())

    monkeypatch.setenv("IDENTITY_ENDPOINT", "http://127.0.0.1:40342/metadata/identity/oauth2/token")
    monkeypatch.setenv("IDENTITY_HEADER", "secret-header")
    monkeypatch.setattr(ss.urllib.request, "urlopen", fake_urlopen)
    assert ss.get_token() == "mi-token"
    assert seen["url"].endswith("?resource=https%3A%2F%2Fmanagement.azure.com%2F")
    assert seen["headers"]["X-identity-header"] == "secret-header"
