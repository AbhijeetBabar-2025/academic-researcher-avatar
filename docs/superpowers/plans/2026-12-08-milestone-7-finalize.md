# Milestone 7: Finalize Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** once `ara gate revise` passes and the user approves `finalize` in their own terminal, `ara export <slug>`
writes the APA 7 student paper (`paper.docx` through Pandoc, or a clean Markdown export without it), with the AI-use
disclosure and the generated reference list, and a process record a supervisor can read (PRD F10, F11, flow §6,
criteria 1, 6, 7, 8).

**Architecture:**
- **Flow (F1).** gate revise passes → `ara gate finalize` (the export preconditions) → the user runs
  `bash scripts/stage.sh approve <slug> finalize`. stage.sh is unchanged: it runs `ara gate finalize` in strict mode,
  then the live recheck, and records the input hashes. Then `ara export <slug>` refuses without a current finalize
  approval and writes `paper-final.md`, `paper.docx`, `process-record.md` and, last, `export.json`.
- **Approval inputs.** `run.APPROVAL_INPUTS["finalize"]` covers the paper and the review and revise record (D1).
  Inputs that exist only on some paths (round 2, responses, the title page) are optional. stage.sh records `""`
  for a missing file, and `run.stale_inputs` accepts that only for those optional names (D2).
- **Same code for references (F5).** `apa.reference` becomes a join over `apa.reference_parts`.
  `paper.reference_records` is the one list of cited records in APA order. `ara refs --paper`, `ara apa` and the
  export all format through them.
- **Rendered, never written (F6).** `ara/record.py` renders `process-record.md` from the run's files only: no clock,
  no model.
- **Modules** (each file at about 400 lines or fewer; cli.py, at 565 lines, grows only by registration lines):
  - `ara/adapters/pandoc.py`: every Pandoc call;
  - `ara/refdoc.py`: builds `templates/apa-reference.docx`;
  - `ara/finalize.py`: the gate, the title page and the approval check;
  - `ara/export.py`: the Markdown and the outputs;
  - `ara/record.py`: the process record;
  - `ara/cli_export.py`: the `ara export` command.

**Tech Stack:** Python 3.9 stdlib (`zipfile`, `xml.etree.ElementTree`, `subprocess`, `shutil`), Pandoc (system tool,
approved; at least 2.9), Bash 3.2, jq.

**Spec:**
- docs/EXECUTION_PLAN.md step 7 ("Golden DOCX checks"), and the Step 6 checkpoint follow-ups;
- docs/PRD.md:
  - F10 and F11;
  - the §6 flow: G2 PASS → human approves → DOCX + disclosure + process record;
  - acceptance criteria 1, 6, 7 and 8;
- docs/ARCHITECTURE.md:
  - §4: `export.py`, `adapters/pandoc.py`, `templates/apa-reference.docx`;
  - §5: dependency rules;
  - §7: "Pandoc missing → produce Markdown; export stage reports the install command";
  - §8: the finalize artifacts `paper.docx` and `process-record.md`;
- docs/DATABASE.md (approvals, the file conventions);
- docs/SECURITY.md (threat model, authorization matrix: Reader);
- docs/TESTING.md row 7 ("DOCX has disclosure and the generated reference list; unit (export; skipped without
  Pandoc)") and row 8;
- docs/DESIGN_SYSTEM.md §4 and §5;
- AGENTS.md and docs/CODE_STYLE.md;
- docs/notes/real-run-5.md and real-run-6.md (the follow-ups).

## Global Constraints
- Python 3.9+ stdlib only. Pandoc is the one approved system tool. No Python packages: no python-docx, no new pins.
- Bash 3.2 and BSD tools. No `sed -i`.
- Never edit:
  - `kernel/`;
  - `.claude/settings.json`;
  - `scripts/stage.sh`;
  - any `guardrails.json` except `avatars/academic/guardrails.json`.

  stage.sh needs no change in this plan. If a task finds that it does, stop and report it as an open question.
- Every Pandoc call is in `ara/adapters/pandoc.py`. Agents and /paper never call Pandoc.
- New guard rules are test-first: a must-block test (watch it fail), then must-allow tests, then the rule.
- Errors use `Problem(WHAT/WHY/FIX)`. Exit 1 for problems, exit 2 for usage errors.
- Writes are atomic: `ara.util.write_atomic` for text; a temp file plus `os.replace` for the DOCX.
- The workspace is gitignored, and no run data is committed. Stage files by explicit path. Never push.
- Only `ara export` writes `paper.docx`, `paper-final.md`, `process-record.md` and `export.json`.
- No detector-evasion features. The AI-use disclosure is always on and appears verbatim.
- Human-only actions are never reachable by the agent. Never run `stage.sh approve/reapprove`, `--author user` or
  `ara screen … --override`. Never invent personal details: title-page values come only from the user.
- `make check` stays green with zero tokens and no network. Tests that need Pandoc skip without it, except under
  `ARA_REQUIRE_PANDOC=1` (CI), where they fail.
- Files stay at about 400 lines or fewer. `.claude/commands/paper.md` stays at 80 lines or fewer.
- Commit trailers:
  - `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`
  - `Claude-Session: https://claude.ai/code/session_01LjdzLkwUs9keNuAudUGRyo`

## Decisions (controller rulings F1–F11, and rulings on spec gaps; build to them)
- **F1. Flow.**
  - The steps: gate revise → `ara gate finalize` → `stage.sh approve <slug> finalize`, which only the human runs →
    `ara export <slug>`.
  - Export refuses without a current finalize approval.
  - The input list is D1.
- **D1. The finalize approval inputs.** `run.APPROVAL_INPUTS["finalize"]` is:
  - `_RESEARCH_INPUTS` and `outline.md`, as the plan approval has them;
  - `paper.md`: the text that is exported;
  - `provenance.jsonl`: the record's "who wrote what" comes from it;
  - `integrity-1.json` and `integrity-2.json`: the verdicts in the record, and gate 2 pins the paper's sha256;
  - `review-1/decision.json` and `review-2/decision.json`: each holds the decision, the floor and a full copy of the
    five reviews. `ara gate review` ties every `review-N/<role>.json` and `review-N/paper.md` to it, so listing the
    ten role files adds nothing;
  - `response-1.json`, `response-2.json`, `delta-1.json` and `delta-2.json`: the counts in the record.
    `revise.check_response` recomputes the `.md` companions from them inside gate revise, so a changed `.md` already
    fails the gate;
  - `title-page.json`: it is printed on the title page (D4).

  Left out, on purpose:
  - `cost.jsonl`: it is appended at session ends and would make the approval stale every session; the record states
    the token use found at export time;
  - `approvals/`: the approval itself;
  - `inbox/`: the agent's scratch; ara reads only the recorded copies;
  - checker notes: advisory only.
- **D2. Optional inputs.**
  - `run.OPTIONAL_INPUTS = frozenset({"review-2/decision.json", "response-1.json", "response-2.json", "delta-1.json",
    "delta-2.json", "title-page.json"})`.
  - stage.sh records `""` for a missing file. `stale_inputs` treats a recorded `""` as current only for an optional
    name whose file is still missing. A required input recorded `""`, or any input whose key is absent, stays stale.
  - Why: without this, every finalize approval would be stale the moment it was written whenever round 2, a response
    or the title page does not exist. stage.sh stays untouched.
- **D3. Two forms of the gate.**
  - `ara gate finalize <slug>` is the export preconditions. stage.sh runs it before the approval exists.
  - `ara gate finalize <slug> --exported` adds: the approval is current, and `export.json` matches the outputs, the
    approval and paper.md.
  - `run.verification(slug, "finalize")` pins the `--exported` form (F9). One command could not serve both: stage.sh
    would need the export, and the export needs the approval.
  - Older runs: `ara run status` warns, and `ara run repin` fixes them.
