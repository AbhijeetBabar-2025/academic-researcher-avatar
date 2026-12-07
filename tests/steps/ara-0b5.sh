#!/bin/bash
# Step 0b.5 acceptance (draft only): benchmark protocol has its sections, metrics, topic placeholders and licence note.
#   bash tests/steps/ara-0b5.sh
set -u
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
cd "$REPO" || exit 1
fail=0
step() { if "$@" >/dev/null 2>&1; then echo "  ok   $STEP"; else echo "  FAIL $STEP"; fail=1; fi; }
D=evals/BENCHMARK.md

STEP="$D exists and is non-empty"; step test -s "$D"
for h in "Systems compared" "Topics" "Scoring" "Procedure" "Cost cap" "Licence note" "Decisions & rationale"; do
  STEP="heading: $h"; step grep -qx "## $h" "$D"
done
for m in REF_FABRICATED REF_METADATA_WRONG CLAIM_UNSUPPORTED APA_ERROR; do
  STEP="metric id: $m"; step grep -q "$m" "$D"
done
STEP="three user-approved topic rows, each with a word target and a year window"
step bash -c "[ \"\$(grep -cE '^\| T[123] +\| [^|]*[A-Za-z][^|]*\| [0-9]+ +\| (19|20)[0-9]{2}-(19|20)[0-9]{2} +\|' $D)\" -eq 3 ] && ! grep -q '^| T[123] .*TBD' $D"
STEP="systems named: plain Claude, ARS sandbox, ARA"
step bash -c "grep -qi 'plain Claude' $D && grep -qi 'separate sandbox' $D && grep -q 'ARA' $D"
STEP="licence note: CC BY-NC 4.0, evaluation only, nothing copied"
step bash -c "grep -q 'CC BY-NC 4.0' $D && grep -qi 'evaluation only' $D && grep -qi 'nothing .*copied' $D"
STEP="cost cap is a TBD by user placeholder"; step bash -c "awk '/^## Cost cap/{f=1;next} /^## /{f=0} f' $D | grep -q 'TBD by user'"
STEP="claims sample of 20 sentences and seed recorded"; step bash -c "grep -q '20 cited sentences' $D && grep -qi 'seed' $D"
STEP="procedure sequences pilot approval before the cap"; step bash -c "grep -qE 'Pilot budget: USD [0-9]+, approved by the user' $D && grep -q 'approves the per-system cap' $D"
STEP="ARS figure has source tag"; step bash -c "grep -q 'examples/showcase' $D && grep -q 'retrieved 2026-12-06' $D"
STEP="states every result is reported"; step grep -qi "every result" "$D"
STEP="feature ara-0b5 still blocked"
step bash -c "jq -e '.features[] | select(.id==\"ara-0b5\") | select(.state==\"blocked\")' avatars/work/feature_list.json"
[ $fail -eq 0 ]
