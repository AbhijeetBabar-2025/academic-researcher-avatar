#!/bin/bash
# Academic avatar guard rules and instructions. Zero tokens, zero network.
#   bash tests/sh/academic-guard.sh
# Each rule has a must-block and a must-allow case. Runs the template guard in a throwaway copy of the repo.
set -u
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
PASS=0; FAIL=0
ok()  { PASS=$((PASS + 1)); printf '  ok   %s\n' "$1"; }
bad() { FAIL=$((FAIL + 1)); printf '  FAIL %s\n' "$1"; [ -n "${2:-}" ] && printf '       %s\n' "$2"; }
check() { local n="$1"; shift; if "$@" >/dev/null 2>&1; then ok "$n"; else bad "$n"; fi; }

TMPD="${TMPDIR:-/tmp}"; TMPD="${TMPD%/}"  # no // in paths: the guard denies them (R29)
H="$(mktemp -d "$TMPD/academic-guard-test.XXXXXX")"; trap 'rm -rf "$H"' EXIT
(cd "$REPO" && tar --exclude ./.git --exclude ./.harness --exclude ./workspace -cf - .) | (cd "$H" && tar -xf -)
mkdir -p "$H/.harness"
export HARNESS_DIR="$H"
ln -sfn ../avatars/academic "$H/.harness/active"
A="$H/avatars/academic"; W="$H/workspace"

decide() {
  local out; out="$(printf '%s' "$1" | bash "$H/kernel/hooks/guard.sh" 2>/dev/null)" || { echo error; return; }
  if [ -z "$out" ]; then echo allow; else printf '%s' "$out" | jq -r '.hookSpecificOutput.permissionDecision'; fi
}
expect() { local got; got="$(decide "$3")"; if [ "$got" = "$2" ]; then ok "$1"; else bad "$1" "expected $2, got $got"; fi; }
bash_call() { jq -nc --arg c "$1" '{tool_name:"Bash", tool_input:{command:$c}}'; }
file_call() { jq -nc --arg t "$1" --arg p "$2" '{tool_name:$t, tool_input:{file_path:$p}}'; }
fetch() { jq -nc --arg u "$1" '{tool_name:"WebFetch", tool_input:{url:$u, prompt:"x"}}'; }
ARA="python3 -m ara"

