# Real run 2: new run to the plan stage on live OpenAlex and Crossref

Date 2026-12-07 (UTC). Temp workspace (`ARA_WORKSPACE=$(mktemp -d)`), never the repo's `workspace/`. No email or identity
sent to the APIs. Network only through `python3 -m ara` (OpenAlex search, Crossref add and recheck).
Topic: "remote work and employee wellbeing", 2015-2024, slug `remote-work-wellbeing`, literature-review, 3000 words.
Angle: how remote and hybrid work relate to psychological wellbeing (stress, burnout, satisfaction) and the conditions that shape the link.
The run also serves as the R31 replay of real run 1.6 (see "Replay after hardening" there).

## Approvals (all by the user)
All three approvals were given by the user in their own terminal with `bash scripts/stage.sh approve`; none was simulated.
| Stage | ts (UTC) | rechecked | head_sha | inputs |
|---|---|---|---|---|
| research-plan | 2026-12-07T04:08:03Z | false | a8e7157 | 2 |
| research | 2026-12-07T04:30:47Z | true (38 references, live Crossref and OpenAlex) | d961610 | 7 |
| plan | 2026-12-07T04:46:12Z | false (the plan adds no DOIs) | 66b0ab2 | 8, including outline.md |

## Commands
1. `python3 -m ara run new remote-work-wellbeing --topic ... --angle ... --paper-type literature-review --words 3000 --from 2015 --to 2024`;
   `verify-feature.sh .../feature_list.json stage-intake` PASSING.
2. `ara template rq-brief`, filled (4 phrases); `ara gate research-plan` passed. User approval.
3. `ara search "<phrase>" --run remote-work-wellbeing --qid Q1..Q4 --from 2015 --to 2024 --limit 12`:
   "remote work employee wellbeing" (12 of 99), "telework job satisfaction stress" (12 of 29),
   "working from home mental health employees" (12 of 350), "hybrid work burnout" (12 of 115).
4. Screening by title and abstract; `ara add` one DOI per argument; `ara prisma`.
5. matrix.csv written by hand from the abstracts; quotes.csv 22 abstract quotes; `ara quotes check` ok.
6. `ara template brief`; References pasted from `ara refs`; `ara verify` ok; `ara gate research` exit 0;
   `ara recheck` dry run ok (38 references, 16 s). User approval with the live recheck.
   `verify-feature.sh ... stage-research` PASSING.
7. `ara template outline`, filled; `ara gate plan` exit 0; `verify-feature.sh ... stage-plan` PASSING. User approval.

## PRISMA (prisma.json)
identified 48 (search 48, corpus 0); duplicates removed 0; screened 48; included 38;
excluded 10: OFF_TOPIC 6, OTHER 2 (a legal analysis; a theoretical operationalisation), NOT_IN_CROSSREF 1 (10.19204/2021/wrkn8),
LANGUAGE 1 (10.21009/jrmsi.014.1.05, abstract in Indonesian).
Four on-topic records with no abstract in OpenAlex or Crossref (10.1016/j.jbusres.2022.07.002, 10.1016/j.ijdrr.2022.103174,
10.1007/s10111-022-00693-4, 10.1016/j.bushor.2020.09.004) were included on their title with `evidence_from=none`.

## Evidence caveat: abstract only
All 22 quotes come from abstracts; none from full text. ara has no command to fetch an OpenAlex `oa_url` PDF (3 of the 4
title-only papers have one), and the agent may not write `sources/`, so no full text was read. The matrix rows are
paraphrased from abstracts (34 rows) or say that no text was read (4 rows); methods and effect sizes are unchecked and
`peer_review_confirmed` stays `unknown`. The user can add PDFs to `sources/` and run `ara corpus scan` before drafting.

