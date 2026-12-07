#!/bin/bash
# Human-only stage approvals. The agent never runs this; the guard denies it.
#   bash scripts/stage.sh approve   <slug> <name> [note] [--yes]
#   bash scripts/stage.sh reapprove <slug> <name> [note] [--yes]
# <name> is research-plan, research, plan or finalize. Writes workspace/runs/<slug>/approvals/<name>.json
# {stage, approved_by, ts, note, run_sha256, inputs, rechecked, rechecked_at, head_sha}. The trust anchor (R28):
#  1. The approval runs the LAST COMMIT's code, never the working tree (H5): in a git checkout, ara/ and templates/
#     are written from HEAD's blobs (git ls-tree + cat-file: no index, attributes, filters or replace refs) into a
#     temp folder; kernel/ and scripts/ (this file too) must equal HEAD's blobs (git hash-object --no-filters) or
#     nothing is approved. Uncommitted, untracked and ignored files are listed as warnings: they cannot reach the
#     approval. Outside git, the .py files of ara/ are copied, with a warning.
#  2. ara runs under a system python3 3.9+ found by a probe (never one under the repo), as -I -S with pycache in the
#     temp folder (H3): neither the repo root nor .venv is on sys.path. Only the PDF worker runs .venv/bin/python.
#  3. Every earlier approval of the run is listed with the code commits since its head_sha (head_sha..HEAD) and the
#     human confirms them on /dev/tty (--yes confirms without one, except when history was rewritten since the
#     last approval). No terminal and no --yes is a refusal: the agent runs as the same user.
#  4. The matching gate runs in STRICT mode (ARA_STRICT=1, ARA_FIXTURES unset, ARA_WORKSPACE pinned), which refuses
#     fixture records and re-extracts full-text PDFs; then, for research and finalize, `ara recheck` the same way:
#     every included reference against live Crossref and OpenAlex (N-C1).
#  5. Only then the approval is written; `inputs` holds the sha-256 of the approved files and the gates check them.
# approve writes once and never overwrites; reapprove moves the old approval to approvals/history/ first.
# Honours ARA_WORKSPACE like the ara package does. Test-only seams, read only when ARA_TEST_MODE=1 (the guard denies
# setting any of them): ARA_RECHECK_CMD replaces the live recheck, ARA_RECHECK_FIXTURES makes the real recheck answer
# from a fixture file, ARA_TTY replaces /dev/tty, ARA_PY_CANDIDATES replaces the python3 search list.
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

TMPD="${TMPDIR:-/tmp}"; TMPD="${TMPD%/}"
SANDBOX="$(mktemp -d "$TMPD/ara-stage.XXXXXX")" || problem "mktemp failed" "stage.sh needs a temp folder" "check that $TMPD is writable"
trap 'rm -rf "$SANDBOX"' EXIT
mkdir "$SANDBOX/root" "$SANDBOX/pyc" || problem "could not prepare $SANDBOX" "stage.sh copies the code to a temp folder" "check that $TMPD is writable"
ROOT_REAL="$(cd "$ROOT" && pwd -P)"
CODE_PATHS="ara scripts kernel templates .claude avatars"

# 1. The code the approval runs is the last commit's.
# Command-line config overrides anything in .git/config that could hide a change from status or hash-object.
git_() { git --no-replace-objects -C "$ROOT" -c core.fsmonitor=false -c core.untrackedCache=false -c core.ignoreStat=false \
  -c core.checkStat=default -c core.trustctime=true -c status.showUntrackedFiles=all "$@"; }
TAB="$(printf '\t')"
tree_of() {  # tree_of <path>...: HEAD's "mode sha<TAB>path" entries, NUL-separated, into $SANDBOX/tree
  git_ ls-tree -r -z HEAD -- "$@" > "$SANDBOX/tree"
}
HEAD_SHA=""
if command -v git >/dev/null 2>&1 && git -C "$ROOT" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  HEAD_SHA="$(git_ rev-parse --verify -q 'HEAD^{commit}')" ||
    problem "the repository has no commit" "the approval runs the code of the last commit" "commit the code first: git add -A && git commit"
  tree_of scripts kernel || problem "git ls-tree failed in $ROOT" "stage.sh checks its own code against HEAD" "run git status in $ROOT and fix what it reports"
  BAD=""
  while IFS= read -r -d '' e; do
    meta="${e%%"$TAB"*}"; p="${e#*"$TAB"}"; want="${meta##* }"
    got="$(git_ hash-object --no-filters -- "$p" 2>/dev/null)"
    [ "$got" = "$want" ] || BAD="$BAD  $p
