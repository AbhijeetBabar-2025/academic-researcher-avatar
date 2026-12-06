# Foundation + Research Stage Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn the existing research-assistant academic avatar into the `ara` Python package inside this harness, publish-ready repo hygiene, and a research stage whose gate proves screening, PRISMA counts, verified references and verbatim quotes.

**Architecture:** `ara/` (Python 3.9 stdlib; pypdf lazily) is the only code that touches the network, the verified library and run manifests; agents call it as `python3 -m ara ...`. Each paper is a run folder `workspace/runs/<slug>/` with `run.json` (intake) and its own `feature_list.json` whose features are the stages; a stage becomes `passing` only through the template's `scripts/verify-feature.sh`, whose verification is `python3 -m ara gate <stage> <slug>`. Human approvals are files written only by `scripts/stage.sh approve`, protected by guard rules.

**Tech Stack:** Python 3.9 stdlib + unittest, bash 3.2 + jq (harness), pypdf 5.x (pinned, optional), GitHub Actions.

**Spec:** `docs/PRD.md`, `docs/ARCHITECTURE.md`, `docs/DATABASE.md`, `docs/SECURITY.md`, `docs/TESTING.md`, `docs/EXECUTION_PLAN.md` (steps 0b.3–1.6). Source being ported: `~/Documents/work/research-assistant/avatars/academic/` (read-only; copy, never move or edit).

## Global Constraints

- Python 3.9 compatible (no `match`, no `X | Y` types); stdlib only except `ara/adapters/pdf.py` importing pypdf lazily.
- Bash 3.2 + BSD tools: no `sed -i`, `readarray`, `declare -A`, `${v,,}`.
- Errors: raise `ara.util.Problem(what, why, fix)`; CLI prints `WHAT:/WHY:/FIX:` to stderr, exit 1; usage errors exit 2.
- Every external call lives in `ara/adapters/`; with env `ARA_FIXTURES=<json file>` adapters answer from that file by key (`openalex:search:<query>`, `crossref:<doi>`) and a missing key raises Problem (tests never reach the network).
- Paths: `ARA_WORKSPACE` (default `<repo>/workspace`); library `workspace/library/refs.json`; runs `workspace/runs/<slug>/`. `workspace/` is gitignored; `git ls-files workspace` stays empty.
- Slug `^[a-z0-9-]{3,60}$`; DOI stored lowercase; JSON 2-space indent + trailing newline; CSV UTF-8 with header.
- Requests carry `User-Agent: academic-researcher-avatar/0.1` and no personal details.
- Every guard rule gets a must-block and a must-allow test, written first.
- `make check` green after every task; tests zero-token, no network.
- Commit on `build/v1` only, conventional messages, message ends with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Never push.
- Never write text that disguises AI authorship; disclosure stays on.

## Review Focus

1. A DOI pasted with a URL prefix, uppercase, or trailing punctuation must resolve to the same library record (`norm_doi`), in search, screening, matrix, quotes and paper. → Task 1 and Task 7 tests.
2. A quote that differs from the source only by line breaks, hyphenation at a line end, curly vs straight quotes or ligatures (ﬁ) must still match; a changed word or number must not. → Task 8 tests.
3. A PDF that is a scan (no text), encrypted, over 50 MB or over 300 pages must produce a recorded screening row with a reason, never a crash or a silent skip. → Task 7 tests.
4. Running `ara search` twice with overlapping results must not duplicate screening rows, and PRISMA counts must still equal screening.csv. → Task 6 tests.
5. A slug or file name with `..` or `/` must be refused before any file is written. → Task 4 tests.

---

### Task 1: `ara` package from scholar.py (step 0b.3, part 1)

