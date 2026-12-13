# 0003. Cost gate rules, the first pull request, and a job summary instead of a PR comment

- Status: accepted
- Date: 2026-12-05

## Context

The estimate is only useful if it can stop a change. The rules must be simple enough to explain in one table, must not block ordinary work, and must handle two awkward cases: the repository's very first pull request (when `main` has only GitHub's README and LICENSE, so the base cost is 0 and the whole environment looks like an "increase"), and pushes to `main`.

## Decision

`scripts/cost-gate.sh` reads the base commit's `infra/` from git history (`actions/checkout` with `fetch-depth: 0`, then `git archive <base> infra`) and runs `scripts/cost_estimate.py` on base and head. `finops/report.py` applies `config/cost-policy.yaml`:

| # | Rule | Fails when |
|---|---|---|
| 1 | Every resource can be read and priced | an expression or price is missing (see ADR 0001) |
| 2 | Required tags | a priced resource or a resource group lacks `cost-center`, `owner` or `environment` |
| 3 | auto-shutdown tag | a VM, AKS cluster or PostgreSQL flexible server in `dev`/`test` has no valid `auto-shutdown` tag (`never` is valid and visible in review) |
| 4 | Log Analytics cap | a workspace has no `daily_quota_gb` |
| 5 | Budget | the head estimate is above `monthly_budget` (500 EUR, the same number as the Terraform budget) |
| 6 | Increase | head minus base is above `max_monthly_increase` (150 EUR) |

**Base selection.** Pull request: `github.event.pull_request.base.sha`. Push to `main`: `github.event.before` (the previous commit). Manual run, a new branch (`before` is all zeros) or a base commit missing from the history: no base, absolute report.

**First pull request.** When the base has no priced resources, rule 6 is skipped and reported as "skipped: first estimate"; rules 1 to 5 still apply. The whole environment is then checked against the budget instead of against an increase limit that was never meant for it. `scripts/cost-self-test.sh` tests this twice: with an empty base directory, and through git with a base commit that holds only `README.md` and `LICENSE`, exactly what GitHub creates.

**VM hours.** A VM is priced for the hours its `auto-shutdown` tag allows. Removing the tag, or setting it to `never`, therefore shows up as a cost increase in the pull request.

**Where the result goes.** The Markdown report goes to `$GITHUB_STEP_SUMMARY` and to the `reports-cost` artifact (30 days). It is not posted as a pull request comment.

## Why

- A job summary needs only `contents: read`. A comment needs `pull-requests: write`, and for pull requests from forks the token is read-only anyway, so comments would need `pull_request_target`, which runs with write access next to untrusted code. Least privilege wins over convenience here.
- Absolute rules (budget, tags) catch slow drift that no single pull request causes; the increase rule catches one large change early. Together they cover both.
- Using the head's estimator, policy and price snapshot for both sides means a pull request is judged by today's rules, and a price refresh never looks like a code change.

## Consequences

- Reviewers open the job summary (one click from the checks list) instead of reading a comment. The pull request template asks them to.
- A pull request may change `config/cost-policy.yaml` and raise its own limits. That change is visible in the diff; protecting `config/` with CODEOWNERS is a next step.
- A deliberate large increase (a new test campaign) needs a reviewed change to the limit, or to be split. There is no override label: a label added after a run does not re-run the workflow unless the `labeled` event type is added.
