# 0004. Tag-based start/stop as an Azure Automation runbook, standard library only

- Status: accepted
- Date: 2026-12-05

## Context

Simulation runners and dev databases are needed on weekdays from 08:00 to 19:00 (55 of 168 hours a week) but run all week. Owners should decide the schedule per resource, in code, and a resource someone deliberately keeps running must not be fought over.

Options considered:

| Option | Why not (here) |
|---|---|
| VM auto-shutdown (`azurerm_dev_test_global_vm_shutdown_schedule`) | Stops only, never starts; VMs only; one schedule object per VM. |
| Azure Functions timer trigger | Needs a storage account, an app plan and a separate code deployment step; more infrastructure than the job itself. |
| Start/Stop VMs v2 (marketplace solution) | A larger deployment (Functions, Logic Apps, storage) configured outside this repository's code. |
| Azure Automation Python runbook | Chosen. |

## Decision

- **Automation account** with a system-assigned identity and local authentication off; a Python 3.10 runtime environment (`azurerm_automation_runtime_environment`, the version Microsoft lists as supported); runbook `start-stop-by-tag`; an hourly schedule at :05 (UTC).
- **Standard library only.** `automation/start_stop.py` calls Azure Resource Manager with `urllib`: a token from the Automation identity endpoint (`IDENTITY_ENDPOINT`, `IDENTITY_HEADER`), one Resource Graph query for every VM, AKS cluster and PostgreSQL flexible server with an `auto-shutdown` tag (with power state), then `deallocate`/`stop`/`start` calls. No Python packages have to be imported into the Automation account (Python 3.10 packages there must be cp310 Linux wheels with all dependencies imported by hand). Outside Azure the same file uses the Azure CLI token, so it runs from Cloud Shell.
- **Tag grammar.** `auto-shutdown = weekdays-19-08 | daily-HH-HH | never` (stop hour, start hour); `auto-shutdown-tz` (IANA zone, default Europe/Berlin, set from Terraform); `auto-shutdown-skip-until = YYYY-MM-DD` to keep a resource alone for a test campaign. The same tag drives the cost estimate (ADR 0001) and the Azure Policy audit (ADR 0005).
- **Rules.** Outside its window a resource is stopped at any hour (VMs are deallocated; a VM that is only "stopped" still bills for compute and is deallocated too). Inside the window a stopped resource is started only during the start hour, so a VM someone switched off at lunchtime stays off. Transitional states are left for the next hour. Time zones use `zoneinfo`, so daylight saving time is handled; a unit test covers the March 2026 change.
- **Dry run first.** `DRY_RUN = True` is the default in the file. Terraform rewrites that one line from `var.dry_run` (and the time zone line from `var.default_timezone`) with `replace()`; a variable validation fails the plan if the lines are missing, and a unit test checks they exist exactly once. Python runbooks only receive positional arguments, so no parameters are needed.
- **Least privilege.** A custom role with nine actions (read, start, deallocate/stop for the three types; no delete, no wildcard), assignable and assigned only on the target resource groups. Resource Graph only returns what the identity can read, so the role assignment is also the scope of the job.

## Why

- One small file, fully unit-tested with the Azure calls mocked (`tests/test_start_stop.py`): schedule windows, overnight windows, weekends, time zones, daylight saving time, skip tags, failures of one resource not stopping the others.
- Runs on the Automation free grant (500 job minutes a month); an hourly job of a few seconds stays far below it.
- The deployment is plain Terraform, checked by `terraform test`.

## Consequences

- App Service plans are not handled: stopping a web app does not stop plan billing, and a plan cannot scale to zero. Scaling plans down out of hours is a next step.
- VM scale sets and AKS node pools with autoscaling are not handled separately; AKS is stopped as a whole cluster.
- A missed hourly run delays a stop by an hour and can skip a start for a day (the safe direction for cost). Engineers can start a VM by hand.
- The runbook has not run in a real Automation account from this repository; the identity endpoint and the Python 3.10 runtime environment are taken from Microsoft's documentation (docs/RUNBOOK.md part C runs it).
