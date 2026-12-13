## What changes

<!-- One or two sentences. Workload, guardrail, runbook, or pipeline? -->

## Why

<!-- Ticket, request or cost finding this answers. -->

## Cost checklist

- [ ] All checks green, including **FinOps gate** (it is the required check)
- [ ] I read the **Cost estimate** table in the job summary of the `Cost estimate and gate` job, and the difference is what I expect
- [ ] New priced resources carry `cost-center`, `owner` and `environment` tags
- [ ] New dev/test compute has an `auto-shutdown` tag (`weekdays-HH-HH`, `daily-HH-HH`, or `never` with the reason written here)
- [ ] If this changes `config/cost-policy.yaml` (budget or increase limit), the reason is written here and the budget in `infra/variables.tf` matches
- [ ] New Log Analytics workspaces have a daily cap
- [ ] Docs updated (README, runbook, ADR if a design decision changed)
