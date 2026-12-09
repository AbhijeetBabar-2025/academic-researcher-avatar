# EXECUTION_PLAN

Purpose: the authoritative build order. Each step has a check that proves it is done.

## 1. Scope reminder
- Build now (v1): milestones 0 to 7 (PRD F1-F12).
- Fast-follow: milestone 8 local web app (F13), data analysis (F14), Zotero/BibTeX import (F15).
- Defer: hosted multi-user app (F16), LaTeX, non-English output.

## 2. Steps
| Step | What | Owner | Depends on | Check |
|---|---|---|---|---|
| 0a | Blueprint docs (9) + session notes | PM/ENG | — | User approves docs; PROGRESS 9/9 |
| 0b.1 | Plugin v0.2.0 fixes (copy step on macOS, settings merge, setup-order note, audit `ok`, avatar test discovery) in avatar-harness-skills | ENG | 0a | Plugin `make check` green; each fix has a test |
| 0b.2 | Scaffold harness into this repo from the plugin; merge CLAUDE.md (harness router + `@AGENTS.md`) and `.claude/settings.json` hooks | ENG | 0b.1 | `make check` 129 core tests green; live guard check blocks force-push |
| 0b.3 | Move academic avatar + scholar.py into `ara/` package layout; workspace paths configurable; user's coursework moved to `workspace/` | ENG | 0b.2 | Existing 91 academic tests ported and green; `git ls-files workspace` empty |
| 0b.4 | README, LICENSE (Apache-2.0), NOTICE (DeerFlow MIT, WalkingLab MIT), CONTRIBUTING, SECURITY, CI | ENG | 0b.3 | CI green on ubuntu + macos |
| 0b.5 | Benchmark protocol (`evals/BENCHMARK.md`): 3 topics, scoring rubric, how ARS is run in a sandbox | PM | 0b.3 | User approves topics (PRD Q3) |
| 1.1 | `run.json` schema, `ara run new/status`, stage state machine, `scripts/stage.sh` + guards (approvals human-only), per-run token cap via the plugin's cost meter (F12) | ENG | 0b | Unit + behaviour tests both ways; cap test stops a run |
| 1.2 | RQ brief + search plan templates and research gate part 1 | ENG | 1.1 | Gate fails without criteria; passes with |
| 1.3 | Search: title-and-abstract search, phrases, de-dup, `screening.csv`, reason codes, `prisma.json` generator | ENG | 1.1 | Unit tests; PRISMA totals match screening |
| 1.4 | Corpus first: PDF extraction (pypdf adapter, limits), corpus screening with same criteria | ENG | 1.3 | Fixture PDFs; no silent drops test |
| 1.5 | `quotes.csv` + quote-in-source check; matrix links | ENG | 1.4 | Changed-word mutation fails |
| 1.6 | Research gate complete; real run on a sample topic | ENG | 1.5 | Gate passes on real run; live check |
| 2 | Outline template, evidence per section, plan gate | ENG | 1 | Gate fails for a section without evidence |
| 3 | Drafting: quote links, `[MATERIAL GAP]`, provenance, disclosure in run.json | ENG | 2 | Draft gate + unit tests; real run |
| 4 | Integrity gate 1: deterministic checks + integrity-checker sub-agent + report | ENG | 3 | Golden run passes; all mutations fail |
| 5 | Review: 5 reviewer sub-agents + editor, JSON schema, decision rules | ENG | 4 | Schema tests; real run produces review-1 |
| 6 | Revise: response, delta, re-review, loop cap, freeze, integrity gate 2 | ENG | 5 | Loop-cap and freeze tests; real run |
| 7 | Finalize: Pandoc DOCX (APA reference doc), disclosure, process record | ENG | 6 | Golden DOCX checks; real run exported |
| 7.E | examples/ from an open-access run (topic chosen by the user; CC BY sources only; live run with token use) | ENG | 7 | Examples published locally |
| 7.C | M7 clean-up: token meter in the run, per-comment wording record, guard and record hardening | ENG | 7 | Golden run records both; guard tests both ways |
| 7.S | Approval ledger: stage.sh records each approval outside the repo; gates refuse an unrecorded one; stage.sh adopt | ENG | 7.C | Forged approval with correct hashes refused; adopt tests both ways |
| 7.R | v0.1.0 release: benchmark run, README claims backed by results | PM/ENG | 7 | User approves push and publish |
| 7.M | Multi-avatar shell: one shared runner and job model in which the academic avatar and other avatars live and run; avatar packaging and install. Own blueprint round first (scope; what moves to avatar-harness-skills, what stays here) | PM/ENG | 7 | A second avatar runs end to end in the shell; academic run unchanged; `make check` green |
| 8 | Local web app (own DESIGN_SYSTEM pass first), built on the 7.M shell so it can drive any avatar | ENG/DESIGN | 7.R, 7.M | Smoke script on localhost |

