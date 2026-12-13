#!/usr/bin/env bash
# Self-test of the cost gate: it must block what it is meant to block and
# pass what it is meant to pass. Runs the real CLI on copies of infra/.
#
#   1. first pull request: base has no Terraform     -> pass, increase rule skipped
#   2. no change (base = head)                       -> pass, difference 0
#   3. batch pool of 4 always-on D8s_v5 runners      -> blocked: increase and budget
#   4. scratch disk without cost tags                -> blocked: required tags only
#   5. runners lose their auto-shutdown tag          -> blocked: schedule rule and increase
#   6. the repository's real first pull request, through scripts/cost-gate.sh
#      and git: main has only README.md and LICENSE  -> pass, base 0, increase rule skipped
#
# Usage: bash scripts/cost-self-test.sh
set -euo pipefail
# shellcheck source=scripts/lib.sh
source "$(dirname "$0")/lib.sh"
cd "$ROOT"

work="$(mktemp -d)"
trap 'rm -rf "${work:?}"' EXIT
out="$REPORT_DIR/cost-self-test"
mkdir -p "$out" "$work/empty"
failures=0

# case name, expected exit code, python expression over the JSON report that must be true, base dir, head dir
run_case() {
  local name="$1" want="$2" expr="$3" base="$4" head="$5" rc
  set +e
  python3 scripts/cost_estimate.py --base "$base" --head "$head" --base-label "self-test base" \
    --head-label "self-test: $name" --out "$out/$name" > "$out/$name.log" 2>&1
  rc=$?
  set -e
  if [ "$rc" -ne "$want" ]; then
    echo "[FAIL] $name: exit $rc, expected $want"; sed -n '1,40p' "$out/$name.log"; failures=$((failures + 1)); return
  fi
  if ! python3 -c "import json,sys; r=json.load(open(sys.argv[1])); c={x['name'].split(' (')[0].split(' at most')[0]: x['passed'] for x in r['checks']}; sys.exit(0 if ($expr) else 1)" \
      "$out/$name/cost-estimate.json"; then
    echo "[FAIL] $name: exit $rc as expected, but the reason is wrong ($expr)"; failures=$((failures + 1)); return
  fi
  echo "[PASS] $name: exit $rc, $expr"
}

copy_infra() { # dest [fixture]
  mkdir -p "$1"
  (cd infra && tar -c --exclude=.terraform --exclude=.terraform.lock.hcl .) | tar -x -C "$1"
  if [ -n "${2:-}" ]; then cp "tests/fixtures/$2" "$1/"; fi
}

copy_infra "$work/base"
copy_infra "$work/batch" batch-pool.tf
copy_infra "$work/untagged" untagged-disk.tf
copy_infra "$work/noschedule"
sed -i 's/^\(\s*"auto-shutdown" = var.auto_shutdown\)$/  # auto-shutdown tag removed by the self-test/' \
  "$work/noschedule/modules/sim-environment/main.tf"
grep -q 'removed by the self-test' "$work/noschedule/modules/sim-environment/main.tf" \
  || { echo "could not remove the auto-shutdown tag"; exit 2; }

run_case first-pull-request 0 'r["baseline"] and r["base"]["total"] == 0 and r["passed"]' "$work/empty" "$work/base"
run_case no-change 0 'r["increase"] == 0 and not r["baseline"]' "$work/base" "$work/base"
run_case batch-pool 1 'not c["Increase"] and not c["Monthly estimate within budget"] and c["Required tags"]' \
  "$work/base" "$work/batch"
run_case untagged-disk 1 'not c["Required tags"] and c["Increase"] and c["Monthly estimate within budget"]' \
  "$work/base" "$work/untagged"
run_case no-auto-shutdown-tag 1 'not c["auto-shutdown tag on dev/test compute"] and not c["Increase"]' \
  "$work/base" "$work/noschedule"

# 6. Same as 1, but the way CI meets it: a git history whose base commit is
#    what GitHub creates for a new repository (README.md and LICENSE only).
repo="$work/git"
mkdir -p "$repo"
git_c() { git -C "$repo" -c init.defaultBranch=main -c user.name=self-test -c user.email=self-test@example.invalid "$@"; }
git_c init -q
printf '# azure-finops-guardrails\n' > "$repo/README.md"
printf 'MIT License\n' > "$repo/LICENSE"
git_c add -A && git_c commit -q -m "Initial commit"
first_sha="$(git_c rev-parse HEAD)"
tar -c --exclude=.git --exclude=.tools --exclude=reports --exclude=.terraform --exclude=.terraform.lock.hcl \
  --exclude=__pycache__ --exclude=.pytest_cache --exclude=.ruff_cache . | tar -x -C "$repo"
git_c add -A && git_c commit -q -m "Add FinOps guardrails"
set +e
(cd "$repo" && REPORT_DIR="$out/first-pr-git" GITHUB_STEP_SUMMARY='' bash scripts/cost-gate.sh "$first_sha") \
  > "$out/first-pr-git.log" 2>&1
rc=$?
set -e
if [ "$rc" -eq 0 ] && grep -q '(no infra/ yet)' "$out/first-pr-git/cost/cost-report.md" \
  && python3 -c 'import json,sys; r=json.load(open(sys.argv[1])); sys.exit(0 if r["baseline"] and r["base"]["total"] == 0 else 1)' \
    "$out/first-pr-git/cost/cost-estimate.json"; then
  echo "[PASS] first-pull-request-git: exit 0, base ${first_sha:0:7} has no infra/, baseline"
else
  echo "[FAIL] first-pull-request-git: exit $rc"; sed -n '1,40p' "$out/first-pr-git.log"; failures=$((failures + 1))
fi

# The README example is this report.
cp "$out/batch-pool/cost-report.md" "$out/example-blocked-pr.md"

if [ "$failures" -ne 0 ]; then
  result "Cost gate self-test" FAIL "$failures of 6 cases did not behave as expected"
  exit 1
fi
result "Cost gate self-test" PASS "6 cases: first PR (also through git) and no-change pass; batch pool, untagged disk and missing auto-shutdown tag are blocked"
