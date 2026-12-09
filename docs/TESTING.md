# TESTING

Purpose: how we prove the harness works, the exact commands, and what must pass before merge.

## Test layers
| Layer | What it covers | Tool | Command | Tokens / network |
|---|---|---|---|---|
| Unit | `ara/` modules: APA formatting, screening counts, quote matching, integrity checks, schemas | `python3 -m unittest` | `make test-py` | 0 / none (fixtures) |
| Behaviour | Guard rules (must-block and must-allow), stage gates, `stage.sh`, verify-feature, Stop gate | bash runners | `make test-sh` | 0 / none |
| Harness core | Template's own suite | `tests/run.sh` | `make test-core` | 0 / none |
| Golden run | A complete fixture run, intake to export, passes every gate; each mutation fails the right check | `python3 -m unittest` | `make golden` | 0 / none |
| Live smoke | One headless session per milestone: guard blocks a forbidden action; a stage completes | `claude -p` (Haiku) | `make live-check` (opt-in) | small / yes |
| Evals | Quality vs plain Claude (and ARS for the benchmark) | `claude plugin eval` + benchmark protocol | `make eval` (opt-in, cost cap) | yes / yes |

`make check` = lint + validate + test-core + test-sh + test-py; test-py runs the golden run, so it runs once.
CI runs `make check` on ubuntu and macos.

## Critical flows (from PRD acceptance criteria)
| # | Flow | Test |
|---|---|---|
| 1 | Fixture topic produces every artifact | golden run |
| 2 | Invented or hand-typed reference fails | unit (integrity) + golden mutation |
| 3 | Changed word in a quote fails | unit (evidence) + golden mutation |
| 4 | Changed number in a linked sentence fails | unit (integrity) + golden mutation |
| 5 | Agent cannot approve, edit approvals, edit library/run.json, write user drafts | behaviour (guards, both ways) |
| 6 | Review blocked while gate 1 fails; export blocked while gate 2 fails | behaviour (stage gates) |
| 7 | DOCX has disclosure and the generated reference list | unit (export; skipped without Pandoc) |
| 8 | Process record lists stages, approvals, AI-drafted sections | unit (export) |
| 9 | Run stops at the token cap | unit (cost) |
| 10 | Works on Bash 3.2 and Bash 5 | CI matrix |

## Boundary tests
- Agent ↔ guard: real hook JSON for each tool (Bash, Edit, Write, WebFetch, MCP) through `kernel/hooks/guard.sh`.
  The M7 follow-up blocks in `tests/sh/academic-guard-cleanup.sh` pin, both ways: writes into `~/.claude/projects/`
  (Write/Edit, and shell writers including quote-spliced `.cl''aude`, tar `-x`/`-C`, `unzip`, `curl -o`, `wget -O`);
  the run-folder rule's new verbs (inline python removal, a bare `workspace` or `runs` included, `tar --remove-files`,
  `git checkout`/`restore`, with `checkout -b`/`-B`/`--orphan` allowed); its path boundary (`/tmp/test-runs`,
  `/tmp/my-workspace`, `old-runs`, `myruns/x` allowed); and `mv` into a run denied, GNU long-option abbreviations
  included, with `cp` into a run allowed.
- Meter ↔ real home: `tests/py/test_cost.py` runs the production path with `ARA_FIXTURES` and `CLAUDE_CONFIG_DIR`
  removed, `HOME` pointed at one temp folder and `pwd.getpwuid` mocked to another: the home ignores `HOME`, no
  password entry is a Problem, and only `.jsonl` files directly in this project's folder are accepted (macOS
  `/var` realpaths, unusual cwd characters; a symlink out, a subfolder or a file elsewhere refused).
