# ARCHITECTURE: academic-researcher-avatar

Purpose: how the harness is built, where everything lives, and the rules that keep it maintainable.

## 1. System overview
```
User (Claude Code session; later: local web app)
   │ prompts, approvals (human-only command)
   ▼
Claude Code ── hooks ──► kernel/hooks: guard (PreToolUse), session-start, audit-log, verify-gate (Stop)
   │                         ▲ rules: kernel/guardrails.json + avatars/academic/guardrails.json
   │ runs tools
   ▼
ara/ (Python package, the service layer)  ── adapters ──► OpenAlex, Crossref (HTTPS, no keys)
   │                                                     pypdf (local PDF text), Pandoc (DOCX)
   ▼
workspace/ (data layer, files, gitignored)
   library/refs.json      verified references (written only by ara)
   runs/<slug>/           one paper: run.json, stage artifacts, sources/, approvals/
```
Sub-agents (`.claude/agents/`) handle review and integrity judgement with fresh context and read-only tools.

## 2. Technology stack
| Layer | Choice | Why |
|---|---|---|
| Agent runtime | Claude Code (user's plan) | Hooks, sub-agents, sandbox; no API keys in v1 |
| Harness core | avatar-harness-skills template (bash 3.2 + jq) | Tested guard, Stop gate, avatars, verify-feature; 194 tests (plugin v0.2.0) |
| Pipeline logic | Python 3.9+ standard library, package `ara/` | Runs everywhere Claude Code does; no install for most users |
| PDF text | pypdf (pinned, optional import) | Pure Python, no system libraries |
| Export | Pandoc (optional system tool) | Markdown → DOCX with an APA 7 reference document |
| Scholarly data | OpenAlex (search), Crossref (verification) | Free, no keys, DOI-centred |
| Tests | bash behaviour tests + `python3 -m unittest` | Zero tokens, no network (fixtures) |
| CI | GitHub Actions, ubuntu + macos | Same matrix as the plugin |
| Web app (milestone 8) | Decided in its design round; blueprint defaults (TypeScript, React + Vite) are the starting point | Out of v1 |

## 3. Request lifecycle (one stage)
User asks or approves → agent reads `run.json` and the stage instructions → agent runs `ara` commands
(adapters fetch, verify, extract) and writes artifacts in the run folder (guard checks every write) → stage gate
(`ara gate <stage>`) runs → `scripts/verify-feature.sh` marks the stage passing only if the gate exits 0 →
user approves with `scripts/stage.sh approve`, which, in order: (1) in a git checkout copies `ara/` and `templates/`
from HEAD's blobs into a temp folder (no index, attributes, filters or replace refs) and refuses unless `scripts/`
and `kernel/` equal HEAD byte for byte; other uncommitted, untracked or ignored files are listed as warnings because
they cannot reach that copy (H5); `.git` must be a plain folder at the repo root, grafts are refused, and every
commit, tree and blob used is re-hashed against its id after `git fsck --full` passes (H6, H8); a `.git` git cannot
read is refused, and with no `.git` at all the human must confirm at the terminal (`--yes` ignored); the approval records the commit as `head_sha`; (2) lists every earlier approval of the run with the code commits since
the latest approval's `head_sha` (`head_sha..HEAD`, so a backdated commit still shows; commits behind `head_sha` are skipped, and past 5000 commits
the list comes from `git log` and the terminal answer is required) and asks the human to confirm
them on the terminal; (3) re-runs the gate in strict mode (R28: no fixtures, workspace pinned, full-text PDFs
re-extracted) from that copy under a probed system python3 3.9+ that is not inside the repo, isolated from the repo
root and `.venv` (H3; only the PDF worker uses `.venv`, found through `ARA_ROOT`); (4) for `research` and `finalize`, runs `ara recheck` the same way,
re-fetching every included reference from Crossref and abstract evidence from OpenAlex (N-C1); and only then writes the
approval with the sha-256 of the approved inputs and `rechecked`. Later gates refuse a changed input until the user
runs `stage.sh reapprove`.

