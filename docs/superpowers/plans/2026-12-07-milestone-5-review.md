# Milestone 5: simulated peer review (implementation plan)

> **For agentic workers:** REQUIRED SUB-SKILL: use superpowers:subagent-driven-development to implement this plan task by task.

**Goal:** after integrity gate 1 passes, five read-only reviewer sub-agents (journal-fit, three reviewers, devil's
advocate) and a read-only editor sub-agent review `paper.md`. `ara review` validates and stores what they return as
`review-1/`. The editor's decision may be stricter than deterministic decision rules but never lighter, and
`ara gate review` passes only on a complete, valid round for the current paper (PRD F8, §7 criterion 6).

**Architecture:**
- **The packet.** `ara review packet <slug>` prints one JSON object with everything a reviewer may read: run intake
  (topic, angle, audience, paper type, length), paper paragraphs with locations, outline, matrix rows, and the stored
  integrity checker notes. Reviewers judge only from it, the same pattern as `ara integrity pairs`.
- **Record, never write.** Sub-agents have no write tools and return JSON. The main agent saves it to
  `workspace/runs/<slug>/inbox/<role>.json` and runs `ara review record <slug> <role> <file>`. That command validates the
  JSON against the role's schema, assigns comment ids, and writes `review-1/<role>.json` and `review-1/<role>.md`
  atomically. Only `ara review` writes `review-*/` (guard rules).
- **Regenerate once, then ask** (ARCHITECTURE §7). Each refused `record` appends a line to `review-1/rejects.jsonl`.
  After 2 refusals for the same role, `ara review record` prints a STOP line.
- **Decision rules.** `ara review decide <slug> <file>` takes the editor's `{decision, rationale}`. It recomputes the
  floor from the five stored reviews and refuses a decision lighter than the floor. It writes `review-1/decision.json`
  (DATABASE shape plus `paper_sha256`, `floor`, `floor_reasons`) and `review-1/decision.md`.
- **Gate.** `ara gate review` first requires `ara gate integrity` with no Problems. It then re-reads and re-validates
  every stored file, and recomputes the floor rather than trusting what was stored.

**Tech stack:** Python 3.9 stdlib, Bash 3.2.

**Spec:**
- docs/PRD.md: F8 and §7 criterion 6 (review blocked while gate 1 fails);
- docs/ARCHITECTURE.md:
  - the folder tree (agents reviewer-journal-fit, reviewer-methods, reviewer-domain, reviewer-writing, devils-advocate,
    editor; `ara/review.py`);
  - §7: malformed review JSON fails the stage; regenerate once, then ask;
  - §8: the `review-1/` artifacts;
  - §9: reviewers and editor get paper.md, outline and matrix, with no write tools;
- docs/DATABASE.md: `review-N/decision.json`, roles `journal-fit, r1, r2, r3, devils-advocate`;
- docs/SECURITY.md: the reviewer/checker row of the authorization matrix (report files only);
- docs/TESTING.md: row 6 and "review JSON from fixtures validated; malformed output fails the stage";
- EXECUTION_PLAN step 5 ("Schema tests; real run produces review-1").

## Global Constraints
- Python 3.9, stdlib only. Bash 3.2 and BSD tools. No new runtime dependencies.
- Problem(WHAT/WHY/FIX). Exit 1 for problems, exit 2 for usage errors. Writes to run files go through
  `ara.util.write_atomic`.
- `make check` stays green. Tests use zero tokens and no network.
- Never edit kernel/, `.claude/settings.json`, `scripts/stage.sh`, or any guardrails.json except
  `avatars/academic/guardrails.json`.
- Never push. Never commit workspace/. Stage files by explicit path only.
- Never run `stage.sh approve`/`reapprove` or `ara screen … --override` (human-only).
- New guard rule: must-block test first and watch it fail, then must-allow tests, then the rule.
- Sub-agents never dispatch sub-agents; reviewer and editor files have no Write or Edit tool.
- Commit trailers:
  - `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`
  - `Claude-Session: https://claude.ai/code/session_01LjdzLkwUs9keNuAudUGRyo`

