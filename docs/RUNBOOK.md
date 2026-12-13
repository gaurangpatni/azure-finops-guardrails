# Runbook: run the checks, watch the cost gate block a change, deploy to Azure

This guide takes you from nothing to a cost gate on your own pull requests and, if you want, the guardrails running on Azure. You need no prior knowledge of Terraform, Azure or GitHub Actions: every step says **what to do**, **what it does** and **what you should see**.

**Time:** about 30 minutes for Part A, 15 minutes for Part B, about 1.5 hours for Part C.
**Cost:** Parts A and B are free. Part C creates paid Azure resources: read [C0](#c0-cost-warning) first and run the [teardown](#teardown) the same day.

## Contents

| Part | What you do | Where | Time |
|---|---|---|---|
| [Before you start](#before-you-start) | Check you have the accounts and tools | Browser | 5 min |
| [A](#part-a-run-every-check-locally) | Run the cost estimate, the gate self-test and the other checks | Your computer or GitHub Codespaces | 30 min |
| [B](#part-b-see-the-cost-gate-block-a-pull-request) | Protect `main`, then watch the cost gate pass one change and block another | GitHub | 15 min |
| [C](#part-c-deploy-to-azure-from-scratch-with-cloud-shell) | Deploy budgets, policy, the start/stop runbook and the reports | Azure Cloud Shell | 1.5 h |
| [Teardown](#teardown) | Delete everything Part C created | Azure Cloud Shell | 10 min |
| [Troubleshooting](#troubleshooting) | If a step does not show what it should |  |  |

## How the pieces fit

```text
 On every pull request (Parts A and B)             On Azure (Part C)
 ─────────────────────────────────────             ─────────────────
 Terraform of the pull request ─┐                  Budgets + cost anomaly alert ──► email
 Terraform of main ─────────────┼─► priced from    Azure Policy: cost tags required and inherited
                                │   the committed  Automation runbook, every hour:
                                │   price snapshot   VMs tagged auto-shutdown ──► stopped off-hours
                                ▼                  Orphaned-resource report (Resource Graph)
 Cost difference in the job summary                Log Analytics daily cap
 FinOps gate: over budget, +150 EUR, or untagged compute ──► pull request blocked
```

The left side runs on every pull request with no Azure account: the price comes from a price list saved in the repository, so the estimate is the same each time. The right side is what Part C deploys; it catches what a pull request cannot see, such as spending that grows after a change is merged.

**Words you'll meet**

| Word | Meaning |
|---|---|
| Terraform | Code that describes Azure resources; a pull request that changes it changes what gets deployed |
| Cost gate (FinOps gate) | The final CI check. It turns red when a change is over budget, adds too much cost, or adds compute without cost tags |
| Price snapshot | A saved copy of Azure's public price list in the repository, so the estimate needs no Azure login |
| `auto-shutdown` tag | A label on a VM such as `weekdays-19-08`: the runbook stops the VM outside those hours |
| Dry run | The runbook reports what it would stop, without stopping anything |
| Required check | A check GitHub insists on before a pull request can be merged (Part B) |


## Before you start

| Part | You need | Costs money? |
|---|---|---|
| A | Linux, WSL or GitHub Codespaces; Python 3.13; git; internet for package installs | No |
| B | A GitHub account and this repository on it | No |
| C | An Azure subscription where you are **Owner** (the code creates role definitions, role and policy assignments), Azure Cloud Shell | **Yes** |

> Part C was **not executed** by this repository's CI or by its author. CI checks the same code with `terraform validate`, `terraform test` against a mocked provider, TFLint and Checkov, and tests the runbook and the reports with mocked Azure calls and sample data. Treat part C as a tested-in-review procedure, read each command before running it, and keep the teardown step.

## Part A. Run every check locally

### A1. Get the code and a virtual environment

```bash
git clone https://github.com/gaurangpatni/azure-finops-guardrails.git
cd azure-finops-guardrails
python3 -m venv .venv
source .venv/bin/activate
pip install --require-hashes -r config/requirements.txt
```

`--require-hashes` makes pip refuse any package whose file does not match the hash in `config/requirements.txt`.

### A2. Unit tests

```bash
bash scripts/unit-tests.sh
```

Expected last line: `[PASS] Unit tests: 115 tests, 0 failures`. The tests cover the Terraform reader, the cost model, the gate rules, the start/stop runbook (Azure calls mocked) and the orphan report.

### A3. The cost estimate for this repository

```bash
python3 scripts/cost_estimate.py --head infra
```

You get a Markdown report (also in `reports/cost/cost-report.md`) that starts like this, with no base given:

```text
## Cost estimate: PASSED
| This change: working tree | 231.42 |
...
| Monthly estimate within budget (500.00 EUR) | PASS | 231.42 EUR (46% of budget) |
| Increase at most 150.00 EUR/month | PASS | skipped: the base has no priced resources (first estimate); ...
```

The numbers are list prices from `pricing/azure-retail-prices-2026-12-05.json`. The table "All priced line items" shows the always-on total too (437.34 EUR): the difference is the runners' compute while `auto-shutdown=weekdays-19-08` keeps them deallocated.

### A4. The cost gate self-test

```bash
bash scripts/cost-self-test.sh
```

Six cases, each must end the way it is meant to:

```text
[PASS] first-pull-request: exit 0, ...
[PASS] no-change: exit 0, ...
[PASS] batch-pool: exit 1, ...
[PASS] untagged-disk: exit 1, ...
[PASS] no-auto-shutdown-tag: exit 1, ...
[PASS] first-pull-request-git: exit 0, base 1a2b3c4 has no infra/, baseline
```

The last case builds a throwaway git repository whose first commit holds only `README.md` and `LICENSE` (what GitHub creates) and runs `scripts/cost-gate.sh` against it, the same way CI handles this repository's first pull request.

### A5. The orphaned-resource report on sample data

```bash
bash scripts/orphan-report.sh
cat reports/orphans/orphan-report.md
```

The samples in `orphans/samples/` are synthetic results in the shape `az graph query --output json` returns. The report prices each finding from the snapshot and marks what it cannot price.

### A6. Infrastructure checks (Terraform, TFLint, Checkov)

```bash
bash scripts/install-tools.sh terraform tflint checkov
export PATH="$PWD/.tools/bin:$PATH"
bash scripts/gate-iac.sh
```

This runs `terraform fmt -check`, `init -backend=false`, `validate` and `terraform test` in `infra/` and each module (34 test runs, mocked provider, no login), validates the self-test fixtures as Terraform, then TFLint and Checkov. If `releases.hashicorp.com` is blocked where you are, install OpenTofu and run `TERRAFORM=tofu bash scripts/gate-iac.sh`.

### A7. Lint

```bash
bash scripts/install-tools.sh shellcheck actionlint
bash scripts/lint.sh
```

Ruff (and a Python 3.10 check of the runbook), ShellCheck, actionlint, and `scripts/check_files.py` (file count and size limits, allowed dot files, YAML/JSON parse, Markdown links, wording, SVG rules).

### A8. Diagrams (only if you change them)

```bash
python3 docs/diagrams/build_diagrams.py
```

## Part B. See the cost gate block a pull request

### B1. Protect `main`: make FinOps gate a required check (once)

Every change to `main` then goes through a pull request, and the pull request can only be merged when **FinOps gate** is green.

1. Make sure CI has run at least once on `main` (the **Actions** tab shows a green run). GitHub only offers checks it has seen.
2. **Settings > Rules > Rulesets > New ruleset > New branch ruleset.**
3. Name: `protect-main`. Enforcement status: **Active**. Target branches: **Add target > Include default branch**. Leave **Restrict deletions** and **Block force pushes** ticked.
4. Tick **Require a pull request before merging** and **Require status checks to pass**. Under the latter click **Add checks**, type `FinOps gate` and select it.
5. **Create**.

**Expected:** the ruleset is listed as Active; a pull request cannot be merged unless `FinOps gate` passed.

### B2. A change that passes

1. Open `infra/variables.tf` on GitHub and click the pencil icon.
2. In `variable "runner_size"` change `default     = "Standard_D4s_v5"` to `default     = "Standard_D8s_v5"`.
3. Click **Commit changes**, choose **Create a new branch**, name it `bigger-runners`, then **Propose changes** and **Create pull request**.
4. Wait for the checks. Click **Details** next to **Cost estimate and gate**, then **Summary** at the top left. The table shows:

| | Monthly (EUR) |
|---|---:|
| Base | 231.42 |
| This change | 331.60 |
| **Difference** | **+100.18** |

All checks pass: the increase is below 150 EUR and the total below the 500 EUR budget. Close this pull request without merging.

### B3. A change the gate blocks

1. Edit `infra/variables.tf` again on a new branch `more-runners`.
2. In `variable "runner_count"` change `default     = 2` to `default     = 6`.
3. Create the pull request as in B2.
4. **Cost estimate and gate** fails, and so does **FinOps gate**. The job summary shows why:

| Check | Result | Detail |
|---|---|---|
| Monthly estimate within budget (500.00 EUR) | FAIL | 528.46 EUR (106% of budget) |
| Increase at most 150.00 EUR/month | FAIL | +297.04 EUR/month |

5. The **Merge** button stays blocked because of the ruleset from B1. Close the pull request and delete the branch.

Other things to try on a branch: remove the line `"auto-shutdown" = var.auto_shutdown` from `infra/modules/sim-environment/main.tf` (the auto-shutdown check fails and the increase check sees the runners priced for 730 hours), or delete the `tags = ...` line of `azurerm_managed_disk.scenario_data` (the required-tags check fails).

## Part C. Deploy to Azure from scratch with Cloud Shell

### C0. Cost warning

At the 2026-12-05 list prices in the snapshot, this environment is estimated at **231.42 EUR a month** with the runners on their weekday schedule, or **437.34 EUR a month** if they run all the time (for example while the runbook is still in dry run). Disks, the Log Analytics ingestion up to the daily cap and the rest bill whether the VMs run or not. For a short trial, apply, look around for an hour, and run the [teardown](#teardown) the same day. Prices in your currency and agreement may differ.

### C1. Open Cloud Shell and pick the subscription

1. Sign in to the Azure portal and click the Cloud Shell icon (`>_`) in the top bar. Choose **Bash**.
2. List your subscriptions and select the one to use:

```bash
az account list --query "[].{name:name, id:id}" -o table
az account set --subscription "<subscription name or id>"
export ARM_SUBSCRIPTION_ID="$(az account show --query id -o tsv)"
```

3. Register the resource providers and the encryption-at-host feature the runners use (each command can take a few minutes; running it twice is harmless):

```bash
for ns in Microsoft.Compute Microsoft.Network Microsoft.Automation Microsoft.OperationalInsights \
          Microsoft.Insights Microsoft.Consumption Microsoft.CostManagement Microsoft.PolicyInsights; do
  az provider register --namespace "$ns"
done
az feature register --namespace Microsoft.Compute --name EncryptionAtHost
az feature show --namespace Microsoft.Compute --name EncryptionAtHost --query properties.state -o tsv   # wait for Registered
az provider register --namespace Microsoft.Compute
```

### C2. Get the code and the inputs

```bash
git clone https://github.com/gaurangpatni/azure-finops-guardrails.git
cd azure-finops-guardrails
ssh-keygen -t ed25519 -f ~/.ssh/sim-runner -N ""      # key for the runners' admin user
cp infra/dev.tfvars.example infra/dev.tfvars
```

Edit `infra/dev.tfvars` with `code infra/dev.tfvars`:

- `admin_ssh_public_key`: paste the output of `cat ~/.ssh/sim-runner.pub`.
- `budget_contact_emails`: your email address.
- Leave `start_stop_dry_run = true`.
- If the subscription already has a cost anomaly alert, set `anomaly_alert_enabled = false`.

### C3. Check the cost before you apply

```bash
python3 -m pip install --user --require-hashes -r config/requirements.txt
python3 scripts/cost_estimate.py --head infra --var-file infra/dev.tfvars
```

The same report as in A3, now with your variable values.

### C4. Terraform apply

```bash
cd infra
terraform version          # needs 1.9 or later
terraform init
terraform plan -var-file=dev.tfvars -out=tfplan
terraform apply tfplan
cd ..
```

Read the plan before applying: it creates one resource group with two VMs, disks, a network, a Log Analytics workspace, a data collection rule, an Automation account with a runbook, a custom role and its assignment, a budget, an action group, a cost anomaly alert, and policy definitions and assignments at subscription scope. Apply takes about 10 minutes.

### C5. The start/stop runbook in dry run

The runbook is scheduled every hour at :05 and starts in dry run. Look at what it would do, either from Cloud Shell with your own login:

```bash
python3 automation/start_stop.py --dry-run
```

or in the portal: **Automation accounts**, `aa-sim-dev-gwc-startstop`, **Runbooks**, `start-stop-by-tag`, **Start**, then the job's **Output** tab. A line per tagged resource shows its local time, power state, the action (`stop`, `start` or `none`), the reason and `dry run: would stop`. The last line is a JSON summary.

After a few hourly jobs look right, switch dry run off:

```bash
sed -i 's/^start_stop_dry_run = true/start_stop_dry_run = false/' infra/dev.tfvars
terraform -chdir=infra apply -var-file=dev.tfvars
```

After 19:05 Berlin time on a weekday (or any time at the weekend) check that the runners are deallocated:

```bash
az vm list -d -g rg-sim-dev-gwc --query "[].{name:name, power:powerState}" -o table
```

To keep one runner up for a long simulation run, tag it: `az tag update --resource-id <vm id> --operation merge --tags auto-shutdown-skip-until=2026-12-31`.

### C6. Budgets, anomaly alert and policy

- **Cost Management**, **Budgets**, scope `rg-sim-dev-gwc`: budget `budget-sim-dev-gwc` with 500 and five alert conditions (actual 50, 80, 100 %, forecast 80, 100 %).
- **Cost Management**, **Cost alerts**, **Anomaly alerts**: `anomaly-sim-dev-gwc`.
- Policy compliance (evaluation can take up to 30 minutes after assignment):

```bash
az policy state summarize --query "policyAssignments[].{assignment:policyAssignmentId, noncompliant:results.nonCompliantResources}" -o table
```

- Existing resources get inherited tags only through a remediation task, for example:

```bash
az policy remediation create --name inherit-owner \
  --policy-assignment sim-dev-gwc-inherit-owner --resource-group rg-sim-dev-gwc
```

### C7. The orphaned-resource report, live

```bash
az extension add --name resource-graph
python3 scripts/orphan_report.py --live
cat reports/orphans/orphan-report.md
```

It runs the six queries from `orphans/queries.yaml` over every subscription your login can read and writes Markdown and CSV. Review each finding with its owner before deleting anything: an unattached disk or an old snapshot may be a deliberate backup.

## Teardown

```bash
terraform -chdir=infra destroy -var-file=dev.tfvars
az group show -n rg-sim-dev-gwc 2>/dev/null || echo "resource group deleted"
```

This also removes the subscription-scope policy assignments and definitions, the anomaly alert and the custom role. Check **Cost Management** the next day: usage up to the teardown is still billed.

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `Cost estimate and gate` fails with "no price for ... in germanywestcentral" | A VM size, disk tier or region that is not in the price snapshot | Add a query for it to the snapshot's `queries`, run `python3 scripts/cost_estimate.py --refresh`, point `price_snapshot` in `config/cost-policy.yaml` at the new file |
| "... is only known after apply; the estimator needs a value from code" | A priced attribute (size, disk size, count) comes from another resource or a data source | Use a variable or a literal for sizing attributes |
| "function X() is not supported by the estimator" | An HCL function outside the supported list in `finops/hcl_resources.py` | Use a supported function, or add one with a unit test |
| The cost report says "none (... is not in the fetched history)" | The base commit was force-pushed away | Re-run the job; the report is absolute for that run |
| `FinOps gate` is not offered in the ruleset | The workflow has not run yet | Push any commit or run the workflow by hand (**Actions**, **ci**, **Run workflow**), then add the check |
| `terraform apply`: `EncryptionAtHost` not enabled | Feature not registered | C1 step 3, wait for `Registered`, run `az provider register --namespace Microsoft.Compute` again |
| `terraform apply`: authorization failed on role or policy assignment | You are Contributor, not Owner | Ask for Owner (or User Access Administrator in addition) on the subscription |
| Runbook job fails with `ModuleNotFoundError: zoneinfo` or a runtime error | Runbook not on the Python 3.10 runtime environment | Check `python-3-10` under **Runtime Environments** and that the runbook uses it |
| Runbook output: HTTP 403 on deallocate | Role assignment not yet effective, or the VM is in another resource group | Wait 10 minutes; add that resource group to `target_scopes` |
| Remediation of an inherit-tag assignment fails with an authorization error | The identity has Tag Contributor, the definition lists Contributor | Assign Contributor to that assignment's identity on the subscription, or tag the resources directly |
| Budget creation fails: start date | The budget start date must be the first of the current month | Re-run apply; the module computes it from the plan time |
