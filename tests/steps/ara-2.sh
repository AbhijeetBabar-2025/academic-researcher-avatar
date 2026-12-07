#!/bin/bash
# Step 2 acceptance: outline template, plan gate, plan approval, and the /paper plan steps.
#   bash tests/steps/ara-2.sh
set -u
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO" || exit 1
PY=python3; [ -x .venv/bin/python ] && PY=.venv/bin/python
fail=0
step() { if "$@" >/dev/null 2>&1; then echo "  ok   $STEP"; else echo "  FAIL $STEP"; fail=1; fi; }

STEP="plan gate is in the built-gates list"; step $PY -c 'from ara import gates; assert "plan" in gates._BUILT'
STEP="ara template outline works in a temp workspace"; step sh -c '
  W="$(mktemp -d)"; trap "rm -rf \"$W\"" EXIT
  export ARA_WORKSPACE="$W"
  '"$PY"' -m ara run new step-two-check --topic "remote work" >/dev/null &&
  '"$PY"' -m ara template outline step-two-check >/dev/null &&
  test -s "$W/runs/step-two-check/outline.md"'
STEP="plan gate tests"; step $PY -m unittest tests.py.test_gate_plan tests.py.test_outline
STEP="stage-approve.sh passes"; step bash tests/sh/stage-approve.sh
STEP="paper.md mentions gate plan"; step grep -q "gate plan" .claude/commands/paper.md
STEP="paper.md mentions approve <slug> plan"; step grep -q "approve <slug> plan" .claude/commands/paper.md
STEP="paper.md stays under 80 lines"; step sh -c '[ "$(wc -l < .claude/commands/paper.md)" -le 80 ]'
[ $fail -eq 0 ]
