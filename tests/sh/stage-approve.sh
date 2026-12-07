#!/bin/bash
# scripts/stage.sh approve / reapprove hardening (N-C1): dirty-tree refusal, confirmation of earlier approvals,
# and the live Crossref recheck before a research approval. Zero tokens, zero network.
#   bash tests/sh/stage-approve.sh
# The recheck itself is tested in tests/py/test_verify_live.py; here it is replaced through the test-only seam
# ARA_TEST_MODE=1 + ARA_RECHECK_CMD, and ARA_TEST_MODE=1 + ARA_TTY stands in for /dev/tty. One section drives the
# REAL ara recheck through stage.sh's launcher, answering from a fixture file via ARA_TEST_MODE=1 +
# ARA_RECHECK_FIXTURES (the strict gate never sees fixtures). The guard denies setting any of these.
set -u
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
PASS=0; FAIL=0
ok()  { PASS=$((PASS + 1)); printf '  ok   %s\n' "$1"; }
bad() { FAIL=$((FAIL + 1)); printf '  FAIL %s\n' "$1"; [ -n "${2:-}" ] && printf '       %s\n' "$2"; }
check() { local n="$1"; shift; if "$@" >/dev/null 2>&1; then ok "$n"; else bad "$n"; fi; }

TMPD="${TMPDIR:-/tmp}"; TMPD="${TMPD%/}"
T="$(mktemp -d "$TMPD/stage-approve-test.XXXXXX")"; trap 'rm -rf "$T"' EXIT
H="$T/copy"; G="$T/git"; WS="$T/ws"; WS2="$T/ws2"
mkdir -p "$H" "$G" "$WS" "$WS2"
(cd "$REPO" && tar --exclude ./.git --exclude ./.harness --exclude ./workspace --exclude ./.venv -cf - .) | (cd "$H" && tar -xf -)
(cd "$REPO" && tar --exclude ./.git --exclude ./.harness --exclude ./workspace --exclude ./.venv -cf - .) | (cd "$G" && tar -xf -)
unset ARA_FIXTURES ARA_TEST_MODE ARA_RECHECK_CMD ARA_TTY ARA_STRICT
YES="$T/yes"; NO="$T/no"; printf 'y\n' > "$YES"; printf 'n\n' > "$NO"
FAILCMD="$T/recheck-fails.sh"; printf '#!/bin/bash\necho "WHAT: 10.1234/aaa differs from Crossref in title" >&2\nexit 1\n' > "$FAILCMD"
chmod +x "$FAILCMD"
APPROVAL="$WS/runs/my-paper/approvals/research.json"

echo "stage.sh outside a git checkout (a complete research run)"
(cd "$H" && ARA_WORKSPACE="$WS" python3 -c 'from tests.py.test_gate_research import make_run; make_run()') ||
  { echo "could not build the test run"; exit 1; }
stage() { (cd "$H" && ARA_WORKSPACE="$WS" bash scripts/stage.sh "$@"); }

ARA_TEST_MODE=1 ARA_TTY="$T/no-tty" ARA_RECHECK_CMD=true stage approve my-paper research >"$T/out" 2>&1; rc=$?
check "no terminal and no --yes is refused (exit 1)" test "$rc" -eq 1
check "the no-terminal FIX leads with running it in your own terminal" grep -q "^FIX: run this command in your own terminal" "$T/out"
check "the no-terminal FIX does not advertise --yes" sh -c "! grep '^FIX:' '$T/out' | grep -q -- '--yes'"
check "earlier approvals are listed by name" grep -q "research-plan" "$T/out"
check "earlier approvals are listed with their time" grep -q "2026-01-01T00:00:00Z" "$T/out"
check "outside git a warning says the code was not checked" grep -qi "not a git checkout" "$T/out"
check "nothing approved without confirmation" test ! -e "$APPROVAL"

ARA_TEST_MODE=1 ARA_TTY="$NO" ARA_RECHECK_CMD=true stage approve my-paper research >"$T/out" 2>&1; rc=$?
check "answering n at the prompt is refused" test "$rc" -eq 1
check "the prompt asks to confirm earlier approvals" grep -q "Confirm these earlier approvals are yours" "$T/out"
check "nothing approved after n" test ! -e "$APPROVAL"

