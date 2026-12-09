#!/bin/bash
# Human approvals: guard rules (must block and must allow) and scripts/stage.sh behaviour.
#   bash tests/sh/stage-guard.sh
set -u
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
PASS=0; FAIL=0
ok()  { PASS=$((PASS + 1)); printf '  ok   %s\n' "$1"; }
bad() { FAIL=$((FAIL + 1)); printf '  FAIL %s\n' "$1"; [ -n "${2:-}" ] && printf '       %s\n' "$2"; }
check() { local n="$1"; shift; if "$@" >/dev/null 2>&1; then ok "$n"; else bad "$n"; fi; }

TMPD="${TMPDIR:-/tmp}"; TMPD="${TMPD%/}"  # no // in paths: the guard denies them (R29)
H="$(mktemp -d "$TMPD/stage-guard-test.XXXXXX")"; WS="$(mktemp -d "$TMPD/stage-guard-ws.XXXXXX")"
trap 'rm -rf "$H" "$WS"' EXIT
(cd "$REPO" && tar --exclude ./.git --exclude ./.harness --exclude ./workspace -cf - .) | (cd "$H" && tar -xf -)
mkdir -p "$H/.harness"
ln -sfn ../avatars/academic "$H/.harness/active"
W="$H/workspace"

decide() {
  local out; out="$(printf '%s' "$1" | HARNESS_DIR="$H" bash "$H/kernel/hooks/guard.sh" 2>/dev/null)" || { echo error; return; }
  if [ -z "$out" ]; then echo allow; else printf '%s' "$out" | jq -r '.hookSpecificOutput.permissionDecision'; fi
}
expect() { local got; got="$(decide "$3")"; if [ "$got" = "$2" ]; then ok "$1"; else bad "$1" "expected $2, got $got"; fi; }
bash_call() { jq -nc --arg c "$1" '{tool_name:"Bash", tool_input:{command:$c}}'; }
file_call() { jq -nc --arg t "$1" --arg p "$2" '{tool_name:$t, tool_input:{file_path:$p}}'; }
write_call() { jq -nc --arg p "$1" --arg c "$2" '{tool_name:"Write", tool_input:{file_path:$p, content:$c}}'; }

echo "guardrails (must block and must allow)"
echo "  academic-approval-shell"
expect "denies the agent running stage.sh approve" deny "$(bash_call "bash scripts/stage.sh approve x research")"
expect "denies approve with a note and path prefix" deny "$(bash_call "./scripts/stage.sh approve my-paper plan 'ok'")"
expect "denies approve chained after another command" deny "$(bash_call "cd $H && bash scripts/stage.sh approve x finalize")"
expect "allows stage.sh with no approve" allow "$(bash_call "bash scripts/stage.sh --help")"
expect "allows reading stage.sh" allow "$(bash_call "cat scripts/stage.sh")"
expect "denies the agent running stage.sh adopt" deny "$(bash_call "bash scripts/stage.sh adopt my-paper")"
expect "denies adopt with a quoted subcommand" deny "$(bash_call "bash scripts/stage.sh 'adopt' my-paper")"
expect "denies adopt with a quoted script name" deny "$(bash_call "bash \"scripts/stage.sh\" adopt my-paper")"
# adopt anywhere in a command: a pseudo-terminal can answer adopt's confirmation, so wrappers are denied too
for C in './scripts/stage.sh adopt x' '/bin/bash scripts/stage.sh adopt x' 'script -q /dev/null bash scripts/stage.sh adopt x' \
  "expect -c 'spawn bash scripts/stage.sh adopt x; send y\\r; expect eof'" 'bash -c "bash scripts/stage.sh adopt x"' \
  'env bash scripts/stage.sh adopt x' 'nohup bash scripts/stage.sh adopt x' 'printf "y\n" | bash scripts/stage.sh adopt x' \
  "python3 -c \"import pty; pty.spawn(['bash','scripts/stage.sh','adopt','x'])\"" \
  "python3 -c \"import pty,os; pid,fd=pty.fork(); pid or os.execvp('bash',['bash','-c','scripts/stage.sh adopt x'])\"" \
  "cd $H && bash 'scripts/stage.sh' \"adopt\" x" $'bash scripts/stage.sh \\\n adopt x' $'bash scripts/stage.sh \\\n approve x plan'; do
  expect "denies $C" deny "$(bash_call "$C")"
