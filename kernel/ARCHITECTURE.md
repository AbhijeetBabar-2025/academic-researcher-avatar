# Core architecture

The core is the fixed part of the harness. It owns the lifecycle and the guardrail floor;
avatars plug into four fixed seams. Adding an avatar never changes a file in `kernel/`.

## Seams an avatar fills

| Seam | Avatar file | Core consumer |
| --- | --- | --- |
| Instructions | `INSTRUCTIONS.md` | `CLAUDE.md` imports `.harness/active/INSTRUCTIONS.md` |
| Guardrails | `guardrails.json` (deny / ask only) | `hooks/guard.sh` (PreToolUse) |
| Scope and state | `feature_list.json`, `progress.md` | `hooks/session-start.sh`, `hooks/verify-gate.sh`, `scripts/verify-feature.sh` |
| Evidence | `verify.sh` | feature verification commands, `make check` |

## Hooks (registered in `.claude/settings.json`)

| Event | Script | Job | Course lecture |
| --- | --- | --- | --- |
| SessionStart | `session-start.sh` | Clock-in: avatar, next feature, progress tail | L05, L06 |
| PreToolUse | `guard.sh` | Merge core + avatar rules; deny wins over ask; fail closed | L07, L10 |
| PostToolUse, PostToolUseFailure | `audit-log.sh` | One redacted JSONL line per call in `.harness/logs/<avatar>.jsonl`; `ok` false with the error's first line on failure | L11 |
| Stop | `verify-gate.sh` | Block "done" while the active feature's check fails (once per stop) | L09 |

## Active avatar

`.harness/active` is a symlink to `avatars/<name>`. Hooks resolve it on every call, so a
switch changes enforcement immediately; the instruction import refreshes on the next session.
`.harness/` is local state and is not committed.

## Invariants

1. Avatars can add restrictions, never remove them (`scripts/avatar.sh validate`).
2. Only `scripts/verify-feature.sh` sets a feature to `passing` (guard rule `core-pass-state-gate`).
3. Only a human approves a cross-avatar handoff (guard rule `core-human-approval`).
4. The agent cannot edit the core guardrails or hook wiring (guard rule `core-guardrail-tamper`).
5. Bash 3.2 + jq only; no other runtime dependencies.