## Outline (final outline.md)
```
# Remote and hybrid work and employee wellbeing: what the 2015-2024 evidence shows and what shapes it

## Introduction
Purpose: Set out why remote and hybrid work matter for employee wellbeing and state the review question.
Words: 300
- Most of the evidence comes from the forced home-working of COVID-19, and experiences differed between groups of employees [Q16]
- The review asks whether remote and hybrid work go with more or less stress, burnout and dissatisfaction, and under which conditions [MATERIAL GAP: no included source states the overall prevalence of remote work across countries in 2015-2024]

## Stress and burnout
Purpose: Compare studies that link remote work with less strain against those that link it with more.
Words: 600
- Remote work and work autonomy were associated with lower perceived burnout among office employees [Q1]
- Working from home went with lower work stress and higher job satisfaction among legal employees [Q18]
- Burnout and stress among Canadian home workers fell over the course of the pandemic [Q6]
- A positive view of remote working went with less emotional exhaustion [Q21]
- Other studies report anxiety, depression and exhaustion linked to working from home [Q17] and high stress and burnout among teachers working remotely [Q20]
- Perceived benefits of remote work can hide work-life conflict and occupational health costs [Q3]

## Work-life balance and job satisfaction
Purpose: Show the two-sided effect of telework on work-life balance and satisfaction.
Words: 450
- Telework harmed work-life balance directly in a large European sample [Q4]
- The same data show an indirect gain, as telework raised motivation and, through it, job satisfaction [Q5]
- How much of the satisfaction gain lasts once home-working is no longer new is unclear [MATERIAL GAP: no included study follows job satisfaction of remote workers beyond 2022]

## Conditions that shape the link
Purpose: Explain which job, home and social conditions make remote work better or worse for wellbeing.
Words: 700
- Job demands such as overload and social isolation drove teleworkers' distress [Q8], while autonomy and resilience drove eustress [Q9]
- Autonomy carried part of the burnout benefit of remote work [Q2]
- A poor home working environment was linked to mental health even after adjusting for job stressors [Q7]
- Technical problems, distractions, poor communication and weak social support caused distress among home workers [Q19]
- Leader-member relations shaped remote workers' loneliness and intention to quit [Q10]
- Cyberbullying hurt wellbeing more among fully remote than hybrid employees [Q11]
- The effects of working from home appear to differ by gender [Q12]

## Hybrid work compared with fully remote and on-site work
Purpose: Weigh the evidence that hybrid work is the most favourable arrangement.
Words: 450
- A comparative study found hybrid work best for wellbeing, engagement and productivity [Q14]
- Hybrid workers also had the largest resource losses as well as gains [Q13]
- In healthcare, hybrid work acted as both a job resource and a job demand [Q22]
- Few studies compare remote, hybrid and on-site workers with the same validated wellbeing measures [MATERIAL GAP: no included study compares all three arrangements longitudinally]

## Chosen versus forced remote work
Purpose: Contrast pre-pandemic chosen telework with pandemic home-working.
Words: 250
- A short, chosen telework retreat lowered stress and raised work satisfaction before the pandemic [Q15]
- Whether chosen remote work after the pandemic resembles that earlier picture is not covered [MATERIAL GAP: no included post-2022 study of voluntary remote work and wellbeing]

## Conclusion
Purpose: Summarise the conditional answer and the limits of the evidence.
Words: 250
- Remote and hybrid work are neither good nor bad for wellbeing in themselves; autonomy, demands, home set-up and relationships decide the effect [Q2] [Q8]
- The evidence is mostly cross-sectional, abstract-based in this review, and from the pandemic period [MATERIAL GAP: full texts were not read, so effect sizes and methods are unchecked]
```
Counts: 7 sections, Words total 3000 (target 3000, within 10%). 26 claims: 21 carry a [Qn], 5 are [MATERIAL GAP: ...],
none carry both. 22 distinct quote ids, all 22 quotes in quotes.csv used.

## `ara gate plan remote-work-wellbeing` (exit 0, at 66b0ab2)
```
WARNING 10.1007/s10111-022-00693-4 in matrix.csv is never used in outline.md: it has evidence_from none (no text read), so it cannot be quoted; to use it, scan its PDF with python3 -m ara corpus scan remote-work-wellbeing
WARNING 10.1016/j.bushor.2020.09.004 in matrix.csv is never used in outline.md: it has evidence_from none (no text read), so it cannot be quoted; to use it, scan its PDF with python3 -m ara corpus scan remote-work-wellbeing
WARNING 10.1016/j.ijdrr.2022.103174 in matrix.csv is never used in outline.md: it has evidence_from none (no text read), so it cannot be quoted; to use it, scan its PDF with python3 -m ara corpus scan remote-work-wellbeing
WARNING 10.1016/j.jbusres.2022.07.002 in matrix.csv is never used in outline.md: it has evidence_from none (no text read), so it cannot be quoted; to use it, scan its PDF with python3 -m ara corpus scan remote-work-wellbeing
WARNING 10.1108/ijoa-03-2021-2685 in matrix.csv is never used in outline.md (no [Qn] quotes it): use it or drop it on purpose
WARNING 10.1108/ijwhm-08-2020-0152 in matrix.csv is never used in outline.md (no [Qn] quotes it): use it or drop it on purpose
WARNING 10.18203/2394-6040.ijcmph20234126 in matrix.csv is never used in outline.md (no [Qn] quotes it): use it or drop it on purpose
WARNING 10.24083/apjhm.v16i3.977 in matrix.csv is never used in outline.md (no [Qn] quotes it): use it or drop it on purpose
WARNING 10.24200/jonus.vol9iss2pp577-602 in matrix.csv is never used in outline.md (no [Qn] quotes it): use it or drop it on purpose
WARNING 10.3233/wor-210691 in matrix.csv is never used in outline.md (no [Qn] quotes it): use it or drop it on purpose
WARNING 10.33545/26633213.2023.v5.i1a.132 in matrix.csv is never used in outline.md (no [Qn] quotes it): use it or drop it on purpose
WARNING 10.3390/economies9030096 in matrix.csv is never used in outline.md (no [Qn] quotes it): use it or drop it on purpose
WARNING 10.3390/ijerph20136318 in matrix.csv is never used in outline.md (no [Qn] quotes it): use it or drop it on purpose
WARNING 10.4103/ipj.ipj_72_21 in matrix.csv is never used in outline.md (no [Qn] quotes it): use it or drop it on purpose
WARNING 10.47119/ijrp1001051720223650 in matrix.csv is never used in outline.md (no [Qn] quotes it): use it or drop it on purpose
WARNING 10.48205/gbr.v19.11 in matrix.csv is never used in outline.md (no [Qn] quotes it): use it or drop it on purpose
WARNING 10.56442/ijble.v5i2.896 in matrix.csv is never used in outline.md (no [Qn] quotes it): use it or drop it on purpose
WARNING 10.9770/jesi.2024.11.4(6) in matrix.csv is never used in outline.md (no [Qn] quotes it): use it or drop it on purpose
gate plan passed for remote-work-wellbeing
```
18 WARNINGs, never Problems: 14 included papers with abstracts that no outline quote uses, and the 4 title-only papers,
which cannot be quoted. The gate passed on the first run; no outline edit was needed.

