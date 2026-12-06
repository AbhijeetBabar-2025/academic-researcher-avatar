#!/bin/bash
# Step 1.3 acceptance: run-scoped search, screening reason codes and PRISMA counts.
#   bash tests/steps/ara-13.sh
set -u
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO" || exit 1
fail=0
step() { if "$@" >/dev/null 2>&1; then echo "  ok   $STEP"; else echo "  FAIL $STEP"; fail=1; fi; }

STEP="screening tests"; step python3 -m unittest tests.py.test_screening
STEP="legacy scholar tests still pass"; step bash tests/sh/scholar.sh
STEP="git ls-files workspace is empty"; step test -z "$(git ls-files workspace)"
[ $fail -eq 0 ]
