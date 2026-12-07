# Real run 3: the draft stage on the approved run remote-work-wellbeing

Date 2026-12-07 (UTC). The user's own temp workspace from real run 2
(`ARA_WORKSPACE=/var/folders/5j/06sr102s58l3qdg2wy4p_51r0000gn/T/tmp.7xLLcYZNtJ`), never the repo's `workspace/`.
No network: the draft stage reads only local files. The draft text stays in that workspace and is not committed.
Run: slug `remote-work-wellbeing`, literature-review, target 3000 words, drafting true. Outline as in real-run-2.md.

## Approvals (all by the user, from real run 2)
research-plan, research and plan were present and given; `ara gate plan remote-work-wellbeing` passed (the same 18
WARNINGs as real run 2) before drafting. No approval was needed, simulated or touched in this run. The draft stage has
no approval of its own.

## Commands (/paper step 8 and End)
1. `python3 -m ara template paper remote-work-wellbeing`: wrote the skeleton (title, 7 outline sections with their
   Purpose, Words and claims in a comment, the disclosure statement, References with a `<!-- run: ... -->` comment).
2. `python3 -m ara cite --run remote-work-wellbeing <doi>` for each of the 20 quoted DOIs; every in-text citation in the
   draft is one of these strings (including `Van Slyke et al. (2022a, 2022b)`).
3. Each section drafted in outline order from its claims, quotes.csv and its matrix.csv row, replacing the skeleton
   comment; then `python3 -m ara draft record remote-work-wellbeing "<Section>"` (author ai), 7 times.
