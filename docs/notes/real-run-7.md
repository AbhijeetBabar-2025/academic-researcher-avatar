# Real run 7: wording pass, finalize approval and export on the run remote-work-wellbeing

Date: 2026-12-09 (UTC).

**Where it ran.** The same temp workspace as real runs 2–6,
`ARA_WORKSPACE=/var/folders/5j/06sr102s58l3qdg2wy4p_51r0000gn/T/tmp.7xLLcYZNtJ`. The repo's `workspace/` was never
used. The paper, the record and the exports stay in that workspace and are not committed.

**Starting point.** The round-2 decision was minor (real run 6), with 38 comments and 2 majors (journal-fit-1,
devils-advocate-1), no response-2, and integrity gate 2 PASS.

## The user's choices
- **Title page:** placeholders. The user gave no title-page values, so no `title-page.json` was written. The gate and
  the export print one WARNING naming the five placeholders.
- **Wording pass:** yes, one pass under the freeze (F2).
- **`examples/`:** decided later. It becomes its own feature, `ara-7e` (ruling P1).

## Wording pass and integrity gate 2
- **Edits.** A wording pass under the content freeze (`ara/delta.py`). Each paragraph kept its quote links, its cited
  works and its number tokens as written.
  - Changed: 27 of 38 comments, 6 of them only partly. This includes both majors, answered in Conclusion ¶1 and ¶3
    with only the citations already there ("the evidence discussed here"; work-home conflict and work-life balance
    named as the most consistent adverse finding).
  - Not answered: 11. These are journal-fit-2, -4 and -5, r1-1, r1-2, r2-4, r2-7, r3-4, r3-8, r3-9 and r3-11. Each
    needs something the freeze forbids: a new number, citation or paragraph, an abstract, a Method-paragraph or
    References change, or a disclosure change.
  - Headings were changed to APA title case (r3-10). The freeze treats a heading rename as wording, and every gate
    accepted it.
- **Length.** The draft gate caps the body at 3,300 words. The first set of answers reached 3,709 words and failed,
  so the additions were shortened and the wording trimmed. No number, quote link or citation was removed. The final
  body is 3,294 words.
- **Re-recorded.** All 7 body sections were recorded as AI-written with `ara draft record`.
- **Checks.** `ara integrity --final` gave PASS with no failures and no regressions against gate 1. `ara gate revise`
  and `ara gate draft` exit 0. The draft gate's warnings that the Introduction and Conclusion run over their outline
  budgets were there before the pass.
- **Not verified by integrity.** Several added clarifications come from `matrix.csv` rows rather than linked quotes:
  the Olafsen outcomes, Palumbo's "telework alone is not enough", and the Orešković conflict of interest. The
  controller spot-checked them against the matrix and they match.
- **Repin.** `ara run repin` rewrote one stage verification: stage-finalize is now pinned to `--exported` (D3).

## Approval and export
- **Gate.** `ara gate finalize` passed, with the title-page WARNING.
- **Approval.** The user ran `bash scripts/stage.sh approve remote-work-wellbeing finalize` in their own terminal.
  The approval was recorded at 2026-12-09T00:51:28Z, with `rechecked: true` (every reference against Crossref) at
  HEAD `0af0890`.
- **Export.** `ara export` exited 0 and wrote `paper-final.md`, `paper.docx`, `process-record.md` and, last,
  `export.json` (`format: docx`, `pandoc: 3.14`). `ara gate finalize --exported` passed, and `verify-feature.sh`
  marked stage-finalize PASSING.
- **DOCX checks by the controller.**
  - `refdoc.key_values(paper.docx)` equals `EXPECTED`.
  - The title page shows the five placeholders.
  - The headings are Heading1, except Method, which is Heading2 under the dropped Introduction heading.
  - AI Use Disclosure comes before References.
  - There are two page breaks: after the title page, and before References.
- **The user's Word check.** The user opened `paper.docx` in Word and reported that it "looks good":
  - Times New Roman 12 pt, double spacing, margins;
  - the title page and its page number;
  - the heading levels;
  - the disclosure placement;
  - the references on a new page, in order, with a hanging indent.

## The process record
- **Unanswered comments.** It lists all 38 round-2 comments under "Comments not answered (known limits)". It notes
  that the wording pass is not recorded per comment, so some may have been met in wording only. This is F2 as
  designed.
- **Reading.** 23 papers in full text, 37 on abstracts and 6 on titles only, of 66 included, with the PRISMA counts.
- **Model use.** "No token measure was recorded": `cost.jsonl` was never written in this run.

## Refusals and defects
- **No tool defect.** None was found in this run.
- **Guard.** No guard denial occurred during the run.
- **Draft gate.** It refused the first wording pass for length (3,709 words against the 3,300 cap). The cap held, and
  the pass was shortened.

## Follow-ups
1. **Per-comment record of a wording pass.** The record cannot say which round-2 comments a wording pass met. A
   `response-final.json`, wording-only, would let the record split "answered in wording" from "not answered".
2. **Comments the freeze forbids.** It forbids several reasonable ones: number formats (3633 → 3,633), an abstract, a
   split paragraph. A narrow "format-only" allowance for number commas could be considered.
3. **The Method heading.** It renders as Heading2 because the Introduction heading is dropped (D8). APA allows this,
   but a literature review might prefer Method at level 1.
4. **Token measure.** Wire `cost.jsonl` into /paper so the record's Model use section has data.
5. **`examples/`.** Tracked as `ara-7e`: an open-access topic chosen by the user, and a live run with token use.
