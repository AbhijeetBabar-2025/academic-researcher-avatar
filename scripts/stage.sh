#!/bin/bash
# Human-only stage approvals. The agent never runs this; the guard denies it.
#   bash scripts/stage.sh approve   <slug> <name> [note] [--yes]
#   bash scripts/stage.sh reapprove <slug> <name> [note] [--yes]
# <name> is research-plan, research, plan or finalize. Writes workspace/runs/<slug>/approvals/<name>.json
# {stage, approved_by, ts, note, run_sha256, inputs, rechecked, rechecked_at}. The trust anchor (R28), in order:
#  1. In a git checkout, refuse if anything outside workspace/ and .venv/ differs from the last commit, if an ignored
#     .py/.pth/sitecustomize exists, or if a file is assume-unchanged/skip-worktree (outside git: warn and continue).
#  2. List every earlier approval of the run (and the code commits since the latest one) and ask the human to
#     confirm them on /dev/tty; no terminal and no --yes is a refusal (the agent runs as the same user).
#  3. Run the matching gate in STRICT mode (ARA_STRICT=1, ARA_FIXTURES unset, ARA_WORKSPACE pinned to this
#     workspace) under the system python (H3, see ara_py), which refuses fixture records and re-extracts full-text
#     PDFs; then, for research and finalize, `ara recheck` the same way: every included reference against live
#     Crossref and OpenAlex (N-C1).
#  4. Only then write the approval; `inputs` holds the sha-256 of the approved files and the gates check them.
# approve writes once and never overwrites; reapprove moves the old approval to approvals/history/ first.
# Honours ARA_WORKSPACE like the ara package does. Test-only seams, read only when ARA_TEST_MODE=1 (the guard denies
# setting any of them): ARA_RECHECK_CMD replaces the live recheck, ARA_RECHECK_FIXTURES makes the real recheck answer
# from a fixture file, ARA_TTY replaces /dev/tty.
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
# H3: ara runs under the system interpreter, isolated (-I: no PYTHON* variables, no script or current directory on
# sys.path; -S: no site-packages, no .pth, no sitecustomize; pycache in a fresh folder, so no planted .pyc), from a
# temp folder whose only entry is a symlink to <ROOT>/ara. The repo root and .venv are never on sys.path; only the PDF
# worker (ara/adapters/pdf.py) runs .venv/bin/python, for pypdf.
SYSPY=/usr/bin/python3; [ -x "$SYSPY" ] || SYSPY="$(command -v python3)" ||
  problem "python3 is missing" "stage.sh runs the gate with the system python3" "install python3 (3.9 or newer)"
TMPD="${TMPDIR:-/tmp}"; TMPD="${TMPD%/}"
SANDBOX="$(mktemp -d "$TMPD/ara-stage.XXXXXX")" || problem "mktemp failed" "stage.sh needs a temp folder" "check that $TMPD is writable"
trap 'rm -rf "$SANDBOX"' EXIT
{ mkdir "$SANDBOX/path" "$SANDBOX/pyc" && ln -s "$ROOT/ara" "$SANDBOX/path/ara"; } ||
  problem "could not prepare $SANDBOX" "stage.sh imports ara from a temp folder" "check that $TMPD is writable"
ara_py() {  # ara_py <python code> [args]: the code runs with sys.path = the standard library + $SANDBOX/path
  local code="$1"; shift
  ( cd "$SANDBOX/path" &&
    "$SYSPY" -I -S -X pycache_prefix="$SANDBOX/pyc" -c "import sys; sys.path.insert(0, sys.argv.pop(1)); $code" "$SANDBOX/path" "$@" )
}
ARA_MAIN='from ara import cli; sys.exit(cli.main(sys.argv[1:]))'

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

# 1. The code that runs the gate must be the reviewed, committed code (H4): the whole tree except workspace/ and
# .venv/, untracked files too, ignored Python files, and no index flags that hide a change. Config that could hide a
# change (fsmonitor, untracked cache, ignoreStat, showUntrackedFiles) is overridden on the command line.
git_() { git -C "$ROOT" -c core.fsmonitor=false -c core.untrackedCache=false -c core.ignoreStat=false \
  -c status.showUntrackedFiles=all "$@"; }
