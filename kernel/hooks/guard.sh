#!/bin/bash
# PreToolUse hook: merge the core guardrails with the active avatar's and return deny / ask.
# Deny anywhere wins over ask. Avatars can only add rules (see scripts/avatar.sh validate).
# Fails closed: if the rules cannot be evaluated, the call is blocked with a fix message.
set -u
. "$(dirname "$0")/lib.sh"
require_jq

ROOT="$(harness_dir)"
CORE="$ROOT/kernel/guardrails.json"
AVATAR="$(active_avatar)"
AVATAR_RULES="$ROOT/avatars/${AVATAR:-_none}/guardrails.json"
[ -f "$AVATAR_RULES" ] || AVATAR_RULES="$ROOT/kernel/empty-guardrails.json"

INPUT="$(cat)"

RESULT="$(printf '%s' "$INPUT" | jq -c \
  --slurpfile core "$CORE" \
  --slurpfile av "$AVATAR_RULES" \
  --arg avatar "${AVATAR:-none}" '
  . as $call
  | ($call.tool_input.command // $call.tool_input.file_path // $call.tool_input.notebook_path
      // ($call.tool_input | tojson)) as $subject
  # "plain": the subject with quotes and backslashes removed, so `activ""e` or `"switch"` cannot split a word.
  | ($subject | gsub("[\"\u0027\\\\]"; "")) as $plain
  | def hits($r): ($call.tool_name | test($r.tool)) and
                  (($r.match // null) == null or
                   (($r.field // "subject") as $f
                    | (if $f == "input" then ($call.tool_input | tojson) elif $f == "plain" then $plain else $subject end)
                    | test($r.match)));
  def tagged($rules; $src): [ ($rules // [])[] | . + {source: $src} ];
  (tagged($core[0].deny; "core") + tagged($av[0].deny; $avatar)) as $deny
  | (tagged($core[0].ask; "core") + tagged($av[0].ask; $avatar)) as $ask
  | ([ $deny[] | select(hits(.)) ] | first) as $d
  | ([ $ask[] | select(hits(.)) ] | first) as $a
  | if $d then {decision: "deny", rule: $d}
    elif $a then {decision: "ask", rule: $a}
    else {decision: "allow"} end
' 2>&1)"

if [ $? -ne 0 ]; then
  echo "WHAT: guardrails could not be evaluated, so this call is blocked.
WHY: $RESULT
FIX: run 'bash scripts/avatar.sh validate --all' and fix the reported rule file." >&2
  exit 2
fi

DECISION="$(printf '%s' "$RESULT" | jq -r '.decision')"
[ "$DECISION" = "allow" ] && exit 0

printf '%s' "$RESULT" | jq -c '{
  hookSpecificOutput: {
    hookEventName: "PreToolUse",
    permissionDecision: .decision,
    permissionDecisionReason:
      "WHAT: \(.rule.what)\nWHY: \(.rule.why)\nFIX: \(.rule.fix)\n(rule \(.rule.id), from \(.rule.source))"
  }
}'
exit 0
