#!/bin/bash
# Step 0b.3 acceptance: the academic avatar validates, the workspace is untracked, and the user's real brief verifies.
#   bash tests/steps/ara-0b3.sh
set -u
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO" || exit 1
fail=0
step() { if "$@" >/dev/null 2>&1; then echo "  ok   $STEP"; else echo "  FAIL $STEP"; fail=1; fi; }

STEP="avatar.sh validate academic"; step bash scripts/avatar.sh validate academic
STEP="git ls-files workspace is empty"; step test -z "$(git ls-files workspace)"
RUN=workspace/runs/hospital-it-centralization
if [ -d "$RUN" ]; then
  STEP="ara verify on the hospital brief and matrix"
  step env ARA_WORKSPACE=workspace python3 -E -s -m ara verify "$RUN/brief.md" --matrix "$RUN/matrix.csv"
else
  echo "  skip ara verify on the hospital brief (no $RUN; CI has no workspace)"
fi
[ $fail -eq 0 ]
