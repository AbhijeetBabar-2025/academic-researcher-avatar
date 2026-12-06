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

H="$(mktemp -d "${TMPDIR:-/tmp}/academic-guard-test.XXXXXX")"; trap 'rm -rf "$H"' EXIT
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