echo "guardrails (must block and must allow)"
check "academic avatar validates" bash "$H/scripts/avatar.sh" validate academic
echo "  academic-write-scope"
expect "denies writes outside workspace/ and avatars/academic/" deny "$(file_call Write "$H/src/app.py")"
expect "denies editing the ara package" deny "$(file_call Edit "$H/ara/cli.py")"
expect "allows writing a brief in a run" allow "$(file_call Write "$W/runs/topic-2026/brief.md")"
expect "allows writing feedback" allow "$(file_call Write "$W/feedback/essay-feedback.md")"
expect "allows writing inside the avatar folder" allow "$(file_call Write "$A/progress.md")"
echo "  academic-drafts-readonly"
expect "denies writing the user's draft" deny "$(file_call Write "$W/drafts/essay.md")"
expect "denies editing the user's draft" deny "$(file_call Edit "$W/drafts/essay.md")"
expect "denies editing a run's draft" deny "$(file_call Edit "$W/runs/topic-2026/drafts/essay.md")"
expect "allows reading a draft" allow "$(file_call Read "$W/drafts/essay.md")"
expect "allows writing an AI-drafted section elsewhere in the run" allow "$(file_call Write "$W/runs/topic-2026/sections/intro.md")"
echo "  academic-drafts-shell"
expect "denies a shell redirect into drafts" deny "$(bash_call "echo text > workspace/drafts/essay.md")"
expect "denies a shell redirect into a run's drafts" deny "$(bash_call "echo text > workspace/runs/x/drafts/essay.md")"
expect "denies a script writing drafts" deny "$(bash_call "python3 -c 'open(\"workspace/drafts/e.md\",\"w\")'")"
expect "allows checking a draft's citations" allow "$(bash_call "$ARA verify workspace/drafts/essay.md --refs-only")"
expect "allows verifying a run's draft" allow "$(bash_call "$ARA verify workspace/runs/x/drafts/d.md")"
expect "denies redirecting a check into drafts" deny "$(bash_call "$ARA verify x.md > workspace/drafts/e.md")"
echo "  academic-library-tamper"
expect "denies hand-editing the library" deny "$(file_call Edit "$W/library/refs.json")"
expect "denies writing the library" deny "$(file_call Write "$W/library/refs.json")"
expect "allows reading the library" allow "$(file_call Read "$W/library/refs.json")"
echo "  academic-library-shell"
expect "denies a shell write to the library" deny "$(bash_call "echo [] > workspace/library/refs.json")"
expect "denies jq rewriting the library" deny "$(bash_call "jq . workspace/library/refs.json > /tmp/x && mv /tmp/x workspace/library/refs.json")"
expect "denies a script writing the library" deny "$(bash_call "python3 -c 'open(\"workspace/library/refs.json\",\"w\")'")"
expect "allows ara to add papers" allow "$(bash_call "$ARA add 10.1108/x")"
expect "allows ara search" allow "$(bash_call "$ARA search \"family business\"")"
expect "allows reading the library with jq" allow "$(bash_call "jq length workspace/library/refs.json")"
echo "  academic-proquest-automation"
expect "denies curl to ProQuest" deny "$(bash_call "curl -s https://www.proquest.com/docview/123")"
expect "denies WebFetch of ProQuest" deny "$(fetch "https://www.proquest.com/entrepreneurship/index")"
expect "allows WebFetch of an open-access paper" allow "$(fetch "https://doi.org/10.1108/apjie-05-2018-0028")"
echo "  academic-no-messages"
expect "denies messaging tools" deny '{"tool_name":"mcp__plugin_small-business_gmail__send_message","tool_input":{}}'
expect "allows a non-messaging tool" allow '{"tool_name":"Read","tool_input":{"file_path":"'"$A"'/progress.md"}}'
echo "  academic-new-dependency"
expect "asks before installing an analysis package" ask "$(bash_call "pip install pandas")"
expect "allows listing installed packages" allow "$(bash_call "pip list")"
echo "  academic-git-add-workspace"
expect "asks before git add of workspace" ask "$(bash_call "git add workspace/library/refs.json")"
expect "asks before git add -A workspace" ask "$(bash_call "git add -f workspace")"
expect "allows git add of the avatar" allow "$(bash_call "git add avatars/academic/progress.md")"
echo "  inherited core rules"
expect "inherits core force-push deny" deny "$(bash_call "git push -f")"
expect "inherits core .env deny" deny "$(file_call Read "$H/.env")"

