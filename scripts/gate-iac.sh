#!/usr/bin/env bash
# Infrastructure checks. No Azure login needed.
#
# Usage: bash scripts/gate-iac.sh
#   1. terraform fmt -check, init -backend=false and validate (infra/ and each module)
#   2. terraform test (mock_provider "azurerm": plans against fake data)
#   3. the cost gate fixtures are valid Terraform when added to infra/
#   4. TFLint with config/tflint.hcl (terraform "all" preset + azurerm ruleset)
#   5. Checkov with config/checkov.yaml; a failed check or a file Checkov
#      cannot parse fails the job
# TERRAFORM=tofu runs the same steps with OpenTofu.
set -euo pipefail
# shellcheck source=scripts/lib.sh
source "$(dirname "$0")/lib.sh"
TF="${TERRAFORM:-terraform}"
need "$TF" "Run: bash scripts/install-tools.sh terraform"
need tflint "Run: bash scripts/install-tools.sh tflint"
need checkov "Run: bash scripts/install-tools.sh checkov"
export TF_IN_AUTOMATION=1 TF_INPUT=0

cd "$ROOT"
log "$TF fmt -check"
"$TF" fmt -check -recursive -diff infra
"$TF" fmt -check -diff tests/fixtures

for dir in infra infra/modules/*; do
  log "$TF init + validate: $dir"
  "$TF" -chdir="$dir" init -backend=false -input=false -no-color > /dev/null
  "$TF" -chdir="$dir" validate -no-color
  if [ -d "$dir/tests" ]; then
    log "$TF test: $dir"
    "$TF" -chdir="$dir" test -no-color
  fi
done

log "cost gate fixtures are valid Terraform"
work="$(mktemp -d)"
trap 'rm -rf "${work:?}"' EXIT
for fixture in tests/fixtures/*.tf; do
  name="$(basename "$fixture" .tf)"
  mkdir -p "$work/$name"
  # infra/ and automation/ side by side, as in the repository (the root reads ../automation).
  tar -c --exclude=.terraform infra automation | tar -x -C "$work/$name"
  cp "$fixture" "$work/$name/infra/"
  "$TF" -chdir="$work/$name/infra" init -backend=false -input=false -no-color > /dev/null
  "$TF" -chdir="$work/$name/infra" validate -no-color
done

log "TFLint"
tflint --init --config "$ROOT/config/tflint.hcl"
(cd infra && tflint --recursive --config "$ROOT/config/tflint.hcl" --format compact)

log "Checkov"
set +e
CKV_PARSE_ERROR_FAIL=true checkov --directory "$ROOT" --config-file "$ROOT/config/checkov.yaml" \
  --output cli --output junitxml --output-file-path "console,$REPORT_DIR/checkov-junit.xml" 2>&1 \
  | tee "$REPORT_DIR/checkov.log"
rc=${PIPESTATUS[0]}
set -e
[ "$rc" -eq 0 ] || { result "IaC (Checkov)" FAIL "failed checks or parsing errors; see checkov.log"; exit "$rc"; }

result "Infrastructure" PASS "fmt, validate, terraform test, fixtures, TFLint and Checkov passed"
