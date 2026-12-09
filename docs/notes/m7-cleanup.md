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

## Follow-ups
Date: 2026-12-09 (UTC). Same branch, plan `docs/superpowers/plans/2026-12-09-m7-followups.md`. Tasks 1–5 are commits
`ed1ddab`..`382055d` (base `b0b99ac`), each reviewed to clean; Task 6 is this section and the checkpoint. No real
run, no tokens, no network.

### What changed, per group
- **A. Token meter** (Task 1, `ara/cost.py`, `ara/cli.py`).
  - Outside `ARA_FIXTURES` the home folder is the password database's, not `HOME`; no entry is a Problem.
  - Every transcript of both forms, `--session`'s pick included, must be a `.jsonl` file whose realpath sits directly
    in this project's folder (cwd or its realpath, realpaths compared); anything else is refused.
  - Lines without a session id each count on their own; the cost usage error shows the cost usage.
- **A. Transcript-folder guard** (Task 2). academic-transcripts-write and academic-transcripts-shell deny writes into
  `~/.claude/projects/`, quote-spliced spellings included. Tar `-x`/`-C`, `unzip`, `curl -o` and `wget -O` count as
  writers there and in academic-cost-shell.
- **B. Run-folder rule** (Tasks 2 and 3, `academic-run-dir-shell`).
  - New verbs: inline python removal (a bare `workspace` or `runs` included), `tar --remove-files`, and
    `git checkout`/`restore` of a run folder (`checkout -b`/`-B`/`--orphan` skipped).
  - Path boundary: `/tmp/test-runs`, `/tmp/my-workspace`, `old-runs` and `myruns/x` are allowed.
  - `mv` into a run folder stays denied; `cp` is the workaround (the fix text says so).
- **B. `ara search --out`** (Task 4). An existing target is refused, and the file opens with exclusive create, which
  closes the race between the check and the write.
- **C. Polish** (Task 5). The wording read refusal keeps the JSON parse position and names the path once; export
  builds the manifest, then re-checks paper.md and the approval, then writes export.json, so a failed re-check leaves
  no manifest; `wording._delta` is now the public `wording.paper_delta`.
