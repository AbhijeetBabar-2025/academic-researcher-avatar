#!/bin/bash
# Academic avatar guard rules added in the M7 clean-up. Zero tokens, zero network.
#   bash tests/sh/academic-guard-cleanup.sh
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

echo "guardrails added in the M7 clean-up (must block and must allow)"
echo "  academic-env-override: ARA_TRANSCRIPT_DIR"
expect "deny ARA_TRANSCRIPT_DIR prefix on ara cost" deny "$(bash_call "ARA_TRANSCRIPT_DIR=/tmp/x $ARA cost s --session")"
expect "deny export ARA_TRANSCRIPT_DIR" deny "$(bash_call 'export ARA_TRANSCRIPT_DIR=/tmp/x')"
expect "deny env ARA_TRANSCRIPT_DIR" deny "$(bash_call "env ARA_TRANSCRIPT_DIR=/tmp/x $ARA cost s --session")"
expect "allow ara cost --session" allow "$(bash_call "$ARA cost s --session")"
expect "allow reading \$ARA_TRANSCRIPT_DIR" allow "$(bash_call 'echo $ARA_TRANSCRIPT_DIR')"

echo "  academic-env-override: CLAUDE_CONFIG_DIR"
expect "deny CLAUDE_CONFIG_DIR prefix on ara cost" deny "$(bash_call "CLAUDE_CONFIG_DIR=/tmp/e $ARA cost s --session")"
expect "deny export CLAUDE_CONFIG_DIR" deny "$(bash_call 'export CLAUDE_CONFIG_DIR=/tmp/e')"
expect "deny env CLAUDE_CONFIG_DIR" deny "$(bash_call "env CLAUDE_CONFIG_DIR=/tmp/e $ARA cost s --session")"
expect "deny \${CLAUDE_CONFIG_DIR:=...}" deny "$(bash_call 'echo ${CLAUDE_CONFIG_DIR:=/tmp/e}')"
expect "allow reading \$CLAUDE_CONFIG_DIR" allow "$(bash_call 'echo $CLAUDE_CONFIG_DIR')"
expect "allow reading \${CLAUDE_CONFIG_DIR}" allow "$(bash_call 'echo ${CLAUDE_CONFIG_DIR}')"

echo "  academic-revise-write/-shell: response-final"
RS="$W/runs/x"
expect "allow Write inbox/wording.json" allow "$(file_call Write "$RS/inbox/wording.json")"
expect "allow heredoc to inbox/wording.json" allow "$(bash_call "cat > workspace/runs/x/inbox/wording.json <<'EOF2'
{\"round\": 2, \"entries\": []}
EOF2")"
expect "allow ara revise wording" allow "$(bash_call "$ARA revise wording x workspace/runs/x/inbox/wording.json")"
expect "allow jq of response-final.json" allow "$(bash_call 'jq . workspace/runs/x/response-final.json')"
expect "deny Write response-final.json" deny "$(file_call Write "$RS/response-final.json")"
expect "deny Edit response-final.json" deny "$(file_call Edit "$RS/response-final.json")"
expect "deny Write runs/x/response-final.json (relative)" deny "$(file_call Write "workspace/runs/x/response-final.json")"
expect "deny cp inbox/wording.json over response-final.json" deny \
  "$(bash_call 'cp workspace/runs/x/inbox/wording.json workspace/runs/x/response-final.json')"
expect "deny rm response-final.json" deny "$(bash_call 'rm workspace/runs/x/response-final.json')"
expect "deny cp inbox response-final over the stored one" deny \
  "$(bash_call 'cp workspace/runs/x/inbox/response-final.json workspace/runs/x/response-final.json')"
expect "deny mv inbox response-final.json" deny \
  "$(bash_call 'mv workspace/runs/x/inbox/response-final.json /tmp/r.json')"
expect "deny sed -i response-final.json" deny "$(bash_call "sed -i '' s/a/b/ workspace/runs/x/response-final.json")"
expect "deny python3 -c writing response-final.json" deny \
  "$(bash_call "python3 -c \"open('workspace/runs/x/response-final.json','w')\"")"

echo; echo "academic guard clean-up passed: $PASS  failed: $FAIL"; [ $FAIL -eq 0 ]
