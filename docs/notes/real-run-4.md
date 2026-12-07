# Real run 4: integrity gate 1 on the drafted run remote-work-wellbeing

Date 2026-12-07 (UTC). The user's own temp workspace from real runs 2 and 3
(`ARA_WORKSPACE=/var/folders/5j/06sr102s58l3qdg2wy4p_51r0000gn/T/tmp.7xLLcYZNtJ`), never the repo's `workspace/`.
No network and no searches. The draft text stays in that workspace and is not committed.
Run: slug `remote-work-wellbeing`, literature-review, target 3000 words, drafting true. Draft as in real-run-3.md.

## Approvals
research-plan, research and plan were given by the user in real run 2. None was needed, simulated or touched here:
the fixes below change only paper.md prose (and provenance through `ara draft record`, author ai). quotes.csv,
outline.md, screening.csv, matrix.csv and run.json are unchanged.

## Commands (/paper step 9)
1. `python3 -m ara gate draft remote-work-wellbeing`: passed (as at the end of real run 3).
2. `python3 -m ara integrity remote-work-wellbeing`: FAIL, 28 failures (below), exit 1, 0.10 s.
3. Defect 1 fixed test-first (inline quotation ending `,”`).
4. paper.md: 16 phrases rewritten to remove the 20 unquoted numbers (below); the 5 edited sections re-recorded with
   `python3 -m ara draft record remote-work-wellbeing "<Section>"` (author ai); `ara gate draft` passed again.
5. `python3 -m ara integrity remote-work-wellbeing`: FAIL, 7 failures, exit 1. No `STOP:` line (2 distinct FAIL
   versions of paper.md in the history; the same draft run twice counts once).
6. `python3 -m ara gate integrity remote-work-wellbeing`: exit 1, 7 Problems (the 7 recorded failures).
7. `python3 -m ara integrity pairs remote-work-wellbeing`: exit 0 (see "Checker input").
Stopped here: the remaining failures are the gaps (and two failures that live in gap paragraphs).

## Check counts
| Check | Before (passed / failed) | After |
|---|---|---|
| REF_VERIFIED | 20 / 0 | 20 / 0 |
| CITE_MATCHES_REF | 30 / 0 | 30 / 0 |
| REF_CITED | 20 / 0 | 20 / 0 |
| QUOTE_IN_SOURCE | 39 / 1 | 40 / 0 |
| NUMBER_IN_QUOTE | 0 / 20 | 0 / 0 |
| PARAGRAPH_CITED | 21 / 2 | 21 / 2 |
| GAPS_RESOLVED | 0 / 5 | 0 / 5 |
| RETRACTED_SOURCE | 20 / 0 | 20 / 0 |
| DISCLOSURE_PRESENT | 1 / 0 | 1 / 0 |
| Verdict | FAIL (28) | FAIL (7) |

NUMBER_IN_QUOTE passes 0 after the fix because no number token is left in the body: every figure in the draft was a
sample size or percentage, and none of them is inside a quotes.csv quote.

## Failures on the first run
- QUOTE_IN_SOURCE, Hybrid work compared with fully remote and on-site work ¶1: the inline quotation of Q14 ends
  `productivity,"` where the quote ends `productivity.` (ratio 0.94). The words are verbatim; APA puts the citing
  sentence's comma inside the closing mark. Tool defect 1, fixed; the paragraph was not edited.