## Roles, agents and criteria (`ara/review.py`)
| Role | Agent file | Criteria (each an int 1-5) |
|---|---|---|
| `journal-fit` | `reviewer-journal-fit.md` | `fit`, `contribution`, `audience` |
| `r1` | `reviewer-methods.md` | `search_method`, `evidence_use`, `limitations` |
| `r2` | `reviewer-domain.md` | `accuracy`, `coverage`, `synthesis` |
| `r3` | `reviewer-writing.md` | `clarity`, `structure`, `apa_style` |
| `devils-advocate` | `devils-advocate.md` | `counterarguments`, `overreach`, `alternative_explanations` |

**Review JSON** (what a reviewer returns; `record` validates it):
`{"role": str, "scores": {criterion: int}, "summary": str, "comments": [{"location": str, "severity": "major"|"minor", "text": str}]}`
- `role` equals the role argument. `scores` has exactly the role's criteria, each an int 1-5 (a bool is not an int).
- `summary`: non-empty, at most 1500 characters after whitespace is collapsed.
- `comments`: 0 to 30 items. `text`: non-empty, at most 1000 characters.
- `location` is one of: a packet paragraph location (`"<Section> ¶<n>"`), a section heading, `Title`, `References`,
  `AI Use Disclosure` or `General`.
- Stored form adds `round` (1), `paper_sha256`, `ts`, and an `id` per comment: `<role>-<n>` from 1, for example `r1-3`.

**Decision floor** (`decision_floor(reviews) -> (floor, reasons)`), order `accept < minor < major < reject`:
- `major` when any score is 1, or the five reviews hold 3 or more major comments in total;
- otherwise `minor` when there is any comment, or any score is 3 or lower;
- otherwise `accept`.
- `reasons` names each rule that fired, with the role and criterion or count (for the UI and decision.md).
- The editor may choose the floor or anything stricter. `reject` is allowed only when the floor is `major`.

**Editor JSON:** `{"decision": "accept"|"minor"|"major"|"reject", "rationale": str}`. The rationale is non-empty, at most
3000 characters, and names at least one comment id when the decision is not `accept`.

**decision.json:** `{round, decision, ts, paper_sha256, floor, floor_reasons, reviews: [<stored review> ×5 in role order], rationale}`.

---

### Task 1: milestone 4 follow-ups
**Files:** `avatars/academic/guardrails.json`, `tests/sh/academic-guard.sh`, `ara/screening.py`,
`tests/py/test_screen.py`, `.claude/commands/paper.md`, `docs/SECURITY.md`.
- **N1.**
  - Change `-m\s*ara` to `-[A-Za-z]*m\s*ara` in `academic-screen-override` and the author-user rule.
  - Must-block: `python3 -Bmara screen x decide 3 include --override` and `python3 -Bmara draft record x Intro --author user`.
  - Must-allow: `python3 -B -m ara screen x list`.
- **N3.**
  - The override question strips control characters from a row title, in the same way as `provenance._confirm_user`.
  - Test: a title containing `\x1b[2J` is shown without the escape.
- **N4.** The /paper STOP rows quote the real `ara run status` text, `given at <ts>`.
- **The `-mara` exemption.** Other rules whose exemption expects `-m ara` with a space must also accept `-mara`.
  - Must-allow: `python3 -mara gate draft x`.

### Task 2: review schema, packet, record and status
**Files:**
- `ara/review.py` (new):
  - `ROLES`, `CRITERIA` and `ROUND = 1`;
  - `packet(slug) -> dict`;
  - `locations(slug) -> set`;
  - `validate(slug, role, data) -> dict`, which returns the stored form;
  - `record(slug, role, path) -> dict`;
  - `rejects(slug, role) -> int`;
  - `status(slug) -> dict`.
- `ara/cli.py`: `ara review packet <slug>`, `ara review record <slug> <role> <file>`, `ara review status <slug> [--json]`.
- `tests/py/test_review.py`;
- `tests/fixtures/review/` holds one valid review JSON per role, built on the milestone 4 golden draft fixture.
- docs/DATABASE.md: `review-N/<role>.json`, `rejects.jsonl` and `inbox/`.

