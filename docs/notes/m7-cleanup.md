# M7 clean-up (Step 7.C): token meter, wording record, guard and record hardening

Date: 2026-12-09 (UTC). Branch `build/m7-cleanup` from main `67a7565`; plan
`docs/superpowers/plans/2026-12-09-m7-cleanup.md` (commit `6b4c063`). Tasks 1–5 are commits `7aa22d1`..`ab9af20`,
each reviewed to clean; Task 6 is this note and the checkpoint. No real run: everything here is fixture-tested, with
no tokens and no network.

**Why.** Real run 7 left two gaps in the process record: it could not say which round-2 comments the wording pass met
(follow-up 1), and its Model use section was empty because `cost.jsonl` was never written (follow-up 4). Reviewing
the fixes also turned up guard and record holes, fixed here as well.

## What changed, per theme

### A. Token meter in the run (Task 1, Task 5)
- **`ara cost <slug> --session`.** It measures this project's newest Claude Code transcript: the newest `*.jsonl`
  directly in `<CLAUDE_CONFIG_DIR or ~/.claude>/projects/<encoded cwd>`, where every character outside `[A-Za-z0-9]`
  becomes `-`. It tries the cwd, then its realpath. When none is found, it gives a WHAT/WHY/FIX Problem that names the
  folder it looked in and the explicit-transcript form. Giving both forms or neither exits 2.
- **Run total.** The latest line of each session, added up (A3). The printed line is
  `COST: <run total> / <cap> tokens (<pct>%). This session: <n>.`, and the thresholds use the run total.
- **Fixture override.** `ARA_TRANSCRIPT_DIR` counts only while `ARA_FIXTURES` is set.
- **Guard.** academic-env-override denies setting `ARA_TRANSCRIPT_DIR` or `CLAUDE_CONFIG_DIR` (ruling C1).
- **/paper.** The agent runs the meter before every STOP row and before step 15. Exit 1 with a `COST:` line warns at
  80% (finish the step). Exit 2 with a `COST:` line means stop. Exit 1 with WHAT/WHY/FIX is a Problem: report it once
  and go on, since the meter never blocks a run.

### B. Per-comment wording record (Task 2, Task 3, Task 5)
- **`ara revise wording <slug> workspace/runs/<slug>/inbox/wording.json`** (`ara/wording.py`, new). The agent writes
  the draft `inbox/wording.json`. ara validates it and writes the protected `response-final.json`: one entry per
  comment of the final round, either `wording` (with changed locations checked against the delta, as respond's
  `changed`) or `not-answered` (with a reason).
  - It is allowed after a round-1 `accept` or a round-2 `accept` or `minor`. It is refused before the final decision,
    after a reject and after a round-2 `major`.
  - It refuses with every content-freeze Problem, and when paper.md changes while it runs.
- **Re-check.** `ara gate revise` re-checks the file (`wording.check`): stale against paper.md, hand-edited, or
  present after a round-2 `major`. Every such Problem's FIX names the re-run command.
- **Finalize approval.** `response-final.json` is an optional finalize approval input. An approval made before this
  change (real run 7) stays current while the file is absent, and goes stale, naming it, once one is written.
- **Process record.**
  - New section `## Comments answered in wording`.
  - The not-answered section gives each comment's reason. With no record, it keeps the F2 note.
  - The `## Model use` section ends with the run total.
- **/paper.**
  - Step 13 writes `inbox/wording.json` and runs `ara revise wording`. It is offered after a round-1 `accept` too
    (ruling C5).
  - The End row tells the user which comments were answered in wording and which were not, with the reasons.

