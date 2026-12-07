#!/bin/bash
# Trim an installed harness to its core: guard, Stop gate, session start, audit log, verify-feature and the
# work avatar. Removes the optional parts: the research example avatar and the maker-checker loop.
#   bash scripts/minimal.sh      (or: make minimal)
# Safe to run twice. Refuses, removing nothing, if the research avatar is active or holds reports you wrote.
set -u
H="${HARNESS_DIR:-$(cd "$(dirname "$0")/.." && pwd)}"
cd "$H" || exit 1

fail() { printf 'WHAT: %s\nWHY:  %s\nFIX:  %s\n' "$1" "$2" "$3" >&2; exit 1; }

if [ -L .harness/active ] && [ "$(basename "$(readlink .harness/active)")" = research ]; then
  fail "research is the active avatar" "removing the active avatar would leave the harness without one" \
       "the human runs: bash scripts/avatar.sh switch work in their own terminal, then runs this again"
fi
if [ -d avatars/research/reports ]; then
  own="$(find avatars/research/reports -type f ! -path 'avatars/research/reports/README.md' | head -1)"
  [ -z "$own" ] || fail "avatars/research/reports holds your files (e.g. $own)" \
    "this script only removes template files, never your work" "move your reports elsewhere, then run this again"
fi

removed=0
for p in avatars/research kernel/loop .claude/commands/avatar-loop.md; do
  if [ -e "$p" ]; then rm -rf "$p"; echo "removed $p"; removed=$((removed + 1)); fi
done
if grep -q 'avatar-loop' CLAUDE.md 2>/dev/null; then
  grep -v 'avatar-loop' CLAUDE.md > CLAUDE.md.tmp && mv CLAUDE.md.tmp CLAUDE.md
  echo "removed the loop row from the CLAUDE.md map"
fi
[ "$removed" -gt 0 ] || echo "already minimal"
echo "Core kept: kernel/hooks, scripts/verify-feature.sh, scripts/avatar.sh, avatars/work, avatars/_template."
echo "Add avatars later with: bash scripts/avatar.sh new <name> \"<description>\""
