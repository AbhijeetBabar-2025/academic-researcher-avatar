#!/bin/bash
# Step 6 acceptance: revise rounds, the method paragraph, the freeze and integrity gate 2; the revise guard rules; the
# round-2 reviewer and editor sub-agents; and the /paper revise steps.
#   bash tests/steps/ara-6.sh
set -u
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO" || exit 1
PY=python3; [ -x .venv/bin/python ] && PY=.venv/bin/python
fail=0
step() { if "$@" >/dev/null 2>&1; then echo "  ok   $STEP"; else echo "  FAIL $STEP"; fail=1; fi; }
P=.claude/commands/paper.md

STEP="revise gate is in the built-gates list"; step $PY -c 'from ara import gates; assert "revise" in gates._BUILT'
# test_revise was split into round 1 (test_revise), state (test_revise_state) and round 2 (test_revise_round2)
STEP="revise, gate 2, method, review and decision unit tests"; step $PY -m unittest tests.py.test_revise \
  tests.py.test_revise_state tests.py.test_revise_round2 tests.py.test_gate2 tests.py.test_method \
  tests.py.test_review tests.py.test_decision
STEP="academic guard tests pass"; step bash tests/sh/academic-guard.sh
STEP="revise guard rules exist"; step sh -c 'jq -e "[.deny[].id] | index(\"academic-revise-write\") and index(\"academic-revise-shell\")" avatars/academic/guardrails.json'
AGENT_TOOLS='tools: Read'
for a in reviewer-journal-fit reviewer-methods reviewer-domain reviewer-writing devils-advocate editor; do
  AG=".claude/agents/$a.md"
  # the exact line: no Write, Edit or Bash (a missing tools: line would inherit every tool)
  STEP="$a keeps exactly its read-only tools"; step sh -c '
    [ "$(sed -n "/^---$/,/^---$/p" "$1" | grep "^tools:")" = "$2" ]' _ "$AG" "$AGENT_TOOLS"
done
for a in reviewer-journal-fit reviewer-methods reviewer-domain reviewer-writing devils-advocate; do
  STEP="$a judges the round-2 previous comments"; step grep -q '`previous`' ".claude/agents/$a.md"
done
STEP="editor reads response-1.md in round 2"; step grep -q 'response-1.md' .claude/agents/editor.md
STEP="paper.md mentions ara revise respond"; step grep -q "ara revise respond" "$P"
STEP="paper.md mentions ara integrity <slug> --final"; step grep -q "ara integrity <slug> --final" "$P"
STEP="paper.md mentions ara method"; step grep -q "ara method" "$P"
STEP="paper.md mentions ara gate revise"; step grep -q "ara gate revise" "$P"
STEP="paper.md gives the round-2 editor response-1.md by its run path"; step grep -q "workspace/runs/<slug>/response-1.md" "$P"
STEP="paper.md resumes with ara revise status"; step grep -q "ara revise status <slug>" "$P"
STEP="paper.md End lists the unanswered round-2 comments"; step grep -q "review-2/<role>.md.*not answered" "$P"
STEP="paper.md stays at most 80 lines"; step sh -c '[ "$(wc -l < "$1")" -le 80 ]' _ "$P"
[ $fail -eq 0 ]
