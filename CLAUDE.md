@AGENTS.md

<!-- Claude Code reads this file; other agents read AGENTS.md directly. Keep project rules in AGENTS.md. -->
<!-- Session notes: .claude/settings.json hooks load docs/SESSION_NOTES.md at start and append a log entry at session end. -->

## Harness


This project is one agent harness that takes on a domain **avatar** (Work, Research, or one you add).
The core (this file, `kernel/`) never changes per domain. The active avatar adds its own
instructions, guardrails, feature list, progress log and verification. Avatars can tighten core
rules, never loosen them.

### Active avatar

@.harness/active/INSTRUCTIONS.md

If the line above shows no avatar, run `bash scripts/avatar.sh switch work` (or `make setup`).
Switch with `/avatar switch <name>`; list with `/avatar list`.

### Hard rules (enforced by hooks in `kernel/hooks/`, not by this text)

1. MUST NOT force-push, `git reset --hard`, or use `--no-verify`. Why: irreversible history loss.
2. MUST NOT read, write or commit `.env` or key files. Why: secrets never enter context or git.
3. MUST NOT run `rm -rf` outside build output (`dist`, `build`, `node_modules`, caches).
4. MUST NOT call broker, payment or money-moving tools. Why: no live money in any avatar.
5. MUST NOT run `avatar.sh approve`. Why: approvals are the human's node (see `docs/graph.md`).
6. Ask before `git push`, sending messages, or deploys. Why: outward-facing actions.

Hook source of truth: `kernel/guardrails.json`. A blocked call returns WHAT / WHY / FIX: follow the FIX.

### Session lifecycle (every avatar)

**Clock in**
1. Read the session-start summary (active avatar, next feature, progress tail).
2. Read the active avatar's `progress.md` and `feature_list.json`.
3. Run `make check` and confirm a green baseline before touching anything.

**Work**: WIP = 1
- Pick exactly one feature with state `not_started` and set it to `active`.
- Work only on that feature. No "while I'm here" refactors.
- A feature becomes `passing` only through `bash scripts/verify-feature.sh <feature_list> <id>`.
  Never edit `state` to `passing` by hand. Feature list rules: one feature fits one session;
  states run `not_started -> active -> passing` (or `blocked` with a reason).

**Definition of done**: three layers, in order, never skipped
1. Static: `bash -n` on scripts, JSON parses (`make lint`).
2. Behaviour: the feature's own verification command passes.
3. System: `make check` passes (all tests, all avatars validate).

**Clock out**
1. Update the avatar's `progress.md`: Current State, done, next steps.
2. Record design decisions in `DECISIONS.md` (decision, reason, rejected option).
3. Leave a clean state: `kernel/clean-state-checklist.md`.
4. If context is running low, do NOT rush: stop, write progress, leave a clean checkpoint.

### Verification

- `make check`: full pipeline (lint + tests + validate every avatar). Must exit 0.
- `make test`: bash test suite in `tests/run.sh`.
- `make vcr`: verified completion rate per feature list.

The repo is in a consistent state when `make check` exits 0. Commit one logical, verified change
at a time; messages explain why, not only what. Update docs in the same change as the code.

### Map (read on demand)

| Need | Read |
| --- | --- |
| How the core works | `kernel/ARCHITECTURE.md` |
| Add or change an avatar | `docs/ADDING-AN-AVATAR.md` |
| Run a maker-checker loop | `.claude/commands/avatar-loop.md`, `kernel/loop/` |
| Cross-avatar handoff and approval | `docs/graph.md` |
| Why things are built this way | `DECISIONS.md` |
| Build progress of the harness itself | `PROGRESS.md`, `feature_list.json` |

Tools: Bash, file tools and MCP connectors are allowed per the active avatar's `avatar.json`
(`tools` field) and limited by the merged guardrails.