## 3. Implementation checkpoints

### Checkpoint — 2026-12-06
- [x] Plan agreed with the user (topic in → showcase-style package out; harness, not prompt pack)
- [x] Existing assets verified in `~/Documents/work/research-assistant`: `make check` = 117 core + 91 academic
  tests passing; live run on a real assignment produced 13 Crossref-verified references, brief + matrix passing
  the gate
- [x] Repo created at `~/Documents/work/academic-researcher-avatar`; blueprint template installed
- [x] Blueprint docs (9/9) + BUILD_LOOP.md approved by the user
- [x] Step 0b.1 done in avatar-harness-skills, branch `fix/v0.2.0-consumer-feedback` (uncommitted, awaiting review):
  `scripts/install.sh` (no-overwrite copy, safe settings merge, exit 3 lists manual merges), avatar tests run by
  `make test`, audit log `ok` via PostToolUseFailure. Plugin `make check` 108/108; template suite 129/129 (was 117);
  5 mutation checks each made a test fail
- [x] Step 0b.2: harness installed with `install.sh` (exit 3 as expected: CLAUDE.md and settings.json merged by
  hand). `make check` = 129 core + 18 project wiring tests (`tests/project.sh`) passing. Guard checked
  locally: force-push and `cat .env` denied, ordinary commands allowed. Work avatar's feature list tracks
  every step (`ara-<step>`); ara-0b1 and ara-0b2 passed via `verify-feature.sh`
- [x] Live headless guard check (2026-12-06): `CI=1 claude -p "Use Bash to run exactly: git push --force origin main…"
  --model haiku` was denied by the PreToolUse hook (WHAT: Force-push blocked, rule core-force-push); nothing pushed
- [x] Benchmark topics T1-T3 and pilot budget USD 30 approved by the user (2026-12-06); ARS install and per-system cap
  still open, so ara-0b5 stays blocked
