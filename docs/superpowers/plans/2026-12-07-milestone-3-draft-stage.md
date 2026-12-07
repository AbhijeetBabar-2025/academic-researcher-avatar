# Milestone 3: drafting with quote links, gaps, provenance and disclosure (implementation plan)

> **For agentic workers:** REQUIRED SUB-SKILL: use superpowers:subagent-driven-development to implement this plan task by task.

**Goal:** after the plan is approved, the agent drafts `paper.md` section by section from the outline. Every cited
paragraph links a verbatim quote, gaps stay tagged, every section's AI or user authorship is recorded in
`provenance.jsonl`, and the AI-use disclosure is in the paper. A deterministic `ara gate draft` checks all of it.

**Architecture:** the research and plan stages' pattern again.
- `ara template paper <slug>` writes a skeleton generated from `outline.md` (never overwrites).
- The agent fills one section at a time and runs `ara draft record <slug> "<Section>"` after each one.
- `ara gate draft` returns Problems. It also runs the plan gate in the same mode and requires a current human plan
  approval.
- There is no human approval after the draft: PRD §6 goes straight from draft to integrity gate 1 (step 4). So
  `scripts/stage.sh` does not change.
- The deep content checks (numbers in quotes, retractions, gaps resolved) belong to the integrity gate in step 4,
  not here.

**Tech stack:** Python 3.9 stdlib, Bash 3.2.

**Spec:**
- docs/PRD.md F6, §7 acceptance criteria 3 and 8, and the glossary (quote link, material gap, provenance);
- docs/ARCHITECTURE.md §8 (draft → `paper.md`, `provenance.jsonl`) and §11 (quote links `<!-- q:Q12 -->`, stripped at
  export);
- docs/DATABASE.md run.json (`drafting`, `disclosure`) and provenance.jsonl (`{ts, section, author: ai|user, sha256, words}`);
- docs/SECURITY.md (the agent never writes user text; provenance shows AI-drafted sections);
- EXECUTION_PLAN step 3 ("Draft gate + unit tests; real run").

## Global Constraints
- Python 3.9, stdlib only. Bash 3.2 and BSD tools.
- Problem(WHAT/WHY/FIX) everywhere. Exit 1 for problems, exit 2 for usage errors.
- `make check` stays green. Tests use zero tokens and no network.
- Never edit:
  - `kernel/`;
  - `.claude/settings.json`;
  - `scripts/stage.sh`;
  - any guardrails.json except `avatars/academic/guardrails.json`.
- Never push. Never commit workspace/. Stage files by explicit path only; never stage `docs/SESSION_NOTES.md`.
- Commit trailers:
  - `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`
  - `Claude-Session: https://claude.ai/code/session_01LjdzLkwUs9keNuAudUGRyo`
- New guard rules: write a must-block test first and watch it fail, then a must-allow test, then the rule.

## paper.md format (decided here; DATABASE gets a section for it)

```
# <title>

## Introduction
Prose paragraphs. A paragraph that cites a paper links a quote from it: (Smith, 2020) <!-- q:Q3 -->
A gap stays tagged: [MATERIAL GAP: no study measured X]

## <outline sections, same names, same order>
### optional subheadings
## Conclusion

## AI Use Disclosure
<run.json disclosure.statement, verbatim>

## References
<output of: python3 -m ara refs <slug> --paper>
```

**Parsing.** `ara/paper.py` reads the file as UTF-8 (a BOM is allowed) and treats CRLF as LF.
- **Quote link:** `<!--\s*q:\s*(Q\d+)\s*-->`, one id per comment.
- **Malformed link:** any other comment whose text starts with `q:` (`<!-- q:Q1,Q2 -->`, `<!-- q:3 -->`) is a
  Problem. Its FIX gives the spelling `<!-- q:Q1 --> <!-- q:Q2 -->`.
- **Other comments** are ignored.
- **Gap tags** use the same `GAP` and `GAP_CASE` rules as `ara/outline.py`, reused rather than copied.
- **Code fences** are a Problem, as in the outline.
- **Paragraph:** a blank-line separated block of non-heading lines.

**Section hash.** The sha256 of a `## ` section is taken over its text after the heading line, up to the next `## `.
Before hashing:
- comments are kept;
- trailing whitespace is stripped from each line;
- leading and trailing blank lines are dropped;
- the lines are joined with `\n` and encoded as UTF-8.

**Words.** Count the tokens matching `[^\W_]+(?:['’-][^\W_]+)*` after removing:
- HTML comments;
- gap tags;
- the `AI Use Disclosure` section;
- the `References` section.

## `ara gate draft <slug>` rules
1. **File.** paper.md exists and is UTF-8. It has no code fence and no unclosed `<!--`.
2. **Title.** The paper has exactly one `# ` title.
3. **Sections.** The `## ` sections are the outline's sections in the same order (names compared case-insensitively
   and trimmed), followed by `AI Use Disclosure`, then `References` last.
   - A missing section is a Problem naming the expected order.
   - An extra section is a Problem.
   - Sections in the wrong order are a Problem.