IN_GIT=0
if command -v git >/dev/null 2>&1 && git -C "$ROOT" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  IN_GIT=1
  REVIEW="review each change (git diff, git status), then commit it or restore it (git restore <file>; delete files you did not make), and run this command again"
  DIRTY="$(git_ status --porcelain --untracked-files=all -- . ':(exclude)workspace' ':(exclude).venv')" ||
    problem "git status failed in $ROOT" "stage.sh checks that the code is unchanged before approving" "run git status in $ROOT and fix what it reports"
  [ -z "$DIRTY" ] || problem "the repository has changes that are not committed, so nothing was approved" \
    "the approval trusts everything in the repository except workspace/ and .venv/, and these files differ from the last commit:
$DIRTY" "$REVIEW"
  HIDDEN="$(git_ status --porcelain --ignored --untracked-files=all -- . ':(exclude)workspace' ':(exclude).venv' |
    sed -n 's/^!! //p' | grep -E '(\.py|\.pth)"?$|(^|/)sitecustomize[^/]*$')"
  [ -z "$HIDDEN" ] || problem "the repository has ignored Python files, so nothing was approved" \
    "an ignored .py, .pth or sitecustomize file is not shown by git status but can change what Python runs:
$HIDDEN" "delete these files (check what they do first), then run this command again"
  FLAGGED="$(git_ ls-files -v | grep -E '^([a-z]|S) ')"
  [ -z "$FLAGGED" ] || problem "files are marked assume-unchanged or skip-worktree, so nothing was approved" \
    "git does not report changes to these files (a lowercase tag is assume-unchanged, S is skip-worktree):
$FLAGGED" "run: git update-index --no-assume-unchanged --no-skip-worktree <file> for each, then $REVIEW"
else
  echo "warning: $ROOT is not a git checkout, so stage.sh cannot check that the code is unchanged" >&2
fi

# 2. Earlier approvals are shown to the human, who confirms they gave them.
EARLIER=""
for f in "$RUN"/approvals/*.json; do
  [ -f "$f" ] || continue
  b="$(basename "$f" .json)"
  line="$(jq -r --arg n "$b" '"  \($n)  \(.ts // "no time")  \(.note // "")  (approved_by: \(.approved_by // "missing"), rechecked: \(if .rechecked == true then "true" else "false" end) \(.rechecked_at // ""))"' "$f" 2>/dev/null)" ||
    line="  $b  (unreadable)"
  t="$(jq -r '.ts // empty' "$f" 2>/dev/null)"
  [ -n "$t" ] && { [ -z "${PREV:-}" ] || [[ "$t" > "$PREV" ]]; } && PREV="$t"
  EARLIER="$EARLIER$line
"
done
if [ -n "$EARLIER" ]; then
  printf 'earlier approvals of %s (name, time, note):\n%s' "$SLUG" "$EARLIER"
  if [ "$IN_GIT" = 1 ] && [ -n "${PREV:-}" ]; then
    LOG="$(git_ log --oneline --since="$PREV" -- ara scripts kernel templates .claude avatars 2>/dev/null)"
    printf 'commits to ara scripts kernel templates .claude avatars since the last approval (%s):\n%s\n' "$PREV" "${LOG:-  none}"
  fi
  if [ "$YES" = 1 ]; then
    echo "confirmed with --yes"
  else
    TTY=/dev/tty; [ "$TEST_MODE" = 1 ] && [ -n "${ARA_TTY:-}" ] && TTY="$ARA_TTY"
    { : <"$TTY"; } 2>/dev/null ||
      problem "no terminal to confirm the earlier approvals, so nothing was approved" \
        "stage.sh reads your answer from the terminal; the assistant runs as your user, so an approval you did not give could be among those listed above" \
        "run this command in your own terminal and answer the question there"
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

INPUTS="$(ara_py 'from ara import run; print(" ".join(run.APPROVAL_INPUTS[sys.argv[1]]))' "$NAME")" ||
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
( unset ARA_FIXTURES; export ARA_STRICT=1 ARA_WORKSPACE="$WS"; ara_py "$ARA_MAIN" gate "$NAME" "$SLUG" ) ||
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
      ( unset ARA_FIXTURES; export ARA_STRICT=1 ARA_WORKSPACE="$WS"
        # test only: the real recheck answers from a fixture file (tests/sh/stage-approve.sh); never the gate
        [ "$TEST_MODE" = 1 ] && [ -n "${ARA_RECHECK_FIXTURES:-}" ] && export ARA_FIXTURES="$ARA_RECHECK_FIXTURES"
        ara_py "$ARA_MAIN" recheck "$SLUG" )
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