- **D4. Title page (F4).** The APA 7 student paper title page:
  - lines: title, author, affiliation, course, instructor, date; page numbers only, with no running head;
  - the title comes from paper.md's `# ` line;
  - run.json has none of the other fields, and it must not gain them: it is an input of the research and plan
    approvals, so writing it would make both stale (the M6 D1 reason);
  - the fields live in the optional `title-page.json` in the run folder, with only the keys `author`, `affiliation`,
    `course`, `instructor` and `date`. Each value is a string of 1 to 200 characters with no control characters;
  - /paper asks the user and writes only what the user typed, with the Write tool;
  - a missing field prints a clearly marked placeholder: `[Author name]`, `[Department, University]`,
    `[Course number and name]`, `[Instructor name]` or `[Due date]`. `ara gate finalize` and `ara export` print a
    `WARNING` line naming the placeholders. They are not Problems: an anonymous submission is legitimate.
- **D5. Output files.**
  - `paper-final.md` is always written: the clean Markdown export, with markers stripped and the references
    regenerated.
  - `paper.docx` is written when Pandoc is available. Pandoc reads a separate in-memory variant of the Markdown, with
    custom-style divs and raw page breaks, so the Markdown file stays clean.
  - `process-record.md`.
  - `export.json` is written last: `{ts, approval_sha256, paper_sha256, format: "docx"|"markdown", pandoc,
    files: {name: sha256}}`. It is removed first, so a failed export never leaves a manifest.
- **F3 / D6. Pandoc missing.**
  - Export writes the Markdown, removes any earlier `paper.docx` (it would be stale), prints the Pandoc Problem
    (WHAT/WHY/FIX with the install command) to stderr as a notice, and exits 0.
  - `--exported` accepts `format: "markdown"`, and the record says "Markdown only". ARCHITECTURE §7 makes Markdown the
    outcome when Pandoc is missing. Running `ara export` again with Pandoc installed replaces it.
  - Pandoc older than 2.9 counts as missing; the FIX says to upgrade.
  - Fixture mode, consistent with the other adapters: when the `ARA_FIXTURES` file has the key `pandoc:path`, its
    value (a path, or `null` for missing) replaces `shutil.which("pandoc")`.
  - CI installs Pandoc (apt `pandoc`, brew `pandoc`) and sets `ARA_REQUIRE_PANDOC=1`.
- **F4 / D7. Reference document.**
  - `python3 -m ara.refdoc templates/apa-reference.docx` (`make refdoc`) takes
    `pandoc -o x.docx --print-default-data-file reference.docx`, through the adapter, and edits it with zipfile:
    styles.xml, document.xml (`sectPr`), the header part, its relationship and `[Content_Types].xml`.
  - The bytes depend on the Pandoc version: Ubuntu's 3.1 and Homebrew's 3.x ship different defaults. So the tests
    check the key style values (`refdoc.EXPECTED`) on the committed file and on a fresh build, not the bytes. Given
    the same input, `build` is byte-deterministic: fixed zip timestamps and entry order.
  - Times New Roman 12 pt only (the ruling); DESIGN_SYSTEM §5 is updated (Calibri dropped).
- **F5. DOCX content.**
  - The reference list comes from the same code as `ara apa` and `ara refs --paper`, and a test asserts that the text
    is identical.
  - The disclosure is rendered from run.json `disclosure.statement`; the draft gate ties paper.md to it word for word.
    It is escaped, so it appears verbatim.
  - Every HTML comment is stripped, quote links and the method marker included.
  - A visible `[MATERIAL GAP` is refused; a gap tag inside a comment is stripped like any other comment.
  - DOCX checks use zipfile and xml.etree only.
- **D8. APA layout choices.**
  - Paper `##` → DOCX Heading 1 (APA level 1), `###` → level 2, `####` → level 3, and deeper → Pandoc's
    Heading 4 and 5.
  - The first section's heading is dropped when it is `Introduction`: APA 7 §2.27 puts the repeated paper title over
    the introduction, with no heading.
  - The AI Use Disclosure is a level-1 section before References.
  - References start on a new page under a level-1 heading.
- **F2. Unanswered round-2 comments.**
  - After a round-2 `accept` or `minor`, /paper may make one wording-only pass under the existing freeze, then re-run
    `ara integrity <slug> --final`. No new review round.
  - `record.unanswered` lists every final-round comment that no recorded response answered: all round-2 comments when
    round 2 ended `accept`/`minor`, none after a response-2. Each is listed by id, severity and location, with its
    text, under "Comments not answered (known limits)".
  - A wording pass is not recorded per comment, and the record says so. This settles real-run-6 follow-up 1.
- **F6 / D9. Process record.**
  - It renders the gate verdicts at export time. Export refuses unless every stage gate in `run.STAGES` passes, so the
    record never ships a FAIL.
  - Token use lists each `cost.jsonl` line and the latest total. Lines are not added up, because each line measures
    the transcripts it was given, and those can overlap.
- **F7 / D10. Guards.**
  - `academic-export-write` and `academic-export-shell` cover `runs/<slug>/{paper.docx, paper-final.md,
    process-record.md, export.json}`.
  - Following ruling R12, any write verb naming those files is denied, copies out of the run included: no spelling of
    the destination matters. The agent opens or reads them, and the user copies them elsewhere.
  - `pandoc`, `textutil`, `soffice` and `libreoffice` count as writers for this rule.
- **F8. Golden run.** `tests/fixtures/golden_run.py` goes from intake to export with no network and no tokens, and
  reuses the draft, integrity and rounds builders. `tests/py/test_golden_run.py` is the end-to-end test. Only its DOCX
  checks need Pandoc.
- **F9.**
  - `stage-finalize` is verified by `ara gate finalize <slug> --exported` (D3).
  - The work avatar's `ara-7` feature is verified by `bash tests/steps/ara-7.sh && make check`.
- **F10.** The last task is run by the controller on remote-work-wellbeing. `examples/` is out of scope (Open
  Questions).
- **F11. Carried follow-ups.**
  - In this plan: the agent-file length margins (1,400 and 2,800 characters) and the `keep_snapshot` docstring
    (Task 7).
  - Deferred: the quote normaliser and line-break hyphens. Changing `evidence.normalise` changes QUOTE_IN_SOURCE and
    the live recheck for every run, which is outside finalize.

## Data shapes
- **`title-page.json`** (optional, run folder):
  `{"author": "A. Student", "course": "PSY 101: Research Methods"}`. The keys are a subset of `TITLE_FIELDS`.
- **`export.json`** (D5):
  `{"ts": "2026-12-08T10:00:00Z", "approval_sha256": "<sha of approvals/finalize.json>", "paper_sha256": "<sha>",
  "format": "docx", "pandoc": "3.1.3", "files": {"paper-final.md": "<sha>", "paper.docx": "<sha>",
  "process-record.md": "<sha>"}}`.
- **`process-record.md`.** Headings, in order:
  - `# Process record: <title>`, then one line: run, topic, paper type, and "approved for export at <finalize ts>";
  - `## Stages`: a table of Stage, Result (feature state), Check (PASS or FAIL now) and Approval (time and note);
  - `## Approvals`: a table of Approval, Given at, Note, and Rechecked against Crossref. History rows are marked
    `replaced`;
  - `## Integrity checks`: the gate 1 and gate 2 verdicts, a table of check id and passed/failed for each gate, and the
    regressions;
  - `## Peer review`: per round, the decision label, the floor, a role × criterion score table, and comment counts
    (major, minor);
  - `## Revisions`: per round, responses changed/declined and delta changed/added/removed;
  - `## Comments not answered (known limits)`: `- **<id>** (<severity>) <location>: <text>`, or `None.`;
  - `## Who wrote what`: a table of Section, Last written by (AI or the author), Words and Recorded at;
  - `## What was read`: full text n, abstract only n, title only n, of N included, and the PRISMA counts;
  - `## Model use`: a table of Measured at, Turns and Tokens, plus the token cap; or `No token measure was recorded.`;
  - `## AI use disclosure`: the statement, verbatim;
  - `## Export`: the format line.

  Text taken from files has control characters removed, and `|` is escaped in table cells. No sha256 appears.

