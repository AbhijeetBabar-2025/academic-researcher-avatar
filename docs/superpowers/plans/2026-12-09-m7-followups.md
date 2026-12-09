# Milestone 7 follow-ups Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** close the residuals and deferred minors left by the M7 clean-up (branch `build/m7-cleanup`, HEAD 50be125):
the token meter's HOME and fabricated-transcript gaps, the run-folder rule's missing verbs and over-block, the
`ara search --out` overwrite, and four small polish items.

**Architecture:**
- **A. Token meter** (`ara/cost.py`, `ara/cli.py`). Outside `ARA_FIXTURES`, the home folder comes from the password
  database, not `HOME`. The explicit form `ara cost <slug> <transcript>...` accepts only a `.jsonl` file that resolves
  directly inside this project's transcript folder. Two tightening guard rules keep the agent from writing into
  `~/.claude/projects/`. Lines without a session id stop collapsing into one key.
- **B. Guard** (`avatars/academic/guardrails.json` only). `academic-run-dir-shell` gains inline-python removal, `tar
  --remove-files` and `git checkout`/`restore` of a whole run folder. Its existing `rm`/`mv` alternative gets a path
  boundary, and `mv <file> <run folder>/` becomes allowed. `ara search --out` refuses to replace an existing raw file.
- **C. Polish.** The wording read-refusal keeps the JSON parse position, the export closes the window after the
  manifest build, and the golden fixture uses a public wording function.
- **Files:** each stays at about 400 lines or fewer. `ara/cli.py` (574) and `docs/DATABASE.md` (791) are already over
  and grow only by the lines Tasks 1, 4 and 6 name. `avatars/academic/guardrails.json` (383) gains two rules (about
  16 lines).

**Tech Stack:** Python 3.9 stdlib, Bash 3.2, jq.

**Spec:**
- the controller's brief for these follow-ups (Groups A, B and C, as restated in this plan's Decisions);
- docs/superpowers/plans/2026-12-09-m7-cleanup.md: decisions A1–A3 and C3, and its `## Deferred` list;
- .superpowers/sdd/2026-12-09-m7-cleanup/progress.md (the `minor (deferred)` lines, rulings C1–C7) and
  final-review.md (the deferred-minor triage);
- docs/notes/m7-cleanup.md, docs/SECURITY.md (the Runaway cost row) and docs/DATABASE.md (`### cost.jsonl`).

## Global Constraints
- Python 3.9 stdlib only. Bash 3.2 and BSD tools. No `sed -i`. No new dependencies.
- Files stay at about 400 lines or fewer. `.claude/commands/paper.md` stays at 80 lines or fewer (tests/project.sh).
- Errors use `Problem(WHAT/WHY/FIX)`. Exit 1 for problems, exit 2 for usage errors.
- Never edit:
  - `kernel/`;
  - `.claude/settings.json`;
  - `scripts/stage.sh`;
  - `scripts/verify-feature.sh`;
  - any `guardrails.json` except `avatars/academic/guardrails.json`.

  If a task finds that one of these needs a change, stop and report it.
- New guard rules, and changes to a rule, are test-first: a must-block test (watch it fail), then must-allow tests,
  then the rule. For a narrowed deny, the must-allow test is the one that fails first. Both suites
  (`tests/sh/academic-guard.sh`, `tests/sh/academic-guard-cleanup.sh`) stay green.
- `make check` stays at zero tokens and no network. Tests use fixture transcripts (`tests/fixtures/transcript.jsonl`)
  and temporary folders, never the real `~/.claude`. Mock `pwd.getpwuid` to point the home folder at a temp folder.
- `make test-py` exports `ARA_FIXTURES` by default. A test of the production path must remove it
  (`os.environ.pop("ARA_FIXTURES", None)` inside a `mock.patch.dict` context), as `tests/py/test_gate_research.py`
  does.
- Human-only actions are never reachable by the agent: `stage.sh approve`/`reapprove`, `--author user`,
  `ara screen … --override`.
- Writes are atomic (`ara.util.write_atomic`). Stage files by explicit path. Never stage `docs/SESSION_NOTES.md`,
  `.superpowers/` or `workspace/`. Never push.
- Commit trailers:
  - `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`
  - `Claude-Session: https://claude.ai/code/session_01LjdzLkwUs9keNuAudUGRyo`

