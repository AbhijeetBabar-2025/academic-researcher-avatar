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
4. The agent cannot edit the core guardrails or hook wiring, by file tool or shell (guard rules
   `core-guardrail-tamper`, `core-guardrail-tamper-shell`, and `core-guardrail-tamper-plain` on the command with
   quotes removed); editing an avatar's `guardrails.json` asks the human
   (`core-avatar-guardrails-edit`).
5. Only the human switches the active avatar (guard rules `core-avatar-switch`, `core-avatar-switch-file`).
6. Bash 3.2 + jq only; no other runtime dependencies.

## Limits of the guard

The guard reads command text with regexes; it is a tripwire, not a sandbox. `ask` rules assume a human is
present: in unattended or auto-approving sessions they protect nothing, so anything that must hold there is a `deny`.
Known gaps, covered by the Claude Code sandbox and review rather than by rules:
- A script written to a file and then run, or code built at run time (`base64 -d | sh`, string concatenation
  in Python), hides its target from the regex.
- Script writes that need quotes to be seen (`open(..., 'w')`) are matched on the raw command only; a quote split
  inside the file name is caught there only when the script also calls `.write`, `os.replace` or similar.
- `git checkout` / `git restore` / `git apply` / `patch` of guarded files is allowed (it usually restores the
  committed version).
- A script that changes directory itself (`os.chdir('.harness')` then `os.remove('active')`) is not caught.

Known false positives (denied though harmless): an echoed string that contains `bash …avatar.sh switch`, and
`cp active <dest>` run after `cd .harness` (copying the link out).
