# Real run 6: revise, round-2 review and integrity gate 2 on the run remote-work-wellbeing

Date: 2026-12-08 (UTC).

**Where it ran.** The user's temp workspace from real runs 2–5,
`ARA_WORKSPACE=/var/folders/5j/06sr102s58l3qdg2wy4p_51r0000gn/T/tmp.7xLLcYZNtJ`. The repo's `workspace/` was never used.
Reviews, the response, the delta and the paper stay in that workspace and are not committed.

**Starting point.** Round-1 decision major (real run 5), 67 comments, 15 major. The reviewers' most shared theme was
that the paper rested on abstracts.

## Full text before revising
The user chose to read full text rather than revise on abstracts alone.
- **Downloads.** The user downloaded 25 PDFs by hand and put them in `sources/`. ProQuest stayed manual.
- **The scan defect.** The first `ara corpus scan` had three faults:
  - it added 24 rows to an approved `screening.csv`;
  - it wrote no text for 21 papers it took to be duplicates;
  - it took wrong DOIs from reference lists.

  Task 8a fixed this under rulings R13–R15. A PDF of an already screened paper is full text for that row. A paper
  is identified by its title on the first two pages before any DOI is trusted. When the match is unclear, the scan
  reports and changes nothing.
- **Title matching.** A further fix (`4949289`) closes up spaced dashes in titles ("COVID- 19"). That attached two
  more PDFs.
- **Result.** The re-scan restored `screening.csv` to its approved sha256 and attached 24 PDFs. One file, `Not`
  (Stasiła-Sieradzka), stays unattached. Its page 1 does not identify it, so per R15 it was reported and left alone.
- **Extraction.** Three batches of extraction agents re-read the 24 full texts. 23 matrix rows are now marked
  full text, and `quotes.csv` grew to 107 quotes.
  - Four quotes failed the quote check because of PDF artefacts (Q61, Q65, Q68, Q71). They were trimmed to clean
    spans.
  - Four outline `[MATERIAL GAP]`s were closed with new quotes: Q105–Q106 from full text, and Q107–Q109 from
    abstracts.
- **Re-approval.** The research and plan approvals went stale after these edits, as designed. The user re-approved
  both in their own terminal.

## Round 1 revision
- **The response.** `ara revise start`, then the revision of `paper.md`, `ara draft record`,
  `inbox/response-1.json` and `ara revise respond`. The response answers all 67 comments: 59 changed and 8 declined.
  - Declined: journal-fit-4, journal-fit-10, r2-6, r2-10, r3-9, r3-11, r3-13 and r3-14.
  - Reasons given: the citation suffixes and reference fields come from the tool, the outline headings are fixed,
    and the disclosure wording is the user's to change.
- **The delta.** `delta-1.md` lists 37 paragraph changes: 32 changed and 5 added, including the two Method
  paragraphs, Introduction ¶4–¶5. The paper grew from 4184 to 4708 words, counted by `wc -w` with comments
  included.

## Round 2 review
- **Reviewers.** All five ran in parallel, as general-purpose opus agents following `.claude/agents/<role>.md`,
  reading only `inbox/packet.json`. The packet now carries the `previous` round-1 comments and responses.
- **One refusal.** The tool refused r1 once, because its summary had 1585 characters (cap 1500). r1 shortened it,
  and the second record call stored it. That is one refusal in `review-2/rejects.jsonl`, below the STOP count of 2.
  The same role-length refusal happened in round 1, which suggests the reviewer files should say "at most 1,400
  characters" (follow-up 2).
- **Editor.** It ran as a general-purpose opus agent following `editor.md`, given `response-1.md` and `delta-1.md` by
  absolute path. Its first rationale was 3019 characters (cap 3000), so `ara review decide` refused it. A shorter
  rationale with the same decision was accepted.

| Role | Round 1 scores | Round 2 scores | Round 2 comments (major) |
|---|---|---|---|
| journal-fit | 3 / 3 / 3 | 4 / 3 / 4 | 5 (1) |
| r1 | 1 / 3 / 3 | 4 / 4 / 4 | 8 (0) |
| r2 | 4 / 3 / 4 | 4 / 3 / 4 | 8 (0) |
| r3 | 4 / 3 / 3 | 4 / 4 / 3 | 11 (0) |
| devils-advocate | 2 / 3 / 2 | 4 / 4 / 4 | 6 (1) |

**Decision: minor revision. Floor: minor.** There is no score of 1, and there are 2 major comments, below the
threshold of 3. The two major comments:
- **journal-fit-1:** "the included evidence" in Conclusion ¶1 overstates the base. Only about 31 of the 66 papers
  are discussed.
- **devils-advocate-1:** the Conclusion leaves out work-life balance, the most consistent adverse finding.

**Freeze.** A round-2 minor goes straight to integrity gate 2, so no frozen response-2 was needed.

## Integrity gate 2
`ara integrity remote-work-wellbeing --final` returned **PASS, regressions since gate 1: none**.

| Check | Passed | Failed |
|---|---|---|
| REF_VERIFIED | 31 | 0 |
| CITE_MATCHES_REF | 50 | 0 |
| REF_CITED | 31 | 0 |
| QUOTE_IN_SOURCE | 123 | 0 |
| NUMBER_IN_QUOTE | 38 | 0 |
| PARAGRAPH_CITED | 27 | 0 |
| GAPS_RESOLVED | 1 | 0 |
| RETRACTED_SOURCE | 31 | 0 |
| DISCLOSURE_PRESENT | 1 | 0 |

After that, `ara gate revise` passed, and `verify-feature.sh` marked `stage-revise` PASSING. `ara revise status`
reports round 2 of 2, decision minor, 1 of 2 revision loops used, and next: none.

## What the run showed
- **Full text changed the review.** r1's search_method went from 1 to 4. The devil's advocate went from 2/3/2 to
  4/4/4. The comments that remain concern synthesis and coverage, not missing method or overreach.
- **The loop ends where it should.** The round-2 minor ended the revision without a third rewrite, and the frozen
  response path was not needed. The editor's round-2 comments are still useful, but under the current design they
  travel to finalize as known limits rather than forcing another round.
- **The real corpus found a defect that fixtures missed.** The title-first identification (R13–R15) came from real
  PDFs whose reference lists carry other papers' DOIs.

## Follow-ups
1. **Round-2 minor comments are not carried forward.** journal-fit-1 and devils-advocate-1 are left unaddressed in
   the paper. Finalize (milestone 7) should list them in the process record, or allow a wording-only pass under the
   freeze.
2. **Length refusals.** Reviewer and editor files should give a safety margin below the caps: 1,400 and 2,800
   characters.
3. **Quote normaliser.** It handles line-break hyphenation poorly ("self-\nreported", "burn-\n out"). This is a
   candidate defect.
4. **Integrity scope.** QUOTE_IN_SOURCE runs only in integrity, not in the draft gate.
5. **The Krishnan PDF.** The ProQuest file was an abstract record, not full text.
6. **Live dispatch.** The project agents were again run as general-purpose agents told to follow the agent file,
   because the building session runs in another repo. The first live dispatch of the Read-only agent types is still
   pending.
7. **The unattached PDF.** `Not` (Stasiła-Sieradzka) stays unattached until the user renames it and re-scans.