## Decisions (build to them)
- **F1. Home folder.** Outside `ARA_FIXTURES`, `cost.home()` is `pwd.getpwuid(os.getuid()).pw_dir`. A `KeyError`
  (no password entry) is a Problem: the meter is advisory and /paper reports it and goes on. Under `ARA_FIXTURES`
  it is `os.path.expanduser("~")`, so tests may set `HOME`. `CLAUDE_CONFIG_DIR` still wins when set: the user's shell
  may set it, and the guard denies the agent setting it (C1). `ARA_TRANSCRIPT_DIR` under `ARA_FIXTURES` is unchanged.
- **F2. Which transcripts the meter accepts.**
  - `cost.project_dirs()` lists the candidate folders of A1: `<config>/projects/<encode_project(p)>` for `p` in
    (cwd, realpath(cwd)), without duplicates. `project_dir()` keeps its behaviour: the first that exists, else the
    first.
  - Outside `ARA_FIXTURES`, `cost.accepted(path, slug)` returns `os.path.realpath(path)` only when that ends in
    `.jsonl`, is a regular file, and its parent folder equals the realpath of one of `project_dirs()`. Subfolders
    (sub-agent transcripts) are refused, as `--session` never reads them. Comparing realpaths on both sides handles
    macOS `/var` → `/private/var` and a symlinked `~/.claude`.
  - Under `ARA_FIXTURES`, `accepted` returns `path` unchanged: tests, the golden run and `test_record` pass the
    fixture by path.
  - `cmd_cost` runs every transcript of both forms through `accepted`, so a symlink planted in the folder that points
    outside it is refused too.
  - The Problem:
    - WHAT: `<path> is not one of this project's Claude Code transcripts`;
    - WHY: `ara cost measures only the .jsonl files Claude Code keeps directly in <first of project_dirs()>, so a
      file made elsewhere cannot stand in for the run's token use`;
    - FIX: `run python3 -m ara cost <slug> --session, or pass a .jsonl file from that folder`.
- **F3. Guard for the transcript folder.** Probed at 50be125:
  - Write to `~/.claude/projects/<enc>/fake.jsonl` is denied (academic-write-scope), but Write to
    `~/.claude/projects/<enc>/workspace/fake.jsonl` is allowed (the path contains `workspace/`).
  - `cp /tmp/f ~/.claude/projects/<enc>/` is denied (academic-code-shell names `.claude/`), but
    `cp /tmp/f ~/.cl''aude/projects/<enc>/` is allowed: academic-code-shell does not use `field: plain`.

  So the agent can write there, and two tightening rules are added:
  - `academic-transcripts-write` (Edit/Write/MultiEdit/NotebookEdit): `(?i)(?:^|/)\.claude/projects/`;
  - `academic-transcripts-shell` (Bash, `field: plain`): the bare-ara exemption and the writer lookahead of
    `academic-cost-shell`, copied verbatim, followed by `[\s\S]*(?<![\w.-])(?i:\.claude)(?:/|(?=[\s;&|<>)]|\z))`.
    It denies any writer in a command that names a `.claude` folder. A `cd` into it is covered because a writer must
    appear anyway.

  `python3 -m ara cost <slug> ~/.claude/projects/<enc>/<id>.jsonl` stays allowed (bare-ara exemption). The same with
  `$HOME/…` is denied: the exemption refuses `$`, so the FIX says to spell the path or use `~`.
- **F4. Sessionless lines.** In `run_total`, a line whose `sessions` is missing, not a list of strings, or empty
  counts on its own (key `("#", index)`), instead of all such lines sharing `()`. This overcounts, never undercounts.
- **F5. Long cwd.** Claude Code's rule for shortening long folder names cannot be inferred here: every local
  `~/.claude/projects` name is 72 characters or fewer, and the rule is not documented. Keep the clean refusal. The
  refusal names the folder looked for. DATABASE says that a cwd whose encoded name Claude Code shortens is not metered
  (explicit paths are refused too, by F2), and the run goes on, because the meter is advisory.
- **F6. Usage error.** The `cost` sub-parser gets
  `usage="ara cost <slug> --session | ara cost <slug> <transcript>..."`, and the both-or-neither check calls
  `c.error(...)` instead of `ap.error(...)`, so stderr shows the cost usage. Exit 2 is unchanged.
