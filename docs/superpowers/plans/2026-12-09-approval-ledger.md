# Approval ledger Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** an approval passes a gate only when the user's own `stage.sh` recorded its exact bytes in a ledger outside
the repository, so a forged approval with correct hashes, planted by inline code, is refused.

**Architecture:**
- **Ledger.** `scripts/stage.sh approve|reapprove|adopt` writes one small JSON entry per approval to
  `<passwd home>/.local/share/ara/approvals/<ws-id>/<slug>/<name>.json`, holding the sha-256 of the approval file's
  bytes. `<ws-id>` is the sha-256 of the workspace's realpath (L2). The writer is bash and jq inside stage.sh only;
  ara has a reader and no writer.
- **Reader.** A new module `ara/ledger.py` computes the same path and checks an approval against its entry.
  `gates._approval_problem` calls it last, so every caller is covered: the research, plan and draft gates,
  `finalize.approval_problem`, export and `gate_exported`. `run.status` and `integrity._plan_approved_at` use it too.
- **Legacy.** There is no warning-only path. `stage.sh adopt <slug>` lists the run's approvals, asks on the terminal,
  and records them.
- **Guard.** The two transcript rules are widened to the ledger folder. `ARA_LEDGER_DIR` joins the env-override rule,
  and the stage.sh rule also denies `adopt`.
- **Files.**
  - `scripts/stage.sh` (421) grows by about 80 lines. It is already over 400, and the user approved editing it for
    this feature only.
  - `ara/gates.py` (871) grows by 2 lines.
  - `avatars/academic/guardrails.json` stays at 400 lines (folding, L7).

**Tech Stack:** Python 3.9 stdlib, Bash 3.2 with BSD tools, jq.

**Spec:**
- the controller's brief for the approval ledger, restated as decisions L1–L10 below;
- docs/SECURITY.md, the "Agent approves its own stage" row (the inline-code planting residual and the signing
  follow-up) and the "Agent edits the library or run.json by hand" row;
- docs/notes/m7-cleanup.md, `## Follow-ups`;
- docs/DATABASE.md, `### approvals/<name>.json`.

## Global Constraints
- Python 3.9 stdlib only. Bash 3.2 and BSD tools. No `sed -i`. No new dependencies.
- Errors use `Problem(WHAT/WHY/FIX)`, and stage.sh uses `problem`. Exit 1 for problems, exit 2 for usage errors.
- Never edit:
  - `kernel/`;
  - `.claude/settings.json`;
  - `scripts/verify-feature.sh`;
  - any `guardrails.json` except `avatars/academic/guardrails.json`.
  `scripts/stage.sh` may be edited for this feature only. If a task finds that something else on this list needs a
  change, stop and report it.
- **stage.sh is in the sandbox `denyWrite`.** Edit it with the Edit tool only, never with a Bash write (sed, heredoc,
  python). If the guard or a permission check denies the Edit, report BLOCKED and stop.
- New guard rules, and changes to a rule, are test-first: a must-block test (watch it fail), then the must-allow
  tests, then the rule. `tests/sh/academic-guard.sh`, `tests/sh/academic-guard-cleanup.sh` and
  `tests/sh/stage-guard.sh` stay green.
- Every test seam is honoured only under `ARA_TEST_MODE=1` (stage.sh), or under `ARA_TEST_MODE=1` or `ARA_FIXTURES`
  (ara). The guard denies setting any of them. **No test may write under the real home folder.** Python tests mock
  `pwd.getpwuid`, and shell tests always run stage.sh with `ARA_TEST_MODE=1`.
- `make test-py` exports `ARA_FIXTURES`. A production-path test pops it (as `tests/py/test_gate_research.py` does). If
  that test needs approvals, it sets `ARA_TEST_MODE=1`. In ara, `ARA_TEST_MODE` is read only by `ledger.seam()`.
- `make check` stays at zero tokens and no network. `make golden` keeps passing.
- Writes in ara are atomic (`ara.util.write_atomic`). stage.sh writes a temp file and then runs `mv`.
- Stage files by explicit path. Never stage `docs/SESSION_NOTES.md`, `.superpowers/` or `workspace/`. Never push.
- Commit trailers:
  - `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`
  - `Claude-Session: https://claude.ai/code/session_01LjdzLkwUs9keNuAudUGRyo`

## Decisions (build to them)
- **L1. Entry format.** The entry is a JSON file `<name>.json`:
  `{"sha256": <hex of the approval file's bytes>, "slug": <slug>, "name": <name>, "ts": <YYYY-MM-DDTHH:MM:SSZ>,
  "workspace": <workspace realpath>}`. The reader trusts `sha256`, `slug`, `name` and `workspace`, all four must match.
  It never trusts `ts`, which is for people. JSON beats a bare `.sha256` because an entry copied to another slug or
  workspace fails on its own fields, and `adopt` can show where an entry came from.
