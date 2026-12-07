#!/bin/bash
# Avatar manager. Bash 3.2 compatible.
#   list                         show avatars, mark the active one
#   status                       active avatar, next feature, pending handoffs
#   switch <name>                validate, then make <name> the active avatar
#   new <name> "<description>"   create an avatar from avatars/_template
#   validate <name>|--all        check an avatar against the contract
#   handoff <from> <to> "<brief>"  write a cross-avatar handoff (pending approval)
#   approve <file> | reject <file> human-only: decide a pending handoff
#   handoffs                     list handoffs and their status
set -u
. "$(cd "$(dirname "$0")/.." && pwd)/kernel/hooks/lib.sh"
require_jq

ROOT="$(harness_dir)"
AVATARS="$ROOT/avatars"
STATE="$ROOT/.harness"
NAME_RE='^[a-z][a-z0-9-]{1,30}$'
REQUIRED_FILES="avatar.json INSTRUCTIONS.md guardrails.json feature_list.json progress.md verify.sh"
MAX_INSTRUCTION_LINES=150

die() { echo "avatar: $*" >&2; exit 1; }

avatar_names() {
  local d
  for d in "$AVATARS"/*/; do
    d="$(basename "$d")"
    case "$d" in _*) continue ;; esac
    echo "$d"
  done
}

# Prints one line per problem; returns 1 if any.
validate_one() {
  local name="$1" dir="$AVATARS/$1" problems="" f lines
  [ -d "$dir" ] || { echo "$name: no folder avatars/$name. Fix: bash scripts/avatar.sh new $name \"<description>\""; return 1; }
  echo "$name" | grep -Eq "$NAME_RE" || problems="${problems}name must match $NAME_RE (lowercase, digits, dashes)\n"

  for f in $REQUIRED_FILES; do
    [ -f "$dir/$f" ] || problems="${problems}missing $f (copy it from avatars/_template)\n"
  done

  if [ -f "$dir/avatar.json" ]; then
    problems="$problems$(jq -r --arg n "$name" '
      [ (if .name != $n then "avatar.json: name is \"\(.name)\" but folder is \"\($n)\"" else empty end),
        (if (.description // "") == "" then "avatar.json: description is empty" else empty end),
        (if .extends != "kernel" then "avatar.json: extends must be \"kernel\"" else empty end),
        (if (.verify // "") == "" then "avatar.json: verify command is empty" else empty end)
      ] | map(. + "\\n") | join("")' "$dir/avatar.json" 2>/dev/null || echo 'avatar.json: not valid JSON\n')"
  fi

  if [ -f "$dir/guardrails.json" ]; then
    problems="$problems$(jq -r --slurpfile core "$ROOT/kernel/guardrails.json" '
      ([ $core[0].deny[], $core[0].ask[] ] | map(.id)) as $core_ids
      | [ (keys - ["description", "deny", "ask"] | .[]
            | "guardrails.json: key \"\(.)\" not allowed; avatars may only add deny and ask rules (no allow, no overrides)"),
          ((.deny // []) + (.ask // []) | .[] | . as $r |
            ( ((["id","tool","what","why","fix"] - ($r | keys))[] | "guardrails.json: rule \($r.id // "?") missing \"\(.)\""),
              (if ($r.id // "" | startswith("core-")) or (($r.id // "") as $i | $core_ids | index($i)) then
                 "guardrails.json: rule id \"\($r.id)\" redefines a core rule; core rules cannot be changed by an avatar" else empty end),
              (if (try ("" | test($r.tool // "")) catch "bad") == "bad" then "guardrails.json: rule \($r.id) has an invalid tool regex" else empty end),
              (if $r.match and ((try ("" | test($r.match)) catch "bad") == "bad") then "guardrails.json: rule \($r.id) has an invalid match regex" else empty end),
              (if ($r.field // "subject") as $f | ["subject","input","plain"] | index($f) | not then "guardrails.json: rule \($r.id) field must be \"subject\", \"input\" or \"plain\"" else empty end)))
        ] | map(. + "\\n") | join("")' "$dir/guardrails.json" 2>/dev/null || echo 'guardrails.json: not valid JSON\n')"
  fi

  if [ -f "$dir/feature_list.json" ]; then
    problems="$problems$(jq -r '
      [ (if (.features | type) != "array" then "feature_list.json: needs a features array" else empty end),
        ((.features // [])[] | (["id","behavior","verification","state","evidence"] - keys | .[]) as $k
           | "feature_list.json: a feature is missing \"\($k)\""),
        ((.features // [])[] | select((.state // "") as $s | ["not_started","active","blocked","passing"] | index($s) | not)
           | "feature_list.json: \(.id) has state \"\(.state)\"; use not_started, active, blocked or passing"),
        (if ([(.features // [])[] | select(.state == "active")] | length) > 1
           then "feature_list.json: more than one active feature; WIP is 1" else empty end)
      ] | map(. + "\\n") | join("")' "$dir/feature_list.json" 2>/dev/null || echo 'feature_list.json: not valid JSON\n')"
  fi

  if [ -f "$dir/INSTRUCTIONS.md" ]; then
    lines=$(wc -l < "$dir/INSTRUCTIONS.md" | tr -d ' ')
    [ "$lines" -le "$MAX_INSTRUCTION_LINES" ] || problems="${problems}INSTRUCTIONS.md is $lines lines; keep it under $MAX_INSTRUCTION_LINES and move detail to topic docs\n"
  fi
  if [ -f "$dir/verify.sh" ]; then
    bash -n "$dir/verify.sh" 2>/dev/null || problems="${problems}verify.sh has a bash syntax error (run: bash -n avatars/$name/verify.sh)\n"
  fi

  if [ -n "$problems" ]; then
    printf '%b' "$problems" | sed '/^$/d' | sed "s/^/$name: /"
    return 1
  fi
  return 0
}

cmd_validate() {
  local target="${1:-}" failed=0 n
  [ -n "$target" ] || die "usage: avatar.sh validate <name>|--all"
  if [ "$target" = "--all" ]; then
    for n in $(avatar_names); do validate_one "$n" || failed=1; done
  else
    validate_one "$target" || failed=1
  fi
  [ $failed -eq 0 ] && { [ "$target" = "--all" ] && echo "valid: all avatars" || echo "valid: $target"; }
  return $failed
}

cmd_list() {
  local active n desc mark
  active="$(active_avatar)"
  for n in $(avatar_names); do
    desc="$(jq -r '.description // ""' "$AVATARS/$n/avatar.json" 2>/dev/null)"
    mark=" "; [ "$n" = "$active" ] && mark="*"
    printf '%s %-12s %s\n' "$mark" "$n" "$desc"
  done
}

next_feature() {
  jq -r '([.features[] | select(.state == "active")] + [.features[] | select(.state == "not_started")])
         | first | if . then "\(.id): \(.behavior) [\(.state)]" else "none: all features passing or blocked" end' "$1"
}

cmd_status() {
  local a
  a="$(active_avatar)"
  if [ -z "$a" ]; then
    echo "No active avatar. Fix: the human runs 'make setup' (or 'bash scripts/avatar.sh switch <name>') in their own terminal"
    return 0
  fi
  echo "Active avatar: $a - $(jq -r .description "$AVATARS/$a/avatar.json")"
  echo "Next feature:  $(next_feature "$AVATARS/$a/feature_list.json")"
  echo "Verify:        $(jq -r .verify "$AVATARS/$a/avatar.json")"
  pending_for "$a"
}

cmd_switch() {
  local name="${1:-}"
  [ -n "$name" ] || die "usage: avatar.sh switch <name>   (see: avatar.sh list)"
  validate_one "$name" >&2 || die "not switching: avatar '$name' failed validation (fix the lines above)"
  mkdir -p "$STATE"
  ln -sfn "../avatars/$name" "$STATE/active"
  printf '%s\t%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$name" >> "$STATE/switch.log"
  echo "Active avatar is now '$name'."
  echo "Read avatars/$name/INSTRUCTIONS.md, progress.md and feature_list.json before continuing."
  cmd_status
}

cmd_new() {
  local name="${1:-}" desc="${2:-}"
  [ -n "$name" ] && [ -n "$desc" ] || die "usage: avatar.sh new <name> \"<one-line description>\""
  echo "$name" | grep -Eq "$NAME_RE" || die "name must match $NAME_RE"
  [ -e "$AVATARS/$name" ] && die "avatars/$name already exists; edit it instead"
  cp -R "$AVATARS/_template" "$AVATARS/$name"
  local f
  for f in "$AVATARS/$name"/*; do
    [ -f "$f" ] || continue
    sed -e "s/__AVATAR_NAME__/$name/g" -e "s|__AVATAR_DESCRIPTION__|$(printf '%s' "$desc" | sed 's/[|&\\]/\\&/g')|g" "$f" > "$f.tmp" && mv "$f.tmp" "$f"
  done
  chmod +x "$AVATARS/$name/verify.sh"
  validate_one "$name" || die "created avatars/$name but it does not validate; fix the lines above"
  echo "Created avatars/$name. Next: edit INSTRUCTIONS.md, guardrails.json, feature_list.json and verify.sh."
}

# --- Cross-avatar handoffs: the explicit edge + human approval node (docs/graph.md) ---

cmd_handoff() {
  local from="${1:-}" to="${2:-}" brief="${3:-}" ts file
  [ -n "$from" ] && [ -n "$to" ] && [ -n "$brief" ] || die "usage: avatar.sh handoff <from> <to> \"<brief>\""
  [ -d "$AVATARS/$from" ] || die "unknown avatar '$from'"
  [ -d "$AVATARS/$to" ] || die "unknown avatar '$to'"
  [ "$from" != "$to" ] || die "a handoff goes between two different avatars"
  mkdir -p "$STATE/handoffs"
  ts="$(date -u +%Y%m%dT%H%M%SZ)"
  file="$STATE/handoffs/$ts-$from-to-$to.md"
  cat > "$file" <<EOF
---
from: $from
to: $to
status: pending
created: $ts
---
# Handoff: $from -> $to

$brief

## For the approver
- What happened: the $from avatar produced the work above.
- Why a human is needed: crossing avatars changes which guardrails apply.
- Approve: the $to avatar may act on this brief.
- Reject: nothing happens; the $from avatar keeps the work.
EOF
  echo "Handoff written: ${file#$ROOT/}"
  echo "Waiting for the human. They run: ! bash scripts/avatar.sh approve ${file#$ROOT/}"
}

set_handoff_status() {
  local file="$1" status="$2"
  [ -f "$file" ] || file="$ROOT/$1"
  [ -f "$file" ] || die "no handoff file '$1' (see: avatar.sh handoffs)"
  grep -q '^status: pending$' "$file" || die "handoff is not pending: $(grep '^status:' "$file")"
  sed "s/^status: pending$/status: $status/" "$file" > "$file.tmp" && mv "$file.tmp" "$file"
  echo "Handoff $status: ${file#$ROOT/}"
}

pending_for() {
  local to="$1" f
  [ -d "$STATE/handoffs" ] || return 0
  for f in "$STATE/handoffs"/*-to-"$to".md; do
    [ -f "$f" ] || continue
    if grep -q '^status: approved$' "$f"; then
      echo "Approved handoff to act on: ${f#$ROOT/}"
    elif grep -q '^status: pending$' "$f"; then
      echo "Handoff waiting for human approval: ${f#$ROOT/}"
    fi
  done
}

cmd_handoffs() {
  local f
  [ -d "$STATE/handoffs" ] || { echo "No handoffs."; return 0; }
  for f in "$STATE/handoffs"/*.md; do
    [ -f "$f" ] || continue
    printf '%-10s %s\n' "$(sed -n 's/^status: //p' "$f")" "${f#$ROOT/}"
  done
}

case "${1:-}" in
  list) cmd_list ;;
  status) cmd_status ;;
  switch) shift; cmd_switch "$@" ;;
  new) shift; cmd_new "$@" ;;
  validate) shift; cmd_validate "$@" ;;
  handoff) shift; cmd_handoff "$@" ;;
  approve) shift; set_handoff_status "${1:-}" approved ;;
  reject) shift; set_handoff_status "${1:-}" rejected ;;
  handoffs) cmd_handoffs ;;
  *) sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//'; exit 1 ;;
esac
