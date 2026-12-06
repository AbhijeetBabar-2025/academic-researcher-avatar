---
name: save-notes
description: Use when the user says "save notes", "/save-notes", "wrap up", "I'm ending the session" or "hand off", or before finishing a task that changed code, decisions, or the plan in this project.
---

# Save Notes

Rewrite the `## Current state` section of `docs/SESSION_NOTES.md` so that any model can resume the work cold. Leave `## Session log` alone; the SessionEnd hook adds to it.

## Output contract
`## Current state` holds exactly these bullets, at most 12 lines in total, using fragments rather than sentences, with file paths and commands written in backticks:

```
- Focus: <what is being built right now, 1 line>
- Done: <what this session finished, verified how (command + result)>
- Next: <the next 1-3 concrete steps, in order>
- Decisions: <choices made + 3-6 word why; keep earlier ones that still hold, drop superseded>
- Gotchas: <non-obvious traps: ports, env vars, flaky tests, user corrections (dated)>
- Blocked: <items waiting on the user, or "none">
```

## Rules
- Facts only: record a result as passing only when you ran it this session.
- Keep the file under ~80 lines; prune bullets that are stale or that duplicate the docs.
- Never write secrets, tokens, credentials or personal data.
- When a decision changes scope, schema or stack, also update the owning doc in `docs/` (see AGENTS.md).
