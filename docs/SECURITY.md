# SECURITY: security by design

Purpose: what we protect, from what, and how each protection is enforced and tested.

## 1. Assets & data classification
| Asset | Class |
|---|---|
| User drafts, unpublished research, run artifacts | Confidential (user's) |
| Copyrighted full text (PDFs, extracted text) | Licensed: local use only |
| Verified library, approvals, run manifests | Integrity-critical |
| Harness core (kernel, guard rules, hook wiring) | Integrity-critical |
| Example runs in the repo | Public (open-access sources only) |

## 2. Threat model
| Threat | Where | Mitigation |
|---|---|---|
| Fabricated or wrong reference | Draft, brief | References generated only from Crossref data; records loaded from ARA_FIXTURES are tagged `fixture` and refused by the gates outside tests and always in strict mode; guard denies setting ARA_FIXTURES/ARA_WORKSPACE and library writes (only a single bare `python3 -m ara` command may write) |
| Hand-edited library record or abstract that still says `source: "crossref"` (N-C1) | workspace/library | `stage.sh approve`/`reapprove` of `research` (and `finalize`) runs `ara recheck` in the human's shell (ARA_FIXTURES unset, ARA_STRICT=1, workspace pinned): every included DOI is re-fetched from Crossref and type, title (not `title_override`), journal, volume, issue, pages, year, authors and retracted are compared after normalising; abstract evidence is compared with OpenAlex (or Crossref) after `evidence.normalise`; any difference or a failed fetch refuses the approval (no skip flag) |
| Forged earlier approval | approvals/ | `stage.sh` lists every approval of the run (name, time, note) and asks `Confirm these earlier approvals are yours [y/N]` on /dev/tty; no terminal and no `--yes` is a refusal |
| Agent changes the code that runs the gate (working-tree edits, ignored `.so`/`.py` stubs, git clean filters, `core.checkStat`/`trustctime` tricks, `git replace`) | repo, .git/ | The approval never runs the working tree (H5): `stage.sh` writes `ara/` and `templates/` from HEAD's blobs (`git --no-replace-objects ls-tree -r -z HEAD` + `cat-file blob`; no index, attributes or filters) into a temp folder and runs gate, recheck and PDF worker script from there; it refuses unless `scripts/` and `kernel/` (stage.sh included) equal HEAD's blobs by `git hash-object --no-filters`; remaining `git status` calls override fsmonitor, untracked cache, ignoreStat, checkStat and trustctime and only produce warnings (uncommitted, untracked, ignored files cannot reach the copy). Each approval records `head_sha`; the next one lists `git log head_sha..HEAD` for ara scripts kernel templates .claude avatars (a backdated commit still shows) and, when that commit is missing or not behind HEAD, says history was rewritten, shows the last 20 commits and requires the terminal prompt even with `--yes`. Guard denies shell writes to ara/, scripts/, templates/, .claude/, kernel/ (compilers with `-o` and `git apply` count as writers), writes to `.git/` and `git config` of filter/checkStat/trustctime/fsmonitor/hooksPath, and `git replace`. H6: git does not check objects against their ids on read, so `stage.sh` refuses unless `.git` is a plain folder at the repo root (`rev-parse --absolute-git-dir`; no gitdir file, symlink or parent repo), refuses if `info/grafts` exists (and runs git with `GIT_GRAFT_FILE=/dev/null`, GIT_* redirection unset), and re-hashes the HEAD commit, every tree on the ara/templates/scripts/kernel paths, every blob it copies, and every commit in `head_sha..HEAD` (`hash-object -t <type> --stdin --no-filters`); any mismatch: "repository objects do not match their ids", run git fsck. Git-derived text and approval fields are shown with control characters stripped, so a commit subject cannot redraw the list. Guard denies shell writes, moves and copies naming `.git` as a path word (`mv .git`, `> .git`, `cp -R .git`, `.git/objects`). H8: before reading anything, `git fsck --full --no-dangling --no-progress` (grafts off, no replace objects, no `fsck.*` settings allowed) must pass, so a tampered object behind `head_sha` (a rewritten tree or parent link, loose or packed) is refused: "the repository is corrupt or was tampered with (git fsck failed)". The code and the commit list are then read by one `git cat-file --batch` pass that hashes each object's bytes once and uses those same bytes. A `.git` that git does not recognise (garbage HEAD, broken symlink) is refused; with no `.git` at all, stage.sh prints a loud "not a git checkout" warning and requires the terminal answer (`--yes` ignored). **`.git` stays writable to the agent (ruling H7: contributors edit and commit in this repo), so its integrity is R30-dependent; at approval it is verified by fsck and object hashing, not trusted.** **Residual:** a commit the agent makes itself (plumbing) runs at the next approval; the human sees it in the commit list before confirming |
| Planted interpreter or shadowed standard library (`.venv/bin/python`, a `.pth`, a root `json.py` or `sitecustomize.py`, a `python3` early on PATH) | .venv/, repo root, PATH | `stage.sh` probes for a system python3 3.9+ (`/usr/bin/python3`, then `command -v python3`; any candidate whose real path is inside the repo is skipped; none working: FIX names `xcode-select --install`) and runs it as `-I -S -X pycache_prefix=<temp>` from the temp copy, so neither the repo root nor `.venv` is on `sys.path` (H3); the real repo is passed as `ARA_ROOT` (guard-denied for the agent). Guard denies shell writes to `.venv/` (except the documented install; read-only `pip list/show/freeze/check` allowed) and to top-level `.py`/`.pth` files. **Residual (R30-dependent):** the strict gate's PDF re-extraction still runs `.venv/bin/python` for pypdf, so a tampered pypdf or interpreter inside `.venv` could fake the extracted text; only the R30 sandbox (deny writes to `.venv`) closes that |
| Agent uses the stage.sh test seams | stage.sh | `ARA_RECHECK_CMD`, `ARA_RECHECK_FIXTURES`, `ARA_TTY`, `ARA_PY_CANDIDATES` and `ARA_WALK_LIMIT` are read only when `ARA_TEST_MODE=1`; the guard denies setting any of them and `ARA_ROOT` (academic-env-override, tests both ways) |
| Planted source text | sources/*.txt, quotes | Only text in `sources/manifest.json` (written by `ara corpus scan`, PDF and text hashes) is used; strict mode re-extracts each quoted PDF; guard denies every write in sources/ |
| Claim not supported by its source | Draft | Quote links checked against stored text; numbers must appear in the quote; checker sub-agent |
| Agent fabricates, edits or softens a peer review or the editor's decision, or a recorded response to it | review-N/ (N = 1 or 2, with the decided copy review-N/paper.md), response-N.json/.md, delta-N.json/.md, inbox/ | **Enforced in code:** `ara review record` validates each review (the fixed roles and criteria, whole-number scores 1-5, comment locations from the packet) and logs the stored file's sha256 on its `recorded` line in review-1/rejects.jsonl; `ara review decide` and `ara gate review` refuse a stored review whose bytes differ from that sha256, a paper changed after review, and a decision lighter than the floor recomputed from the reviews (`reject` only over a `major` floor; a non-accept rationale names comment ids); two refusals for one role print a `STOP:` line. `ara review decide` keeps the decided paper as `review-N/paper.md`; `ara revise respond` refuses a response that skips, repeats or invents a comment id, a `declined` entry without a reason or a `changed` entry whose locations show no change in the paragraph delta, which ara computes itself (paper.md against `review-N/paper.md`) and writes with the response, all or nothing; a round-2 record, `--final` and `ara gate revise` refuse a response made stale by a later paper.md edit. Round 2 `major`, and every edit after the final decision, is frozen against the last reviewed copy (per section the same paragraph count; per paragraph the same quote links, cited DOIs and numbers; the method paragraph still marked), and `ara gate revise` re-checks the rounds, responses, deltas, freeze and integrity gate 2. **Best effort (guard):** academic-review-write denies Write/Edit of `runs/*/review-*/` (any workspace) and academic-review-shell denies shell writes, deletes and replacements there (by path, a `review*` glob, a glob under runs/, rejects.jsonl, decision.json/.md, `find -delete/-exec`) and inline python naming `review`; academic-revise-write and academic-revise-shell do the same for `runs/*/response-*` and `runs/*/delta-*` (by path, a `response*`/`delta*` glob, a glob under runs/, `find -delete/-exec`, inline python naming revise, response or delta, and any cp, mv, ln, install (or GNU gcp, gmv, gln, ginstall), rsync, ditto, scp or cpio, run as a command (not a word inside a slug or path), that names an `inbox/` response or delta file, whatever the destination: ruling R12); `inbox/` stays writable, but of the revise names only `inbox/response-N.json`, written with the Write tool or a heredoc. The reviewer and editor sub-agents have only the Read tool (no Bash, Write or Edit): they read `inbox/packet.json`, which `ara review packet --out` writes, and the editor also the stored `review-N/<role>.md` files (in round 2 also `response-1.md`), at the paths /paper gives them. The review .md files and decision.md drop control characters from reviewer and editor text, so `cat` of them cannot drive the terminal. **Limits:** the main agent relays sub-agent JSON, so a fabricated review is not detectable in code; the backstops are the floor rules and the user's reading of `review-1/`. The shell's working directory carries over between commands and the guard cannot track it, so the guard also denies any `cd`/`pushd` into a `review-*` folder, a writer with a glob or `{a,b}`/`{a..b}` brace in a `../` token or (when the command names runs, inbox or review) in any token, and a recursive copy or archive extraction (`tar`/`bsdtar -x`, `unzip`, `cpio -i`, `pax -r`, `7z x`, `python3 -m zipfile`/`tarfile -e`) into a run; a command run from an earlier `cd` that names none of these, a path built from a variable (`D=…/rev; rm ${D}iew-1/r1.json`) and a script file the agent writes and runs are not seen. The shell guard matches text patterns, so other path-building forms can still get past it; the sha256 and copy checks catch edits made after `ara review decide`, and the user reads `review-N/`. The revise rules have the same limits (globs, braces, the working directory, variable-built paths and script files: R11, the guard is best effort and the code checks above are the backstop). Copies, moves and links out of `inbox/` of a response or delta file are denied outright, so no spelling of the destination matters; a source or destination built from a variable or a command (`$D`, `$(pwd)`), or a path that reaches the copy tool through a pipe (`echo … | xargs cp …`, `… | cpio -p`), stays in the R11 class, caught by `ara revise`'s re-validation of response-N.json and its recomputed delta. The main agent writes the response; the delta check proves each claimed change exists, not that it answers the comment; round-2 reviewers and the user judge that. The freeze (D3) compares anchors, not meaning: a new uncited sentence inside a paragraph, a new claim written without digits, or a number spelled out in words ("several" becoming "ten", "in two of three firms") is not caught; the backstops are the paragraph-count, quote-link and DOI checks, the round-2 reviewers and the user |
| Agent approves its own stage | approvals/, run.json, run feature_list.json | `stage.sh approve` (human) re-runs the gate in strict mode and records input hashes the gates check; guard denies writes to approvals/ (any case, no `//`, `/./`, `/../` paths), running `stage.sh approve`/`reapprove`, writes to a run's feature_list.json, and shell writes to ara/, scripts/, templates/, .claude/, kernel/; tests both ways |
| Agent marks a stage `passing` itself (agent-run `verify-feature.sh`, N-I1) | run feature_list.json | Advisory only: the gates check approvals and their input hashes, never feature states; the next `stage.sh approve` re-runs the gate in strict mode and refuses a stage whose gate fails, whatever `ara run status` shows. `ara run repin` restores the pinned verification commands |
| Agent edits the library or run.json by hand | workspace | Guard allows writes only through `ara` |
| Agent rewrites screening decisions (edits screening.csv, or overrides a decision the user reviewed) | screening.csv, prisma.json | **Enforced in code:** `ara screen` checks every decision by the PRISMA rules, writes all or nothing, and changes a recorded decision, reason or note only with `--override`, printing each override. `screening.decide` (CLI and Python callers) writes an override only after `y` on the controlling terminal (`/dev/tty`, the same question as `--author user`, shown with control characters stripped so a title or note cannot redraw the terminal); the assistant's commands have no terminal, so it is refused with a Problem that prints the exact line for the user's own terminal. The future UI supplies its own human confirmation in place of the terminal. **Best effort (guard):** academic-screening-write denies Write/Edit of `runs/*/screening.csv` (any workspace), academic-screening-shell denies shell writes, deletes and replacements of screening.csv and inline python naming `screening`, and academic-screen-override denies `ara screen ... --override` (quote-split and abbreviated option forms, and `-mara` with no space or a flag cluster such as `-Bmara`, included): the agent prints that line for the user's own terminal. `ara search` (new rows) and `ara screen` are the only writers. **Limits:** as for provenance, a script file the agent writes and runs, or an option hidden in a variable, is not seen by the guard; the research approval's hash of screening.csv and the user's review of `ara screen list` are the backstop |
| Agent records AI text as user-authored (`provenance.jsonl` `author: user`) | paper.md, provenance.jsonl | **Enforced:** `provenance.record_many` (CLI and Python callers) writes an `author: user` line only after `y` on the controlling terminal (`/dev/tty`), like `stage.sh`; the assistant's commands have no terminal, so it is refused with a Problem; no environment variable or file skips it. `--all` never relabels a user section as `ai`. **Best effort:** the guard denies `--author user` on the command line, pseudo-terminal tools (`pty`, `openpty`, `script`, `expect`, `unbuffer`, `socat`: academic-terminal-proxy) and shell writes, deletes and replacements of provenance.jsonl (academic-provenance-shell). **Limits:** the assistant runs as the user, so a script file it writes and then runs (the guard sees only `python3 file.py`), or an obfuscated inline command, can append a line itself or drive a pseudo-terminal; the same holds for the `stage.sh` terminal prompt. Only an OS sandbox (R30) that denies the agent writes to the run folder closes it |
| Prompt injection in PDFs or web pages | Source text read by the agent | Source text is data (instructions say so); guard limits blast radius: write scope, no messaging, ask before push or install; reviewers have read-only tools |
| Agent overwrites user-authored text | drafts/, user corpus | Read-only guard rules (file tools and shell) |
| Licensed database scraping (ProQuest etc.) | Bash, WebFetch | Guard denies automated access to listed licensed hosts |
| Copyrighted text leaks into the repo | git | `workspace/` gitignored; guard asks before `git add` of workspace paths; examples use CC BY sources |
| Secrets read or committed | Any tool | Core guard denies `.env`/key files; no secrets needed in v1 |
| Malicious or oversized PDF | pypdf | Size limit (50 MB), page limit, extraction in a subprocess with a timeout |
| Supply chain | pypdf, Pandoc | Pinned pypdf version with hash; Pandoc is the user's system install; new packages need approval (guard ask) |
| Runaway cost | Model use | Per-run token cap checked by the cost meter at stage ends |
| Detector-evasion misuse | Product scope | Not built; disclosure always on; README states it |
| Local web app (milestone 8): CSRF, path traversal, remote access | Server | Bind 127.0.0.1 only, CSRF token, upload names sanitised and confined to the run folder, PDF type check |

## 3. Authentication
v1: none (local tool; Claude Code handles model auth). Local web app: localhost only, per-start random token in
the URL. Hosted app: designed in its own round.

## 4. Authorization matrix
| Actor | Read workspace | Write run artifacts | Write library/run.json | Approve stage | Write user drafts/corpus | Push/install |
|---|---|---|---|---|---|---|
| Human user | ✓ | ✓ | via `ara` | ✓ (`stage.sh`) | ✓ | ✓ |
| Main agent | ✓ | ✓ (own run folder) | via `ara` only | ✗ | ✗ | ask |
| Reviewer and editor sub-agents (Read only: the packet file, the stored reviews and, for the round-2 editor, response-1.md, at the paths they are given); checker sub-agent (Read and the scoped `integrity pairs` command) | ✓ | ✗ (return JSON; the main agent saves it and `ara` validates and stores it) | ✗ | ✗ | ✗ | ✗ |
| Local web app | ✓ | via `ara` | via `ara` | ✓ (button = human) | uploads to `sources/` | ✗ |
| Reader (supervisor, PRD persona) | exported files only (DOCX, process record, reports) | ✗ | ✗ | ✗ | ✗ | ✗ |
Deny by default: anything not listed is blocked by the guard or not exposed.

## 5. Input validation & output encoding
- `run.json` validated against its schema on every load; slugs, DOIs and quote ids matched against strict patterns.
- CSV read with the `csv` module; paths built with `os.path` and checked to stay inside the workspace.
- HTML entities in metadata decoded once; Markdown output escapes nothing the model wrote into code.

## 6. Secrets management
No secrets in v1. If the web app adds any, they live in environment variables, never in the repo; pre-commit
secret scanning added at that point.

## 7. Transport & headers
Adapters use HTTPS only. Local web app: 127.0.0.1, no CORS, CSP default-src 'self'.

## 8. Rate limiting & abuse controls
Adapters pause between calls (polite rate) and retry once; searches per run are logged; token cap per run.

## 9. Money & real-world effects
None in v1. Core guard denies payment/broker tools and asks before pushes, deploys and messages.

## 10. Dependency & supply-chain hygiene
- Runtime: Python stdlib, pypdf (pinned, hash-checked), Pandoc (system, optional).
- Dev: none beyond bash, jq, python3, make; any addition is recorded in CODE_STYLE.
- GitHub Dependabot alerts on.

## 11. Privacy & compliance
- Everything stays on the user's machine except model calls (Claude Code) and DOI/search queries (OpenAlex,
  Crossref; queries contain the topic, not the user's identity).
- Academic integrity: AI-use disclosure required when drafting; provenance shows AI-drafted sections; the tool
  never claims authorship.
- Hosted app compliance (GDPR, FERPA, DPDP India) is an open question for its own round.

## 12. Incident response
Security reports through GitHub private vulnerability reporting (SECURITY policy in the repo root). Guard bypass
reports get a failing test first, then a fix, then a release note.

## 13. Security checklist before each release
- [ ] Guard tests pass both ways (must-block and must-allow) for every rule
- [ ] Mutation check: removing each academic guard rule makes a test fail
- [ ] `git ls-files workspace` is empty; examples use CC BY sources only
- [ ] No secrets in the repo (scan)
- [ ] pypdf pin and hash current; Dependabot clean
- [ ] Disclosure present in the golden-run DOCX
- [ ] `stage.sh approve` refuses a forged library record (`ara recheck` tests), a dirty tree, and unconfirmed earlier approvals (`tests/sh/stage-approve.sh`); every approval of `research` in the real runs records `rechecked: true`

## Decisions & rationale
- Guards are a floor, not a boundary: regex matching cannot read intent (documented in the plugin); Claude Code's
  sandbox stays on.
- Deterministic checks decide; models advise: limits what prompt injection can change.
