# CODE_STYLE

Purpose: conventions every change follows, with the exact commands that check them.

## Languages and commands
| Language | Rules | Check |
|---|---|---|
| Bash (hooks, scripts, tests) | Bash 3.2 compatible: no `readarray`, `${v,,}`, `declare -A`, `sed -i`; `set -u`; quote every expansion; portable `subst` helper for in-place edits | `make lint` (`bash -n` on every script) |
| Python (`ara/`) | 3.9+, standard library only (pypdf in `ara/adapters/pdf.py` only, imported lazily); type hints on public functions; f-strings; no global state outside `cli.py` | `make lint` (`py_compile`), `make test` |
| JSON | 2-space indent, trailing newline; validated by jq | `make lint` |
| Markdown | Templates in `templates/`; one sentence per line not required | none |

Formatter/linter for Python (ruff) is undecided (PRD Q4); until then the rules above are reviewed by hand.

## Naming
- Python modules and functions: `snake_case`; classes `PascalCase`; CLI commands lowercase words (`ara gate draft`).
- Scripts: `kebab-case.sh`; guard rule ids: `academic-<what>`; tests named for the behaviour
  (`"denies writing an approval"`).
- Run slugs: lowercase, hyphens, 3-60 chars.

## Structure
- Functions do one thing; files under ~400 lines; split by domain (see ARCHITECTURE §4).
- External calls only in `ara/adapters/`, each with a fixture mode.
- Checks that can be deterministic are code, not prompt text.

## Errors
One pattern everywhere: raise `ara.util.Problem(what, why, fix)`; the CLI prints WHAT / WHY / FIX and exits 1.
Never swallow an exception; never return partial results as success.

## Comments
Explain why, not what. Every guard rule has a `why`; every gate check names the failure it prevents.

## Git
- Branches: `feat/<topic>`, `fix/<topic>`, `docs/<topic>`; `main` is protected by CI.
- Conventional commits (`feat:`, `fix:`, `docs:`, `test:`, `chore:`), messages explain why.
- Small PRs; docs updated in the same change as scope or schema changes; PR checklist = AGENTS.md §7.
- The repo uses SHA-256 object IDs if created like the plugin; CI checks out with plain git in that case.

## Dependency policy
- Runtime: stdlib + pypdf (pinned exact version with hash in `requirements.txt`) + optional Pandoc.
- A new runtime dependency needs an issue explaining why stdlib cannot do it, and the maintainer's approval.
- Dev tools: bash, jq, python3, make, Node 18+ (session-notes hook only).

## Decisions & rationale
- Stdlib-first Python: users install nothing for most of the pipeline; fewer supply-chain risks.
- WHAT/WHY/FIX errors: same format as the harness guard, so agents and humans recover the same way.
