#!/usr/bin/env bash
# Lint: Python (Ruff, plus Python 3.10 syntax for the Automation runbook),
# shell scripts (ShellCheck), the GitHub Actions workflow (actionlint, which
# also runs ShellCheck on every `run:` block), and every YAML/JSON file parses.
#
# Usage: bash scripts/lint.sh
# Needs: ruff (config/requirements.txt), shellcheck and actionlint
#        (bash scripts/install-tools.sh shellcheck actionlint).
set -euo pipefail
# shellcheck source=scripts/lib.sh
source "$(dirname "$0")/lib.sh"
need ruff "Run: pip install --require-hashes -r config/requirements.txt"
need shellcheck "Run: bash scripts/install-tools.sh shellcheck"
need actionlint "Run: bash scripts/install-tools.sh actionlint"

cd "$ROOT"
log "ruff check and ruff format --check"
ruff check .
ruff format --check .

log "runbook keeps to Python 3.10 (Azure Automation runtime)"
ruff check --target-version py310 automation/

log "shellcheck scripts/*.sh"
shellcheck --external-sources --source-path=SCRIPTDIR scripts/*.sh

log "actionlint"
actionlint -no-color .github/workflows/ci.yml

log "YAML and JSON files parse"
python3 scripts/check_files.py

result "Lint" PASS "ruff, runbook Python 3.10 check, shellcheck, actionlint, YAML/JSON parse"
