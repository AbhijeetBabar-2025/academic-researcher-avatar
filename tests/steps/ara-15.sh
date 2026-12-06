#!/bin/bash
# Step 1.5 acceptance: quotes are checked against the stored source text, and matrix rows must be included papers.
#   bash tests/steps/ara-15.sh
set -u
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO" || exit 1
PY=python3; [ -x .venv/bin/python ] && PY=.venv/bin/python
fail=0
step() { if "$@" >/dev/null 2>&1; then echo "  ok   $STEP"; else echo "  FAIL $STEP"; fail=1; fi; }

STEP="evidence tests"; step $PY -m unittest tests.py.test_evidence
STEP="screening tests still pass"; step $PY -m unittest tests.py.test_screening
STEP="legacy scholar tests still pass (citecheck)"; step bash tests/sh/scholar.sh
STEP="git ls-files workspace is empty"; step test -z "$(git ls-files workspace)"
[ $fail -eq 0 ]
