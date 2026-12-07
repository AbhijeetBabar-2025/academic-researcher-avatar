# Milestone 2: outline with evidence and the plan gate (implementation plan)

> **For agentic workers:** REQUIRED SUB-SKILL: use superpowers:subagent-driven-development to implement this plan task by task.

**Goal:** after the research stage, the agent writes `outline.md`. Every section shows the evidence behind it, a deterministic plan gate checks the outline, and the human approves it with `stage.sh approve <slug> plan`.

**Architecture:** this repeats the research stage's pattern.
- A template is written by `ara template`.
- The agent fills it.
- `ara gate plan` returns Problems.
- `stage.sh approve … plan` runs that gate in strict mode from the verified HEAD and records the input hashes.
- The plan gate also requires a valid `research` approval whose input hashes still match.

**Tech stack:** Python 3.9 stdlib, Bash 3.2.

**Spec:** docs/PRD.md F5 and F11; docs/ARCHITECTURE.md §8 (plan → `outline.md`); docs/DATABASE.md (approvals, stage-plan); EXECUTION_PLAN step 2 ("gate fails for a section without evidence").

## Global Constraints
- Python 3.9, stdlib only. Bash 3.2 and BSD tools.
- Problem(WHAT/WHY/FIX) everywhere. Exit 1 for problems, exit 2 for usage errors.
- `make check` stays green. Tests use zero tokens and no network.
- Never edit kernel/, `.claude/settings.json`, or any guardrails.json except `avatars/academic/guardrails.json`.
- `scripts/stage.sh` may be changed only to add plan handling. All Task 1 hardening behaviour stays, and its tests stay green.
- Never push. Never commit workspace/. Stage files by explicit path only; never stage `docs/SESSION_NOTES.md`.
- Commit trailers:
  - `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`
  - `Claude-Session: https://claude.ai/code/session_01LjdzLkwUs9keNuAudUGRyo`

## Outline format (decided here; DATABASE gets a section for it)

`templates/outline.md`, written by `python3 -m ara template outline <slug>`:

```
# <working title>

## <Section heading>
Purpose: <one sentence>
Words: <integer>
- <claim the section will make> [Q3] [Q7]
- <claim> [MATERIAL GAP: <what evidence is missing>]
```

The gate rules:
1. **Title.** The outline has exactly one `# ` title.
2. **Section count.** There are at least 3 `## ` sections. The first is `Introduction` and the last is `Conclusion`, compared case-insensitively. A section named `References` is not allowed, because references are generated.
3. **Fields.** Every section has exactly one `Purpose:` line and one `Words:` line holding a positive integer.
4. **Evidence per section.** Every section has at least one claim line (`- `). Every section other than Introduction and Conclusion has at least one claim carrying at least one `[Qn]`.
5. **Quote ids.** Every `[Qn]` exists in `quotes.csv`. Its DOI is included in `screening.csv`.
6. **Gap tags.** A claim with neither a `[Qn]` nor `[MATERIAL GAP: …]` is a Problem. A gap tag needs text after the colon.
7. **Word budget.** The `Words:` total must be within ±10% of `run.json` length (words). The Problem shows the total and the target.
8. **Upstream gates.** The research gate passes in the same mode, strict or not.
9. **Research approval.** `approvals/research.json` exists, has `approved_by` "human" and stage "research", and its input sha256 values match the current files. If not, the Problem says the research inputs changed after approval and that the user must reapprove research.

A matrix DOI that the outline never uses is a WARNING printed by `ara gate plan`, not a Problem.

---

### Task 1: outline template, parser and plan gate
**Files:**
- `templates/outline.md`
- `ara/outline.py` (new): `parse(text) -> Outline` with sections, claims and quote ids.
- `ara/gates.py`: add `gate_plan(slug)` to `_BUILT`.
- `ara/cli.py`: `ara template outline` reuses hardening Task 2's command.
- `tests/py/test_outline.py`
- `tests/py/test_gate_plan.py`
- docs/DATABASE.md: an outline.md section, plus `inputs` for the plan approval.

**Tests (written first):**
- each rule 1–9 fails with its own Problem;
- a complete fixture outline passes;
- an unknown `[Q99]` fails;
- a quote from an excluded DOI fails;
- the budget at exactly +10% passes and at +11% fails;
- strict mode inherits the research gate's fixture rejection;
- the unused-DOI warning is printed and does not fail the gate.

### Task 2: plan approval, /paper and step check
**Files:**
- `scripts/stage.sh`, plan stage only:
  - the inputs are the research inputs plus `outline.md`;
  - no Crossref recheck (`rechecked: false`, since no new DOIs);
  - every other Task 1 step is unchanged.
- `ara` input-list lookup for `plan`.
- `.claude/commands/paper.md`: plan steps are `ara template outline`, fill, `ara gate plan`, `verify-feature … stage-plan`, then stop and ask the user to run the approval in their own terminal.
- `avatars/academic/INSTRUCTIONS.md`
- `tests/sh/stage-approve.sh`: plan approve passes; it is refused when outline.md is missing or failing; it is refused when research inputs changed after the research approval.
- `tests/steps/ara-2.sh`
- work avatar feature `ara-2`, verification `bash tests/steps/ara-2.sh`, marked passing via verify-feature after review.
- docs/ARCHITECTURE.md §3: the plan stage.

### Task 3: real run through plan (includes the deferred hardening replay, R31)
- Use a fresh `ARA_WORKSPACE=$(mktemp -d)`. Topic "remote work and employee wellbeing", 2015–2024, live OpenAlex and Crossref, no identity sent.
- Follow /paper from new to plan. The implementer STOPS at each approval point. The controller runs `stage.sh approve --yes` there in the controller's own shell, labelled SIMULATED.
  - The research approval must run the live recheck and pass.
- Add to `docs/notes/real-run-1.6.md`, section "Replay after hardening": PRISMA numbers, recheck outcome, defects.
- Add `docs/notes/real-run-2.md`: the outline, the gate output and any defects.
- Fix real defects found, with tests, in this task.