- **L2. Ledger key: the workspace realpath, not the repo.**
  - `<ws-id>` = `sha256(os.fsencode(os.path.realpath(paths.workspace()))).hexdigest()`. In bash it is the same bytes:
    `printf '%s' "$(cd "$WS" && pwd -P)" | shasum -a 256`.
  - Why:
    - approvals live in the workspace, and the real run `remote-work-wellbeing` lives in a workspace outside this repo
      (via `ARA_WORKSPACE`), so a repo key would not name where its approvals are;
    - two workspaces with the same slug get separate entries;
    - a symlinked spelling of the workspace gets the same key;
    - the agent cannot redirect it: the guard denies setting `ARA_WORKSPACE`, and a redirected workspace has no
      entries, so it is refused (fail closed).
  - Cost: if the user moves or renames the workspace (the repo, for the default `<repo>/workspace`), every approval
    there reads as not recorded. The FIX names `stage.sh adopt`.
- **L3. Ledger base.**
  - Production: `<home>/.local/share/ara/approvals`, where `<home>` = `util.passwd_home()` =
    `pwd.getpwuid(os.getuid()).pw_dir`, moved from `cost.home()`. `cost.home()` calls it and keeps its fixture branch
    and its Problem. `HOME` and `XDG_*` are never read. In bash, home comes from
    `"$SYSPY" -I -S -c 'import os, pwd; print(pwd.getpwuid(os.getuid()).pw_dir)'`.
  - Seams: in ara, `ledger.seam()` is `ARA_TEST_MODE == "1" or bool(ARA_FIXTURES)`. In stage.sh it is `TEST_MODE=1`.
    Under a seam, base = `abspath(ARA_LEDGER_DIR)` if set, else `<workspace realpath>/.ara-ledger`. That default keeps
    `make test-py`, the golden run and the shell suites out of the real home with no per-test setup.
  - stage.sh's strict gate unsets `ARA_FIXTURES`, so stage.sh and its strict gate always agree. A user whose shell
    exports `ARA_FIXTURES` gets refusals from the agent's gates. That fails closed, and it is a documented residual.
