#!/bin/bash
# Stop hook (termination check, L09): while the active avatar has an `active` feature,
# the agent may not finish its turn until that feature's verification command passes.
# Blocks at most once per stop (stop_hook_active), so the agent can still stop and
# report a failure it cannot fix. Set the feature to `blocked` with a note to release it.
set -u
. "$(dirname "$0")/lib.sh"
require_jq

INPUT="$(cat)"
[ "$(printf '%s' "$INPUT" | jq -r '.stop_hook_active // false')" = "true" ] && exit 0

ROOT="$(harness_dir)"
DIR="$(active_avatar_dir)"
[ -n "$DIR" ] || exit 0
LIST="$DIR/feature_list.json"
[ -f "$LIST" ] || exit 0

FEATURE="$(jq -c '[.features[] | select(.state == "active")] | first // empty' "$LIST")"
[ -n "$FEATURE" ] || exit 0

ID="$(printf '%s' "$FEATURE" | jq -r .id)"
CMD="$(printf '%s' "$FEATURE" | jq -r .verification)"

OUT="$(cd "$ROOT" && bash -c "$CMD" 2>&1)"
STATUS=$?
[ $STATUS -eq 0 ] && exit 0

TAIL="$(printf '%s\n' "$OUT" | tail -n 25)"
jq -n --arg id "$ID" --arg cmd "$CMD" --arg tail "$TAIL" --arg list "${LIST#$ROOT/}" '{
  decision: "block",
  reason: "WHAT: feature \($id) is active but its verification fails.\nWHY: done means the check passes, not that the code looks right.\nFIX: fix the failure below and re-run `\($cmd)`. If you cannot fix it, set \($id) to \"blocked\" in \($list) with a note, then stop and report.\n\n\($tail)"
}'
exit 0
