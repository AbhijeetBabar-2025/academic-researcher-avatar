# Milestone 6: Revise Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** after the round-1 editor decision, the main agent revises `paper.md` and answers every review comment;
`ara` computes the paragraph delta, runs at most one re-review round (the same five roles and schema), freezes the
content when round 2 is still major, and passes the run only through integrity gate 2 with zero regressions
(PRD F9, flow §6, §7 criterion 6).

**Architecture:**
- **Rounds.** `review-N/` for N = 1 or 2, same roles, schema, floor and editor rules. `ara review decide` also writes
  `review-N/paper.md`, a copy of the paper it decided on (inside `review-*/`, so the existing guard rule protects it).
  Every delta and freeze check compares against that copy, so both are deterministic.
- **JSON in, ara renders.** As in M5: the main agent writes `inbox/response-N.json`.
  `ara revise respond <slug> <file>` validates it, computes the delta, and writes four files atomically:
  `response-N.json`, `response-N.md`, `delta-N.json` and `delta-N.md`. The model never writes the delta.
- **State is derived from files, not stored.** `revise.state(slug)` derives the round, `loops {revisions, frozen}` and
  the next step from the files present. `run.json` is not written (see Decisions).
- **Gate 2 reuses M4.** `ara integrity <slug> --final` runs `integrity.run_checks` on the revised paper and writes
  `integrity-2.json`/`.md`. `ara gate revise` re-validates everything: rounds, responses, deltas, freeze and gate 2.
- **Method paragraph.** `ara method <slug>` renders a factual paragraph from run data. The drafter pastes it with a
  `<!-- ara:method -->` marker. The draft and integrity checks exempt that paragraph only while its text equals a fresh
  render.

**Tech Stack:** Python 3.9 stdlib (`difflib` for the delta), Bash 3.2, jq for guard tests.

**Spec:**
- docs/EXECUTION_PLAN.md step 6 ("Loop-cap and freeze tests; real run") and the Step 5 checkpoint;
- docs/PRD.md F9 and the §6 flow:
  - accept → G2;
  - minor/major → revise → re-review;
  - still major → frozen final revise → G2;
  - accept/minor → G2;
  - reject → stop;
  - G2 FAIL → frozen fix;
- docs/ARCHITECTURE.md:
  - §7 "Revision loops reach 2 → Freeze content; go to final revise and gate 2";
  - §8 revise artifacts `response-1.md`, `delta-1.md` (and `-2`), and `integrity-1` (and `-2`);
- docs/DATABASE.md `run.json loops`, stage features, `review-N/decision.json`, `provenance.jsonl`;
- docs/SECURITY.md review row and authorization matrix;
- docs/TESTING.md row 6.

## Global Constraints
- Python 3.9+ stdlib only, with no new runtime dependencies.
- Bash 3.2 and BSD tools.
- Never edit `kernel/`, `.claude/settings.json`, `scripts/stage.sh`, or any `guardrails.json` except
  `avatars/academic/guardrails.json`.
- New guard rules are written test-first: a must-block test (watch it fail), then must-allow tests, then the rule.
- Error messages use `Problem(WHAT/WHY/FIX)`. Exit 1 for problems, exit 2 for usage errors.
- Writes are atomic (`ara.util.write_atomic`), except append-only logs.
- The workspace is gitignored, and no run data is ever committed. Stage files by explicit path only. Never push.
- Agents write only to `inbox/`. Only `ara` writes stage outputs (`review-*/`, `response-*`, `delta-*`, `integrity-*`).
- No detector-evasion features. The AI-use disclosure is always on.
- Human-only actions are never reachable by the agent. Never run `stage.sh approve/reapprove`, `--author user` or
  `ara screen … --override`.
- `make check` must stay green. Tests use zero tokens and no network.
- Keep files under about 400 lines; split them otherwise.
- Sub-agents never dispatch sub-agents. Reviewer and editor files keep exactly `tools: Read`.
- Commit trailers:
  - `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`
  - `Claude-Session: https://claude.ai/code/session_01LjdzLkwUs9keNuAudUGRyo`

## Decisions (rulings on spec gaps; build to them)
- **D1. Loops are derived, and `run.json` is not written.** `run.json` is an input of the research, plan and finalize
  approvals: `stage.sh` hashes its raw bytes and `gates._approval_problem` compares them. Writing `loops` would make
  every approval stale, and `stage.sh` must not change. So `revise.loops(slug)` computes the loops:
  - `revisions` = the number of recorded `response-N.json` files (0 to 2);
  - `frozen` = the round-2 decision is `major`.

  `ara revise status --json` reports them under `loops`. docs/DATABASE.md is updated so the `run.json` field reads
  "intake default; the live values come from `ara revise status`".
