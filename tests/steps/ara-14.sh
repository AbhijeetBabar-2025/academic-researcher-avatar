#!/bin/bash
# Step 1.4 acceptance: corpus-first PDF extraction, screening rows and the read-only PDF guard rule.
#   bash tests/steps/ara-14.sh
set -u
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO" || exit 1
PY=python3; [ -x .venv/bin/python ] && PY=.venv/bin/python
fail=0
step() { if "$@" >/dev/null 2>&1; then echo "  ok   $STEP"; else echo "  FAIL $STEP"; fail=1; fi; }

STEP="corpus tests"; step $PY -m unittest tests.py.test_corpus
STEP="corpus tests ran with pypdf (none skipped)"; step sh -c "! $PY -m unittest tests.py.test_corpus 2>&1 | grep -q skipped"
STEP="PDF guard rules (stage-guard)"; step bash tests/sh/stage-guard.sh
STEP="screening tests still pass"; step $PY -m unittest tests.py.test_screening
STEP="PDF fixtures are committed"; step test -f tests/fixtures/pdf/text.pdf -a -f tests/fixtures/pdf/scan.pdf -a -f tests/fixtures/pdf/encrypted.pdf
STEP="git ls-files workspace is empty"; step test -z "$(git ls-files workspace)"
[ $fail -eq 0 ]
