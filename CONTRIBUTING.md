# Contributing

Read AGENTS.md first (read order, ground rules, canonical decisions), then the doc that owns the area you change
(docs/PRD.md, ARCHITECTURE.md, DATABASE.md, SECURITY.md, CODE_STYLE.md, TESTING.md). Build order is in
docs/EXECUTION_PLAN.md.

## Before you open a pull request

- Run `make check` (lint, avatar validation, core, shell and Python tests). It needs bash 3.2+, jq and Python 3.9+,
  makes no network calls and costs no tokens. It must pass.
- Optional: `python3 -m venv .venv && .venv/bin/pip install --require-hashes -r requirements.txt` for PDF extraction.
  The Makefile prefers `.venv/bin/python` when it exists.
- Write the test first and watch it fail. Every guard rule needs a must-block and a must-allow test.
- Keep Bash 3.2 compatible (no `sed -i`, `readarray`, `declare -A`, `${v,,}`) and Python standard library only,
  apart from pypdf in `ara/adapters/pdf.py`.
- Keep docs in sync: a scope or schema change updates the owning doc in the same change.
- Use conventional commit messages (`feat:`, `fix:`, `docs:`, `test:`, `chore:`).

## Rules that do not bend

- References come from the verified library only; never type one by hand.
- Tests never use the network; adapters answer from fixtures via `ARA_FIXTURES`.
- Do not commit `workspace/`, user papers, source PDFs or secrets. Examples use CC BY sources only.
- No feature may disguise AI writing or evade AI detectors. The AI-use disclosure stays on.
- Approvals are human-only; do not add a path that lets the agent give one.

## Security issues

Do not file them as public issues. See SECURITY.md.

## Licence

Contributions are accepted under Apache-2.0 (see LICENSE and NOTICE).