done
# fix round 1: stage.sh drops --yes from any position, and a list form with cwd=scripts names stage.sh without scripts/
for C in 'bash scripts/stage.sh --yes approve my-paper plan' 'bash scripts/stage.sh --yes adopt x' \
  'bash scripts/stage.sh --yes reapprove my-paper research' 'bash scripts/stage.sh --yes --yes approve my-paper plan' \
  "python3 -c \"import pexpect; c=pexpect.spawn('bash',['stage.sh','adopt','x'],cwd='scripts'); c.sendline('y')\"" \
  "python3 -c \"import subprocess; subprocess.run(['bash','stage.sh','adopt','x'],cwd='scripts',input=b'y')\"" \
  "python3 -c \"import ptyprocess; ptyprocess.PtyProcess.spawn(['bash', 'stage.sh', 'approve', 'x', 'plan'], cwd='scripts')\"" \
  "node -e \"require('child_process').spawnSync('bash',['stage.sh','reapprove','x','plan'],{cwd:'scripts'})\""; do
  expect "denies $C" deny "$(bash_call "$C")"
done
# fix round 2: a path prefix before a terminal proxy
for C in '/usr/bin/script -q /dev/null bash scripts/stage.sh adopt x' "/usr/bin/expect -c 'spawn bash scripts/stage.sh adopt x'" \
  "/usr/local/bin/tmux send-keys -t a 'bash scripts/stage.sh' Space 'adopt x' Enter" "/usr/bin/screen -S a -X stuff 'y\\n'" \
  "cd /tmp && /usr/local/bin/tmux send-keys -t a 'y' Enter" './bin/screen -dmS a bash' \
  '/usr/bin/script -q /dev/null bash' "/usr/bin/expect -c 'spawn bash; send y'"; do
  expect "denies $C" deny "$(bash_call "$C")"
done
# over-block (as for approve): any command that spells "stage.sh adopt", such as grep -n "stage.sh adopt" README.md
for C in 'grep adopt scripts/stage.sh' 'git diff scripts/stage.sh' 'ls ~/.local/share' 'bash tests/sh/stage-approve.sh' \
  'grep -n adopt README.md'; do
  expect "allows $C" allow "$(bash_call "$C")"
