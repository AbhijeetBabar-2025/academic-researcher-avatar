#!/bin/bash
# Work avatar evidence: the target repo's full pipeline must pass.
# WORK_TARGET_DIR (default: this harness repo) and WORK_VERIFY_CMD (default: make check).
set -u
HARNESS="$(cd "$(dirname "$0")/../.." && pwd)"
TARGET="${WORK_TARGET_DIR:-$HARNESS}"
CMD="${WORK_VERIFY_CMD:-make check}"

if [ ! -d "$TARGET" ]; then
  echo "WHAT: target folder '$TARGET' does not exist"
  echo "WHY: WORK_TARGET_DIR points at a missing path"
  echo "FIX: export WORK_TARGET_DIR=<repo path> or unset it to verify the harness itself"
  exit 1
fi

cd "$TARGET" || exit 1
OUT="$(bash -c "$CMD" 2>&1)"
STATUS=$?
if [ $STATUS -ne 0 ]; then
  echo "$OUT" | tail -40
  echo "WHAT: '$CMD' failed in $TARGET (exit $STATUS)"
  echo "WHY: the work avatar is only done when the full pipeline passes"
  echo "FIX: read the failure above, fix the root cause, re-run '$CMD'"
  exit 1
fi
echo "work: '$CMD' passed in $TARGET"
