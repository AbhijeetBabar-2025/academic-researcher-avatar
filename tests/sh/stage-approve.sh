#!/bin/bash
# scripts/stage.sh approve / reapprove hardening (N-C1): dirty-tree refusal, confirmation of earlier approvals,
# and the live Crossref recheck before a research approval. Zero tokens, zero network.
#   bash tests/sh/stage-approve.sh
# The recheck itself is tested in tests/py/test_verify_live.py; here it is replaced through the test-only seam
# ARA_TEST_MODE=1 + ARA_RECHECK_CMD, and ARA_TEST_MODE=1 + ARA_TTY stands in for /dev/tty. One section drives the
# REAL ara recheck through stage.sh's launcher, answering from a fixture file via ARA_TEST_MODE=1 +
# ARA_RECHECK_FIXTURES (the strict gate never sees fixtures); ARA_PY_CANDIDATES replaces the python3 search. In test
# mode the approval ledger is <workspace realpath>/.ara-ledger, or ARA_LEDGER_DIR. The guard denies setting any of these.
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
(cd "$H" && ARA_TEST_MODE=1 ARA_WORKSPACE="$WS" python3 -c 'from tests.py.test_gate_research import make_run; make_run()') ||
  { echo "could not build the test run"; exit 1; }
# Outside git stage.sh always asks at the terminal (H8); ARA_TTY (test mode) answers y unless a test says otherwise.
stage() { (cd "$H" && ARA_WORKSPACE="$WS" ARA_TEST_MODE=1 ARA_TTY="${ARA_TTY:-$YES}" bash scripts/stage.sh "$@"); }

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

ARA_TEST_MODE=1 ARA_RECHECK_CMD="$FAILCMD" stage reapprove my-paper research-plan --yes >"$T/out" 2>&1; rc=$?
check "research-plan needs no recheck (no included DOIs yet)" test "$rc" -eq 0
check "a research-plan approval records rechecked: false" jq -e '.rechecked == false' "$WS/runs/my-paper/approvals/research-plan.json"

# plan: the research inputs plus outline.md; no recheck (the plan adds no DOIs), so a failing recheck cannot refuse it
PLAN="$WS/runs/my-paper/approvals/plan.json"; RUNP="$WS/runs/my-paper"
(cd "$H" && python3 -c 'from tests.py.test_gate_plan import OUTLINE; open("'"$T"'/outline.good", "w").write(OUTLINE)')
ARA_TEST_MODE=1 ARA_RECHECK_CMD="$FAILCMD" stage approve my-paper plan --yes >"$T/out" 2>&1; rc=$?
check "plan is refused when outline.md is missing" test "$rc" -eq 1
check "the missing-outline refusal names the reason" grep -q "outline.md is missing" "$T/out"
check "nothing approved without outline.md" test ! -e "$PLAN"
printf '# T\n## Only\n- a claim with no evidence\n' > "$RUNP/outline.md"
ARA_TEST_MODE=1 ARA_RECHECK_CMD="$FAILCMD" stage approve my-paper plan --yes >"$T/out" 2>&1; rc=$?
check "plan is refused when the outline fails the gate" test "$rc" -eq 1
check "the failing-outline refusal names the reason" grep -q "'## ' sections" "$T/out"
check "nothing approved for a failing outline" test ! -e "$PLAN"
cp "$T/outline.good" "$RUNP/outline.md"; cp "$RUNP/matrix.csv" "$T/matrix.keep"
printf '\n' >> "$RUNP/matrix.csv"
ARA_TEST_MODE=1 ARA_RECHECK_CMD="$FAILCMD" stage approve my-paper plan --yes >"$T/out" 2>&1; rc=$?
check "plan is refused when matrix.csv changed after the research approval" test "$rc" -eq 1
check "the changed-input refusal names the file" grep -q "matrix.csv" "$T/out"
check "nothing approved after a changed matrix" test ! -e "$PLAN"
cp "$T/matrix.keep" "$RUNP/matrix.csv"
ARA_TEST_MODE=1 ARA_RECHECK_CMD="$FAILCMD" stage approve my-paper plan "outline ok" --yes >"$T/out" 2>&1; rc=$?
check "plan approve passes on a complete run (research approved first)" test "$rc" -eq 0
check "the plan approval is written" test -f "$PLAN"
check "the plan approval records the outline.md sha-256" jq -e --arg h "$(shasum -a 256 "$RUNP/outline.md" | cut -d' ' -f1)" '.inputs["outline.md"] == $h' "$PLAN"
check "the plan approval records the research inputs too" jq -e --arg m "$(shasum -a 256 "$RUNP/matrix.csv" | cut -d' ' -f1)" \
  --arg b "$(shasum -a 256 "$RUNP/brief.md" | cut -d' ' -f1)" '.inputs["matrix.csv"] == $m and .inputs["brief.md"] == $b' "$PLAN"
check "the plan approval records rechecked: false" jq -e '.rechecked == false and .rechecked_at == null' "$PLAN"
check "no recheck ran for plan" sh -c "! grep -q 'differs from Crossref' '$T/out'"

echo "stage.sh real recheck path (fixtures served to the recheck only, H3 attacks)"
# Every run below goes through a dead proxy: nothing here may reach the network.
PROXY="http://127.0.0.1:9"; export https_proxy="$PROXY" HTTPS_PROXY="$PROXY" http_proxy="$PROXY" HTTP_PROXY="$PROXY" no_proxy= NO_PROXY=
WS3="$T/ws3"; FX="$T/fx.json"; mkdir -p "$WS3"
(cd "$H" && ARA_TEST_MODE=1 ARA_WORKSPACE="$WS3" python3 -c 'from tests.py.test_gate_research import make_run; make_run()') ||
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
stage3() { (cd "$H" && ARA_WORKSPACE="$WS3" ARA_TEST_MODE=1 ARA_TTY="$YES" ARA_RECHECK_FIXTURES="$FX" bash scripts/stage.sh "$@"); }
forge "Remote work and great satisfaction"
(cd "$H" && ARA_WORKSPACE="$WS3" ARA_TEST_MODE=1 python3 -m ara gate research my-paper) >/dev/null 2>&1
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
unset https_proxy HTTPS_PROXY http_proxy HTTP_PROXY no_proxy NO_PROXY

echo "stage.sh python probe (H5)"
FAKEPY="$H/bin/python3"; mkdir -p "$H/bin"
printf '#!/bin/bash\ntouch "%s/fake-python-ran"\nexec /usr/bin/env python3 "$@"\n' "$T" > "$FAKEPY"; chmod +x "$FAKEPY"
OLDPY="$T/old/python3"; mkdir -p "$T/old"; printf '#!/bin/bash\nexit 1\n' > "$OLDPY"; chmod +x "$OLDPY"
REALPY="$(command -v python3)"
ARA_TEST_MODE=1 ARA_PY_CANDIDATES="$FAKEPY $REALPY" stage reapprove my-paper research-plan --yes >"$T/out" 2>&1; rc=$?
check "a python3 under the repo root is skipped, the next working one is used" test "$rc" -eq 0
check "the python3 under the repo root never ran" test ! -e "$T/fake-python-ran"
ARA_TEST_MODE=1 ARA_PY_CANDIDATES="$OLDPY $FAKEPY" stage reapprove my-paper research-plan --yes >"$T/out" 2>&1; rc=$?
check "no working python3 3.9+ outside the repo is refused" test "$rc" -eq 1
check "the FIX names xcode-select --install" grep -q "^FIX:.*xcode-select --install" "$T/out"
rm -rf "$H/bin"

echo "stage.sh in a git checkout (approval code from HEAD, H5)"
gitq() { git -C "$G" -c user.name=test -c user.email=test@example.invalid -c commit.gpgsign=false "$@"; }
gitq init -q && gitq add -A && gitq commit -q -m init || { echo "could not create the test git repo"; exit 1; }
PROXY="http://127.0.0.1:9"; export https_proxy="$PROXY" HTTPS_PROXY="$PROXY" http_proxy="$PROXY" HTTP_PROXY="$PROXY" no_proxy= NO_PROXY=
WS4="$T/ws4"; mkdir -p "$WS4"
(cd "$G" && ARA_TEST_MODE=1 ARA_WORKSPACE="$WS4" python3 -c 'from tests.py.test_gate_research import make_run; make_run()') ||
  { echo "could not build the test run"; exit 1; }
