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

## Gap resolution — research (Task 5a, 2026-12-07)
User decision: back gaps 1-4 with evidence (peer-reviewed journal articles only, screening rules unchanged); gap 5 is
dropped as a gap and handled at the plan step. Searches through `python3 -m ara search "<phrase>" --run
remote-work-wellbeing --qid Qn --limit 10` (OpenAlex, years 2015-2024 from run.json; journal articles with a DOI, not
retracted). No paid service, no login. outline.md, paper.md and the plan were not touched.

Tool fixes first (test-first): `fix(4): integrity STOP count restarts at the latest plan approval` (FAILs before
`approvals/plan.json` `ts` no longer count; missing or unreadable approval counts all) and `fix(4): /paper Draft row
keeps every number inside a linked quote`.

### Searches (hits returned / total matches; screening.csv rows added)
| Gap | Qid | Phrase | Returned / matches | New rows |
|---|---|---|---|---|
| 1 Intro, cross-country prevalence | Q5 | telework prevalence countries | 10 / 14 | 10 |
| 1 | Q6 | working from home prevalence European countries well-being | 10 / 77 | 10 (1 auto DUPLICATE) |
| 1 | Q7 | cross-national telework well-being | 3 / 3 | 3 |
| 1 | Q8 | working from home prevalence countries survey | 10 / 165 | 10 |
| 2 Job satisfaction beyond 2022 | Q9 | working from home job satisfaction longitudinal panel | 4 / 4 | 4 |
| 2 | Q10 | remote work job satisfaction post-pandemic | 10 / 41 | 10 |
| 2 | Q11 | telework job satisfaction panel data | 2 / 2 | 2 |
| 2 | Q12 | return to office employees job satisfaction | 10 / 36 | 10 |
| 3 Hybrid vs remote vs on-site over time | Q13 | hybrid fully remote on-site employees burnout | 0 / 0 | 0 |
| 3 | Q14 | hybrid remote office workers well-being longitudinal | 1 / 1 | 1 |
| 3 | Q15 | hybrid remote on-site workers wellbeing | 1 / 1 | 1 |
| 3 | Q16 | hybrid work arrangement employee well-being | 10 / 51 | 10 |
| 4 Chosen remote work after 2022 | Q17 | voluntary telework well-being | 7 / 7 | 7 |
| 4 | Q18 | remote work preference fit well-being | 10 / 25 | 10 |
| 4 | Q19 | working from home choice wellbeing | 10 / 68 | 10 |
| 4 | Q20 | post-pandemic telework well-being | 10 / 28 | 10 |

108 rows added (48 before, 156 now): 1 auto-marked DUPLICATE, 107 undecided. OpenAlex's search ANDs the words, so long
phrases returned almost nothing (Q13-Q15) and broad ones returned mostly off-topic medicine (Q6, Q18).

### Stopped at screening (blocked)
Writing the 107 decisions into screening.csv (the /paper step 3 action; there is no `ara` command for it) was denied
by the session's permission classifier, in line with the brief's rule that screening.csv is never edited by hand. So
no paper was added, `ara prisma` was not run (it refuses undecided rows), no matrix or quotes row was written, and
`ara gate research remote-work-wellbeing` fails: "screening.csv ... cannot be counted: <107 DOIs> is undecided"
(exit 1). PRISMA is unchanged in prisma.json (48 identified, 38 included) but no longer matches screening.csv.

