# BUILD_LOOP: how ARA is built autonomously, and the guardrails around it

Purpose: the exact prompt for running the build in a self-paced Claude Code `/loop`, and the guardrails that make
that safe. Use it only after the 9 docs are approved. The loop builds ARA itself; it is not ARA's research pipeline.

## 1. How it works
The harness builds itself: while ARA is being built, the template's **`work` avatar** is active. Its
`feature_list.json` mirrors EXECUTION_PLAN steps, each with that step's Check command, so the template's own
mechanisms enforce the build:
- `scripts/verify-feature.sh` is the only way a step becomes `passing` (guard rule `core-pass-state-gate`).
- The Stop hook (`verify-gate.sh`) sends the agent back if it claims done while the active step's check fails.
- The guard (`guard.sh`) blocks force-push, `reset --hard`, `--no-verify`, `.env`, `rm -rf`, guard tampering, and
  asks before push, installs and messages.
- Risky steps run through `/avatar-loop`: a fresh-context checker sub-agent judges the maker's work.

Steps 0b.1 and 0b.2 run before the harness exists in this repo, so they rely on Claude Code permission rules
(§3a) and are run interactively, not in the loop.

## 2. The loop prompt
Paste after the harness is scaffolded (step 0b.2 passing) and `work` is active:

```text
/loop Build academic-researcher-avatar, one docs/EXECUTION_PLAN.md step per iteration.

Each iteration:
1. Read docs/SESSION_NOTES.md, AGENTS.md and docs/EXECUTION_PLAN.md. Run `bash scripts/avatar.sh status`.
2. Pick the first step in avatars/work/feature_list.json that is not_started and whose dependencies are passing.
   If none is left, or the next step is 7.R or 8, stop the loop and report.
3. Set it active (WIP = 1). Write the failing tests first (both directions for every guard rule and gate),
   then the code, until `make check` passes.
4. For steps 1.1, 1.5, 4, 6 and 7 (guards, quote checks, integrity, loop caps, export), finish with
   `/avatar-loop <step-id> 3` so a fresh checker confirms it.
5. Mark it passing only with `bash scripts/verify-feature.sh avatars/work/feature_list.json <step-id>`.
6. Add verified facts (commands and results) to today's checkpoint in docs/EXECUTION_PLAN.md, update the owning
   doc if scope or schema changed, rewrite Current state in docs/SESSION_NOTES.md.
7. Commit on the branch `build/v1` (create it from main once) with a conventional message naming the step,
   e.g. `feat(1.3): screening and PRISMA counts`. One commit per step. Never push, merge or rebase.
8. Measure the step's tokens:
   `python3 <plugin>/skills/harness-evals-cost/scripts/session_cost.py measure <transcript> --avatar work --task <step-id> --log .harness/cost.jsonl`

Stop the loop and ask me, leaving the code in a clean state, when:
- a step needs a decision listed as an Open Question in docs/PRD.md, or the docs conflict;
- a new runtime dependency, a push, a publish, or anything outside this repo is needed;
- a live run or eval would use more than one Haiku smoke check of credits;
- the same failure repeats after 3 different approaches;
- a fix would weaken a test, a guard rule or a gate, or touch kernel/;
- user data in workspace/ or ~/Documents/work/research-assistant would be moved, overwritten or deleted.
```

## 3. Guardrails

### 3a. Before the harness exists (steps 0b.1 and 0b.2)
Add to `.claude/settings.json` `permissions.deny` in this repo (kept after scaffolding as a second layer):
```json
"permissions": {
  "deny": [
    "Bash(git push:*)", "Bash(git reset --hard:*)", "Bash(git rebase:*)", "Bash(git commit --no-verify:*)",
    "Bash(rm -rf:*)", "Read(./.env)", "Read(./.env.*)",
    "Edit(~/Documents/work/research-assistant/**)", "Write(~/Documents/work/research-assistant/**)"
  ]
}
```
(ProQuest stays blocked by the academic avatar's guard rule, which matches the host anywhere in a command;
permission rules only match command prefixes.) The research-assistant project is read-only to the build: assets are copied out, never moved; originals are
deleted only by the user.

### 3b. After scaffolding (from step 0b.2)
- Core guard + `work` avatar rules apply to every tool call (template v0.2.0, 194 tests).
- Add two build-time `work` rules (tests first, both directions), both `ask` so the loop stops for me:
  `work-guard-rules-edit` on `Write|Edit` of `avatars/*/guardrails.json`, and `work-test-delete` on `rm`/`git rm`
  of files under `tests/`. Weakened tests are also caught by `make mutate` before a release.
- Keep Claude Code's sandbox on (template default).

### 3c. Budget
- Per iteration: one step, measured as in step 8 of the prompt.
- After 5 steps, `session_cost.py report .harness/cost.jsonl` suggests a cap (1.5 × p80); from then on
  `session_cost.py check <transcript> --cap <n>` runs at the end of each step and a failure stops the loop.
- Loop pacing: self-paced; the loop ends itself when the stop list triggers.

## 4. `/loop` or a goal?
Use `/loop` (self-paced) for the whole build: it repeats one step per iteration and ends itself on the stop list.
A goal is per milestone: the template's `goal.md` + `/avatar-loop` (below) plays that role, with a
fresh-context checker. If your Claude Code has a `/goal` command, its text can be the milestone's Goal line;
the stop list and Hands off list above still apply.

## 5. Optional: a goal file per milestone
For a milestone run through `/avatar-loop`, copy `kernel/loop/goal-template.md` to
`avatars/work/loop/goal.md` and fill it: Goal = the milestone's end state; Feature = its step ids; Acceptance =
the steps' Check commands + `make check`; Hands off = `kernel/`, guard rules, user data; Max rounds = 5.

## Decisions & rationale
- Dogfood the harness for its own build: the same gates we sell enforce our own definition of done.
- One step per iteration and a hard stop list: autonomy without silent scope drift.
- Never push from the loop: publishing stays a human decision.
