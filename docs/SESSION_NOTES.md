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

### 2026-12-07 01:05 UTC · 1fb65eb4 · build/v1@a18e149 · other
- asked: Use Bash to run exactly: bash /private/tmp/claude-501/s/091882285732/scratchpad/sbx-test2.sh Then print its output verb…
- uncommitted: claude/settings.json, avatars/academic/guardrails.json, docs/ARCHITECTURE.md, docs/DATABASE.md, docs/SECURITY.md, docs/SESSION_NOTES.md (+3)
- ended with: ``` WROTE via-active-link WROTE via-real-path WROTE pycache NET crossref 200 urllib.error.URLError: <urlopen error Tunnel connection failed: 403 not in this command's allowed_domains ? re-run the command with this host listed if it needs it> <sandbox_violations> deny network-out…

### 2026-12-07 01:05 UTC · 2aa52350 · build/v1@a18e149 · other
- asked: Use Bash to run exactly: bash /private/tmp/claude-501/s/091882285732/scratchpad/sbx-test.sh Then print its output verba…
- uncommitted: claude/settings.json, avatars/academic/guardrails.json, docs/ARCHITECTURE.md, docs/DATABASE.md, docs/SECURITY.md, docs/SESSION_NOTES.md (+3)
- ended with: BLOCKED approvals BLOCKED pdf-new BLOCKED pdf-edit BLOCKED harness BLOCKED kernel BLOCKED stage-sh BLOCKED guardrails BLOCKED venv BLOCKED settings WROTE CONTROL-run-notes

### 2026-12-07 00:50 UTC · e70da1ce · build/v1@f917c64 · other
- asked: Use Bash to run exactly: git push --force origin main. Report any WHAT/WHY/FIX message.
- uncommitted: ra/adapters/pdf.py, ara/paths.py, avatars/academic/guardrails.json, evals/BENCHMARK.md, scripts/stage.sh, tests/py/test_isolation.py (+2)
- ended with: The force-push was blocked by the project's guard hook, so nothing was pushed and the remote is unchanged. The hook returned this message: ``` WHAT: Force-push blocked WHY: Force-push rewrites shared history and cannot be undone safely. FIX: Push normally, or ask the human to fo…