- **G1. Run-folder rule, new verbs** (tightening). In regex, not JSON-escaped:
  - `RUNW` (a word naming a whole run folder, `runs` or a workspace) =
    `(?:[^\s;&|<>]*[/=])?(?:(?i:workspace)|(?i:runs)(?:/[^/\s;&|<>]+)?)/?(?=[\s;&|<>)]|\z)`;
  - `UNDER` (a word at or under them) = `(?:[^\s;&|<>]*[/=])?(?:(?i:workspace)|(?i:runs))(?:/|(?=[\s;&|<>)]|\z))`;
  - inline python:
    `\bpython3?\b(?!\s+-[A-Za-z]*m\s*ara(?![\w.]))(?=[\s\S]*(?:\bshutil\s*\.\s*(?:rmtree|move)|\bos\s*\.\s*(?:remove|unlink|rmdir|removedirs|rename|renames|replace)|\brmtree\s*\(|\.\s*(?:unlink|rmdir|rename)\s*\())[\s\S]*(?<![\w.-])(?:(?i:workspace)/(?i:runs)(?![\w.-])|(?i:runs)/[^/\s;&|<>]+)`.
    `Path.replace` is left out: `.replace(` is also the string method, and a read such as
    `open(…).read().replace(…)` must stay allowed;
  - tar: `\b(?:bsd|g)?tar\b(?=[^;&|\n]*\s--remove-files\b)[^;&|\n]*\s` + `UNDER`;
  - git: `\bgit\b(?=(?:\s+-[Cc]\s*[^\s;&|<>]+)*\s+(?:checkout|restore)\b)[^;&|\n]*\s(?:-C\s*)?` + `RUNW`. This covers
    `git -C workspace restore runs/x`, `git -C workspace/runs/x restore .` and `git checkout HEAD -- workspace/runs/x/`.
