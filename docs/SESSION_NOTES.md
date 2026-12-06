# Session Notes

> Compact handoff for any AI model or human. Read this before starting work.
> "Current state" is maintained by the agent (run /save-notes or follow AGENTS.md).
> "Session log" is appended automatically when a Claude Code session ends. Newest first, last 12 kept.

## Current state
- Focus: milestone 0b; step 0b.1 done, 0b.2 next
- Done: docs approved; plugin v0.2.0 fixes on avatar-harness-skills branch fix/v0.2.0-consumer-feedback (plugin make check 108/108, template 129/129, 5 mutations caught); not committed
- Next: user reviews/commits plugin branch; 0b.2 scaffold harness here via skills/harness-scaffold/scripts/install.sh (expect exit 3: CLAUDE.md + settings.json clash, merge by hand)
- Decisions: install.sh merges settings only when no own hooks; audit ok from hook_event_name; avatar tests at avatars/<name>/tests/run.sh
- Gotchas: Claude Code non-zero Bash exit fires PostToolUseFailure, not PostToolUse; BSD cp -n exits 1 on skip; Pandoc not installed
- Blocked: benchmark topics (PRD Q3) need the user before milestone 1 ends

## Session log