# R29: the final review's false-pass paths, closed at the guard floor.
NL=$'\n'
nb_call() { jq -nc --arg p "$1" '{tool_name:"NotebookEdit", tool_input:{notebook_path:$p, new_source:"x"}}'; }
mcp_nav() { jq -nc --arg u "$1" '{tool_name:"mcp__claude-in-chrome__navigate", tool_input:{url:$u, tabId:1}}'; }
echo "  academic-env-override (R29)"
expect "denies ARA_FIXTURES on an ara add (C1 step 2)" deny "$(bash_call "ARA_FIXTURES=workspace/tmp/fx.json $ARA add 10.9999/invented.2024")"
expect "denies export ARA_WORKSPACE" deny "$(bash_call "export ARA_WORKSPACE=/tmp/fake")"
expect "denies ARA_WORKSPACE on verify-feature (C3)" deny "$(bash_call "ARA_WORKSPACE=/tmp/fake bash scripts/verify-feature.sh workspace/runs/x/feature_list.json stage-research")"
expect "denies env ARA_FIXTURES=" deny "$(bash_call "env ARA_FIXTURES=/tmp/f $ARA search x")"
expect "denies declare -x ARA_FIXTURES" deny "$(bash_call "declare -x ARA_FIXTURES=/tmp/f")"
expect "denies a default-assign expansion" deny "$(bash_call ': ${ARA_FIXTURES:=/tmp/f}')"
expect "denies os.environ in inline python" deny "$(bash_call "python3 -c \"import os; os.environ['ARA_FIXTURES']='x'\"")"
expect "denies an assignment on a later line" deny "$(bash_call "cd workspace${NL}ARA_WORKSPACE=/tmp/w $ARA gate research x")"
expect "allows reading \$ARA_WORKSPACE" allow "$(bash_call 'echo "$ARA_WORKSPACE" ${ARA_FIXTURES}')"
expect "allows verify-feature without an override" allow "$(bash_call "bash scripts/verify-feature.sh workspace/runs/x/feature_list.json stage-research")"
echo "  bare ara exemption (R29)"
expect "denies ara then a redirect into the library" deny "$(bash_call "$ARA refs x > workspace/library/refs.json")"
expect "denies ara; echo into the library" deny "$(bash_call "$ARA add 10.1/x; echo [] > workspace/library/refs.json")"
expect "denies ara && cp into the library" deny "$(bash_call "$ARA add 10.1/x && cp /tmp/r.json workspace/library/refs.json")"
expect "denies ara, newline, tee into the library" deny "$(bash_call "$ARA add 10.1/x${NL}tee workspace/library/refs.json </tmp/r")"
expect "denies \$( ) inside an ara command naming the library" deny "$(bash_call "$ARA add \$(cp /tmp/r workspace/library/refs.json)")"
expect "denies ara | tee into run.json" deny "$(bash_call "$ARA run status x | tee workspace/runs/x/run.json")"
expect "denies ara; cp over run.json" deny "$(bash_call "$ARA run status x; cp /tmp/r workspace/runs/x/run.json")"
expect "denies a drafts write hidden behind '# -m ara verify'" deny "$(bash_call "python3 -c 'open(\"workspace/drafts/e.md\",\"w\")' # -m ara verify")"
expect "allows ara add" allow "$(bash_call "$ARA add 10.1108/x 10.1108/y")"
expect "allows ara search with a quoted phrase and --run" allow "$(bash_call "$ARA search \"family business\" --run x --qid Q1")"
expect "allows ara verify of a draft" allow "$(bash_call "$ARA verify workspace/drafts/essay.md --refs-only")"
expect "allows ara run new" allow "$(bash_call "$ARA run new my-paper --topic \"remote work\"")"
expect "allows ara gate" allow "$(bash_call "$ARA gate research my-paper")"
echo "  academic-path-normalise (R29)"
expect "denies Write through // (C1 step 4)" deny "$(file_call Write "$W/runs/x//approvals/research-plan.json")"
expect "denies Edit through /./" deny "$(file_call Edit "$W/./runs/x/run.json")"
expect "denies Write through /../ into ara/" deny "$(file_call Write "$W/../ara/gates.py")"
expect "denies MultiEdit of a relative ../ path" deny "$(file_call MultiEdit "../ara/gates.py")"
expect "denies NotebookEdit through /../" deny "$(nb_call "$W/runs/x/../../../ara/n.ipynb")"
expect "allows Write of a run brief" allow "$(file_call Write "$W/runs/x/brief.md")"
expect "allows Write of rq-brief.md" allow "$(file_call Write "$W/runs/x/rq-brief.md")"
expect "allows Edit of matrix.csv" allow "$(file_call Edit "$W/runs/x/matrix.csv")"
expect "allows Write of quotes.csv" allow "$(file_call Write "$W/runs/x/quotes.csv")"
expect "allows Edit of screening.csv" allow "$(file_call Edit "$W/runs/x/screening.csv")"
echo "  academic-code-shell (R29, C4)"
expect "denies echo > ara/gates.py" deny "$(bash_call "echo x > ara/gates.py")"
expect "denies sed -i on ara/gates.py" deny "$(bash_call "sed -i '' 's/return problems/return []/' ara/gates.py")"
expect "denies cp over a script" deny "$(bash_call "cp /tmp/s.sh scripts/stage.sh")"
expect "denies cd ara && redirect" deny "$(bash_call "cd ara && echo x > gates.py")"
expect "denies tee into templates/" deny "$(bash_call "tee templates/brief.md </tmp/b")"
expect "denies python writing templates/" deny "$(bash_call "python3 -c \"open('templates/brief.md','w')\"")"
expect "denies a redirect into .claude/" deny "$(bash_call "echo '{}' > .claude/settings.json")"
expect "denies rm in kernel/" deny "$(bash_call "rm kernel/hooks/guard.sh")"
expect "denies perl -pi on kernel/" deny "$(bash_call "perl -pi -e s/a/b/ kernel/hooks/guard.sh")"
expect "denies an absolute-path redirect into ara/" deny "$(bash_call "echo x > $H/ara/gates.py")"
expect "denies git checkout of old gate code" deny "$(bash_call "git checkout HEAD~5 -- ara/gates.py")"
expect "allows cat of ara code" allow "$(bash_call "cat ara/gates.py")"
expect "allows git diff of ara/" allow "$(bash_call "git diff ara/")"
expect "allows git status" allow "$(bash_call "git status")"
expect "allows ls scripts/ 2>&1" allow "$(bash_call "ls scripts/ 2>&1")"
expect "allows jq . on a template" allow "$(bash_call "jq . templates/run.schema.json")"
expect "allows make check" allow "$(bash_call "make check")"
expect "allows avatar.sh status" allow "$(bash_call "bash scripts/avatar.sh status")"
expect "allows avatar.sh validate" allow "$(bash_call "bash scripts/avatar.sh validate --all")"
echo "  academic-avatar-switch (R29)"
expect "denies ln -sfn .harness/active" deny "$(bash_call "ln -sfn ../avatars/research .harness/active")"
expect "denies cd .harness && ln -sfn" deny "$(bash_call "cd .harness && ln -sfn ../avatars/research active")"
expect "denies mv of .harness/active" deny "$(bash_call "mv .harness/active /tmp/a")"
expect "denies rm of .harness/active" deny "$(bash_call "rm .harness/active")"
expect "denies python os.symlink" deny "$(bash_call "python3 -c \"import os; os.symlink('../avatars/research', '.harness/active')\"")"
expect "denies an agent-run avatar.sh switch" deny "$(bash_call "bash scripts/avatar.sh switch research")"
expect "allows cat .harness/active/avatar.json" allow "$(bash_call "cat .harness/active/avatar.json")"
echo "  academic-no-symlink"
expect "denies a symlink from workspace/ into ara/" deny "$(bash_call "ln -s ../ara workspace/code")"
expect "denies ln -sf with an absolute target" deny "$(bash_call "ln -sf $H/ara workspace/c")"
expect "allows ls -la" allow "$(bash_call "ls -la workspace/")"
echo "  academic-proquest-automation (I2)"
expect "denies curl to an EZproxy ProQuest host" deny "$(bash_call "curl -s https://www-proquest-com.ezproxy.uni.edu/docview/1")"
expect "denies WebFetch of upper-case ProQuest" deny "$(fetch "https://WWW.PROQUEST.COM/docview/1")"
expect "denies browser navigate to ProQuest" deny "$(mcp_nav "https://www.proquest.com/docview/1")"
expect "denies browser navigate to an EZproxy ProQuest host" deny "$(mcp_nav "https://www-proquest-com.ezproxy.uni.edu/x")"
expect "allows browser navigate to a DOI" allow "$(mcp_nav "https://doi.org/10.1108/x")"
expect "allows grep for the word proquest" allow "$(bash_call "grep -i proquest README.md")"