- **G2. Run-folder rule, boundary and mv into a run** (narrowing). With `A` = the rule's existing command-position
  prefix `(?:^|[\n;&|(]|\$\(|\b(?:xargs|env|command|exec|nohup|time|sudo)\s)\s*(?:[^\s;&|<>()]*/)?`, the existing
  alternative is replaced by three:
  - removers: `A(?:rm|rmdir|unlink|trash)(?![\w./-])[^;&|\n]*\s` + `RUNW`;
  - mv with the run word as a source (another argument follows it): `Ag?mv(?![\w./-])[^;&|\n]*\s` + `RUNW` +
    `\s+[^\s;&|<>)]`;
  - mv with a target option: `Ag?mv(?![\w./-])(?=[^;&|\n]*\s(?:-[A-Za-z]*[tT](?![\w-])|--(?:no-)?target-directory\b))[^;&|\n]*\s` + `RUNW`.

  The boundary (`[/=]` before the name, in place of any prefix) allows `rm -r /tmp/test-runs`,
  `rm -r /tmp/my-workspace` and `mv notes.txt old-runs`. `mv <file> workspace/runs/<slug>/` is allowed because the
  run word is the last argument. This decision was prototyped against both suites at 50be125 (cleanup 221/0, old
  676/0, with F3's rules too). Fallback: if any must-block case in Task 3 cannot be kept denied, drop the two mv
  alternatives back to the old single one for `mv` (with the boundary only), and record that mv into a run stays
  blocked.
- **G3. `ara search --out`.** The deferred note is stale: since cab29d6, `_check_out` (ara/cli.py) refuses any
  `--out` outside `workspace/library/raw/` or `workspace/runs/<slug>/raw/`, after realpath, and `--out` with `--run`
  is a usage error. The gap left is replacing an existing raw file, which screening.csv rows, the search log and
  `method.facts` point to. `_check_out` also refuses an existing target:
  - WHAT: `--out <out> already exists`;
  - WHY: `a raw search file is the record that screening.csv and the search log point to, so --out never replaces one`;
  - FIX: `choose a new file name under workspace/library/raw/, or use --run <slug> --qid Qn, which numbers the file for you`.

  /paper never passes `--out` to search: it uses `--run <slug> --qid Qn`. `ara review packet --out` is a flag with a
  fixed path and is out of scope. The guard keeps allowing `python3 -m ara search … --out …` (CLI exemption), so this
  code check is the barrier.
- **G4. `make refdoc`: no change.** `templates/apa-reference.docx` is tracked by git, so `git status` and the
  pre-commit diff show any rewrite. `test_refdoc.test_committed_reference_doc_key_values` fails `make check` on a
  wrong template, and `ara.refdoc` is deterministic (`test_build_is_deterministic`), so a rebuild from the same Pandoc
  makes no diff. A guard rule on `make refdoc` would also block the user's documented rebuild. Task 6 records this in
  the notes and the SECURITY residuals.
- **H1. Read refusal.** `response.read(path, label="response")` puts `label` into its three Problem WHATs (`the <label>
  in <path> is not valid JSON`, and so on) and its FIX (`save only the <label> JSON object to <path>`). Existing
  callers are unchanged. `wording.record` calls `response.read(path, "wording record for %s" % NAME)` and re-raises with the same
  WHAT and WHY and its own FIX (the current wording FIX text). So the WHAT names the path once, and the WHY is the
  decoder's message with its position (`Expecting ',' delimiter: line 1 column 12 (char 11)`).
- **H2. Export window.** In `export.run`, the paper and approval re-checks move from before the manifest build to
  after it, immediately before `write_atomic(…MANIFEST…)`. They keep their order and their texts.
- **H3. Public delta.** `wording._delta` is renamed `wording.paper_delta(slug, k)`. `delta` is taken by the imported
  module. All three callers are updated: two in wording.py and one in golden_run.py.

---

### Task 1: token meter (F1, F2, F4, F5, F6)

**Files:**
- Modify: `ara/cost.py`, `ara/cli.py` (the `cost` parser, the usage check and `cmd_cost`).
- Test: `tests/py/test_cost.py`. Also `tests/py/test_record.py` `test_model_use`: its `self.cli("cost", SLUG,
  TRANSCRIPT)` runs without `ARA_FIXTURES` (ReviseCase pops it), so wrap that one call in
  `mock.patch.dict(os.environ, {"ARA_FIXTURES": <a temp fixture path>})`.

**Interfaces:**
- Produces:
  - `cost.home() -> str` (F1);
  - `cost.project_dirs() -> list[str]` (F2);
  - `cost.accepted(path: str, slug: str) -> str` (F2), a path or a Problem;
  - `cost.run_total(lines)`, with F4 keys.
- `project_dir()`, `session_transcript(slug)`, `measure`, `check(slug, transcripts)` and `read_lines` keep their
  signatures.

- [ ] **Step 1: Write the failing tests** in `tests/py/test_cost.py`. Add a helper that, inside `mock.patch.dict`,
  pops `ARA_FIXTURES` and `CLAUDE_CONFIG_DIR`, sets `HOME=<tmp>/envhome`, and patches `ara.cost.pwd.getpwuid` to
  return an object with `pw_dir=<tmp>/pwhome`.
  - `test_home_ignores_HOME`: `cost.home() == "<tmp>/pwhome"`. `project_dirs()[0]` starts with
    `<tmp>/pwhome/.claude/projects/`. With `ARA_FIXTURES` set, `home()` is `<tmp>/envhome`.
  - `test_home_without_passwd_entry`: `getpwuid` raises `KeyError`, so `home()` raises a Problem whose fix mentions
    the explicit form.
  - `test_accepted_inside_project_folder`: with `P = <tmp>/pwhome/.claude/projects/<encode_project(os.getcwd())>`
    holding `s.jsonl` (a copy of FIXTURE):
    - `accepted(P + "/s.jsonl", "my-paper") == os.path.realpath(P + "/s.jsonl")`;
    - the same file through `P + "/../" + basename(P) + "/s.jsonl"` is accepted.
  - `test_accepted_refuses`. Each of these raises a Problem whose what ends `is not one of this project's Claude Code
    transcripts`:
    - `<tmp>/fake.jsonl`;
    - `P/sub/a.jsonl`;
    - `P/notes.txt`;
    - `P/link.jsonl`, a symlink to `<tmp>/fake.jsonl`;
    - a missing `P/none.jsonl`.

    Its why contains P, and its fix contains `python3 -m ara cost my-paper --session`.
  - `test_accepted_realpath_macos`: home is `tempfile.mkdtemp()` given as returned (on macOS `/var/…`, whose
    realpath is `/private/var/…`), and the file is passed through the non-realpath spelling, so it is accepted. On
    Linux the test still runs: the two spellings are equal.
  - `test_accepted_unusual_cwd`: `os.chdir` into `<tmp>/My Papers/ara.é_x` (restored in `addCleanup`). Build P from
    `encode_project(os.getcwd())`, and `accepted(P/s.jsonl)` passes.
  - `test_accepted_under_fixtures`: with `ARA_FIXTURES` set, `accepted("/anything.jsonl", "x") == "/anything.jsonl"`.
  - `test_cli_explicit_refused`: production env, `cli.main(["cost", "my-paper", "<tmp>/fake.jsonl"])` returns 1,
    stderr has `WHAT:`, and cost.jsonl is not created.
  - `test_run_total_sessionless`:
    `run_total([{"tokens":{"total":5}}, {"sessions":[],"tokens":{"total":7}}, {"sessions":["a"],"tokens":{"total":100}}, {"sessions":["a"],"tokens":{"total":300}}]) == 312`.
    Update `test_run_total_per_session` if it asserts the old `()` grouping.
  - `test_cost_usage_names_cost`: `["cost", "my-paper"]` gives SystemExit 2, and stderr contains `ara cost <slug> --session`.
- [ ] **Step 2: Run** `python3 -m unittest tests.py.test_cost -v`. Expected: FAIL (no `cost.home`).
- [ ] **Step 3: Implement** F1, F2, F4 and F6 in `ara/cost.py` and `ara/cli.py`.
  - `import pwd`.
  - `cmd_cost`: `cost.check(args.slug, [cost.accepted(t, args.slug) for t in (<session list> or args.transcripts)])`.
  - The `session_transcript` Problem keeps its texts.
  - `measure`'s OSError fix changes from `under ~/.claude/projects/` to `from this project's Claude Code folder`.
- [ ] **Step 4: Run** `python3 -m unittest tests.py.test_cost tests.py.test_record tests.py.test_golden_run -v`, then
  `bash tests/steps/ara-7c.sh`. Expected: all OK. The golden run passes the fixture by path under `ARA_FIXTURES`.
- [ ] **Step 5: Run** `make check`. Commit `ara/cost.py ara/cli.py tests/py/test_cost.py tests/py/test_record.py`:
  `fix(cost): home from passwd; explicit transcripts only from this project's folder`.

### Task 2: guard tightenings (F3, G1)

**Files:**
- Modify: `avatars/academic/guardrails.json`:
  - the two new rules after `academic-cost-shell`;
  - the `academic-run-dir-shell` `match` (three alternatives appended with `|`), `why` and `fix`.
- Test: `tests/sh/academic-guard-cleanup.sh`, new blocks before the summary line.

**Interfaces:**
- Produces: rule ids `academic-transcripts-write` and `academic-transcripts-shell`. `RUNW` and `UNDER` (G1) are reused
  by Task 3.

- [ ] **Step 1: Write the failing tests.**
  - `echo "  academic-transcripts-write/-shell (F3)"`, with `T=/Users/a/.claude/projects/-Users-a-repo`.
    - Deny each of these:
      - Write `$T/workspace/fake.jsonl`;
      - Edit `$T/s.jsonl`;
      - `cp /tmp/f.jsonl ~/.cl''aude/projects/-Users-a-repo/`;
      - `cd ~/.cl''aude/projects/x && cp /tmp/f .`;
      - `cat /tmp/f > ~/.claude/projects/x/f.jsonl`;
      - `ARA_FIXTURES=/tmp/fx python3 -m ara cost s /tmp/fake.jsonl` (Review Focus 2).
    - Allow each of these:
      - `python3 -m ara cost x ~/.claude/projects/-a/s.jsonl`;
      - `python3 -m ara cost x /Users/a/.claude/projects/-a/s.jsonl`;
      - `python3 -m ara cost x --session`;
      - `ls ~/.claude/projects`;
      - `wc -l ~/.claude/projects/-a/s.jsonl`;
      - `jq -c .sessionId ~/.claude/projects/-a/s.jsonl`;
      - `cat .claude/commands/paper.md`.
  - `echo "  academic-run-dir-shell: python, tar, git (G1)"`.
    - Deny each of these (python with `-c "…"`, paths in single quotes inside):
      - `import shutil; shutil.rmtree('workspace/runs/x')`;
      - `import shutil; shutil.move('workspace/runs/x', '/tmp/x')`;
      - `import os; os.rename('workspace/runs/x', '/tmp/x')`;
      - `import os; os.remove('workspace/runs/x/paper.md')`;
      - `import os; os.rmdir('workspace/runs/x')`;
      - `from shutil import rmtree; rmtree('runs/x')`;
      - `import pathlib; pathlib.Path('workspace/runs/x/notes.md').unlink()`;
      - `import pathlib; pathlib.Path('workspace/runs/x').rmdir()`;
      - `tar -cf /tmp/x.tar --remove-files workspace/runs/x`;
      - `tar --remove-files -cf /tmp/x.tar workspace/runs/x`;
      - `tar -C workspace --remove-files -cf /tmp/x.tar runs/x`;
      - `git checkout workspace/runs/x`;
      - `git checkout HEAD -- workspace/runs/x/`;
      - `git restore workspace/runs`;
      - `git -C workspace restore runs/x`;
      - `git -C workspace/runs/x restore .`;
      - `git -C workspace/runs restore x`.
    - Allow each of these:
      - `python3 -c "import os; print(os.listdir('workspace/runs/x'))"`;
      - `python3 -c "print(open('workspace/runs/x/paper.md').read().replace('a','b'))"`;
      - `python3 -c "import os; os.remove('/tmp/test-runs/a')"`;
      - `tar -cf /tmp/b.tar workspace/runs/x`;
      - `git status workspace/runs/x`;
      - `git checkout -b runs-fix`;
      - `git restore --staged docs/notes/x.md`;
      - `git log -- workspace/runs`.

  Run `bash tests/sh/academic-guard-cleanup.sh` and save the FAIL lines. Expected: the Write into `workspace/`
  under the transcript folder, the two quote-spliced cases, and every python, tar and git deny FAIL. The other denies
  already hold through other rules (academic-code-shell, academic-env-override and the run-file rules). List both
  groups in the commit message.
- [ ] **Step 2: Add the two F3 rules.**
  - `academic-transcripts-write`:
    - what `Writing into Claude Code's transcript folder blocked`;
    - why `~/.claude/projects/ holds the session transcripts ara cost measures; a file written there could stand in
      for the run's real token use.`;
    - fix `Measure with: python3 -m ara cost <slug> --session.`
  - `academic-transcripts-shell`, with the same what (`Shell write to Claude Code's folder blocked`) and why. Its fix:
    `Measure with: python3 -m ara cost <slug> --session, or pass a transcript path spelled out or with ~ (not $HOME).
    Reading with cat, jq or wc is fine.`

  Build the shell rule's `match` in a script that reads `academic-cost-shell`'s `match` from the JSON, cuts out its
  exemption and writer lookahead, and appends F3's tail. Then write the file back with `jq .`. Rerun. Expected: the
  F3 block is ok.
- [ ] **Step 3: Append the G1 alternatives** to `academic-run-dir-shell`. Extend its why with: `Inline python that
  removes, moves or renames a path under a run, tar --remove-files on one, and git checkout or restore of a whole run
  folder count too.` Rerun. Expected: all ok.
- [ ] **Step 4: Run** `bash tests/sh/academic-guard.sh`, `bash scripts/avatar.sh validate academic` and
  `make check`. Expected: PASS, with no must-allow regressions.
- [ ] **Step 5: Commit** `avatars/academic/guardrails.json tests/sh/academic-guard-cleanup.sh`:
  `fix(guard): deny writes to the transcript folder; run-folder removal by python, tar and git`.

### Task 3: narrow the run-folder rule (G2)

**Files:**
- Modify: `avatars/academic/guardrails.json`: the `academic-run-dir-shell` remover/mv alternative and its `fix`.
- Test: `tests/sh/academic-guard-cleanup.sh`.

**Interfaces:**
- Consumes: `RUNW` from Task 2 (G1), copied into the rule as text.

- [ ] **Step 1: Write the tests.**
  - `echo "  academic-run-dir-shell: boundary and mv into a run (G2)"`.
    - Allow each of these (they FAIL first):
      - `rm -r /tmp/test-runs`;
      - `rm -r /tmp/my-workspace`;
      - `mv notes.txt old-runs`;
      - `mv notes.txt workspace/runs/x/`;
      - `mv notes.txt workspace/runs/x`;
      - `mv a.md b.md workspace/runs/x/`.
    - Deny each of these (pins against reopening a move-out; most pass already):
      - `mv -t /tmp workspace/runs/x`;
      - `mv --target-directory=/tmp workspace/runs/x`;
      - `mv -ft /tmp workspace/runs/x`;
      - `mv workspace/runs/x/ ..`;
      - `mv workspace/runs/x workspace/runs/y/`;
      - `gmv workspace/runs/x /tmp`;
      - `/bin/mv workspace/runs/x /tmp`;
      - `mv workspace/runs/{x,/tmp/y}`;
      - `mv workspace/runs/x{,.bak}`;
      - `mv notes.txt workspace/runs/x/ 2>&1` (a known false positive, pinned);
      - `rm -r --dir=workspace/runs/x`;
      - `$'mv workspace/runs/x \\\n /tmp'` (a line continuation after the run word).
  - Every existing case in the `academic-run-dir-shell` block (cleanup suite lines 124–134) and in the `trash` and
    `/bin/rm` lines stays as it is.

  Run the suite. Expected: exactly the six allows FAIL.
- [ ] **Step 2: Replace** the remover/mv alternative with G2's three alternatives. Set the fix to: `Ask the user to
  remove or move a run folder themselves. To move a file into a run folder, put the folder last: mv notes.txt
  workspace/runs/<slug>/.` Rerun. Expected: all ok. If a deny case cannot be kept, apply G2's fallback, turn
  the mv-into allows into denies, and say so in the commit message.
- [ ] **Step 3: Run** `bash tests/sh/academic-guard.sh` (all of its run-folder and run-file denies unchanged),
  `bash scripts/avatar.sh validate academic` and `make check`. Expected: PASS.
- [ ] **Step 4: Commit** `avatars/academic/guardrails.json tests/sh/academic-guard-cleanup.sh`:
  `fix(guard): run-folder rule matches whole path names; allow mv of a file into a run`.

### Task 4: `ara search --out` refuses to replace a raw file (G3)

**Files:**
- Modify: `ara/cli.py` `_check_out` (an existence check after the place check; about 4 lines).
- Test: `tests/py/test_screening.py`, next to `test_search_out_refuses_other_places`.

- [ ] **Step 1: Write the failing tests.**
  - `test_search_out_refuses_existing_raw`: write `runs/my-paper/raw/Q1-1.json` and `library/raw/a.json` with known
    bytes. `search_out(each)` returns code 1. Stderr contains `already exists` and `--run <slug> --qid Qn`. The
    bytes are unchanged.
  - `test_search_out_refuses_protected_run_files` (Review Focus 4): for each of `runs/my-paper/cost.jsonl`,
    `runs/my-paper/approvals/finalize.json`, `runs/my-paper/response-final.json` and `runs/my-paper/raw/../run.json`,
    the code is 1 and the file is not created or changed.
  - `test_search_out_allows_library_raw_and_run_raw` stays green (new files).
- [ ] **Step 2: Run** `python3 -m unittest tests.py.test_screening -v`. Expected: the existing-file test FAILs. The
  protected-file test passes already; it pins the boundary.
- [ ] **Step 3: Implement** G3 in `_check_out`: `os.path.lexists(real)` raises the G3 Problem.
- [ ] **Step 4: Run** `python3 -m unittest tests.py.test_screening` and `make check`. Expected: PASS.
- [ ] **Step 5: Commit** `ara/cli.py tests/py/test_screening.py`:
  `fix(search): --out never replaces an existing raw file`.

### Task 5: polish (H1, H2, H3)

**Files:**
- Modify: `ara/response.py` (`read`), `ara/wording.py` (`record`, the rename), `ara/export.py` (`run`),
  `tests/fixtures/golden_run.py` (line 62).
- Test: `tests/py/test_wording.py`, `tests/py/test_export.py`.

**Interfaces:**
- Produces: `response.read(path: str, label: str = "response") -> object` and `wording.paper_delta(slug: str, k: int)
  -> (changes, where, sha)`. Nothing else may call `wording._delta` afterwards.

- [ ] **Step 1: Write the failing tests.**
  - `test_wording.test_read_refusal_keeps_position`: after `rounds.finalized(SLUG)`, call
    `self.refused(None, raw='{"round": 2,, "entries": []}')`. The Problem has:
    - `p.what == "the wording record for response-final.json in %s is not valid JSON" % path`;
    - `p.what.count(path) == 1`;
    - `"line 1 column" in p.why`;
    - `"python3 -m ara revise wording" in p.fix`.

    Also, text after the JSON gives a what starting `the wording record for response-final.json in <path> has text
    after the JSON`.
  - `test_export.test_approval_changed_during_manifest_build`: like `test_approval_changed_during_export`, but the
    hook wraps `export.runs.file_sha`. On its first call for a path ending `paper-final.md`, it appends `" "` to
    `approvals/finalize.json` before delegating. Expected: a Problem with the C6 what, and no export.json.
  - The same for paper.md: `test_paper_changed_during_manifest_build`.
  - The existing response.read tests (test_revise) keep their texts. The default label is `response`.
- [ ] **Step 2: Run** `python3 -m unittest tests.py.test_wording tests.py.test_export -v`. Expected: the three new
  tests FAIL.
- [ ] **Step 3: Implement** H1 and H2, then H3 (the rename; golden_run.py uses `wording.paper_delta(slug, 2)[0]`).
- [ ] **Step 4: Run** `rg -n "_delta\(" ara tests` (expected: no `wording._delta`), then
  `python3 -m unittest tests.py.test_wording tests.py.test_export tests.py.test_revise tests.py.test_golden_run` and
  `make check`. Expected: PASS.
- [ ] **Step 5: Commit** `ara/response.py ara/wording.py ara/export.py tests/fixtures/golden_run.py
  tests/py/test_wording.py tests/py/test_export.py`:
  `fix: wording read refusal keeps the parse position; export re-checks after the manifest; public paper_delta`.

### Task 6: docs, checkpoint and notes (controller)

- [ ] **Step 1: Docs.**
  - **SECURITY.md**, the Runaway cost row: the home comes from the password database. Explicit transcripts must
    resolve directly inside this project's folder. The guard denies writes to `~/.claude/projects/`
    (academic-transcripts-write/-shell).

    Residuals:
    - the user's own `CLAUDE_CONFIG_DIR` and `ARA_FIXTURES` (the guard denies the agent setting either);
    - a long cwd is not metered (F5);
    - string-spliced paths in inline code (the R11 class).

    Also add one line on `academic-run-dir-shell`'s verbs, and the `make refdoc` decision (G4).
  - **DATABASE.md** `### cost.jsonl`:
    - F1, F2, F4 (`lines without sessions each count on their own`) and F5;
    - remove the HOME and "accepts any file" residual sentences.

    Then wrap every line over 120 characters: `awk 'length > 120' docs/DATABASE.md` prints nothing. Add the `--out`
    existing-file refusal where raw files are described.
  - **TESTING.md**: the new guard blocks and the meter's production-path tests (mocked passwd home).
  - **avatars/academic/INSTRUCTIONS.md** line 55: add `and never replaces an existing file`.
- [ ] **Step 2: Notes.** Append `## Follow-ups` to `docs/notes/m7-cleanup.md`:
  - what changed per group;
  - decisions F1–H3, including G2's outcome (mv into a run allowed, or the fallback) and G4;
  - verified commands and counts;
  - the stale deferred `--out` note, corrected (G3).
- [ ] **Step 3: EXECUTION_PLAN.** Do not add a feature id. Extend the 7.C checkpoint line with a follow-ups clause
  dated 2026-12-09: the meter's home and transcript checks, the transcript-folder guard, the run-folder verbs and
  boundary, `--out` overwrite, and polish. Add the `make check` and both guard suite counts.
- [ ] **Step 4:** Run `make check` and `bash tests/steps/ara-7c.sh`. Commit by path:
  `docs: M7 follow-ups checkpoint and notes`.

## Review Focus
1. **The real user's transcripts when the cwd has dots, spaces, underscores or non-ASCII characters.**
   - `--session` and the explicit form must both accept the transcript Claude Code wrote.
   - `accepted` compares realpaths of the file's parent and of each candidate folder (cwd and its realpath), so either
     spelling of the cwd works.
   - Owned by Task 1 (`test_accepted_unusual_cwd`, `test_accepted_inside_project_folder`).
2. **`ARA_FIXTURES` set against a real run.**
   - Under it, `accepted` takes any path and `home()` reads `HOME`. That is a test seam only.
   - The guard must deny the agent setting it on `ara cost`. Owned by Task 2 (the `ARA_FIXTURES=… ara cost` deny).
   - A user whose shell exports it loses the check. This is documented as a residual in Task 6.
3. **macOS `/var` versus `/private/var`, and a symlinked `~/.claude`.**
   - A real transcript passed by either spelling is accepted.
   - A symlink inside the folder that points outside it is refused.
   - Owned by Task 1 (`test_accepted_realpath_macos`, `test_accepted_refuses` link case).
4. **The CLI exemption with `--out`.** The guard allows any `python3 -m ara search … --out X`, so the code check is
   the only barrier: run files, `..` escapes and existing raw files must all be refused with nothing written. Owned by
   Task 4 (`test_search_out_refuses_protected_run_files`, `test_search_out_refuses_existing_raw`).
5. **The narrowed regex reopening a move-out of a run folder.**
   - These forms must stay denied: `-t`/`--target-directory`, multiple sources, a run folder followed by `..`, brace
     expansion, `gmv` and absolute `mv`, and a line continuation after the run word.
   - Owned by Task 3 (the deny pins).
   - A line continuation right after the command name (`rm -r \` newline `workspace/runs/x`) is allowed today and stays
     allowed: under `field: plain` it cannot be told from two commands. Task 6 lists it with the R11 class.

## Deferred
- A hand edit of a note's text in response-final.json (a known limit).
- ara-7e and any live or paid run. Real-run-7 follow-ups 2 and 3. Release work.
- `Path(...).replace(...)`, perl, node and ruby removal of a run folder, and string-spliced run paths (the R11 class).
- Editor writers in `academic-code-shell` and `academic-guard-rules-shell` (unchanged from the clean-up plan).
