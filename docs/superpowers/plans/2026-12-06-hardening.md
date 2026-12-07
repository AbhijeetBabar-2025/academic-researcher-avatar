# Hardening after the milestone-1 final review: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task by task.

**Goal:** close the items the final review parked (N-C1 and N-I1 to N-I4, plus minors), then replay the real run under the hardened approval.

**Architecture:** trust sits in the human's `scripts/stage.sh approve`, which already runs the gate in strict mode (R28). This plan adds three things to it: re-verification against live Crossref, a check that the code is clean, and a human confirmation of earlier approvals. Guard rules stay the floor.

**Tech stack:** Python 3.9 stdlib, Bash 3.2, jq.

**Spec:** docs/PRD.md, ARCHITECTURE.md, DATABASE.md and SECURITY.md. The ledger of the previous plan holds the rulings: `.superpowers/sdd/2026-12-06-foundation-and-research/progress.md` (R28–R34).

## Global Constraints
- Python 3.9, stdlib only. pypdf only inside the pdf adapter.
- Bash 3.2 and BSD tools. No `sed -i` in tests.
- Problem(what, why, fix) with WHAT/WHY/FIX on stderr. Exit 1 for problems, exit 2 for usage errors.
- `make check` stays green. Tests use zero tokens and no network (fixtures only).
- Never edit kernel/, `.claude/settings.json`, or any avatar's guardrails.json except `avatars/academic/guardrails.json`.
- Never push. Never commit workspace/ or .venv/. The research-assistant project is read-only.
- Every guard rule gets must-block and must-allow tests, written first.
- Commit trailers:
  - `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`
  - `Claude-Session: https://claude.ai/code/session_01LjdzLkwUs9keNuAudUGRyo`

## Review Focus
1. A forged library record (source "crossref", fields edited) must be refused at `stage.sh approve`.
2. A forged earlier approval must be visible to the human before they approve the next stage.
3. Ordinary agent work must not be blocked into workarounds: using templates and recovering from damaged source text.

---

### Task 1: Approval re-verifies against Crossref and refuses on a dirty tree (N-C1)
**Files:** `scripts/stage.sh`, `ara/verify_live.py` (new), `ara/cli.py`, `tests/py/test_verify_live.py`, `tests/sh/stage-guard.sh` or a new `tests/sh/stage-approve.sh`, DATABASE, SECURITY.

**Produces:**
- `python3 -m ara recheck <slug>`. For every included DOI it fetches Crossref live (through the existing adapter) and compares the result with the library record. Compared fields: type, title, journal, volume, issue, pages, year, authors, retracted. Each mismatch is a Problem that names the field.
- For DOIs whose matrix says `evidence_from=abstract`, it also re-fetches the abstract from OpenAlex and compares it with the stored abstract after `evidence.normalise`.
- A network failure is a Problem. It fails closed: the user can retry, and there is no skip flag.

**`stage.sh approve` and `reapprove` behaviour:**
1. Refuse if `git status --porcelain -- ara scripts kernel templates .claude avatars` is not empty. The message lists the files and tells the user to review and commit, or restore, them.
2. Print every earlier approval for the run (name, ts, note) and ask `Confirm these earlier approvals are yours [y/N]`. A non-tty without `--yes` is refused.
3. Run the strict gate, then `ara recheck` for the approvals `research` and `finalize`.
4. Only then write the approval.

**Tests:** recheck against fixtures with:
- an edited title, which must fail;
- an edited author, which must fail;
- a changed abstract, which must fail;
- a matching record, which must pass;
- a network error, which must fail.

Also:
- stage.sh refuses on a dirty tree, tested in a temp git repo copy;
- non-tty without `--yes` is refused;
- `--yes` passes.

Fixtures are fine in tests through `ARA_FIXTURES`. Strict mode still rejects fixture-*sourced records*, but the recheck fetch itself may read fixtures when ARA_FIXTURES is set in the test process. Document that stage.sh unsets ARA_FIXTURES.

### Task 2: Follow-ups an agent hits in normal runs (N-I3, N-I4, N-I2, minors)
- **N-I3 templates.** Add `python3 -m ara template <rq-brief|brief> <slug>`. It writes the template into the run and refuses to overwrite.
  - paper.md and the gates' FIX text (gates.py ~53, ~217) use it.
  - Test: `cp templates/…` stays denied.
  - Test: `ara template` is allowed and works.
- **N-I4 recovery.** `corpus scan` re-extracts a recorded, non-duplicate PDF whose text file is missing, and writes the manifest entry. The FIX texts in evidence.py and corpus.py describe that path. Test: delete the text, then scan, and the quotes pass again.
- **N-I2 regex coverage.**
  - academic-code-shell path words use `(?i:…)`.
  - The `cd` branch also matches absolute paths ending in `/ara`, `/scripts` and so on.
  - academic-drafts-readonly (Edit/Write) matches case-insensitively.
  - Tests both ways.
- **Minors:**
  - `ara search --out` may only write inside `workspace/library/raw/` or a run's `raw/`; anything else is a Problem.
  - Update the `SCAN_NO_TEXT` FIX text.
  - Add `python3 -m ara run repin <slug>`, which rewrites the pinned verification commands for the current workspace, and use it in the unpinned WARNING.
- **N-I1 docs.** ARCHITECTURE §3 and INSTRUCTIONS say an agent-run `verify-feature.sh` is advisory: approvals are the trust point, and later gates check approvals, not feature states. Add a line to SECURITY's threat table.

### Task 3: Replay the real run under the hardened approval (R31)
- Use a fresh `ARA_WORKSPACE=$(mktemp -d)`. Live OpenAlex and Crossref only, with no identity sent. Topic "remote work and employee wellbeing", 2015–2024.
- Follow `/paper` from new to research, using `ara template`. Screen records without abstracts on title (never NO_ACCESS for that reason).
- The implementer STOPS at each approval point and reports. The controller runs `stage.sh approve --yes`, labelled SIMULATED.
- At `research`, the approval must run the live recheck and pass.
- Record in `docs/notes/real-run-1.6.md` a "Replay after hardening" section with the commands, PRISMA numbers, recheck outcome and defects.
- Real defects found are fixed with tests in this task.
