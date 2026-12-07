#!/bin/bash
# SessionStart hook (clock-in): tell the agent which avatar is active, what is next,
# and the tail of that avatar's progress log. Stdout becomes session context.
set -u
. "$(dirname "$0")/lib.sh"
require_jq

ROOT="$(harness_dir)"
AVATAR="$(active_avatar)"

if [ -z "$AVATAR" ]; then
  echo "Avatar Harness: no active avatar."
  echo "Ask the human to run: make setup   (or: ! bash scripts/avatar.sh switch <name>; list with: bash scripts/avatar.sh list)"
  exit 0
fi

echo "Avatar Harness: clock-in"
bash "$ROOT/scripts/avatar.sh" status 2>&1
echo
echo "Progress tail (avatars/$AVATAR/progress.md):"
tail -n 15 "$ROOT/avatars/$AVATAR/progress.md" 2>/dev/null | sed 's/^/  /'
echo
echo "Before working: run 'make check' for a green baseline. WIP = 1."
exit 0