Screening decisions in the research stage go through `ara screen` (decide one row, import a batch all or nothing,
list as a table or JSON): the agent proposes a decision for each row, the user sees the list and may override any
decision with `--override`, and the command checks each decision by the rules `ara prisma` counts with. The JSON list is
the interface a future UI uses (docs/DATABASE.md, screening.csv).

`ara corpus scan` (ara/corpus.py) reads the user's PDFs in `sources/`. It identifies each PDF (ara/corpus_match.py)
by title before DOI: a screened paper whose title is in the first 2 pages (normalised as quotes are) is that paper,
and the PDF becomes its full text (`sources/<doi-slug>.txt` and a `sources/manifest.json` entry; no screening row, no
PRISMA change), unless page 1 shows another DOI. Only without a title match does the first DOI on page 1 count.
When it is unclear which paper a PDF is, the scan reports it and changes nothing (R15). Any other PDF becomes a
`corpus` screening row. A re-scan identifies every row an earlier scan wrote again, removes or replaces it, deletes
text written under a wrong name, and keeps every other screening.csv row byte for byte (docs/DATABASE.md, sources/).

The plan stage (`outline.md`) follows the same path: `ara template outline` writes the skeleton, the agent fills it from
the matrix and quotes, `ara gate plan` checks it (every claim carries a `[Qn]` or a `[MATERIAL GAP: ...]` tag), and
`stage.sh approve <slug> plan` records the sha-256 of the research inputs plus `outline.md` with `rechecked: false`
(the plan adds no DOIs; the research approval already rechecked them).

The draft stage (`paper.md`) builds on the approved plan: `ara template paper` writes the skeleton from outline.md
and run.json, the agent drafts each section from the outline's claims (each cited paragraph links a quote with
`<!-- q:Qn -->`, each outline gap stays a `[MATERIAL GAP: ...]` tag), fills References with `ara refs <slug> --paper`,
and appends a provenance line per section with `ara draft record` (`--author user` only for the user's own edits: it
writes only after the user answers `y` on their own terminal, which the assistant's commands do not have; the guard
rules around it are best effort, see SECURITY.md). `ara gate draft` checks the format, the quote links against the citations, the gaps, the word total, the
references, the disclosure and that every section's latest provenance line matches its current hash, and it runs the
plan gate and checks the plan approval (docs/DATABASE.md, paper.md). There is no human approval after the draft.

The integrity stage reads the draft directly. `python3 -m ara integrity <slug>` refuses while `ara gate draft` has
Problems (printed prefixed `draft gate: `), except Problems that only concern gap tags. It then runs the nine
deterministic checks of `ara/integrity.py` (references, citations, quotes against the stored sources, numbers against
the linked quotes, cited paragraphs, gaps, retractions, disclosure), writes `integrity-1.json` and `integrity-1.md`,
appends the verdict to `integrity-1.history.jsonl`, and exits 1 on FAIL. A draft with any `[MATERIAL GAP` tag fails
(GAPS_RESOLVED): the gap is resolved with new evidence or by dropping the claim, and both routes need the user's
reapproval. After FAIL verdicts on 3 different versions of paper.md in a row (since the latest plan approval) it
prints a STOP line: the agent stops and asks the user (section 7). `ara gate integrity` passes only when the draft
gate passes and the report is PASS and current: paper.md, quotes.csv, outline.md, screening.csv and the cited library
records still have the hashes the report recorded. The gate also runs the nine checks again and fails on any failure,
so the checks decide, not the stored verdict (a report edited or copied into place, or a source text changed after the
report, cannot pass). Checker notes are advisory and never change the verdict.

The review stage starts only when `ara gate integrity` passes. `ara review packet <slug> --out` writes the packet to
`inbox/packet.json` (pretty-printed; long text is a list of short strings, so no line passes 2000 characters and the
Read tool never cuts one). Five reviewer sub-agents, which have only the Read tool, read that file and
return review JSON, which `ara review record` validates and stores as `review-1/<role>.json` and `.md` (a refused review
is regenerated once, then the user is asked). `ara review decide` checks the editor's `{decision, rationale}` against
the decision floor computed from the five stored reviews (a score of 1 or 3+ major comments: major; any comment or a
score of 3 or lower: minor; else accept): the editor may go stricter, never lighter, rejects only over a major floor, and
names the comment ids it rests on. `ara gate review` re-validates the stored reviews and decision.json, recomputes the
floor and fails on a missing, stale or hand-edited review or a downgraded decision (docs/DATABASE.md, review-N). There is
no human approval after review; a valid `reject` completes the round and /paper stops the run there.