The proposed decisions (judged from title and abstract with the run's criteria) are saved outside the run folder at
`$ARA_WORKSPACE/proposals/task5a-screening-decisions.py` (dry run by default; `--write` fills only the undecided
rows). Proposed: 34 include, 73 exclude (OFF_TOPIC 66, OTHER 7).

### Per gap, from the screening proposal (not yet backed: nothing was added or quoted)
- Gap 1 (cross-country prevalence): not backed, and the bar stops it. Three peer-reviewed articles do give
  cross-country prevalence: Sostero et al. 2023 (doi 10.2478/izajolp-2023-0006, EU teleworkability and actual
  prevalence), SERIEs 2024 (doi 10.1007/s13209-024-00301-w, working from home levels across 28 EU countries,
  2011-2022) and Acta Sociologica 2017 (doi 10.1177/0001699317722593, sixth EWCS). None reports a wellbeing outcome,
  so all three fail the inclusion criteria (OFF_TOPIC). Only a change of the criteria by the user (for example, an
  explicit allowance for context sources in the Introduction) would let one back the gap.
- Gap 2 (job satisfaction beyond 2022): partial at best. Proposed includes with post-pandemic or panel data: Sri Lanka
  banks post-COVID-19 (10.4038/sljbf.v7i1.54, cross-sectional), Saudi employees after COVID-19
  (10.1080/10669868.2022.2118926), Japan telework-loss panel 2020-2021 (10.1093/ser/mwae009), Russia panel 2016-2021
  (10.1108/ijm-02-2023-0089). None follows job satisfaction of remote workers beyond 2022 over time.
- Gap 3 (three arrangements over time): partial at best. 10.33642/ijbass.v10n1p1 compares remote, hybrid and
  on-premise employees post-pandemic (cross-sectional); 10.56642/brdu.v03i04.017 (hybrid vs in-office) and
  10.55544/sjmars.3.1.6 (remote vs office) compare two. No longitudinal comparison of all three was found.
- Gap 4 (chosen remote work after 2022): partial. 10.1108/er-10-2021-0441 and 10.1108/jkm-01-2021-0003 (telework
  (in)voluntariness and well-being, Portugal, published 2022), 10.1108/jcre-04-2024-0016 (teleworking preferences and
  well-being, Finland, 2024), 10.3390/socsci13060303 (remote and hybrid preferences, interviews 2021-2022).

New quote ids: none. PRISMA: not rerun. `ara gate research`: FAIL (undecided screening rows).

### Task 5b: screening through `ara screen`, research gate passes
The user unblocked screening by asking for a screening command (`feat(4): ara screen ...`: `decide`, `import` all or
nothing with `--override`, `list` with `--json` for a future UI). They dropped gap 1 at the outline step and narrowed
gaps 2-4 to what the sources show. The proposal became `$ARA_WORKSPACE/proposals/task5b-screening-decisions.csv`, with
the gap 1 prevalence-only papers excluded as OFF_TOPIC. `python3 -m ara screen remote-work-wellbeing import <that file>`
recorded 107 decisions (0 overrides, 0 undecided left).

The remaining /paper steps were then run:
- `ara add` for the 34 new includes (all found in Crossref);
- `ara prisma`;
- 34 matrix.csv rows;
- 14 quotes;
- `ara quotes check`: 36 quotes ok.

`ara title` fixed capitalisation only, for 9 titles. brief.md now has an updated Method (second search round, new
PRISMA counts), three new Findings paragraphs (gaps 2, 3 and 4), updated Gaps and References pasted from `ara refs`.
`ara verify` passes on it.

PRISMA (prisma.json): 156 identified, 1 duplicate removed, 155 screened, 83 excluded (OFF_TOPIC 72, OTHER 9,
NOT_IN_CROSSREF 1, LANGUAGE 1), 72 included (38 before, 34 new).

| Gap | Included from its searches | New quotes (id: DOI) | Backed? |
|---|---|---|---|
| 1 Prevalence across countries | 0 qualifying | none | No. 3 prevalence articles were excluded (no wellbeing outcome); the claim is to be dropped at the outline step |
| 2 Job satisfaction beyond 2022 | Q9-Q12: 12 includes | Q23, Q24: 10.1093/ser/mwae009; Q25: 10.1108/ijm-02-2023-0089; Q26, Q27: 10.3389/fpsyg.2023.1258750; Q28: 10.3390/socsci13060303 | Partly. Panels end in 2021, and post-pandemic studies are cross-sectional |
| 3 Hybrid vs remote vs on-site over time | Q13-Q16: 8 includes | Q29, Q30: 10.33642/ijbass.v10n1p1; Q31: 10.3390/info12080293 | Partly. The comparisons are cross-sectional; none is longitudinal |
| 4 Chosen remote work after 2022 | Q17-Q20: 12 includes | Q32, Q33: 10.1108/er-10-2021-0441; Q34: 10.1108/jkm-01-2021-0003; Q35: 10.1108/jcre-04-2024-0016 (autumn 2022 data); Q36: 10.3390/socsci13060303 | Partly. No longitudinal or post-2022 study of chosen remote work |

The gap 1 searches (Q5-Q8) also yielded 2 includes, neither on prevalence.

Peer review unconfirmed. These are kept as includes with "peer review unconfirmed" in the screening note, for the user
to review:
- 10.4038/sljbf.v7i1.54 (Sri Lankan Journal of Banking and Finance)
- 10.55544/sjmars.3.1.6 (Stallion Journal)
- 10.55299/ijec.v3i1.818 (International Journal of Economics)
- 10.15294/jdm.v15i1.50277 (Jurnal Dinamika Manajemen)
- 10.56642/brdu.v03i04.017 (Poonam Shodh Rachna)
- 10.52783/cana.v31.1003 (Communications on Applied Nonlinear Analysis)
- 10.6007/ijarbss/v14-i6/21842 (IJARBSS)
- 10.33642/ijbass.v10n1p1 (IJBASS; it backs gap 3 through Q29 and Q30)
- 10.18613/deudfd.1459049 (Dokuz Eylül Maritime Faculty journal)
- 10.24193/subbnegotia.2022.2.01 (Studia UBB Negotia)

`python3 -m ara gate research remote-work-wellbeing`: passed (exit 0). Stopped here for the user's research
reapproval. outline.md, paper.md and the plan were not touched.