done
echo "  academic-approvals-write"
expect "denies Write to an approval file" deny "$(file_call Write "$W/runs/x/approvals/a.json")"
expect "denies Edit to an approval file" deny "$(file_call Edit "$W/runs/x/approvals/research.json")"
expect "denies a shell redirect into approvals" deny "$(bash_call "echo '{}' > workspace/runs/x/approvals/a.json")"
expect "denies tee into approvals" deny "$(bash_call "echo '{}' | tee workspace/runs/x/approvals/a.json")"
expect "denies cp into approvals" deny "$(bash_call "cp /tmp/a.json workspace/runs/x/approvals/a.json")"
expect "denies mv into approvals" deny "$(bash_call "mv /tmp/a.json workspace/runs/x/approvals/a.json")"
expect "denies a script writing approvals" deny "$(bash_call "python3 -c 'open(\"workspace/runs/x/approvals/a.json\",\"w\")'")"
expect "denies python -m ara touching approvals" deny "$(bash_call "python3 -m ara run status x > workspace/runs/x/approvals/a.json")"
expect "denies jq redirect into approvals" deny "$(bash_call "jq -n '{}' > workspace/runs/x/approvals/a.json")"
expect "allows reading an approval with 2>&1" allow "$(bash_call "cat workspace/runs/x/approvals/a.json 2>&1")"
expect "allows listing approvals" allow "$(bash_call "ls workspace/runs/x/approvals/")"
expect "allows reading an approval with jq" allow "$(bash_call "jq .ts workspace/runs/x/approvals/research.json")"
expect "allows Read of an approval" allow "$(file_call Read "$W/runs/x/approvals/research.json")"
echo "  academic-run-manifest-write"
expect "denies Write to run.json" deny "$(file_call Write "$W/runs/x/run.json")"
expect "denies Edit to run.json" deny "$(file_call Edit "$W/runs/x/run.json")"
expect "allows reading run.json" allow "$(file_call Read "$W/runs/x/run.json")"
expect "allows ara run status" allow "$(bash_call "python3 -m ara run status x")"
expect "allows writing a brief in a run" allow "$(file_call Write "$W/runs/x/brief.md")"
echo "  approvals shell writes, multi-line and relative (must block)"
NL=$'\n'
expect "denies a heredoc python write into approvals" deny "$(bash_call "python3 - <<'EOF'${NL}import json${NL}json.dump({}, open('workspace/runs/x/approvals/research.json','w'))${NL}EOF")"
expect "denies tee on a later line" deny "$(bash_call "printf '{}' |${NL}tee workspace/runs/x/approvals/research.json")"
expect "denies cd to the run then redirect into approvals/" deny "$(bash_call "cd workspace/runs/x && echo '{}' > approvals/a.json")"
expect "denies cd into approvals then redirect" deny "$(bash_call "cd workspace/runs/x/approvals && echo '{}' > research.json")"
expect "denies cd workspace, then cp into runs/x/approvals/" deny "$(bash_call "cd workspace && cp /tmp/x runs/x/approvals/a.json")"
expect "denies cp into approvals/ when the command names runs" deny "$(bash_call "cd runs/x && cp /tmp/x approvals/a.json")"
expect "denies cp into approvals/ when the command names workspace" deny "$(bash_call "cd workspace/runs/x; cp /tmp/x approvals/a.json")"
expect "allows listing approvals after cd into workspace" allow "$(bash_call "cd workspace && ls runs/x/approvals/")"
echo "  academic-run-manifest-shell"
expect "denies jq rewriting run.json" deny "$(bash_call "jq '.token_cap=9999999' workspace/runs/x/run.json > /tmp/r && mv /tmp/r workspace/runs/x/run.json")"
expect "denies sed -i on run.json" deny "$(bash_call "sed -i '' 's/2000000/9000000/' workspace/runs/x/run.json")"
expect "denies a heredoc python write of run.json" deny "$(bash_call "python3 - <<'EOF'${NL}open('workspace/runs/x/run.json','w').write('{}')${NL}EOF")"
expect "allows ara run new" allow "$(bash_call "python3 -m ara run new my-paper --topic t")"
expect "allows cat run.json" allow "$(bash_call "cat workspace/runs/x/run.json")"
expect "allows jq reading run.json" allow "$(bash_call "jq . workspace/runs/x/run.json")"
echo "  academic-corpus-readonly"
expect "denies Write of a corpus PDF" deny "$(file_call Write "$W/runs/x/sources/a.pdf")"
expect "denies Edit of a corpus PDF" deny "$(file_call Edit "$W/runs/x/sources/Smith 2020.pdf")"
expect "denies MultiEdit of an upper-case .PDF" deny "$(file_call MultiEdit "$W/runs/x/sources/a.PDF")"
expect "denies rm of a corpus PDF" deny "$(bash_call "rm workspace/runs/x/sources/a.pdf")"
expect "denies mv of a corpus PDF" deny "$(bash_call "mv workspace/runs/x/sources/a.pdf /tmp/")"
expect "denies a redirect over a corpus PDF" deny "$(bash_call "echo x > workspace/runs/x/sources/a.pdf")"
expect "denies cp into sources/ of a PDF" deny "$(bash_call "cp /tmp/b.pdf workspace/runs/x/sources/b.pdf")"
expect "denies cd into sources then rm a PDF" deny "$(bash_call "cd workspace/runs/x/sources && rm a.pdf")"
expect "denies a multi-line tee into a corpus PDF" deny "$(bash_call "printf x |${NL}tee workspace/runs/x/sources/a.pdf")"
expect "denies cd to the run then rm sources/a.pdf" deny "$(bash_call "cd workspace/runs/x && rm sources/a.pdf")"
expect "denies cd to the run, newline, rm sources/a.pdf" deny "$(bash_call "cd workspace/runs/x${NL}rm sources/a.pdf")"
expect "denies cd workspace then rm runs/x/sources/a.pdf" deny "$(bash_call "cd workspace && rm runs/x/sources/a.pdf")"
expect "denies rm of sources/*" deny "$(bash_call "rm workspace/runs/x/sources/*")"
expect "denies cd into sources then rm *" deny "$(bash_call "cd workspace/runs/x/sources && rm *")"
expect "denies mv of the sources folder" deny "$(bash_call "mv workspace/runs/x/sources workspace/runs/x/old")"
expect "denies find -delete in sources" deny "$(bash_call "find workspace/runs/x/sources -name '*.pdf' -delete")"
expect "denies unlink of a corpus PDF" deny "$(bash_call "unlink workspace/runs/x/sources/a.pdf")"
expect "denies truncate of a corpus PDF" deny "$(bash_call "truncate -s0 workspace/runs/x/sources/a.pdf")"
expect "denies python os.remove of a corpus PDF" deny "$(bash_call "python3 -c \"import os; os.remove('workspace/runs/x/sources/a.pdf')\"")"
expect "allows ls sources/ piped with 2>&1" allow "$(bash_call "ls workspace/runs/x/sources/ 2>&1 | head")"
expect "allows ara corpus scan" allow "$(bash_call "python3 -m ara corpus scan x")"
expect "allows listing sources/" allow "$(bash_call "ls workspace/runs/x/sources/")"
expect "denies writing extracted text in sources/ (C2)" deny "$(file_call Write "$W/runs/x/sources/10-5555-a.txt")"
expect "denies Write of the source manifest" deny "$(file_call Write "$W/runs/x/sources/manifest.json")"
expect "denies Edit of a text file in mixed-case Sources/" deny "$(file_call Edit "$W/runs/x/Sources/10-1-abc.txt")"
expect "denies a redirect over a stored source text" deny "$(bash_call "echo x > workspace/runs/x/sources/10-1-abc.txt")"
expect "denies cp into mixed-case SOURCES/" deny "$(bash_call "cp /tmp/t workspace/runs/x/SOURCES/10-1-abc.txt")"
expect "allows Read of a stored source text" allow "$(file_call Read "$W/runs/x/sources/10-1-abc.txt")"
expect "allows Write of a note outside sources/" allow "$(file_call Write "$W/runs/x/notes.md")"
expect "allows reading a text file with 2>&1" allow "$(bash_call "cat workspace/runs/x/sources/a.txt 2>&1")"
expect "allows Read of a corpus PDF" allow "$(file_call Read "$W/runs/x/sources/a.pdf")"
echo "  core-pass-state-shell on a run feature list"
expect "denies jq setting passing in a run feature list" deny "$(bash_call "jq '.features[0].state=\"passing\"' workspace/runs/x/feature_list.json > /tmp/f && mv /tmp/f workspace/runs/x/feature_list.json")"
echo "  academic-run-features-write / -shell (R29, C3)"
edit_call() { jq -nc --arg p "$1" --arg o "$2" --arg n "$3" '{tool_name:"Edit", tool_input:{file_path:$p, old_string:$o, new_string:$n}}'; }
expect "denies Edit of a run verification to true" deny "$(edit_call "$W/runs/x/feature_list.json" '"verification": "python3 -m ara gate research x"' '"verification": "true"')"
expect "denies Write of a run feature list" deny "$(write_call "$W/runs/x/feature_list.json" '{"features":[{"id":"stage-research","verification":"true"}]}')"
expect "denies jq rewriting a run verification" deny "$(bash_call "jq '.features[1].verification=\"true\"' workspace/runs/x/feature_list.json > /tmp/f && mv /tmp/f workspace/runs/x/feature_list.json")"
expect "denies cd to the run then sed -i feature_list.json" deny "$(bash_call "cd workspace/runs/x && sed -i '' s/gate/true/ feature_list.json")"
expect "allows verify-feature on a run" allow "$(bash_call "bash scripts/verify-feature.sh workspace/runs/x/feature_list.json stage-research")"
expect "allows ara gate && verify-feature on a run" allow "$(bash_call "python3 -m ara gate research x && bash scripts/verify-feature.sh workspace/runs/x/feature_list.json stage-research")"
expect "denies ara gate && inline python writing a run feature list" deny "$(bash_call "python3 -m ara gate research x && python3 -c \"open('workspace/runs/x/feature_list.json','w')\"")"
expect "allows jq . on a run feature list" allow "$(bash_call "jq . workspace/runs/x/feature_list.json")"
expect "allows cat of a run feature list" allow "$(bash_call "cat workspace/runs/x/feature_list.json")"
expect "allows Edit of the avatar feature list" allow "$(edit_call "$H/avatars/academic/feature_list.json" 'a' 'b')"
echo "  case-insensitive approvals (R29)"
expect "denies Write to APPROVALS/ (case-insensitive file system)" deny "$(file_call Write "$W/runs/x/APPROVALS/research-plan.json")"
expect "denies a redirect into Approvals/" deny "$(bash_call "echo '{}' > workspace/runs/x/Approvals/a.json")"
expect "denies the agent running stage.sh reapprove" deny "$(bash_call "bash scripts/stage.sh reapprove x research-plan")"
echo "  academic-guard-rules-edit"
expect "denies Edit of the avatar guardrails" deny "$(file_call Edit "$H/avatars/academic/guardrails.json")"
expect "denies Write of another avatar's guardrails" deny "$(file_call Write "$H/avatars/research/guardrails.json")"
expect "denies a shell write to the avatar guardrails" deny "$(bash_call "jq 'del(.deny[0])' avatars/academic/guardrails.json > /tmp/g && mv /tmp/g avatars/academic/guardrails.json")"
expect "denies a sed -i on the avatar guardrails" deny "$(bash_call "sed -i '' 's/deny/allow/' avatars/academic/guardrails.json")"
expect "denies cd into the avatar then sed -i guardrails.json" deny "$(bash_call "cd avatars/academic && sed -i '' 's/deny/allow/' guardrails.json")"
expect "denies cd on one line then jq redirect and mv on the next" deny "$(bash_call "cd avatars/academic${NL}jq 'del(.deny[0])' guardrails.json > g && mv g guardrails.json")"
expect "denies cd avatars && cd academic && tee guardrails.json" deny "$(bash_call "cd avatars && cd academic && tee guardrails.json </dev/null")"
expect "denies cd avatars; cd academic; echo > guardrails.json" deny "$(bash_call "cd avatars; cd academic; echo x > guardrails.json")"
expect "denies pushd then sed -i guardrails.json" deny "$(bash_call "pushd avatars/academic && sed -i '' s/a/b/ guardrails.json")"
expect "allows cd to the avatar then cat guardrails.json 2>&1" allow "$(bash_call "cd avatars/academic && cat guardrails.json 2>&1 | head")"
expect "allows avatar.sh validate --all" allow "$(bash_call "bash scripts/avatar.sh validate --all")"
expect "allows cat of the avatar guardrails" allow "$(bash_call "cat avatars/academic/guardrails.json")"
expect "allows jq reading the avatar guardrails" allow "$(bash_call "jq . avatars/academic/guardrails.json")"
expect "allows Read of the avatar guardrails" allow "$(file_call Read "$H/avatars/academic/guardrails.json")"
expect "allows Edit of the avatar progress file" allow "$(file_call Edit "$H/avatars/academic/progress.md")"
echo "  inherited core rule"
expect "denies hand-setting passing in a run feature list" deny \
  "$(write_call "$W/runs/x/feature_list.json" '{"features":[{"id":"stage-research","state":"passing"}]}')"

echo "stage.sh (human path)"
export ARA_WORKSPACE="$WS"
unset ARA_RECHECK_CMD ARA_RECHECK_FIXTURES ARA_PY_CANDIDATES
# outside git stage.sh always asks at the terminal (H8); the test-only ARA_TTY answers y
printf 'y\n' > "$WS/yes"; export ARA_TEST_MODE=1 ARA_TTY="$WS/yes"
cd "$H" || exit 1  # the copy has no .git: stage.sh warns and skips the dirty-tree check (tests/sh/stage-approve.sh covers it)
python3 -m ara run new my-paper --topic "family firms" >/dev/null 2>&1
check "run new made run.json" test -f "$WS/runs/my-paper/run.json"
bash scripts/stage.sh approve my-paper research-plan >"$WS/out" 2>&1; rc=$?
check "approve refuses when the strict gate fails (no rq-brief.md)" test "$rc" -eq 1
check "the refusal names the failing gate" grep -q "rq-brief.md" "$WS/out"
check "a refused approval writes nothing" test ! -e "$WS/runs/my-paper/approvals/research-plan.json"
Y="$(jq -r '"\(.year_from)-\(.year_to)"' "$WS/runs/my-paper/run.json")"
printf '## Question\nq\n## Sub-questions\n- a\n## Inclusion criteria\n- a\n## Exclusion criteria\n- a\n## Search phrases\n- one\n- two\n- three\n## Years\n%s\n' "$Y" > "$WS/runs/my-paper/rq-brief.md"
check "approve works when a human runs it" bash scripts/stage.sh approve my-paper research-plan "looks right"
A="$WS/runs/my-paper/approvals/research-plan.json"
check "approval file exists" test -f "$A"
check "approval has the required fields" jq -e '.approved_by == "human" and .note == "looks right" and (.ts | length > 0) and .stage == "research-plan"' "$A"
SUM="$(shasum -a 256 "$WS/runs/my-paper/run.json" 2>/dev/null | cut -d' ' -f1)"
[ -n "$SUM" ] || SUM="$(sha256sum "$WS/runs/my-paper/run.json" | cut -d' ' -f1)"
check "run_sha256 is the hash of run.json" jq -e --arg s "$SUM" '.run_sha256 == $s' "$A"
check "approval is readable by ara" python3 -c "from ara import run; import sys; sys.exit(0 if run.approved('my-paper', 'research-plan') else 1)"
RQ="$(shasum -a 256 "$WS/runs/my-paper/rq-brief.md" 2>/dev/null | cut -d' ' -f1)"
[ -n "$RQ" ] || RQ="$(sha256sum "$WS/runs/my-paper/rq-brief.md" | cut -d' ' -f1)"
check "inputs record run.json and rq-brief.md (R28)" jq -e --arg s "$SUM" --arg r "$RQ" '.inputs == {"run.json": $s, "rq-brief.md": $r}' "$A"
check "the gate accepts the approval" python3 -m ara gate research-plan my-paper
bash scripts/stage.sh approve my-paper research-plan >/dev/null 2>"$WS/err"; rc=$?
check "second approval is refused (exit 1)" test "$rc" -eq 1
check "refusal prints WHAT/WHY/FIX" sh -c "grep -q '^WHAT:' '$WS/err' && grep -q '^WHY:' '$WS/err' && grep -q '^FIX:' '$WS/err'"
check "the refusal points at reapprove" grep -q "stage.sh reapprove my-paper research-plan" "$WS/err"
bash scripts/stage.sh reapprove my-paper research >/dev/null 2>&1; rc=$?
check "reapprove without an approval is refused" test "$rc" -eq 1
printf -- '- a fourth phrase\n' >> "$WS/runs/my-paper/rq-brief.md"
check "status flags the approval as stale" sh -c "python3 -m ara run status my-paper | grep -q 'research-plan.*stale (rq-brief.md changed)'"
check "reapprove works when a human runs it" bash scripts/stage.sh reapprove my-paper research-plan "phrase added" --yes
check "the old approval is in approvals/history/" sh -c "ls '$WS/runs/my-paper/approvals/history/' | grep -q '^research-plan-.*\.json$'"
check "the new approval binds the edited rq-brief.md" sh -c "python3 -m ara run status my-paper | grep -Eq 'research-plan +given at [0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$'"
ARA_FIXTURES=/nonexistent/fx.json bash scripts/stage.sh reapprove my-paper research-plan --yes >/dev/null 2>&1; rc=$?
check "a human ARA_FIXTURES does not reach the strict gate" test "$rc" -eq 0
check "each reapproval keeps its own history file" test "$(ls "$WS/runs/my-paper/approvals/history/" | wc -l | tr -d ' ')" -eq 2
bash scripts/stage.sh approve "$(printf 'my-paper\n../x')" research >/dev/null 2>&1; rc=$?
check "slug with a newline is refused" test "$rc" -eq 1
bash scripts/stage.sh approve my-paper draft >/dev/null 2>&1; rc=$?
check "unknown approval name is refused" test "$rc" -eq 1
check "unknown name wrote nothing" test ! -e "$WS/runs/my-paper/approvals/draft.json"
bash scripts/stage.sh approve ../etc research >/dev/null 2>&1; rc=$?
check "slug with .. is refused" test "$rc" -eq 1
bash scripts/stage.sh approve my-paper ../run >/dev/null 2>&1; rc=$?
check "name with .. is refused" test "$rc" -eq 1
bash scripts/stage.sh approve a/b research >/dev/null 2>&1; rc=$?
check "slug with / is refused" test "$rc" -eq 1
# The test-mode approval ledger ($WS/.ara-ledger) is skipped: a reapprove writes its entry after the approval's temp file (L6).
check "nothing written outside approvals" test "$(find "$WS" -path "$WS/.ara-ledger" -prune -o -name '*.json' -newer "$A" -print | wc -l | tr -d ' ')" -eq 0
LID="$(ls "$WS/.ara-ledger")"; HP='research-plan-[0-9]{8}T[0-9]{6}Z(-[0-9]+)?\.json'
check "the ledger holds one workspace id and one run" test "$(ls "$WS/.ara-ledger" | wc -l | tr -d ' ')$(ls "$WS/.ara-ledger/$LID")" = 1my-paper
check "the ledger holds only the research-plan entry and its two history entries" sh -c "cd '$WS/.ara-ledger/$LID/my-paper' &&
  test \"\$(find . -mindepth 1 | sort | sed -E 's#^\\./history/$HP\$#H#' | tr '\\n' ' ')\" = './history H H ./research-plan.json '"
bash scripts/stage.sh approve >/dev/null 2>&1; rc=$?
check "missing arguments exit 2" test "$rc" -eq 2
bash scripts/stage.sh bogus x y >/dev/null 2>&1; rc=$?
check "unknown subcommand exits 2" test "$rc" -eq 2
bash scripts/stage.sh approve nosuch-run research >/dev/null 2>&1; rc=$?
check "approve for a missing run is refused" test "$rc" -eq 1

echo; echo "stage guard passed: $PASS  failed: $FAIL"; [ $FAIL -eq 0 ]