- **D2. Transitions.**
  - Round 1 `accept` → gate 2.
  - Round 1 `minor` or `major` → revise 1 → round 2.
  - Round 2 `accept` or `minor` → gate 2, with no response-2 (PRD flow: "RR -- accept/minor --> G2").
  - Round 2 `major` → frozen, response-2 → gate 2.
  - `reject` in any round → the run ends.
  - No round 3 exists: `record` refuses with "loop cap".
- **D3. The freeze rule (deterministic).** It compares the current paper with the last reviewed copy
  (`review-K/paper.md`). Per section, in order:
  - the same number of paragraphs;
  - per paragraph, the same sorted quote-link ids;
  - per paragraph, the same set of cited DOIs (resolved through `apa.cite_keys`, so fixing a citation's form passes);
  - per paragraph, the same multiset of `integrity.number_tokens`;
  - the method paragraph stays marked.

  Why: in this system a claim is anchored by its paragraph, its quote links, its citations and its numbers. Wording,
  the title, citation form and format can change, but no anchor can appear, disappear or move. The rule applies to
  response-2 and to every edit after the final decision, including gate 2 fixes after an `accept` (PRD "G2 FAIL → FZ"),
  so a claim no reviewer saw cannot reach export. Its limit: a new uncited sentence inside a paragraph is not caught.
  The SECURITY Limits line says so.
- **D4. Every `declined` entry needs a reason**, not only major ones. That is stricter than the ruling and covers it.
  Every `changed` entry needs a note of what changed.
- **D5. No human approval in revise.** `run.APPROVALS` and the PRD flow have none between review and H4 (finalize).
- **D6. Integrity gate 1 after a revision.** When `paper.md` has moved on, gate 1 checks `integrity-1.json` against
  `review-1/paper.md`:
  - the report is PASS;
  - its `paper_sha256` equals the copy and the review-1 decision;
  - its inputs are current.

  It skips the fresh re-run, because gate 2 re-runs the checks on the current paper. Otherwise its behaviour is
  unchanged.

## Data shapes
- **Response JSON** (`inbox/response-N.json`, written by the main agent):
  `{"round": N, "entries": [{"id": "r1-3", "action": "changed", "locations": ["Discussion ¶2"], "text": "..."}, {"id": "r2-1", "action": "declined", "text": "<reason>"}]}`.
  - Exact keys per action.
  - `text`: non-empty, at most 1000 characters.
  - `locations`: 1 to 10, each from `review.locations(slug)` on the current paper.
- **Stored `response-N.json`** adds:
  - `ts`;
  - `paper_before_sha256` (`review-N/paper.md`);
  - `paper_after_sha256`;
  - per entry, `role`, `severity` and `comment` (the comment's location and text, copied from review-N).
- **`delta-N.json`:** `{round, before_sha256, after_sha256, changes: [...]}`.
  - Each change is `{section, kind: changed|added|removed, before: "<S> ¶i"|null, after: "<S> ¶j"|null, before_text,
    after_text, comment_ids: [...]}`.
  - `section` is a section name or `Title`.
  - `comment_ids` are the response ids whose `locations` name `after`, or name the section heading.
- **`review-N/paper.md`:** a byte copy of `paper.md` with sha256 = `decision.json` `paper_sha256`.
- **`revise.state(slug)`:** `{round, decision, loops: {revisions, frozen}, next, paths}`.
  - `next` is one of `review`, `start`, `respond`, `integrity-2`, `done` or `stopped`.
  - `paths` holds the absolute paths of the review dir, the packet, the response, the delta and integrity-2.

---

### Task 1: milestone 5 parked items, and the decision.py split

**Files:**
- Create: `ara/decision.py`, `tests/py/test_decision.py`
- Modify: `ara/review.py`, `ara/gates.py`, `ara/cli.py`, `tests/py/test_review.py`, `tests/steps/ara-5.sh`,
  `docs/EXECUTION_PLAN.md`, `docs/notes/real-run-5.md`

**Interfaces:**
- Produces:
  - `decision.py`: `DECISIONS`, `LABELS`, `MAJOR_COMMENTS`, `decision_floor(reviews) -> (str, list)`,
    `decide(slug, path) -> dict`, `gate(slug) -> list`, `decision_markdown(d) -> str`;
  - `decided.rejected(slug) -> Problem | None` (a valid `decision.json` with `reject` in any `review-*`);
  - `review.status(slug)` gains `dir` and `packet` (absolute paths).

- [ ] **Step 1: Move, with no behaviour change.**
  - `decision_floor`, `_check_review`, `_check_choice`, `_ids`, `_same`, `decision_markdown`, `decide`, `gate` and
    their constants move to `ara/decision.py`. `gates.gate_review` and `cmd_review decide` call `decision`.
  - The decide, gate and floor tests (`test_golden_round_floor_is_minor` onward, and `FloorTest`) move to
    `tests/py/test_decision.py` unchanged, except that `mock.patch.object(review, "write_atomic")` becomes `decision`.
  - `ara-5.sh` runs `tests.py.test_review tests.py.test_decision`.
  - Run `python3 -m unittest tests.py.test_review tests.py.test_decision -v`. Expected: the same test count as
    before, all PASS.
- [ ] **Step 2: Write the failing tests.**
  - `test_status_prints_folder_and_packet`: plain output has `folder: <abs review-1>` and `packet: <abs
    inbox/packet.json>`; `--json` has `dir` and `packet`.
  - `test_tab_and_cr_become_spaces_in_markdown`: a rationale `"a\tb\rc"` renders `a b c` in decision.md, and an
    `\x1b` is still dropped.
  - `test_reject_ends_the_run`, after a valid `reject`:
    - `gates.run_gate("revise")` and `gates.run_gate("finalize")` each return exactly one Problem whose what contains
      `ended` and `reject`;
    - `review.record` and `decision.decide` raise the same Problem;
    - `rejects.jsonl` is unchanged.
- [ ] **Step 3: Run them.** Expected: FAIL (no `dir` key, `ab c`, an unbuilt-gate message).
- [ ] **Step 4: Implement.**
  - In `_shown`, map `\t` and `\r` to a space before the control strip.
  - `status` adds the paths, and `cmd_review` prints them.
  - `rejected` gives the Problem:
    - WHAT: `run <slug> ended: the editor rejected the paper in round N`;
    - WHY: `a reject decision ends the run (PRD flow: stop with report)`;
    - FIX: `tell the user the reasons in review-N/decision.md; a new attempt is a new run`.
  - `run_gate` returns that Problem first for `revise` and `finalize`. `record` and `decide` raise it.
- [ ] **Step 5: Fix the docs.**
  - EXECUTION_PLAN Step 5 checkpoint: "headless check of scoped-Bash reviewer agents" becomes "first live dispatch of
    the Read-only reviewer and editor agents is pending".
  - real-run-5.md: change "Not tested here" and follow-up 1 to say the same thing.
- [ ] **Step 6: Verify.** Run the two test modules and `make check`. Expected: PASS. `wc -l ara/review.py ara/decision.py`:
  each under 400 lines.
- [ ] **Step 7: Commit** (explicit paths): `refactor(review): move decide and gate to decision.py; M5 parked items`.

### Task 2: the method paragraph from run data

**Files:**
- Create: `ara/method.py`, `tests/py/test_method.py`
- Modify: `ara/paper.py` (marker), `ara/gates.py` (draft rule 6 exemption, method rule), `ara/integrity.py`
  (exemptions), `ara/cli.py` (`ara method <slug>`), `docs/DATABASE.md` (paper.md rule 12)

**Interfaces:**
- Produces:
  - `method.facts(slug) -> dict` with keys `sources` (list), `phrases`, `year_from`, `year_to`, `inclusion`,
    `exclusion`, `prisma` (the `screening` counts dict) and `evidence` (`{"full-text": n, "abstract": n, "none": n}`
    over the included DOIs' matrix rows);
  - `method.render(slug) -> str`, one line;
  - `method.MARK = "ara:method"`;
  - `paper.Paragraph.method: bool`;
  - `method.is_current(slug, para) -> bool`.
- Consumes: `screening` prisma counting (the function `ara prisma` uses), `gates._sections` on rq-brief.md,
  `run.load`, `evidence._matrix_evidence`.

- [ ] **Step 1: Write the failing tests** (`tests/py/test_method.py`, on `make_golden`).
  - `test_render_states_run_facts`: the render contains:
    - `OpenAlex`;
    - every rq-brief search phrase in `*…*`;
    - `from <year_from> to <year_to>`;
    - each inclusion criterion;
    - the identified, duplicates, screened, excluded and included counts, equal to `prisma.json`.
  - `test_render_abstracts_only`: the sentence is `Only the abstracts of the included papers were read; no full text
    was read.`
  - Mixed evidence (2 full-text, 3 abstract, 1 none) renders `The full text was read for 2 of the 6 included papers,
    only the abstract for 3, and 1 was included on its title alone.`
  - All full text renders `The full text of all <n> included papers was read.`
  - `test_render_corpus_origin`: corpus rows add `and <n> PDFs supplied by the author`, and no OpenAlex clause when
    there are no search rows.
  - `test_render_has_no_quotation_marks`: no `"`, `“` or `”`, so the inline-quotation check never fires.
  - `test_marked_paragraph_passes_draft_and_integrity`: paste the render plus `<!-- ara:method -->` into the
    Introduction under `### Method`, then `record_all()`. `gate_draft` has no Problems, and `run_checks` verdict is
    PASS (no NUMBER_IN_QUOTE or PARAGRAPH_CITED failure).
  - `test_marked_paragraph_in_a_middle_section_passes`: the same, in a middle section.
  - `test_edited_method_paragraph_fails`: change one count. `gate_draft` gives a Problem whose what contains
    `method paragraph` and whose FIX names `python3 -m ara method <slug>`. Integrity fails NUMBER_IN_QUOTE.
  - `test_unmarked_copy_gets_no_exemption`: the same text without the marker fails NUMBER_IN_QUOTE.
  - `test_two_method_markers_is_a_problem`.
  - `test_cli_method_prints_paragraph_then_marker`: exit 0; the last line is `<!-- ara:method -->`.
- [ ] **Step 2: Run** `python3 -m unittest tests.py.test_method -v`. Expected: FAIL (no module `ara.method`).
- [ ] **Step 3: Implement.**
  - `render` uses fixed copy, digits for numbers, and joins with `; `. It has no line breaks and no `Method.` run-in
    (the `### Method` heading is the only label, D7):
    `Records were identified by searching OpenAlex with <k> phrases (*p1*; *p2*) for work published from
    <Y1> to <Y2>[, and <c> PDFs supplied by the author]. Inclusion criteria: <…>. Exclusion criteria: <…>. Of <i>
    records identified, <d> duplicates were removed, <s> were screened on title and abstract, <e> were excluded
    (<CODE n, …>), and <n> were included. <evidence sentence>`
  - `paper.parse`: a comment `ara:method` (whitespace allowed) sets `.method` on its paragraph, attaching like a quote
    link. A second marker in the paper is a `paper.problems` entry.
  - Gates: a marked paragraph is exempt from draft rule 6 and from integrity NUMBER_IN_QUOTE and PARAGRAPH_CITED only
    when `is_current`, which compares whitespace-normalised text with a fresh render.
- [ ] **Step 4: Run** the method, paper, gate_draft and integrity test modules. Expected: PASS.
- [ ] **Step 5: Commit:** `feat(method): ara method renders the method paragraph from run data`.

### Task 3: revise round 1 — start, response, delta

**Files:**
- Create: `ara/revise.py`, `ara/delta.py`, `ara/cli_revise.py`, `tests/py/test_revise.py`,
  `tests/fixtures/rounds.py`
- Modify: `ara/decision.py` (`decide` writes `review-N/paper.md`), `ara/cli.py` (register `revise`),
  `docs/DATABASE.md` (response, delta, `review-N/paper.md`), `docs/ARCHITECTURE.md` §8 (`.json` companions)

**Interfaces:**
- Consumes: `decided.rejected`, `decision.decide`, `review.locations`, `integrity.run_checks`, `gates.gate_draft`.
- Produces:
  - `decided.snapshot_path(slug, n) -> str` and `decided.write_snapshot(slug, n) -> str`;
  - `delta.compute(before_text, after_text) -> list[dict]` (the changes, with `comment_ids` empty) and
    `delta.markdown(d) -> str`;
  - `revise.start(slug) -> dict`, `revise.preview(slug) -> dict` (the delta without writing),
    `revise.respond(slug, path) -> dict` and `revise.check_response(slug, n) -> list`;
  - `revise.ready(slug, n) -> list[Problem]`: `check_response`, plus draft gate Problems, plus fresh
    `run_checks` failures;
  - `revise.after_path(slug, n) -> str`: `review-(n+1)/paper.md` if it exists, else `paper.md`;
  - `cli_revise.add_parsers(sub)` and `cli_revise.cmd_revise(args)`: `ara revise start|delta|respond|status`;
  - `fixtures.rounds.decided(slug, decision, scores=None) -> None`: records the five fixture reviews (r1
    `search_method` 1 for a major floor) and decides.

- [ ] **Step 1: Write the failing tests.**
  - `test_decide_writes_the_reviewed_copy`: `review-1/paper.md` bytes equal paper.md.
  - `test_start_backfills_copy_for_m5_rounds`: delete the copy, then `start` restores it. When paper.md changed
    first, `start` refuses, naming `review-1/paper.md`.
  - `test_start_refuses_accept_and_reject`: accept, with a FIX naming `python3 -m ara integrity <slug> --final`;
    reject, with the Task 1 Problem.
  - `test_delta_paragraph_level`:
    - one reworded paragraph gives one `changed`, with before and after both `"<S> ¶2"`;
    - a new paragraph gives `added`;
    - a deleted one gives `removed`;
    - an unchanged paper gives `[]`;
    - a changed quote link alone counts as `changed`.
  - `test_respond_records_every_id`: a full response writes the four files. Each comment id appears once in
    `response-1.md` as `- **r1-1** (major) <loc>: <comment>`, followed by `  - Changed at <locs>: <text>` or
    `  - Declined: <reason>`.
  - Refused, each naming the id or the field:
    - a missing comment id;
    - a duplicate id;
    - an unknown id `r4-1` or `r1-99`;
    - `declined` with empty text;
    - `changed` with no locations;
    - a location not in the paper;
    - `changed` at a location the delta shows unchanged ("claims a change at Results ¶1, but that paragraph is
      unchanged");
    - extra keys;
    - text of 1001 characters;
    - trailing text after the JSON;
    - a list instead of an object;
    - `round` not equal to the current round.
  - `test_respond_refuses_unrecorded_provenance`: an edited section without `ara draft record` gives a Problem
    prefixed `draft gate: `, whose FIX names `ara draft record`.
  - `test_respond_refuses_removed_disclosure`.
  - `test_respond_refuses_new_integrity_failure`: a number not in a quote gives a Problem naming NUMBER_IN_QUOTE.
  - `test_control_characters_in_response_text`: `\x1b[2J`, a tab and a newline render on one line with no escape.
  - `test_delta_md_lists_claiming_ids`: a changed paragraph shows `r1-1, r3-2`. An unclaimed change shows
    `unclaimed`.
- [ ] **Step 2: Run** `python3 -m unittest tests.py.test_revise -v`. Expected: FAIL (no module `ara.revise`).
- [ ] **Step 3: Implement.**
  - `delta.compute`: per section in order, then `Title`, use `difflib.SequenceMatcher(None, a, b, autojunk=False)`
    over `(whitespace-normalised text, tuple(links))` keys. On `replace`, pair the first `min(len)` paragraphs as
    `changed`, and the rest are `added` or `removed`.
  - `respond`:
    - refuses unless `start` has run for round N;
    - refuses unless N is the current revise round;
    - refuses unless no `review-(N+1)/` role is recorded;
    - writes the `.md` files first and the `.json` files last, through `write_atomic`;
    - re-running it before round N+1 starts replaces all four files.
  - `cli_revise.py` keeps cli.py's growth to the registration lines.
- [ ] **Step 4: Run** the revise and decision tests. Expected: PASS.
- [ ] **Step 5: Commit:** `feat(revise): point-by-point response and paragraph delta for round 1`.

### Task 4: review round 2 (re-review)

**Files:**
- Modify: `ara/review.py`, `ara/decision.py`, `ara/integrity.py` (D6 history mode), `tests/py/test_review.py`,
  `tests/py/test_decision.py`, `tests/py/test_integrity.py`

**Interfaces:**
- Consumes: `revise.ready(slug, 1)`, `decided.snapshot_path`.
- Produces:
  - `review.MAX_ROUNDS = 2` (replaces `ROUND`);
  - `review.current_round(slug) -> int`: 2 when `response-1.json` exists, else 1;
  - `review.review_dir(slug, n=None)`;
  - `decision.gate(slug, n=None)`, which checks every existing round when `n` is None;
  - `decided.reviewed_paper(slug, n) -> str`: the copy if it exists, else paper.md;
  - the round-2 packet key `previous`: `{round: 1, comments: [{id, role, severity, location, text}], response:
    [entries], changes: [{after, kind, comment_ids}]}`.

- [ ] **Step 1: Write the failing tests.**
  - `test_round2_packet_has_previous_round`: after a recorded response-1, the packet has `round` 2, and `previous`
    holds every round-1 comment id and response entry. No packet line exceeds `MAX_LINE`.
  - `test_round2_record_and_decide`: reviews are stored in `review-2/` with `round` 2. `decide` writes
    `review-2/decision.json` and `review-2/paper.md`. The editor floor rules are unchanged.
  - `test_round2_record_refuses_stale_response`: when paper.md is edited after `respond`, record refuses, with a
    Problem prefixed `revise round 1: `.
  - `test_loop_cap_no_round_3`: after the round-2 decision, record refuses with what containing `loop cap` and `2`.
  - `test_gate_review_after_revision`: round 1 decided, then paper revised, recorded and responded. `ara gate review`
    passes, with round 1 judged against `review-1/paper.md`.
    - The renamed M5 test `test_gate_paper_edited_after_decide_is_a_revision` replaces
      `test_gate_paper_edited_after_review`. An edit after decide no longer makes round 1 stale; an edit between
      record and decide still does (`test_decide_refuses_stale_reviews` is kept).
  - `test_gate_review_copy_tampered`: a changed `review-1/paper.md` gives a Problem naming it.
  - `test_integrity_gate1_history_mode`: after a revision, `gates.run_gate("integrity")` passes. It fails when
    `integrity-1.json` is removed or its verdict is FAIL.
- [ ] **Step 2: Run** the review, decision and integrity tests. Expected: the new tests FAIL.
- [ ] **Step 3: Implement.**
  - Record's precondition: integrity gate 1 for round 1, and `revise.ready(slug, 1)` for round 2 (a lazy import).
  - The rejects log, the STOP count and comment ids work per round dir.
  - `status` reports the current round.
  - The two reviewer-facing Problem FIX lines name the round.
- [ ] **Step 4: Run** the full Python suite (`make test-py`). Expected: PASS.
- [ ] **Step 5: Commit:** `feat(review): round 2 re-review with the previous round's comments and response`.

### Task 5: loop cap, freeze and revise state

**Files:**
- Modify: `ara/delta.py` (freeze), `ara/revise.py` (state, loops, round-2 response), `ara/cli_revise.py` (status),
  `tests/py/test_revise.py`, `docs/DATABASE.md` (loops: D1; transitions: D2; freeze: D3)

**Interfaces:**
- Produces:
  - `delta.freeze_problems(slug, before_text, after_text) -> list[Problem]`;
  - `revise.loops(slug) -> {"revisions": int, "frozen": bool}`;
  - `revise.state(slug) -> dict` (shape in Data shapes);
  - `revise.final_copy(slug) -> str | None`: the last reviewed `review-K/paper.md` once the final decision exists.

- [ ] **Step 1: Write the failing tests** (built with `fixtures.rounds`).
  - `test_state_walk`, `next` at each point:
    - after decide r1 major: `start`;
    - after start: `respond`;
    - after respond: `review`;
    - after decide r2 major: `start`, with loops `{1, true}`;
    - after respond 2: `integrity-2`, with loops `{2, true}`;
    - r1 accept: `integrity-2`, loops `{0, false}`;
    - r2 minor: `integrity-2`, loops `{1, false}`;
    - reject: `stopped`.
  - `test_loop_cap_revisions_never_exceed_2`: after response-2, `start` refuses with `loop cap`.
  - `test_freeze_allows_wording_and_citation_form`: rewording a sentence, the title, and a narrative citation for a
    parenthetical one of the same DOI each give no Problems.
  - `test_freeze_refuses`, one Problem each, naming the section and the paragraph:
    - an added quote link;
    - a removed citation;
    - a new number;
    - a changed number;
    - a paragraph added;
    - two paragraphs swapped;
    - a paragraph split in two;
    - a method marker removed.
  - `test_round2_major_response_is_frozen`: `respond` for round 2 refuses a non-frozen change, with what starting
    `content is frozen`.
  - `test_cli_revise_status_json`: the keys are `round`, `decision`, `loops`, `next` and `paths`. The plain output
    has a `next:` line with the command to run.
- [ ] **Step 2: Run** `python3 -m unittest tests.py.test_revise -v`. Expected: the new tests FAIL.
- [ ] **Step 3: Implement** to D2 and D3. The freeze FIX reads: `content is frozen after round 2 (ARCHITECTURE §7):
  change only wording, citation form and layout, and keep every number exactly as written; answer comments that need
  new claims or evidence as declined, with the reason` (fix round 2: number formatting is frozen too).
- [ ] **Step 4: Run** the revise tests and `make test-py`. Expected: PASS.
- [ ] **Step 5: Commit:** `feat(revise): loop cap of two rounds and the content freeze`.

### Task 6: integrity gate 2 and the revise stage gate

**Files:**
- Create: `ara/gate2.py`, `tests/py/test_gate2.py`
- Modify: `ara/integrity.py` (report names by `n`; `write`, `gate` and `failures_in_a_row` take `n=1`),
  `ara/gates.py` (`revise` in `_BUILT`), `ara/cli.py` (`ara integrity <slug> --final`), `docs/ARCHITECTURE.md` §3,
  `docs/DATABASE.md` (`integrity-2.json` adds `regressions` and `baseline_sha256`)

**Interfaces:**
- Consumes: `revise.state`, `revise.check_response`, `delta.freeze_problems`, `revise.final_copy`,
  `decision.gate`, `integrity.run_checks`, `integrity.with_draft_problems`.
- Produces:
  - `integrity.names(n) -> (json, md, history)`;
  - `gate2.run_final(slug) -> dict`: the report plus `regressions` (the check ids with `failed == 0` in
    integrity-1.json and `failed > 0` now) and `baseline_sha256`;
  - `gate2.gate_revise(slug) -> list[Problem]`.

- [ ] **Step 1: Write the failing tests.**
  - `test_final_refuses_before_final_decision`: when `next` is `respond`, a Problem names `ara revise respond`.
  - `test_final_pass_writes_integrity_2`: `integrity-2.json` and `.md` exist, the verdict is PASS, `regressions` is
    `[]`, and `integrity-1.json` bytes are unchanged.
  - `test_final_regression_fails`: a broken quote link after the final decision gives FAIL, with `regressions`
    containing `QUOTE_IN_SOURCE` and a "Regressions since gate 1" section in the `.md`.
  - `test_final_refuses_freeze_break_after_accept`: round 1 accept, then a paragraph is added. `--final` refuses with
    no report written.
  - `test_final_stop_after_3`: three FAILs on different papers print the `STOP:` line.
  - `test_gate_revise`:
    - the golden paths pass: r1 accept → G2; r1 major → r2 minor → G2; r1 major → r2 major → response-2 → G2;
    - each of these fails with a named Problem:
      - a missing `integrity-2.json`;
      - paper.md edited after integrity-2;
      - a hand-edited `delta-1.json` (recomputed delta differs);
      - a hand-edited `response-1.md`;
      - a missing response-2 after an r2 major;
      - a run that is rejected (the Task 1 Problem only).
  - `test_export_blocked_while_gate_2_fails` (TESTING row 6): `run_gate("finalize")` stays failing, and
    `run_gate("revise")` fails while integrity-2 is FAIL.
- [ ] **Step 2: Run** `python3 -m unittest tests.py.test_gate2 -v`. Expected: FAIL.
- [ ] **Step 3: Implement.**
  - `gate_revise` collects, in order:
    - the reject Problem (return early);
    - `decision.gate(slug)`;
    - `next` not in (`integrity-2`, `done`): one Problem naming the next command;
    - `check_response` for each required N;
    - freeze of paper.md against `final_copy`;
    - `integrity.gate(slug, 2)`.
  - `--final` blocks on draft gate Problems, as `cmd_integrity` does.
- [ ] **Step 4: Run** `make test-py`. Expected: PASS.
- [ ] **Step 5: Commit:** `feat(gate): integrity gate 2 with zero regressions; ara gate revise`.

### Task 7: agents, guard rules, /paper, step check

**Files:**
- Modify: `avatars/academic/guardrails.json`, `tests/sh/academic-guard.sh`, the five reviewer agents and
  `.claude/agents/editor.md`, `.claude/commands/paper.md`, `avatars/academic/INSTRUCTIONS.md`, `docs/SECURITY.md`
- Create: `tests/steps/ara-6.sh`

- [ ] **Step 1: Write the must-block guard tests** and watch them fail:
  - Write to `workspace/runs/x/response-1.md`;
  - Edit of `workspace/runs/x/delta-1.json`;
  - `echo > workspace/runs/x/delta-2.md`;
  - `rm workspace/runs/x/response-1.json`;
  - `cp a workspace/runs/x/response-2.json`.

  Pin the existing rules with must-block tests: Write to `workspace/runs/x/integrity-2.json`, and Write to
  `workspace/runs/x/review-2/paper.md`.
- [ ] **Step 2: Write the must-allow tests:**
  - Write to `workspace/runs/x/inbox/response-1.json`;
  - Edit of `workspace/runs/x/paper.md`;
  - `python3 -m ara revise respond x workspace/runs/x/inbox/response-1.json`;
  - `python3 -mara revise status x`;
  - `cat workspace/runs/x/delta-1.md`;
  - `python3 -m ara integrity x --final`.
- [ ] **Step 3: Add `academic-revise-write` and `academic-revise-shell`.** Path
  `(?i)(?:^|/)runs/[^/]+/(?:response|delta)-[^/]*$`, with the review-shell verb, glob and `find` lists. Run
  `bash tests/sh/academic-guard.sh`. Expected: 0 failures.
- [ ] **Step 4: Agents.**
  - Each reviewer: "In round 2 the packet has `previous`: judge whether each earlier comment was answered (see the
    response and changes), and comment on any that were not". The schema is unchanged.
  - Editor: reads `review-N/<role>.md`, and in round 2 also `response-1.md`.
  - `tools: Read` is unchanged.
- [ ] **Step 5: /paper.**
  - Row 10 names `review-N`.
  - Row 11 Revise:
    - `ara revise start`;
    - edit paper.md;
    - `ara method <slug>` for a Method paragraph, under `### Method` in the first section;
    - `ara draft record` per edited section, never for a section whose last author is `user` (decline those
      comments, with the reason "user-written; the user decides");
    - write `inbox/response-N.json` with the Write tool;
    - `ara revise respond`.
  - Row 12 Re-review: row 10 for round 2.
  - Row 13 Final:
    - `ara integrity <slug> --final`; on FAIL, a frozen fix; on `STOP:`, ask;
    - gate `ara gate revise`;
    - End: `verify-feature … stage-revise`; tell the user the outcome and the `response-N.md` and `delta-N.md`
      paths; stop (finalize is M7).
  - `ara revise status <slug>` resumes a session.
  - The file stays at 80 lines or fewer.
- [ ] **Step 6: INSTRUCTIONS.md** gets the revise stage, and the stage list replaces "revise comes in the next
  milestone". **SECURITY:** the review row covers response, delta and `review-N/paper.md`. Its Limits add the D3
  residual and "the main agent writes the response; the delta check proves each claimed change exists, not that it
  answers the comment; round-2 reviewers and the user judge that".
- [ ] **Step 7: `tests/steps/ara-6.sh`** (modelled on ara-5.sh) checks that:
  - `revise` is in `_BUILT`;
  - the unit modules pass: test_revise, test_gate2, test_method, test_review and test_decision;
  - the guard suite passes;
  - both new rule ids exist;
  - the six agent files keep exactly `tools: Read`;
  - every reviewer mentions `previous`;
  - paper.md mentions `ara revise respond`, `ara integrity <slug> --final`, `ara method` and `ara gate revise`;
  - paper.md is 80 lines or fewer.

  Run `bash tests/steps/ara-6.sh && make check`. Expected: all `ok`, exit 0.
- [ ] **Step 8: Commit:** `feat(revise): guard rules, round-2 agents, /paper revise rows, ara-6 step check`.

### Task 8: real run, revise remote-work-wellbeing

- [ ] **Step 1: Ask the user first, and do nothing else until they answer.**
  - **Full text or abstracts only?** Full text means the user puts PDFs in `sources/` and runs `ara corpus scan`;
    `matrix.csv` and `quotes.csv` change; the user reapproves research and plan in their own terminal (after `ara gate research` and `ara gate plan`
    pass). Gate 1 is not re-run (ruling R10: `ara integrity` is refused once round 1 is decided); after the
    reapprovals the gates pass again, and integrity gate 2 (`--final`) re-checks the paper against the new evidence.
  - **Abstracts only** keeps the approvals. The method paragraph then says so, and comments that need full-text
    evidence are declined with that reason.

  Also confirm that the real-run-5 workspace (`ARA_WORKSPACE`, `/var/folders/…/tmp.7xLLcYZNtJ`) still exists. If it
  does not, stop and ask.
- [ ] **Step 2: Round 1 revise.**
  - `ara revise start` (backfills `review-1/paper.md`).
  - Revise from the editor's major comments, the method paragraph from `ara method`, and `ara draft record`.
  - `inbox/response-1.json`, with all 67 ids.
  - `ara revise respond`.
  - Comments that need new quotes are declined with the reason, unless the user chose full text.
- [ ] **Step 3: Round 2.**
  - Dispatch the five reviewers and the editor, as in real-run-5, with the round-2 packet.
  - Record each review, and decide.
  - Follow `ara revise status` to its end: a frozen response-2 if major, then `ara integrity --final` and
    `ara gate revise`.
  - Mark `stage-revise` passing.
  - A tool defect found here is fixed test-first.
- [ ] **Step 4: Write `docs/notes/real-run-6.md`:**
  - the user's full-text answer;
  - changed and declined counts by severity;
  - the delta size;
  - round-2 scores, floor and decision;
  - the freeze outcome;
  - the integrity-2 verdict and regressions;
  - refusals;
  - defects;
  - whether this was the first live dispatch of the Read-only agents.
- [ ] **Step 5: Controller.** Mark `ara-6` passing via `scripts/verify-feature.sh`, and add the EXECUTION_PLAN Step 6
  checkpoint (as for M5).

## Review Focus
1. **A response that names the same comment id twice, an id that is not in this round (`r4-1`, `r1-99`), or that
   skips one of 60+ ids.** It must be refused, naming each such id, and must never record a partial response. Owned by
   Task 3 (`test_respond_records_every_id` and the refusal list).
2. **Paper.md edited after `ara revise respond` but before the round-2 reviews, or after the final decision.** Round-2
   `record` refuses because response-1 is stale, and `gate revise` and `--final` refuse a freeze break. Nothing is
   silently re-based. Owned by Task 4 (`test_round2_record_refuses_stale_response`) and Task 6
   (`test_final_refuses_freeze_break_after_accept`).
3. **A frozen revise that swaps two paragraphs or splits one, with every anchor kept.** It must be refused, naming
   the section and the paragraph, not pass because the totals match. Owned by Task 5 (`test_freeze_refuses`: swapped,
   split).
4. **Line re-wrapping, CRLF saves or trailing spaces with no change in wording.** They must give an empty delta, so a
   `changed` claim on them is refused. Task 3 adds to `test_delta_paragraph_level`: a paper re-saved with CRLF and
   wrapped at 60 columns gives `[]`.
5. **A session resumed mid-revise (a new conversation).** `ara revise status` and `ara review status` must name the
   round, the next command and the paths, with nothing taken from the conversation. Owned by Task 5
   (`test_cli_revise_status_json`) and Task 1 (`test_status_prints_folder_and_packet`).
