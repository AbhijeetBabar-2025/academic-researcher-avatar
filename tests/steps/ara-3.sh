#!/bin/bash
# Step 3 acceptance: paper template, draft gate, provenance guard rules, and the /paper draft steps.
#   bash tests/steps/ara-3.sh
set -u
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO" || exit 1
PY=python3; [ -x .venv/bin/python ] && PY=.venv/bin/python
fail=0
step() { if "$@" >/dev/null 2>&1; then echo "  ok   $STEP"; else echo "  FAIL $STEP"; fail=1; fi; }

STEP="draft gate is in the built-gates list"; step $PY -c 'from ara import gates; assert "draft" in gates._BUILT'
STEP="ara template paper works in a temp workspace"; step sh -c '
  W="$(mktemp -d)"; trap "rm -rf \"$W\"" EXIT
  export ARA_WORKSPACE="$W"
  '"$PY"' -m ara run new step-three-check --topic "remote work" >/dev/null &&
  '"$PY"' -m ara template outline step-three-check >/dev/null &&
  '"$PY"' -m ara template paper step-three-check >/dev/null &&
  test -s "$W/runs/step-three-check/paper.md"'
STEP="draft gate, paper parser and provenance tests"; step $PY -m unittest tests.py.test_gate_draft tests.py.test_paper tests.py.test_provenance
STEP="academic guard tests pass"; step bash tests/sh/academic-guard.sh
STEP="paper.md mentions gate draft"; step grep -q "gate draft" .claude/commands/paper.md
STEP="paper.md mentions draft record"; step grep -q "draft record" .claude/commands/paper.md
STEP="paper.md stays under 80 lines"; step sh -c '[ "$(wc -l < .claude/commands/paper.md)" -le 80 ]'
[ $fail -eq 0 ]