"
  done < "$SANDBOX/tree"
  [ -z "$BAD" ] || problem "scripts/ or kernel/ differ from the last commit, so nothing was approved" \
    "this script and the hooks must be exactly the committed code (compared byte for byte, no git filters); these files differ or are missing:
$BAD" "review each change (git diff), then commit it or restore it (git restore <file>), and run this command again"
  tree_of ara templates || problem "git ls-tree failed in $ROOT" "stage.sh copies ara/ from HEAD" "run git status in $ROOT"
  while IFS= read -r -d '' e; do
    meta="${e%%"$TAB"*}"; p="${e#*"$TAB"}"; mode="${meta%% *}"; obj="${meta##* }"
    case "$mode" in 100644|100755) ;; *) problem "HEAD has an unsupported entry $p (mode $mode)" \
      "the approval copies only plain files of ara/ and templates/ from the last commit" "replace it with a plain file and commit" ;; esac
    mkdir -p "$SANDBOX/root/$(dirname "$p")" && git_ cat-file blob "$obj" > "$SANDBOX/root/$p" ||
      problem "could not copy $p from HEAD" "git cat-file failed" "run git fsck in $ROOT"
    [ "$mode" = 100755 ] && chmod +x "$SANDBOX/root/$p"
  done < "$SANDBOX/tree"
  [ -f "$SANDBOX/root/ara/cli.py" ] || problem "HEAD has no ara/cli.py" "the approval runs ara from the last commit" "commit the ara package"
  CHANGED="$(git_ status --porcelain --untracked-files=all -- ara templates)"
  [ -z "$CHANGED" ] || printf 'warning: approval uses the last commit; your uncommitted changes are not used:\n%s\n' "$CHANGED" >&2
  OTHER="$(git_ status --porcelain --untracked-files=all -- . ':(exclude)workspace' ':(exclude).venv' ':(exclude)ara' ':(exclude)templates')"
  HIDDEN="$(git_ status --porcelain --ignored --untracked-files=all -- . ':(exclude)workspace' ':(exclude).venv' |
    sed -n 's/^!! //p' | grep -E '\.(py|pth|so|dylib|pyd)"?$|(^|/)sitecustomize[^/]*$')"
  [ -z "$OTHER$HIDDEN" ] || printf 'warning: files that differ from the last commit, untracked or ignored code files (they do not reach the approval):\n%s%s\n' \
    "${OTHER:+$OTHER
}" "$HIDDEN" >&2
else
  echo "warning: $ROOT is not a git checkout, so the approval runs the ara/ files as they are now (not a reviewed commit)" >&2
  ( cd "$ROOT" && find ara -type f -name '*.py' ) | while IFS= read -r p; do
    mkdir -p "$SANDBOX/root/$(dirname "$p")" && cp "$ROOT/$p" "$SANDBOX/root/$p" || exit 1
  done || problem "could not copy ara/ to $SANDBOX" "the approval runs a copy of the code" "check the permissions of $ROOT/ara"
  [ -d "$ROOT/templates" ] && cp -R "$ROOT/templates" "$SANDBOX/root/templates"
fi

