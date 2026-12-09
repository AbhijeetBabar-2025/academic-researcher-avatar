#!/bin/bash
# Project wiring tests for academic-researcher-avatar (zero tokens, no network).
# Checks that the harness and the blueprint session-notes setup are merged, not one overwriting the other.
set -u
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PASS=0; FAIL=0
ok()  { PASS=$((PASS + 1)); printf '  ok   %s\n' "$1"; }
bad() { FAIL=$((FAIL + 1)); printf '  FAIL %s\n' "$1"; }
check() { local n="$1"; shift; if "$@" >/dev/null 2>&1; then ok "$n"; else bad "$n"; fi; }
S="$ROOT/.claude/settings.json"
hook_cmd() { jq -e --arg e "$1" --arg c "$2" '[.hooks[$e][]?.hooks[]?.command] | any(contains($c))' "$S"; }

echo "project wiring"
check "CLAUDE.md imports AGENTS.md" grep -qx '@AGENTS.md' "$ROOT/CLAUDE.md"
check "CLAUDE.md imports the active avatar" grep -qx '@.harness/active/INSTRUCTIONS.md' "$ROOT/CLAUDE.md"
check "session notes load at start" hook_cmd SessionStart 'session-notes.mjs" start'
check "session notes saved at end" hook_cmd SessionEnd 'session-notes.mjs" end'
check "harness session start kept" hook_cmd SessionStart 'session-start.sh'
check "guard on every tool call" hook_cmd PreToolUse 'guard.sh'
check "audit log on success" hook_cmd PostToolUse 'audit-log.sh'
check "audit log on failure" hook_cmd PostToolUseFailure 'audit-log.sh'
check "Stop gate registered" hook_cmd Stop 'verify-gate.sh'
check "sandbox on" jq -e '.sandbox.enabled == true' "$S"
for r in 'Bash(git push:*)' 'Bash(git reset --hard:*)' 'Bash(git rebase:*)' 'Edit(~/Documents/work/research-assistant/**)' 'Write(~/Documents/work/research-assistant/**)'; do
  check "permission deny: $r" jq -e --arg r "$r" '.permissions.deny | index($r)' "$S"
done
check "workspace/ is gitignored" sh -c "cd '$ROOT' && git check-ignore -q workspace/x"
check "no workspace files tracked" test -z "$(cd "$ROOT" && git ls-files workspace)"
check "make test runs project tests" grep -q 'tests/project.sh' "$ROOT/Makefile"

echo "paper command (approvals and workspace wording)"
P="$ROOT/.claude/commands/paper.md"
check "paper.md never prints approvals as a ! command" sh -c "! grep -q '! bash scripts/stage.sh' '$P'"
check "paper.md says approvals run in the user's own terminal" grep -q 'in their own terminal' "$P"
check "every STOP row says own terminal" sh -c "test \"\$(grep -c '^| STOP' '$P')\" -ge 3 && ! grep '^| STOP' '$P' | grep -qv 'own terminal'"
check "STOP rows mark verify-feature before the approval" sh -c "! grep '^| STOP' '$P' | grep verify-feature | awk '{ if (index(\$0, \"stage.sh approve\") < index(\$0, \"verify-feature\")) bad=1 } END { exit !bad }'"
check "paper.md: approval lines carry ARA_WORKSPACE=<path> for another workspace" grep -q 'ARA_WORKSPACE=<that path>' "$P"
check "paper.md: the agent never sets ARA_WORKSPACE; the user exports it" grep -q 'the user exports ARA_WORKSPACE before starting the session' "$P"
check "paper.md: no exception that lets the agent set ARA_WORKSPACE" bash -c "! grep -q 'unless the user tells you to' '$P'"
check "paper.md description names the outline" sh -c "sed -n 2p '$P' | grep -q outline"
check "paper.md: Draft row keeps every number in a quote linked from its paragraph" sh -c "grep '^| 8 Draft' '$P' | grep -q 'NUMBER_IN_QUOTE'"
check "paper.md: Screen row records decisions with ara screen, never by editing screening.csv" sh -c "grep '^| 3 Screen' '$P' | grep -q 'ara screen <slug> decide' && grep '^| 3 Screen' '$P' | grep -q 'never edit screening.csv'"
check "paper.md: the agent never runs ara screen --override; the user runs it in their own terminal" sh -c "grep '^| 3 Screen' '$P' | grep -q 'You never use .--override.' && grep '^| 3 Screen' '$P' | grep -q 'own terminal'"
check "paper.md: after the user says they approved, the agent checks ara run status" grep -q 'When the user says they have approved, run `python3 -m ara run status <slug>`' "$P"
check "paper.md: the agent continues only when the approval shows given" grep -q 'continue only if that approval line reads `given at <ts>`' "$P"
check "paper.md: no approval means one plain line: nothing was written, look for WHAT: and answer y" sh -c "grep -q 'nothing was written' '$P' && grep -q 'WHAT:' '$P' && grep -q 'answer \`y\`' '$P'"
check "paper.md: every STOP row names given at and stale (the real ara run status wording)" sh -c "! grep '^| STOP' '$P' | grep -qv 'given at' && ! grep '^| STOP' '$P' | grep -qv 'stale'"
check "paper.md: an approval not in the approval ledger or that differs stops the run, with the FIX line shown" grep -q 'and no `not in the approval ledger` or `differs`; if either appears, stop and show the user the adopt or reapprove line from the FIX' "$P"
check "paper.md: every STOP row treats not in the approval ledger and differs as not approved" sh -c "! grep '^| STOP' '$P' | grep -qv 'not in the approval ledger' && ! grep '^| STOP' '$P' | grep -qv 'differs'"
check "every STOP row waits until ara run status shows the approval given" sh -c "! grep '^| STOP' '$P' | grep -qv 'ara run status <slug>'"
check "INSTRUCTIONS: the agent checks ara run status after the user says they approved" grep -q 'run `python3 -m ara run status <slug>`' "$ROOT/avatars/academic/INSTRUCTIONS.md"
check "paper.md stays at most 80 lines" test "$(wc -l < "$P")" -le 80
check "INSTRUCTIONS stage flow includes the plan stage" grep -q 'outline -> plan gate -> (user approves)' "$ROOT/avatars/academic/INSTRUCTIONS.md"

echo; echo "project: passed: $PASS  failed: $FAIL"
[ $FAIL -eq 0 ]