4. `python3 -m ara refs remote-work-wellbeing --paper` (20 references) pasted under the skeleton's comment line.
5. `python3 -m ara gate draft remote-work-wellbeing`: 1 Problem (defect 1 below). Fixed test-first; gate exit 0.
6. `bash scripts/verify-feature.sh "$ARA_WORKSPACE/runs/remote-work-wellbeing/feature_list.json" stage-draft`:
   PASSING at 5351849 (`+uncommitted` is docs/SESSION_NOTES.md, the user's file). `ara run status`: draft passing.

## Gate output
On the empty skeleton (before drafting, exit 1; paths shortened to `.../`):
```
WHAT: paper.md 'Introduction' has 0 [MATERIAL GAP: ...] tag(s), but its outline section has 1 gap claim(s)
WHY: a gap cannot be filled at the draft stage: new evidence would change quotes.csv, which the research approval covers
FIX: keep every gap of the outline section as [MATERIAL GAP: <what is missing>] in the paper's 'Introduction'
(the same Problem for Work-life balance and job satisfaction, Hybrid work compared with fully remote and on-site work,
 Chosen versus forced remote work, Conclusion)
WHAT: paper.md has 0 words, but run.json target_words is 3000
WHY: the body must be within 10% of the target (2700 to 3300 words); prose only: comments, gap tags, headings, the disclosure and the references are not counted
FIX: shorten or lengthen the sections (outline.md gives each a Words: budget) until the total is between 2700 and 3300
WHAT: .../runs/remote-work-wellbeing/paper.md: reference without a DOI: <!-- run: python3 -m ara refs remote-work-wellbeing --paper -->
WHY: every reference must trace to verified metadata
FIX: use a source with a DOI and paste its line from python3 -m ara apa
WHAT: provenance.jsonl is missing in run remote-work-wellbeing
WHY: it records who wrote each section of paper.md
FIX: run: python3 -m ara draft record remote-work-wellbeing "<Section>" (or --all)
WARNING paper.md section 'Introduction' has 0 words, 100% away from its outline budget of 300 (more than 25%): check it says what the outline planned, no more and no less
(one WARNING per outline section)
```
After the full draft and the 7 records, at 8b95fb1 (exit 1):
```
WHAT: .../runs/remote-work-wellbeing/paper.md: reference without a DOI: <!-- run: python3 -m ara refs remote-work-wellbeing --paper -->
WHY: every reference must trace to verified metadata
FIX: use a source with a DOI and paste its line from python3 -m ara apa
```
After the fix (5351849), paper.md unchanged (exit 0, 0.08 s):
```
gate draft passed for remote-work-wellbeing
```
Every other rule (sections and order, quote links resolve and match their paragraph's citations, evidence per middle
paragraph, gaps kept, words, References equal to `refs --paper`, disclosure, provenance, upstream) passed on the first
full run; no prose edit was needed.

## Section words against the outline
| Section | Outline Words: | paper.md | Off by |
|---|---|---|---|
| Introduction | 300 | 301 | +0% |
| Stress and burnout | 600 | 603 | +1% |
| Work-life balance and job satisfaction | 450 | 371 | -18% |
| Conditions that shape the link | 700 | 680 | -3% |
| Hybrid work compared with fully remote and on-site work | 450 | 370 | -18% |
| Chosen versus forced remote work | 250 | 195 | -22% |
| Conclusion | 250 | 197 | -21% |
| Total (target 3000, 2700 to 3300) | 3000 | 2717 | -9% |

No section is more than 25% off, so no WARNING. The four short sections have 2 to 3 claims each; they were written to
their claims rather than padded. The total is 17 words above the floor: a user edit that cuts a paragraph will fail
rule 8, and the gate says so.

## Links, gaps, provenance
- Quote links: 27 `<!-- q:Qn -->` comments in 28 body paragraphs; all 22 quote ids of quotes.csv are linked at least
  once (Q2, Q6, Q8, Q17 and Q18 twice). 20 distinct papers cited, 20 references.
- In-quote prose: 18 passages quoted inline in "..."; a script checked each is a verbatim substring of a quotes.csv quote
  (all 18 matched). The draft gate itself does not check inline quotations (see follow-ups).
- Gap tags: 5 `[MATERIAL GAP: ...]` tags, one per outline gap claim, in the same sections, with the outline's text
  unchanged. No gap was filled.
- provenance.jsonl: 7 lines, one per outline section, all `author: ai`, each holding the section's current sha-256.
- Disclosure: the template's statement, unchanged.

## Defects found
1. Fixed in 5351849 (test first). `citecheck.split_references` counted every non-blank line of `## References` as a
   reference, HTML comments included. The paper skeleton puts `<!-- run: python3 -m ara refs <slug> --paper -->` there,
   /paper step 8 says "paste", and an agent that pastes below the comment gets a Problem "reference without a DOI" whose
   FIX (`ara apa`) points the wrong way. DATABASE says other comments are ignored. The brief template has the same kind
   of comment, so the fix is in citecheck, not in the draft gate: comments are dropped from the References section
   before it is split. Tests: `test_rule9_comment_in_references_is_ignored` (draft gate) and
   `test_split_references_ignores_comments` (citecheck); both failed before the fix (RED: the comment listed as a
   reference / as three entries), both pass after (GREEN: 110 tests in the two modules OK).

No other tool defect. Judgement calls about the prose (section lengths below budget, the interpretive sentences that
link findings across sections) are not tool defects.

## Follow-ups (not fixed here)
- The draft gate checks that a quote link's paper is cited in its paragraph, not that text in quotation marks matches
  the linked quote. That belongs to the integrity gate (milestone step 4).
- The gate prints no WARNING when the total word count is close to the ±10% edge; 2717 of a 2700 floor passed silently.
- Narrative citations of a paper already cited elsewhere (e.g. "Van Slyke et al. (2022a)" in the Hybrid section with
  only a Q22 link) pass rule 5 because one matched link per paragraph is enough. That is the rule as written.

## Timings (UTC, 2026-12-07)
- Skeleton and citations first; the 7 sections were recorded between 15:33:03 and 15:34:12 (provenance ts).
- Then the References Problem, the two failing tests, the fix, the gate pass and stage-draft (not timed).
- Measured: `ara gate draft` 0.08 s.

## Replay after final-review fixes
After the fix wave (commits c7b5335..2582aa3: provenance guard verbs, blank statement, text before the first section,
`#x` headings, disclosure equality, gap matching, terminal confirmation for `--author user`, `--all` keeping user
sections), the same workspace was gated again without touching paper.md, provenance.jsonl, approvals or any input:

```
$ ARA_WORKSPACE=<the real-run workspace> python3 -m ara gate draft remote-work-wellbeing
gate draft passed for remote-work-wellbeing
exit=0
```

The new rules hold on the real paper: its 5 `[MATERIAL GAP: ...]` tags all match gap texts of their outline sections
(rule 7), `## AI Use Disclosure` is exactly the run's statement (rule 10), nothing stands before `## Introduction`, and
no heading lacks its space (rule 1). Its 7 provenance lines are all `author: ai`, so the terminal confirmation for
`--author user` does not apply to this run.
