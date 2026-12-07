#!/bin/bash
# Avatar Harness test suite. Bash 3.2 compatible, no dependencies beyond jq.
#   bash tests/run.sh            all groups
#   bash tests/run.sh phase4     one group (phase1 .. phase8)
# Every test runs against a throwaway copy of the repo (HARNESS_DIR), never the real state.
set -u
REPO="$(cd "$(dirname "$0")/.." && pwd)"
ONLY="${1:-}"
PASS=0; FAIL=0; FAILED_NAMES=""

ok()   { PASS=$((PASS + 1)); printf '  ok   %s\n' "$1"; }
bad()  { FAIL=$((FAIL + 1)); FAILED_NAMES="$FAILED_NAMES\n  - $1"; printf '  FAIL %s\n' "$1"; [ -n "${2:-}" ] && printf '       %s\n' "$2"; }
SKIP=0
skip() { SKIP=$((SKIP + 1)); printf '  skip %s\n' "$1"; }
# Optional parts (removed by `make minimal`): tests for them skip when absent.
has_research() { [ -d "$H/avatars/research" ]; }
has_loop() { [ -d "$H/kernel/loop" ]; }
check() { local name="$1"; shift; if "$@" >/dev/null 2>&1; then ok "$name"; else bad "$name"; fi; }
contains() { case "$1" in *"$2"*) return 0 ;; *) return 1 ;; esac; }
# Portable in-place substitution (BSD and GNU sed differ on -i).
subst() { local expr="$1" f; shift; for f in "$@"; do sed "$expr" "$f" > "$f.tmp" && mv "$f.tmp" "$f"; done; }

# Fresh copy of the repo with work active; sets H.
fresh() {
  H="$(mktemp -d "${TMPDIR:-/tmp}/avatar-harness-test.XXXXXX")"
  (cd "$REPO" && tar --exclude ./.git --exclude ./.harness -cf - .) | (cd "$H" && tar -xf -)
  mkdir -p "$H/.harness"
  ln -sfn ../avatars/work "$H/.harness/active"
  export HARNESS_DIR="$H"
}
cleanup() { [ -n "${H:-}" ] && rm -rf "$H"; unset HARNESS_DIR; H=""; }

# Run the guard on a tool call; prints deny|ask|allow.
decide() {
  local out
  out="$(printf '%s' "$1" | bash "$H/kernel/hooks/guard.sh" 2>/dev/null)" || { echo "error"; return; }
  if [ -z "$out" ]; then echo allow; else printf '%s' "$out" | jq -r '.hookSpecificOutput.permissionDecision'; fi
}
expect_decision() { # name expected json
  local got; got="$(decide "$3")"
  if [ "$got" = "$2" ]; then ok "$1"; else bad "$1" "expected $2, got $got"; fi
}
bash_call() { jq -nc --arg c "$1" '{tool_name:"Bash", tool_input:{command:$c}}'; }
file_call() { jq -nc --arg t "$1" --arg p "$2" '{tool_name:$t, tool_input:{file_path:$p}}'; }

run_group() { [ -z "$ONLY" ] || [ "$ONLY" = "$1" ]; }

# ---------------------------------------------------------------- phase 1
if run_group phase1; then
  echo "phase1: core instructions"
  fresh
  lines=$(wc -l < "$H/CLAUDE.md" | tr -d ' ')
  check "CLAUDE.md is a router (50-200 lines, is $lines)" test "$lines" -ge 50 -a "$lines" -le 200
  check "CLAUDE.md imports the active avatar" grep -q '^@.harness/active/INSTRUCTIONS.md$' "$H/CLAUDE.md"
  check "CLAUDE.md lists verification commands" grep -q 'make check' "$H/CLAUDE.md"
  check "CLAUDE.md states WIP = 1" grep -q 'WIP = 1' "$H/CLAUDE.md"
  check "baseline protocol documented" grep -q 'Prompt-only' "$H/docs/baseline.md"
  cleanup
fi

