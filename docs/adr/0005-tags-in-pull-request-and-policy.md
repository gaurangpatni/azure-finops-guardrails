# 0005. Cost tags enforced twice: in the pull request and by Azure Policy

- Status: accepted
- Date: 2026-12-05

## Context

Cost allocation needs `cost-center`, `owner` and `environment` on every resource, and the start/stop job needs `auto-shutdown` on dev/test compute. The pull request gate only sees what goes through Terraform; people with portal or CLI access can create resources directly.

## Decision

1. **Pull request** (fast feedback, before anything exists): the cost gate fails when a priced resource or a resource group lacks a required tag, or dev/test compute lacks a valid `auto-shutdown` tag ([ADR 0003](0003-cost-gate-rules.md)).
2. **Azure Policy** (every caller, after deployment), from `infra/modules/tag-policy`:

| Assignment | Definition | Effect |
|---|---|---|
| Require tag X on resource groups (one per tag) | built-in `96670d01-0a4d-4649-9c89-2d3abc0a5025` | deny |
| Inherit tag X from the resource group if missing (one per tag) | built-in `ea3f2387-9b95-492a-a190-fcdc54f7b070` | modify, system-assigned identity |
| Allowed values for the environment tag (dev, test, prod) | custom, mode All | deny |
| Non-production compute needs a valid auto-shutdown tag | custom, mode Indexed, pattern match `weekdays-##-##`, `daily-##-##` or `never` | Audit by default (Deny or Disabled by variable) |

The built-in IDs and effects were checked against `github.com/Azure/azure-policy`, `built-in-policies/policyDefinitions/Tags` (commit `ef6a0f9`, 2026-11-23).

`enforce = false` switches every assignment to report-only for a subscription that already has resources.

## Why

- Requiring tags on resource groups and inheriting them to resources means a team tags one thing, the resource group, and every resource gets the cost tags, also those created in the portal.
- Deny on every resource type would also hit resources that Azure services create on a team's behalf. Resource groups are created by people and pipelines, so the deny sits there and the tags flow down by inheritance. (A service that creates its own resource group, such as AKS with its node resource group, needs the tags passed to it or that group listed in `not_scopes`.)
- The auto-shutdown rule starts in Audit: it shows what is missing without blocking urgent work, and moves to Deny by changing one variable.
- The pull request check and the policy overlap on purpose: one is early feedback on code, the other is the control on the live subscription.

## Consequences

- The inherit definitions list Contributor in `roleDefinitionIds`. This repository grants their identities **Tag Contributor** instead, because they only write tags. If a remediation task fails with an authorization error, grant the role the definition lists (docs/RUNBOOK.md, troubleshooting).
- Modify applies on create and update; existing resources need a remediation task (runbook part C shows the command).
- Assignments are at subscription scope. With several subscriptions they move to a management group.
- Policy custom definitions write `"if"`, `"then"` and `"in"` as quoted keys in HCL: Checkov's parser rejects them unquoted, and a file Checkov cannot parse would otherwise be skipped silently (CI sets `CKV_PARSE_ERROR_FAIL=true`).