# 2. A system python3 3.9+ that works and does not live in the repo; ara runs isolated from the repo and .venv (H3).
resolve() {  # resolve <path>: the path with every symlink followed (BSD readlink has no -f)
  local p="$1" t n=0
  while [ -L "$p" ] && [ "$n" -lt 40 ]; do
    t="$(readlink "$p")"; case "$t" in /*) p="$t" ;; *) p="$(dirname "$p")/$t" ;; esac; n=$((n + 1))
  done
  (cd "$(dirname "$p")" 2>/dev/null && printf '%s/%s\n' "$(pwd -P)" "$(basename "$p")")
}
CANDIDATES="/usr/bin/python3 $(command -v python3 2>/dev/null)"
[ "$TEST_MODE" = 1 ] && [ -n "${ARA_PY_CANDIDATES:-}" ] && CANDIDATES="$ARA_PY_CANDIDATES"
SYSPY=""
for c in $CANDIDATES; do
  [ -x "$c" ] || continue
  r="$(resolve "$c")"; [ -n "$r" ] || continue
  case "$r" in "$ROOT_REAL"/*) echo "warning: skipping $c: it lives in the repository" >&2; continue ;; esac
  "$r" -I -S -c 'import sys; sys.exit(sys.version_info < (3, 9))' >/dev/null 2>&1 && { SYSPY="$r"; break; }
done
[ -n "$SYSPY" ] || problem "no working python3 3.9 or newer outside the repository" \
  "stage.sh runs the gate with the system python3 (tried: $CANDIDATES)" \
  "on macOS run: xcode-select --install; otherwise install python3 3.9 or newer, then run this command again"
ara_py() {  # ara_py <python code> [args]: the code runs with sys.path = the standard library + $SANDBOX/root
  local code="$1"; shift
  ( cd "$SANDBOX/root" && export ARA_ROOT="$ROOT" &&
    "$SYSPY" -I -S -X pycache_prefix="$SANDBOX/pyc" -c "import sys; sys.path.insert(0, sys.argv.pop(1)); $code" "$SANDBOX/root" "$@" )
}
ARA_MAIN='from ara import cli; sys.exit(cli.main(sys.argv[1:]))'

# 3. Earlier approvals and the code commits since the latest one are shown to the human, who confirms them.
EARLIER=""; PREV=""; PREV_HEAD=""
for f in "$RUN"/approvals/*.json; do
  [ -f "$f" ] || continue
  b="$(basename "$f" .json)"
  line="$(jq -r --arg n "$b" '"  \($n)  \(.ts // "no time")  \(.note // "")  (approved_by: \(.approved_by // "missing"), rechecked: \(if .rechecked == true then "true" else "false" end) \(.rechecked_at // ""))"' "$f" 2>/dev/null)" ||
    line="  $b  (unreadable)"
  EARLIER="$EARLIER$line
"
  t="$(jq -r '.ts // empty' "$f" 2>/dev/null)"
  if [ -n "$t" ] && { [ -z "$PREV" ] || [[ "$t" > "$PREV" ]]; }; then
    PREV="$t"; PREV_HEAD="$(jq -r '.head_sha // empty' "$f" 2>/dev/null)"
  fi
done
REWRITTEN=0
if [ -n "$EARLIER" ]; then
  printf 'earlier approvals of %s (name, time, note):\n%s' "$SLUG" "$EARLIER"
  if [ -n "$HEAD_SHA" ]; then
    if [ -n "$PREV_HEAD" ] && git_ cat-file -e "$PREV_HEAD^{commit}" 2>/dev/null &&
       git_ merge-base --is-ancestor "$PREV_HEAD" "$HEAD_SHA" 2>/dev/null; then
      LOG="$(git_ log --oneline "$PREV_HEAD..$HEAD_SHA" -- $CODE_PATHS)"
      printf 'commits to %s since the last approval (%s):\n%s\n' "$CODE_PATHS" "$PREV_HEAD" "${LOG:-  none}"
    else
      REWRITTEN=1
      printf 'history was rewritten since the last approval (its head_sha %s is missing, unknown or not behind HEAD); the last 20 commits to %s:\n%s\n' \
        "${PREV_HEAD:-is missing}" "$CODE_PATHS" "$(git_ log --oneline -20 -- $CODE_PATHS)"
    fi
  fi
  if [ "$YES" = 1 ] && [ "$REWRITTEN" = 0 ]; then
    echo "confirmed with --yes"
  else
    [ "$YES" = 1 ] && echo "--yes does not apply: history was rewritten, so confirm at the terminal" >&2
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
  problem "could not read the approval inputs for '$NAME'" "python failed to import the copy of ara in $SANDBOX/root" "run: make check"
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
  --arg head "$HEAD_SHA" \
  '{stage: $stage, approved_by: "human", ts: $ts, note: $note, run_sha256: $sha, inputs: $inputs,
    rechecked: $rechecked, rechecked_at: (if $rat == "" then null else $rat end),
    head_sha: (if $head == "" then null else $head end)}' > "$TMP" &&
  mv "$TMP" "$OUT" || { rm -f "$TMP"; problem "could not write $OUT" "jq or mv failed" "check the permissions of $RUN/approvals"; }
echo "${CMD}d: $NAME for $SLUG"