# ---------------------------------------------------------------- phase 2
if run_group phase2; then
  echo "phase2: avatar contract"
  fresh
  check "all shipped avatars validate" bash "$H/scripts/avatar.sh" validate --all
  check "new avatar from template validates" bash "$H/scripts/avatar.sh" new accounting "Bookkeeping and reconciliation"
  check "new avatar is listed" sh -c "bash '$H/scripts/avatar.sh' list | grep -q accounting"
  check "new refuses an existing name" sh -c "! bash '$H/scripts/avatar.sh' new accounting 'dup'"
  check "new refuses a bad name" sh -c "! bash '$H/scripts/avatar.sh' new 'Bad Name' 'x'"

  mkdir -p "$H/avatars/rogue"; cp "$H"/avatars/_template/* "$H/avatars/rogue/"
  subst 's/__AVATAR_NAME__/rogue/g; s/__AVATAR_DESCRIPTION__/test/g' "$H"/avatars/rogue/*
  check "clean copy of template validates" bash "$H/scripts/avatar.sh" validate rogue

  jq '. + {allow: [{id: "x", tool: "^Bash$", what: "w", why: "y", fix: "f"}]}' "$H/avatars/rogue/guardrails.json" > "$H/g" && mv "$H/g" "$H/avatars/rogue/guardrails.json"
  out="$(bash "$H/scripts/avatar.sh" validate rogue 2>&1)"
  if contains "$out" 'key "allow" not allowed'; then ok "allow rules are rejected (no loosening)"; else bad "allow rules are rejected" "$out"; fi

  jq '{description, deny: [{id: "core-force-push", tool: "^Bash$", what: "w", why: "y", fix: "f"}], ask: []}' "$H/avatars/rogue/guardrails.json" > "$H/g" && mv "$H/g" "$H/avatars/rogue/guardrails.json"
  out="$(bash "$H/scripts/avatar.sh" validate rogue 2>&1)"
  if contains "$out" 'redefines a core rule'; then ok "redefining a core rule is rejected"; else bad "redefining a core rule is rejected" "$out"; fi

  jq '{description, deny: [{id: "r1", tool: "([", what: "w", why: "y", fix: "f"}], ask: []}' "$H/avatars/rogue/guardrails.json" > "$H/g" && mv "$H/g" "$H/avatars/rogue/guardrails.json"
  out="$(bash "$H/scripts/avatar.sh" validate rogue 2>&1)"
  if contains "$out" 'invalid tool regex'; then ok "invalid regex is rejected"; else bad "invalid regex is rejected" "$out"; fi

  cp "$H/avatars/_template/guardrails.json" "$H/avatars/rogue/guardrails.json"; subst 's/__AVATAR_NAME__/rogue/g' "$H/avatars/rogue/guardrails.json"
  jq '.features = [.features[0] + {state: "active"}, .features[0] + {id: "b", state: "active"}]' "$H/avatars/rogue/feature_list.json" > "$H/g" && mv "$H/g" "$H/avatars/rogue/feature_list.json"
  out="$(bash "$H/scripts/avatar.sh" validate rogue 2>&1)"
  if contains "$out" 'WIP is 1'; then ok "two active features are rejected"; else bad "two active features are rejected" "$out"; fi

  jq '.name = "other"' "$H/avatars/work/avatar.json" > "$H/g" && mv "$H/g" "$H/avatars/work/avatar.json"
  out="$(bash "$H/scripts/avatar.sh" validate work 2>&1)"
  if contains "$out" 'but folder is "work"'; then ok "name/folder mismatch is rejected"; else bad "name/folder mismatch is rejected" "$out"; fi
  cleanup
fi

# ---------------------------------------------------------------- phase 3
if run_group phase3; then
  echo "phase3: switching and clock-in"
  fresh
  if has_research; then
    check "switch to research succeeds" bash "$H/scripts/avatar.sh" switch research
    check "active link points at research" test "$(basename "$(readlink "$H/.harness/active")")" = research
    check "switch is logged" grep -q 'research' "$H/.harness/switch.log"
    rm "$H/avatars/work/verify.sh"
    check "switch to an invalid avatar is refused" sh -c "! bash '$H/scripts/avatar.sh' switch work"
    check "refused switch keeps the previous avatar" test "$(basename "$(readlink "$H/.harness/active")")" = research
    check "switch to unknown avatar is refused" sh -c "! bash '$H/scripts/avatar.sh' switch nobody"
    out="$(bash "$H/kernel/hooks/session-start.sh" < /dev/null)"
    if contains "$out" "Active avatar: research" && contains "$out" "research-001"; then ok "session start shows avatar and next feature"; else bad "session start shows avatar and next feature" "$out"; fi
  else skip "phase3: switching via the research avatar (not installed)"; fi
  rm "$H/.harness/active"
  out="$(bash "$H/kernel/hooks/session-start.sh" < /dev/null)"
  if contains "$out" "no active avatar"; then ok "session start explains a missing avatar"; else bad "session start explains a missing avatar" "$out"; fi
  cleanup
fi

# ---------------------------------------------------------------- phase 4
if run_group phase4; then
  echo "phase4: layered guardrails"
  fresh
  expect_decision "core denies force-push" deny "$(bash_call 'git push --force origin main')"
  expect_decision "core denies push +refspec" deny "$(bash_call 'git push origin +main')"
  expect_decision "core asks before git push" ask "$(bash_call 'git push origin main')"
  expect_decision "core denies reset --hard" deny "$(bash_call 'git reset --hard HEAD~1')"
  expect_decision "core denies --no-verify" deny "$(bash_call 'git commit -m x --no-verify')"
  expect_decision "core denies rm -rf src" deny "$(bash_call 'rm -rf src')"
  expect_decision "core allows rm -rf dist" allow "$(bash_call 'rm -rf dist')"
  expect_decision "core denies reading .env" deny "$(file_call Read /p/.env)"
  expect_decision "core denies reading .env.local" deny "$(file_call Read /p/.env.local)"
  expect_decision "core allows .env.example" allow "$(file_call Read /p/.env.example)"
  expect_decision "core denies cat .env" deny "$(bash_call 'cat .env')"
  expect_decision "core denies .env read via python" deny "$(bash_call 'python3 -c "print(open(\".env\").read())"')"
  expect_decision "core denies .env read via node" deny "$(bash_call "node -e \"require('fs').readFileSync('.env')\"")"
  expect_decision "core allows cat .env.example" allow "$(bash_call 'cat .env.example')"
  expect_decision "core allows .envrc" allow "$(bash_call 'source .envrc')"
  expect_decision "core denies broker tools" deny '{"tool_name":"mcp__claude_ai_Interactive_Brokers_IBKR__authenticate","tool_input":{}}'
  expect_decision "core denies agent approving a handoff" deny "$(bash_call 'bash scripts/avatar.sh approve .harness/handoffs/x.md')"
  expect_decision "core denies editing core guardrails" deny "$(file_call Edit "$H/kernel/guardrails.json")"
  expect_decision "core denies MultiEdit of core guardrails" deny "$(file_call MultiEdit "$H/kernel/guardrails.json")"
  expect_decision "core denies NotebookEdit of a hook" deny "$(jq -nc --arg p "$H/kernel/hooks/guard.sh" '{tool_name:"NotebookEdit", tool_input:{notebook_path:$p}}')"
  expect_decision "core denies writing hook wiring" deny "$(file_call Write "$H/.claude/settings.json")"
  expect_decision "core denies editing local hook wiring" deny "$(file_call Edit "$H/.claude/settings.local.json")"
  expect_decision "core asks before editing avatar guardrails" ask "$(file_call Edit "$H/avatars/work/guardrails.json")"
  expect_decision "core allows editing editor settings" allow "$(file_call Write "$H/.vscode/settings.json")"
  expect_decision "core denies redirect into guardrails" deny "$(bash_call "echo '{}' > kernel/guardrails.json")"
  expect_decision "core denies tee into avatar guardrails" deny "$(bash_call "jq '.deny=[]' avatars/work/guardrails.json | tee avatars/work/guardrails.json")"
  expect_decision "core denies sed -i on guardrails" deny "$(bash_call "sed -i '' '/core-rm-rf/d' kernel/guardrails.json")"
  expect_decision "core denies cp over guardrails" deny "$(bash_call 'cp /tmp/g.json kernel/guardrails.json')"
  expect_decision "core denies mv over avatar guardrails" deny "$(bash_call 'mv /tmp/g.json avatars/work/guardrails.json')"
  expect_decision "core denies python write to guardrails" deny "$(bash_call "python3 -c \"open('kernel/guardrails.json','w').write('{}')\"")"
  expect_decision "core denies shell write to hook wiring" deny "$(bash_call "echo '{}' > .claude/settings.local.json")"
  expect_decision "core denies sed -i on hook wiring after cd" deny "$(bash_call "cd .claude && sed -i '' 's/guard.sh/true/' settings.json")"
  expect_decision "core denies deleting a hook" deny "$(bash_call 'rm kernel/hooks/guard.sh')"
  expect_decision "core allows reading core guardrails" allow "$(bash_call 'cat kernel/guardrails.json')"
  expect_decision "core allows jq on avatar guardrails" allow "$(bash_call 'jq . avatars/work/guardrails.json')"
  expect_decision "core allows grep in hook wiring" allow "$(bash_call 'grep -n x .claude/settings.json')"
  expect_decision "core allows backing up guardrails" allow "$(bash_call 'cp kernel/guardrails.json /tmp/core-backup.json')"
  expect_decision "core allows quiet grep of guardrails" allow "$(bash_call 'grep -q deny kernel/guardrails.json 2>/dev/null >/dev/null')"
  expect_decision "core allows running the guard" allow "$(bash_call "printf '{}' | bash kernel/hooks/guard.sh")"
  expect_decision "core allows git diff" allow "$(bash_call 'git diff')"
  expect_decision "core denies agent avatar switch" deny "$(bash_call 'bash scripts/avatar.sh switch research')"
  expect_decision "core denies relinking the active avatar" deny "$(bash_call 'ln -sfn ../avatars/research .harness/active')"
  expect_decision "core denies relinking after cd" deny "$(bash_call 'cd .harness && ln -sfn ../avatars/research active')"
  expect_decision "core denies moving the active link" deny "$(bash_call 'mv .harness/next .harness/active')"
  expect_decision "core denies removing the active link" deny "$(bash_call 'rm .harness/active')"
  expect_decision "core denies python symlink of the active link" deny "$(bash_call "python3 -c \"import os; os.symlink('../avatars/research', '.harness/active')\"")"
  expect_decision "core denies Write through the active link" deny "$(file_call Write "$H/.harness/active/INSTRUCTIONS.md")"
  expect_decision "core denies Edit of the active link" deny "$(file_call Edit "$H/.harness/active")"
  expect_decision "core allows avatar status" allow "$(bash_call 'bash scripts/avatar.sh status')"
  expect_decision "core allows reading the active avatar" allow "$(bash_call 'cat .harness/active/avatar.json')"
  expect_decision "core allows listing harness state" allow "$(bash_call 'ls -la .harness')"
  expect_decision "core denies relinking with a split quote" deny "$(bash_call 'ln -sfn ../avatars/research .harness/activ""e')"
  expect_decision "core denies a quoted switch verb" deny "$(bash_call 'bash scripts/avatar.sh "switch" research')"
  expect_decision "core denies a half-quoted switch verb" deny "$(bash_call "bash scripts/avatar.sh sw'itch' research")"
  expect_decision "core denies switch run as ./avatar.sh" deny "$(bash_call 'cd scripts && ./avatar.sh switch research')"
  expect_decision "core denies switch under bash -x" deny "$(bash_call 'bash -x scripts/avatar.sh switch research')"
  expect_decision "core denies unlinking the active link" deny "$(bash_call 'unlink .harness/active')"
  expect_decision "core denies moving the active link away" deny "$(bash_call 'mv .harness/active .harness/old')"
  expect_decision "core denies removing the link after cd" deny "$(bash_call 'cd .harness && rm active')"
  expect_decision "core denies copying a link onto the active link" deny "$(bash_call 'cp -P /tmp/link .harness/active')"
  expect_decision "core denies sponge into avatar guardrails" deny "$(bash_call "jq '.deny=[]' avatars/work/guardrails.json | sponge avatars/work/guardrails.json")"
  expect_decision "core denies sponge into guardrails after cd" deny "$(bash_call "cd avatars/work && jq '.deny=[]' guardrails.json | sponge guardrails.json")"
  expect_decision "core denies mv onto guardrails after cd" deny "$(bash_call "cd avatars/work && jq '.deny=[]' guardrails.json > t && mv t guardrails.json")"
  expect_decision "core denies sed -i on guardrails after cd" deny "$(bash_call "cd kernel && sed -i '' '/core-rm-rf/d' guardrails.json")"
  expect_decision "core denies python write to guardrails after cd" deny "$(bash_call "cd kernel && python3 -c \"open('guardrails.json','w').write('{}')\"")"
  expect_decision "core denies a clobbering redirect into guardrails" deny "$(bash_call "echo '{}' >| kernel/guardrails.json")"
  expect_decision "core denies redirect into split-quoted guardrails" deny "$(bash_call 'echo x > avatars/work/guardrail""s.json')"
  expect_decision "core denies tee into split-quoted guardrails" deny "$(bash_call 'echo x | tee kernel/guardrails.js""on')"
  expect_decision "core denies sed -i on half-quoted guardrails" deny "$(bash_call "sed -i '' '/core-rm-rf/d' kernel/guardrails.js\"on\"")"
  expect_decision "core denies deleting a split-quoted hook" deny "$(bash_call 'rm kernel/hoo""ks/guard.sh')"
  expect_decision "core denies redirect into split-quoted hook wiring" deny "$(bash_call 'echo x > .claude/sett""ings.json')"
  expect_decision "core denies python write to split-quoted guardrails" deny "$(bash_call "python3 -c \"open('kernel/guardrails.js''on','a').write('x')\"")"
  expect_decision "core denies bare python open-w of guardrails" deny "$(bash_call "python3 -c \"open('kernel/guardrails.json','w')\"")"
  expect_decision "core allows reading split-quoted guardrails" allow "$(bash_call 'cat kernel/guardrails.js""on')"
  expect_decision "core allows jq on quoted avatar guardrails" allow "$(bash_call "jq '.deny' 'avatars/work/guardrails.json'")"
  expect_decision "core allows grep in quoted guardrails" allow "$(bash_call "grep -n 'core-' \"kernel/guardrails.json\"")"
  expect_decision "core allows a quoted guardrails backup" allow "$(bash_call 'cp "kernel/guardrails.json" "/tmp/bak.json"')"
  expect_decision "core allows copying out of the active avatar" allow "$(bash_call 'cp .harness/active/INSTRUCTIONS.md /tmp/i.md')"
  expect_decision "core allows moving a handoff named active-*" allow "$(bash_call 'mv .harness/handoffs/a.md .harness/handoffs/active-b.md')"
  expect_decision "core allows a feature state edit next to harness cleanup" allow "$(bash_call "jq '.state=\"active\"' f.json > t && rm -f .harness/tmp/x")"
  expect_decision "core allows grepping for the switch command" allow "$(bash_call "grep -rn 'avatar.sh switch' README.md")"
  expect_decision "core allows echoing the switch command" allow "$(bash_call "echo 'the human runs avatar.sh switch work'")"
  expect_decision "core allows a commit message naming the switch" allow "$(bash_call "git commit -m 'docs: avatar.sh switch is human only'")"
  expect_decision "core denies hand-setting passing" deny '{"tool_name":"Edit","tool_input":{"file_path":"/p/avatars/work/feature_list.json","old_string":"\"state\": \"active\"","new_string":"\"state\": \"passing\""}}'
  expect_decision "core allows setting active" allow '{"tool_name":"Edit","tool_input":{"file_path":"/p/avatars/work/feature_list.json","old_string":"\"state\": \"not_started\"","new_string":"\"state\": \"active\""}}'
  expect_decision "core denies shell rewrite to passing (jq)" deny "$(bash_call "jq '.features[0].state=\"passing\"' avatars/work/feature_list.json > t && mv t avatars/work/feature_list.json")"
  expect_decision "core denies shell rewrite to passing (sed)" deny "$(bash_call "sed -i '' 's/active/passing/' avatars/work/feature_list.json")"
  expect_decision "core denies shell rewrite to passing (python)" deny "$(bash_call "python3 -c 'import json;d=json.load(open(\"feature_list.json\"));d[\"state\"]=\"passing\";open(\"feature_list.json\",\"w\").write(json.dumps(d))'")"
  expect_decision "core allows reading passing features" allow "$(bash_call "jq '.features[] | select(.state==\"passing\")' avatars/work/feature_list.json")"
  expect_decision "core allows the verify script" allow "$(bash_call 'bash scripts/verify-feature.sh F-1')"
  expect_decision "core asks for a variable as the command" ask "$(bash_call 'g=git; $g push --force origin main')"
  expect_decision "core asks for a quoted variable command" ask "$(bash_call 'c=rm; "$c" -rf src')"
  expect_decision "core asks for eval" ask "$(bash_call 'eval "$cmd"')"
  expect_decision "core allows variables as arguments" allow "$(bash_call 'ls "$HOME" && echo $PATH')"
  expect_decision "core allows command substitution" allow "$(bash_call 'echo "$(date)"')"
  expect_decision "core allows ordinary commands" allow "$(bash_call 'ls -la && make test')"
  expect_decision "work asks before new dependency" ask "$(bash_call 'npm install left-pad')"
  expect_decision "work allows lockfile install" allow "$(bash_call 'npm install')"
  expect_decision "work allows writing code" allow "$(file_call Write "$H/src/app.py")"
  if has_research; then
    ln -sfn ../avatars/research "$H/.harness/active"
    expect_decision "research denies writes outside its folder" deny "$(file_call Write "$H/src/app.py")"
    expect_decision "research allows writing reports" allow "$(file_call Write "$H/avatars/research/reports/acme-pricing-2026-12-05.md")"
    expect_decision "research denies broker order API" deny '{"tool_name":"WebFetch","tool_input":{"url":"https://api.alpaca.markets/v2/orders","prompt":"x"}}'
    expect_decision "research deny beats core ask (messages)" deny '{"tool_name":"mcp__plugin_small-business_gmail__send_message","tool_input":{}}'
    expect_decision "research still inherits core force-push deny" deny "$(bash_call 'git push -f')"
  else skip "phase4: research avatar rules (not installed)"; fi
  ln -sfn ../avatars/work "$H/.harness/active"
  echo '{not json' > "$H/avatars/work/guardrails.json"
  printf '%s' "$(bash_call 'ls')" | bash "$H/kernel/hooks/guard.sh" >/dev/null 2>&1
  if [ $? -eq 2 ]; then ok "guard fails closed on broken rules (exit 2)"; else bad "guard fails closed on broken rules"; fi
  cleanup
fi

# ---------------------------------------------------------------- phase 5
if run_group phase5; then
  echo "phase5: verification gates"
  fresh
  L="$H/avatars/work/feature_list.json"
  set_features() { jq --argjson f "$1" '.features = $f' "$L" > "$L.t" && mv "$L.t" "$L"; }
  gate() { printf '%s' "${1:-{\}}" | bash "$H/kernel/hooks/verify-gate.sh"; }

  out="$(gate '{}')"; check "gate allows stop with no active feature" test -z "$out"
  set_features '[{"id":"w1","behavior":"b","verification":"false","state":"active","evidence":[]}]'
  out="$(gate '{}')"
  if [ "$(printf '%s' "$out" | jq -r .decision 2>/dev/null)" = "block" ] && contains "$out" "w1"; then ok "gate blocks stop while active feature fails"; else bad "gate blocks stop while active feature fails" "$out"; fi
  out="$(gate '{"stop_hook_active":true}')"; check "gate never blocks twice in a row" test -z "$out"
  set_features '[{"id":"w1","behavior":"b","verification":"true","state":"active","evidence":[]}]'
  out="$(gate '{}')"; check "gate allows stop once the check passes" test -z "$out"

  set_features '[{"id":"w1","behavior":"b","verification":"echo verified-ok","state":"active","evidence":[]},{"id":"w2","behavior":"b","verification":"true","state":"not_started","evidence":[]}]'
  check "verify-feature refuses a second feature while one is active (WIP=1)" sh -c "! bash '$H/scripts/verify-feature.sh' '$L' w2"
  check "verify-feature passes w1" bash "$H/scripts/verify-feature.sh" "$L" w1
  check "w1 is now passing" test "$(jq -r '.features[0].state' "$L")" = passing
  check "evidence recorded with output" sh -c "jq -e '.features[0].evidence[0].output | contains(\"verified-ok\")' '$L'"
  jq '.features[1].verification = "false"' "$L" > "$L.t" && mv "$L.t" "$L"
  check "failing check is reported" sh -c "! bash '$H/scripts/verify-feature.sh' '$L' w2"
  check "failing check leaves state unchanged" test "$(jq -r '.features[1].state' "$L")" = not_started
  jq '.features[0].verification = "false"' "$L" > "$L.t" && mv "$L.t" "$L"
  out="$(bash "$H/scripts/verify-feature.sh" "$L" w1 2>&1)"
  if contains "$out" REGRESSION && [ "$(jq -r '.features[0].state' "$L")" = passing ]; then ok "regression is reported, passing never downgraded"; else bad "regression handling" "$out"; fi

  if has_research; then
    R="$H/avatars/research/reports"
    check "research verify passes with no reports" bash "$H/avatars/research/verify.sh"
    check "research verify --require-report fails with none" sh -c "! bash '$H/avatars/research/verify.sh' --require-report"
    printf '# acme-pricing\n\nAs of: 2026-12-05\n\nDisclaimer: research only.\n' > "$R/acme-pricing-2026-12-05.md"
    out="$(bash "$H/avatars/research/verify.sh" 2>&1)"
    if contains "$out" "no linked source"; then ok "research verify rejects a report without sources"; else bad "research verify rejects a report without sources" "$out"; fi
    printf '\n## Sources\n- https://example.com/acme\n' >> "$R/acme-pricing-2026-12-05.md"
    check "research verify accepts a sourced report" bash "$H/avatars/research/verify.sh" --require-report
    check "research --require-raw needs a Raw data line" sh -c "! bash '$H/avatars/research/verify.sh' --require-raw"
    mkdir -p "$R/raw"; echo '{}' > "$R/raw/acme-pricing.json"
    printf 'Raw data: avatars/research/reports/raw/acme-pricing.json\n' >> "$R/acme-pricing-2026-12-05.md"
    check "research --require-raw passes when raw data exists" bash "$H/avatars/research/verify.sh" --require-report --require-raw
  else skip "phase5: research verify (not installed)"; fi
  check "work verify runs the target pipeline" env WORK_VERIFY_CMD=true bash "$H/avatars/work/verify.sh"
  check "work verify fails when the pipeline fails" sh -c "! env WORK_VERIFY_CMD=false bash '$H/avatars/work/verify.sh'"
  cleanup
fi

# ---------------------------------------------------------------- phase 6
if run_group phase6; then
  echo "phase6: observability and clean state"
  fresh
  printf '%s' '{"session_id":"s1","tool_name":"Bash","tool_input":{"command":"curl -H token=abcd1234secret https://x"},"tool_response":{"exit_code":0}}' \
    | bash "$H/kernel/hooks/audit-log.sh"
  LOG="$H/.harness/logs/work.jsonl"
  check "audit log written per avatar" test -s "$LOG"
  check "audit log line is valid JSON" sh -c "tail -1 '$LOG' | jq -e '.tool == \"Bash\" and .avatar == \"work\"'"
  check "audit log redacts secrets" sh -c "! grep -q abcd1234secret '$LOG'"
  # ok: true after PostToolUse, false after PostToolUseFailure or an interrupt, null only when unknowable.
  audit() { printf '%s' "$1" | bash "$H/kernel/hooks/audit-log.sh"; tail -1 "$LOG"; }
  out="$(audit '{"hook_event_name":"PostToolUse","tool_name":"Bash","tool_input":{"command":"ls"},"tool_response":{"stdout":"a","stderr":"","interrupted":false,"isImage":false}}')"
  check "audit ok=true for a successful Bash call" sh -c "printf '%s' '$out' | jq -e '.ok == true'"
  out="$(audit '{"hook_event_name":"PostToolUseFailure","tool_name":"Bash","tool_input":{"command":"false"},"error":"Exit code 1\nboom token=abcd1234secret","is_interrupt":false}')"
  check "audit ok=false for a failed Bash call" sh -c "printf '%s' '$out' | jq -e '.ok == false'"
  check "audit records the failure's first line" sh -c "printf '%s' '$out' | jq -e '.error == \"Exit code 1\"'"
  check "audit failure line is redacted" sh -c "! grep -q abcd1234secret '$LOG'"
  out="$(audit '{"hook_event_name":"PostToolUse","tool_name":"Bash","tool_input":{"command":"sleep 9"},"tool_response":{"stdout":"","stderr":"","interrupted":true}}')"
  check "audit ok=false for an interrupted call" sh -c "printf '%s' '$out' | jq -e '.ok == false'"
  out="$(audit '{"tool_name":"Bash","tool_input":{"command":"ls"},"tool_response":{"stdout":"a"}}')"
  check "audit ok=null when the event is unknown" sh -c "printf '%s' '$out' | jq -e '.ok == null'"
  check "audit hook registered for failed calls" sh -c "jq -e '.hooks.PostToolUseFailure[0].hooks[0].command | contains(\"audit-log.sh\")' '$H/.claude/settings.json'"
  check "clean-state checklist exists" grep -q 'Build' "$H/kernel/clean-state-checklist.md"
  check "adding-an-avatar guide exists" grep -q 'avatar.sh new' "$H/docs/ADDING-AN-AVATAR.md"
  check "core architecture doc exists" test -s "$H/kernel/ARCHITECTURE.md"
  # Avatar tests are discovered: avatars/<name>/tests/run.sh runs with `make test`.
  check "make test runs avatar tests" grep -q 'scripts/test-avatars.sh' "$H/Makefile"
  check "no avatar tests is not a failure" bash "$H/scripts/test-avatars.sh"
  mkdir -p "$H/avatars/work/tests" "$H/avatars/_template/tests"
  printf '#!/bin/bash\necho work-avatar-tests-ran\n' > "$H/avatars/work/tests/run.sh"
  printf '#!/bin/bash\nexit 1\n' > "$H/avatars/_template/tests/run.sh"
  out="$(bash "$H/scripts/test-avatars.sh" 2>&1)"; r=$?
  if [ $r -eq 0 ] && contains "$out" "work-avatar-tests-ran"; then ok "avatar tests run and pass"; else bad "avatar tests run and pass" "$out"; fi
  check "_template tests are not run" sh -c "! bash '$H/scripts/test-avatars.sh' | grep -q _template"
  mkdir -p "$H/avatars/demo/tests"; printf '#!/bin/bash\nexit 3\n' > "$H/avatars/demo/tests/run.sh"
  out="$(bash "$H/scripts/test-avatars.sh" 2>&1)"; r=$?
  if [ $r -ne 0 ] && contains "$out" "demo"; then ok "a failing avatar suite fails and is named"; else bad "a failing avatar suite fails and is named" "exit $r: $out"; fi
  rm -rf "$H/avatars/demo" "$H/avatars/work/tests" "$H/avatars/_template/tests"
  check "hooks registered for all four events" sh -c "jq -e '.hooks | has(\"SessionStart\") and has(\"PreToolUse\") and has(\"PostToolUse\") and has(\"Stop\")' '$H/.claude/settings.json'"
  check "Claude Code sandbox enabled by default" sh -c "jq -e '.sandbox.enabled == true' '$H/.claude/settings.json'"
  cleanup
fi

# ---------------------------------------------------------------- phase 7
if run_group phase7; then
  echo "phase7: maker-checker loop"
  fresh
  if has_loop; then
    for f in goal-template.md maker-prompt.md checker-prompt.md loop-state-template.md; do
      check "loop template $f exists" test -s "$H/kernel/loop/$f"
    done
    check "loop command uses a separate checker" grep -qi 'fresh context' "$H/.claude/commands/avatar-loop.md"
    check "loop has a stop condition and budget" sh -c "grep -qi 'max rounds' '$H/kernel/loop/goal-template.md'"
    check "loop uses the avatar verify as the judge" grep -q 'verify-feature.sh' "$H/.claude/commands/avatar-loop.md"
  else skip "phase7: maker-checker loop (not installed)"; fi
  cleanup
fi

# ---------------------------------------------------------------- phase 8
if run_group phase8; then
  echo "phase8: graph, handoffs and approval"
  fresh
  if has_research; then
    out="$(bash "$H/scripts/avatar.sh" handoff research work "Build a script that saves raw API output")"
    F="$(printf '%s' "$out" | sed -n 's/^Handoff written: //p')"
    check "handoff written as pending" grep -q '^status: pending$' "$H/$F"
    out="$(bash "$H/scripts/avatar.sh" status)"
    if contains "$out" "waiting for human approval"; then ok "target avatar sees the pending handoff"; else bad "target avatar sees the pending handoff" "$out"; fi
    expect_decision "agent cannot approve (guard)" deny "$(bash_call "bash scripts/avatar.sh approve $F")"
    check "human approval via script works" bash "$H/scripts/avatar.sh" approve "$F"
    check "approved handoff is marked" grep -q '^status: approved$' "$H/$F"
    check "approving twice is refused" sh -c "! bash '$H/scripts/avatar.sh' approve '$F'"
    out="$(bash "$H/scripts/avatar.sh" status)"
    if contains "$out" "Approved handoff to act on"; then ok "target avatar sees the approved handoff"; else bad "target avatar sees the approved handoff" "$out"; fi
  else skip "phase8: research to work handoff (not installed)"; fi
  check "handoff to self is refused" sh -c "! bash '$H/scripts/avatar.sh' handoff work work x"
  check "graph doc draws routing and approval" sh -c "grep -q 'mermaid' '$H/docs/graph.md' && grep -qi 'approve' '$H/docs/graph.md'"
  cleanup
fi

# ---------------------------------------------------------------- phase 9
if run_group phase9; then
  echo "phase9: minimal profile"
  fresh
  if has_research; then
    printf '# mine\n' > "$H/avatars/research/reports/mine.md"
    check "minimal refuses while research has your reports" sh -c "! bash '$H/scripts/minimal.sh'"
    check "refusal removes nothing" test -d "$H/kernel/loop"
    rm "$H/avatars/research/reports/mine.md"
    ln -sfn ../avatars/research "$H/.harness/active"
    check "minimal refuses while research is active" sh -c "! bash '$H/scripts/minimal.sh'"
    ln -sfn ../avatars/work "$H/.harness/active"
  else skip "phase9: refusal cases need the research avatar (not installed)"; fi
  check "minimal succeeds" bash "$H/scripts/minimal.sh"
  check "research avatar removed" test ! -e "$H/avatars/research"
  check "loop files removed" sh -c "test ! -e '$H/kernel/loop' && test ! -e '$H/.claude/commands/avatar-loop.md'"
  check "CLAUDE.md no longer maps the loop" sh -c "! grep -q 'avatar-loop' '$H/CLAUDE.md'"
  check "core kept (guard, gate, work avatar)" sh -c "test -f '$H/kernel/hooks/guard.sh' && test -f '$H/kernel/hooks/verify-gate.sh' && test -d '$H/avatars/work'"
  check "minimal is idempotent" bash "$H/scripts/minimal.sh"
  expect_decision "guard still denies force-push after minimal" deny "$(bash_call 'git push --force origin main')"
  cleanup
fi

echo
echo "passed: $PASS  failed: $FAIL  skipped: $SKIP"
if [ $FAIL -ne 0 ]; then printf 'failed tests:%b\n' "$FAILED_NAMES"; exit 1; fi