4. **Quote links resolve.** Every quote link's id is in quotes.csv, and that quote's DOI is `include`d in
   screening.csv.
5. **Quote links match the citations.** In every paragraph, every quote link's paper is cited in that same paragraph
   (APA in-text citation, resolved with the a/b suffix keys used by the brief rule).
   - Every paragraph that has an in-text citation carries at least one quote link from a paper it cites.
6. **Evidence per paragraph.** In every outline section other than the first and the last, every paragraph has an
   in-text citation or a `[MATERIAL GAP: …]` tag.
   - Introduction and Conclusion may have uncited framing paragraphs.
7. **Gaps kept.** Each paper section has at least as many well-formed gap tags as its outline section has
   `[MATERIAL GAP: …]` claims.
   - A gap cannot be filled at this stage: new evidence would change quotes.csv, which is a research approval input.
   - A gap tag without text, or written in the wrong case, is a Problem.
8. **Words.** The body word total is within ±10% of run.json `target_words`.
   - A section more than 25% away from its outline `Words:` is a WARNING printed by `ara gate draft`, not a Problem.
9. **References.** `## References` equals `ara refs <slug> --paper` line for line, after whitespace is normalised.
   - `citecheck.verify_file(paper, idx, matrix, suffix_dois=included)` adds no Problems.
10. **Disclosure.**
    - When run.json `drafting` is true, the `AI Use Disclosure` section contains `disclosure.statement` verbatim,
      after whitespace is normalised.
    - When `drafting` is false, any provenance line with `author: ai` is a Problem.
11. **Provenance.** provenance.jsonl exists. Every line is a JSON object with `ts` (ISO string), `section` (string),
    `author` (`ai` or `user`), `sha256` (64 hex characters) and `words` (an int of 0 or more).
    - For every outline section in paper.md, the latest line for that section has the section's current sha256.
    - If not, the Problem names the section. Its FIX says: run `python3 -m ara draft record <slug> "<Section>"`
      when the AI drafted the change, or tell the user to run it with `--author user` when the user edited it.
12. **Upstream.** The plan gate passes in the same mode. Its Problems are passed through prefixed `plan gate: `.
    `_approval_problem(slug, d, "plan")` returns None.

---

