#!/bin/bash
# Step 7c acceptance (the M7 clean-up): the session token meter and the per-run total, the wording record
# (response-final.json), the process record's wording and Model use sections, the hardened guard and the /paper wiring.
#   bash tests/steps/ara-7c.sh
set -u
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO" || exit 1
PY=python3; [ -x .venv/bin/python ] && PY=.venv/bin/python
fail=0
step() { if "$@" >/dev/null 2>&1; then echo "  ok   $STEP"; else echo "  FAIL $STEP"; fail=1; fi; }
P=.claude/commands/paper.md

STEP="cost, wording, finalize, record, export and golden-run unit tests"; step $PY -m unittest \
  tests.py.test_cost tests.py.test_wording tests.py.test_finalize tests.py.test_record \
  tests.py.test_export tests.py.test_golden_run
STEP="academic guard clean-up tests pass"; step bash tests/sh/academic-guard-cleanup.sh
STEP="stage-finalize tests pass"; step bash tests/sh/stage-finalize.sh
STEP="the run-folder removal rule exists"; step sh -c 'jq -e "[.deny[].id] | index(\"academic-run-dir-shell\")" avatars/academic/guardrails.json'
STEP="response-final.json is an optional approval input"; step $PY -c '
from ara import run
assert "response-final.json" in run.OPTIONAL_INPUTS'
STEP="paper.md mentions ara cost <slug> --session"; step grep -q 'ara cost <slug> --session' "$P"
STEP="paper.md mentions ara revise wording <slug>"; step grep -q 'ara revise wording <slug>' "$P"
STEP="paper.md mentions response-final.json"; step grep -q 'response-final.json' "$P"
STEP="paper.md stays at most 80 lines"; step sh -c '[ "$(wc -l < "$1")" -le 80 ]' _ "$P"
STEP="ara cost with neither --session nor a transcript exits 2"; step sh -c '"$1" -m ara cost x; [ $? -eq 2 ]' _ "$PY"
STEP="ara cost with both --session and a transcript exits 2"; step sh -c '
  "$1" -m ara cost x --session tests/fixtures/transcript.jsonl; [ $? -eq 2 ]' _ "$PY"
[ $fail -eq 0 ]
