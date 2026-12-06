#!/bin/bash
# Run every avatar's own test suite: avatars/<name>/tests/run.sh (avatars/_template is skipped).
# Called by `make test` after the core suite. Exits 1 if any avatar suite fails.
set -u
ROOT="${HARNESS_DIR:-$(cd "$(dirname "$0")/.." && pwd)}"
ran=0; failed=""
for t in "$ROOT"/avatars/*/tests/run.sh; do
  [ -f "$t" ] || continue
  name="$(basename "$(dirname "$(dirname "$t")")")"
  [ "$name" = "_template" ] && continue
  ran=$((ran + 1))
  echo "avatar tests: $name"
  bash "$t" || failed="$failed $name"
done
if [ -n "$failed" ]; then
  echo "WHAT: avatar test suites failed:$failed" >&2
  echo "WHY: each avatar's tests/run.sh must exit 0 for make test to pass." >&2
  echo "FIX: run bash avatars/<name>/tests/run.sh to see the failing tests." >&2
  exit 1
fi
[ $ran -eq 0 ] && echo "avatar tests: none found (add avatars/<name>/tests/run.sh)"
exit 0