---

### Task 1: Pandoc adapter and the APA reference document

**Files:**
- Create:
  - `ara/adapters/pandoc.py`, `ara/refdoc.py`, `templates/apa-reference.docx` (built, committed);
  - `tests/fixtures/docx.py`, `tests/py/test_pandoc.py`, `tests/py/test_refdoc.py`.
- Modify:
  - `.github/workflows/check.yml`: install Pandoc on both OSes; `ARA_REQUIRE_PANDOC: "1"` on the `make check` step;
    job timeout 15;
  - `Makefile`: a `refdoc` target;
  - `docs/ARCHITECTURE.md` §4: refdoc.py;
  - `docs/DESIGN_SYSTEM.md` §5: Times New Roman 12 pt only; the title page fields come from title-page.json.

**Interfaces:**
- Produces:
  - `pandoc`:
    - `MIN_VERSION = (2, 9)`;
    - `INSTALL = "macOS: brew install pandoc; Debian/Ubuntu: sudo apt-get install pandoc; other systems: https://pandoc.org/installing.html"`;
    - `find() -> Optional[str]`;
    - `version(exe: str) -> Tuple[int, ...]`;
    - `available() -> Optional[Tuple[str, str]]`: `(exe, "3.1.3")`, or None when Pandoc is missing or older than
      MIN_VERSION;
    - `missing_problem(slug: str) -> Problem`;
    - `default_reference_docx() -> bytes`;
    - `to_docx(markdown: str, reference_doc: str, out_path: str) -> None`.
  - `refdoc`:
    - `PATH` (the absolute path of templates/apa-reference.docx);
    - `EXPECTED: dict`;
    - `build(default_docx: bytes) -> bytes`;
    - `key_values(docx: bytes) -> dict`;
    - `main(argv: list) -> int`.
  - `tests.fixtures.docx`:
    - `paragraphs(data: bytes) -> list[dict]`, with keys `style` (the style id), `text` (the joined `w:t`) and
      `italic` (a list of the texts of italic runs);
    - `part(data: bytes, name: str) -> str`;
    - `needs_pandoc` (a decorator: skip without Pandoc, or fail when `ARA_REQUIRE_PANDOC=1`);
    - `minimal_reference_docx() -> bytes`: a synthetic docx with the style ids Pandoc's default uses (`Normal`,
      `BodyText`, `FirstParagraph`, `Compact`, `Title`, `Heading1`–`Heading3`, `Bibliography`) and a `sectPr`.
- `refdoc.EXPECTED`. Values are strings, as in the XML:
  - `font`: `"Times New Roman"`. Every `w:rFonts` in styles.xml has ascii, hAnsi, cs and eastAsia set to it, and no
    `*Theme` attributes.
  - `size`: `"24"`. Every `w:sz` and `w:szCs`.
  - `spacing`: `{"line": "480", "lineRule": "auto", "before": "0", "after": "0"}`. The docDefaults and every
    paragraph style except Title.
  - `title`: `{"jc": "center", "b": True, "before": "1440", "after": "480"}`.
  - `first_line`: `{"BodyText": "720", "FirstParagraph": "720"}`.
  - `bibliography`: `{"left": "720", "hanging": "720"}`.
  - `headings`:
    - `Heading1`: `{"jc": "center", "b": True, "i": False}`;
    - `Heading2`: `{"jc": "left", "b": True, "i": False}`;
    - `Heading3`: `{"jc": "left", "b": True, "i": True}`;
    - none of them has a `w:color`.
  - `new_styles`: `TitlePage` (name "Title Page"), `{"jc": "center", "first_line": "0"}`; `PaperTitle` (name
    "Paper Title"), `{"jc": "center", "b": True, "first_line": "0"}`.
  - `page`: `{"w": "12240", "h": "15840", "top": "1440", "right": "1440", "bottom": "1440", "left": "1440",
    "header": "720", "footer": "720"}`.
  - `header`: `{"jc": "right", "field": "PAGE"}`. The `sectPr` has a default `w:headerReference` to a header part
    holding a right-aligned PAGE field, and no `w:titlePg`.

- [ ] **Step 1: Write the failing tests.**
  - `test_pandoc.py`. Each test writes its own `ARA_FIXTURES` file, or a fake `pandoc` shell script on a temp `PATH`.
    - `test_fixture_null_means_missing`: `{"pandoc:path": null}` → `find()` is None and `available()` is None.
    - `test_fixture_path_is_used`: `{"pandoc:path": "/x/pandoc"}` → `find() == "/x/pandoc"`.
    - `test_no_fixture_key_uses_path`: the fixture file has no key → `find()` is the fake script on PATH.
    - `test_too_old_is_missing`: the fake prints `pandoc 2.5` → `available()` is None, and
      `missing_problem("s").why` contains `2.9`.
    - `test_missing_problem_names_install_and_rerun`: the fix contains `brew install pandoc`,
      `apt-get install pandoc` and `python3 -m ara export s`.
    - `test_to_docx_failure_is_a_problem`: the fake exits 1 with stderr `boom` → a Problem whose why contains
      `boom`, and `out_path` does not exist.
    - `test_to_docx_args`: the fake records its argv to a file → it contains `-f markdown-smart`, `-t docx`,
      `--reference-doc <given path>` and `-o`.
  - `test_refdoc.py`:
    - `test_committed_reference_doc_key_values`: `key_values(open(PATH, "rb").read()) == EXPECTED`. Runs without
      Pandoc.
    - `test_build_on_minimal_docx`: `key_values(build(minimal_reference_docx())) == EXPECTED`.
    - `test_build_is_deterministic`: two builds of the same input are byte-equal, and every zip entry's `date_time`
      is `(1980, 1, 1, 0, 0, 0)`.
    - `test_key_values_detects_a_wrong_size`: committed bytes with one `w:sz w:val="24"` changed to `"22"` → the
      `size` value differs from EXPECTED.
    - `@needs_pandoc test_fresh_build_matches_committed`:
      `key_values(build(pandoc.default_reference_docx())) == key_values(<committed>)`.
- [ ] **Step 2: Run** `python3 -m unittest tests.py.test_pandoc tests.py.test_refdoc -v`. Expected: FAIL (no module
  `ara.adapters.pandoc`).
- [ ] **Step 3: Implement `ara/adapters/pandoc.py`.**
  - It uses `subprocess.run` with a list argv, no shell, a timeout of 120 s and `capture_output`.
  - `to_docx` writes the Markdown to a temp file in the output's folder, runs Pandoc, and removes the temp file in a
    `finally`. It never leaves `out_path` behind on failure.
  - `missing_problem(slug)`:
    - WHAT: `Pandoc is not installed (or older than 2.9), so no Word file was made`;
    - WHY: `ara export writes paper.docx through Pandoc with the APA reference document; without it only paper-final.md is written`;
    - FIX: `install Pandoc (<INSTALL>), then run: python3 -m ara export <slug>`.
- [ ] **Step 4: Implement `ara/refdoc.py`.**
  - It parses with `xml.etree.ElementTree`, registers the original namespaces so prefixes survive, and edits only what
    EXPECTED names.
  - It adds `word/header1.xml`, its relationship (a fresh `rId`) and the `[Content_Types].xml` override.
  - It writes the zip entries in the input's order, plus the header part, with `ZipInfo` date
    `(1980, 1, 1, 0, 0, 0)` and `ZIP_DEFLATED`.
  - `main` writes through a temp file and `os.replace`.
- [ ] **Step 5: Build the committed file:** `make refdoc` (`$(PY) -m ara.refdoc templates/apa-reference.docx`).
  Then rerun the Step 2 command. Expected: PASS. With Pandoc installed, nothing is skipped.
- [ ] **Step 6: CI.**
  - Add the step `Install Pandoc (the DOCX checks need it)`. It runs `sudo apt-get update && sudo apt-get install -y
    pandoc` on Linux and `brew install pandoc` on macOS, then `pandoc --version | head -1`.
  - Add `env: ARA_REQUIRE_PANDOC: "1"` to the `make check` step.