- **L4. Reader check** (`ledger.problem(slug, name)`), after `_approval_problem`'s existing checks pass:
  1. A missing or non-regular entry, unreadable or non-object JSON, or any of the four L1 fields wrong is a Problem.
  2. Production only: if `realpath(entry)` lies inside the repo root (`ARA_ROOT`, else the package's parent) or inside
     the workspace realpath, that is a Problem. This catches a symlinked `~/.local/share/ara` pointing into an
     agent-writable tree.
  3. A `KeyError` from `passwd_home()` is a Problem (fail closed).
- **L5. Problem texts.**
  - Not recorded:
    - WHAT `the <name> approval of <slug> is not in the approval ledger`;
    - WHY `stage.sh records every approval it writes, by its sha-256, in <entry path>, outside the repository where the
      assistant cannot write; an approval without that record may not be the user's`;
    - FIX `stop and ask the user to run in their own terminal: bash scripts/stage.sh adopt <slug> (an approval given
      before the ledger existed, or a moved workspace), or bash scripts/stage.sh reapprove <slug> <name>`.
  - Differs: WHAT `the <name> approval of <slug> differs from the one the user gave`, WHY `approvals/<name>.json has
    sha-256 <now> but the approval ledger (<entry path>) records <recorded>` (or names the field that differs), and
    the same FIX.
  - Unsafe: WHAT `the approval ledger of <slug> resolves inside <root>`, WHY `<entry path> resolves to <real>, a folder
    the assistant can write`, FIX `remove the link that points it there (ls -l ~/.local/share/ara), then run bash
    scripts/stage.sh adopt <slug> in your own terminal`.
- **L6. The writer (stage.sh).**
  - Order: write the approval to `$TMP`, take the lock (`mkdir "$LRUN/.lock"`, released by the EXIT trap only if this
    process took it), re-check approve's never-overwrite rule under the lock, and on reapprove move the old entry to
    `$LRUN/history/<same basename as the archived approval>`. Then write the new entry (temp file, then `mv`), archive
    the old approval as today, and run `mv "$TMP" "$OUT"`.
  - A crash at any point leaves an approval that is missing or not recorded, so it is refused (fail closed). The
    controller's "after it writes the approval" is kept in effect: the approval becomes visible last.
  - A held lock is a problem: WHAT `another stage.sh is recording an approval for <slug>`, FIX `wait for it to finish;
    if none is running, remove <lock>`.
- **L7. Earlier approvals must be recorded.**
  - approve and reapprove refuse when any other current approval of the run is not recorded or differs. The one being
    reapproved may be unrecorded, because reapprove is its FIX. The FIX is `bash scripts/stage.sh adopt <slug>`.
  - Step 2 takes `PREV`/`PREV_HEAD` only from recorded approvals, so a forged approval with a later `ts` and
    `head_sha` = HEAD can no longer empty the commit list (clock or ts forgery).
- **L8. adopt.**
  - Usage: `bash scripts/stage.sh adopt <slug>`, with `--yes` ignored (it prints that it does not apply).
  - It needs at least one `approvals/<name>.json` with one of the four names. Other files are skipped with a warning.
  - It runs no gate and no git checks, because it runs no ara code.
  - It lists each approval with name, `stage`, `ts`, `note`, `approved_by` and its ledger state (`in the ledger`,
    `not in the ledger`, `differs from the ledger`), with control characters stripped.
  - If all are recorded, it prints `nothing to adopt: every approval of <slug> is in the ledger` and exits 0 without
    asking.
  - Otherwise it always asks on the terminal (`ARA_TTY` seam): `Record the approvals marked above as yours? Answer y
    only if you gave each one in your own terminal [y/N]`. On `y`, under the lock, it records each one that is not
    recorded or differs (an entry that differs moves to `history/` first), then prints `adopted: <names> for <slug>`.
- **L9. Guard (folded, ruling F1 budget).** IDs are unchanged, so the line count is unchanged.
  - `academic-transcripts-write` match: `(?i)(?:^|/)(?:\.claude/projects/|\.local/share/ara(?:/|$))`.
  - `academic-transcripts-shell` tail: `(?<![\w.-])(?i:\.claude|\.local)(?:/|(?=[\s;&|<>)]|\z))`. It covers
    `ln -s … ~/.local/share/ara` and a `cd ~/.local/share && ln -s … ara`. Over-block: any writer that names a
    `.local` folder.
  - `what`/`why`/`fix` of both add the approval ledger: `~/.local/share/ara/ holds the approval ledger, the record of
    the user's approvals that the gates check` and `Only bash scripts/stage.sh, run by the user, writes the approval
    ledger.`
  - `academic-env-override`: add `LEDGER_DIR` to both `ARA_(?:…)` alternations, and add the variable to the what and
    why.
  - `academic-approval-shell`: `stage\.sh[\"']?\s+[\"']?(?:(?:re)?approve|adopt)\b`. Its what becomes `Running
    stage.sh approve, reapprove or adopt blocked`, and its fix adds `or bash scripts/stage.sh adopt <slug>`.
  - If the file ends above 410 lines, stop and report.
- **L10. Write protection, argued.**
  - Bash: the sandbox is `enabled`, `failIfUnavailable` and `allowUnsandboxedCommands: false`, and it writes only in
    the cwd and temp folders, so `~/.local` is out of reach. This is the real barrier: inline code that builds the
    path itself (`pwd` + `hashlib`) names no `.local`, and no guard rule sees it.
  - Write/Edit/MultiEdit/NotebookEdit: `academic-write-scope` allows only paths containing `workspace/` or
    `avatars/academic/`, and L9 denies the ledger path even when it contains `workspace/`.
  - A symlink at `~/.local/share/ara` needs a write in `~/.local/share`, which is denied by the two points above. A
    user-made link into the repo or workspace is refused by L4.2.
  - These facts are read from `.claude/settings.json`, not probed by `make check`. Task 6 probes them where it can.

---

### Task 1: `ara/ledger.py` reader, passwd home and the test helper

**Files:**
- Create: `ara/ledger.py`, `tests/fixtures/ledger.py`, `tests/py/test_ledger.py`.
- Modify: `ara/util.py` (`passwd_home`), `ara/cost.py` (`home` uses it), `tests/py/test_gate_research.py`
  (`approve()` records an entry). Also modify every production-path test or shell-suite call that plants approvals
  without a seam: add `ARA_TEST_MODE=1`. Known: the `make_run` call in `tests/sh/stage-approve.sh`, and the tests that
  pop `ARA_FIXTURES` (`rg -n 'pop\("ARA_FIXTURES"' tests/py`).

**Interfaces:**
- Produces, in `ara/ledger.py` (imports `hashlib`, `json`, `os`, plus `paths` and `util`; no `run` import, so there is
  no cycle):
  - `seam() -> bool`;
  - `workspace_real() -> str`;
  - `base() -> str`, which raises Problem (L3, L4.3);
  - `run_folder(slug) -> str`, which is `<base>/<ws-id>/<slug>`;
  - `entry_path(slug, name) -> str`;
  - `file_sha(path) -> str | None`;
  - `problem(slug, name) -> Problem | None` (L4, L5);
  - `recorded(slug, name) -> bool`, which is `problem(...) is None`.
- Produces `util.passwd_home() -> str`, which raises `KeyError`.
- Produces `tests/fixtures/ledger.record(slug: str, name: str) -> str`. It writes the L1 entry for the current
  approval file and returns its path. It raises `RuntimeError("ledger entries are written in tests only under
  ARA_FIXTURES or ARA_TEST_MODE=1")` when `not ledger.seam()`.

- [ ] **Step 1: Write the failing tests** in `tests/py/test_ledger.py`. Use a temp workspace (`ARA_WORKSPACE`) and a
  run made with `make_run` from `tests.py.test_gate_research`. Add a `production()` helper: a `mock.patch.dict`
  context that pops `ARA_FIXTURES` and `ARA_TEST_MODE`, sets `HOME=<tmp>/envhome` and `ARA_LEDGER_DIR=<tmp>/ignored`,
  and patches `ara.util.pwd.getpwuid` to return `pw_dir=<tmp>/pwhome`.
  - `test_seam_default_in_workspace`: under `ARA_FIXTURES` with no `ARA_LEDGER_DIR`,
    `base() == realpath(ws) + "/.ara-ledger"`.
  - `test_seam_ledger_dir`: under `ARA_FIXTURES` with `ARA_LEDGER_DIR=<tmp>/l`, `base() == <tmp>/l`. The same holds
    with `ARA_FIXTURES` popped and `ARA_TEST_MODE=1`. With `ARA_TEST_MODE=0` and no fixtures, it is production.
  - `test_production_base_from_passwd`: under `production()`,
    `base() == <tmp>/pwhome/.local/share/ara/approvals`, so `HOME` and `ARA_LEDGER_DIR` are ignored.
  - `test_passwd_missing`: `getpwuid` raises `KeyError`, so `problem()` returns a Problem and does not raise.
  - `test_ws_id_is_realpath_hash`: through a symlink to the workspace, `run_folder("my-paper")` is the same as through
    the real path, and its parent's basename is `sha256(os.fsencode(realpath(ws))).hexdigest()`.
  - `test_recorded_after_helper`: `record("my-paper", "research-plan")`, then `problem(...)` is None.
  - `test_not_recorded`: with no entry, the Problem's what is `the research-plan approval of my-paper is not in the
    approval ledger`, its why contains the entry path, and its fix contains both `bash scripts/stage.sh adopt my-paper`
    and `bash scripts/stage.sh reapprove my-paper research-plan`.
  - `test_differs`. Each of these gives a what ending `differs from the one the user gave`:
    - the approval rewritten with the same JSON in different bytes (`indent=2`);
    - an entry whose `slug` is `other-run`;
    - an entry whose `workspace` is `/elsewhere`;
    - an entry whose `name` is `plan`;
    - an entry that is not JSON;
    - an entry that is a directory.
  - `test_copied_run_refused`: `shutil.copytree(run_dir("my-paper"), run_dir("my-copy"))`, then
    `problem("my-copy", "research-plan")` is not None. This is the inline-code planting case.
  - `test_unsafe_symlink_production`: under `production()`, `<pwhome>/.local/share/ara` is a symlink to `<ws>/x`. An
    entry written through it gives a what starting `the approval ledger of my-paper resolves inside`. The same applies
    for a link into the repo root (`ARA_ROOT=<tmp>/repo`).
  - `test_helper_refuses_without_seam`: `record` raises `RuntimeError` under `production()`.
  - `test_cost_home_unchanged`: `cost.home()` still returns the passwd home in production and `HOME` under fixtures.
    The existing `tests.py.test_cost` stays green.
- [ ] **Step 2: Run** `python3 -m unittest tests.py.test_ledger -v`. Expected: FAIL (no module `ara.ledger`).
- [ ] **Step 3: Implement** `util.passwd_home`, `cost.home` (calling it), `ara/ledger.py` (L1–L5) and
  `tests/fixtures/ledger.py`. Make `test_gate_research.approve()` call `record(os.path.basename(d), name)` after its
  write.
- [ ] **Step 4: Run** `python3 -m unittest tests.py.test_ledger tests.py.test_cost tests.py.test_gate_research -v`,
  then `make check`. Expected: PASS. Fix each test that now raises the helper's `RuntimeError` by adding
  `ARA_TEST_MODE=1` to its env, not by loosening the helper.
- [ ] **Step 5: Commit** `ara/ledger.py ara/util.py ara/cost.py tests/fixtures/ledger.py tests/py/test_ledger.py`,
  plus each test file touched in Step 4, by path: `feat(ledger): approval ledger reader and test helper`.

### Task 2: stage.sh records approve and reapprove in the ledger (L3, L6, L7)

**Files:**
- Modify: `scripts/stage.sh` (Edit tool only). Changes:
  - the header comment, which names the ledger and the new seam `ARA_LEDGER_DIR`;
  - a ledger block after step 1 that sets `WSREAL`, `HOMEPW`, `LBASE` and `LRUN`;
  - `ledger_state <name>`, which echoes `ok|missing|differs`;
  - in step 2, PREV taken only from `ok` approvals, and the L7 refusal;
  - the write section (L6);
  - the EXIT trap, which also releases the lock.
- Test: `tests/sh/stage-approve.sh` (a new section before the summary) and `tests/sh/stage-finalize.sh`.

**Interfaces:**
- Consumes: `ledger.entry_path(slug, name)` from Task 1 for the cross-check, and `tests/fixtures/ledger.record` (via
  `make_run`).
- Produces: entries in the L1 shape at `$LRUN/<name>.json`, history at `$LRUN/history/<name>-<stamp>[-pid].json`, and
  the lock at `$LRUN/.lock`. Task 4 reuses `ledger_state` and the entry writer. Keep the writer a function:
  `ledger_write <name> <approval-file>`.

- [ ] **Step 1: Write the failing tests.** In `stage-approve.sh`, `echo "stage.sh approval ledger"`, using the
  existing outside-git run in `$WS`. Here `E` = `$(cd "$H" && ARA_TEST_MODE=1 ARA_WORKSPACE="$WS" python3 -c 'from ara
  import ledger; print(ledger.entry_path("my-paper", "research"))')`.
  - After `approve my-paper research --yes` (recheck seam `true`):
    - `$E` exists;
    - `jq -r .sha256 "$E"` equals `shasum -a 256` of the approval;
    - `.slug`, `.name` and `.workspace` are `my-paper`, `research` and `$(cd "$WS" && pwd -P)`;
    - `.ts` matches `^[0-9]{4}-..-..T..:..:..Z$`;
    - `$E` lies under `$(cd "$WS" && pwd -P)/.ara-ledger/`.
  - `ARA_LEDGER_DIR="$T/ledger"` with test mode: the entry lands under `$T/ledger/<ws-id>/my-paper/`. The python
    cross-check with the same variable names the same file.
  - reapprove:
    - the old entry is in `$LRUN/history/` with the same basename as the approval moved to `approvals/history/`;
    - the new entry matches the new approval;
    - `ls "$LRUN/history" | wc -l` is 1.
  - The ledger folder does not exist yet (a fresh `$WS2` run), and approve creates it.
  - An earlier approval not recorded (remove the research-plan entry made by `make_run`): approve research is refused
    with exit 1. The output has `research-plan` and `not in the approval ledger`, and its FIX has `stage.sh adopt
    my-paper`. No approval and no entry are written.
  - An earlier approval that differs (append a space to `research-plan.json`): refused the same way.
  - reapprove of the approval that is itself unrecorded (remove its entry): allowed, and the new entry matches.
  - A held lock (`mkdir "$LRUN/.lock"`): refused with `another stage.sh` and the lock path. No approval is written.
    After `rmdir`, approve passes.
  - Clock forgery: an earlier approval with `ts` `2099-01-01T00:00:00Z` and `head_sha` = HEAD, unrecorded, in the git
    section. approve is refused by L7 and does not print `commits to … since the last approval (… none)`.
  - In `stage-finalize.sh`: after the finalize approval, `ara gate finalize` (test mode) reads it as current. Add the
    same entry check as above.

  Run both suites. Expected: the new checks FAIL. The existing ones pass (Task 1 made `make_run` record entries).
- [ ] **Step 2: Implement** L3 (bash side), L6 and L7 in `scripts/stage.sh` with the Edit tool. For the stdin hash, add
  `shas() { shasum -a 256 | cut -d' ' -f1; }` next to `sha`, with the `sha256sum` fallback. An entry write failure is a
  problem whose FIX says nothing was approved and to run the command again.
- [ ] **Step 3: Run** `bash tests/sh/stage-approve.sh`, `bash tests/sh/stage-finalize.sh`, `bash tests/sh/stage-guard.sh`
  and `make check`. Expected: 0 failed.
- [ ] **Step 4: Commit** `scripts/stage.sh tests/sh/stage-approve.sh tests/sh/stage-finalize.sh`:
  `feat(stage): record each approval in the ledger outside the repo`.

### Task 3: the gates check the ledger

**Files:**
- Modify:
  - `ara/gates.py` (`_approval_problem`: `return ledger.problem(slug, name)` in place of the final `return None`);
  - `ara/run.py` (`status`: an approval that is not recorded prints `approval <name> given at <ts>, not in the
    approval ledger: ask the user to run: bash scripts/stage.sh adopt <slug>`);
  - `ara/integrity.py` (`_plan_approved_at` returns None unless `ledger.recorded(slug, "plan")`, so every FAIL counts:
    fail closed).
- Test:
  - `tests/py/test_gate_research.py`, `test_gate_plan.py`, `test_gate_draft.py`, `test_finalize.py`, `test_export.py`,
    `test_run.py`, `test_integrity.py`;
  - every test that rewrites an approval it expects to pass, which then calls `ledger.record` (find them by running
    the suite).

**Interfaces:**
- Consumes: `ledger.problem` and `ledger.recorded` (Task 1). Run `rg -n '"approvals"|approvals/' ara` before you start
  and list in the commit message every reader and how it is covered. Expected:
  - `gates` (covered at the root);
  - `finalize.approval_problem` and `gate_exported` (through `_approval_problem`);
  - `export` (through `finalize.approval_problem`, and its C6 sha re-check stays);
  - `run.status` and `run.approved` (display);
  - `integrity` (this task);
  - `record` (display of history; export reaches it only after every gate passed).

- [ ] **Step 1: Write the failing tests.**
  - `test_gate_research.test_forged_approval_with_correct_hashes_refused`: `approve()` writes a correct approval, then
    remove its ledger entry. `gate research` has a Problem whose what is `the research-plan approval of my-paper is
    not in the approval ledger`.
  - `test_gate_research.test_planted_run_copy_refused`: copytree the approved run to `my-copy`. `gate research
    my-copy` has the same not-in-ledger Problem for `my-copy`.
  - `test_gate_research.test_approval_bytes_changed_refused`: re-dump the approval with `indent=2`. The what ends
    `differs from the one the user gave`.
  - The same not-in-ledger case for `gate plan` (research approval), `gate draft` (plan approval),
    `finalize.approval_problem`, `export.problems` (no export.json written) and `gate_exported`.
  - `test_run.test_status_unrecorded_approval`: the status line contains `not in the approval ledger` and `stage.sh
    adopt my-paper`.
  - `test_integrity.test_plan_ts_ignored_when_unrecorded`: plan.json `ts` is after the FAIL lines. With the entry,
    `failures_in_a_row` counts only those after it. Without it, it counts all of them.
- [ ] **Step 2: Run** `python3 -m unittest tests.py.test_gate_research tests.py.test_gate_plan tests.py.test_gate_draft
  tests.py.test_finalize tests.py.test_export tests.py.test_run tests.py.test_integrity -v`. Expected: the new tests
  FAIL.
- [ ] **Step 3: Implement** the three changes. Keep `_approval_problem`'s existing checks first, so the existing
  tests' specific Problems are unchanged.
- [ ] **Step 4: Run** `make test-py`, `make golden`, `bash tests/sh/stage-approve.sh`, `bash tests/sh/stage-finalize.sh`
  and `make check`. Expected: PASS. A test that fails because it hand-writes a valid approval gets
  `tests.fixtures.ledger.record` after the write. Never skip the check.
- [ ] **Step 5: Commit** `ara/gates.py ara/run.py ara/integrity.py` and the test files, by path:
  `feat(gates): refuse an approval the ledger does not record`.

### Task 4: `stage.sh adopt <slug>` (L8)

**Files:**
- Modify: `scripts/stage.sh` (Edit tool only). Changes:
  - the usage line and header;
  - the argument parse (`adopt` takes `<slug>`);
  - an adopt branch after the step 2 listing and before step 3, which lists, confirms on `$TTY`, records under the
    lock, and exits 0.
- Test: `tests/sh/stage-approve.sh`, a new section `echo "stage.sh adopt"`.

**Interfaces:**
- Consumes: `ledger_state`, `ledger_write`, the lock and `LRUN` from Task 2, and `ledger.entry_path` for the
  cross-check.

- [ ] **Step 1: Write the failing tests** on a fresh `make_run` in `$WS2`. Remove its entries first, so the run looks
  legacy.
  - No terminal (`ARA_TTY="$T/no-tty"`): exit 1, the FIX leads with `run this command in your own terminal`, and no
    entry is written.
  - `--yes` with no terminal: still refused, the output says `--yes does not apply`, and no entry is written.
  - Answer `n`: exit 1, and no entry is written.
  - Answer `y`:
    - exit 0, and the output has `adopted: research-plan for my-paper`;
    - the listing shows `research-plan`, `2026-01-01T00:00:00Z`, `not in the ledger` and the approval's `stage`;
    - the entry matches the approval (L1 fields);
    - `ARA_TEST_MODE=1 ARA_WORKSPACE="$WS2" python3 -m ara run status my-paper` shows no `not in the approval ledger`.
  - Again: exit 0 with `nothing to adopt`, and no prompt is read (an `ARA_TTY` pointing at a missing file still
    passes).
  - An entry that differs (an approval byte appended after adopt): adopt with `y` moves the old entry to
    `$LRUN/history/`, and the new entry matches.
  - A stray `approvals/notes.json` is skipped with a warning and gets no entry.
  - A run with no approvals: exit 1, and the FIX has `stage.sh approve my-paper`.
  - Workspace keyed by realpath: run adopt with `ARA_WORKSPACE` set to a symlink to `$WS2`. The entry lands under the
    same `<ws-id>` as with `$WS2`, and its `workspace` field is `$(cd "$WS2" && pwd -P)`.
  - Bad slug `X`: exit 1. `adopt` with no slug: exit 2.
- [ ] **Step 2: Run** `bash tests/sh/stage-approve.sh`. Expected: the adopt checks FAIL (usage, exit 2).
- [ ] **Step 3: Implement** L8 with the Edit tool. For adopt, the confirmation always uses the terminal path of step
  4, so it does not reuse the `--yes` path. If the user answers anything but `y`, the WHAT is `not confirmed, so
  nothing was adopted`.
- [ ] **Step 4: Run** `bash tests/sh/stage-approve.sh`, `bash tests/sh/stage-finalize.sh` and `make check`. Expected:
  0 failed.
- [ ] **Step 5: Commit** `scripts/stage.sh tests/sh/stage-approve.sh`:
  `feat(stage): adopt records a run's existing approvals after terminal confirmation`.

### Task 5: guard (L9)

**Files:**
- Modify: `avatars/academic/guardrails.json`: `academic-transcripts-write`, `academic-transcripts-shell`,
  `academic-env-override` and `academic-approval-shell`.
- Test: `tests/sh/academic-guard-cleanup.sh` (a new block before the summary) and `tests/sh/stage-guard.sh` (the
  `academic-approval-shell` block).

- [ ] **Step 1: Write the failing tests.** Let `L=/Users/a/.local/share/ara/approvals/0abc/my-paper`.
  - In `academic-guard-cleanup.sh`, `echo "  approval ledger (L9)"`.
    - Deny each of these:
      - Write `$L/plan.json`;
      - Write `/Users/a/.local/share/ara/approvals/0abc/workspace/plan.json`;
      - Edit `$L/plan.json`;
      - `echo {} > ~/.local/share/ara/approvals/0abc/my-paper/plan.json`;
      - `cp /tmp/e.json ~/.lo''cal/share/ara/approvals/0abc/my-paper/plan.json`;
      - `ln -s /Users/a/repo/workspace ~/.local/share/ara`;
      - `cd ~/.local/share && ln -s /tmp/x ara`;
      - `python3 -c "open('/Users/a/.local/share/ara/approvals/x/y/plan.json','w').write('{}')"`;
      - `rm -r ~/.local/share/ara`;
      - `ARA_LEDGER_DIR=/tmp/l python3 -m ara gate plan my-paper`;
      - `export ARA_LEDGER_DIR=/tmp/l`.
    - Allow each of these:
      - `cat ~/.local/share/ara/approvals/0abc/my-paper/plan.json`;
      - `ls -la ~/.local/share/ara`;
      - `jq . ~/.local/share/ara/approvals/0abc/my-paper/plan.json`;
      - `python3 -m ara gate plan my-paper`;
      - `echo "$ARA_LEDGER_DIR"`;
      - every existing transcripts case, unchanged.
  - In `stage-guard.sh`:
    - deny `bash scripts/stage.sh adopt my-paper`, `bash scripts/stage.sh 'adopt' my-paper` and `bash
      "scripts/stage.sh" adopt my-paper`;
    - allow `bash scripts/stage.sh --help` (expected: the same decision as today; check before you write it, and pin
      what it is).

  Run both suites and save the FAIL lines. Expected: the ledger denies, `ARA_LEDGER_DIR` and `adopt` FAIL.
- [ ] **Step 2: Apply L9** with a script that reads each rule from the JSON and rewrites the four rules, then writes
  the file back with `jq .`. Rerun. Expected: all ok.
- [ ] **Step 3: Run** `bash tests/sh/academic-guard.sh`, `bash scripts/avatar.sh validate academic`, `wc -l
  avatars/academic/guardrails.json` (expected: 410 or fewer) and `make check`. Expected: PASS.
- [ ] **Step 4: Commit** `avatars/academic/guardrails.json tests/sh/academic-guard-cleanup.sh tests/sh/stage-guard.sh`:
  `fix(guard): deny writes to the approval ledger, ARA_LEDGER_DIR and stage.sh adopt`.

### Task 6: docs, step check, checkpoint and notes (controller)

- [ ] **Step 1: Probe L10** if this session runs under the project's sandbox: `touch ~/.local/share/ara-probe` in Bash
  is refused, and a Write of `~/.local/share/ara/x` is denied. Record the outcome. Otherwise, record that the probe is
  left to the user.
- [ ] **Step 2: Docs.**
  - **SECURITY.md**, the "Agent approves its own stage" row:
    - the ledger (L1–L4, L6–L8);
    - the planting residual becomes "refused: no ledger entry";
    - the "sign approvals" follow-up is replaced by the ledger;
    - residuals: the sandbox is the barrier for inline code that builds the path; adopt blesses whatever the human
      confirms; a moved workspace needs adopt; an `ARA_FIXTURES` shell fails closed.

    Also: the "Forged earlier approval" row (L7), the run-folder row's planting residual, and the Runaway cost row's
    transcripts rules, which now also cover the ledger.
  - **DATABASE.md**: in `### approvals/<name>.json`, add that the ledger is checked. Add a new `### Approval ledger`
    section with the path, `<ws-id>`, the entry fields, history, the lock and the seams. Run `awk 'length > 120'`;
    non-table lines must print nothing.
  - **TESTING.md**: the ledger tests (test_ledger, the stage-approve ledger and adopt sections, the guard block).
  - **avatars/academic/INSTRUCTIONS.md**: where approvals are described, add one line saying an approval missing from
    the ledger means stop and ask the user to run `stage.sh adopt <slug>`.
- [ ] **Step 3: Notes.** Write `docs/notes/approval-ledger.md`:
  - what changed;
  - decisions L1–L10, with the L2 reasoning;
  - verified commands and counts;
  - the user's one-time step: `ARA_WORKSPACE=<real workspace> bash scripts/stage.sh adopt remote-work-wellbeing`
    in their own terminal, then `python3 -m ara run status remote-work-wellbeing` with no `not in the approval
    ledger`.
- [ ] **Step 4: EXECUTION_PLAN.**
  - Add the row `| 7.S | Approval ledger: stage.sh records each approval outside the repo; gates refuse an
    unrecorded one; stage.sh adopt | ENG | 7.C | Forged approval with correct hashes refused; adopt tests both ways |`
    after 7.C.
  - Add a `- [x] Step 7.S (approval ledger) done (2026-12-09): …` checkpoint with the `make check` counts and the
    suite counts.
- [ ] **Step 5: Feature.**
  - Add `ara-7s` to `avatars/work/feature_list.json`: `depends_on` `7`, verification `bash tests/steps/ara-7s.sh &&
    make check`, state `not_started`.
  - Write `tests/steps/ara-7s.sh` in the ara-7c style. It checks:
    - `tests.py.test_ledger`, plus the gate tests by name;
    - `bash tests/sh/stage-approve.sh`;
    - `bash tests/sh/stage-guard.sh`;
    - `bash tests/sh/academic-guard-cleanup.sh`;
    - `ARA_LEDGER_DIR` is in academic-env-override's match;
    - `adopt` is in academic-approval-shell's match;
    - `stage.sh` usage names `adopt`;
    - guardrails.json has 410 lines or fewer.

  Then run `bash scripts/verify-feature.sh ara-7s`.
- [ ] **Step 6:** Run `make check`. Commit by path: `docs: approval ledger checkpoint and notes`.

## Review Focus
1. **Symlinks in the ledger path.**
   - A `~/.local/share/ara` (or any parent) that links into the repo or the workspace is refused by the reader
     (L4.2).
   - A link elsewhere, such as dotfiles, is honoured.
   - The entry file itself is resolved, not only its folder.
   - Owned by Task 1 (`test_unsafe_symlink_production`, `test_differs` directory case).
2. **A repo or workspace moved or renamed, and `ARA_WORKSPACE` pointing elsewhere.**
   - The key is the workspace realpath (L2). A moved workspace reads as unrecorded, and the FIX names adopt.
   - A workspace outside the repo (the real run) and a symlinked spelling of it get one key.
   - Owned by Task 1 (`test_ws_id_is_realpath_hash`) and Task 4 (the symlinked-workspace adopt case).
3. **A ledger folder that does not exist yet, and concurrent approve.**
   - approve creates the folder.
   - Two approvals of one run serialise on `$LRUN/.lock`. A stale lock is a refusal with a FIX, never a silent pass.
   - A crash between entry and approval fails closed (L6).
   - Owned by Task 2 (the fresh `$WS2` case and the held-lock case).
4. **The agent pre-creating `~/.local/share/ara` (a link or a forged entry).**
   - It cannot: the sandbox denies Bash writes outside the cwd, `academic-write-scope` and L9 deny the file tools, and
     L9 denies spelled shell writers.
   - Inline code that computes the path names nothing, so the sandbox is the only barrier there. Task 6 probes it or
     records it as the user's check.
   - Owned by Task 5 (the `ln -s` and `cd … && ln` denies) and Task 6 (the probe).
5. **Clock or ts forgery.**
   - The ledger trusts bytes, slug, name and workspace, never `ts`.
   - stage.sh takes the commit-list anchor only from recorded approvals and refuses unrecorded earlier ones (L7).
   - `integrity._plan_approved_at` ignores an unrecorded plan approval.
   - Owned by Task 2 (the forged 2099 `ts` case) and Task 3 (`test_plan_ts_ignored_when_unrecorded`).
6. **Seams reaching production.**
   - `ARA_LEDGER_DIR` and the in-workspace default apply only under `ARA_TEST_MODE=1` or `ARA_FIXTURES`. The guard
     denies setting all three.
   - No test writes under the real home: the helper raises without a seam.
   - Owned by Task 1 (`test_production_base_from_passwd`, `test_helper_refuses_without_seam`) and Task 5.
7. **Bash and Python agreeing on the path.**
   - `pwd -P` versus `os.path.realpath`, and `printf '%s'` versus `os.fsencode`.
   - Pinned by Task 2's cross-check, which reads Python's `entry_path` and finds stage.sh's file.
   - The production base in bash (`$HOMEPW/.local/share/ara/approvals`) is not reachable by any test without
     touching the real home. Review it by reading, and confirm it with the user's adopt of the real run.

## Deferred
- Signing approvals with a key (HMAC). The ledger makes it unnecessary while the sandbox holds.
- Ledger entries for `approvals/history/` (display only; never trusted).
- A `stage.sh` subcommand to list or prune the ledger.
