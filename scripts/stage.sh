#!/bin/bash
# Human-only stage approvals. The agent never runs this; the guard denies it.
#   bash scripts/stage.sh approve   <slug> <name> [note] [--yes]
#   bash scripts/stage.sh reapprove <slug> <name> [note] [--yes]
#   bash scripts/stage.sh adopt     <slug>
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
#     human confirms them on /dev/tty (--yes confirms without one, except when the last approval has no head_sha,
#     history was rewritten since it, or more than 5000 commits followed it: then git log lists them, H9). Commits
#     behind head_sha are never listed again. No terminal and no --yes is a refusal: the agent runs as the same user.
#     Before any of this, .git must be a plain folder in the repo, info/grafts must not exist, git fsck --full must
#     pass, and every commit, tree and blob used is hashed once and used as read (H6, H8). A .git git cannot read is
#     refused; with no .git at all the terminal answer is required (--yes ignored). Control characters are stripped
#     from everything shown.
#  4. The matching gate runs in STRICT mode (ARA_STRICT=1, ARA_FIXTURES unset, ARA_WORKSPACE pinned), which refuses
#     fixture records and re-extracts full-text PDFs; then, for research and finalize, `ara recheck` the same way:
#     every included reference against live Crossref and OpenAlex (N-C1).
#  5. Only then the approval is written; `inputs` holds the sha-256 of the approved files and the gates check them.
# approve writes once and never overwrites; reapprove moves the old approval to approvals/history/ first.
# The approval ledger (L3, L6, L7): each approval is also recorded, by the sha-256 of its bytes, in
# <passwd home>/.local/share/ara/approvals/<sha-256 of the workspace realpath>/<slug>/<name>.json, outside the repo
# (the gates read it with ara/ledger.py). The entry is written before the approval, under <that folder>/.lock, and
# on reapprove the old entry moves to <that folder>/history/. Every other approval of the run must be in the ledger
# (reapprove's own may not be), and the commit list starts only at a recorded one.
# adopt (L8) records a run's existing approvals (one given before the ledger existed, or a moved workspace): it lists
# each with its ledger state, always asks at the terminal (--yes does not apply), and under the lock records each one
# that is not in the ledger or differs (that entry moves to history/ first). It runs no gate, no git and no ara code.
# Honours ARA_WORKSPACE like the ara package does. Test-only seams, read only when ARA_TEST_MODE=1 (the guard denies
# setting any of them): ARA_RECHECK_CMD replaces the live recheck, ARA_RECHECK_FIXTURES makes the real recheck answer
# from a fixture file, ARA_TTY replaces /dev/tty, ARA_PY_CANDIDATES replaces the python3 search list,
# ARA_WALK_LIMIT lowers the commit walk limit (5000), ARA_LEDGER_DIR replaces the ledger folder (default in test
# mode: <workspace realpath>/.ara-ledger).
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WS="${ARA_WORKSPACE:-$ROOT/workspace}"

# clean: every line of shown text (commit subjects, paths, problems) through `safe`; before jq is known to exist,
# only the control characters are dropped (keeping tab and newline).
clean() {
  if command -v jq >/dev/null 2>&1; then LC_ALL=C tr -d '\000-\010\013-\037\177' | jq -R -r "$SAFE"'safe'
  else LC_ALL=C tr -d '\000-\010\013-\037\177'; fi
}
# jq defs for one shown field: `safe` turns C0/C1 controls, DEL (newline and tab too), the bidi and isolate marks
# (U+061C, U+200E, U+200F, U+202A-U+202E, U+2066-U+2069), the line and paragraph separators (U+2028, U+2029) and the
# zero-width space (U+200B) into "?", so a field cannot fake a line, hide text or reorder one; `cap` cuts at 200
# characters. explode/implode only (jq 1.5+), no regex.
SAFE='def safe: tostring | explode | map(if . < 32 or (. >= 127 and . < 160) or . == 1564 or . == 8203 or . == 8206
  or . == 8207 or . == 8232 or . == 8233 or (. >= 8234 and . <= 8238) or (. >= 8294 and . <= 8297) then 63
  else . end) | implode;
def cap: if length > 200 then .[0:200] + "..." else . end; '
shown() { jq -rn --arg s "$1" "$SAFE"'$s | safe'; }  # shown <text>: the text as one safe line
problem() { printf 'WHAT: %s\nWHY: %s\nFIX: %s\n' "$1" "$2" "$3" | clean >&2; exit 1; }
usage() { printf '%s\n' "usage: stage.sh approve|reapprove <slug> <research-plan|research|plan|finalize> [note] [--yes]" \
  "       stage.sh adopt <slug>" >&2; exit 2; }

YES=0; n=$#; i=0
while [ "$i" -lt "$n" ]; do
  a="$1"; shift; i=$((i + 1))
  if [ "$a" = --yes ]; then YES=1; else set -- "$@" "$a"; fi
done
TEST_MODE=0; [ "${ARA_TEST_MODE:-}" = 1 ] && TEST_MODE=1
case "${1:-}" in
  approve|reapprove) [ $# -ge 3 ] || usage ;;
  adopt) [ $# -eq 2 ] || usage ;;
  *) usage ;;