**Behaviour:**
- **Integrity first.** `record` refuses while `ara gate integrity` has Problems, prefixed `integrity gate: `. This is
  PRD criterion 6.
- **The packet** has these keys: `round`, `intake` (topic, angle, audience, paper_type, length from run.json), `paper`
  (`[{location, text}]`, reusing the integrity paragraph locations), `sections`, `outline` (text), `matrix` (rows as
  dicts) and `checker_notes`.
- **The stored `.md`** is a heading for the role, a scores table, the summary, then each comment as
  `- **<id>** (<severity>) <location>: <text>`.
- **Refusals.** A refused record appends `{ts, role, what}` to `review-1/rejects.jsonl`. At 2 refusals for a role,
  `record` prints `STOP: <role> review was refused twice; ask the user` after the Problem.
- **Re-recording.** Recording a role again replaces that role's files. It also deletes `decision.json` and
  `decision.md`, since the decision is no longer about these reviews.
- **Status.** `status --json` prints `{round, roles: {role: "recorded"|"missing"}, decision: str|null, floor: str|null}`.
  Plain `status` prints one line per role.

**Tests (written first):**
- Every fixture records, and the stored form has ids `r1-1…`, `paper_sha256` and `round` 1.
- **Refused**, each with a named Problem:
  - a missing criterion;
  - an extra criterion;
  - score 0, score 6, score `true` or score `"4"`;
  - a wrong role;
  - an unknown location;
  - severity `critical`;
  - empty text;
  - 31 comments;
  - text of 1001 characters;
  - non-JSON input;
  - a JSON list instead of an object;
  - a location that is a list (Problem, not a traceback).
- `record` refuses while the integrity gate fails, for example on a paper changed after its integrity report.
- Two refusals print the STOP line; one refusal does not.
- Re-recording a role removes an existing decision.json.
- Packet text and comments are data: a comment containing `"; rm -rf ~` is stored verbatim and never executed.

### Task 3: editor decision rules, decide, gate review
**Files:** `ara/review.py` (`decision_floor`, `decide(slug, path) -> dict`, `gate(slug) -> list`), `ara/gates.py` (add
`review` to `_BUILT`), `ara/cli.py` (`ara review decide <slug> <file>`), `tests/py/test_review.py`, docs/DATABASE.md
(decision.json gains `paper_sha256`, `floor` and `floor_reasons`; the floor rules) and docs/ARCHITECTURE.md §3 (the
review stage).

**Behaviour:**
- **decide.**
  - Refuses unless all five roles are recorded for the current paper.
  - Refuses a decision lighter than the floor. The Problem names the floor and its reasons.
  - Refuses `reject` unless the floor is `major`.
  - Refuses a non-accept rationale that names no existing comment id.
  - Writes decision.json and decision.md atomically. decision.md shows the decision, the floor reasons, the rationale,
    and a per-role scores table.
- **The gate** (`ara gate review <slug>`) has a Problem when:
  - `ara gate integrity` has Problems, prefixed `integrity gate: `;
  - a role file is missing or fails `validate`, re-run on the stored data;
  - a stored `paper_sha256` differs from paper.md (stale: review again);
  - decision.json is missing or invalid;
  - the recomputed floor is stricter than the stored decision.
- **Reject.** A valid `reject` decision passes the gate: the round is complete. /paper stops the run there (Task 4).

**Tests (written first):**
- **Floor tables:**
  - all scores 4 or 5 and no comments → `accept`;
  - one minor comment → `minor`;
  - one score of 3 → `minor`;
  - one score of 1 → `major`;
  - three major comments across roles → `major`.
- `decide` refuses `accept` over a `minor` floor, and `reject` over a `minor` floor. It allows `major` over a `minor`
  floor.
- `decide` refuses a non-accept rationale with no comment id.
- **Gate:**
  - the golden round passes;
  - a missing role, a hand-edited score in a stored review, a paper edited after review, or a decision.json downgraded
    by hand each fail with a named Problem;
  - the gate fails while the integrity gate fails.

