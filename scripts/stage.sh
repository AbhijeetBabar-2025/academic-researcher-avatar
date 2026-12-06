#!/bin/bash
# Human-only stage approvals. The agent never runs this; the guard denies it.
#   bash scripts/stage.sh approve <slug> <name> [note]
# <name> is research-plan, research, plan or finalize. Writes workspace/runs/<slug>/approvals/<name>.json
# {stage, approved_by, ts, note, run_sha256}. An approval is written once and never overwritten.
# Honours ARA_WORKSPACE like the ara package does.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WS="${ARA_WORKSPACE:-$ROOT/workspace}"

problem() { printf 'WHAT: %s\nWHY: %s\nFIX: %s\n' "$1" "$2" "$3" >&2; exit 1; }
usage() { echo "usage: stage.sh approve <slug> <research-plan|research|plan|finalize> [note]" >&2; exit 2; }

[ "${1:-}" = "approve" ] || usage
[ $# -ge 3 ] || usage
SLUG="$2"; NAME="$3"; NOTE="${4:-}"

printf '%s' "$SLUG" | grep -Eq '^[a-z0-9-]{3,60}$' ||
  problem "invalid run slug '$SLUG'" "slugs are 3-60 characters of a-z, 0-9 and hyphen" "use the slug of the run, for example my-paper-2026"
case "$NAME" in
  research-plan|research|plan|finalize) ;;
  *) problem "unknown approval '$NAME'" "approvals are research-plan, research, plan and finalize" "use one of those four names" ;;
esac
command -v jq >/dev/null 2>&1 || problem "jq is missing" "stage.sh writes the approval with jq" "install jq (brew install jq)"

RUN="$WS/runs/$SLUG"
[ -f "$RUN/run.json" ] || problem "no run '$SLUG'" "$RUN/run.json does not exist" "create it first: python3 -m ara run new $SLUG --topic <topic>"
OUT="$RUN/approvals/$NAME.json"
[ ! -e "$OUT" ] || problem "approval '$NAME' already given for $SLUG" "an approval is written once and never overwritten" "if the run changed, start a new run with another slug"

if command -v shasum >/dev/null 2>&1; then SUM="$(shasum -a 256 "$RUN/run.json" | cut -d' ' -f1)"
elif command -v sha256sum >/dev/null 2>&1; then SUM="$(sha256sum "$RUN/run.json" | cut -d' ' -f1)"
else problem "no sha-256 tool" "run_sha256 needs shasum or sha256sum" "install coreutils"; fi

mkdir -p "$RUN/approvals" || problem "cannot create $RUN/approvals" "the folder is not writable" "check the permissions of $RUN"
TMP="$OUT.tmp.$$"
jq -n --arg stage "$NAME" --arg ts "$(date -u +%Y-%m-%dT%H:%M:%SZ)" --arg note "$NOTE" --arg sha "$SUM" \
  '{stage: $stage, approved_by: "human", ts: $ts, note: $note, run_sha256: $sha}' > "$TMP" &&
  mv "$TMP" "$OUT" || { rm -f "$TMP"; problem "could not write $OUT" "jq or mv failed" "check the permissions of $RUN/approvals"; }
echo "approved: $NAME for $SLUG"
