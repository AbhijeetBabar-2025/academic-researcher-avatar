#!/bin/bash
# Human-only stage approvals. The agent never runs this; the guard denies it.
#   bash scripts/stage.sh approve   <slug> <name> [note] [--yes]
#   bash scripts/stage.sh reapprove <slug> <name> [note] [--yes]
# <name> is research-plan, research, plan or finalize. Writes workspace/runs/<slug>/approvals/<name>.json
# {stage, approved_by, ts, note, run_sha256, inputs, rechecked, rechecked_at}. The trust anchor (R28), in order:
#  1. In a git checkout, refuse if ara/ scripts/ kernel/ templates/ .claude/ avatars/ differ from the last commit
#     (outside git: warn and continue).
#  2. List every earlier approval of the run and ask the human to confirm them on /dev/tty; no terminal and no
#     --yes is a refusal (the agent runs as the same user and could have written one).
#  3. Run the matching gate in STRICT mode (ARA_STRICT=1, ARA_FIXTURES unset, ARA_WORKSPACE pinned to this
#     workspace), which refuses fixture records and re-extracts full-text PDFs; then, for research and finalize,
#     `ara recheck` the same way: every included reference against live Crossref and OpenAlex (N-C1).
#  4. Only then write the approval; `inputs` holds the sha-256 of the approved files and the gates check them.
# approve writes once and never overwrites; reapprove moves the old approval to approvals/history/ first.
# Honours ARA_WORKSPACE like the ara package does. Test-only seams, read only when ARA_TEST_MODE=1 (the guard denies
# setting any of the three): ARA_RECHECK_CMD replaces the live recheck, ARA_TTY replaces /dev/tty.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WS="${ARA_WORKSPACE:-$ROOT/workspace}"

problem() { printf 'WHAT: %s\nWHY: %s\nFIX: %s\n' "$1" "$2" "$3" >&2; exit 1; }
usage() { echo "usage: stage.sh approve|reapprove <slug> <research-plan|research|plan|finalize> [note] [--yes]" >&2; exit 2; }

YES=0; n=$#; i=0
while [ "$i" -lt "$n" ]; do
  a="$1"; shift; i=$((i + 1))
  if [ "$a" = --yes ]; then YES=1; else set -- "$@" "$a"; fi
done
TEST_MODE=0; [ "${ARA_TEST_MODE:-}" = 1 ] && TEST_MODE=1
case "${1:-}" in approve|reapprove) ;; *) usage ;; esac
[ $# -ge 3 ] || usage
CMD="$1"; SLUG="$2"; NAME="$3"; NOTE="${4:-}"

SLUG_RE='^[a-z0-9-]{3,60}$'
[[ "$SLUG" =~ $SLUG_RE ]] ||
  problem "invalid run slug '$SLUG'" "slugs are 3-60 characters of a-z, 0-9 and hyphen" "use the slug of the run, for example my-paper-2026"
case "$NAME" in
  research-plan|research|plan|finalize) ;;
  *) problem "unknown approval '$NAME'" "approvals are research-plan, research, plan and finalize" "use one of those four names" ;;
esac
command -v jq >/dev/null 2>&1 || problem "jq is missing" "stage.sh writes the approval with jq" "install jq (brew install jq)"
if command -v shasum >/dev/null 2>&1; then sha() { shasum -a 256 "$1" | cut -d' ' -f1; }
elif command -v sha256sum >/dev/null 2>&1; then sha() { sha256sum "$1" | cut -d' ' -f1; }
else problem "no sha-256 tool" "the approval records sha-256 hashes" "install coreutils"; fi
PY=python3; [ -x "$ROOT/.venv/bin/python" ] && PY="$ROOT/.venv/bin/python"

[ -d "$WS" ] || problem "no workspace $WS" "the folder does not exist" "check ARA_WORKSPACE, or create the run first"
WS="$(cd "$WS" && pwd)"
RUN="$WS/runs/$SLUG"
[ -f "$RUN/run.json" ] || problem "no run '$SLUG'" "$RUN/run.json does not exist" "create it first: python3 -m ara run new $SLUG --topic <topic>"
OUT="$RUN/approvals/$NAME.json"
if [ "$CMD" = approve ]; then
  [ ! -e "$OUT" ] || problem "approval '$NAME' already given for $SLUG" "approve writes once and never overwrites" \
    "if the run changed and you want to approve it again, run: bash scripts/stage.sh reapprove $SLUG $NAME"
else
  [ -f "$OUT" ] || problem "no approval '$NAME' to replace for $SLUG" "reapprove replaces an existing approval" \
    "run: bash scripts/stage.sh approve $SLUG $NAME"
fi

# 1. The code that runs the gate must be the reviewed, committed code.
if command -v git >/dev/null 2>&1 && git -C "$ROOT" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  DIRTY="$(git -C "$ROOT" status --porcelain -- ara scripts kernel templates .claude avatars)" ||
    problem "git status failed in $ROOT" "stage.sh checks that the code is unchanged before approving" "run git status in $ROOT and fix what it reports"
  [ -z "$DIRTY" ] || problem "the code has changes that are not committed, so nothing was approved" \
    "the approval trusts the code in ara/, scripts/, kernel/, templates/, .claude/ and avatars/, and these files differ from the last commit:
$DIRTY" \
    "review each change (git diff, git status), then commit it or restore it (git restore <file>; delete untracked files you did not make), and run this command again"
else
  echo "warning: $ROOT is not a git checkout, so stage.sh cannot check that the code is unchanged" >&2
fi