esac
CMD="$1"; SLUG="$2"; NAME="${3:-}"; NOTE="${4:-}"

SLUG_RE='^[a-z0-9-]{3,60}$'
[[ "$SLUG" =~ $SLUG_RE ]] ||
  problem "invalid run slug '$SLUG'" "slugs are 3-60 characters of a-z, 0-9 and hyphen" "use the slug of the run, for example my-paper-2026"
[ "$CMD" = adopt ] || case "$NAME" in
  research-plan|research|plan|finalize) ;;
  *) problem "unknown approval '$NAME'" "approvals are research-plan, research, plan and finalize" "use one of those four names" ;;
esac
command -v jq >/dev/null 2>&1 || problem "jq is missing" "stage.sh writes the approval with jq" "install jq (brew install jq)"
if command -v shasum >/dev/null 2>&1; then sha() { shasum -a 256 "$1" | cut -d' ' -f1; }; shas() { shasum -a 256 | cut -d' ' -f1; }
elif command -v sha256sum >/dev/null 2>&1; then sha() { sha256sum "$1" | cut -d' ' -f1; }; shas() { sha256sum | cut -d' ' -f1; }
else problem "no sha-256 tool" "the approval records sha-256 hashes" "install coreutils"; fi
[ -d "$WS" ] || problem "no workspace $WS" "the folder does not exist" "check ARA_WORKSPACE, or create the run first"
WS="$(cd "$WS" && pwd)"
RUN="$WS/runs/$SLUG"
[ -f "$RUN/run.json" ] || problem "no run '$SLUG'" "$RUN/run.json does not exist" "create it first: python3 -m ara run new $SLUG --topic <topic>"
OUT="$RUN/approvals/$NAME.json"
if [ "$CMD" = approve ]; then
  [ ! -e "$OUT" ] || problem "approval '$NAME' already given for $SLUG" "approve writes once and never overwrites" \
    "if the run changed and you want to approve it again, run: bash scripts/stage.sh reapprove $SLUG $NAME"
elif [ "$CMD" = reapprove ]; then
  [ -f "$OUT" ] || problem "no approval '$NAME' to replace for $SLUG" "reapprove replaces an existing approval" \
    "run: bash scripts/stage.sh approve $SLUG $NAME"
fi

TMPD="${TMPDIR:-/tmp}"; TMPD="${TMPD%/}"
SANDBOX="$(mktemp -d "$TMPD/ara-stage.XXXXXX")" || problem "mktemp failed" "stage.sh needs a temp folder" "check that $TMPD is writable"
TMP=""; LOCK=""; MOVED=""  # the approval's temp file, the ledger lock once held, and whether the old entry moved
trap 'rm -rf "$SANDBOX"; [ -z "$TMP" ] || rm -f "$TMP"; [ -z "$LOCK" ] || rmdir "$LOCK"' EXIT
mkdir "$SANDBOX/root" "$SANDBOX/pyc" || problem "could not prepare $SANDBOX" "stage.sh copies the code to a temp folder" "check that $TMPD is writable"
ROOT_REAL="$(cd "$ROOT" && pwd -P)"
CODE_PATHS="ara scripts kernel templates .claude avatars"

# 1. A system python3 3.9+ that works and does not live in the repo; ara runs isolated from the repo and .venv (H3).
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

# The approval ledger (L2, L3): the same path as ara/ledger.py's entry_path. Home comes from the password database,
# never HOME or XDG_*; only test mode moves the ledger (ARA_LEDGER_DIR, else into the workspace).
WSREAL="$(cd "$WS" && pwd -P)"; HOMEPW=""
if [ "$TEST_MODE" = 1 ]; then
  LBASE="$WSREAL/.ara-ledger"
  [ "$TEST_MODE" = 1 ] && [ -n "${ARA_LEDGER_DIR:-}" ] && LBASE="$("$SYSPY" -I -S -c 'import os, sys; print(os.path.abspath(sys.argv[1]))' "$ARA_LEDGER_DIR")"