## Defects found and fixed (each with a test written first; make check green after each)
1. a8e7157 `ara run new --paper-type "literature review"` reached manifest validation and its FIX pointed at run.json, which
   was never written. Now argparse choices: --help lists the types and a bad value exits 2.
2. 2eed9b5 tests/sh/scholar.sh had no summary line or exit status, so `make check` passed while it printed 36 FAILs.
3. d46375a A regression from (1): ara.run read templates/run.schema.json at import, which broke ara copied without templates/.
   PAPER_TYPES is now a literal, with a unit test that it matches the schema.
4. 1278148 In zsh an unquoted variable sent 40 DOIs to `ara add` as one argument. Live Crossref answered with the first
   DOI's record, the record was stored, and writing the abstract crashed (OSError: file name too long). Such an argument
   is now refused before any lookup.
5. 6a32ec7 A record without an abstract must be screened on its title (DATABASE), but a matrix row had to say abstract or
   full-text, which forced a false label or a wrong exclusion. `evidence_from=none` is now allowed; quoting such a paper is
   a Problem. DATABASE and /paper step 4 were updated.
6. 5df2d67 APA: Title Case titles with lowercase "during"/"between" stayed in Title Case, and en-dash compounds
   (Work–Life) were not lowered.
7. d961610 citecheck: the DOI 10.9770/jesi.2024.11.4(6) was cut at the parenthesis, so the brief's own reference read as
   unverified; "(Van Slyke et al., 2022a, 2022b)" counted only 2022a.
8. 66b0ab2 plan warning: the title-only papers were told to "use it or drop it", which is impossible. The warning now says
   they cannot be quoted and points at `ara corpus scan`.
Carry-over fixes from task 2 (a2680c9): CommonMark fences in outline.py, pinned plan refusal reasons, ara-2 runs make check.

## Rough edges left for the controller (not fixed)
- The APA converter leaves ALL CAPS titles as they are and lowercases proper nouns. `ara title` fixed 7 titles here
  (Malaysia, Indonesia, Egypt, Australia, India, Chinese, an all-caps title, a mixed-case title).
- `ara title` prints the citation without the run's a/b suffix.
- Crossref data quirks: author "V. Villasquez, I."; an author "Huang, S. (.".
- Crossref's issue year can fall after the OpenAlex year (Olafsen et al., 2025; Aboobaker & Shanujas, 2025, both 2024 in
  OpenAlex). No gate checks the year range.
- `ara add` stores a record under Crossref's DOI but writes its abstract under the requested DOI. Fixed in 6cb78a3
  (record and abstract both use Crossref's DOI, with a NOTE).
- /paper tells the agent never to set ARA_WORKSPACE. A temp-workspace run needs it, so this run set it by the
  controller's instruction.

## Timings (UTC, 2026-12-07)
- 02:20 start (carry-over fixes, then `run new`); 04:08 research-plan approved (this includes the paper-type fix and the
  wait for approval).
- 04:09 to 04:29 search, screening, add, matrix, quotes and brief, including 5 defect fixes; research approved 04:30.
- 04:31 to 04:46 outline, plan gate and 1 defect fix; plan approved 04:46.
- Measured: `ara recheck` 16 s (38 references); `ara gate plan` 0.07 s. Searches and `ara add` were not timed.
