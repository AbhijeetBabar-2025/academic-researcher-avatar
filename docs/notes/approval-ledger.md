# Approval ledger (Step 7.S): a record of the user's approvals outside the repository

Date: 2026-12-09 (UTC). Branch `build/approval-ledger`; plan `docs/superpowers/plans/2026-12-09-approval-ledger.md`
(commit `895f843`). Tasks 1–5 are commits `87b4135`..`330c542`, each reviewed to clean; Task 6 is this note, the docs
and the checkpoint. No real run and no tokens: everything here is fixture-tested.

**Why.** An approval records only hashes the agent can compute, so inline code that planted a whole run tree
(`shutil.copytree`, `extractall`, `fs.cpSync`, …) could plant a forged approval with correct hashes, and the gates
passed it (SECURITY, "Agent approves its own stage", the R11 planting residual). The follow-up was "sign approvals".
The ledger replaces signing: `stage.sh`, run by the user, records each approval's bytes in a folder the agent cannot
write, and the gates refuse an approval it does not record.

## What changed
- **Reader (Task 1, 3).** `ara/ledger.py` computes `<passwd home>/.local/share/ara/approvals/<ws-id>/<slug>/<name>.json`
  and checks an approval against it. `util.passwd_home()` moved out of `cost.home()`. `_approval_problem` in
  ara/gates.py calls it last, so the research, plan and draft gates, `finalize.approval_problem`, export and
  `gate_exported` all refuse an approval that is not in the ledger or differs from it. The gates hash the same bytes
  they parse (one read). `run status` prints the ledger Problem's own WHAT and FIX, and `integrity._plan_approved_at`
  ignores an unrecorded plan approval.
- **Writer (Task 2).** `stage.sh approve|reapprove` writes the entry under `<slug>/.lock` before the approval moves
  into place (L6), moves a replaced entry to `<slug>/history/`, and refuses while an earlier approval of the run has
  no ledger entry (L7). The commit-list anchor comes only from recorded approvals. Approvals are now written with
  mktemp, so their mode is 0600 (it was umask-dependent).
- **adopt (Task 4).** `stage.sh adopt <slug>` lists a run's approvals with their ledger state and asks at the
  terminal (`--yes` does not apply). Every shown field goes through `safe` (control, bidi and line-separator marks
  become `?`) and `cap` (the note and the other listed fields are cut at 200 characters); `clean()` sends every
  printed line through `safe` too. adopt records only the bytes it showed: a snapshot, compared again under the lock.
  For an approval that differs while others are pending, the advice is: set it aside
  (`mv -n` to a unique `<name>-set-aside-<stamp>-<pid>.json`), adopt the rest, then approve it.
- **Guard (Task 5).** `avatars/academic/guardrails.json` is at 401 lines (budget 410).
  - academic-approval-shell is `field: plain` and catches `stage.sh` with options or list separators before
    approve, reapprove or adopt. This includes `--yes`, which stage.sh strips from anywhere, and which used to let the
    agent approve without a terminal: a pre-existing gap, now closed.
  - academic-terminal-proxy also covers `tmux`, `screen`, `pexpect` and `ptyprocess`, with path prefixes.
  - academic-transcripts-write/-shell cover the ledger folder, including `git clone`/`init` (with `-C`/`-c`), `mkdir`,
    `mktemp`, `mkfifo` and `chmod`.
  - `ARA_LEDGER_DIR` is in academic-env-override.
- **Docs and checkpoint (Task 6).** SECURITY (the approve-own-stage, forged-earlier-approval, run-folder and runaway
  cost rows), DATABASE (`### Approval ledger`), TESTING, the academic INSTRUCTIONS, EXECUTION_PLAN row 7.S and its
  checkpoint, feature `ara-7s` and `tests/steps/ara-7s.sh`.

## Decisions
- **L1. Entry format.** JSON `{sha256, slug, name, ts, workspace}`. The reader trusts sha256, slug, name and
  workspace; `ts` is for people. An entry copied to another slug or workspace fails on its own fields.
- **L2. Key: the workspace realpath, not the repo.** `<ws-id>` = sha-256 of the workspace realpath. Reasoning:
  approvals live in the workspace, and the real run lives in a workspace outside this repo (`ARA_WORKSPACE`), so a
  repo key would not name where its approvals are; two workspaces with the same slug get separate entries; a
  symlinked spelling gets the same key; the agent cannot redirect it (the guard denies `ARA_WORKSPACE`, and a
  redirected workspace has no entries, so it fails closed). Cost: a moved or renamed workspace needs adopt. The
  controller accepted the planner's choices here (ruling L2): the guard rules folded into academic-transcripts-*,
  the entry written before the approval, and approve refusing an unrecorded earlier approval.