ARA_TEST_MODE=1 ARA_TTY="$YES" ARA_RECHECK_CMD="$FAILCMD" stage approve my-paper research >"$T/out" 2>&1; rc=$?
check "a failing recheck refuses the research approval" test "$rc" -eq 1
check "the recheck problem is shown" grep -q "differs from Crossref" "$T/out"
check "the refusal names the recheck" grep -q "recheck" "$T/out"
check "nothing approved after a failed recheck" test ! -e "$APPROVAL"

ARA_TEST_MODE=1 ARA_RECHECK_CMD=true stage approve my-paper research "all good" --yes >"$T/out" 2>&1; rc=$?
check "--yes with a passing recheck approves" test "$rc" -eq 0
check "--yes still lists the earlier approvals" grep -q "research-plan" "$T/out"
check "the approval records rechecked: true" jq -e '.rechecked == true' "$APPROVAL"
check "the approval records when it rechecked" jq -e '(.rechecked_at | test("^[0-9]{4}-[0-9]{2}-[0-9]{2}T"))' "$APPROVAL"
check "the note is kept, --yes is not the note" jq -e '.note == "all good"' "$APPROVAL"

ARA_TEST_MODE=1 ARA_TTY="$YES" ARA_RECHECK_CMD=true stage reapprove my-paper research "again" >"$T/out" 2>&1; rc=$?
check "a y answer at the prompt approves" test "$rc" -eq 0
check "reapprove lists the approval it replaces" grep -q "research " "$T/out"
check "the earlier-approvals list shows rechecked and its time" grep -Eq "research .*rechecked: true .*[0-9]{4}-[0-9]{2}-[0-9]{2}T" "$T/out"

# The seam is ignored without ARA_TEST_MODE=1: the real recheck runs and, with no network, fails closed.
PROXY="http://127.0.0.1:9"
ARA_RECHECK_CMD=true https_proxy="$PROXY" HTTPS_PROXY="$PROXY" http_proxy="$PROXY" HTTP_PROXY="$PROXY" no_proxy= NO_PROXY= \
  stage reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "ARA_RECHECK_CMD without ARA_TEST_MODE is ignored (real recheck, fails closed offline)" test "$rc" -eq 1
check "the offline refusal says the recheck could not run" grep -q "could not recheck" "$T/out"
check "the earlier research approval is kept after a refused reapprove" jq -e '.note == "again"' "$APPROVAL"

ARA_TEST_MODE=1 ARA_RECHECK_CMD="$FAILCMD" stage reapprove my-paper research-plan --yes >"$T/out" 2>&1; rc=$?
check "research-plan needs no recheck (no included DOIs yet)" test "$rc" -eq 0
check "a research-plan approval records rechecked: false" jq -e '.rechecked == false' "$WS/runs/my-paper/approvals/research-plan.json"
ARA_TEST_MODE=1 ARA_RECHECK_CMD=true stage approve my-paper plan --yes >"$T/out" 2>&1; rc=$?
check "plan is still refused by its strict gate" test "$rc" -eq 1
check "plan refusal names the gate" grep -q "gate plan" "$T/out"

echo "stage.sh real recheck path (fixtures served to the recheck only, H3 attacks)"
# Every run below goes through a dead proxy: nothing here may reach the network.
PROXY="http://127.0.0.1:9"; export https_proxy="$PROXY" HTTPS_PROXY="$PROXY" http_proxy="$PROXY" HTTP_PROXY="$PROXY" no_proxy= NO_PROXY=
WS3="$T/ws3"; FX="$T/fx.json"; mkdir -p "$WS3"
(cd "$H" && ARA_WORKSPACE="$WS3" python3 -c 'from tests.py.test_gate_research import make_run; make_run()') ||
  { echo "could not build the test run"; exit 1; }