The revise stage follows a `minor` or `major` decision (ruling D2): the main agent revises paper.md and answers every
comment (`ara revise respond` computes the delta itself), round 2 re-reviews, and a round-2 `major` gets one frozen
final revise. Once round 1 is decided, `ara integrity <slug>` and `ara integrity notes` refuse and name `--final`:
integrity-1 is the record of round 1, so `ara gate integrity` then checks only that it is intact, PASS and of
`review-1/paper.md`, not the current inputs (evidence changed after round 1 goes through the user's reapproval, and gate
2 re-runs every check against it). After the final decision (round 1 `accept`, round 2 `accept` or `minor`, or response-2 recorded),
`python3 -m ara integrity <slug> --final` refuses while the content freeze is broken (every edit after the final
decision, gate-2 fixes included) or the draft gate has Problems, then runs the nine checks on the revised paper and
writes `integrity-2.json`/`.md` with `regressions` (checks that passed at gate 1 and fail now); its verdict is PASS only
with no failure at all (zero regressions, no new failures), and it prints the STOP line after 3 FAILs as gate 1 does.
`ara gate revise` (`ara/gate2.py`) re-validates everything from files: `ara gate review` for every round, the final
decision (a round 2 not yet decided fails, naming the next command), each required response and delta, the freeze,
and integrity gate 2 on the current paper.md against the gate-1 report it was computed from. A rejected run gives only
the Problem that says it ended. Export stays blocked while gate 2 fails.

The finalize stage follows a passing `ara gate revise` (decisions F1, D3). `ara gate finalize` (`ara/finalize.py`) is
the export precondition: gate revise (its Problems prefixed `revise gate: `), no visible `[MATERIAL GAP` tag in
paper.md (a tag inside a comment is stripped like any comment), the export's own paper.md checks
(`export.text_problems`: a `# <title>` line and no Pandoc `:::`, `{=` or `<div` syntax, so the user never approves a
paper the export refuses), and a valid `title-page.json` when there is one; title
fields the user left out print a placeholder and a `WARNING` line, not a Problem. The user then runs
`stage.sh approve <slug> finalize`, which runs this gate in strict mode and the live recheck, and records the sha-256 of
the paper and the review and revise record (D1); a missing optional input is recorded `""` and stays current while it
is still missing (D2). `finalize.approval_problem` refuses an approval whose inputs changed, until the user runs
`stage.sh reapprove <slug> finalize`.

`ara export <slug>` (`ara/export.py`, `ara/cli_export.py`; decisions F1, D5, F3/D6, F6/D9) refuses, writing nothing,
unless the finalize approval is current, every stage gate in `run.STAGES` passes (a failing one prefixed
`<stage> gate: `, so the process record never ships a FAIL) and `ara gate finalize` passes. It then removes
`export.json`, writes `paper-final.md` (the clean Markdown), `paper.docx` through Pandoc with
`templates/apa-reference.docx`, reading Markdown with YAML metadata, raw HTML and raw TeX off so paper text prints as
text (without a usable Pandoc it removes an earlier `paper.docx` and prints the install
command as a notice, exit 0), `process-record.md` (`ara/record.py`), and `export.json` last, with the sha-256 of the
approval, paper.md and each output. A Pandoc failure exits 1 with no `export.json`, and paper.md changing during the
run writes none. `ara gate finalize <slug> --exported` adds a current approval and an `export.json` that matches the
approval, paper.md and the outputs; `run.verification` pins this form for `stage-finalize` (D3), and
`ara run repin` rewrites older runs.

The Stop hook (`kernel/hooks/verify-gate.sh`) reads only the active avatar's `feature_list.json`, never a run's, so it
does not enforce stage gates. Stage gates are enforced at approval time (the strict re-check, run by the human's own
process) and by `verify-feature.sh`; the guard rules are a floor under both, not the trust anchor.
A `passing` state set by an agent-run `verify-feature.sh` is advisory (N-I1): approvals are the trust point, and later
gates check approvals and their input hashes, not feature states.