- [ ] **Step 7: Docs.** Update ARCHITECTURE §4 and DESIGN_SYSTEM §5. Run `make check`. Expected: PASS.
- [ ] **Step 8: Commit:** `feat(export): Pandoc adapter and the APA 7 reference document`.

### Task 2: the finalize gate and the approval inputs

**Files:**
- Create: `ara/finalize.py`, `tests/py/test_finalize.py`, `tests/sh/stage-finalize.sh`.
- Modify:
  - `ara/run.py`: `APPROVAL_INPUTS["finalize"]`, `OPTIONAL_INPUTS`, `stale_inputs`;
  - `ara/gates.py`: `_LABEL["finalize"] = "finalize stage"`; `_BUILT["finalize"]` lazily calls
    `finalize.gate_finalize`;
  - `ara/cli.py`: `cmd_gate` warnings for finalize;
  - `tests/fixtures/rounds.py`: `finalized`;
  - `tests/py/test_gate_research.py`: `approve` records `""` for a missing input, as stage.sh does;
  - `tests/py/test_gate_research_plan.py`: `test_unbuilt_gates_fail_closed`;
  - `docs/DATABASE.md`: approvals inputs and optional inputs (D1, D2), and a `title-page.json` section (D4);
  - `docs/ARCHITECTURE.md` §3: a finalize paragraph.

**Interfaces:**
- Consumes: `gate2.gate_revise`, `gates._approval_problem`, `integrity.GAP_ANY`, `paper.parse`.
- Produces:
  - `run.OPTIONAL_INPUTS: frozenset`;
  - `finalize`:
    - `TITLE_PAGE = "title-page.json"`;
    - `TITLE_FIELDS = ("author", "affiliation", "course", "instructor", "date")`;
    - `PLACEHOLDERS: dict` (D4);
    - `MAX_FIELD = 200`;
    - `strip_comments(text: str) -> str`: BOM dropped, CRLF and CR read as LF, every `<!-- … -->` removed (across
      lines too), trailing spaces cut, and lines left empty only by a comment dropped;
    - `gap_problems(slug: str, text: str) -> list[Problem]`;
    - `title_page(slug: str) -> dict`: field → value or placeholder; Problem on an invalid file;
    - `placeholders(slug: str) -> list[str]`;
    - `approval_problem(slug: str) -> Optional[Problem]`;
    - `gate_finalize(slug: str) -> list[Problem]`;
    - `warnings(slug: str) -> list[str]`;
  - `tests.fixtures.rounds.finalized(slug) -> None`: `responded`, then `rereviewed(slug, "minor")`, then
    `ara integrity <slug> --final`. It is called on a `make_golden` run.

- [ ] **Step 1: Write the failing tests** (`tests/py/test_finalize.py`, on `make_golden` plus `rounds`).
  - `test_inputs_list_is_pinned`: `run.APPROVAL_INPUTS["finalize"]` equals the D1 list exactly, in order, and
    `run.OPTIONAL_INPUTS` equals the D2 set.
  - `test_gate_finalize_passes_after_revise`: r1 accept, then `--final` → `gate_finalize == []`; the CLI exits 0 and
    prints `gate finalize passed for my-paper`.
  - `test_gate_finalize_needs_gate_revise`: r2 minor without `--final` → every Problem's what starts with
    `revise gate: `, one of them names `integrity-2.json`, and the CLI exits 1.
  - `test_visible_gap_refused`:
    - `gap_problems` on a paragraph with `[MATERIAL GAP: x]` gives one Problem whose what contains `[MATERIAL GAP]`
      and `Isolation ¶2`;
    - the same tag inside `<!-- … -->` gives `[]`.
  - `test_strip_comments`: a multi-line comment, a quote link, `<!-- ara:method -->`, CRLF and a BOM in → none of
    `<!--`, `-->`, `q:Q` or `ara:method` out. A sentence ending `(Smith, 2020). <!-- q:Q1 -->` becomes
    `(Smith, 2020).` with no trailing space.
  - `test_title_page_validation`. Each case is one Problem naming the field:
    - not JSON;
    - a list;
    - the key `email`;
    - a number;
    - `""`;
    - 201 characters;
    - a `\n`;
    - `\x1b`.

    A missing file → every field is its placeholder, and `placeholders()` is all five.
  - `test_gate_warns_placeholders`: `{"author": "A. Student"}` → the CLI stderr has a `WARNING` line naming
    `affiliation, course, instructor, date`, and the exit code is 0.
  - `test_optional_inputs_absent_stay_current`: r1 accept, `--final`, `approve(d, "finalize")` (no review-2, no
    responses) → `approval_problem` is None. Writing `title-page.json` afterwards → a Problem naming `title-page.json`
    whose fix contains `stage.sh reapprove my-paper finalize`.
  - `test_required_input_recorded_empty_stays_stale`: remove `integrity-2.json` and approve (recorded `""`) →
    `run.stale_inputs` names `integrity-2.json`.
  - `test_each_input_change_is_stale`. On `finalized`, then approve, a subTest for each of `paper.md`,
    `provenance.jsonl`, `integrity-2.json`, `review-1/decision.json`, `review-2/decision.json`, `response-1.json` and
    `delta-1.json`: append a byte → `approval_problem().what` names that file.
  - `test_pre_m7_approval_is_stale`: an approval whose inputs hold only `_RESEARCH_INPUTS` → the Problem names
    `paper.md`.
  - In `test_gate_research_plan.py`, `test_unbuilt_gates_fail_closed` becomes:
    - `set(gates._BUILT) == set(gates.gate_names())`;
    - with `mock.patch.object(gates, "_BUILT", {})`, `run_gate("intake")` gives `gate intake is not implemented yet`.
- [ ] **Step 2: Write the failing behaviour test** `tests/sh/stage-finalize.sh`, modelled on stage-approve.sh. Build
  the run in a tar copy with `ARA_FIXTURES=<copy>/tests/fixtures/empty.json`:
  `python3 -c 'from tests.fixtures.integrity import make_golden; from tests.fixtures import rounds; make_golden(); rounds.finalized("my-paper")'`.
  Then call stage.sh with `ARA_TEST_MODE=1 ARA_RECHECK_CMD=true … approve my-paper finalize --yes`. Expect:
  - rc 0;
  - `jq '.inputs | keys'` equals the sorted D1 list;
  - `.inputs["response-2.json"] == ""` and `.inputs["title-page.json"] == ""`;
  - `python3 -c '…finalize.approval_problem("my-paper") is None'` exits 0.

  On a second copy with `integrity-2.json` removed: rc 1, and no `approvals/finalize.json`.
- [ ] **Step 3: Run** `python3 -m unittest tests.py.test_finalize -v` and `bash tests/sh/stage-finalize.sh`.
  Expected: FAIL (no module `ara.finalize`; stage.sh refuses at the unbuilt gate).
- [ ] **Step 4: Implement.**
  - `gate_finalize`, in order:
    - revise gate Problems, prefixed `revise gate: `;
    - `gap_problems` on paper.md;
    - the `title_page` Problem.
  - The gap Problem:
    - WHAT: `paper.md of <slug> still shows a [MATERIAL GAP] tag at <Section> ¶<n>`;
    - WHY: `an exported paper never carries a gap: a gap is resolved with new evidence or by dropping the claim, both with the user's reapproval`;
    - FIX: the GAPS_RESOLVED route from /paper's STOP row.
  - The title-page Problems:
    - WHAT: `title-page.json of <slug>: <field> <reason>`;
    - WHY: `the title page prints these values as the user gave them`;
    - FIX: `ask the user for the value and write title-page.json again with only the keys author, affiliation, course, instructor, date (each 1-200 characters, one line)`.
  - `stale_inputs` applies D2 and nothing else.