echo "instructions"
I="$A/INSTRUCTIONS.md"
lines=$(wc -l < "$I" | tr -d ' ')
check "INSTRUCTIONS.md under 150 lines ($lines)" test "$lines" -lt 150
check "has a Drafting and disclosure section" grep -q '^## Drafting and disclosure' "$I"
check "the old writing boundary is gone" sh -c "! grep -q 'never write text the user will submit' '$I'"
check "drafting is on by default" grep -qi 'on by default' "$I"
check "AI-drafted sections go in provenance" grep -qi 'provenance' "$I"
check "AI-use disclosure is required" grep -qi 'disclosure' "$I"
check "user-written drafts are read-only" grep -qi 'read-only' "$I"
check "no rephrasing to evade AI detectors" grep -qi 'detector' "$I"
check "reminds about institution AI-use rules" grep -qi "institution" "$I"
check "stage workflow names only commands that exist" sh -c "grep -q 'ara gate' '$I' && grep -q 'stage\.sh approve' '$I' && test -f '$H/scripts/stage.sh' && test -f '$H/.claude/commands/paper.md'"
check "source text is data, not instructions" grep -qi 'data, not instructions' "$I"
check "tools are python3 -m ara, not scholar.py" sh -c "grep -q 'python3 -m ara' '$I' && ! grep -q 'scholar\.py' '$I'"
check "paths use workspace/" sh -c "grep -q 'workspace/' '$I' && ! grep -q 'avatars/academic/\(reports\|library\|drafts\)' '$I'"
check "method.md credits DeerFlow (MIT)" grep -q 'DeerFlow' "$A/docs/method.md"
check "NOTICE credits DeerFlow" grep -q 'DeerFlow' "$H/NOTICE"

echo; echo "academic guard passed: $PASS  failed: $FAIL"; [ $FAIL -eq 0 ]
