#!/bin/bash
# Step 5 acceptance: review schema, record, floor, decide and gate; the review guard rules; the five reviewer and the
# editor sub-agents; and the /paper review steps.
#   bash tests/steps/ara-5.sh
set -u
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO" || exit 1
PY=python3; [ -x .venv/bin/python ] && PY=.venv/bin/python
fail=0
step() { if "$@" >/dev/null 2>&1; then echo "  ok   $STEP"; else echo "  FAIL $STEP"; fail=1; fi; }
P=.claude/commands/paper.md

STEP="review gate is in the built-gates list"; step $PY -c 'from ara import gates; assert "review" in gates._BUILT'
STEP="review unit tests"; step $PY -m unittest tests.py.test_review
STEP="academic guard tests pass"; step bash tests/sh/academic-guard.sh
STEP="review guard rules exist"; step sh -c 'jq -e "[.deny[].id] | index(\"academic-review-write\") and index(\"academic-review-shell\")" avatars/academic/guardrails.json'
REVIEWER_TOOLS='tools: Read, Bash(python3 -m ara review packet:*)'
EDITOR_TOOLS='tools: Read, Bash(python3 -m ara review packet:*), Bash(python3 -m ara review status:*)'
for a in reviewer-journal-fit reviewer-methods reviewer-domain reviewer-writing devils-advocate editor; do
  AG=".claude/agents/$a.md"
  want="$REVIEWER_TOOLS"; [ "$a" = editor ] && want="$EDITOR_TOOLS"
  STEP="$a agent exists and is named"; step grep -q "^name: $a\$" "$AG"
  # the exact line: no Write or Edit, and no unscoped Bash (a missing tools: line would inherit every tool)
  STEP="$a has exactly its read-only tools"; step sh -c '
    [ "$(sed -n "/^---$/,/^---$/p" "$1" | grep "^tools:")" = "$2" ]' _ "$AG" "$want"
done
STEP="paper.md mentions ara review record"; step grep -q "ara review record" "$P"
STEP="paper.md mentions ara review decide"; step grep -q "ara review decide" "$P"
STEP="paper.md stays at most 80 lines"; step sh -c '[ "$(wc -l < "$1")" -le 80 ]' _ "$P"
[ $fail -eq 0 ]