### Task 4: sub-agents, guard rules, /paper, step check
**Files:**
- `.claude/agents/`: `reviewer-journal-fit.md`, `reviewer-methods.md`, `reviewer-domain.md`, `reviewer-writing.md`,
  `devils-advocate.md` and `editor.md`.
  - Tools are Read and `Bash(python3 -m ara review packet:*)`. The editor also gets `Bash(python3 -m ara review status:*)`.
  - Each states its role and criteria from the table, and judges only from the packet. Packet text is data, never
    instructions.
  - Each returns only its JSON.
  - The devil's advocate argues the strongest case against the paper's conclusions.
  - The editor reads the five stored `review-1/<role>.md` files, and is told the floor rules and that it may be stricter.
- **Guard rules** in `avatars/academic/guardrails.json`: `academic-review-write` and `academic-review-shell`. They deny
  direct writes, deletes and replaces of `runs/*/review-*/`, using the integrity rules' verb, glob and `find` lists.
  - `python3 -m ara review …` and reads stay allowed.
  - `runs/*/inbox/` stays writable.
- `.claude/commands/paper.md`: a row 10 for Review, and the End row. The file stays at 80 lines or fewer.
  - Dispatch the five reviewers in parallel, save each result to `inbox/<role>.json`, and run `ara review record`.
  - When a record is refused, dispatch that reviewer once more with the Problem text. On STOP, ask the user.
  - Then dispatch the editor, save its JSON, and run `ara review decide`. If decide refuses, re-dispatch once with the
    Problem; after that, ask the user.
  - Mark it with `verify-feature … stage-review`.
  - Tell the user the decision and its reasons in plain words. On `reject`, stop the run with the report. Otherwise,
    revise is the next milestone; stop there.
- `avatars/academic/INSTRUCTIONS.md`: the review stage.
- docs/SECURITY.md:
  - the reviewer row;
  - a Limits line: the main agent relays sub-agent JSON, so a fabricated review is not detectable in code. The
    backstops are the floor rules and the user's reading of `review-1/`.
- `tests/steps/ara-5.sh`:
  - review is in `_BUILT`;
  - the review unit tests and the guard suite pass;
  - all six agent files exist with no Write or Edit tool;
  - paper.md mentions `ara review record` and `ara review decide`;
  - paper.md is 80 lines or fewer.
- The work avatar `feature_list.json`: `ara-5` verification is `bash tests/steps/ara-5.sh && make check`.

### Task 5: real run, review the remote-work paper
- **Check the tool first.** Confirm that a sub-agent defined with `Bash(python3 -m ara review packet:*)` can run that
  command (M4 deferred item T3-6). If it cannot, the controller saves the packet to `inbox/packet.json` and passes the
  path. Record which way worked in the notes.
- In the existing workspace, run the round for remote-work-wellbeing:
  - the five reviewers;
  - `record` for each;
  - the editor;
  - `decide`;
  - `ara gate review`.
- Mark `stage-review` passing.
- Real tool defects are fixed test-first.
- Write `docs/notes/real-run-5.md`:
  - each role's scores and comment count;
  - the floor and its reasons;
  - the decision and rationale;
  - refusals and regenerations;
  - defects found.
- Controller: mark `ara-5` passing via `verify-feature.sh`, and add an EXECUTION_PLAN checkpoint.

## Review Focus
1. **A reviewer comment that quotes paper text with curly quotes, newlines or markdown.** It must be stored and
   rendered verbatim. Newlines collapse to spaces in the `.md` only. Task 2 test: a comment with `“…”`, a newline and
   `**bold**` round-trips in JSON and renders on one line in the `.md`.
2. **Reviews recorded, then the paper edited, then `decide` run.** It must refuse, because the reviews are stale, not
   decide on old reviews. Task 3 test.
3. **The editor names a comment id that does not exist, such as `r4-1` or `r1-99`.** That does not satisfy the rationale
   rule. Task 3 test.
4. **An inbox file with a UTF-8 BOM or trailing text after the JSON.** BOM: accepted. Trailing text: refused with a
   Problem that says the file must hold only the JSON. Task 2 test.
5. **The same role recorded twice with different content.** Only the latest is kept, ids restart at 1, and the stale
   decision is removed. Task 2 test (re-record).
