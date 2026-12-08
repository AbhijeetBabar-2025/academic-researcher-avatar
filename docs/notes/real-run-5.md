# Real run 5: simulated peer review (round 1) on the run remote-work-wellbeing

Date: 2026-12-07 (UTC).

**Where it ran.** The user's temp workspace from real runs 2–4,
`ARA_WORKSPACE=/var/folders/5j/06sr102s58l3qdg2wy4p_51r0000gn/T/tmp.7xLLcYZNtJ`. The repo's `workspace/` was never used.
There was no network and no search. Reviews and the decision stay in that workspace and are not committed.

**What was reviewed.** `paper.md`, unchanged since integrity PASS: 3068 words, sha256 `82b404df…`. No approval is
needed in the review stage, and none was given, simulated or touched.

## How it was run
The controller ran /paper step 10 in place of the main agent.

- **Agent type.** The `.claude/agents/` reviewer types live in this repo, and the building session (another repo)
  cannot load them. So each reviewer and the editor ran as a general-purpose agent on opus, told to follow its
  `.claude/agents/<role>.md` file exactly.
- **Packet.** Each agent read the review packet from `inbox/packet.json`, written by
  `python3 -m ara review packet remote-work-wellbeing`, and nothing else.
- **No commands.** The agents were told to run no commands and write nothing.
- **Not tested here.** The reviewer and editor agents now have `tools: Read` only and read the packet file that
  `/paper` writes. The first live dispatch of the Read-only reviewer and editor agents is pending (follow-up 1).

## Commands
1. `python3 -m ara gate integrity remote-work-wellbeing`: passed.
2. `python3 -m ara review packet remote-work-wellbeing > inbox/packet.json`: exit 0. The packet holds 34 paper
   paragraphs, 66 matrix rows and 29 checker notes.
3. The five reviewers ran in parallel: journal-fit, r1 (methods), r2 (domain), r3 (writing) and devils-advocate.
   Each returned JSON, which the controller saved to `inbox/<role>.json` with the Write tool.
4. `python3 -m ara review record remote-work-wellbeing <role> inbox/<role>.json` for each role:
   - journal-fit: 10 comments
   - r1: 15 comments
   - r2: 12 comments
   - r3: 16 comments
   - devils-advocate: refused on the first try. Its summary had 1558 characters after whitespace was collapsed, and the
     cap is 1500. The refusal went into `rejects.jsonl`. The reviewer was sent the WHAT line, returned a shorter
     summary with the scores and comments unchanged, and the second record call stored 14 comments.
     One refusal is below the STOP count of 2.
5. The editor ran as a general-purpose agent following `editor.md`, reading the five stored `review-1/<role>.md`
   files. It returned `major`, and the controller saved that to `inbox/editor.json`.
6. `python3 -m ara review decide remote-work-wellbeing inbox/editor.json` returned
   `decision major (floor: major)`, exit 0.
7. `python3 -m ara gate review remote-work-wellbeing`: passed.
8. `bash scripts/verify-feature.sh <run>/feature_list.json stage-review` reported PASSING. `ara run status` shows
   review `passing` and revise `not_started`.

## Result

**Decision: major revision. Floor: major.**

Two things set the floor:
- r1 scored search_method 1;
- the reviews hold 15 major comments in total.

| Role | Scores | Comments (major) |
|---|---|---|
| journal-fit | fit 3, contribution 3, audience 3 | 10 (2) |
| r1 | search_method 1, evidence_use 3, limitations 3 | 15 (3) |
| r2 | accuracy 4, coverage 3, synthesis 4 | 12 (3) |
| r3 | clarity 4, structure 3, apa_style 3 | 16 (2) |
| devils-advocate | counterarguments 2, overreach 3, alternative_explanations 2 | 14 (5) |

The editor's rationale names every major comment by id, in ten groups. It chose not to reject, on the grounds that
every fault can be fixed in revision.

**Themes several reviewers raised independently:**
- No Method section: search source, criteria and counts.
- Abstract-only basis.
- Contrary or comparative studies in the matrix left uncited: Burn et al. 2022, Escudero-Castillo et al. 2021,
  Willett et al., Tao et al. and others.
- Causal verbs used for cross-sectional data.
- The "opposite" evidence rests on studies with no comparison group.
- The Orešković et al. "make the same call" wording overstates what they said. Five of five reviewers raised this.
- The "one pre-pandemic study" claim conflicts with Smirnykh.
- The AI-use disclosure says "checked against the cited sources", but only abstracts were read.

## What the run showed
- **The review differs from the integrity gate.** The gate passed, yet the reviewers found what it cannot see:
  - selection bias (uncited contrary matrix rows);
  - missing method reporting;
  - causal overreach;
  - claims of moderation from studies that sampled remote workers only.

  This is the stage's purpose. Integrity checks that each claim is supported; review checks whether the argument
  holds.
- **Schema enforcement worked live.** The over-long summary was refused with a WHAT/WHY/FIX message, the reviewer
  fixed it from that message alone, and the refusal was logged.
- **The floor rules were applied as designed.** The editor could not go below major and did not.
- **Cross-reviewer agreement.** It is a useful signal for the revise stage (milestone 6): comments raised by three or
  more roles are the clearest revision targets.

## Follow-ups
1. The first live dispatch of the Read-only reviewer and editor agents is pending: run them as real sub-agents inside
   this repo.
2. A real paper revision needs either a Method section built from `screening.csv` and PRISMA counts or an explicit
   rapid-review framing. This feeds milestone 6, and possibly an `ara` command that renders the method paragraph from
   run data.
3. The AI-use disclosure template should say "checked against the abstracts" when no full text was read (finalize
   stage).
