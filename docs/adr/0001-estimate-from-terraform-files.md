# 0001. Estimate cost from the Terraform files, with a small estimator of our own

- Status: accepted
- Date: 2026-12-05

## Context

Every pull request should show what the change will cost per month before it is merged. CI must be free, need no secrets and give the same answer on every run. There is no Azure subscription, so `terraform plan` against the real provider is not possible: azurerm needs credentials to plan.

Options considered:

| Option | Why not (here) |
|---|---|
| Infracost | Needs an API key (a secret) and sends the configuration to a service for pricing. |
| `terraform plan` + `terraform show -json` | azurerm cannot plan without Azure credentials; `mock_provider` only exists inside `terraform test`, which does not export the plan. |
| Azure pricing calculator by hand | Not repeatable, not reviewable, not in the pull request. |
| Read the `.tf` files and price them ourselves | Chosen. |

## Decision

`finops/hcl_resources.py` parses the Terraform with python-hcl2 and evaluates the part of the expression language that sizing and tagging use: literals, string templates, `var.*`, `local.*`, `count.index`, `each.*`, object and tuple literals, arithmetic, conditionals and a list of common functions (`merge`, `lookup`, `concat`, `format` ...). Local modules are followed with their inputs, `count` and `for_each`. Values that only exist after apply (resource IDs, data sources) become `UNKNOWN`.

`finops/estimate.py` maps each priced resource type to Retail Prices API meters:

| Resource | Meter | Quantity |
|---|---|---|
| `azurerm_linux_virtual_machine` | VM size, Linux, pay-as-you-go | hours allowed by the `auto-shutdown` tag (730 h without one) |
| its `os_disk` and every `azurerm_managed_disk` | disk tier from type and size (e.g. Premium 128 GiB = P10 LRS) | 1 month |
| `azurerm_public_ip` | Standard IPv4 static | 730 h |
| `azurerm_service_plan` | Premium v3 Linux | 730 h x workers |
| `azurerm_log_analytics_workspace` | Analytics Logs ingestion | daily cap x 30.4 days (upper bound) |

Resources with no charge of their own (networks, NICs, budgets, policies, role assignments ...) are counted and listed; usage-based ones (the Automation account's job minutes) are named as not estimated; resource types the estimator does not know are listed in the report, not hidden.

## Why

- No credentials, no network, no service: the base and head estimates are reproducible on a laptop and in CI.
- Works on the base branch even when it has no Terraform at all (the repository's first pull request): an empty directory has no resources.
- Loud failure: a priced attribute the evaluator cannot resolve (an unsupported function, a size from a data source, a `count` known only after apply) is an error that fails the gate, never a silent zero.
- Small and reviewable: a few hundred lines of Python with unit tests, instead of a black box.

## Consequences

- The evaluator covers a subset of HCL. `for` expressions, splats, `dynamic` blocks in priced resources, registry modules and `templatefile` are not supported; the error message names the file and attribute. Extending it is a code change with a test.
- Only the meters in the price snapshot can be priced (Linux VMs, managed disks, Standard public IPs, Premium v3 Linux plans, Log Analytics ingestion in germanywestcentral). A new VM size or region needs a snapshot refresh ([ADR 0002](0002-committed-price-snapshot.md)); until then the estimate fails with a message saying so.
- Estimates use list prices. Reservations, savings plans, Azure Hybrid Benefit and enterprise discounts are out of scope, as are data transfer and disk transactions.
- `scheduled_hours()` trusts the tag: if the start/stop runbook is not deployed or is in dry run, real VM hours are higher. The report shows both the scheduled and the always-on total.