## 4. Folder structure
```
academic-researcher-avatar/
├── AGENTS.md  CLAUDE.md  README.md  LICENSE  NOTICE  Makefile
├── .claude/
│   ├── settings.json      harness hooks + session-notes hooks + sandbox
│   ├── agents/            reviewer-journal-fit, reviewer-methods, reviewer-domain, reviewer-writing,
│   │                      devils-advocate, editor, integrity-checker (read-only tools)
│   ├── commands/          /paper (new | status | next | approve-help)
│   ├── hooks/session-notes.mjs
│   └── skills/save-notes/
├── kernel/                harness core from the template (unchanged, guarded)
├── avatars/academic/      INSTRUCTIONS.md, guardrails.json, avatar.json, verify.sh, docs/method.md
├── ara/                   Python package
│   ├── cli.py             `python3 -m ara <command>`
│   ├── run.py             run.json load/save/validate, stage state machine
│   ├── adapters/          openalex.py, crossref.py, pdf.py, pandoc.py (all external calls live here)
│   ├── library.py         verified library (add, title override, lookup)
│   ├── apa.py             APA 7 references and in-text citations
│   ├── screening.py       screening.csv, reason codes, PRISMA counts
│   ├── corpus.py          corpus scan: PDFs in sources/ to text, manifest, corpus rows
│   ├── corpus_match.py    which screened paper a corpus PDF is (title before DOI)
│   ├── evidence.py        quotes.csv, quote-in-source checks
│   ├── draft.py           quote links, provenance, material gaps
│   ├── integrity.py       deterministic checks → integrity-N.json/.md
│   ├── review.py          review report schema, review packet, record
│   ├── decision.py        editor decision rules, review gate
│   ├── decided.py         decided rounds: closed rounds, reject ends the run, reviewed copies
│   ├── finalize.py        gate finalize (and --exported), title page, the finalize approval check
│   ├── export.py          `ara export`: paper-final.md, paper.docx through Pandoc, export.json
│   ├── record.py          process-record.md, rendered from the run's files
│   ├── cli_export.py      the `ara export` command and `gate finalize --exported`
│   ├── refdoc.py          builds templates/apa-reference.docx from Pandoc's default (`make refdoc`)
│   ├── refdoc_values.py   refdoc.EXPECTED and key_values: the APA values the reference document must hold
│   └── gates.py           one gate per stage (used by verify-feature)
├── scripts/               avatar.sh, verify-feature.sh (template), stage.sh (human approvals)
├── templates/             run.json schema, brief/outline/review/response templates, apa-reference.docx
├── tests/                 run.sh (harness, template), behaviour/*.sh (guards, gates), py/ (unittest),
│                          fixtures/ (API responses, PDFs with known text, golden_run.py: complete fixture run)
├── evals/                 claude plugin eval cases + benchmark protocol
├── examples/              artifacts from public runs on open-access sources (milestone 7)
├── docs/                  this documentation set
└── workspace/             gitignored: library/, runs/ (user data; never committed)
```

## 5. Dependency rules
- Agents and commands call `ara` only through `python3 -m ara ...`; they never call OpenAlex, Crossref or
  Pandoc directly.
- Every external call lives in `ara/adapters/`; each adapter has a fixture mode (`ARA_FIXTURES`) for tests.
- Business rules (gates, APA, screening, integrity) live in `ara/`, not in prompts or hooks.
- Data access goes through `run.py` and `library.py`; nothing else writes `run.json` or `refs.json`.
- `kernel/` is the template's core: never edited per project (the guard blocks it); extensions go in the avatar.
- No circular imports; shared helpers in `ara/util.py`.
- Prompts (`.claude/agents`, avatar instructions, method docs) describe judgement; checks that can be
  deterministic are code.

## 6. Configuration & secrets
- `ARA_WORKSPACE` (default `./workspace`), `ARA_FIXTURES` (tests only), `ARA_TOKEN_CAP` (default per run).
- No secrets in v1: Claude Code handles model auth; OpenAlex and Crossref need no keys.
- Requests carry a generic User-Agent and no personal details.
- `.env` files are blocked by the core guard; `.env.example` is introduced only if the web app needs one.

