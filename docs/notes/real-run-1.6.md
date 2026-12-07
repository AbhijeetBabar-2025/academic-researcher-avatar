# Real run 1.6: intake to research gate on live OpenAlex and Crossref

Date 2026-12-06. Temp workspace (`ARA_WORKSPACE=$(mktemp -d)`), never the repo's `workspace/`. No email or identity
sent to the APIs (the adapters take no mailto; User-Agent is `academic-researcher-avatar/0.1`). No model spend beyond this session.
Topic: "remote work and employee wellbeing", years 2015-2024, slug `remote-work-wellbeing`.

## Approval (SIMULATED)
`research-plan` was approved by the build controller running `scripts/stage.sh approve` in the temp workspace to stand in for
the human. This is a SIMULATED approval; it proves the gate reads the file, not that a human reviewed the plan.
The `research` approval was not given or simulated (the brief was not human-reviewed).

## Commands
1. `python3 -m ara run new remote-work-wellbeing --topic "remote work and employee wellbeing" --from 2015 --to 2024`
2. rq-brief.md written by hand from `templates/rq-brief.md`; `ara gate research-plan` passed.
3. `ara search "<phrase>" --run remote-work-wellbeing --qid Q1|Q2|Q3 --limit 12` with the phrases
   "remote work employee wellbeing" (99 OpenAlex matches), "telework job satisfaction stress" (29), "working from home mental health employees" (350).
4. Screened all 36 rows by title and abstract availability (reason codes below), then `ara add` for the 28 included DOIs, then `ara prisma`.
5. matrix.csv: 28 rows, `evidence_from=abstract`, filled by a script that extracts verbatim abstract sentences (no full text read).
6. quotes.csv: 8 quotes copied verbatim from stored abstracts; `ara quotes check` ok.
7. brief.md from `templates/brief.md`; References pasted from `ara refs`; `ara verify brief.md --matrix matrix.csv` ok.
8. `ara gate research remote-work-wellbeing` exit 0.

## PRISMA (prisma.json)
identified 36 (search 36, corpus 0); duplicates removed 0; screened 36; included 28;
excluded 8: OFF_TOPIC 3, NO_ACCESS 4 (no abstract in OpenAlex), NOT_IN_CROSSREF 1.

## Included DOIs (28)
10.1002/1348-9585.12410, 10.1080/13678868.2024.2351335, 10.1108/ijoa-03-2021-2685, 10.1108/ijwhm-08-2020-0152,
10.1108/joepp-08-2020-0156, 10.1108/pr-07-2013-0116, 10.1136/bmjopen-2021-052733, 10.1177/00207640231196741,
10.1186/s12889-022-14349-5, 10.15662/ijaesit.2024.0704006, 10.18203/2394-6040.ijcmph20234126, 10.21009/jrmsi.014.1.05,
10.22543/1948-0733.1515, 10.24083/apjhm.v16i3.977, 10.3233/wor-210691, 10.33545/26633213.2023.v5.i1a.132,
10.3390/economies9030096, 10.3390/ijerph182212095, 10.3390/ijerph20010048, 10.3390/ijerph20136318, 10.4018/irmj.291526,
10.4103/ipj.ipj_72_21, 10.47119/ijrp1001051720223650, 10.47153/jbmr41.5922023, 10.48205/gbr.v19.11,
10.5539/ibr.v14n3p41, 10.56442/ijble.v5i2.896, 10.4018/jgim.304063.
Excluded by hand: 10.1108/ijppm-12-2023-0662, 10.1007/s12646-022-00666-7, 10.1108/joepp-03-2024-0135 (OFF_TOPIC);
10.1016/j.jbusres.2022.07.002, 10.1016/j.ijdrr.2022.103174, 10.1007/s10111-022-00693-4, 10.1016/j.bushor.2020.09.004 (NO_ACCESS: no abstract);
10.19204/2021/wrkn8 (NOT_IN_CROSSREF).

## Guard and feature check
In a temp copy of the repo with `.harness/active -> ../avatars/academic`, the guard ALLOWED
`bash scripts/verify-feature.sh <abs-temp-ws>/runs/<slug>/feature_list.json stage-research`, the in-repo form
`workspace/runs/<slug>/feature_list.json`, and `stage-intake` (the baseline `stage.sh approve` call was denied, so the harness was live).
So the command `/paper` tells the agent to run is not blocked: no guard defect.
Real `verify-feature.sh` on the temp run: `stage-intake` PASSING and `stage-research` PASSING (both verified by their `ara gate` commands).

## Defects and findings
1. Two included papers by Van Slyke et al. share author and year (2022). An earlier version of this run EXCLUDED
   10.4018/jgim.304063 (reason OTHER, "near-duplicate") only because the tooling could not tell the two citations apart.
   That was wrong: the paper is relevant and was dropped because of a tooling gap, and the Method text repeated the
   mislabel. Fixed in fix round 1 (R25): `ara apa`, `ara cite` and `ara refs` assign APA suffixes by title over the run's
   included papers (2022a Eustress and Distress..., 2022b Telework Distress...), citecheck keeps suffixes, a bare "2022"
   is reported as ambiguous and a non-existent "2022c" as unmatched, and the Problem never suggests dropping a paper.
   The paper was restored to `include`, `ara prisma` re-run (28 included), its matrix row and quote Q8 added, and the brief
   rewritten with suffixed citations and a corrected Method.
