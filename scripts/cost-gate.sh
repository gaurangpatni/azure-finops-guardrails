#!/usr/bin/env bash
# Cost estimate and gate for this commit, compared with a base commit.
#
# Usage: bash scripts/cost-gate.sh [BASE_SHA]
#   BASE_SHA  commit to compare with (CI: the pull request's base commit, or
#             the previous commit on main). Empty, all zeros or not in the
#             local history = no base: the report is absolute and the
#             increase rule is skipped (docs/adr/0003-cost-gate-rules.md).
#   A base commit without infra/ (the repository's first pull request, when
#   main only has a README) has no priced resources: base cost 0.
#
# Needs the full history (actions/checkout with fetch-depth: 0) to read the
# base commit. Writes reports/cost/ and the job summary.
set -euo pipefail
# shellcheck source=scripts/lib.sh
source "$(dirname "$0")/lib.sh"
cd "$ROOT"

base_sha="${1:-}"
head_label="$(git rev-parse --short HEAD 2>/dev/null || echo 'working tree')"
base_dir="$(mktemp -d)"
trap 'rm -rf "${base_dir:?}"' EXIT

if [ -z "$base_sha" ] || [ -z "${base_sha//0/}" ]; then
  base_label="none (no base commit for this event)"
elif ! git cat-file -e "${base_sha}^{commit}" 2>/dev/null; then
  base_label="none (${base_sha:0:7} is not in the fetched history)"
elif ! git cat-file -e "${base_sha}:infra" 2>/dev/null; then
  base_label="${base_sha:0:7} (no infra/ yet)"
else
  git archive "$base_sha" infra | tar -x -C "$base_dir"
  base_label="${base_sha:0:7}"
fi
log "Cost estimate: base ${base_label}, head ${head_label}"

set +e
python3 scripts/cost_estimate.py --head infra --base "$base_dir/infra" \
  --base-label "$base_label" --head-label "$head_label" --out "$REPORT_DIR/cost"
rc=$?
set -e
case "$rc" in
  0) result "Cost gate" PASS "within policy; report in reports/cost/cost-report.md" ;;
  1) result "Cost gate" FAIL "blocked by config/cost-policy.yaml; see the table above" ;;
  *) result "Cost gate" FAIL "estimator error (exit $rc)" ;;
esac
exit "$rc"