# 2. Earlier approvals are shown to the human, who confirms they gave them.
EARLIER=""
for f in "$RUN"/approvals/*.json; do
  [ -f "$f" ] || continue
  b="$(basename "$f" .json)"
  line="$(jq -r --arg n "$b" '"  \($n)  \(.ts // "no time")  \(.note // "")  (approved_by: \(.approved_by // "missing"))"' "$f" 2>/dev/null)" ||
    line="  $b  (unreadable)"
  EARLIER="$EARLIER$line
"
done
if [ -n "$EARLIER" ]; then
  printf 'earlier approvals of %s (name, time, note):\n%s' "$SLUG" "$EARLIER"
  if [ "$YES" = 1 ]; then
    echo "confirmed with --yes"
  else
    TTY=/dev/tty; [ "$TEST_MODE" = 1 ] && [ -n "${ARA_TTY:-}" ] && TTY="$ARA_TTY"
    { : <"$TTY"; } 2>/dev/null ||
      problem "no terminal to confirm the earlier approvals, so nothing was approved" \
        "stage.sh reads your answer from the terminal; the assistant runs as your user, so an approval you did not give could be among those listed above" \
        "run this command in your own terminal, or check the approvals listed above and run it again with --yes"
    printf 'Confirm these earlier approvals are yours [y/N] ' >&2
    ans=""; read -r ans <"$TTY" || true
    case "$ans" in
      y|Y|yes|Yes|YES) ;;
      *) problem "the earlier approvals were not confirmed, so nothing was approved" \
           "an approval you did not give may have been written by someone else (the assistant runs as your user)" \
           "check the files in $RUN/approvals/; delete any you did not give, approve that stage again yourself, then run this command again" ;;
    esac
  fi
fi

INPUTS="$(cd "$ROOT" && "$PY" -E -s -c 'import sys; from ara import run; print(" ".join(run.APPROVAL_INPUTS[sys.argv[1]]))' "$NAME")" ||
  problem "could not read the approval inputs for '$NAME'" "python failed to import ara from $ROOT" "run: make check"
hashes() {
  local f s out='{}'
  for f in $INPUTS; do
    s=""; [ -f "$RUN/$f" ] && s="$(sha "$RUN/$f")"
    out="$(printf '%s' "$out" | jq -c --arg k "$f" --arg v "$s" '. + {($k): $v}')"
  done
  printf '%s' "$out"
}
BEFORE="$(hashes)"

echo "checking gate $NAME for $SLUG in strict mode (fixtures refused, full-text PDFs re-extracted)..."
( unset ARA_FIXTURES; export ARA_STRICT=1 ARA_WORKSPACE="$WS"; cd "$ROOT" && "$PY" -E -s -m ara gate "$NAME" "$SLUG" ) ||
  problem "gate $NAME does not pass for $SLUG in strict mode, so nothing was approved" \
    "an approval is only written for a run whose gate passes with verified data (the problems are printed above)" \
    "fix the problems above (or ask the assistant to), then run this command again"
RECHECKED=false; RECHECKED_AT=""
case "$NAME" in
  research|finalize)
    echo "rechecking the included references of $SLUG against live Crossref and OpenAlex (fixtures refused)..."
    if [ "$TEST_MODE" = 1 ] && [ -n "${ARA_RECHECK_CMD:-}" ]; then
      ARA_WORKSPACE="$WS" "$ARA_RECHECK_CMD" "$SLUG"
    else
      ( unset ARA_FIXTURES; export ARA_STRICT=1 ARA_WORKSPACE="$WS"; cd "$ROOT" && "$PY" -E -s -m ara recheck "$SLUG" )
    fi ||
      problem "the live recheck of $SLUG failed, so nothing was approved" \
        "an approval re-verifies every included reference against Crossref (and abstract evidence against OpenAlex); the problems are printed above" \
        "if the network failed, run this command again later; otherwise fix the records as the problems say, then run it again"
    RECHECKED=true; RECHECKED_AT="$(date -u +%Y-%m-%dT%H:%M:%SZ)" ;;
esac
[ "$(hashes)" = "$BEFORE" ] ||
  problem "the run's files changed while the gate ran, so nothing was approved" \
    "the approval must record exactly the files the gate checked" "run this command again"

mkdir -p "$RUN/approvals" || problem "cannot create $RUN/approvals" "the folder is not writable" "check the permissions of $RUN"
if [ "$CMD" = reapprove ]; then
  OLD="$RUN/approvals/history/$NAME-$(date -u +%Y%m%dT%H%M%SZ)"
  [ -e "$OLD.json" ] && OLD="$OLD-$$"
  OLD="$OLD.json"
  { mkdir -p "$RUN/approvals/history" && [ ! -e "$OLD" ] && mv "$OUT" "$OLD"; } ||
    problem "could not archive $OUT" "mkdir or mv failed, or $OLD already exists" "wait a second and run this command again"
fi
TMP="$OUT.tmp.$$"
jq -n --arg stage "$NAME" --arg ts "$(date -u +%Y-%m-%dT%H:%M:%SZ)" --arg note "$NOTE" \
  --arg sha "$(sha "$RUN/run.json")" --argjson inputs "$BEFORE" --argjson rechecked "$RECHECKED" --arg rat "$RECHECKED_AT" \
  '{stage: $stage, approved_by: "human", ts: $ts, note: $note, run_sha256: $sha, inputs: $inputs,
    rechecked: $rechecked, rechecked_at: (if $rat == "" then null else $rat end)}' > "$TMP" &&
  mv "$TMP" "$OUT" || { rm -f "$TMP"; problem "could not write $OUT" "jq or mv failed" "check the permissions of $RUN/approvals"; }
echo "${CMD}d: $NAME for $SLUG"