2. OpenAlex lists DOIs that Crossref does not have (10.19204/2021/wrkn8). Handled by existing code: `ara add` fails cleanly, row excluded NOT_IN_CROSSREF.
3. OpenAlex returned records without abstracts (4 of 36); they cannot support abstract-based evidence, so they were excluded NO_ACCESS.
4. Crossref data quirk, not our code: one author is stored as family "V. Villasquez", so the reference reads "V. Villasquez, I."; `ara title` cannot fix authors.
5. `ara prisma` with unadded included DOIs prints one very long WHAT line (one clause per DOI); usable but noisy.
6. `ara run new` and `ara search` print paths relative to the workspace's parent folder (`tmp.XXXX/runs/...` for a temp workspace; `workspace/runs/...` in the repo). Consistent and not wrong, left as is.
7. Matrix columns method/sample are weak when extracted mechanically from abstracts; a human or model pass is needed for a real review.
8. Research-plan approval was SIMULATED (see above). Fix round 1 (R26) now binds the approval to this run: stage must be research-plan and run_sha256 must equal the sha-256 of the current run.json. The simulated approval still passes (run.json unchanged since it was written).
9. Fix round 1 (R27) tightened the brief check: each Findings paragraph and list item needs a citation and a [Qn] whose paper is cited in that same paragraph, every [Qn] in brief.md must exist, and References must equal `ara refs` in set and order. The brief passes.
10. The APA sentence-case converter lowercased "Chinese" in one title (proper noun); `ara title <doi> "<title>"` is the existing fix, not applied in this run.

## Addendum (final review, R31)
- NO_ACCESS was misused. The four records excluded `NO_ACCESS` (10.1016/j.jbusres.2022.07.002,
  10.1016/j.ijdrr.2022.103174, 10.1007/s10111-022-00693-4, 10.1016/j.bushor.2020.09.004) were excluded because OpenAlex had
  no abstract, not because the full text was unobtainable. That is not what NO_ACCESS means: DATABASE now defines it as
  "the user cannot obtain the full text", and `/paper` and INSTRUCTIONS say a record without an abstract is screened on
  its title or left for the full text, never excluded only for lacking an abstract. Defect 3 above is wrong for the
  same reason. The PRISMA numbers of this run are therefore not a fair screening.
- The gate was hardened after this run (final fix wave): approvals now run the gate in strict mode and record input
  hashes, fixture data is refused, full-text quotes need a source manifest, and guard rules close the review's shell
  and path bypasses. This run's approval predates the input hashes, so the hardened gate refuses it ("no input hashes").
- The ara-16 evidence therefore comes from the pre-hardening gate. A replay of this run (re-screen the four records,
  approve through `stage.sh` with a real human) is a follow-up after the user's first real approval; it was not done here.

## Replay after hardening (real run 2, 2026-12-07)
The R31 follow-up was replayed as real run 2 (docs/notes/real-run-2.md), in a fresh temp workspace with the same topic,
years, slug and first three search phrases (`--limit 12`) plus "hybrid work burnout". This time all three approvals
(research-plan, research, plan) were given by the user in their own terminal; none was simulated.
- Re-screening: the four records that 1.6 excluded as NO_ACCESS only because they lacked an abstract
  (10.1016/j.jbusres.2022.07.002, 10.1016/j.ijdrr.2022.103174, 10.1007/s10111-022-00693-4, 10.1016/j.bushor.2020.09.004)
  have no abstract in Crossref either. They are on topic by title, so they were included on their title with the new
  matrix value `evidence_from=none`. Run 1.6's OFF_TOPIC exclusion of 10.1108/ijppm-12-2023-0662 (cyberbullying in remote and
  hybrid work, wellbeing outcome) was reversed to include. 10.21009/jrmsi.014.1.05 (abstract in Indonesian) was excluded as
  LANGUAGE under the rq-brief's English criterion.
- PRISMA: identified 48 (search 48, corpus 0); duplicates removed 0; screened 48; included 38; excluded 10: OFF_TOPIC 6,
  OTHER 2, NOT_IN_CROSSREF 1, LANGUAGE 1. No NO_ACCESS exclusions.
- Recheck: `stage.sh approve remote-work-wellbeing research` ran the strict gate and the live recheck. All 38 included
  references matched live Crossref and OpenAlex, and research was approved 2026-12-07T04:30:47Z (`rechecked: true`,
  head_sha d961610, 7 input hashes).
- Defects the replay exposed, all fixed test-first: `--paper-type` usage error (a8e7157); scholar.sh never failed
  (2eed9b5); the import regression (d46375a); several DOIs in one `ara add` argument were stored and then crashed
  (1278148); no matrix value for a title-only include (6a32ec7, `evidence_from=none`); APA Title Case detection (5df2d67);
  DOIs with parentheses and "2022a, 2022b" citations (d961610); the plan warning for title-only papers (66b0ab2).
  Details are in real-run-2.md.
- Still open: ara cannot fetch an `oa_url` PDF, so title-only papers stay unquotable until the user adds the PDF.