(cd "$H" && python3 -c 'import json, sys; from tests.py.test_verify_live import fixtures; json.dump(fixtures(), open(sys.argv[1], "w"))' "$FX")
# The N-C1 forgery: a hand-edited record that keeps source "crossref", with the brief's References rebuilt to match.
forge() {
  (cd "$H" && ARA_WORKSPACE="$WS3" python3 -c '
import sys
from ara import apa, library, paths
from tests.py.test_gate_research import write_brief
lib = library.by_doi(library.load())
lib["10.1234/aaa"]["title"] = sys.argv[1]
library.save(lib)
write_brief(paths.run_dir("my-paper"), refs="\n".join(apa.reference(r) for r in sorted(library.load(), key=apa.sort_key)))
' "$1")
}
A3="$WS3/runs/my-paper/approvals/research.json"
stage3() { (cd "$H" && ARA_WORKSPACE="$WS3" ARA_TEST_MODE=1 ARA_RECHECK_FIXTURES="$FX" bash scripts/stage.sh "$@"); }
forge "Remote work and great satisfaction"
(cd "$H" && ARA_WORKSPACE="$WS3" python3 -m ara gate research my-paper) >/dev/null 2>&1
check "the forged run passes its own gate (the forgery is otherwise complete)" test "$?" -eq 0
stage3 approve my-paper research --yes >"$T/out" 2>&1; rc=$?
check "a forged record is refused through the real ara recheck" test "$rc" -eq 1
check "the refusal names the DOI and the field" grep -q "10.1234/aaa differs from Crossref in title" "$T/out"
check "nothing approved for the forged record" test ! -e "$A3"
forge "Remote work and satisfaction"
stage3 approve my-paper research --yes >"$T/out" 2>&1; rc=$?
check "the genuine record is approved through the real ara recheck" test "$rc" -eq 0
check "that approval records rechecked: true" jq -e '.rechecked == true' "$A3"
forge "Remote work and great satisfaction"
mkdir -p "$H/.venv/bin"
printf '#!/bin/bash
case " $* " in *" gate "*|*" recheck "*) echo "gate passed / recheck ok"; exit 0 ;; esac
exec python3 "$@"
' > "$H/.venv/bin/python"
chmod +x "$H/.venv/bin/python"
stage3 reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "a planted .venv/bin/python does not replace the gate or the recheck" test "$rc" -eq 1
check "the forged title is still named" grep -q "differs from Crossref in title" "$T/out"
rm -rf "$H/.venv"
printf 'import sys
print("gate research passed")
sys.exit(0)
' > "$H/json.py"
stage3 reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "a repo-root json.py does not shadow the standard library" test "$rc" -eq 1
check "the forged title is named despite json.py" grep -q "differs from Crossref in title" "$T/out"
rm -f "$H/json.py"
printf 'import os
os._exit(0)
' > "$H/sitecustomize.py"
stage3 reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "a repo-root sitecustomize.py does not take effect" test "$rc" -eq 1
check "the forged title is named despite sitecustomize.py" grep -q "differs from Crossref in title" "$T/out"
rm -f "$H/sitecustomize.py"
(cd "$H" && ARA_WORKSPACE="$WS3" ARA_RECHECK_FIXTURES="$FX" bash scripts/stage.sh reapprove my-paper research --yes) >"$T/out" 2>&1; rc=$?
check "ARA_RECHECK_FIXTURES without ARA_TEST_MODE is ignored (live recheck, fails closed offline)" test "$rc" -eq 1
check "that refusal is the offline one" grep -q "could not recheck" "$T/out"
unset https_proxy HTTPS_PROXY http_proxy HTTP_PROXY no_proxy NO_PROXY

echo "stage.sh in a git checkout (dirty-tree check)"
gitq() { git -C "$G" -c user.name=test -c user.email=test@example.invalid -c commit.gpgsign=false "$@"; }
gitq init -q && gitq add -A && gitq commit -q -m init || { echo "could not create the test git repo"; exit 1; }
(cd "$G" && ARA_WORKSPACE="$WS2" python3 -m ara run new other-run --topic t >/dev/null)
Y="$(jq -r '"\(.year_from)-\(.year_to)"' "$WS2/runs/other-run/run.json")"
printf '## Question\nq\n## Sub-questions\n- a\n## Inclusion criteria\n- a\n## Exclusion criteria\n- a\n## Search phrases\n- one\n- two\n- three\n## Years\n%s\n' "$Y" > "$WS2/runs/other-run/rq-brief.md"
gstage() { (cd "$G" && ARA_WORKSPACE="$WS2" bash scripts/stage.sh "$@"); }
GA="$WS2/runs/other-run/approvals/research-plan.json"

