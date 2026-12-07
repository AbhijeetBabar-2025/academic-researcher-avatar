#!/bin/bash
# Step 1.2 acceptance: research-question brief template and the research-plan gate.
#   bash tests/steps/ara-12.sh
set -u
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO" || exit 1
fail=0
step() { if "$@" >/dev/null 2>&1; then echo "  ok   $STEP"; else echo "  FAIL $STEP"; fail=1; fi; }

STEP="research-plan gate tests"; step python3 -m unittest tests.py.test_gate_research_plan
STEP="rq-brief template has the six headings"; step test "$(grep -c '^## ' templates/rq-brief.md)" -eq 6
STEP="git ls-files workspace is empty"; step test -z "$(git ls-files workspace)"
[ $fail -eq 0 ]
