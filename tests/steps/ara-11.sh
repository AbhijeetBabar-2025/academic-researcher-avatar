#!/bin/bash
# Step 1.1 acceptance: run manifest, stage features, human approvals and the token cap.
#   bash tests/steps/ara-11.sh
set -u
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO" || exit 1
fail=0
step() { if "$@" >/dev/null 2>&1; then echo "  ok   $STEP"; else echo "  FAIL $STEP"; fail=1; fi; }

STEP="run manifest tests"; step python3 -m unittest tests.py.test_run
STEP="cost meter tests"; step python3 -m unittest tests.py.test_cost
STEP="stage guard tests"; step bash tests/sh/stage-guard.sh
STEP="git ls-files workspace is empty"; step test -z "$(git ls-files workspace)"
[ $fail -eq 0 ]