**Files:**
- Create: `ara/__init__.py`, `ara/__main__.py`, `ara/cli.py`, `ara/util.py`, `ara/paths.py`, `ara/adapters/__init__.py`, `ara/adapters/http.py`, `ara/adapters/openalex.py`, `ara/adapters/crossref.py`, `ara/library.py`, `ara/apa.py`, `ara/citecheck.py`
- Create: `tests/fixtures/openalex-search.json`, `tests/fixtures/crossref-work.json` (copied from the source avatar's `tests/fixtures/`)
- Create: `tests/sh/scholar.sh` (port of source `tests/run.sh`), `tests/py/test_paths.py`
- Modify: `Makefile` (targets below)

**Interfaces:**
- Produces: `ara.util.Problem(what, why, fix)`; `ara.paths.workspace() -> str`, `library_path() -> str`, `run_dir(slug) -> str` (validates slug, raises Problem); `ara.adapters.http.get_json(url, fixture_key) -> dict|None`; `ara.library.norm_doi(s) -> str`, `load() -> list[dict]`, `save(lib)`, `add(doi, allow_types=()) -> dict`, `lookup(lib, dois) -> list[dict]`; `ara.apa.reference(rec) -> str`, `citations(rec) -> list[str]`, `sentence_case(title) -> str`; `ara.citecheck.verify_file(path, lib, matrix=None, refs_only=False) -> list[Problem]`.
- CLI (`python3 -m ara`): `search`, `add`, `apa`, `cite`, `title`, `verify` with the same arguments and output as `scholar.py`.

- [ ] **Step 1: Port the tests.** Copy the source `tests/run.sh` to `tests/sh/scholar.sh`; change only: repo root = two levels up; `SCHOLAR_FIXTURES` → `ARA_FIXTURES`, fixture keys `openalex:search` → `openalex:search:<query used in the test>`; `sc()` → `python3 -I -m ara` run with `cwd=$H` and `ARA_WORKSPACE=$H/workspace`; helper imports use `ara.apa.reference` / `ara.apa.citations`; library/report paths → `$H/workspace/...`. Test names and expected strings unchanged.
- [ ] **Step 2: Run `bash tests/sh/scholar.sh`.** Expected: fails (no module `ara`).
- [ ] **Step 3: Split `scholar.py` into the modules above** without behaviour changes; `paths.py` reads `ARA_WORKSPACE`; `library.add` writes the abstract (if OpenAlex/Crossref gives one) to `workspace/library/abstracts/<doi-slug>.txt` where `doi-slug = re.sub(r"[^a-z0-9]+", "-", doi).strip("-")`.
- [ ] **Step 4: `tests/py/test_paths.py`:** `test_default_workspace_is_repo_workspace`, `test_env_overrides_workspace`, `test_run_dir_rejects_traversal` (slugs `../x`, `a/b`, `AB`, `ab` raise Problem), `test_norm_doi_variants` (`https://doi.org/10.1/ABC.`, `doi: 10.1/abc`, `10.1/abc` → `10.1/abc`).
- [ ] **Step 5: Makefile.** `PY ?= $(shell [ -x .venv/bin/python ] && echo .venv/bin/python || echo python3)`; `test-py: $(PY) -m unittest discover -s tests/py -t .`; `test-sh: for f in tests/sh/*.sh: bash $f`; `test-core: bash tests/run.sh && bash scripts/test-avatars.sh && bash tests/project.sh`; `test: test-core test-sh test-py`; `lint` adds `$(PY) -m py_compile` over `ara/**/*.py`.
- [ ] **Step 6: Run `make check`.** Expected: 129 core + 18 project + all ported scholar tests (same count as source, 91) + new py tests pass.
- [ ] **Step 7: Commit** `feat(0b.3): ara package ported from scholar.py`.

### Task 2: Academic avatar and workspace (step 0b.3, part 2)

**Files:**
- Create: `avatars/academic/{avatar.json,INSTRUCTIONS.md,guardrails.json,feature_list.json,progress.md,verify.sh,docs/method.md}` (from source, adapted)
- Create: `tests/sh/academic-guard.sh`, `tests/steps/ara-0b3.sh`
- Modify: `.gitignore` (already has `workspace/`), `avatars/work/progress.md`

**Interfaces:**
- Consumes: Task 1 CLI and paths.
- Produces: guard rule ids `academic-write-scope`, `academic-drafts-readonly`, `academic-drafts-shell`, `academic-library-tamper`, `academic-library-shell`, `academic-proquest-automation`, `academic-no-messages`, `academic-new-dependency` with paths moved to `workspace/`; `academic-git-add-workspace` (ask on `git add` naming `workspace`).

- [ ] **Step 1: Write `tests/sh/academic-guard.sh`** (uses the template's guard via `HARNESS_DIR` copy and `.harness/active → ../avatars/academic`): for every rule above one must-block and one must-allow case. Paths: write scope = anything outside `workspace/` and `avatars/academic/` is denied for Edit/Write; drafts = `workspace/drafts/` and `workspace/runs/<slug>/drafts/`; library = `workspace/library/` (allowed only via `python3 -m ara`); `python3 -m ara verify workspace/runs/x/drafts/d.md` allowed.
- [ ] **Step 2: Run it.** Expected: fails (no academic avatar).
- [ ] **Step 3: Copy and adapt the avatar.** INSTRUCTIONS.md: replace "The writing boundary" with "Drafting and disclosure" — drafting on by default per PRD (AI-drafted sections recorded in provenance, disclosure required, user-written drafts read-only, never detector evasion); commands become `python3 -m ara ...`; paths become `workspace/...`. Keep method.md as is (DeerFlow credit stays). feature_list.json: one feature `academic-001` "ara toolkit tests pass" verified by `make test-sh test-py`. verify.sh: same checks, workspace paths.
- [ ] **Step 4: Copy the user's data** (copy only, never move) from the source avatar into `workspace/`: `library/refs.json`, `library/search-log.jsonl`, `reports/raw/*` → `workspace/library/raw/`, the brief and matrix → `workspace/runs/hospital-it-centralization/brief.md` and `matrix.csv`.
- [ ] **Step 5: `tests/steps/ara-0b3.sh`:** `bash scripts/avatar.sh validate academic`; `git ls-files workspace` empty; `ARA_WORKSPACE=workspace python3 -m ara verify workspace/runs/hospital-it-centralization/brief.md --matrix workspace/runs/hospital-it-centralization/matrix.csv` exits 0 when that folder exists (skip otherwise: CI has no workspace).
- [ ] **Step 6: Run** `bash tests/sh/academic-guard.sh && bash tests/steps/ara-0b3.sh && make check`. Expected: all pass.
- [ ] **Step 7: Commit** `feat(0b.3): academic avatar on the workspace layout` (workspace not staged).

### Task 3: Repository hygiene and CI (step 0b.4)

**Files:**
- Create: `README.md`, `LICENSE` (copy of avatar-harness-skills `LICENSE`, Apache-2.0), `CONTRIBUTING.md`, `SECURITY.md` (root policy: GitHub private vulnerability reporting), `.github/workflows/check.yml`, `requirements.txt`, `tests/steps/ara-0b4.sh`
- Modify: `NOTICE` (add: avatar-harness-skills template, Apache-2.0; DeerFlow method ideas, MIT; ARS ideas only, CC BY-NC 4.0, no text used)

- [ ] **Step 1: `tests/steps/ara-0b4.sh`:** files exist and non-empty; README contains no unproven claim words (`best`, `guarantee`) outside a "Goals" section; README states drafting + disclosure and the never-list (PRD §5 non-goals); workflow parses (`python3 -c "import json"` is not YAML — use `ruby -ryaml` if present else grep for `make check` and `permissions:\n  contents: read`).
- [ ] **Step 2: Run it.** Expected: fails.
- [ ] **Step 3: Write the files.** Workflow: ubuntu-latest + macos-latest, `actions/checkout@v4` (repo is SHA-1), install jq on Linux, `pip install -r requirements.txt` into `.venv`, `make check`. `requirements.txt`: `pypdf==5.1.0` with `--hash` line(s) from PyPI.
- [ ] **Step 4: Run** `bash tests/steps/ara-0b4.sh && make check`. Expected: pass. (CI green on GitHub needs the user's push: record as pending in the ledger.)
- [ ] **Step 5: Commit** `docs(0b.4): readme, licence, contributing, security policy and CI`.

### Task 4: Run manifest, stage list and human approvals (step 1.1)

**Files:**
- Create: `ara/run.py`, `ara/cost.py`, `scripts/stage.sh`, `templates/run.schema.json`, `tests/py/test_run.py`, `tests/py/test_cost.py`, `tests/sh/stage-guard.sh`, `tests/steps/ara-11.sh`
- Modify: `ara/cli.py`, `avatars/academic/guardrails.json`, `docs/DATABASE.md` (stage state moves from run.json to the run's `feature_list.json`)

**Interfaces:**
- Produces: `STAGES = ["intake","research","plan","draft","integrity","review","revise","finalize"]`; `APPROVALS = {"research-plan": "research", "research": "plan", "plan": "draft", "finalize": None}` (approval name → stage it unlocks); `ara.run.new(slug, intake: dict) -> str` creates `run.json`, `feature_list.json` (one feature per stage, id `stage-<name>`, verification `python3 -m ara gate <name> <slug>`), `approvals/`, `sources/`, `raw/`; `ara.run.load(slug) -> dict` validates against the schema (DATABASE §run.json minus `stages`); `ara.run.approved(slug, name) -> bool`; `ara.cost.measure(transcripts) -> dict`, `ara.cost.check(slug, transcripts) -> int` (0 ok, 1 ≥80% of `token_cap`, 2 over) appending to `cost.jsonl`.
- CLI: `ara run new <slug> --topic T [--angle A] [--instructions I] [--paper-type literature-review] [--words 3000] [--from 2015] [--to <this year>] [--token-cap 2000000]`; `ara run status <slug>`; `ara cost <slug> <transcript>...`.
- `scripts/stage.sh approve <slug> <name> [note]` writes `approvals/<name>.json` `{stage, approved_by:"human", ts, note, run_sha256}`; refuses twice; refuses unknown names.

- [ ] **Step 1: Tests first.** `test_run.py`: `test_new_creates_manifest_and_stage_features` (8 features, all not_started), `test_bad_slug_refused`, `test_load_rejects_missing_disclosure_when_drafting`, `test_words_out_of_range` (999, 15001 refused), `test_approved_false_until_file`. `test_cost.py`: uses the plugin transcript fixture copied to `tests/fixtures/transcript.jsonl` (3165 tokens) — cap 100000 → 0, 3500 → 1, 3000 → 2. `stage-guard.sh`: deny agent `bash scripts/stage.sh approve x research` and writes to `workspace/runs/x/approvals/a.json` (Edit/Write and shell `>`), deny Edit/Write of `workspace/runs/x/run.json`; allow `python3 -m ara run status x`, allow writing `workspace/runs/x/brief.md`; human path: `stage.sh approve` run directly works and is refused a second time. Core rule `core-pass-state-gate` already covers the run `feature_list.json` — add a test proving it.
- [ ] **Step 2: Run them.** Expected: fail.
- [ ] **Step 3: Implement** run.py, cost.py (logic adapted from avatar-harness-skills `skills/harness-evals-cost/scripts/session_cost.py`, credit in a comment), stage.sh, guard rules `academic-approval-shell`, `academic-approvals-write`, `academic-run-manifest-write`.
- [ ] **Step 4: `tests/steps/ara-11.sh`** runs the three new suites. **Run** it and `make check`. Expected: pass.
- [ ] **Step 5: Commit** `feat(1.1): run manifest, stage features, human approvals and token cap`.

### Task 5: Research-question brief and search plan gate (step 1.2)

**Files:**
- Create: `templates/rq-brief.md`, `ara/gates.py`, `tests/py/test_gate_research_plan.py`, `tests/steps/ara-12.sh`
- Modify: `ara/cli.py`

**Interfaces:**
- Produces: `ara.gates.run_gate(stage, slug) -> list[Problem]`; CLI `ara gate <stage> <slug>` exits 0 iff no problems; gate `research-plan` checks `rq-brief.md` has headings `## Question`, `## Sub-questions`, `## Inclusion criteria`, `## Exclusion criteria`, `## Search phrases` (≥3 bullet phrases), `## Years` matching run.json; each section non-empty. Gate `intake` = run.json validates.
- [ ] **Step 1:** tests: missing each section fails naming it; 2 phrases fails; years mismatch fails; template filled with sample content passes.
- [ ] **Step 2:** run, expect fail. **Step 3:** implement. **Step 4:** `ara-12.sh` + `make check` pass. **Step 5:** commit `feat(1.2): research-question brief gate`.

### Task 6: Search, screening and PRISMA counts (step 1.3)

**Files:**
- Create: `ara/screening.py`, `tests/py/test_screening.py`, `tests/steps/ara-13.sh`
- Modify: `ara/adapters/openalex.py` (filter `title_and_abstract.search:<phrase>`), `ara/cli.py`

**Interfaces:**
- Produces: `ara search <slug> "<phrase>" --qid Q1 [--limit 25]` saves `raw/<qid>-<n>.json`, appends new candidates to `screening.csv` (columns per DATABASE), auto-deciding deterministic exclusions (`DUPLICATE` by DOI or normalised title, `NO_DOI`, `OUT_OF_RANGE`, `RETRACTED`, `NOT_PEER_REVIEWED_VENUE`) and leaving others `decision` empty for the agent; `ara prisma <slug>` writes `prisma.json` and raises Problem when any row is undecided, a code is unknown, `OTHER` lacks a note, or an `include` DOI is not in the library. `REASON_CODES` as in DATABASE.
- [ ] **Step 1:** tests with fixtures: second identical search adds 0 rows and marks nothing twice; same paper with different DOI casing is one row; PRISMA totals equal screening counts; undecided row fails prisma naming the DOI; `OTHER` without note fails.
- [ ] **Step 2–4:** fail, implement, `ara-13.sh` + `make check` pass. **Step 5:** commit `feat(1.3): screening with reason codes and PRISMA counts`.

### Task 7: Corpus-first PDFs (step 1.4)

**Files:**
- Create: `ara/adapters/pdf.py`, `ara/corpus.py`, `tests/fixtures/pdf/` (generated by `tests/fixtures/make_pdfs.py`: a 2-page text PDF containing a DOI and known sentences, an image-only PDF, an encrypted PDF), `tests/py/test_corpus.py`, `tests/steps/ara-14.sh`
- Modify: `ara/cli.py`, `avatars/academic/guardrails.json` (`academic-corpus-readonly`: deny Edit/Write/shell-write on `workspace/runs/*/sources/*.pdf`)

**Interfaces:**
- Produces: `ara.adapters.pdf.extract(path, max_pages=300, max_bytes=50*1024*1024, timeout=60) -> list[str]` (one string per page; runs pypdf in a subprocess; Problem with reason `SCAN_NO_TEXT|ENCRYPTED|TOO_LARGE|TOO_MANY_PAGES|TIMEOUT|PYPDF_MISSING`); `ara corpus scan <slug>` writes `sources/<doi-slug>.txt` with `\f` page breaks and adds `origin=corpus` rows to screening.csv; a PDF it cannot use gets a row with `decision=exclude`, `reason_code=OTHER`, note = the reason (never skipped).
- [ ] **Step 1:** tests (skip with a message when pypdf is missing; `make_pdfs.py` uses pypdf to write fixtures, so fixtures are committed binaries generated once): DOI found and text extracted with page breaks; scan PDF → row with `SCAN_NO_TEXT` note; encrypted → row; 50 MB limit via a sparse temp file; guard must-block/allow for the PDF rule.
- [ ] **Step 2–4:** fail, implement, `ara-14.sh` + `make check` pass. Install pypdf for local runs: `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt` (declared in Task 3). **Step 5:** commit `feat(1.4): corpus-first PDF extraction and screening`.

### Task 8: Quotes checked against stored source text (step 1.5)

**Files:**
- Create: `ara/evidence.py`, `tests/py/test_evidence.py`, `tests/steps/ara-15.sh`
- Modify: `ara/citecheck.py` (matrix rows must be included DOIs), `ara/cli.py`

**Interfaces:**
- Produces: `ara.evidence.normalise(text) -> str` (NFKC, ligatures, curly→straight quotes, dashes → `-`, join `-\n` line-end hyphenation, collapse whitespace, casefold); `ara.evidence.check_quotes(slug) -> list[Problem]` — each `quotes.csv` row: DOI in library and included in screening; quote found in `sources/<doi-slug>.txt` (page given must contain it) or, when the matrix row says `evidence_from=abstract`, in `workspace/library/abstracts/<doi-slug>.txt`; ids unique `^Q\d+$`; on miss, Problem fix shows the closest passage (`difflib.SequenceMatcher`, ratio shown). CLI `ara quotes check <slug>`.
- [ ] **Step 1:** tests: line break / hyphenation / curly quote / ligature variants match; one changed word fails; one changed number fails; wrong page fails naming the right page; abstract-only source works only with `evidence_from=abstract`.
- [ ] **Step 2–4:** fail, implement, `ara-15.sh` + `make check` pass. **Step 5:** commit `feat(1.5): quote-in-source checks`.

### Task 9: Research gate, `/paper` command and a real run (step 1.6)

**Files:**
- Create: `.claude/commands/paper.md`, `templates/brief.md`, `tests/py/test_gate_research.py`, `tests/steps/ara-16.sh`, `docs/notes/real-run-1.6.md`
- Modify: `ara/gates.py`, `avatars/academic/INSTRUCTIONS.md` (stage workflow)

**Interfaces:**
- Consumes: Tasks 4–8.
- Produces: gate `research` = approval `research-plan` exists; prisma passes; every included DOI has a matrix row; quotes check passes; `brief.md` has the template sections and passes `citecheck.verify_file` with the matrix. `/paper new|status|next` command text drives the agent through intake → research using `python3 -m ara` and tells the user when to run `scripts/stage.sh approve`.
- [ ] **Step 1:** tests on a fixture run folder built in a temp workspace: complete run passes; missing approval fails; one quote mutated fails; one included DOI without matrix row fails.
- [ ] **Step 2–4:** fail, implement, `ara-16.sh` + `make check` pass.
- [ ] **Step 5: Real run (network, no model spend beyond this session):** `ARA_WORKSPACE=$(mktemp -d)` on the public topic "remote work and employee wellbeing", 3 phrases, screen, add ≥5 DOIs, matrix + quotes from abstracts, brief; human approval simulated only by the controller running `stage.sh` directly in that temp workspace; `ara gate research` exits 0. Record commands, counts and any defects in `docs/notes/real-run-1.6.md` (no copyrighted text beyond short quotes).
- [ ] **Step 6:** commit `feat(1.6): research gate, /paper command and first real run`.

### Task 10: Benchmark protocol draft (step 0b.5, draft only)

**Files:**
- Create: `evals/BENCHMARK.md`, `tests/steps/ara-0b5.sh`

**Interfaces:**
- Consumes: PRD §2 success metrics, TESTING evals layer.
- Produces: a protocol the user approves later (step stays `blocked` until then).

- [ ] **Step 1: `tests/steps/ara-0b5.sh`:** file has headings `## Systems compared` (plain Claude, ARS in a separate sandbox project, ARA), `## Topics` (3 rows, each `TBD by user` until approved), `## Scoring` with metric ids `REF_FABRICATED`, `REF_METADATA_WRONG`, `CLAIM_UNSUPPORTED`, `APA_ERROR` and how each is counted (Crossref lookup per reference; claim sample of 20 sentences per paper checked against sources), `## Procedure`, `## Cost cap` (user-approved USD cap per system per topic), `## Licence note` (ARS CC BY-NC 4.0: evaluation only, nothing copied).
- [ ] **Step 2:** fail, write the doc, pass with `make check`.
- [ ] **Step 3:** commit `docs(0b.5): benchmark protocol draft`.
