#!/bin/bash
# Step 4 acceptance: integrity checks and gate, checker pairs and notes, integrity guard rules, the integrity-checker
# sub-agent and the /paper integrity steps.
#   bash tests/steps/ara-4.sh
set -u
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO" || exit 1
PY=python3; [ -x .venv/bin/python ] && PY=.venv/bin/python
fail=0
step() { if "$@" >/dev/null 2>&1; then echo "  ok   $STEP"; else echo "  FAIL $STEP"; fail=1; fi; }
AG=.claude/agents/integrity-checker.md
P=.claude/commands/paper.md

STEP="integrity gate is in the built-gates list"; step $PY -c 'from ara import gates; assert "integrity" in gates._BUILT'
STEP="integrity unit tests"; step $PY -m unittest tests.py.test_integrity
STEP="academic guard tests pass"; step bash tests/sh/academic-guard.sh
STEP="integrity guard rules exist"; step sh -c 'jq -e "[.deny[].id] | index(\"academic-integrity-write\") and index(\"academic-integrity-shell\")" avatars/academic/guardrails.json'
STEP="paper.md mentions ara integrity"; step grep -q "ara integrity" "$P"
STEP="paper.md mentions integrity-checker"; step grep -q "integrity-checker" "$P"
STEP="paper.md stays under 80 lines"; step sh -c '[ "$(wc -l < '"$P"')" -le 80 ]'
STEP="integrity-checker agent exists and is named"; step grep -q '^name: integrity-checker$' "$AG"
STEP="integrity-checker has no Write or Edit tool"; step sh -c '
  tools="$(sed -n "/^---$/,/^---$/p" '"$AG"' | grep "^tools:")" && [ -n "$tools" ] &&
  ! printf "%s" "$tools" | grep -Eq "Write|Edit"'
[ $fail -eq 0 ]