- **L3. Base.** Production: the password-database home, never `HOME` or `XDG_*`. Tests: `ARA_LEDGER_DIR`, else
  `<workspace realpath>/.ara-ledger`, honoured only under `ARA_TEST_MODE=1` or `ARA_FIXTURES`.
- **L4. Reader.** Missing, non-regular, unreadable, not one JSON object, or a wrong field is a Problem; in production
  a ledger that resolves into the repo or the workspace is refused; a missing password entry is a Problem.
- **L5. Problem texts.** Not recorded, differs and unsafe, each FIX naming `stage.sh adopt` or `reapprove`.
- **L6. Writer order.** Temp approval, lock, entry, archive, approval last: a crash fails closed.
- **L7. Earlier approvals must be recorded**, and `PREV`/`PREV_HEAD` come only from recorded approvals (clock forgery).
- **L8. adopt** as described above. Ruling L1: no warn-only legacy path, because the agent could forge `ts`.
- **L9. Guard**, folded into existing rule IDs. Ruling L11: the review's three guard gaps (`--yes` and list forms,
  tmux/screen/pexpect, folder makers) were fixed in Task 5 rather than deferred.
- **L10. Write protection.** The sandbox (Bash writes only in the cwd and temp folders) is the real barrier for the
  ledger; the file tools are held by academic-write-scope and L9. Read from `.claude/settings.json`, not probed.

## Probe of L10 (Task 6, step 1): left to the user
This session does not run under the project's sandbox, so a probe here would be a real write under the home folder;
none was made (`~/.local/share/ara` does not exist). The user's check, in a Claude Code session in the project:
- `touch ~/.local/share/ara-probe` in Bash must be refused by the sandbox;
- a Write of `~/.local/share/ara/x` must be denied by the guard.

## Residuals (SECURITY, "Agent approves its own stage")
- The sandbox is the only barrier for names and paths built at runtime: variables, `$(printf …)`, globs such as
  `scripts/st*.sh adopt` or `~/.lo*/share/ara`, and pathlib or `pwd` + `hashlib` joins.
- A `~/.local/share/ara` symlink to a sandbox-writable place such as /tmp is honoured by the reader. Per
  `.claude/settings.json` the sandbox does not let the agent create that link: `~/.local/share` is outside the cwd and
  temp folders, and `filesystem` lists no extra write path. It needs the user, or an escape from the sandbox.
- osascript keystrokes into the user's terminal (the GUI class).
- `stage.sh --yes=1 approve` is not matched by the guard, and is harmless: it ends in a usage error.
- adopt blesses whatever the human confirms.
- A moved workspace needs adopt again.
- A shell with `ARA_FIXTURES` set fails closed: ara reads the test ledger, which stage.sh never writes.

## Verified
- `ARA_REQUIRE_PANDOC=1 make check`: exit 0. Core 194/0, project 39/0, academic guard clean-up 386/0, academic guard
  676/0, verify 17/0, scholar 73/0, stage approve 322/0, stage-finalize 16/0, stage guard 168/0, Python Ran 912, OK (after the
  final-review fix wave).
- `bash tests/steps/ara-7s.sh`: 8 ok, 0 FAIL.
- `bash scripts/verify-feature.sh avatars/work/feature_list.json ara-7s`: ara-7s passing.
- `wc -l avatars/academic/guardrails.json`: 401. `awk 'length > 120'` on DATABASE.md prints no non-table line.
- `~/.local/share/ara` does not exist after every run: no test wrote to the real home.

## The user's one-time step
The real run's approvals were given before the ledger existed, so every gate now refuses them until they are adopted.
In your own terminal (not as `!`), from the repo:
```
ARA_WORKSPACE=<your workspace path> bash scripts/stage.sh adopt remote-work-wellbeing
ARA_WORKSPACE=<your workspace path> python3 -m ara run status remote-work-wellbeing
```
Today `<your workspace path>` is `/var/folders/5j/06sr102s58l3qdg2wy4p_51r0000gn/T/tmp.7xLLcYZNtJ` (it still existed
on 2026-12-09, checked with `ls`). That is a macOS temp folder, which the system may clear, so use the run's current
workspace path if it has moved; a moved workspace needs this adopt again anyway (L2).
Answer `y` only if you gave each listed approval yourself. The status must show no `not in the approval ledger` and
no `differs`. This also confirms the production ledger path in bash, which no test can reach without writing the real
home (Review Focus 7).

## Deferred
- Signing approvals with a key (HMAC): unnecessary while the sandbox holds.
- Ledger entries for `approvals/history/` (display only; never trusted).
- A `stage.sh` subcommand to list or prune the ledger.