- NUMBER_IN_QUOTE, 20 numbers in no linked quote:
  | Location | Number | What it was |
  |---|---|---|
  | Stress and burnout ¶1 | 779 | sample, Höcker et al. (2024) |
  | Stress and burnout ¶2 | 96 | sample, Limanta et al. (2023) |
  | Stress and burnout ¶3 | 382, 1617 | follow-up / first sample, Somasundram et al. (2022) |
  | Stress and burnout ¶4 | 318 | sample, Mostafa (2021) |
  | Stress and burnout ¶5 | 456; 72%, 703, 57% | sample, Krishnan et al. (2024); results and sample, Kotowski et al. (2022) |
  | Work-life balance and job satisfaction ¶1 | 16,473 | sample, Palumbo et al. (2022) |
  | Conditions that shape the link ¶1 | 525, 329 | samples, Van Slyke et al. (2022a, 2022b) |
  | Conditions that shape the link ¶3 | 226 | sample, Sasaki et al. (2023) (the abstract spells it "Two hundred twenty-six") |
  | Conditions that shape the link ¶4 | 41 | sample, Memon et al. (2022) (abstract: "Forty-one") |
  | Conditions that shape the link ¶5 | 92, 20 | sample and hours a week, Carfagno et al. (2024) |
  | Conditions that shape the link ¶6 | 373 | sample, Aboobaker and Shanujas (2025) |
  | Conditions that shape the link ¶7 | 924 | sample, Oakman et al. (2022) |
  | Hybrid work compared with fully remote and on-site work ¶2 | 1000 | sample, Stasiła-Sieradzka et al. (2023) |
  | Chosen versus forced remote work ¶1 | 46 | sample, Vesala and Tuomivaara (2015) |

  Every one of these is correct against the stored abstract (`library/abstracts/<doi>.txt`, checked with grep), so
  none was invented; but the quotes in quotes.csv were cut before the figures (Q20 even stops at "teachers" where the
  abstract goes on "with 72% of teachers feeling very or extremely stressed"). The rule is that a number must come
  from a verified quote, and quotes.csv is covered by the research approval, so the fix is in the prose: each figure
  was replaced by wording from the same abstract ("a large sample of Europeans", "an empirical study of", "a
  questionnaire study of", "semi-structured interviews", "recruited through LinkedIn", "from the Polish population")
  or dropped; the Kotowski percentages became "many ... felt very or extremely stressed and many felt very or
  extremely burned out", and "Only 382 of the 1617 first respondents" became "Many of the first respondents did not
  take part in the second survey". No figure was spelled out to get past the check. Words: 2717 before, 2720 after
  (floor 2700); no section moved by more than 2 words.
- PARAGRAPH_CITED, Hybrid work compared with fully remote and on-site work ¶4 and Chosen versus forced remote work
  ¶2: "paragraph has no in-text citation". Both are the paragraphs that carry a gap tag. The draft gate accepts a gap
  tag in place of a citation; integrity gate 1 does not, as specified. Not edited: they change when their gaps are
  resolved (see the gap table).
- GAPS_RESOLVED, 5 gap tags (the gap table).

## Defects found
1. Fixed (`fix(4): inline quotation may end with APA's comma or period`), test first.
   `integrity.inline_quotations` kept a comma or period just before the closing quotation mark, so a verbatim
   quotation written in APA style (`"... and productivity,"` for a source sentence ending `productivity.`) failed
   QUOTE_IN_SOURCE. Now one `,` or `.` right before the closing mark is dropped before matching; a comma anywhere else
   inside the quotation still fails. Test `test_apa_comma_or_period_inside_closing_quotation_mark` (RED: verdict FAIL
   for `satisfaction,”`; GREEN: 48 integrity tests OK). DATABASE.md's QUOTE_IN_SOURCE row says so.

No other tool defect. The numbers are a draft failure (the drafter used the abstracts, the rule wants the quotes), and
the two PARAGRAPH_CITED failures are the rule as specified.

## Checker input
`python3 -m ara integrity pairs remote-work-wellbeing` (after the fixes): valid JSON, 22,965 bytes, 23 entries (every
body paragraph with a quote link, Introduction ¶2 to Conclusion ¶1), 27 quote links over all 22 quote ids, every entry
`{location, paragraph, quotes}`, no entry without quotes, no HTML comment left in a paragraph, longest paragraph 865
characters. The integrity-checker sub-agent was not dispatched here (the controller runs it).

## Gaps (for the user: back with evidence, or drop the claim)
| # | Section (location) | Gap text | Outline claim | Assessment |
|---|---|---|---|---|
| 1 | Introduction ¶3 | no included source states the overall prevalence of remote work across countries in 2015-2024 | The review asks whether remote and hybrid work go with more or less stress, burnout and dissatisfaction, and under which conditions | Drop is more realistic. Cross-country prevalence figures come mostly from Eurostat, ILO and OECD (grey literature), and peer-reviewed prevalence papers are single-country or about feasibility, not 2015-2024 prevalence. The paragraph already sets prevalence aside. Lead without a search: Olafsen et al. (2025, included) "explored the prevalence of remote work" in Norway, but the abstract gives no figure. If searching: "telework prevalence cross-national Europe 2015-2021", "working from home prevalence countries survey". |
| 2 | Work-life balance and job satisfaction ¶4 | no included study follows job satisfaction of remote workers beyond 2022 | How much of the satisfaction gain lasts once home-working is no longer new is unclear | Evidence plausible but thin: post-2022 panel analyses of working from home and job satisfaction exist, but few were published by the run's year_to (2024). Search: "working from home job satisfaction longitudinal panel post-pandemic", "telework job satisfaction 2023 panel data". |
| 3 | Hybrid work compared with fully remote and on-site work ¶4 | no included study compares all three arrangements longitudinally | Few studies compare remote, hybrid and on-site workers with the same validated wellbeing measures | Evidence plausible: some 2023-2024 panel or multi-wave studies compare the three arrangements on burnout or wellbeing. Search: "hybrid fully remote on-site employees burnout longitudinal", "work arrangement hybrid remote office well-being multi-wave". If found, ¶4 needs a citation anyway (its PARAGRAPH_CITED failure). |
| 4 | Chosen versus forced remote work ¶2 | no included post-2022 study of voluntary remote work and wellbeing | Whether chosen remote work after the pandemic resembles that earlier picture is not covered | Evidence plausible: post-pandemic studies of choice or preference fit in telework exist. Search: "voluntary telework well-being post-pandemic", "remote work preference fit employee well-being". Lead without a search: Olafsen et al. (2025) on employee wishes versus wellbeing (a new quote would still need research reapproval). If dropped, ¶2 keeps no citation and still fails PARAGRAPH_CITED unless it is folded into ¶1 or cut. |
| 5 | Conclusion ¶2 | full texts were not read, so effect sizes and methods are unchecked | The evidence is mostly cross-sectional, abstract-based in this review, and from the pandemic period | No search can resolve it: it is a limit of this review, not missing evidence. Realistic routes: drop the claim from the outline (the plan gate wants every claim to carry a [Qn] or a gap tag) and keep the limitation as plain prose in the Conclusion (the last section is exempt from PARAGRAPH_CITED), or read the full texts, which is outside the tool (no ProQuest automation). Needs the user's decision on whether a stated review limitation may stay untagged. |

## Follow-ups (not fixed here)
- The draft gate accepts a gap paragraph without a citation; integrity gate 1 then fails it twice (PARAGRAPH_CITED and
  GAPS_RESOLVED). Correct as specified, but a drafter only learns it at step 9.
- Drafting guidance: /paper step 8 does not say that every figure in the prose must be inside a linked quote. The
  drafter used figures from the abstracts and hit 20 NUMBER_IN_QUOTE failures; a line in step 8 (or a draft gate
  WARNING) would catch this earlier.
- Spelled-out numbers stay unchecked (documented limit): the draft still has "six months apart", "three time points",
  "at least two days a week" and "sixth European Working Conditions Survey", all checked by hand against the abstracts.
- Any further FAIL on a changed paper.md will be the third distinct version in a row and print `STOP:`.

## Timings (UTC, 2026-12-07)
- First `ara integrity` 17:16:58 (0.10 s), after the fixes 17:19:42 and 17:19:54 (same paper.md).
