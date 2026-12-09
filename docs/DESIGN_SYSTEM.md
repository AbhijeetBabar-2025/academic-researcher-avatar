# DESIGN_SYSTEM (slim for v1)

Purpose: how ARA's output looks and reads. v1 has no graphical UI: the "interface" is the Claude Code
conversation, terminal output and the documents a run produces. The full visual system (tokens, components,
states, accessibility) is written before milestone 8 (local web app).

## 1. Principles
- Every message and report answers "what happens next?" with one clear action (usually a command to run).
- Plain words; no jargon in user-facing text (say "check", not "gate", outside docs for contributors).
- Show evidence, not reassurance: counts, file paths, exact failures.
- Nothing is hidden: AI-drafted text, excluded sources and failed checks are always visible.

## 2. Voice & tone
Calm, precise, academic-adjacent. Failures use WHAT / WHY / FIX. Never flatter the draft; reviewers are direct
and specific (section, problem, why it matters, suggestion).

## 3. Terminal output
- One summary line first (`research: 14 searches, 212 identified, 13 included`), details below.
- Paths are repo-relative. Exit codes: 0 pass, 1 check failed, 2 usage error.
- No colour codes in files; colour in the terminal only when stdout is a TTY.

## 4. Documents (Markdown artifacts)
| Artifact | Layout |
|---|---|
| brief.md, outline.md | Fixed level-2 headings (templates/), tables for evidence |
| paper.md | APA 7 structure for the paper type: title page block, abstract, headings levels 1-3, references |
| integrity-N.md | Verdict line (PASS/FAIL), table of checks with counts, then each failure with WHAT/WHY/FIX |
| review reports | Summary, scores table (1-5 per criterion), numbered comments with location and severity |
| response-to-reviewers.md | Comment quoted, response, change made with location |
| process-record.md | For a supervisor, in plain words ("check", not "gate", in row labels): stages table (stage, result, check now, approval), approvals with history, integrity verdicts, review rounds and scores, revisions, comments not answered (known limits), who wrote what, what was read, model use, the AI-use disclosure verbatim, export format (headings in docs/DATABASE.md) |

## 5. DOCX (APA 7)
Times New Roman 12 pt only, double spacing, 1-inch margins on US Letter, page numbers top right on every page
(no running head), title page, level 1-3 headings per APA 7, 0.5-inch first-line indent, references with a
0.5-inch hanging indent. The title page fields (author, affiliation, course, instructor, date) come from the run's
`title-page.json`, written only from what the user typed; the title comes from paper.md. Implemented as a Pandoc
reference document (`templates/apa-reference.docx`), built by `make refdoc` (`ara/refdoc.py`) and checked by
`refdoc.EXPECTED`.

## 6. Accessibility
Documents use real headings (not bold lines), tables with header rows, alt text for any figure, and never rely
on colour alone in reports.

## Decisions & rationale
- Slim now, full before the web app: avoids designing screens that do not exist yet.
- Documents follow APA 7 because that is the user's requirement; other styles are fast-follow.
