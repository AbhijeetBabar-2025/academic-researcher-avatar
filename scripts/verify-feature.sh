#!/bin/bash
# Pass-state gate (L08): the only way a feature becomes `passing`.
#   bash scripts/verify-feature.sh <feature_list.json> <feature-id>
# Runs the feature's verification command from the repo root. On success: state -> passing,
# evidence appended (time, commit, command, output tail). On failure: state unchanged.
# Passing is one-way: a failing re-check on a passing feature reports a regression, no downgrade.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
. "$ROOT/kernel/hooks/lib.sh"
require_jq

LIST="${1:-}"; ID="${2:-}"
[ -n "$LIST" ] && [ -n "$ID" ] || { echo "usage: verify-feature.sh <feature_list.json> <feature-id>" >&2; exit 2; }
case "$LIST" in /*) ;; *) LIST="$ROOT/$LIST" ;; esac
[ -f "$LIST" ] || { echo "verify-feature: no file $LIST" >&2; exit 2; }

FEATURE="$(jq -c --arg id "$ID" '.features[] | select(.id == $id)' "$LIST")"
[ -n "$FEATURE" ] || { echo "verify-feature: no feature '$ID' in ${LIST#$ROOT/}. Ids: $(jq -r '[.features[].id] | join(", ")' "$LIST")" >&2; exit 2; }

STATE="$(printf '%s' "$FEATURE" | jq -r .state)"
OTHER_ACTIVE="$(jq -r --arg id "$ID" '[.features[] | select(.state == "active" and .id != $id) | .id] | join(", ")' "$LIST")"
if [ "$STATE" != "passing" ] && [ -n "$OTHER_ACTIVE" ]; then
  echo "WHAT: $OTHER_ACTIVE is active, so $ID cannot be verified now." >&2
  echo "WHY: WIP = 1; finish or block the active feature first." >&2
  echo "FIX: verify $OTHER_ACTIVE, or set it to blocked with a note." >&2
  exit 1
fi

CMD="$(printf '%s' "$FEATURE" | jq -r .verification)"
OUT="$(cd "$ROOT" && bash -c "$CMD" 2>&1)"
STATUS=$?
TAIL="$(printf '%s\n' "$OUT" | tail -n 5)"

if [ $STATUS -ne 0 ]; then
  printf '%s\n' "$OUT" | tail -n 30
  if [ "$STATE" = "passing" ]; then
    echo "REGRESSION: $ID was passing but '$CMD' now fails (exit $STATUS). State kept; fix the regression."
  else
    echo "NOT PASSING: '$CMD' failed (exit $STATUS). $ID stays '$STATE'."
  fi
  exit 1
fi

COMMIT="$(cd "$ROOT" && git rev-parse --short HEAD 2>/dev/null || echo none)"
DIRTY="$(cd "$ROOT" && [ -n "$(git status --porcelain 2>/dev/null)" ] && echo "+uncommitted" || echo "")"
TMP="$LIST.tmp.$$"
jq --arg id "$ID" --arg at "$(date -u +%Y-%m-%dT%H:%M:%SZ)" --arg commit "$COMMIT$DIRTY" \
   --arg cmd "$CMD" --arg out "$TAIL" '
  .features |= map(if .id == $id then
      .state = "passing"
      | .evidence = ((.evidence // []) + [{at: $at, commit: $commit, command: $cmd, output: $out}])
    else . end)' "$LIST" > "$TMP" && mv "$TMP" "$LIST" || { rm -f "$TMP"; echo "verify-feature: could not update $LIST" >&2; exit 1; }

echo "PASSING: $ID verified by '$CMD' at $COMMIT$DIRTY"