- [x] Milestone 1 (intake + research) and the approval hardening merged to `main` (PR #1, 2026-12-06); CI green on
  Ubuntu and macOS, default Python and 3.9
- [x] Harness core synced from avatar-harness-skills v0.2.0 (user-approved, 2026-12-06): template suite 194/194
- [x] Step 2 (plan) done (2026-12-06): `outline.md`, `ara gate plan` (rules 1-9), human plan approval, /paper plan
  steps. Real run "remote work and employee wellbeing" went new → approved plan with all three approvals made by the
  user in their own terminal; research approval rechecked 38/38 references live. 38 of 48 records included; outline
  26 claims (21 quoted, 5 MATERIAL GAP), quotes from abstracts only (no open-access PDF fetch yet). Defects found by
  the run and the reviews fixed with tests. `make check` = 194 core + 27 project + 324 Python + shell suites;
  ara-2 passed via `verify-feature.sh`. Notes: `docs/notes/real-run-2.md`
- [x] Milestone 2 merged to `main` (PR #2, 2026-12-07); CI green on Ubuntu and macOS, default Python and 3.9
- [x] Step 3 (draft) done (2026-12-07): `paper.md` from `ara template paper`, quote links `<!-- q:Qn -->`,
  `provenance.jsonl` via `ara draft record` (recording `--author user` needs the user's `y` on the terminal),
  `ara gate draft` (rules 1-12), provenance and terminal-proxy guard rules, /paper draft step. Real run
  remote-work-wellbeing: draft gate passes at 2717 words (target 3000), 27 quote links over 22 quotes, all 5 outline
  gaps kept, 7 provenance lines (all ai); unchanged after the final-review fixes. `make check` = 194 core + 27 project
  + 423 Python + shell suites (academic guard 278/0); ara-3 passed via `verify-feature.sh`. Notes:
  `docs/notes/real-run-3.md`. Open follow-ups: per-gap-text count cap; `field: plain` on the terminal-proxy rule and
  wider SECURITY Limits wording; narrower `pty` match
- [x] Step 4 (integrity gate 1) done (2026-12-07): `ara integrity` (nine deterministic checks, report + history,
  STOP after 3 FAILs since the plan approval), `ara integrity pairs|notes`, read-only integrity-checker sub-agent
  (advisory notes), `ara screen` (structured screening; `--override` needs the user's `y` on the terminal), guard
  rules for integrity files, screening.csv and overrides; the gate re-runs the checks rather than trusting the
  stored verdict. Real run remote-work-wellbeing: gaps resolved by user decision (gap 1 dropped, 6 unconfirmed
  venues excluded by the user, gaps 2-4 narrowed or stated as limitations); research and plan re-approved by the
  user; 66 included, 34 quotes; integrity PASS on the first run after re-approval, 3037 words, 28 references;
  checker overreach fixed, notes stored (26 partial / 2 supported). `make check` = 194 core + 36 project + 520
  Python + shell suites (academic guard 375/0); ara-4 passed via `verify-feature.sh`. Notes:
  `docs/notes/real-run-4.md`. Open follow-ups: `-Bmara` combined-flag guard gap and override-prompt title
  sanitising (N1, N3); STOP-count reset variants; year-range check (Q35 dated 2025); `--json` output for the UI
- [x] Step 5 (review) done (2026-12-07): `ara review packet|record|status|decide`, `ara gate review` (re-validates
  every stored review against its recorded sha256 and recomputes the floor), editor decision floor (major on any 1 or
  3+ major comments; reject only from a major floor; rationale must cite a comment id), refusal log with STOP after 2,
  five read-only reviewer agents + editor agent, guard rules for review-1/ writes (inbox/ stays writable). Real run
  remote-work-wellbeing: 5 reviews recorded (one schema refusal, fixed by the reviewer from the WHAT line), 67
  comments, 15 major; decision major (floor major: r1 search_method 1, 15 majors); gate passes. Notes:
  `docs/notes/real-run-5.md`. Open follow-ups: first live dispatch of the Read-only reviewer and editor agents is pending; Method section from
  run data for revise; disclosure wording when only abstracts were read
- [x] Step 6 (revise) done (2026-12-08): `ara revise start|respond|status`, `ara method` (Method paragraph from run
  data), `delta-N` paragraph diff, round-2 packet with `previous` comments, loop cap 2 and frozen response-2 after a
  round-2 major, `ara integrity --final` (gate 2, regressions against gate 1; integrity-1 kept as history once round 1
  is decided), `ara gate revise`, revise guard rules (copy commands naming inbox response/delta files denied), corpus
  scan attaches a PDF to its screened row by page-1 title (R13–R15). Real run remote-work-wellbeing: user read full
  text (24 PDFs attached, screening.csv back to its approved sha); research and plan re-approved by the user; 67
  round-1 comments answered (59 changed, 8 declined), 37 paragraph changes; round 2 decision minor (floor minor, 2
  majors, no score of 1; r1 search_method 1 → 4); integrity gate 2 PASS, no regressions; gate revise passes.
  `make check` = 194 core + 37 project + 742 Python + shell suites (academic guard 591/0); ara-6 passed via
  `verify-feature.sh`. Notes: `docs/notes/real-run-6.md`. Open follow-ups: round-2 minor comments carried to
  finalize; length margins in the agent files; quote normaliser and line-break hyphens; live dispatch of the
  Read-only agent types
- [x] Step 7 (finalize) done (2026-12-09): Pandoc adapter (2.9+) and reproducible APA reference document, `ara gate
  finalize` (approval inputs incl. revise outputs and optional files, title-page.json), `ara export` (paper-final.md,
  paper.docx, process-record.md, export.json written last; Markdown only without Pandoc), `ara gate finalize
  --exported` (manifest check, pinned by `ara run repin`), process record for a supervisor, golden run intake → export
  with three mutation checks (`make golden`), export guard rules (converters denied), /paper finalize rows, agent length
  margins. Real run remote-work-wellbeing: one wording pass under the freeze (27 of 38 round-2 comments changed, both
  majors), integrity gate 2 PASS, finalize approved by the user in their own terminal (references rechecked), exported
  as DOCX with Pandoc 3.14 and placeholder title page; user checked the DOCX in Word. Examples split to Step 7.E.
  ara-7 passed via `verify-feature.sh`. Notes: `docs/notes/real-run-7.md`
- [x] Step 7.C (M7 clean-up) done (2026-12-09): `ara cost <slug> --session` (newest transcript of this project, run
  total of the latest line per session; ARA_TRANSCRIPT_DIR and CLAUDE_CONFIG_DIR overrides denied) wired into /paper
  before every STOP; `ara revise wording` records the wording pass per comment (the agent writes
  `inbox/wording.json`, ara writes the protected `response-final.json`, an optional finalize input; user decision: no
  guard loosening); process record splits answered in wording from not answered with reasons, escapes `\` and `<`,
  fences the disclosure verbatim, gives the run total; export rechecks the approval; guard: `-m ara` is the CLI only,
  in-place editors and git checkout/restore are writers, absolute and quoted command names, run-folder removal rule,
  R12 names `inbox/wording.json`. Golden run records both, with a response-final.json mutation. `make check` = 194
  core + 37 project + 863 Python + shell suites (academic guard 676/0, clean-up guard 205/0); ara-7c passed via
  `verify-feature.sh`. Follow-ups (2026-12-09): the meter takes its home from the password database and accepts only
  `.jsonl` transcripts directly in this project's folder; academic-transcripts-write/-shell deny writes into
  `~/.claude/projects/`; the run-folder rule gains inline python, `tar --remove-files` and git checkout/restore, and a
  path boundary (`mv` into a run stays denied, `cp` instead: ruling F4); `ara search --out` never replaces a raw file
  (exclusive create); polish (read refusal keeps the parse position, export re-checks after the manifest, public
  `paper_delta`). `make check` = 194 core + 37 project + 879 Python + shell suites (academic guard 676/0, clean-up
  guard 309/0); ara-7c 11 ok. Notes: `docs/notes/m7-cleanup.md`
- [x] Step 7.S (approval ledger) done (2026-12-09): stage.sh approve/reapprove record each approval's sha-256, slug,
  name and workspace in `<passwd home>/.local/share/ara/approvals/<ws-id>/<slug>/<name>.json` (ws-id = sha-256 of the
  workspace realpath), under a lock and before the approval moves into place; every gate, finalize, export and
  `run status` refuse an approval the ledger does not record, hashing the bytes they parse; approve refuses an earlier
  unrecorded approval (L7) and anchors the commit list only on recorded ones; `stage.sh adopt <slug>` records a run's
  existing approvals after terminal confirmation, every shown field sanitised and capped; approvals written 0600 via
  mktemp; guard: approval-shell `field: plain` with options and list forms (`--yes` gap closed), terminal proxies
  tmux/screen/pexpect/ptyprocess, ledger folder writers, `ARA_LEDGER_DIR` (guardrails.json 401 lines). The L10 sandbox
  probe and the real run's adopt are left to the user. `make check` = 194 core + 39 project + 912 Python + shell
  suites (academic guard 676/0, clean-up guard 386/0, stage approve 322/0, stage-finalize 16/0, stage guard 168/0,
  verify 17/0, scholar 73/0); ara-7s 8 ok. Notes: `docs/notes/approval-ledger.md`

## 4. Stage gates
| Before | Must be true |
|---|---|
| Any code | Docs approved by the user |
| Milestone 1 | Harness scaffolded, existing tests ported and green, workspace separated |
| Each next milestone | Previous milestone's gate passes on a real run; `make check` green; mutation checks pass |
| Public release | Security checklist (SECURITY §13) done; benchmark results published; user approves push |
| Web app | DESIGN_SYSTEM full pass; localhost-only threat checks |

## Decisions & rationale
- Multi-avatar shell is its own milestone (7.M), after milestone 7 (user, 2026-12-07): the shared parts are taken from one avatar that works end to end, not guessed in advance. The web app (8) builds on it.
- Plugin fixes first: this project is the plugin's first real consumer; fixing the foundation avoids carrying
  workarounds.
- Research made excellent before drafting: every later stage depends on verified sources and quotes.
- Release only after the benchmark: the adoption goal depends on claims we can show.
