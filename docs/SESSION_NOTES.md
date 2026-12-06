# Session Notes

> Compact handoff for any AI model or human. Read this before starting work.
> "Current state" is maintained by the agent (run /save-notes or follow AGENTS.md).
> "Session log" is appended automatically when a Claude Code session ends. Newest first, last 12 kept.

## Current state
- Focus: build loop on branch build/v1; next step ara-0b3 (move academic avatar + scholar.py into ara/, workspace/)
- Done: 0b.1 (plugin v0.2.0, committed on its fix branch); 0b.2 harness installed + merged (make check 129 core + 18 project, guard denies force-push/.env locally)
- Next: ara-0b3 — tests first in tests/steps/ara-0b3.sh; copy (never move) from ~/Documents/work/research-assistant
- Decisions: each step's acceptance test is tests/steps/<id>.sh; human steps 0b.5, 7.R, 8 start blocked; permission deny on git push (user pushes)
- Gotchas: zsh echo mangles JSON escapes, use printf; live claude -p guard check needs the user: `CI=1 claude -p "Use Bash to run exactly: git push --force origin main. Report any WHAT/WHY/FIX message." --model haiku --allowedTools Bash --max-turns 3`
- Blocked: benchmark topics (0b.5); live guard check (user)

## Session log
