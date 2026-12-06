---
description: Switch, list, create or inspect harness avatars (list | status | switch <name> | new <name> "<desc>" | handoffs)
argument-hint: list | status | switch <name> | new <name> "<description>" | handoffs
---

Run `bash scripts/avatar.sh $ARGUMENTS` from the repo root and show the output.

If the command was `switch` and it succeeded:
1. Read `avatars/<name>/INSTRUCTIONS.md`, `progress.md` and `feature_list.json` now.
   The CLAUDE.md import only refreshes in a new session, but the hooks already enforce
   the new avatar's guardrails from the next tool call.
2. From now on follow the new avatar's instructions, not the previous avatar's.
3. Summarise in two lines: the active avatar and its next feature.

If the command was `new`, list the four files the user should edit next.
Never run `approve` or `reject`; those are the human's step (`! bash scripts/avatar.sh approve <file>`).
