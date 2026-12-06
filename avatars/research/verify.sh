#!/bin/bash
# Research avatar evidence: every report is dated, sourced, disclaimed and backed by raw data.
#   --require-report   fail when there are no reports yet
#   --require-raw      every report must have a 'Raw data:' line (and the file must exist)
set -u
cd "$(dirname "$0")/../.." || exit 1
REQUIRE_REPORT=0; REQUIRE_RAW=0
for a in "$@"; do
  case "$a" in
    --require-report) REQUIRE_REPORT=1 ;;
    --require-raw) REQUIRE_RAW=1 ;;
    *) echo "research verify: unknown option $a"; exit 2 ;;
  esac
done

DIR="avatars/research/reports"
fail=0; count=0
problem() {
  echo "WHAT: $1: $2"
  echo "WHY: $3"
  echo "FIX: $4"
  fail=1
}

for r in "$DIR"/*.md; do
  [ -f "$r" ] || continue
  [ "$(basename "$r")" = "README.md" ] && continue
  count=$((count + 1))
  grep -Eq '^As of: [0-9]{4}-[0-9]{2}-[0-9]{2}' "$r" ||
    problem "$r" "no 'As of: YYYY-MM-DD' line" "data goes stale; readers need the date" "add 'As of: <date of the data>' near the top"
  grep -Eq '^Disclaimer: .+' "$r" ||
    problem "$r" "no disclaimer" "reports are research, not advice" "add a line 'Disclaimer: research only, not professional advice.'"
  if ! awk '/^## Sources/{s=1;next} /^## /{s=0} s && /https?:\/\//{found=1} END{exit !found}' "$r"; then
    problem "$r" "no linked source under '## Sources'" "every claim must be traceable" "add a '## Sources' section with the pages you used"
  fi
  raw="$(sed -n 's/^Raw data: *//p' "$r" | head -1)"
  if [ -n "$raw" ] && [ ! -f "$raw" ]; then
    problem "$r" "'Raw data: $raw' does not exist" "conclusions must reproduce from saved data" "save the raw data to $raw"
  elif [ -z "$raw" ] && [ $REQUIRE_RAW -eq 1 ]; then
    problem "$r" "no 'Raw data:' line" "conclusions must reproduce from saved data" "save the raw output under $DIR/raw/ and add 'Raw data: <path>'"
  fi
done

if [ $count -eq 0 ] && [ $REQUIRE_REPORT -eq 1 ]; then
  problem "$DIR" "no reports yet" "this feature needs at least one report" "write a report following $DIR/README.md"
fi
[ $fail -eq 0 ] && echo "research: $count report(s) pass the checks"
exit $fail