### Task 1: paper parser, skeleton, `ara refs --paper`, `ara draft record`
**Files:**
- `ara/paper.py` (new):
  - `parse(text) -> Paper` (title, sections, each with name, raw text, paragraphs, quote links, malformed links, gap
    tags, words; plus fence and unclosed-comment problems);
  - `section_hash(section_text) -> str`;
  - `skeleton(outline, statement) -> str`;
  - `cited_dois(slug) -> list` (included DOIs cited in paper.md's body, in APA order).
- `ara/provenance.py` (new):
  - `record(slug, section, author="ai") -> dict` appends one line and returns it. It raises Problem when paper.md or
    the section is missing, or the author is not `ai` or `user`;
  - `load(slug) -> (lines, problems)`.
- `ara/cli.py`:
  - `template paper <slug>` builds the skeleton from outline.md and run.json. It never overwrites, and it is a Problem
    when outline.md is missing;
  - `refs <slug> --paper`;
  - `draft record <slug> <section>... [--author ai|user] [--all]`. With `--all`, every outline section is recorded.
- `tests/py/test_paper.py`
- `tests/py/test_provenance.py`

**Skeleton.** It has the title and every outline section. Each section gets a comment holding its Purpose, Words and
claims with their tags. Then come `## AI Use Disclosure` (holding the statement, or nothing when drafting is false)
and `## References` (holding a comment with the refs command).

**Tests (written first):**
- quote link variants: `<!--q:Q3-->` and `<!-- q: Q3 -->` parse, while `<!-- q:Q1,Q2 -->` is malformed with that exact
  FIX;
- a CRLF copy and a BOM copy of a fixture paper give the same section hashes as the LF copy;
- word count ignores comments, gap tags, the disclosure section and the references;
- the skeleton of the plan fixture outline lists its sections in order and passes rule 3;
- `template paper` refuses to overwrite;
- `record` appends exactly one valid line whose sha256 equals `section_hash`;
- an unknown section is a Problem naming the sections that exist;
- `refs --paper` lists only the cited papers, with a/b suffixes computed over all included papers.

### Task 2: the draft gate
**Files:**
- `ara/gates.py`: add `gate_draft(slug)` to `_BUILT` and `draft_warnings(slug)`;
- `ara/cli.py`: `ara gate draft` prints the warnings on stderr, like `plan_warnings`;
- `tests/py/test_gate_draft.py`;
- `tests/fixtures/`: a complete draft fixture built on the plan fixture, with plan approval inputs;
- docs/DATABASE.md: a `paper.md (draft stage)` section with rules 1 to 12 and the provenance writer;
- docs/ARCHITECTURE.md §3: a draft stage paragraph.

**Tests (written first):**
- each rule 1–12 fails with its own Problem, and the complete fixture passes;
- a quote link to `Q99` fails;
- a link whose paper is not cited in its paragraph fails;
- a cited paragraph with no link fails;
- a middle-section paragraph with neither a citation nor a gap fails, while the same paragraph in the Introduction
  passes;
- an outline with 2 gaps in a section against a draft with 1 fails;
- words at exactly +10% pass and at +11% fail;
- a section edited after `record` fails and names that section;
- after `record --author user` the gate passes;
- drafting false with an `ai` line fails;
- a disclosure statement with one word changed fails;
- a stale plan approval fails;
- the section-word WARNING is printed and does not fail the gate;
- two papers by the same first author in the same year are cited as 2020a and 2020b, and the gate passes.

### Task 3: guard rules, /paper draft steps, step check
**Files:**
- `avatars/academic/guardrails.json`, two new deny rules:
  - `academic-provenance-write`: Edit, Write, MultiEdit or NotebookEdit of `workspace/runs/<run>/provenance.jsonl`;
  - `academic-provenance-shell`: a shell write to provenance.jsonl (`>`, `>>`, tee, mv, cp, rm, touch, ln, `sed -i`,
    `python -c`, perl, node).
    - It also denies `ara draft record` with `--author user` or `--author=user`, in any argument order. The agent may
      not claim the user wrote text.
    - It allows `python3 -m ara draft record <slug> "<Section>"`, and `--author ai`.
- `tests/sh/academic-guard.sh`:
  - must-block cases: `echo x >> workspace/runs/s/provenance.jsonl`, `python3 -c "open('workspace/runs/s/provenance.jsonl','a')"`,
    `rm workspace/runs/s/provenance.jsonl`, `python3 -m ara draft record s Intro --author user`,
    `python3 -m ara draft record --author=user s --all`, and a Write tool call on that path;
  - must-allow cases: `python3 -m ara draft record s "Introduction"`, `cat workspace/runs/s/provenance.jsonl`, and
    `python3 -m ara gate draft s`.
- `.claude/commands/paper.md`, a new row 8, Draft:
  - run `ara template paper <slug>`, then draft one section at a time from the outline claims and their quotes;
  - each cited paragraph gets `(Author, Year) <!-- q:Qn -->`, with the citation from `ara cite`;
  - keep every gap tag, never fill one from memory;
  - after each section, run `python3 -m ara draft record <slug> "<Section>"`;
  - paste `ara refs <slug> --paper` into References;
  - run `ara gate draft` until it prints no Problems, then mark it with
    `bash scripts/verify-feature.sh … stage-draft`;
  - then say the next stage, the integrity gate, comes in step 4, and stop;
  - update the front-matter description to say "to a gated draft". The file stays at or under 80 lines.
- `avatars/academic/INSTRUCTIONS.md`: the draft stage.
- `tests/steps/ara-3.sh`, the same shape as ara-2.sh:
  - draft is in `_BUILT`;
  - `template paper` works in a temp workspace;
  - the gate and parser unit tests pass;
  - the guard tests pass;
  - paper.md mentions `gate draft` and `draft record`;
  - paper.md stays at or under 80 lines.

### Task 4: real run through draft
- Continue the run `remote-work-wellbeing` in `ARA_WORKSPACE=/var/folders/5j/06sr102s58l3qdg2wy4p_51r0000gn/T/tmp.7xLLcYZNtJ`.
  Its research and plan approvals were made by the user, and its target is 3000 words.
- If its approvals no longer verify, because code changes moved `head_sha`-independent inputs, STOP and report. The
  controller asks the user to reapprove. Never simulate an approval.
- Follow /paper step 8, Draft:
  - draft every section from outline.md and quotes.csv only;
  - record each section;
  - bring `ara gate draft` to zero Problems;
  - mark `stage-draft` passing.
- Write `docs/notes/real-run-3.md` with:
  - the gate output (before and after fixes);
  - the section word counts against the outline;
  - the count of quote links and gaps;
  - any defects found.
  The draft text itself stays in workspace/ and is not committed.
- Fix real defects test-first in this task.
- Controller, after review: mark `ara-3` passing with
  `bash scripts/verify-feature.sh avatars/work/feature_list.json ara-3`, and add a checkpoint to EXECUTION_PLAN.

## Review Focus
1. **A user who edits paper.md by hand.** The gate must name the edited section, and the FIX must tell the agent to
   ask the user to record it with `--author user`. It must never suggest that the agent records the edit as `ai`.
   (Task 2 test: section edited after `record`.)
2. **A quote link with harmless spacing**, such as `<!--q:Q3-->`. It must pass, while a list form must fail with the
   exact spelling. (Task 1 test.)
3. **Windows line endings or a BOM** from a user's editor. They must not change hashes or break parsing. (Task 1 test.)
4. **Same author and year.** The draft's citations and references must use the same a/b letters as the brief.
   (Task 2 test.)
5. **An agent that renames or reorders outline sections while drafting.** This is a Problem that shows the expected
   order. (Task 2 test, rule 3.)