- [ ] **Step 5: Run** the Step 3 commands and `make test-py`. Expected: PASS.
- [ ] **Step 6: Commit:** `feat(finalize): ara gate finalize and the finalize approval inputs`.

### Task 3: the export Markdown, with references from the same code

**Files:**
- Create: `ara/export.py`, `tests/py/test_export_md.py`.
- Modify:
  - `ara/apa.py`: `reference_parts`, with `reference` joining it;
  - `ara/paper.py`: `reference_records`;
  - `ara/cli.py`: `cmd_refs --paper` and `cmd_apa` format through them, with no change in output.

**Interfaces:**
- Consumes: `finalize.strip_comments`, `finalize.gap_problems`, `finalize.title_page`, `run.load`.
- Produces:
  - `apa.reference_parts(r: dict, suffix: str = "") -> list[tuple[str, bool]]`: `(text, italic)`. The journal and the
    volume are italic.
  - `paper.reference_records(slug: str) -> list[tuple[dict, str]]`: `(record, suffix)` for `cited_dois`, in APA order,
    with suffixes over every included paper.
  - `export`:
    - `md_text(s: str) -> str`: backslash-escapes every ASCII punctuation character Pandoc's Markdown reads
      (`` \ ` * _ { } [ ] < > ( ) # + - . ! | ~ ^ $ @ " ' ``). Letters, digits, spaces and non-ASCII characters are
      unchanged;
    - `reference_texts(slug: str) -> list[str]`: the plain text of each reference (the parts joined);
    - `references_markdown(parts_list: list) -> str`: one paragraph per reference, with italic parts as `*md_text*`
      and the others as `md_text`;
    - `PAGE_BREAK`: the raw openxml block ```` ```{=openxml}\n<w:p><w:r><w:br w:type="page"/></w:r></w:p>\n``` ````;
    - `markdown(slug: str, for_docx: bool) -> str`.

- [ ] **Step 1: Write the failing tests** (on the golden run, `finalized`, then title-page.json
  `{"author": "A. Student", "course": "PSY 101"}`).
  - `test_reference_parts_join_is_reference`: for every `RECS` record, plus one with no authors, one with no journal
    and one with issue and pages: `apa.reference(r, "a")` equals the parts joined with `*…*` around italic parts.
  - `test_reference_texts_equal_ara_apa`:
    - `reference_texts(slug)` equals the lines of `ara refs my-paper --paper`, with the `*` pairs removed;
    - it also equals `ara apa --run my-paper <the cited dois>` treated the same way.
  - `test_clean_markdown_references_verbatim`: the `## References` lines of `markdown(slug, False)` equal the
    `ara refs --paper` lines byte for byte.
  - `test_md_text`:
    - each listed punctuation character becomes `\` plus the character;
    - `"Ab 12 é"` is unchanged;
    - `md_text("1. x")` starts with `1\.`.
  - `test_markers_stripped_both_variants`: neither variant contains `<!--`, `-->`, `q:Q` or `ara:method`. A CRLF and
    BOM copy of paper.md gives the same output as the original.
  - `test_gap_refused`: a visible gap written into paper.md → `markdown()` raises the `gap_problems` Problem.
  - `test_docx_variant_layout`. In order:
    - a `custom-style="Title"` div holding the title;
    - `Title Page` divs for `A. Student`, `[Department, University]`, `PSY 101`, `[Instructor name]` and
      `[Due date]`;
    - `PAGE_BREAK`;
    - a `Paper Title` div;
    - the body with no `Introduction` heading; `## Satisfaction` is now `# Satisfaction`, and `### Method` is now
      `## Method`;
    - `# AI Use Disclosure`, then `md_text(statement)`;
    - `PAGE_BREAK`;
    - `# References`;
    - a `custom-style="Bibliography"` div.
    - `PAGE_BREAK` appears exactly twice.
  - `test_clean_variant_has_no_pandoc_syntax`: no `:::`, no `{=openxml}`; the title page lines appear as plain
    paragraphs after `# <title>`.
  - `test_disclosure_statement_with_markup_is_escaped`: a statement holding `*`, `_` and `[x]` (set in run.json and
    in paper.md, then the approvals refreshed) appears as `md_text(statement)`.
- [ ] **Step 2: Run** `python3 -m unittest tests.py.test_export_md -v`. Expected: FAIL (no module `ara.export`).
- [ ] **Step 3: Implement.**
  - `markdown` reads paper.md once and calls `strip_comments`, then `gap_problems`. It takes the title from the `# `
    line.
  - It walks the `## ` sections: the body sections keep their text, and their headings shift one level up for the
    DOCX. It drops the paper's own AI Use Disclosure and References and regenerates them from run.json and
    `reference_parts`.
  - With `drafting` false and an empty statement, there is no disclosure section.
- [ ] **Step 4: Run** the export_md tests and `make test-py`. The existing apa, refs and draft tests are unchanged.
  Expected: PASS.
- [ ] **Step 5: Commit:** `feat(export): the clean paper Markdown, with references from the ara apa code`.

### Task 4: the process record

**Files:**
- Create: `ara/record.py`, `tests/py/test_record.py`.
- Modify: `docs/DATABASE.md` (a `process-record.md` section with the Data shapes headings),
  `docs/DESIGN_SYSTEM.md` §4 (the process-record row).

**Interfaces:**
- Consumes:
  - `run.STAGES`, `run.APPROVALS`, `gates.run_gate`, `decided.last_decided`, `revise._decision`, `revise._comments`;
  - `integrity.names`, `provenance.load`, `method.facts`, `screening.counts`, `decision.LABELS`;
  - `review._one_line` (control characters).
- Produces:
  - `record.unanswered(slug: str) -> list[dict]`: `{id, role, severity, location, text}`, in review order;
  - `record.render(slug: str, exported_as: str) -> str`.

- [ ] **Step 1: Write the failing tests** (on the golden run plus `rounds`, with `approve(d, "finalize")`).
  - `test_render_is_deterministic`: two renders are equal.
  - `test_headings_in_order`: the Data shapes headings, in order.
  - `test_stage_rows`:
    - one row per `run.STAGES` name, each with its feature state and `PASS`;
    - the research row shows the research-plan and research approval time `2026-01-01T00:00:00Z`;
    - the draft row says `no approval at this stage`.
  - `test_approval_history_listed`: move `approvals/research.json` to `approvals/history/research-20260102T000000Z.json`
    and approve again with ts `2026-01-03T00:00:00Z` and note `second look`. Both times appear, the history row says
    `replaced`, and `second look` is shown.
  - `test_integrity_verdicts`: `Gate 1: PASS` and `Gate 2: PASS`, one row per `integrity.CHECKS` id, and
    `Regressions since gate 1: none`.
  - `test_review_rounds`: r1 major and r2 minor give `Round 1: major revision` and `Round 2: minor revision`. The
    round-1 table shows r1's `search_method` as `1`.
  - `test_response_and_delta_counts`: after `rounds.responded` → `Round 1: 1 changed, <n-1> declined`, with n the
    round-1 comment count from the fixture reviews, and `1 changed, 0 added, 0 removed`.
  - `test_unanswered_comments`:
    - r2 minor: the set of `**<id>**` ids under the heading equals the round-2 comment ids, and each line has its
      severity and location;
    - r1 accept: `None.`;
    - r2 major with response-2: `None.`;
    - the section says a wording pass is not recorded per comment.
  - `test_who_wrote_what`: one section recorded `--author user` (the terminal answer mocked to `y`) → its row says
    `the author`, and the others say `AI`.
  - `test_what_was_read`: matrix evidence 1 full text and 1 abstract → `full text: 1`, `abstract only: 1` and
    `title only: 0`.
  - `test_model_use`:
    - after `ara cost my-paper tests/fixtures/transcript.jsonl`, the total formatted with commas appears, and so does
      the token cap;
    - with no cost.jsonl: `No token measure was recorded.`.
  - `test_reader_safe`:
    - an approval note `a|b\x1b[2J` renders as `a\|b[2J`, with no ESC;
    - the record has no 64-hex string and no `<!--`;
    - the disclosure statement appears verbatim.
- [ ] **Step 2: Run** `python3 -m unittest tests.py.test_record -v`. Expected: FAIL (no module `ara.record`).
- [ ] **Step 3: Implement** to the Data shapes:
  - plain words for the Reader: "check", not "gate", in the row labels (DESIGN_SYSTEM §1);
  - no clock reads;
  - files that may be missing (cost.jsonl, review-2, responses) render their documented empty line.
- [ ] **Step 4: Run** the record tests. Expected: PASS. `wc -l ara/record.py` is under 400.
- [ ] **Step 5: Commit:** `feat(record): process-record.md rendered from the run's files`.

### Task 5: `ara export` and `ara gate finalize --exported`

**Files:**
- Create: `ara/cli_export.py`, `tests/py/test_export.py`.
- Modify:
  - `ara/export.py`: `run`, `OUTPUTS`, `MANIFEST`;
  - `ara/finalize.py`: `gate_exported`;
  - `ara/run.py`: `verification` for finalize;
  - `ara/cli.py`: register export; `gate … --exported`, finalize only, otherwise usage exit 2;
  - `tests/py/test_run.py`;
  - `docs/ARCHITECTURE.md`: §3 export, §4 module list, §8 adds `paper-final.md` and `export.json`;
  - `docs/DATABASE.md`: `export.json` and `paper-final.md`, and the ownership table.

**Interfaces:**
- Consumes: Tasks 1–4 (`pandoc.available`, `pandoc.to_docx`, `pandoc.missing_problem`, `refdoc.PATH`,
  `export.markdown`, `record.render`, `finalize.gate_finalize`, `finalize.approval_problem`, `finalize.warnings`).
- Produces:
  - `export.OUTPUTS = ("paper-final.md", "paper.docx", "process-record.md")`;
  - `export.MANIFEST = "export.json"`;
  - `export.run(slug: str) -> dict`: the manifest written;
  - `finalize.gate_exported(slug: str) -> list[Problem]`;
  - `cli_export.add_parsers(sub)` and `cli_export.cmd_export(args) -> int`;
  - `run.verification(slug, "finalize")` ends with `gate finalize <slug> --exported`.

- [ ] **Step 1: Write the failing tests** (on `finalized`, title-page.json, then `approve(d, "finalize")`).
  - `test_refuses_without_approval`: no approval → a Problem whose fix contains
    `bash scripts/stage.sh approve my-paper finalize`. None of `OUTPUTS` or `export.json` is written.
  - `test_refuses_stale_approval`: reword one Conclusion sentence after the approval → the Problem names `paper.md`
    and `reapprove`. Nothing is written.
  - `test_refuses_failing_stage_gate`: approve, then remove `integrity-2.json` → a Problem prefixed `revise gate: `.
    Nothing is written.
  - `test_without_pandoc` (fixture `{"pandoc:path": null}`):
    - exit 0;
    - `paper-final.md`, `process-record.md` and `export.json` exist, with `format` `markdown` and `pandoc` null;
    - stderr has `WHAT: Pandoc is not installed` and a FIX with `brew install pandoc`;
    - a `paper.docx` from an earlier export is removed;
    - the record says `Markdown only`.
  - `test_pandoc_failure_leaves_no_manifest`: a fake Pandoc exits 1 → exit 1, no `export.json`, and the earlier
    `export.json` is gone.
  - `@needs_pandoc test_docx_content`, all through `tests.fixtures.docx`:
    - the first paragraph's style is `Title` and its text is the paper title;
    - the next five are `TitlePage`, in D4 order, with `A. Student` and `[Instructor name]`;
    - the paragraph after the `AI Use Disclosure` heading has the text of run.json `disclosure.statement`, exactly;
    - the `Bibliography` paragraph texts equal `export.reference_texts`, which Task 3 ties to `ara refs --paper`; each
      paragraph's italic texts include its record's journal;
    - `word/document.xml` contains none of `&lt;!--`, `q:Q`, `ara:method` or `MATERIAL GAP`;
    - `Satisfaction` is a `Heading1` paragraph, and no `Heading1` reads `Introduction`;
    - `refdoc.key_values(paper.docx bytes)` equals `refdoc.EXPECTED`, so Pandoc carried the reference document;
    - a `word/header*.xml` holds `PAGE`.
  - `@needs_pandoc test_special_characters_survive`: `pandoc.to_docx(export.references_markdown([parts]))`, for a
    reference whose title is `A *star* [1] <b> @x_y -- 1. end`. The Bibliography paragraph text equals the joined
    parts exactly.
  - `test_gate_exported`:
    - after export, `ara gate finalize my-paper --exported` exits 0;
    - each subTest then gives exit 1 and a Problem naming the file:
      - a byte appended to `process-record.md`;
      - a byte appended to `paper-final.md`;
      - a byte appended to `paper.docx` (when present);
      - `export.json` removed;
      - a reapproval after a wording edit, with no re-export: `export.json was made under an earlier finalize approval`;
    - `ara gate review my-paper --exported` exits 2.
  - `test_verification_pins_exported`:
    - `run.verification("my-paper", "finalize")` ends with `gate finalize my-paper --exported`;
    - the other stages are unchanged;
    - `ara run status` warns for a feature list holding the old command;
    - `ara run repin` rewrites it.
- [ ] **Step 2: Run** `python3 -m unittest tests.py.test_export -v`. Expected: FAIL.
- [ ] **Step 3: Implement `export.run`.**
  - Problems, collected in order:
    - `finalize.approval_problem`;
    - every `run.STAGES` gate (a failing one prefixed `<stage> gate: `);
    - `finalize.gate_finalize`.
  - On any Problem, raise them all and write nothing.
  - Then:
    - remove `export.json`;
    - write `paper-final.md` (`markdown(slug, False)`);
    - with Pandoc, `to_docx(markdown(slug, True), refdoc.PATH, paper.docx)`; without it, remove `paper.docx` and keep
      the Problem as a notice;
    - render and write `process-record.md`, with `exported_as` set to
      `Word (DOCX) through Pandoc <v>, with paper-final.md` or `Markdown only (Pandoc not installed): paper-final.md`;
    - write `export.json` last.
  - Check paper.md's sha256 at the start and the end. If it moved: `paper.md changed while ara export ran`.
  - `cmd_export` prints `exported <slug>:` and each absolute path, the `finalize.warnings` lines, and the Pandoc
    notice on stderr when it applies.
- [ ] **Step 4: Implement `gate_exported`.**
  - It returns `run_gate("finalize")` Problems, plus the approval Problem.
  - Then `export.json` checks, each one Problem:
    - valid, with exactly the D5 keys;
    - `approval_sha256` equals the current `approvals/finalize.json`;
    - `paper_sha256` equals paper.md;
    - every file in `files` exists with that sha256;
    - `format` `docx` requires `paper.docx` in `files`.
  - The FIX is `run: python3 -m ara export <slug>`.
- [ ] **Step 5: Run** `make test-py`. Expected: PASS.
- [ ] **Step 6: Commit:** `feat(export): ara export writes the DOCX, the Markdown and the process record`.

### Task 6: the golden run, intake to export

**Files:**
- Create: `tests/fixtures/golden_run.py`, `tests/py/test_golden_run.py`.
- Modify:
  - `tests/fixtures/integrity.py`: `write_raw`, moved from `MethodTest.raw`;
  - `tests/py/test_method.py`: `raw` calls it;
  - `Makefile`: a `golden` target;
  - `docs/TESTING.md`: the golden path and `make golden`;
  - `docs/DATABASE.md` §6 and `docs/ARCHITECTURE.md` §4: `tests/golden-run/` becomes `tests/fixtures/golden_run.py`.

**Interfaces:**
- Consumes:
  - `make_golden`, `rounds.responded`, `rounds.rereviewed`, `approve`, `record_all`;
  - `export.run`, `finalize.gate_exported`.
- Produces:
  - `tests.fixtures.integrity.write_raw(d, name, query, window=WINDOW, source="OpenAlex") -> None`;
  - `tests.fixtures.golden_run.TITLE_PAGE = {"author": "A. Student", "course": "PSY 101: Research Methods"}`;
  - `tests.fixtures.golden_run.WORDING = ("Future work should follow newcomers over several years.", "Future studies should follow newcomers over several years.")`;
  - `tests.fixtures.golden_run.make_exported(slug="my-paper") -> str`. It builds:
    1. `make_golden` (intake through draft);
    2. `write_raw(d, "Q1-1", "one")`;
    3. `ara cost <slug> tests/fixtures/transcript.jsonl`;
    4. `rounds.responded` (integrity-1, round 1 major, response-1);
    5. `ara review packet <slug> --out`;
    6. `rounds.rereviewed(slug, "minor")`;
    7. the WORDING edit and `record_all` (the F2 wording pass);
    8. `ara integrity <slug> --final` and `ara gate revise`;
    9. title-page.json;
    10. `approve(d, "finalize")`;
    11. `ara export <slug>`.

    Each CLI step asserts exit 0. It returns the run folder.

- [ ] **Step 1: Write the failing tests.** `setUpClass` builds once under `ARA_FIXTURES=tests/fixtures/empty.json`,
  with `urllib.request.urlopen` patched to fail the test if it is called.
  - `test_every_section8_artifact`, the ARCHITECTURE §8 list:
    - `run.json`, `rq-brief.md`, at least one `raw/*.json`, `screening.csv`, `prisma.json`, `matrix.csv`, `quotes.csv`,
      `sources/` and `brief.md`;
    - `outline.md`, `paper.md` and `provenance.jsonl`;
    - `integrity-1.json`/`.md` and `integrity-2.json`/`.md`;
    - `inbox/packet.json`, the five `inbox/<role>.json`, `inbox/editor.json` and `inbox/response-1.json`;
    - in `review-1/` and `review-2/`: the five `<role>.json` and `.md`, `decision.json`/`.md`, `rejects.jsonl` and
      `paper.md`;
    - `response-1.json`/`.md` and `delta-1.json`/`.md`;
    - `approvals/{research-plan,research,plan,finalize}.json` and `cost.jsonl`;
    - `process-record.md`, `paper-final.md` and `export.json`;
    - `paper.docx` in a `@needs_pandoc` subtest.
  - `test_every_gate_passes`: `run_gate` is `[]` for every `gates.gate_names()` entry, and `gate_exported` is `[]`.
  - `test_record_tells_the_story`: the record names round 1 major and round 2 minor, every round-2 comment id under
    "Comments not answered", and `A. Student` nowhere (the title page is not in the record).
  - `@needs_pandoc test_golden_docx`:
    - the disclosure paragraph equals the run.json statement;
    - the Bibliography texts equal the `ara refs my-paper --paper` lines without `*`;
    - the title page has `A. Student` and `[Instructor name]`;
    - the body has `Future studies should follow` (the wording pass reached the DOCX).
  - `test_golden_mutations`. Each mutation is a subTest on a fresh `make_exported` in its own temp workspace, and each
    fails the right check:
    - a word changed in a `quotes.csv` quote → `gate_exported` names `quotes.csv` (the approval is stale);
    - a typed reference line changed in paper.md References → `gate_exported` names `paper.md` (the approval is
      stale), and `run_gate("draft")` has a References Problem. gate2 leaves draft-gate Problems to gate 1, so do not
      expect a `revise gate: draft gate:` one;
    - `process-record.md` edited → `gate_exported` names `process-record.md`.
- [ ] **Step 2: Run** `python3 -m unittest tests.py.test_golden_run -v`. Expected: FAIL (no module
  `tests.fixtures.golden_run`).
- [ ] **Step 3: Implement** the builder and `write_raw`. Add the `golden:` target, which runs the module with the
  test-py ARA_FIXTURES export. `make check` already runs it through `test-py`, so it runs once. Fix the docs.
- [ ] **Step 4: Run** `make golden` and `make check`. Expected: PASS.
- [ ] **Step 5: Commit:** `test(golden): a complete fixture run from intake to export`.

### Task 7: guard rules, /paper, agents, docs and the ara-7 step check

**Files:**
- Modify:
  - `avatars/academic/guardrails.json` and `tests/sh/academic-guard.sh`;
  - `.claude/commands/paper.md`;
  - the five reviewer agents and `.claude/agents/editor.md`: the length margins;
  - `avatars/academic/INSTRUCTIONS.md`;
  - `ara/decided.py`: the `keep_snapshot` docstring;
  - `docs/SECURITY.md`.
- Create: `tests/steps/ara-7.sh`.

- [ ] **Step 1: Write the must-block guard tests** (section `academic-export-write/-shell (finalize)`) and watch
  them fail:
  - Write `workspace/runs/x/paper.docx`;
  - Edit `workspace/runs/x/process-record.md`;
  - Write `workspace/runs/x/export.json`;
  - Write `workspace/runs/x/paper-final.md`;
  - `pandoc workspace/runs/x/paper.md -o workspace/runs/x/paper.docx`;
  - `cp /tmp/a.docx workspace/runs/x/paper.docx`;
  - `cp workspace/runs/x/paper.docx ~/Desktop/` (D10);
  - `echo hi > workspace/runs/x/process-record.md`;
  - `rm workspace/runs/x/export.json`;
  - `textutil -convert docx a.html -output workspace/runs/x/paper.docx`;
  - `python3 -c "open('workspace/runs/x/process-record.md','w')"`;
  - `cd workspace/runs/x && cp /tmp/p.md process-record.md`.
- [ ] **Step 2: Write the must-allow tests:**
  - `python3 -m ara export x`;
  - `python3 -m ara gate finalize x --exported`;
  - `cat workspace/runs/x/process-record.md`;
  - `open workspace/runs/x/paper.docx`;
  - `ls workspace/runs/x`;
  - Edit `workspace/runs/x/paper.md`;
  - Write `workspace/runs/x/title-page.json`;
  - `echo hi > workspace/runs/x/inbox/note.md`.
- [ ] **Step 3: Add the rules.**
  - `academic-export-write`, path `(?i)(?:^|/)runs/[^/]+/(?:paper\.docx|paper-final\.md|process-record\.md|export\.json)$`.
  - `academic-export-shell` uses the revise-shell writer verbs plus `\bpandoc\b`, `\btextutil\b`, `\bsoffice\b` and
    `\blibreoffice\b`, with:
    - the name match `(?<![\w.-])(?i:paper\.docx|paper-final\.md|process-record\.md|export\.json)(?![\w.-])`;
    - `find -delete/-exec` when the command names one of them;
    - inline interpreters (not `-m ara`) naming `docx`, `process-record`, `paper-final` or `export.json`.
  - Each rule gets a `why` and a `fix`. The fix: `run python3 -m ara export <slug>; open or read the files where they
    are, and ask the user to copy them elsewhere`.
  - Run `bash tests/sh/academic-guard.sh`. Expected: 0 failures.
- [ ] **Step 4: /paper** (at most 80 lines; `bash tests/project.sh` stays green):
  - The description line adds "finalize and export".
  - Row 13 Final opens: "After a round-2 `accept` or `minor` you may first make one wording-only pass for the round-2
    comments, under the freeze (re-record each edited section); no new review round".
  - The End row lists the round-2 comments by id and severity, says the process record will list them as not
    answered, and continues with step 14.
  - Row 14 Finalize:
    - ask the user for the title page (author, affiliation, course, instructor, due date). Never invent one. Write only
      the fields they give to `workspace/runs/<slug>/title-page.json` with the Write tool;
    - gate: `python3 -m ara gate finalize <slug>`.
  - STOP row: tell the user to run, in their own terminal, `bash scripts/stage.sh approve <slug> finalize` (it
    rechecks every reference against Crossref). Wait for `approval finalize … given at <ts>`, with no `stale`.
  - Row 15 Export:
    - `python3 -m ara export <slug>`; on the Pandoc notice, tell the user the install command;
    - mark it with `bash scripts/verify-feature.sh workspace/runs/<slug>/feature_list.json stage-finalize`;
    - tell the user the paths of `paper.docx` (or `paper-final.md`) and `process-record.md`;
    - never edit, copy or convert those files.
- [ ] **Step 5: Agents and instructions.**
  - The five reviewers: `at most 1500 characters` becomes `at most 1,400 characters (ara refuses over 1,500)`.
  - The editor: `at most 2,800 characters (ara refuses over 3,000)`.
  - INSTRUCTIONS.md replaces "finalize comes in the next milestone, not built yet" with stage 7: finalize → `ara gate
    finalize` → the user approves → `ara export`.
  - The `keep_snapshot` docstring reads `With backfill (revise start, or ara integrity --final for a round-1 accept)`.
- [ ] **Step 6: SECURITY.**
  - A new threat row: "Agent hand-writes, converts or edits the exported paper or process record".
    - Enforced in code: `ara export` requires a current finalize approval; `export.json` hashes and
      `ara gate finalize --exported` re-check them.
    - Best effort: the two guard rules.
    - Limits: a script file the agent writes and runs is the R11 class; the backstop is `--exported` and the user's
      reading.
  - The authorization matrix Reader row names `paper.docx`, `paper-final.md` and `process-record.md`.
- [ ] **Step 7: `tests/steps/ara-7.sh`** (modelled on ara-6.sh) checks that:
  - `finalize` is in `gates._BUILT`;
  - the unit modules pass: test_pandoc, test_refdoc, test_finalize, test_export_md, test_record, test_export and
    test_golden_run;
  - the committed reference document has `refdoc.EXPECTED` values;
  - stage-finalize.sh and the guard suite pass, and both export rule ids exist;
  - check.yml has `apt-get install -y pandoc`, `brew install pandoc` and `ARA_REQUIRE_PANDOC`;
  - `run.verification` for finalize ends with `--exported`;
  - paper.md mentions `ara gate finalize <slug>`, `stage.sh approve <slug> finalize`, `ara export <slug>`,
    `title-page.json` and `stage-finalize`, and is 80 lines or fewer;
  - the reviewers say `1,400 characters`, and the editor says `2,800 characters`;
  - the six agent files keep exactly `tools: Read`.

  Run `bash tests/steps/ara-7.sh && make check`. Expected: all `ok`, exit 0.
- [ ] **Step 8: Commit:** `feat(finalize): export guard rules, /paper finalize steps, ara-7 step check`.

### Task 8: real run, finalize remote-work-wellbeing (controller-run)

- [ ] **Step 1: Ask the user first, and do nothing else until they answer.**
  - The title page: author, affiliation, course, instructor and due date, or placeholders for any of them.
  - That the real-run-6 workspace (`ARA_WORKSPACE=/var/folders/5j/06sr102s58l3qdg2wy4p_51r0000gn/T/tmp.7xLLcYZNtJ`)
    still exists. If it does not, stop and ask.
  - Whether to make the wording pass for journal-fit-1 and devils-advocate-1.
  - The approval runs HEAD's code, so the M7 commits must exist before the user approves.
  - The user's Pandoc version (`pandoc --version`).
- [ ] **Step 2: Wording pass and gate 2.**
  - Edit within the freeze and run `ara draft record` for each edited section.
  - `ara integrity remote-work-wellbeing --final`, then `ara gate revise`, then `verify-feature … stage-revise`.
  - `ara run repin remote-work-wellbeing` (the D3 verification).
  - A tool defect found here is fixed test-first.
- [ ] **Step 3: Title page and gate.** Write `title-page.json` with only the user's values, then
  `ara gate finalize remote-work-wellbeing`.
- [ ] **Step 4: STOP for the approval.** The user runs `ARA_WORKSPACE=<path> bash scripts/stage.sh approve
  remote-work-wellbeing finalize` in their own terminal. It needs the network for the recheck. Confirm with
  `ara run status`.
- [ ] **Step 5: Export.**
  - `ara export remote-work-wellbeing`, then `ara gate finalize remote-work-wellbeing --exported`, then
    `verify-feature … stage-finalize`.
  - The user opens `paper.docx` in Word and reports on: the font and spacing, the margins, the title page lines, the
    page numbers top right, the heading levels, the reference hanging indent and order, and the disclosure.
- [ ] **Step 6: Write `docs/notes/real-run-7.md`:**
  - the wording-pass edits and the integrity-2 verdict;
  - the approval (rechecked);
  - the export format and Pandoc version;
  - the record's unanswered comments;
  - the user's Word findings;
  - refusals and defects.
- [ ] **Step 7: Controller.** Add the EXECUTION_PLAN Step 7 checkpoint. Mark `ara-7` via `scripts/verify-feature.sh`
  only as the user rules on the examples question (Open Questions 2).

## Review Focus
1. **A reference title with Markdown- or Pandoc-active characters** (`*`, `_`, `[1]`, `<b>`, `@x`, `--`, a leading
   `1.`). The DOCX text must equal `ara apa` exactly, never italicised, linked, smart-quoted or turned into a list.
   Owned by Task 3 (`test_md_text`) and Task 5 (`test_special_characters_survive`).
2. **Title-page values the user typed with markup, control characters or great length** (`Jane *Doe*`,
   `\x1b[2J`, 500 characters). They are refused by name, or printed literally, and never reach the DOCX as
   formatting or escapes. Owned by Task 2 (`test_title_page_validation`). Task 3 adds to `test_docx_variant_layout`:
   `{"author": "Jane *Doe*"}` appears as `md_text("Jane *Doe*")`.
3. **Pandoc present but too old, or failing mid-conversion.** No half export: no `export.json`, no stale `paper.docx`
   accepted, and a WHAT/WHY/FIX naming the cause. Owned by Task 1 (`test_too_old_is_missing`,
   `test_to_docx_failure_is_a_problem`) and Task 5 (`test_pandoc_failure_leaves_no_manifest`).
4. **The user re-approves after a late wording edit, or approved with a pre-M7 input list.** `export` and `--exported`
   name the stale input and the `reapprove` line; a re-export replaces every output; the record lists both approvals.
   Owned by Task 2 (`test_pre_m7_approval_is_stale`), Task 4 (`test_approval_history_listed`) and Task 5
   (`test_gate_exported`: the reapproval subTest).
5. **paper.md saved with CRLF and a BOM, or with a comment spanning lines inside a paragraph.** It exports exactly as
   the LF original, with no `-->` remnants or merged paragraphs. Owned by Task 2 (`test_strip_comments`) and Task 3
   (`test_markers_stripped_both_variants`).

## Open questions for the user
1. **`examples/` (F10, out of scope here).** Which topic, and confirm open-access (CC BY) sources only. It needs a full
   live run with token use, after this milestone.
2. **ara-7's own "Done when"** reads "Golden DOCX checks; examples published locally" (EXECUTION_PLAN step 7 and the
   work feature list). Should ara-7 pass on this plan's step check, with examples split into their own feature, or
   stay open until examples exist?
3. **Title-page details for the real run** (Task 8): author, affiliation, course, instructor and due date, or
   placeholders.
4. **Copies of exported files (D10).** The guard denies the agent `cp workspace/runs/<slug>/paper.docx ~/Desktop/`,
   following R12. Is that acceptable, or should copies out of the run be allowed?

## Deferred
- The quote normaliser and line-break hyphens (real-run-6 follow-up 3): a separate change to `evidence.normalise`,
  with recheck impact.
- QUOTE_IN_SOURCE in the draft gate, the Krishnan PDF, the unattached `Not` PDF, and the live dispatch of the
  Read-only agent types (real-run-6 follow-ups 4–7).
- A Calibri 11 pt option (DESIGN_SYSTEM §5 before this plan): ruled out by F4 for v1.