- **Docs.** SECURITY (Runaway cost and run-folder rows, `make refdoc`), DATABASE (`cost.jsonl`, raw search files,
  every non-table line within 120 characters), TESTING (the new guard blocks, the meter's production-path tests) and
  INSTRUCTIONS (`--out` never replaces an existing file).

### Decisions
- **F1–F6** as planned: passwd home (`CLAUDE_CONFIG_DIR` from the user's shell still wins); `accepted` by realpath of
  the parent folder; the two transcript-folder rules; sessionless lines counted on their own; a long cwd (F5) keeps the
  clean refusal and is not metered; the cost usage on a usage error.
- **G1** as planned, amended by **ruling F3**: the python tail also covers a bare `workspace` or `runs`; git
  `checkout -b`/`-B`/`--orphan` are skipped; archive and download writers added to the writer lookahead.
- **G2: the fallback (ruling F4).** The adversarial review of the "destination last" allowance found that GNU
  long-option abbreviations (`--target`, `--t=`) could move a run out, and that `mv` into a run folder could plant a
  forged run or swap one in with `-b`. So `mv` into a run stays blocked, `cp` is the workaround, and only the
  path-boundary narrowing landed.
- **G3.** The deferred `--out` note below ("writes any path, including a protected run file") was stale: since
  `cab29d6`, `_check_out` refuses any `--out` outside the raw folders. The gap left was replacing an existing raw file,
  closed by Task 4.
- **G4.** `make refdoc` gets no guard rule: the template is tracked by git, `test_refdoc` fails a wrong template and
  the build is deterministic; a rule would block the user's documented rebuild.
- **H1–H3** as planned.
- **Rulings F1/F2 (size).** `avatars/academic/guardrails.json` is about 400 lines, accepted for a JSON rule file;
  `ara/cli.py` (575) is not split here.

### Verified
All runs are on the final tree, HEAD `382055d` plus this task's docs.

| Command | Result |
|---|---|
| `ARA_REQUIRE_PANDOC=1 make check` | exit 0: 194 core + 37 project + 879 Python tests OK; stage guard 129/0; every shell suite 0 failed |
| `bash tests/sh/academic-guard.sh` | 676 passed, 0 failed |
| `bash tests/sh/academic-guard-cleanup.sh` | 309 passed, 0 failed |
| `bash tests/steps/ara-7c.sh` | 11 ok, exit 0 |

Per task, at its review: Task 1 test_cost 25 tests, 873 OK; Task 2 clean-up guard 259/0, then 279/0 after the fix
round; Task 3 clean-up guard 297/0, then 309/0 after the fallback; Task 4 test_screening 20 tests, 876 OK; Task 5
golden 7 tests, 879 OK. The old guard suite stayed at 676/0 throughout.

### Final fix (after the final review)
- **Run path dot segments** (Important 1). academic-run-dir-shell's run-path segment now skips `//` and `/./` before
  the slug, a trailing `/.`, and any `..` segment after the slug, in the rm/mv and the git checkout/restore branches;
  the inline-python branch takes `runs//x` too. `rm -r workspace/runs/./x`, `rm -r workspace/runs//x`,
  `mv workspace/runs/./x /tmp`, `mv /tmp/forged workspace/runs/./y` and `mv /tmp/f workspace/runs/x/../y` are denied;
  `/tmp/test-runs`, `/tmp/my-workspace`, `old-runs`, `myruns/x`, `rm workspace/runs/./x/notes.md` and
  `cp notes.txt workspace/runs/x/` stay allowed. Clean-up guard 309/0 before; RED 322/13 with the new pins,
  and 335/3 with three trailing-`/.` pins; GREEN 338/0. The old guard suite stays 676/0.
- **Inline-code planting** (Important 2) is documented, not ruled: see the limits below and the SECURITY approvals
  and run-folder rows.

### Deferred and known limits
- **Residuals** (SECURITY rows): the user's own `CLAUDE_CONFIG_DIR` and `ARA_FIXTURES`; a long cwd; string-spliced
  paths in inline code; `rm -r \` followed by a newline and then the run path (R11); `curl -O` after a `cd` into the
  transcript folder; globs in `.claude` paths; `echo … | xargs rm -r`; git
  `--git-dir`/`--work-tree`, `stash -a`, `checkout .`/`restore .` (low impact, `workspace/` is gitignored); tar
  `--remove` abbreviations (GNU only); the bare `python3 - <<EOF` line; `Path(...).replace(...)`, perl, node and ruby
  removal.
- **Over-blocks:** `ara cost <path> | tail` (use `--session`, or no pipe); a writer naming a path inside
  `.claude/worktrees/`; a tar backup of `cost.jsonl` with `-C`; `mv` into a run folder (use `cp`); `rm` or `mv` of
  a file by a path with a `..` segment under a run (use the plain path).
- **Inline-code planting (R11 class, final review Important 2).** Inline code can plant a whole tree, `approvals/`
  included, into a run folder without naming a protected file: python `shutil.copytree`, `tarfile`/`zipfile`
  `extractall`, `shutil.unpack_archive`; perl `dircopy`; node `fs.cpSync`; `cpio -p`. The shell bulk copies (`cp -r`,
  `rsync`, `ditto`, `tar -x -C`) into a run are denied. An approval records only hashes the agent can compute, so a
  forged approval with correct hashes passes `ara gate`: approvals are not signed. No rule was added.
  - Mitigations: the audit log records every command; approvals are created only by `stage.sh` in the user's
    terminal; the sandbox (R30) lists `./workspace/runs/*/approvals` in `denyWrite`, with `failIfUnavailable` and
    `allowUnsandboxedCommands: false`, so a Bash command that writes a file under a run's `approvals/` should be
    refused by the OS (read from `.claude/settings.json`, not probed).
  - Not covered by that sandbox entry: the Write/Edit tools (the permission deny and academic-approvals-write cover
    them), a tree built outside the repo and renamed into `workspace/runs/` whole (the guard denies the plain
    spellings; spliced or script-file ones remain), and a workspace outside `./workspace`.
  - **Follow-up (not this branch):** sign approvals, for example with an HMAC keyed outside the agent's reach, so a
    forged approval fails the gate. A narrower guard rule (an interpreter plus `copytree|extractall|unpack_archive|
    cpSync|dircopy` plus a run path, and `cpio -p` plus a run path) is possible but of bounded value while R11
    splicing stays open.
- **Meter:** a sessionless transcript measured again is overcounted, and an explicit path in a different letter case
  is refused (both the safe direction). The default search without `--out` still overwrites the same day's raw file
  for the same query (pre-existing).
- Still deferred from the plan: a hand edit of a note's text in response-final.json; ara-7e and any live or paid run;
  real-run-7 follow-ups 2 and 3; editor writers in `academic-code-shell` and `academic-guard-rules-shell`.