### C. Guard and record hardening (Task 3, Task 4)
- **Record escapes.**
  - `_text` escapes `\`, `[`, `]`, `!` and `<`, so `<!--` shows as `\<\!--` (ruling C2) and no backslash can cancel
    an escape.
  - `_cell` escapes `|` after `_text`.
  - The disclosure sits byte-verbatim in a fence one backtick longer than its longest backtick run.
- **Record rows.** The finalize row reads `exported now`. `ara export` re-reads the finalize approval after writing
  the record and stops, writing no export.json, if the approval changed while it ran.
- **`-m ara` is the CLI only.** `python3 -m ara.<module>` (such as `ara.refdoc`) now counts as a writer in 11 rules.
- **Editor writers.** `sponge`, `ex`, and `vi`/`vim`/`nvim` with `-c`/`-e`/`-s`/`--cmd`/`+cmd` are writers in 12 rules,
  and `git checkout`/`git restore` was added where it was missing.
- **Absolute and quoted command names.** An optional path prefix after the command-position anchor (ruling C3) covers
  `/usr/bin/vim` and `/bin/rm`. `field: plain` on 6 shell rules (ruling C4) covers `'vim'`, and also closes
  `'sed' -i` on run.json, library and approvals.
- **`academic-run-dir-shell` (new).** It denies removing or moving a run folder.
- **R12.** It now also names `inbox/wording.json`: any cp, mv, ln, install, rsync, ditto, scp or cpio naming it is
  denied, whatever the destination.

## Decisions taken here
- **User decision (2026-12-09): the draft is `inbox/wording.json`.** The plan's `inbox/response-final.json` was
  dropped, because recording it would have widened the revise rules' inbox exemption, loosening a guard rule. The
  draft has a name no guard rule covers, and `ara revise wording` writes the protected `response-final.json`. This
  replaced plan decision B6.
- **C1.** Deny `CLAUDE_CONFIG_DIR` in academic-env-override. HOME is not denied, because the false positives would be
  too broad. It is a documented residual: a HOME override can redirect `--session`, and the cap is a budget aid, not
  a tamper-proof control (DATABASE `cost.jsonl`, SECURITY "Runaway cost").
- **C2.** The escaped comment opener is the literal `\<\!--`. The brief's `\<!--` was an error, since `!` is escaped
  too.
- **C3.** An optional path prefix after the command-position anchor, in the editor fragment and the run-folder rule.
  This is a tightening.
- **C4.** `field: plain` on the drafts, library, approvals, corpus, run-manifest and run-features shell rules (6
  rules). This is a tightening, and every existing must-allow still passes.
- **C5.** The wording pass is also offered after a round-1 `accept`, consistent with B2's validity rule. It is one
  optional pass that a user can skip.
- **R12 widened** to name `inbox/wording.json` (a tightening carried from the Task 2 review into Task 4).

## Verified
All runs are on the final tree, HEAD `ab9af20` plus this task's docs.

| Command | Result |
|---|---|
| `ARA_REQUIRE_PANDOC=1 make check` | exit 0: 194 core + 37 project + 863 Python tests OK; every shell suite 0 failed |
| `bash tests/sh/academic-guard.sh` | 676 passed, 0 failed |
| `bash tests/sh/academic-guard-cleanup.sh` | 205 passed, 0 failed |
| `bash tests/steps/ara-7c.sh` | 11 ok, exit 0 |
| `bash scripts/verify-feature.sh avatars/work/feature_list.json ara-7c` | ara-7c PASSING |

Per task, at its review:
- **Task 1:** test_cost has 13 tests, and the clean-up guard tests went 7/4 before the C1 fix and green after it.
- **Task 2:** 853 Python tests OK.
- **Task 3:** 862 OK.
- **Task 4:** the clean-up guard tests went RED 90/89, then GREEN 179/0, then 205/0 after the fix round. The old guard
  suite stayed at 676/0.
- **Task 5:** golden 7 tests OK, ara-7c 11/11, project 37/0 and 863 OK.

## Deferred
From the plan:
- `python3 -m ara search … --out FILE` writes any path, including a protected run file, through the CLI exemption.
  The `--exported` and gate hash checks catch the result. A path check in `ara search --out` is its own change.
- The agent can run `make refdoc`, which rewrites `templates/apa-reference.docx`. This predates the clean-up, and the
  guard sees only `make`.
- Editor writers in `academic-code-shell` and `academic-guard-rules-shell`. Those files are tracked by git, so a diff
  shows any change.
- Real-run-7 follow-ups 2 (a number-format allowance under the freeze), 3 (Method heading level) and 5 (`examples/`,
  ara-7e).

From the reviews (`minor (deferred)`):
- **Task 1.**
  - Transcripts without a session id all count under one key.
  - A cwd long enough that Claude Code truncates its folder name is not handled. The result is a clean refusal.
  - The usage error shows the top-level usage.
- **Task 2.**
  - A variable-spliced copy from `inbox/wording.json` (`${f}se-final.json`) was allowed, a pre-existing class. R12
    now denies it.
  - A hand edit of a note's text is not detectable: it is a known limit.
  - The read-refusal WHY drops the JSON parse position, and the path appears twice.
- **Task 3.**
  - Some DATABASE.md lines are over 120 characters.
  - There is a window between the approval re-check and the manifest build.
- **Task 4.**
  - The run-folder rule over-blocks unrelated paths ending in `-runs`/`-workspace`; narrowing it is a follow-up.
  - These forms are not covered:
    - `python -c` with `shutil.rmtree`/`move` on a run folder;
    - `tar --remove-files`;
    - `git checkout`/`git restore` of a whole run folder (it is gitignored, so the impact is near none).
  - `mv` into a run folder is denied, which /paper does not need.
- **Task 5.**
  - The golden fixture calls the private `wording._delta`.
  - A scratch render left one `mkdtemp` folder outside the repo.

## Next
7.E (examples, needs the user's topic and token approval), 7.R (release) and 7.M (multi-avatar shell). The next real
run is the first to fill `cost.jsonl` and `response-final.json` live.