forge4() {
  (cd "$REPO" && ARA_WORKSPACE="$WS4" python3 -c '
import sys
from ara import apa, library, paths
from tests.py.test_gate_research import write_brief
lib = library.by_doi(library.load())
lib["10.1234/aaa"]["title"] = sys.argv[1]
library.save(lib)
write_brief(paths.run_dir("my-paper"), refs="\n".join(apa.reference(r) for r in sorted(library.load(), key=apa.sort_key)))
' "$1")
}
subst() { python3 -c 'import sys; p, a, b = sys.argv[1:]; s = open(p).read(); assert a in s, a; open(p, "w").write(s.replace(a, b))' "$@"; }
restore() { local f; for f in "$@"; do gitq show "HEAD:$f" > "$G/$f"; done; }
gstage() { (cd "$G" && ARA_WORKSPACE="$WS4" ARA_TEST_MODE=1 ARA_RECHECK_FIXTURES="$FX" ARA_TTY="${TTYF:-$T/no-tty}" bash scripts/stage.sh "$@"); }
GR="$WS4/runs/my-paper/approvals/research.json"
forged_refused() {  # forged_refused <name>: a reapprove of the forged run is refused with the forged field named
  gstage reapprove my-paper research --yes >"$T/out" 2>&1; local rc=$?
  check "$1: refused" test "$rc" -eq 1
  check "$1: the real recheck from HEAD names the forged title" grep -q "10.1234/aaa differs from Crossref in title" "$T/out"
}

gstage approve my-paper research --yes >"$T/out" 2>&1; rc=$?
check "an earlier approval without head_sha needs the terminal even with --yes" test "$rc" -eq 1
check "it says the last approval has no head_sha" grep -q "the last approval has no head_sha (it was made before this check existed); review the recent commits below" "$T/out"
check "it does not claim history was rewritten" sh -c "! grep -q 'history was rewritten' '$T/out'"
TTYF="$YES" gstage approve my-paper research --yes >"$T/out" 2>&1; rc=$?
check "confirmed at the terminal, the genuine run is approved" test "$rc" -eq 0
check "the approval records head_sha = HEAD" jq -e --arg h "$(gitq rev-parse HEAD)" '.head_sha == $h' "$GR"
check "no not-a-git-checkout warning inside git" sh -c "! grep -qi 'not a git checkout' '$T/out'"
gstage reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "with a known head_sha, --yes is enough" test "$rc" -eq 0
check "no new commits are listed as none" grep -q "^  none" "$T/out"

forge4 "Remote work and great satisfaction"
printf '*.so\n' >> "$G/.git/info/exclude"
for so in verify_live.cpython-39-darwin.so verify_live.abi3.so verify_live.so; do printf 'not a library' > "$G/ara/$so"; done
forged_refused "an ignored ara/verify_live*.so stub"
check "the ignored .so files are listed as a warning" grep -q "ara/verify_live.so" "$T/out"
rm -f "$G"/ara/verify_live*.so

subst "$G/ara/verify_live.py" "in FIELDS:" "in ()    :"
gitq config filter.h.clean 'git show HEAD:%f'
printf 'ara/verify_live.py filter=h\nscripts/verify-feature.sh filter=h\n' > "$G/.git/info/attributes"
check "the clean filter hides the tampered verify_live.py from git status" test -z "$(gitq status --porcelain -- ara)"
forged_refused "a clean filter hiding a tampered ara/verify_live.py"
printf '\n# tampered\n' >> "$G/scripts/verify-feature.sh"
gstage reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "a clean filter cannot hide a tampered scripts/ file from the self-check" test "$rc" -eq 1
check "the self-check names the file" grep -q "scripts/verify-feature.sh" "$T/out"
rm -f "$G/.git/info/attributes"; gitq config --unset filter.h.clean
restore ara/verify_live.py scripts/verify-feature.sh

cp -p "$G/ara/verify_live.py" "$T/ref.py"
gitq config core.checkStat minimal; gitq config core.trustctime false
subst "$G/ara/verify_live.py" "in FIELDS:" "in ()    :"
touch -r "$T/ref.py" "$G/ara/verify_live.py"
forged_refused "core.checkStat minimal + touch -r hiding a same-size tamper"
gitq config --unset core.checkStat; gitq config --unset core.trustctime
restore ara/verify_live.py

subst "$G/ara/verify_live.py" "in FIELDS:" "in ()    :"
BLOB="$(gitq hash-object -w ara/verify_live.py)"; restore ara/verify_live.py
gitq replace "$(gitq rev-parse HEAD:ara/verify_live.py)" "$BLOB"
forged_refused "git replace of the verify_live.py blob"
gitq replace -d "$(gitq rev-parse HEAD:ara/verify_live.py)" >/dev/null

subst "$G/ara/verify_live.py" "in FIELDS:" "in ()    :"
forged_refused "an uncommitted change to ara/verify_live.py"
check "the warning says the approval uses the last commit" grep -q "approval uses the last commit; your uncommitted changes are not used" "$T/out"
restore ara/verify_live.py

printf 'import sys\nprint("gate research passed")\nsys.exit(0)\n' > "$G/json.py"
forged_refused "an untracked repo-root json.py"
check "the untracked json.py is listed as a warning" grep -q "json.py" "$T/out"
rm -f "$G/json.py"
mkdir -p "$G/.venv/bin"
printf '#!/bin/bash\necho "gate passed / recheck ok"; exit 0\n' > "$G/.venv/bin/python"; chmod +x "$G/.venv/bin/python"
forged_refused "a planted .venv/bin/python"
rm -rf "$G/.venv"

for f in "$(gitq ls-files kernel | head -1)" scripts/verify-feature.sh scripts/stage.sh; do
  printf '\n# x\n' >> "$G/$f"
  gstage reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
  check "a modified $f is refused by the self-check" test "$rc" -eq 1
  check "the self-check names $f" grep -q "$f" "$T/out"
  restore "$f"
done
forge4 "Remote work and satisfaction"
printf 'echo hi\n' > "$G/scripts/extra.sh"
for d in templates .claude avatars; do f="$(gitq ls-files "$d" | head -1)"; printf '\n' >> "$G/$f"; done
printf '\nnote\n' >> "$G/README.md"
gstage reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "untracked files and edits outside ara/ kernel/ scripts/ are warnings, not refusals" test "$rc" -eq 0
check "the warning lists the untracked scripts/extra.sh" grep -q "scripts/extra.sh" "$T/out"
check "the warning lists README.md" grep -q "README.md" "$T/out"
rm -f "$G/scripts/extra.sh"; gitq checkout -q -- .

H1="$(gitq rev-parse HEAD)"
printf '\n# backdated\n' >> "$G/ara/library.py"
gitq add ara/library.py
GIT_AUTHOR_DATE="2020-01-01T00:00:00Z" GIT_COMMITTER_DATE="2020-01-01T00:00:00Z" gitq commit -q -m "a backdated change to ara"
gstage reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "reapprove after a committed change works" test "$rc" -eq 0
check "a backdated commit is listed (head_sha..HEAD, not --since)" grep -q "a backdated change to ara" "$T/out"
check "the new approval records the new head_sha" jq -e --arg h "$(gitq rev-parse HEAD)" '.head_sha == $h' "$GR"

jq '.head_sha = "0000000000000000000000000000000000000000"' "$GR" > "$T/a.json" && mv "$T/a.json" "$GR"
# recorded as if the user gave it: only a recorded approval anchors the commit list (L7)
(cd "$G" && ARA_TEST_MODE=1 ARA_WORKSPACE="$WS4" python3 -c 'from tests.fixtures.ledger import record; record("my-paper", "research")')
gstage reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "an unreachable head_sha needs the terminal even with --yes" test "$rc" -eq 1
check "it says history was rewritten since the last approval (unreachable)" grep -q "history was rewritten since the last approval" "$T/out"
check "it shows the recent commits" grep -q "a backdated change to ara" "$T/out"
TTYF="$YES" gstage reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "confirmed at the terminal, the approval goes ahead" test "$rc" -eq 0
echo "stage.sh verifies the object store and gitdir (H6)"
# loose_put <id> <file>: overwrite the loose object <id> with a blob holding <file>'s bytes (the id no longer matches)
loose_put() {
  python3 - "$1" "$2" "$G/.git" <<'PY'
import os, sys, zlib
oid, src, gitdir = sys.argv[1:]
data = open(src, "rb").read()
path = os.path.join(gitdir, "objects", oid[:2], oid[2:])
assert os.path.exists(path), "not a loose object: " + path
os.chmod(path, 0o644)
open(path, "wb").write(zlib.compress(b"blob %d\0" % len(data) + data))
PY
}
forge4 "Remote work and great satisfaction"
VID="$(gitq rev-parse HEAD:ara/verify_live.py)"
gitq show "HEAD:ara/verify_live.py" > "$T/vl.py"; subst "$T/vl.py" "in FIELDS:" "in ()    :"
cp -p "$G/.git/objects/${VID:0:2}/${VID:2}" "$T/obj.bak"
loose_put "$VID" "$T/vl.py"
check "the forged loose object fools git cat-file" sh -c "git -C '$G' cat-file blob '$VID' | grep -q 'in ()    :'"
gstage reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "a rewritten loose blob in .git/objects is refused" test "$rc" -eq 1
check "the refusal says the repository is corrupt (fsck first, H8)" grep -q "git fsck failed" "$T/out"
check "the refusal says to run git fsck" grep -q "git fsck" "$T/out"
cp -p "$T/obj.bak" "$G/.git/objects/${VID:0:2}/${VID:2}"
cp -R "$G/.git" "$T/evil"
python3 - "$VID" "$T/vl.py" "$T/evil" <<'PY'
import os, sys, zlib
oid, src, gitdir = sys.argv[1:]
data = open(src, "rb").read()
path = os.path.join(gitdir, "objects", oid[:2], oid[2:])
os.chmod(path, 0o644)
open(path, "wb").write(zlib.compress(b"blob %d\0" % len(data) + data))
PY
mv "$G/.git" "$T/real"; printf 'gitdir: %s\n' "$T/evil" > "$G/.git"
check "with the gitdir file, git status is clean" test -z "$(git -C "$G" status --porcelain -- ara scripts kernel)"
gstage reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "a .git gitdir file pointing elsewhere is refused" test "$rc" -eq 1
check "the FIX says to run approve from the main clone" grep -q "^FIX: run approve from the main clone of the repository (not a worktree or submodule)" "$T/out"
check "the FIX does not suggest deleting anything" sh -c "! grep '^FIX:' '$T/out' | grep -qi 'delete'"
rm -f "$G/.git"; mv "$T/real" "$G/.git"
mv "$G/.git" "$T/real"; ln -s "$T/real" "$G/.git"
gstage reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "a .git symlink is refused" test "$rc" -eq 1
rm -f "$G/.git"; mv "$T/real" "$G/.git"; rm -rf "$T/evil"
forge4 "Remote work and satisfaction"
gitq cat-file commit HEAD > "$T/commit.txt"
HID="$(gitq rev-parse HEAD)"
cp -p "$G/.git/objects/${HID:0:2}/${HID:2}" "$T/cobj.bak"
python3 - "$HID" "$T/commit.txt" "$G/.git" <<'PY'
import os, sys, zlib
oid, src, gitdir = sys.argv[1:]
data = open(src, "rb").read() + b"\nforged\n"
path = os.path.join(gitdir, "objects", oid[:2], oid[2:])
os.chmod(path, 0o644)
open(path, "wb").write(zlib.compress(b"commit %d\0" % len(data) + data))
PY
gstage reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "a rewritten HEAD commit object is refused" test "$rc" -eq 1
check "that refusal says the repository is corrupt (fsck first, H8)" grep -q "git fsck failed" "$T/out"
cp -p "$T/cobj.bak" "$G/.git/objects/${HID:0:2}/${HID:2}"

H0="$(gitq rev-parse HEAD)"
gstage reapprove my-paper research --yes >"$T/out" 2>&1
check "a clean approval records the current head_sha" jq -e --arg h "$H0" '.head_sha == $h' "$GR"
for n in 1 2 3; do printf '\n# graft %s\n' "$n" >> "$G/ara/library.py"; gitq add ara/library.py; gitq commit -q -m "hidden change $n"; done
printf '%s %s\n' "$(gitq rev-parse HEAD)" "$H0" > "$G/.git/info/grafts"
gstage reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "an info/grafts file is refused" test "$rc" -eq 1
check "the refusal names info/grafts" grep -q "info/grafts" "$T/out"
rm -f "$G/.git/info/grafts"
gstage reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "without grafts the approval goes ahead" test "$rc" -eq 0
check "the commits a graft would hide are listed" sh -c "grep -q 'hidden change 1' '$T/out' && grep -q 'hidden change 2' '$T/out'"

printf '\n# evil\n' >> "$G/ara/library.py"; gitq add ara/library.py
gitq commit -q -m "$(printf 'evil change\r\033[2K  none')"
gstage reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "reapprove after a commit with control characters works" test "$rc" -eq 0
check "the subject text stays visible" grep -q "evil change" "$T/out"
check "no ESC reaches the output" sh -c "! grep -q \"\$(printf '\\033')\" '$T/out'"
check "no CR reaches the output" sh -c "! grep -q \"\$(printf '\\r')\" '$T/out'"
printf '\n# bidi\n' >> "$G/ara/library.py"; gitq add ara/library.py
gitq commit -q -m "$(printf 'bidi \342\200\256change')"
gstage reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "reapprove after a commit with U+202E in its subject works" test "$rc" -eq 0
check "the commit list shows no raw U+202E" sh -c "! grep -qF \"\$(printf '\\342\\200\\256')\" '$T/out'"
check "the commit list shows the U+202E as ?" grep -q "bidi ?change" "$T/out"
jq '.note = "x\u001b[2Ky"' "$GR" > "$T/a.json" && mv "$T/a.json" "$GR"
TTYF="$YES" gstage reapprove my-paper research --yes >"$T/out" 2>&1
check "control characters in an approval file are stripped too" sh -c "! grep -q \"\$(printf '\\033')\" '$T/out'"
echo "stage.sh fsck first, broken git, no --yes outside git (H8)"
# put_obj <id> <type> <file>: overwrite object <id> as a loose object of <type> holding <file>'s bytes (id kept)
put_obj() {
  python3 - "$G/.git" "$1" "$2" "$3" <<'PY'
import os, sys, zlib
gitdir, oid, typ, src = sys.argv[1:]
data = open(src, "rb").read()
d = os.path.join(gitdir, "objects", oid[:2])
os.makedirs(d, exist_ok=True)
path = os.path.join(d, oid[2:])
if os.path.exists(path):
    os.chmod(path, 0o644)
open(path, "wb").write(zlib.compress(b"%s %d\0" % (typ.encode(), len(data)) + data))
PY
}
gstage reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "baseline: a clean reapprove works" test "$rc" -eq 0
check "no grafts deprecation hints in the output" sh -c "! grep -q '^hint:' '$T/out'"
P="$(gitq rev-parse HEAD)"
rm -rf "$T/gitbak"; cp -R "$G/.git" "$T/gitbak"
restore_git() { rm -rf "$G/.git"; cp -R "$T/gitbak" "$G/.git"; gitq checkout -q -- . 2>/dev/null; gitq reset -q --hard "$P"; }
prepare_range() {  # two commits after the approval: E2 (code) and D2 (docs)
  printf '\n# E2\n' >> "$G/ara/library.py"; gitq add ara/library.py; gitq commit -q -m "E2 evil"
  printf '\nD2\n' >> "$G/README.md"; gitq add README.md; gitq commit -q -m "D2 docs"
}
attack_a() { gitq cat-file tree HEAD:ara > "$T/tree"; put_obj "$(gitq rev-parse "$P:ara")" tree "$T/tree"; }
attack_b() {
  PP="$(gitq rev-parse "$P^")"
  gitq cat-file commit "$PP" | python3 -c 'import sys, re; h = sys.argv[1]; s = sys.stdin.read(); s = re.sub(r"^parent [0-9a-f]+$", "parent " + h, s, count=1, flags=re.M) if re.search(r"^parent ", s, re.M) else s.replace("\n", "\nparent " + h + "\n", 1); sys.stdout.write(s)' "$(gitq rev-parse HEAD)" > "$T/commit"
  put_obj "$PP" commit "$T/commit"
}
for form in loose packed; do
  for atk in a b; do
    prepare_range; "attack_$atk"
    [ "$form" = packed ] && { gitq repack -a -d -q >/dev/null 2>&1; gitq prune-packed >/dev/null 2>&1; }
    gstage reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
    check "finding ${atk} ($form): a tampered object behind head_sha is refused" test "$rc" -eq 1
    check "finding ${atk} ($form): the refusal says git fsck failed" grep -q "the repository is corrupt or was tampered with (git fsck failed); nothing was approved" "$T/out"
    check "finding ${atk} ($form): the FIX says restore from a clean clone" grep -q "^FIX: run git fsck yourself and restore from a clean clone or your remote" "$T/out"
    restore_git
  done
done
gitq config fsck.skipList "$T/skip"
gstage reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "fsck.* settings in the repo config are refused" test "$rc" -eq 1
check "that refusal names the fsck setting" grep -q "fsck.skiplist" "$T/out"
gitq config --unset fsck.skipList

# The seams are ignored without ARA_TEST_MODE=1. These runs are the one exception to running stage.sh in test mode:
# what they prove is that production mode ignores every seam, so they must run in production mode. They only read
# the real ledger (in the passwd home) and can never write it: it has no entry for this temporary workspace, so
# stage.sh refuses at L7 before any recheck or write; a runner with no passwd home (some CI containers) refuses even
# earlier. Both refusals are accepted, and each run asserts that nothing was created in the real ledger.
PRODLD="$(python3 -I -S -c 'import hashlib, os, pwd, sys
try: h = pwd.getpwuid(os.getuid()).pw_dir
except KeyError: h = ""
print(os.path.join(h + "/.local/share/ara/approvals", hashlib.sha256(os.fsencode(os.path.realpath(sys.argv[1]))).hexdigest()))' "$WS4")"
prod_refused() { grep -q "earlier approvals of my-paper are not in the approval ledger, so nothing was approved" "$T/out" ||
  grep -q "cannot find your home folder, so nothing was approved" "$T/out"; }
prod_names_real() { { grep -q '/.local/share/ara/approvals/' "$T/out" || grep -q "cannot find your home folder" "$T/out"; } &&
  ! grep -q '.ara-ledger' "$T/out"; }
check "the real ledger has no folder for this temporary workspace before the production-mode runs" test ! -e "$PRODLD"
(cd "$G" && ARA_WORKSPACE="$WS4" ARA_RECHECK_CMD=true bash scripts/stage.sh reapprove my-paper research --yes) >"$T/out" 2>&1; rc=$?
check "ARA_RECHECK_CMD without ARA_TEST_MODE is ignored (fails closed)" test "$rc" -eq 1
check "without test mode it refuses at L7 (or for a missing passwd home), before any write" prod_refused
check "without test mode the refusal names the real ledger, not the test one" prod_names_real
check "without test mode no recheck ran" sh -c "! grep -q 'rechecking the included references' '$T/out'"
check "without test mode nothing was created in the real ledger" test ! -e "$PRODLD"
(cd "$G" && ARA_WORKSPACE="$WS4" ARA_RECHECK_FIXTURES="$FX" bash scripts/stage.sh reapprove my-paper research --yes) >"$T/out" 2>&1; rc=$?
check "ARA_RECHECK_FIXTURES without ARA_TEST_MODE is ignored (fails closed)" test "$rc" -eq 1
check "that refusal is at L7 (or for a missing passwd home) too" prod_refused
check "that refusal names the real ledger too" prod_names_real
check "ARA_RECHECK_FIXTURES without test mode created nothing in the real ledger" test ! -e "$PRODLD"
LD4="$T/ledger4"
for n in research-plan research; do
  (cd "$G" && ARA_TEST_MODE=1 ARA_LEDGER_DIR="$LD4" ARA_WORKSPACE="$WS4" python3 -c 'import sys; from tests.fixtures.ledger import record; record("my-paper", sys.argv[1])' "$n")
done
(cd "$G" && ARA_WORKSPACE="$WS4" ARA_LEDGER_DIR="$LD4" bash scripts/stage.sh reapprove my-paper research --yes) >"$T/out" 2>&1; rc=$?
check "ARA_LEDGER_DIR without ARA_TEST_MODE is ignored, even when it holds entries (refused)" test "$rc" -eq 1
check "that refusal is at L7 (or for a missing passwd home)" prod_refused
check "that refusal names the real ledger, not ARA_LEDGER_DIR" sh -c "! grep -qF '$LD4' '$T/out'"
check "that refusal names the real ledger (or the missing passwd home)" prod_names_real
check "ARA_LEDGER_DIR without test mode created nothing in the real ledger" test ! -e "$PRODLD"
seam_reads() { grep -nE 'ARA_(RECHECK_CMD|RECHECK_FIXTURES|WALK_LIMIT|TTY|PY_CANDIDATES|LEDGER_DIR)' "$REPO/scripts/stage.sh" | grep -vE '^[0-9]+:[[:space:]]*#'; }
check "stage.sh reads the test seams (the static check below is not vacuous)" test "$(seam_reads | wc -l | tr -d ' ')" -ge 6
check "every stage.sh line that reads a test seam also checks \"\$TEST_MODE\" = 1" test -z "$(seam_reads | grep -vF '"$TEST_MODE" = 1')"
check "the earlier research approval is kept after a refused reapprove" jq -e --arg h "$P" '.head_sha == $h' "$GR"

cp "$G/.git/HEAD" "$T/HEAD.bak"; printf 'garbage\n' > "$G/.git/HEAD"
gstage reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "garbage in .git/HEAD is refused (not the non-git path)" test "$rc" -eq 1
check "the refusal says git does not recognise the repository" grep -q "git does not recognise" "$T/out"
check "it does not fall back to the working tree" sh -c "! grep -q 'not a git checkout' '$T/out'"
cp "$T/HEAD.bak" "$G/.git/HEAD"
mv "$G/.git" "$T/realgit"; ln -s "$T/nonexistent" "$G/.git"
gstage reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "a broken .git symlink is refused" test "$rc" -eq 1
check "that refusal says git does not recognise the repository" grep -q "git does not recognise" "$T/out"
rm -f "$G/.git"; mv "$T/realgit" "$G/.git"
mv "$G/.git" "$G/zz"
gstage reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "with .git renamed, --yes is not enough (no terminal: refused)" test "$rc" -eq 1
check "the loud not-a-git-checkout warning is shown" grep -q "this folder is not a git checkout: code changes cannot be listed; approval runs the code as it is on disk" "$T/out"
TTYF="$YES" gstage reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "with .git renamed, a terminal yes approves" test "$rc" -eq 0
mv "$G/zz" "$G/.git"

echo "stage.sh commit list past the walk limit, approved ancestors, unsupported entries (H9)"
TTYF="$YES" gstage reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "baseline: a terminal-confirmed reapprove records head_sha again" test "$rc" -eq 0
printf '\n# E evil\n' >> "$G/ara/library.py"; gitq add ara/library.py; gitq commit -q -m "E: evil"
for n in 1 2 3 4 5 6; do gitq commit -q --allow-empty -m "empty $n"; done
# Production mode again (the exception above): refused at L7 before any walk or write.
(cd "$G" && ARA_WORKSPACE="$WS4" ARA_WALK_LIMIT=3 bash scripts/stage.sh reapprove my-paper research --yes) >"$T/out" 2>&1
check "ARA_WALK_LIMIT without ARA_TEST_MODE is ignored (real ledger, refused before any walk)" sh -c "! grep -q 'listed with git log' '$T/out'"
check "that refusal is at L7 (or for a missing passwd home)" prod_refused
check "that refusal names the real ledger (or the missing passwd home)" prod_names_real
check "ARA_WALK_LIMIT without test mode created nothing in the real ledger" test ! -e "$PRODLD"
ARA_WALK_LIMIT=3 gstage reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "past the walk limit --yes is not enough (no terminal: refused)" test "$rc" -eq 1
check "past the walk limit it does not claim history was rewritten" sh -c "! grep -q 'history was rewritten' '$T/out'"
check "past the walk limit the list is labelled as from git log" grep -q "more than 3 commits since the last approval; code commits listed with git log" "$T/out"
check "past the walk limit the evil code commit is listed" grep -q "E: evil" "$T/out"
check "past the walk limit empty commits are not listed" sh -c "! grep -q 'empty 3' '$T/out'"
ARA_WALK_LIMIT=3 TTYF="$YES" gstage reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "past the walk limit a terminal yes approves" test "$rc" -eq 0

FORK="$(gitq rev-parse HEAD~3)"
gitq checkout -q -b side "$FORK"
printf '\n# side\n' >> "$G/ara/paths.py"; gitq add ara/paths.py; gitq commit -q -m "S: side code"
gitq checkout -q -
printf '\n# main\n' >> "$G/ara/library.py"; gitq add ara/library.py; gitq commit -q -m "M: main code"
gitq merge -q --no-edit -m "merge side" side
gstage reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "a merge of a pre-approval fork: --yes is enough" test "$rc" -eq 0
check "the merge lists the new side commit" grep -q "S: side code" "$T/out"
check "the merge lists the new main commit" grep -q "M: main code" "$T/out"
check "the merge does not re-list approved history" sh -c "! grep -q 'E: evil' '$T/out' && ! grep -q 'hidden change 1' '$T/out' && ! grep -q ' init$' '$T/out'"
gitq branch -q -D side

P5="$(gitq rev-parse HEAD)"; BLOB="$(gitq rev-parse HEAD:README.md)"
ODD="$( (gitq ls-tree HEAD; printf '100644 blob %s\t.GIT\n' "$BLOB") | gitq mktree)"
C1="$(gitq commit-tree "$ODD" -p "$P5" -m "odd tree")"
C2="$(gitq commit-tree "$(gitq rev-parse 'HEAD^{tree}')" -p "$C1" -m "normal again")"
gitq update-ref HEAD "$C2"
gstage reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "an odd tree entry in history (not HEAD) is refused" test "$rc" -eq 1
check "the refusal says history contains an unsupported entry" grep -q "history contains an unsupported entry; approval refused" "$T/out"
check "the refusal names the commit" grep -q "$C1" "$T/out"
check "the refusal does not suggest replacing a file" sh -c "! grep -q 'replace it with a plain file' '$T/out'"
gitq update-ref HEAD "$C1"
gstage reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "an odd tree entry at HEAD is refused" test "$rc" -eq 1
check "the HEAD refusal names the commit and HEAD" sh -c "grep -q '$C1' '$T/out' && grep -q 'HEAD' '$T/out'"
check "the HEAD refusal suggests a fix" grep -q "^FIX: .*commit" "$T/out"
gitq update-ref HEAD "$P5"

# Clock forgery (L7): a planted approval with a later ts and head_sha = HEAD would empty the commit list; it is not
# in the ledger, so approve refuses before listing anything.
FORGED="$WS4/runs/my-paper/approvals/plan.json"
jq -n --arg h "$P5" '{stage: "plan", approved_by: "human", ts: "2099-01-01T00:00:00Z", note: "", head_sha: $h}' > "$FORGED"
gstage approve my-paper finalize --yes >"$T/out" 2>&1; rc=$?
check "a forged later approval (ts 2099, head_sha = HEAD) is refused (L7)" test "$rc" -eq 1
check "the refusal says it is not in the approval ledger" grep -q "not in the approval ledger" "$T/out"
check "the forged approval does not empty the commit list" sh -c "! grep -q 'since the last approval ($P5)' '$T/out'"
check "nothing approved after the forgery" test ! -e "$WS4/runs/my-paper/approvals/finalize.json"
rm -f "$FORGED"
# The same forgery on the approval being reapproved: L7 exempts it, so only "PREV from recorded approvals" keeps it
# from anchoring the commit list.
GE="$(cd "$G" && ARA_TEST_MODE=1 ARA_WORKSPACE="$WS4" python3 -c 'from ara import ledger; print(ledger.entry_path("my-paper", "research"))')"
cp "$GR" "$T/gr.keep"; cp "$GE" "$T/ge.keep"; rm -f "$GE"
jq --arg h "$P5" '.ts = "2099-01-01T00:00:00Z" | .head_sha = $h' "$T/gr.keep" > "$GR"
gstage reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "a forged, unrecorded reapprove target does not anchor the commit list" sh -c "! grep -q 'since the last approval ($P5)' '$T/out'"
check "with the forged target, --yes alone is refused" test "$rc" -eq 1
cp "$T/gr.keep" "$GR"; cp "$T/ge.keep" "$GE"

# The reader alone on a store whose object does not hash to its id: exit 3 (fsck in stage.sh normally stops this first).
awk "/^GIT_READER='\$/{f=1; next} f && /^'\$/{exit} f" "$REPO/scripts/stage.sh" > "$T/reader.py"
check "the reader was extracted from stage.sh" grep -q "def read(oid, typ" "$T/reader.py"
R="$T/rrepo"; rm -rf "$R" "$T/rdest"; mkdir -p "$R/ara" "$T/rdest"; printf 'print(1)\n' > "$R/ara/cli.py"
git -C "$R" init -q && git -C "$R" add -A && git -C "$R" -c user.name=t -c user.email=t@e.invalid -c commit.gpgsign=false commit -q -m r
CLI="$(git -C "$R" rev-parse HEAD:ara/cli.py)"
printf 'tampered\n' > "$T/tampered"; G="$R" put_obj "$CLI" blob "$T/tampered"
python3 -I -S "$T/reader.py" "$R" "$T/rdest" "$(git -C "$R" rev-parse --show-object-format)" "$(git -C "$R" rev-parse HEAD)" "" 5000 >"$T/out" 2>"$T/err"; rc=$?
check "the reader exits 3 on an object that does not match its id" test "$rc" -eq 3
check "the reader names the object" grep -q "blob $CLI" "$T/err"
unset https_proxy HTTPS_PROXY http_proxy HTTP_PROXY no_proxy NO_PROXY

echo "stage.sh approval ledger"
# Under ARA_TEST_MODE=1 the ledger is <workspace realpath>/.ara-ledger, or ARA_LEDGER_DIR (L3); never the real home.
entry() { (cd "$H" && ARA_TEST_MODE=1 ARA_WORKSPACE="$1" python3 -c 'import sys; from ara import ledger; print(ledger.entry_path(sys.argv[1], sys.argv[2]))' my-paper "$2"); }
fsha() { shasum -a 256 "$1" | cut -d' ' -f1; }
WSR="$(cd "$WS" && pwd -P)"; APD="$WS/runs/my-paper/approvals"
E="$(entry "$WS" research)"; LRUN="$(dirname "$E")"
rm -f "$APD/research.json" "$APD/plan.json" "$LRUN/research.json" "$LRUN/plan.json"
ARA_TEST_MODE=1 ARA_RECHECK_CMD=true stage approve my-paper research --yes >"$T/out" 2>&1; rc=$?
check "approve research passes" test "$rc" -eq 0
check "approve writes the ledger entry that ara's entry_path names" test -f "$E"
check "the entry records the approval's sha-256" test "$(jq -r .sha256 "$E" 2>/dev/null)" = "$(fsha "$APPROVAL")"
check "the entry records slug, name and workspace realpath" jq -e --arg w "$WSR" '.slug == "my-paper" and .name == "research" and .workspace == $w' "$E"
check "the entry records a UTC time" jq -e '.ts | test("^[0-9]{4}-..-..T..:..:..Z$")' "$E"
check "under test mode the entry lies in the workspace's .ara-ledger" sh -c "case '$E' in '$WSR'/.ara-ledger/*) exit 0 ;; esac; exit 1"
check "ara reads the new approval as recorded" sh -c "cd '$H' && ARA_TEST_MODE=1 ARA_WORKSPACE='$WS' python3 -c 'import sys; from ara import ledger; sys.exit(not ledger.recorded(\"my-paper\", \"research\"))'"

rm -rf "$APD/history" "$LRUN/history"; OLDSHA="$(fsha "$APPROVAL")"
ARA_TEST_MODE=1 ARA_RECHECK_CMD=true stage reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "reapprove research passes" test "$rc" -eq 0
ARCH="$(ls "$APD/history" 2>/dev/null)"
check "reapprove archives the old approval" test -n "$ARCH"
check "the old entry moves to the ledger history with the archived approval's basename" test -f "$LRUN/history/$ARCH"
check "the archived entry records the old approval" test "$(jq -r .sha256 "$LRUN/history/$ARCH" 2>/dev/null)" = "$OLDSHA"
check "the new entry records the new approval" test "$(jq -r .sha256 "$E" 2>/dev/null)" = "$(fsha "$APPROVAL")"
check "one entry in the ledger history" test "$(ls "$LRUN/history" 2>/dev/null | wc -l | tr -d ' ')" = 1

mv "$APPROVAL" "$T/research.keep"; rm -f "$E"
cp "$LRUN/research-plan.json" "$T/rp.entry"; rm -f "$LRUN/research-plan.json"
ARA_TEST_MODE=1 ARA_RECHECK_CMD=true stage approve my-paper research --yes >"$T/out" 2>&1; rc=$?
check "an unrecorded earlier approval refuses approve (exit 1, L7)" test "$rc" -eq 1
check "the refusal names research-plan" grep -q "research-plan" "$T/out"
check "the refusal says it is not in the approval ledger" grep -q "not in the approval ledger" "$T/out"
check "the FIX names stage.sh adopt" grep -q "^FIX:.*stage.sh adopt my-paper" "$T/out"
check "no approval written after the L7 refusal" test ! -e "$APPROVAL"
check "no entry written after the L7 refusal" test ! -e "$E"
cp "$T/rp.entry" "$LRUN/research-plan.json"; cp "$APD/research-plan.json" "$T/rp.keep"
printf ' ' >> "$APD/research-plan.json"
ARA_TEST_MODE=1 ARA_RECHECK_CMD=true stage approve my-paper research --yes >"$T/out" 2>&1; rc=$?
check "an earlier approval that differs from its entry refuses approve (exit 1)" test "$rc" -eq 1
check "that refusal names research-plan" grep -q "research-plan" "$T/out"
check "that refusal says it is not in the approval ledger" grep -q "not in the approval ledger" "$T/out"
check "that FIX names stage.sh adopt" grep -q "^FIX:.*stage.sh adopt my-paper" "$T/out"
check "no approval written after the differs refusal" test ! -e "$APPROVAL"
cp "$T/rp.keep" "$APD/research-plan.json"
cat "$T/rp.entry" "$T/rp.entry" > "$LRUN/research-plan.json"
ARA_TEST_MODE=1 ARA_RECHECK_CMD=true stage approve my-paper research --yes >"$T/out" 2>&1; rc=$?
check "an entry file holding two JSON documents refuses approve (exit 1)" test "$rc" -eq 1
check "that refusal says research-plan differs" grep -q "research-plan (differs)" "$T/out"
check "ara's reader refuses the two-document entry too" sh -c "cd '$H' && ARA_TEST_MODE=1 ARA_WORKSPACE='$WS' python3 -c 'import sys; from ara import ledger; sys.exit(ledger.recorded(\"my-paper\", \"research-plan\"))'"
check "no approval written after the two-document refusal" test ! -e "$APPROVAL"
cp "$T/rp.entry" "$LRUN/research-plan.json"

mv "$T/research.keep" "$APPROVAL"
ARA_TEST_MODE=1 ARA_RECHECK_CMD=true stage reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "reapprove of an approval that is itself unrecorded is allowed" test "$rc" -eq 0
check "its new entry records the new approval" test "$(jq -r .sha256 "$E" 2>/dev/null)" = "$(fsha "$APPROVAL")"

# stagex <setup> <args>: stage.sh run by exec from a shell that first runs <setup> with its own $$, which stays
# stage.sh's $$, so a test can plant a file at a name stage.sh would derive from its pid.
stagex() { local s="$1"; shift; (cd "$H" && ARA_WORKSPACE="$WS" ARA_TEST_MODE=1 ARA_TTY="$YES" ARA_RECHECK_CMD=true \
  bash -c "$s"' && exec bash scripts/stage.sh "$@"' _ "$@"); }
VICTIM="$T/victim"; printf 'keep\n' > "$VICTIM"
stagex "ln -s '$VICTIM' '$APPROVAL.tmp.'\$\$" reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "a symlink planted at the old fixed temp name: reapprove passes" test "$rc" -eq 0
check "the approval is not written through the planted symlink" test "$(cat "$VICTIM")" = keep
check "the approval is a regular file, not the planted symlink" sh -c "test -f '$APPROVAL' && test ! -L '$APPROVAL'"
check "the entry records the written approval" test "$(jq -r .sha256 "$E" 2>/dev/null)" = "$(fsha "$APPROVAL")"
rm -f "$APD"/research.json.tmp.*

OLDENT="$(fsha "$E")"; cp "$APPROVAL" "$T/r.before"; NHIST="$(ls "$LRUN/history" | wc -l | tr -d ' ')"
stagex "mkdir '$LRUN/.research.json.tmp.'\$\$" reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "an entry write failure refuses reapprove (exit 1)" test "$rc" -eq 1
check "the entry-write FIX says nothing was approved" grep -q "^FIX: nothing was approved" "$T/out"
check "the old entry is moved back from the ledger history" test "$(fsha "$E" 2>/dev/null)" = "$OLDENT"
check "the ledger history gains no entry" test "$(ls "$LRUN/history" | wc -l | tr -d ' ')" = "$NHIST"
check "the approval is unchanged after the failed entry write" cmp -s "$APPROVAL" "$T/r.before"
check "the failed run releases its lock" test ! -e "$LRUN/.lock"
rmdir "$LRUN"/.research.json.tmp.*

PLAN="$APD/plan.json"; mkdir -p "$LRUN"; mkdir "$LRUN/.lock"
ARA_TEST_MODE=1 ARA_RECHECK_CMD=true stage approve my-paper plan --yes >"$T/out" 2>&1; rc=$?
check "a held ledger lock refuses approve (exit 1)" test "$rc" -eq 1
check "the refusal says another stage.sh is recording" grep -q "another stage.sh" "$T/out"
check "the refusal names the lock" grep -qF "$LRUN/.lock" "$T/out"
check "no approval written while the lock is held" test ! -e "$PLAN"
check "no temp file left in approvals/" sh -c "! ls '$APD' | grep -q tmp"
check "the held lock is not removed by the refused run" test -d "$LRUN/.lock"
rmdir "$LRUN/.lock"
ARA_TEST_MODE=1 ARA_RECHECK_CMD=true stage approve my-paper plan --yes >"$T/out" 2>&1; rc=$?
check "after the lock is removed approve passes" test "$rc" -eq 0
check "the run releases its own lock" test ! -e "$LRUN/.lock"

LD="$T/ledger"; WSID="$(printf '%s' "$WSR" | shasum -a 256 | cut -d' ' -f1)"
for n in research-plan plan; do
  (cd "$H" && ARA_TEST_MODE=1 ARA_LEDGER_DIR="$LD" ARA_WORKSPACE="$WS" python3 -c 'import sys; from tests.fixtures.ledger import record; record("my-paper", sys.argv[1])' "$n")
done
ARA_LEDGER_DIR="$LD" ARA_TEST_MODE=1 ARA_RECHECK_CMD=true stage reapprove my-paper research --yes >"$T/out" 2>&1; rc=$?
check "reapprove with ARA_LEDGER_DIR passes" test "$rc" -eq 0
check "ARA_LEDGER_DIR: the entry lands under <dir>/<ws-id>/my-paper/" test -f "$LD/$WSID/my-paper/research.json"
check "ARA_LEDGER_DIR: python's entry_path names the same file" \
  test "$(cd "$H" && ARA_TEST_MODE=1 ARA_LEDGER_DIR="$LD" ARA_WORKSPACE="$WS" python3 -c 'from ara import ledger; print(ledger.entry_path("my-paper", "research"))')" = "$LD/$WSID/my-paper/research.json"
check "ARA_LEDGER_DIR: the entry records the approval" test "$(jq -r .sha256 "$LD/$WSID/my-paper/research.json" 2>/dev/null)" = "$(fsha "$APPROVAL")"

(cd "$H" && ARA_TEST_MODE=1 ARA_WORKSPACE="$WS2" python3 -c 'from tests.py.test_gate_research import make_run; make_run()') ||
  { echo "could not build the test run"; exit 1; }
rm -rf "$WS2/.ara-ledger" "$WS2/runs/my-paper/approvals/research-plan.json"
E2="$(entry "$WS2" research-plan)"
(cd "$H" && ARA_WORKSPACE="$WS2" ARA_TEST_MODE=1 ARA_TTY="$YES" bash scripts/stage.sh approve my-paper research-plan --yes) >"$T/out" 2>&1; rc=$?
check "approve with no ledger folder yet passes" test "$rc" -eq 0
check "approve creates the ledger folder and the entry" test -f "$E2"
check "that entry records the approval" test "$(jq -r .sha256 "$E2" 2>/dev/null)" = "$(fsha "$WS2/runs/my-paper/approvals/research-plan.json")"

echo "stage.sh adopt"
# adopt (L8) records a run's existing approvals after the human confirms them at the terminal; --yes never applies.
rm -rf "$WS2"; mkdir -p "$WS2"
(cd "$H" && ARA_TEST_MODE=1 ARA_WORKSPACE="$WS2" python3 -c 'from tests.py.test_gate_research import make_run; make_run()') ||
  { echo "could not build the test run"; exit 1; }
rm -rf "$WS2/.ara-ledger"  # the run now looks legacy: an approval given before the ledger existed
A2="$WS2/runs/my-paper/approvals"; RP2="$A2/research-plan.json"; E2="$(entry "$WS2" research-plan)"; L2="$(dirname "$E2")"
WS2R="$(cd "$WS2" && pwd -P)"
adopt() { (cd "$H" && ARA_WORKSPACE="${AWS:-$WS2}" ARA_TEST_MODE=1 ARA_TTY="$ATTY" bash scripts/stage.sh adopt "$@"); }
check "before adopt, run status says the approval is not in the ledger" sh -c "cd '$H' && ARA_TEST_MODE=1 ARA_WORKSPACE='$WS2' python3 -m ara run status my-paper 2>&1 | grep -q 'not in the approval ledger'"

ATTY="$T/no-tty" adopt my-paper >"$T/out" 2>&1; rc=$?
check "adopt with no terminal is refused (exit 1)" test "$rc" -eq 1
check "the no-terminal FIX leads with running it in your own terminal" grep -q "^FIX: run this command in your own terminal" "$T/out"
check "no entry written without a terminal" test ! -e "$E2"
ATTY="$T/no-tty" adopt my-paper --yes >"$T/out" 2>&1; rc=$?
check "adopt --yes with no terminal is still refused (exit 1)" test "$rc" -eq 1
check "adopt says --yes does not apply" grep -q -- "--yes does not apply" "$T/out"
check "no entry written with --yes" test ! -e "$E2"
ATTY="$NO" adopt my-paper >"$T/out" 2>&1; rc=$?
check "adopt answered n is refused (exit 1)" test "$rc" -eq 1
check "the n refusal says nothing was adopted" grep -q "WHAT: not confirmed, so nothing was adopted" "$T/out"
check "no entry written after n" test ! -e "$E2"
check "no lock left after n" test ! -e "$L2/.lock"

ATTY="$YES" adopt my-paper >"$T/out" 2>&1; rc=$?
check "adopt answered y passes (exit 0)" test "$rc" -eq 0
check "adopt prints what it adopted" grep -q "adopted: research-plan for my-paper" "$T/out"
check "the listing marks research-plan to be recorded" grep -q "^\* research-plan  stage: " "$T/out"
check "the listing shows the approval's time" grep -q "2026-01-01T00:00:00Z" "$T/out"
check "the listing shows the approval's stage" grep -q "stage: research-plan" "$T/out"
check "the listing shows approved_by" grep -q "approved_by: human" "$T/out"
check "the listing says it is not in the ledger" grep -q "\[not in the ledger\]" "$T/out"
check "adopt asks the L8 question" grep -q "Record the approvals marked above as yours? Answer y only if you gave each one in your own terminal \[y/N\]" "$T/out"
check "adopt writes the entry that ara's entry_path names" test -f "$E2"
check "the entry records the approval (L1 fields)" jq -e --arg h "$(fsha "$RP2")" --arg w "$WS2R" \
  '.sha256 == $h and .slug == "my-paper" and .name == "research-plan" and .workspace == $w and (.ts | test("^[0-9]{4}-..-..T..:..:..Z$"))' "$E2"
check "after adopt, run status no longer says not in the approval ledger" sh -c "! (cd '$H' && ARA_TEST_MODE=1 ARA_WORKSPACE='$WS2' python3 -m ara run status my-paper 2>&1) | grep -q 'not in the approval ledger'"
check "the lock is released after adopt" test ! -e "$L2/.lock"

ATTY="$T/no-tty" adopt my-paper >"$T/out" 2>&1; rc=$?
check "adopt again passes with no terminal (exit 0, nothing asked)" test "$rc" -eq 0
check "adopt again says nothing to adopt" grep -q "nothing to adopt: every approval of my-paper is in the ledger" "$T/out"
check "adopt again lists the approval as in the ledger" grep -q "\[in the ledger\]" "$T/out"

OLDE2="$(fsha "$E2")"; OLDSHA2="$(jq -r .sha256 "$E2")"
printf ' ' >> "$RP2"
ATTY="$NO" adopt my-paper >"$T/out" 2>&1; rc=$?
check "an approval that differs is listed as differing" grep -q "\[differs from the ledger\]" "$T/out"
check "adopt says plainly the bytes changed since the recorded approval" grep -q "changed since the approval recorded" "$T/out"
check "adopt recommends reapprove for a differing approval" grep -q "bash scripts/stage.sh reapprove my-paper research-plan" "$T/out"
check "answered n, the differing entry is left as it was" test "$(fsha "$E2")" = "$OLDE2"
ATTY="$YES" adopt my-paper >"$T/out" 2>&1; rc=$?
check "adopt of a differing approval answered y passes" test "$rc" -eq 0
check "the old entry moves to the ledger history" test "$(ls "$L2/history" 2>/dev/null | wc -l | tr -d ' ')" = 1
check "the history entry is the old one" test "$(jq -r .sha256 "$L2/history/"* 2>/dev/null)" = "$OLDSHA2"
check "the new entry records the changed approval" test "$(jq -r .sha256 "$E2" 2>/dev/null)" = "$(fsha "$RP2")"

printf '{}\n' > "$A2/notes.json"
ATTY="$T/no-tty" adopt my-paper >"$T/out" 2>&1; rc=$?
check "a stray approvals/notes.json does not stop adopt" test "$rc" -eq 0
check "the stray file is skipped with a warning" grep -q "warning: skipping .*notes.json" "$T/out"
check "the stray file gets no entry" test ! -e "$L2/notes.json"

mkdir -p "$T/aside"; mv "$RP2" "$T/aside/"
ATTY="$YES" adopt my-paper >"$T/out" 2>&1; rc=$?
check "a run with no approvals is refused (exit 1)" test "$rc" -eq 1
check "that FIX names stage.sh approve" grep -q "^FIX:.*stage.sh approve my-paper" "$T/out"
mv "$T/aside/research-plan.json" "$RP2"; rm -f "$A2/notes.json"

rm -rf "$WS2/.ara-ledger"; ln -s "$WS2" "$T/ws2link"
AWS="$T/ws2link" ATTY="$YES" adopt my-paper >"$T/out" 2>&1; rc=$?
check "adopt through a symlinked workspace passes" test "$rc" -eq 0
check "the entry lands under the same ws-id as the real workspace" test -f "$E2"
check "python names the same entry for the symlinked spelling" test "$(entry "$T/ws2link" research-plan)" = "$E2"
check "the entry's workspace is the realpath" test "$(jq -r .workspace "$E2" 2>/dev/null)" = "$WS2R"

# research-plan differs and research is not in the ledger: the advice must work as given (reapprove would hit L7).
(cd "$H" && ARA_TEST_MODE=1 ARA_WORKSPACE="$WS2" python3 -c 'from ara import paths; from tests.py.test_gate_research import write_approval; write_approval(paths.run_dir("my-paper"), "research")')
R2="$A2/research.json"; printf ' ' >> "$RP2"
ATTY="$NO" adopt my-paper >"$T/out" 2>&1
ASIDE="$(grep -o "mkdir -p .*research-plan-set-aside-[^']*\.json'" "$T/out")"
check "with another approval to adopt, the advice sets the differing one aside" test -n "$ASIDE"
check "the set-aside never overwrites (mv -n, a unique name)" sh -c "case \"\$1\" in *\"mv -n \"*set-aside-[0-9]*T[0-9]*Z-[0-9]*.json\"'\") exit 0 ;; esac; exit 1" _ "$ASIDE"
check "that advice does not send the user to a reapprove L7 refuses" sh -c "! grep -q 'run bash scripts/stage.sh reapprove my-paper research-plan' '$T/out'"
mkdir -p "$A2/history"; printf 'keep\n' > "$A2/history/research-plan-set-aside.json"
eval "$ASIDE"  # follow the advice as printed
check "following the advice moves the approval out of approvals/" test ! -e "$RP2"
check "an earlier set-aside file is not overwritten" test "$(cat "$A2/history/research-plan-set-aside.json")" = keep
ATTY="$YES" adopt my-paper >"$T/out" 2>&1; rc=$?
check "following the advice: adopt records the others" sh -c "test $rc -eq 0 && grep -q 'adopted: research for my-paper' '$T/out'"
(cd "$H" && ARA_WORKSPACE="$WS2" ARA_TEST_MODE=1 ARA_TTY="$YES" bash scripts/stage.sh approve my-paper research-plan) >"$T/out" 2>&1; rc=$?
check "following the advice: approve of the set-aside stage passes" test "$rc" -eq 0
check "following the advice: run status has nothing outside the ledger" sh -c "! (cd '$H' && ARA_TEST_MODE=1 ARA_WORKSPACE='$WS2' python3 -m ara run status my-paper 2>&1) | grep -q 'not in the approval ledger'"

# A shown field cannot fake a row or a line (newlines), reorder one (bidi marks), or run on (the note is capped).
RLO="$(printf '\342\200\256')"; LSEP="$(printf '\342\200\250')"; Z200="$(printf '%0200d' 0)"; Z201="$(printf '%0201d' 0)"
S200="$(printf '%200s' '' | tr ' ' S)"; S201="$(printf '%201s' '' | tr ' ' S)"; S5000="$(printf '%5000s' '' | tr ' ' S)"
jq --arg note "x${LSEP}y
  research  stage: research  2026-01-01T00:00:00Z  note:   approved_by: human  [in the ledger]
nothing to adopt: every approval of my-paper is in the ledger
$Z201" --arg ts "2026-01-01${RLO}Z00:00:00T" --arg st "$S5000" '.note = $note | .ts = $ts | .stage = $st | .rechecked = true' "$R2" > "$T/r2" && mv "$T/r2" "$R2"
ATTY="$NO" adopt my-paper >"$T/out" 2>&1
check "a note with newlines renders no fake row" sh -c "! grep -q '^  research  stage:' '$T/out'"
check "a note with newlines renders no fake 'nothing to adopt' line" sh -c "! grep -q '^nothing to adopt' '$T/out'"
check "the note's newlines and U+2028 are shown as ?" grep -q "note: x?y?  research  stage" "$T/out"
check "a U+2028 in the note is not shown raw" sh -c "! grep -qF '$LSEP' '$T/out'"
check "a 5000-character stage is cut at 200 characters" sh -c "grep -q 'stage: $S200\.\.\.  ' '$T/out' && ! grep -q '$S201' '$T/out'"
check "rechecked: false is shown as false" grep -q "research-plan  stage: research-plan .*rechecked: false  \[in the ledger\]" "$T/out"
check "a U+202E in ts is not shown raw" sh -c "! grep -qF '$RLO' '$T/out'"
check "the U+202E is shown as ?" grep -q "2026-01-01?Z00:00:00T" "$T/out"
check "the note is cut at 200 characters" sh -c "grep -q 'note: x?.*\.\.\.  approved_by' '$T/out' && ! grep -q '$Z201' '$T/out'"
check "the listing shows a planted rechecked: true" grep -q "rechecked: true" "$T/out"
ATTY="$YES" adopt my-paper >/dev/null 2>&1
(cd "$H" && ARA_WORKSPACE="$WS2" ARA_TEST_MODE=1 ARA_TTY="$NO" bash scripts/stage.sh approve my-paper plan) >"$T/out" 2>&1; rc=$?
check "approve lists the earlier approvals, then is refused on n" sh -c "test $rc -eq 1 && grep -q 'earlier approvals of my-paper' '$T/out'"
check "approve's listing renders no fake row or line" sh -c "! grep -q '^  research  stage:' '$T/out' && ! grep -q '^nothing to adopt' '$T/out'"
check "approve's listing shows the newlines and U+202E as ?" grep -q "research  2026-01-01?Z00:00:00T  x?y?  research  stage" "$T/out"
check "approve's listing shows no raw U+202E" sh -c "! grep -qF '$RLO' '$T/out'"
check "approve's listing caps the note" sh -c "! grep -q '$Z201' '$T/out'"

AWS="$T/no${RLO}ws" ATTY="$YES" adopt my-paper >"$T/out" 2>&1; rc=$?
check "a missing workspace with U+202E in its path is refused" test "$rc" -eq 1
check "the path in the error text shows no raw U+202E" sh -c "! grep -qF '$RLO' '$T/out' && grep -q 'no workspace .*no?ws' '$T/out'"

ATTY="$YES" adopt X >"$T/out" 2>&1; rc=$?
check "adopt with a bad slug is refused (exit 1)" test "$rc" -eq 1
(cd "$H" && ARA_WORKSPACE="$WS2" ARA_TEST_MODE=1 ARA_TTY="$YES" bash scripts/stage.sh adopt) >"$T/out" 2>&1; rc=$?
check "adopt with no slug is a usage error (exit 2)" test "$rc" -eq 2
check "the usage line names adopt" grep -q "adopt <slug>" "$T/out"

echo; echo "stage approve passed: $PASS  failed: $FAIL"; [ $FAIL -eq 0 ]