else
  HOMEPW="$("$SYSPY" -I -S -c 'import os, pwd; print(pwd.getpwuid(os.getuid()).pw_dir)' 2>/dev/null)"
  case "$HOMEPW" in /*) ;; *) problem "cannot find your home folder, so nothing was approved" \
    "the approval ledger lives under the home folder of user id $(id -u) in the password database, which has none" \
    "run stage.sh as a user with a password entry (a normal login account)" ;; esac
  LBASE="$HOMEPW/.local/share/ara/approvals"
fi
LRUN="$LBASE/$(printf '%s' "$WSREAL" | shas)/$SLUG"
ledger_state() {  # ledger_state <name>: ok, missing or differs; the check ara/ledger.py makes (L4)
  local e="$LRUN/$1.json" a="$RUN/approvals/$1.json"
  [ -e "$e" ] || [ -L "$e" ] || { echo missing; return; }
  if [ -f "$e" ] && [ -f "$a" ] && jq -s -e --arg h "$(sha "$a")" --arg s "$SLUG" --arg n "$1" --arg w "$WSREAL" \
       'length == 1 and (.[0] | type == "object" and .sha256 == $h and .slug == $s and .name == $n and .workspace == $w)' \
       "$e" >/dev/null 2>&1
  then echo ok; else echo differs; fi
}
ledger_write() {  # ledger_write <name> <approval-file>: record the file's bytes as <name>'s entry (L1), temp then mv
  local t="$LRUN/.$1.json.tmp.$$"
  mkdir -p "$LRUN" && jq -n --arg h "$(sha "$2")" --arg s "$SLUG" --arg n "$1" --arg w "$WSREAL" \
    --arg ts "$(date -u +%Y-%m-%dT%H:%M:%SZ)" '{sha256: $h, slug: $s, name: $n, ts: $ts, workspace: $w}' > "$t" &&
    mv "$t" "$LRUN/$1.json" || { rm -f "$t"; return 1; }
}
take_lock() {  # take_lock <verb>: hold $LRUN/.lock (released by the EXIT trap) or refuse; <verb> as in "nothing was <verb>"
  mkdir -p "$LRUN" || problem "cannot create the approval ledger folder $LRUN, so nothing was $1" \
    "stage.sh records every approval there" "nothing was $1; check that you can write $LBASE, then run this command again"
  mkdir "$LRUN/.lock" 2>/dev/null || problem "another stage.sh is recording an approval for $SLUG" \
    "stage.sh records one approval of a run at a time, and $LRUN/.lock exists" \
    "wait for it to finish; if none is running, remove $LRUN/.lock"
  LOCK="$LRUN/.lock"
}
confirm() {  # confirm <question> <verb>: 0 when the human answers y at the terminal, 1 otherwise; no terminal refuses
  local ans="" tty=/dev/tty
  [ "$TEST_MODE" = 1 ] && [ -n "${ARA_TTY:-}" ] && tty="$ARA_TTY"
  { : <"$tty"; } 2>/dev/null ||
    problem "no terminal to confirm, so nothing was $2" \
      "stage.sh reads your answer from the terminal; the assistant runs as your user, so what is listed above must be confirmed by you" \
      "run this command in your own terminal and answer the question there"
  printf '%s [y/N] ' "$1" >&2
  read -r ans <"$tty" || true
  case "$ans" in y|Y|yes|Yes|YES) return 0 ;; *) return 1 ;; esac
}

# 2. Earlier approvals of the run; the commit list starts at the latest recorded one's head_sha. Every other approval
# must be in the ledger (L7): an unrecorded one may be planted, with a later ts and head_sha = HEAD to hide commits.
EARLIER=""; PREV=""; PREV_HEAD=""; UNREC=""
for f in "$RUN"/approvals/*.json; do
  [ -f "$f" ] || continue
  b="$(basename "$f" .json)"
  line="$(jq -s -r --arg n "$b" "$SAFE"'if length != 1 then error("not one document") else .[0] end | "  \($n | safe)  \(.ts // "no time" | safe | cap)  \(.note // "" | safe | cap)  (approved_by: \(.approved_by // "missing" | safe | cap), rechecked: \(if .rechecked == true then "true" else "false" end) \(.rechecked_at // "" | safe | cap))"' "$f" 2>/dev/null)" ||
    line="  $(shown "$b")  (unreadable)"
  EARLIER="$EARLIER$line
"
  case "$b" in research-plan|research|plan|finalize) ;; *) continue ;; esac  # only these four are approvals
  st="$(ledger_state "$b")"
  if [ "$st" != ok ]; then
    [ "$CMD" = reapprove ] && [ "$b" = "$NAME" ] || UNREC="$UNREC${UNREC:+, }$b ($st)"
    continue
  fi
  t="$(jq -r '.ts // empty' "$f" 2>/dev/null)"
  if [ -n "$t" ] && { [ -z "$PREV" ] || [[ "$t" > "$PREV" ]]; }; then
    PREV="$t"; PREV_HEAD="$(jq -r '.head_sha // empty' "$f" 2>/dev/null)"
  fi
done
[ -z "$UNREC" ] || [ "$CMD" = adopt ] || problem "earlier approvals of $SLUG are not in the approval ledger, so nothing was approved: $UNREC" \
  "stage.sh records every approval it writes, by its sha-256, in $LRUN, outside the repository where the assistant cannot write; an approval missing there, or differing from its record, may not be yours" \
  "if you gave each of them in your own terminal, record them with: bash scripts/stage.sh adopt $SLUG (in your own terminal), then run this command again; delete any approval you did not give"

# adopt (L8): list every approval with its ledger state, ask at the terminal (never --yes), and record, under the lock,
# the bytes shown for each one that is not in the ledger or differs. No gate, no git, no ara code.
if [ "$CMD" = adopt ]; then
  [ "$YES" = 1 ] && echo "--yes does not apply to adopt: review the approvals listed below and confirm at the terminal" >&2
  mkdir "$SANDBOX/adopt" || problem "could not prepare $SANDBOX/adopt" "adopt keeps a copy of the bytes it shows you" "check that $TMPD is writable"
  LIST=""; TODO=""; DIFFS=""; DNAMES=""; FOUND=0
  for f in "$RUN"/approvals/*.json; do
    [ -e "$f" ] || [ -L "$f" ] || continue
    b="$(basename "$f" .json)"; c="$SANDBOX/adopt/$b.json"
    case "$b" in
      research-plan|research|plan|finalize) ;;
      *) printf 'warning: skipping %s: approvals are research-plan, research, plan and finalize\n' "$(shown "$f")" >&2; continue ;;
    esac
    { [ -f "$f" ] && [ ! -L "$f" ] && cp "$f" "$c" && jq -s -e 'length == 1 and (.[0] | type == "object")' "$c" >/dev/null 2>&1; } || {
      printf 'warning: skipping %s: it is not a regular file holding one JSON object, so it cannot be adopted\n' "$(shown "$f")" >&2
      continue; }
    FOUND=1; m="*"; st="$(ledger_state "$b")"
    case "$st" in
      ok) s="in the ledger"; m=" " ;;
      missing) s="not in the ledger"; TODO="$TODO $b" ;;
      *) s="differs from the ledger"; TODO="$TODO $b"; DNAMES="$DNAMES $b"
         now="$(sha "$c")"
         rec="$(jq -s -r "$SAFE"'if length == 1 and (.[0] | type) == "object" then .[0].sha256 // "none" | safe else "unreadable" end' "$LRUN/$b.json" 2>/dev/null)"
         if [ "$rec" = "$now" ]; then
           DIFFS="$DIFFS  $b: its ledger entry $LRUN/$b.json records these bytes but for another slug, name or workspace
"
         else
           DIFFS="$DIFFS  $b: approvals/$b.json changed since the approval recorded in $LRUN/$b.json (sha-256 now $now, recorded ${rec:-unreadable})
"
         fi
         ;;
    esac
    LIST="$LIST$(jq -r --arg n "$b" --arg m "$m" --arg s "$s" "$SAFE"'"\($m) \($n)  stage: \(.stage // "missing" | safe | cap)  \(.ts // "no time" | safe | cap)  note: \(.note // "" | safe | cap)  approved_by: \(.approved_by // "missing" | safe | cap)  rechecked: \(if has("rechecked") then .rechecked else "missing" end | safe | cap)  [\($s)]"' "$c")
"
  done
  [ "$FOUND" = 1 ] || problem "no approvals of $SLUG to adopt" \
    "adopt records the approvals in $RUN/approvals/ (research-plan.json, research.json, plan.json, finalize.json), and there are none" \
    "approve a stage in your own terminal: bash scripts/stage.sh approve $SLUG <research-plan|research|plan|finalize>"
  # The advice for a differing approval must work as given: reapprove refuses while any OTHER approval is not in the
  # ledger (L7), so with others to adopt the differing one is set aside, the others adopted, and its stage approved.
  set -- $TODO
  for b in $DNAMES; do
    if [ $# -eq 1 ]; then
      DIFFS="$DIFFS  unless you made the change to $b yourself, do not adopt it: answer n and run bash scripts/stage.sh reapprove $SLUG $b
"
    else
      DIFFS="$DIFFS  unless you made the change to $b yourself, do not adopt it: answer n, set it aside with
    mkdir -p '$RUN/approvals/history' && mv -n '$RUN/approvals/$b.json' '$RUN/approvals/history/$b-set-aside-$(date -u +%Y%m%dT%H%M%SZ)-$$.json'
  then run bash scripts/stage.sh adopt $SLUG again for the others, and then bash scripts/stage.sh approve $SLUG $b
  (reapprove would be refused while the others are not in the ledger)
"
    fi
  done
  printf 'approvals of %s (name, stage, time, note, approved_by, rechecked, ledger; * = to be recorded as yours):\n%s' "$SLUG" "$LIST" | clean
  if [ -z "$TODO" ]; then echo "nothing to adopt: every approval of $SLUG is in the ledger"; exit 0; fi
  [ -z "$DIFFS" ] || printf 'differs from the ledger: the approval is not the one stage.sh recorded:\n%s' "$DIFFS" | clean
  confirm "Record the approvals marked above as yours? Answer y only if you gave each one in your own terminal" adopted ||
    problem "not confirmed, so nothing was adopted" \
      "an approval you did not give may be among those listed above (the assistant runs as your user)" \
      "check the files in $RUN/approvals/; delete any approval you did not give and approve that stage again yourself (bash scripts/stage.sh approve $SLUG <name>), or replace it with bash scripts/stage.sh reapprove $SLUG <name>"
  take_lock adopted
  DONE=""
  for b in $TODO; do
    f="$RUN/approvals/$b.json"; c="$SANDBOX/adopt/$b.json"
    { [ ! -L "$f" ] && cmp -s "$c" "$f"; } ||
      problem "approvals/$b.json of $SLUG changed while you were confirming, so it was not adopted${DONE:+ (adopted before it: $DONE)}" \
        "adopt records only the bytes it showed you" "run this command again and review what it lists"
    [ "$(ledger_state "$b")" = ok ] && continue  # recorded meanwhile
    MOVED=""; OLDE=""
    if [ -e "$LRUN/$b.json" ] || [ -L "$LRUN/$b.json" ]; then  # differs: the old entry moves to history/ first
      OLDE="$LRUN/history/$b-$(date -u +%Y%m%dT%H%M%SZ)"; [ -e "$OLDE.json" ] && OLDE="$OLDE-$$"; OLDE="$OLDE.json"
      { mkdir -p "$LRUN/history" && [ ! -e "$OLDE" ] && mv "$LRUN/$b.json" "$OLDE" && MOVED=1; } ||
        problem "could not move the old ledger entry of $b to $LRUN/history, so $b was not adopted${DONE:+ (adopted before it: $DONE)}" \
          "mkdir or mv failed, or $OLDE already exists" "wait a second and run this command again"
    fi
    ledger_write "$b" "$c" || { [ -z "$MOVED" ] || mv "$OLDE" "$LRUN/$b.json"  # the old entry goes back
      problem "could not record $b in the approval ledger ($LRUN/$b.json), so $b was not adopted${DONE:+ (adopted before it: $DONE)}" \
        "jq, mkdir or mv failed in $LRUN" "check that you can write $LRUN, then run this command again"; }
    DONE="$DONE${DONE:+, }$b"
  done
  if [ -n "$DONE" ]; then echo "adopted: $DONE for $SLUG"; else echo "nothing to adopt: every approval of $SLUG is in the ledger"; fi
  exit 0
fi

# 3. The code the approval runs is the last commit's (H5), read from a verified object store (H6, H8).
# git runs on this repo's own .git only (no GIT_* redirection, no grafts, no replace refs), and command-line config
# overrides anything in .git/config that could hide a change from status or hash-object.
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_COMMON_DIR \
  GIT_NAMESPACE GIT_REPLACE_REF_BASE GIT_CONFIG_PARAMETERS GIT_CONFIG_COUNT
git_() { GIT_GRAFT_FILE=/dev/null git --no-replace-objects -C "$ROOT_REAL" -c advice.graftFileDeprecated=false \
  -c core.fsmonitor=false -c core.untrackedCache=false -c core.ignoreStat=false -c core.checkStat=default \
  -c core.trustctime=true -c status.showUntrackedFiles=all "$@"; }
FSCK_FIX="run git fsck yourself and restore from a clean clone or your remote"
# The reader asks one `git cat-file --batch` for each object once, hashes the bytes it got and uses those same bytes
# (no second read): it writes ara/ and templates/ from HEAD, compares scripts/ and kernel/ on disk with HEAD's ids,
# and walks the commits from HEAD back to the last approval's head_sha to list the ones that touch the code.
# Output lines: "bad<TAB>path", "state<TAB>ok|nohead|rewritten", "log<TAB>line". Exit 3: an object does not match
# its id; exit 4: an entry stage.sh does not copy.
GIT_READER='
import hashlib, os, subprocess, sys
root, dest, fmt, head, prev, limit = sys.argv[1:7]
limit = int(limit)
H = hashlib.sha256 if fmt == "sha256" else hashlib.sha1
N = H().digest_size
CODE = (b"ara", b"scripts", b"kernel", b"templates", b".claude", b"avatars")
git = subprocess.Popen(["git", "--no-replace-objects", "-C", root, "-c", "advice.graftFileDeprecated=false",
                        "cat-file", "--batch"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                       env=dict(os.environ, GIT_GRAFT_FILE="/dev/null"))
seen, at = {}, [head]
def fail(code, msg):
    sys.stderr.write(msg + "\n"); sys.exit(code)
def read(oid, typ, optional=False):
    if oid in seen:
        return seen[oid]
    git.stdin.write(oid.encode() + b"\n"); git.stdin.flush()
    hdr = git.stdout.readline().split()
    if optional and len(hdr) == 3 and hdr[0].decode() == oid and hdr[1].decode() != typ:
        git.stdout.read(int(hdr[2]) + 1); return None
    if optional and len(hdr) == 2 and hdr[1] == b"missing":
        return None
    if len(hdr) != 3 or hdr[0].decode() != oid:
        fail(3, "%s %s is missing" % (typ, oid))
    t, n = hdr[1], int(hdr[2])
    data = git.stdout.read(n); git.stdout.read(1)
    if t.decode() != typ or H(t + b" %d\0" % n + data).hexdigest() != oid:
        fail(3, "%s %s" % (typ, oid))
    seen[oid] = data
    return data
def tree(oid):
    data, i, out = read(oid, "tree"), 0, []
    while i < len(data):
        sp = data.index(b" ", i); nul = data.index(b"\0", sp)
        name = data[sp + 1:nul]
        if not name or b"/" in name or name in (b".", b"..") or name.lower() == b".git":
            fail(4 if at[0] == head else 5, "%scommit %s has a tree entry named %r" % (
                "HEAD, " if at[0] == head else "", at[0], name))
        out.append((data[i:sp], name, data[nul + 1:nul + 1 + N].hex())); i = nul + 1 + N
    return out
def commit(oid):
    text = read(oid, "commit").decode("utf-8", "replace")
    hdr, _, msg = text.partition("\n\n")
    lines = hdr.split("\n")
    t = [l[5:] for l in lines if l.startswith("tree ")][0]
    parents = [l[7:] for l in lines if l.startswith("parent ")]
    return t, parents, (msg.strip().split("\n") or [""])[0]
def blob_id(data):
    return H(b"blob %d\0" % len(data) + data).hexdigest()
def walk(oid, prefix, copy):
    for mode, name, sub in tree(oid):
        p = prefix + "/" + name.decode("utf-8", "surrogateescape")
        if mode == b"40000":
            walk(sub, p, copy)
        elif copy:
            if mode not in (b"100644", b"100755"):
                fail(4, "HEAD has an unsupported entry %s (mode %s)" % (p, mode.decode()))
            target = os.path.join(dest, p)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "wb") as f:
                f.write(read(sub, "blob"))
            if mode == b"100755":
                os.chmod(target, 0o755)
        else:
            disk = os.path.join(root, p)
            ok = mode in (b"100644", b"100755") and os.path.isfile(disk) and not os.path.islink(disk)
            if ok:
                with open(disk, "rb") as f:
                    ok = blob_id(f.read()) == sub
            if not ok:
                print("bad\t" + p)
top, _, _ = commit(head)
entries = {name: (mode, sub) for mode, name, sub in tree(top)}
for name, copy in ((b"ara", True), (b"templates", True), (b"scripts", False), (b"kernel", False)):
    if name in entries and entries[name][0] == b"40000":
        walk(entries[name][1], name.decode(), copy)
def code_ids(c):
    at[0] = c
    t = dict((name, sub) for mode, name, sub in tree(commit(c)[0]))
    return tuple(t.get(n) for n in CODE)
def touches(c):
    parents = commit(c)[1]
    mine = code_ids(c)
    return not parents or any(code_ids(p) != mine for p in parents)
def line(c):
    return "log\t%s %s" % (c[:7], commit(c)[2])
approved, todo = set(), []
if prev and len(prev) == len(head) and read(prev, "commit", True) is not None:
    todo = [prev]
while todo and len(approved) < 20 * limit:
    c = todo.pop()
    if c not in approved:
        approved.add(c); todo.extend(commit(c)[1])
queue, visited, found, cut, listed = [head], set(), False, False, []
while queue:
    c = queue.pop(0)
    if c in approved:
        found = found or c == prev
        continue
    if c in visited:
        continue
    if len(visited) >= limit:
        cut = True
        break
    visited.add(c)
    if touches(c):
        listed.append(c)
    queue.extend(commit(c)[1])
if not prev:
    print("state\tnohead"); listed = listed[:20]
elif cut and approved:
    print("state\tlimit"); listed = []
elif not found:
    print("state\trewritten"); listed = listed[:20]
else:
    print("state\tok")
for c in listed:
    print(line(c))
'
HEAD_SHA=""; NOGIT=0; STATE=""; LOG=""
if [ -e "$ROOT_REAL/.git" ] || [ -L "$ROOT_REAL/.git" ]; then
  command -v git >/dev/null 2>&1 || problem "git is missing" "this folder is a git checkout and the approval reads the last commit" "install git"
  GITDIR="$(git -C "$ROOT_REAL" rev-parse --absolute-git-dir 2>/dev/null)" ||
    problem "$ROOT_REAL/.git exists but git does not recognise the repository, so nothing was approved" \
      "a damaged or replaced .git (garbage in .git/HEAD, a broken symlink, a gitdir file pointing nowhere) must not make the approval fall back to the files on disk" \
      "$FSCK_FIX"
  { [ "$GITDIR" = "$ROOT_REAL/.git" ] && [ -d "$ROOT_REAL/.git" ] && [ ! -L "$ROOT_REAL/.git" ]; } ||
    problem "the repository's .git is not a plain folder in $ROOT_REAL, so nothing was approved" \
      "git uses $GITDIR; a .git file (gitdir:), a symlink or a parent repository could point the approval at a copied, altered object store" \
      "run approve from the main clone of the repository (not a worktree or submodule)"
  [ ! -e "$GITDIR/info/grafts" ] ||
    problem "$GITDIR/info/grafts exists, so nothing was approved" \
      "grafts rewrite which commits are parents of which, so they can hide commits from the list of changes since the last approval" \
      "remove the grafts file (git replace --convert-graft-file converts it if you need it), then run this command again"
  FSCKCFG="$(git_ config --get-regexp '^fsck\.' 2>/dev/null)"
  [ -z "$FSCKCFG" ] || problem "git config has fsck settings, so nothing was approved" \
    "fsck settings can skip objects or turn errors into warnings: $FSCKCFG" \
    "remove them (git config --unset <name>, in the file that sets it), then run this command again"
  echo "checking the repository with git fsck..."
  FSCK_OUT="$(git_ fsck --full --no-dangling --no-progress 2>&1)" ||
    problem "the repository is corrupt or was tampered with (git fsck failed); nothing was approved" \
      "git fsck reported:
$(printf '%s\n' "$FSCK_OUT" | head -5)" "$FSCK_FIX"
  HEAD_SHA="$(git_ rev-parse --verify -q HEAD)" ||
    problem "the repository has no commit" "the approval runs the code of the last commit" "commit the code first: git add -A && git commit"
  OBJFMT="$(git_ rev-parse --show-object-format 2>/dev/null)" || OBJFMT=sha1
  PREV_ARG="$PREV_HEAD"
  [ -z "$PREV_ARG" ] || [[ "$PREV_ARG" =~ ^[0-9a-f]{40}([0-9a-f]{24})?$ ]] || PREV_ARG="not-an-id"
  WALK_LIMIT=5000
  [ "$TEST_MODE" = 1 ] && [[ "${ARA_WALK_LIMIT:-}" =~ ^[0-9]+$ ]] && WALK_LIMIT="$ARA_WALK_LIMIT"
  "$SYSPY" -I -S -c "$GIT_READER" "$ROOT_REAL" "$SANDBOX/root" "$OBJFMT" "$HEAD_SHA" "$PREV_ARG" "$WALK_LIMIT" \
    > "$SANDBOX/reader.out" 2> "$SANDBOX/reader.err"
  case $? in
    0) ;;
    3) problem "repository objects do not match their ids ($(head -1 "$SANDBOX/reader.err")), so nothing was approved" \
         "the approval runs the committed code, read from git's object store; an object whose content does not hash to its id was changed after it was written" "$FSCK_FIX" ;;
    4) problem "$(head -1 "$SANDBOX/reader.err")" "the approval copies only plain files of ara/ and templates/ from the last commit" \
         "rename or replace that entry with a plain file and commit" ;;
    5) problem "history contains an unsupported entry; approval refused ($(head -1 "$SANDBOX/reader.err"))" \
         "the approval reads every commit since the last approval, and git refuses to check out such an entry" \
         "look at that commit yourself (git show --stat <commit>); if it is not yours, restore from a clean clone or your remote" ;;
    *) problem "could not read the last commit in $ROOT_REAL" "$(tail -3 "$SANDBOX/reader.err")" "$FSCK_FIX" ;;
  esac
  BAD="$(sed -n 's/^bad	/  /p' "$SANDBOX/reader.out")"
  [ -z "$BAD" ] || problem "scripts/ or kernel/ differ from the last commit, so nothing was approved" \
    "this script and the hooks must be exactly the committed code (compared byte for byte, no git filters); these files differ or are missing:
$BAD" "review each change (git diff), then commit it or restore it (git restore <file>), and run this command again"
  STATE="$(sed -n 's/^state	//p' "$SANDBOX/reader.out")"
  LOG="$(sed -n 's/^log	/  /p' "$SANDBOX/reader.out")"
  # Past the walk limit fsck has passed (the store is consistent, grafts and replace refs are off), so git log is honest.
  [ "$STATE" = limit ] && LOG="$(git_ log --format='  %h %s' "$PREV_HEAD..$HEAD_SHA" -- $CODE_PATHS | clean)"
  [ -f "$SANDBOX/root/ara/cli.py" ] || problem "HEAD has no ara/cli.py" "the approval runs ara from the last commit" "commit the ara package"
  CHANGED="$(git_ status --porcelain --untracked-files=all -- ara templates)"
  [ -z "$CHANGED" ] || printf 'warning: approval uses the last commit; your uncommitted changes are not used:\n%s\n' "$CHANGED" | clean >&2
  OTHER="$(git_ status --porcelain --untracked-files=all -- . ':(exclude)workspace' ':(exclude).venv' ':(exclude)ara' ':(exclude)templates')"
  HIDDEN="$(git_ status --porcelain --ignored --untracked-files=all -- . ':(exclude)workspace' ':(exclude).venv' |
    sed -n 's/^!! //p' | grep -E '\.(py|pth|so|dylib|pyd)"?$|(^|/)sitecustomize[^/]*$')"
  [ -z "$OTHER$HIDDEN" ] || printf 'warning: files that differ from the last commit, untracked or ignored code files (they do not reach the approval):\n%s%s\n' \
    "${OTHER:+$OTHER
}" "$HIDDEN" | clean >&2
else
  NOGIT=1
  printf '\n*** WARNING: this folder is not a git checkout: code changes cannot be listed; approval runs the code as it is on disk ***\n\n'
  ( cd "$ROOT" && find ara -type f -name '*.py' ) | while IFS= read -r p; do
    mkdir -p "$SANDBOX/root/$(dirname "$p")" && cp "$ROOT/$p" "$SANDBOX/root/$p" || exit 1
  done || problem "could not copy ara/ to $SANDBOX" "the approval runs a copy of the code" "check the permissions of $ROOT/ara"
  [ -d "$ROOT/templates" ] && cp -R "$ROOT/templates" "$SANDBOX/root/templates"
fi

# 4. The human confirms at the terminal: earlier approvals (with the code commits since the latest one), and always
# outside git. --yes confirms only when the commit list is complete (a head_sha behind HEAD) and this is a git checkout.
FORCE=$NOGIT
if [ -n "$EARLIER" ]; then
  printf 'earlier approvals of %s (name, time, note):\n%s' "$SLUG" "$EARLIER" | clean
  RECENT="the last 20 commits to $CODE_PATHS"
  case "$STATE" in
    nohead) FORCE=1
      printf 'the last approval has no head_sha (it was made before this check existed); review the recent commits below\n%s:\n%s\n' \
        "$RECENT" "$LOG" | clean ;;
    rewritten) FORCE=1
      printf 'history was rewritten since the last approval (its head_sha %s is unknown or not behind HEAD); review the recent commits below\n%s:\n%s\n' \
        "$PREV_HEAD" "$RECENT" "$LOG" | clean ;;
    limit) FORCE=1
      printf 'more than %s commits since the last approval; code commits listed with git log (%s..HEAD -- %s):\n%s\n' \
        "$WALK_LIMIT" "$PREV_HEAD" "$CODE_PATHS" "${LOG:-  none}" | clean ;;
    ok) printf 'commits to %s since the last approval (%s):\n%s\n' "$CODE_PATHS" "$PREV_HEAD" "${LOG:-  none}" | clean ;;
  esac
fi
if [ -n "$EARLIER" ] || [ "$NOGIT" = 1 ]; then
  if [ "$YES" = 1 ] && [ "$FORCE" = 0 ]; then
    echo "confirmed with --yes"
  else
    [ "$YES" = 1 ] && echo "--yes does not apply here: review what is shown above and confirm at the terminal" >&2
    if [ -n "$EARLIER" ]; then Q="Confirm these earlier approvals are yours"; else Q="Approve with the code as it is on disk"; fi
    [ -n "$EARLIER" ] && [ "$NOGIT" = 1 ] && Q="$Q, and approve with the code as it is on disk"
    confirm "$Q" approved ||
      problem "not confirmed, so nothing was approved" \
        "an approval you did not give, or code you did not review, may be among what is listed above (the assistant runs as your user)" \
        "check the files in $RUN/approvals/ and the code; delete any approval you did not give, approve that stage again yourself, then run this command again"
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
      [ "$TEST_MODE" = 1 ] && ARA_WORKSPACE="$WS" "$ARA_RECHECK_CMD" "$SLUG"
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
# L6: the approval goes to $TMP, then under the ledger lock the entry is written, and the approval becomes visible
# last. A crash at any point leaves an approval that is missing or not recorded, which the gates refuse.
TMP="$(mktemp "$OUT.tmp.XXXXXX")" || { TMP=""; problem "could not create a temp file in $RUN/approvals" "mktemp failed" "check the permissions of $RUN/approvals"; }
jq -n --arg stage "$NAME" --arg ts "$(date -u +%Y-%m-%dT%H:%M:%SZ)" --arg note "$NOTE" \
  --arg sha "$(sha "$RUN/run.json")" --argjson inputs "$BEFORE" --argjson rechecked "$RECHECKED" --arg rat "$RECHECKED_AT" \
  --arg head "$HEAD_SHA" \
  '{stage: $stage, approved_by: "human", ts: $ts, note: $note, run_sha256: $sha, inputs: $inputs,
    rechecked: $rechecked, rechecked_at: (if $rat == "" then null else $rat end),
    head_sha: (if $head == "" then null else $head end)}' > "$TMP" ||
  problem "could not write $TMP" "jq failed" "check the permissions of $RUN/approvals"
take_lock approved
if [ "$CMD" = approve ]; then
  [ ! -e "$OUT" ] || problem "approval '$NAME' already given for $SLUG" "approve writes once and never overwrites" \
    "if the run changed and you want to approve it again, run: bash scripts/stage.sh reapprove $SLUG $NAME"
else
  OLD="$RUN/approvals/history/$NAME-$(date -u +%Y%m%dT%H%M%SZ)"
  { [ -e "$OLD.json" ] || [ -e "$LRUN/history/$(basename "$OLD").json" ]; } && OLD="$OLD-$$"
  OLD="$OLD.json"; OLDE="$LRUN/history/$(basename "$OLD")"
  { mkdir -p "$LRUN/history" && [ ! -e "$OLDE" ] &&
    { [ ! -e "$LRUN/$NAME.json" ] || { mv "$LRUN/$NAME.json" "$OLDE" && MOVED=1; }; }; } ||
    problem "could not move the old ledger entry of $NAME to $LRUN/history, so nothing was approved" \
      "mkdir or mv failed, or $OLDE already exists" "nothing was approved; wait a second and run this command again"
fi
ledger_write "$NAME" "$TMP" || { [ -z "$MOVED" ] || mv "$OLDE" "$LRUN/$NAME.json"  # the old entry goes back
  problem "could not record the approval in the approval ledger ($LRUN/$NAME.json), so nothing was approved" \
    "jq, mkdir or mv failed in $LRUN" "nothing was approved; check that you can write $LRUN, then run this command again"; }
if [ "$CMD" = reapprove ]; then
  { mkdir -p "$RUN/approvals/history" && [ ! -e "$OLD" ] && mv "$OUT" "$OLD"; } ||
    problem "could not archive $OUT" "mkdir or mv failed, or $OLD already exists" "wait a second and run this command again"
fi
mv "$TMP" "$OUT" || problem "could not write $OUT" "mv failed" "check the permissions of $RUN/approvals"
echo "${CMD}d: $NAME for $SLUG"
