# academic-researcher-avatar (ARA)

An open-source Claude Code harness for AI-assisted academic writing. You give it a topic and an angle; it aims to
return a reviewed APA 7 paper draft package: the draft, integrity reports, simulated peer reviews, a response to
reviewers, and a process record.

Gates are hooks and scripts the model cannot skip, not instructions it can ignore. References come only from
Crossref-verified metadata, and every claim is meant to link to a quote checked against stored source text.

ARA is built on the avatar-harness-skills template.

## Goals

- Block the failure classes that matter most (fabricated references, wrong metadata, claims a source does not make)
  before a draft can move forward.
- Make the process readable by a supervisor: what the AI drafted, which sources, which gates passed, who approved
  each stage.
- Quality floor per release: no unverified reference in any output that passed the integrity gate.

Benchmark results do not exist yet. A comparison on three topics is planned; until it is published, this README
makes no claim about how ARA compares with other tools.

## Status

ARA is early. This table says what works today and what is planned. The build order is in
[docs/EXECUTION_PLAN.md](docs/EXECUTION_PLAN.md).

| Area | Status |
|---|---|
| Harness template: hooks, guards, `make check` | Works today |
| `ara` CLI: `search`, `add`, `apa`, `cite`, `title`, `verify` (OpenAlex, Crossref, APA 7 references from the verified library) | Works today |
| Academic avatar: instructions, guardrails, verification | Works today |
| Run manifest, stage state machine, human approvals (milestone 1) | Planned |
| Research stage: screening, PRISMA counts, quote checks (milestone 1) | Planned |
| Outline and evidence per section (milestone 2) | Planned |
| Drafting with quote links (milestone 3) | Planned |
| Integrity gates (milestone 4) | Planned |
| Simulated peer review and revision (milestones 5 and 6) | Planned |
| DOCX export, disclosure and process record (milestone 7) | Planned |
| Published benchmark | Planned |
| Local web app | Planned |

## Drafting and disclosure

Drafting is on by default and is AI-drafted text. Every drafted passage is recorded as such, gaps are tagged
instead of invented, and an AI-use disclosure is always on. Check what you submit against your institution's
rules on AI assistance.

## What ARA will never do

- Make text look human-written or evade AI detectors.
- Automate ProQuest or other licensed databases.
- Claim authorship for the AI.
- Publish your papers or sources. Your data stays in a local, gitignored `workspace/` folder.

## Requirements

bash 3.2+, jq, make, Python 3.9+. PDF extraction additionally needs pypdf, pinned in `requirements.txt`:

    python3 -m venv .venv && .venv/bin/pip install --require-hashes -r requirements.txt

## Try it

    make check                           # lint, validation and tests; no network, no tokens
    python3 -m ara --help

## Documentation

[AGENTS.md](AGENTS.md) has the read order. The specs are in [docs/](docs/): PRD, ARCHITECTURE, DATABASE, SECURITY,
CODE_STYLE, TESTING and EXECUTION_PLAN.

## Contributing and security

See [CONTRIBUTING.md](CONTRIBUTING.md). Report vulnerabilities privately, as described in [SECURITY.md](SECURITY.md).

## Licence

Apache-2.0, see [LICENSE](LICENSE). Third-party credits are in [NOTICE](NOTICE).
