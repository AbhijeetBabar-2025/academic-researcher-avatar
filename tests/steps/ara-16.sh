#!/bin/bash
# Step 1.6 acceptance: research gate, ara refs, the /paper command, and no workspace files committed.
#   bash tests/steps/ara-16.sh
set -u
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO" || exit 1
PY=python3; [ -x .venv/bin/python ] && PY=.venv/bin/python
fail=0
step() { if "$@" >/dev/null 2>&1; then echo "  ok   $STEP"; else echo "  FAIL $STEP"; fail=1; fi; }

STEP="research gate tests"; step $PY -m unittest tests.py.test_gate_research
STEP="research-plan gate tests still pass"; step $PY -m unittest tests.py.test_gate_research_plan
STEP="quotes tests still pass"; step $PY -m unittest tests.py.test_evidence
STEP="brief template has the five sections"; step sh -c 'for h in Question Method Findings Gaps References; do grep -q "^## $h\$" templates/brief.md || exit 1; done'
STEP=".claude/commands/paper.md exists"; step test -s .claude/commands/paper.md
STEP="paper.md stays under 80 lines"; step sh -c '[ "$(wc -l < .claude/commands/paper.md)" -le 80 ]'
STEP="paper.md never runs stage.sh itself"; step sh -c 'grep -qi "never run" .claude/commands/paper.md'
STEP="paper.md verify line uses workspace/runs paths"; step sh -c 'grep -q "ara verify workspace/runs/<slug>/brief.md" .claude/commands/paper.md && ! grep -q "verify brief.md" .claude/commands/paper.md'
STEP="no legacy brief format in INSTRUCTIONS"; step sh -c '! grep -q "Convergences" avatars/academic/INSTRUCTIONS.md'
STEP="no scholar.py mentions in INSTRUCTIONS"; step sh -c '! grep -q "scholar.py" avatars/academic/INSTRUCTIONS.md'
STEP="git ls-files workspace is empty"; step test -z "$(git ls-files workspace)"
[ $fail -eq 0 ]