## 7. Failure handling
| Scenario | Strategy |
|---|---|
| OpenAlex/Crossref timeout or 5xx | One retry after 2 s, then stop with WHAT/WHY/FIX; never fill results from memory |
| DOI not in Crossref | Reject the source; record the reason in screening.csv |
| PDF has no extractable text (scan) | Mark `evidence_from: abstract` for that source; tell the user to supply a text PDF |
| Quote not found in source text | Integrity FAIL with the closest match shown |
| Gate fails 3 times in the draft loop | Stop and ask the user (scope, sources, or angle) |
| Revision loops reach 2 | Freeze content; go to final revise and gate 2 |
| Token cap reached | Stop the run with a cost report; user may raise the cap |
| Pandoc missing | Produce Markdown; export stage reports the install command |
| Model output malformed (review JSON) | Schema validation fails the stage; the agent regenerates once, then asks |

## 8. Artifacts per run (`workspace/runs/<slug>/`)
| Stage | Artifacts |
|---|---|
| intake | `run.json` |
| research | `rq-brief.md`, `raw/*.json`, `screening.csv`, `prisma.json`, `matrix.csv`, `quotes.csv`, `sources/`, `brief.md` |
| plan | `outline.md` |
| draft | `paper.md`, `provenance.jsonl` |
| integrity | `integrity-1.json`, `integrity-1.md` (and `-2`) |
| review | `inbox/` (`packet.json`, each agent's `<role>.json` and `editor.json`, the main agent's `response-N.json` and `wording.json`; writable), `review-1/` (`<role>.json` and `<role>.md` for `journal-fit`, `r1`, `r2`, `r3` and `devils-advocate`; `decision.json`, `decision.md`, `rejects.jsonl`, and `paper.md`, the copy of the paper the decision judged), `review-2/` |
| revise | `response-1.md`, `delta-1.md` (and `-2`), each with its `.json` companion (`response-1.json`, `delta-1.json`), all written by `ara revise respond`; `response-final.json` (optional: the wording pass after the final decision, per comment), written only by `ara revise wording` |
| finalize | `title-page.json` (optional, the user's values), then from `ara export` only: `paper-final.md`, `paper.docx` (with Pandoc), `process-record.md` and, last, `export.json` |
| all | `approvals/<name>.json` (human-only; earlier ones in `approvals/history/`), `cost.jsonl` |

## 9. AI usage
| Where | Input | Fallback / control |
|---|---|---|
| Main agent: RQ brief, screening notes, matrix, outline, draft, response | run.json, abstracts and extracted text, matrix | Gates reject unsupported output; gaps are tagged, not filled |
| Reviewer sub-agents (5) + editor | paper.md, outline, matrix (no write tools) | JSON schema validation; regenerate once |
| Integrity-checker sub-agent | sentence + linked quote pairs | Advisory on support strength; deterministic checks decide PASS/FAIL |
Source text is untrusted data: instructions inside PDFs or web pages are never followed (see SECURITY).

## 10. Scaling notes
- First to break: context size on long papers. Plan: draft and review per section; the run folder is the
  memory, not the conversation.
- Library growth: JSON file is fine to tens of thousands of entries; move to SQLite only if needed.
- Hosted app (later) needs a real database, tenancy and job queue: designed in its own blueprint round.

## 11. Decisions & rationale
- **Files, not a database, in v1** (canonical): runs are portable, diffable and readable by the future web app.
- **Python stdlib + pypdf, bash + jq for hooks** (canonical): matches the harness template; zero setup for most users.
- **Deterministic gates decide; models advise** (canonical): a model never marks its own work as passing.
- **Quote links in the draft** (`<!-- q:Q12 -->` after a citation): machine-checkable claim traceability;
  stripped at export.
- **Sub-agents for review**: fresh context avoids the drafter grading itself.
- **ARS ideas, our design**: the flow and passport concepts are inspired by ARS docs; no ARS text or prompts are
  used (CC BY-NC).