- Approval ledger ↔ real home: no test writes under the real home. `tests/py/test_ledger.py` mocks `pwd.getpwuid`
  for the production base (HOME and `ARA_LEDGER_DIR` ignored outside a seam, no password entry a Problem) and covers
  the ws-id through a symlink, not recorded, differs (bytes, each field, not JSON, a directory), a copied run, unsafe
  links into the workspace or `ARA_ROOT` (a dotfiles-style link elsewhere honoured), unknown names and the helper
  refusing without a seam (`tests/fixtures/ledger.py`). The gate tests refuse a forged approval with correct hashes,
  a removed entry, a planted run copy, changed bytes and a swapped read (test_gate_research, test_gate_plan,
  test_gate_draft, test_finalize, test_export, test_run, test_integrity). `tests/sh/stage-approve.sh` has the
  "stage.sh approval ledger" section (entry fields, history, the lock, L7, clock forgery, rollback, mktemp, a
  production-path run that ignores `ARA_LEDGER_DIR`) and the "stage.sh adopt" section (no terminal, y, n, nothing to
  adopt, differs, set-aside, listing forgery with newlines, bidi marks and capped fields). The guard side is pinned
  both ways in `tests/sh/stage-guard.sh` (approve, reapprove and adopt with `--yes`, wrappers, list forms, terminal
  proxies) and in the "approval ledger (L9)" block of `tests/sh/academic-guard-cleanup.sh`. `tests/steps/ara-7s.sh`
  runs them all.
- `ara` ↔ adapters: fixture responses taken from real API calls (trimmed), including 404 and type mismatches.
- Gate ↔ verify-feature ↔ Stop hook: a failing gate keeps the feature not passing and blocks "done".
- Sub-agent output ↔ schema: review JSON from fixtures validated; malformed output fails the stage.
- Review packet ↔ Read tool: `ara review packet --out` writes `inbox/packet.json` with no line over 2000 characters,
  on the golden fixture and on a paragraph of more than 8000 characters (`tests/py/test_review.py`); the reviewer and
  editor agents have exactly `tools: Read` and read the packet at the path they are given (`tests/steps/ara-5.sh`),
  and in round 2 the reviewers judge the packet's `previous` and the editor reads `response-1.md` (`tests/steps/ara-6.sh`).

## Golden path
`tests/fixtures/golden_run.py` `make_exported` builds a run on the fixture topic with `ARA_FIXTURES` set and no tokens:
intake, research and plan with their approvals, the draft, `ara cost` on `tests/fixtures/transcript.jsonl`, integrity
gate 1, round 1 decided major and response-1, the round-2 packet, round 2 decided minor, one wording-only pass (F2)
and its record (`ara revise wording` from `inbox/wording.json` writes `response-final.json`: the first round-2 comment
answered in wording, every other one not answered, with a reason), `ara integrity --final`, gate revise,
`title-page.json`, the finalize approval, `ara cost <slug> --session` (on a copy of the fixture transcript, through
`ARA_TRANSCRIPT_DIR`, which counts only while `ARA_FIXTURES` is set) and `ara export`. Each stage feature is marked
passing through `scripts/verify-feature.sh`, as a real run marks it. `tests/py/test_golden_run.py` checks every
ARCHITECTURE §8 artifact, that every gate and `ara gate finalize --exported` pass, the process record (the wording
split, the reasons and the Model use run total) and the DOCX (Pandoc only), and that each mutation fails the right
check: a word in a quote, a typed reference line, an edited process record, a changed note in response-final.json.
`urllib.request.urlopen` fails the test if it is called. `make golden` runs it alone.

## Mutation checks
For every gate and guard rule: a scripted mutation (remove the rule, break the check) must make at least one
test fail. `make mutate` runs them in a temporary copy; required before each release.

## External services
- Adapters run in fixture mode in all automated tests (`ARA_FIXTURES`); a missing fixture fails loudly so tests
  can never reach the network.
- Live calls only in `make live-check` and `make eval`, both opt-in, both report cost.
- No licensed databases in tests; example runs use open-access CC BY sources.

## Coverage expectations
Every gate check and every guard rule has at least one failing-case test and one passing-case test. No coverage
percentage target.

## CI (must pass before merge)
`make check` on ubuntu-latest and macos-latest; workflow permissions read-only; no secrets.

## Test data and environments
- `tests/fixtures/` (API responses, text PDFs with known content) and `tests/fixtures/golden_run.py` (complete run).
- Live checks use a throwaway copy of the repo and a temporary workspace; never the user's workspace.

## Decisions & rationale
- Golden run + mutations: proves the whole pipeline's gates, not just units, without spending tokens.
- Evals are opt-in and capped: quality claims need evidence, but CI must stay free and deterministic.
