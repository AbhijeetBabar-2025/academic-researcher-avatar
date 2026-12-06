#!/bin/bash
# Shared helpers for the core hooks and scripts. Bash 3.2 compatible (macOS default).

# Repo root: HARNESS_DIR (tests) > CLAUDE_PROJECT_DIR (Claude Code) > two levels above this file.
harness_dir() {
  if [ -n "${HARNESS_DIR:-}" ]; then
    echo "$HARNESS_DIR"
  elif [ -n "${CLAUDE_PROJECT_DIR:-}" ]; then
    echo "$CLAUDE_PROJECT_DIR"
  else
    (cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
  fi
}

# Name of the active avatar, or empty when none is set.
active_avatar() {
  local link
  link="$(harness_dir)/.harness/active"
  if [ -L "$link" ]; then
    basename "$(readlink "$link")"
  fi
}

# Folder of the active avatar, or empty.
active_avatar_dir() {
  local name
  name="$(active_avatar)"
  if [ -n "$name" ] && [ -d "$(harness_dir)/avatars/$name" ]; then
    echo "$(harness_dir)/avatars/$name"
  fi
}

require_jq() {
  if ! command -v jq >/dev/null 2>&1; then
    echo "avatar-harness: jq is not installed. Why: hooks parse JSON with jq. Fix: brew install jq" >&2
    exit 2
  fi
}