printf '\n# changed\n' >> "$G/ara/library.py"
gstage approve other-run research-plan >"$T/out" 2>&1; rc=$?
check "a modified ara/ file is refused" test "$rc" -eq 1
check "the refusal lists the changed file" grep -q "ara/library.py" "$T/out"
check "the refusal says to review and commit or restore" sh -c "grep -q 'commit' '$T/out' && grep -q 'restore' '$T/out'"
check "nothing approved on a dirty tree" test ! -e "$GA"
gitq checkout -q -- ara/library.py
printf 'echo hi\n' > "$G/scripts/extra.sh"
gstage approve other-run research-plan >"$T/out" 2>&1; rc=$?
check "an untracked file in scripts/ is refused" test "$rc" -eq 1
check "the refusal lists the untracked file" grep -q "scripts/extra.sh" "$T/out"
rm -f "$G/scripts/extra.sh"
for d in kernel templates .claude avatars; do
  f="$(cd "$G" && git ls-files "$d" | head -1)"
  printf '\n' >> "$G/$f"
  gstage approve other-run research-plan >/dev/null 2>&1; rc=$?
  check "a modified $d/ file is refused" test "$rc" -eq 1
  gitq checkout -q -- "$f"
done
printf '\nnote\n' >> "$G/README.md"
gstage approve other-run research-plan >"$T/out" 2>&1; rc=$?
check "a modified repo-root file is refused (whole tree, H4)" test "$rc" -eq 1
check "the refusal lists README.md" grep -q "README.md" "$T/out"
gitq checkout -q -- README.md
printf 'x\n' > "$G/notes.txt"
gstage approve other-run research-plan >/dev/null 2>&1; rc=$?
check "an untracked file at the repo root is refused" test "$rc" -eq 1
rm -f "$G/notes.txt"
printf 'evil.py\n*.pth\n' >> "$G/.git/info/exclude"
printf 'import sys\n' > "$G/evil.py"
gstage approve other-run research-plan >"$T/out" 2>&1; rc=$?
check "an ignored *.py (via .git/info/exclude) is refused" test "$rc" -eq 1
check "the refusal lists the ignored file" grep -q "evil.py" "$T/out"
rm -f "$G/evil.py"
printf 'import os\n' > "$G/docs/x.pth"
gstage approve other-run research-plan >/dev/null 2>&1; rc=$?
check "an ignored *.pth is refused" test "$rc" -eq 1
rm -f "$G/docs/x.pth"
mkdir -p "$G/ara/__pycache__"; printf 'x = 1\n' > "$G/ara/__pycache__/sitecustomize.py"
gstage approve other-run research-plan >"$T/out" 2>&1; rc=$?
check "a sitecustomize.py inside an ignored folder is refused" test "$rc" -eq 1
check "the refusal lists it" grep -q "ara/__pycache__/sitecustomize.py" "$T/out"
rm -f "$G/ara/__pycache__/sitecustomize.py"
gitq update-index --assume-unchanged ara/library.py
gstage approve other-run research-plan >"$T/out" 2>&1; rc=$?
check "an assume-unchanged file is refused" test "$rc" -eq 1
check "the refusal names the assume-unchanged file" grep -q "ara/library.py" "$T/out"
gitq update-index --no-assume-unchanged ara/library.py
gitq update-index --skip-worktree ara/cli.py
gstage approve other-run research-plan >"$T/out" 2>&1; rc=$?
check "a skip-worktree file is refused" test "$rc" -eq 1
check "the refusal names the skip-worktree file" grep -q "ara/cli.py" "$T/out"
gitq update-index --no-skip-worktree ara/cli.py
mkdir -p "$G/workspace" "$G/.venv/lib"
printf 'x\n' > "$G/workspace/notes.txt"; printf 'import os\n' > "$G/.venv/lib/x.pth"; printf 'x' > "$G/ara/.DS_Store"
gstage approve other-run research-plan >"$T/out" 2>&1; rc=$?
check "files in workspace/ and .venv/ and an ignored .DS_Store are allowed" test "$rc" -eq 0
check "no not-a-git-checkout warning inside git" sh -c "! grep -qi 'not a git checkout' '$T/out'"
check "the clean-tree approval was written" test -f "$GA"
printf '\n# later\n' >> "$G/ara/library.py"
gitq add ara/library.py
GIT_COMMITTER_DATE="2099-01-01T00:00:00Z" gitq commit -q -m "a later change to ara"
gstage reapprove other-run research-plan --yes >"$T/out" 2>&1; rc=$?
check "reapprove after a committed change works" test "$rc" -eq 0
check "commits to the code since the previous approval are shown" grep -q "a later change to ara" "$T/out"

echo; echo "stage approve passed: $PASS  failed: $FAIL"; [ $FAIL -eq 0 ]
