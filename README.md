# academic-researcher-avatar (ARA)

An open-source Claude Code harness for AI-assisted academic writing. You give it a topic and an angle; it aims to
return a reviewed APA 7 paper draft package: the draft, integrity reports, simulated peer reviews, a response to
reviewers, and a process record.

Each stage ends in a deterministic gate (a script, not an instruction the model can ignore), and the human approves
each stage with a command, run in their own shell, that re-runs that gate in strict mode (no test fixtures, source
PDFs re-extracted). Guard rules block the known ways around this, but only as a floor: the agent runs in the same
shell as the tools, so the human's strict re-check is what an approval rests on. That re-check runs the code of
the last commit (not the working tree) and re-fetches every included reference from Crossref, so commit code changes
before approving: uncommitted changes are not used. References come only from
Crossref-verified metadata, and every claim in a brief links to a quote checked against stored source text.

ARA is built on the avatar-harness-skills template (https://github.com/AbhijeetBabar-2025/avatar-harness-skills).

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
| Run manifest, stage state machine, human approvals (milestone 1) | Works today |
| Research stage: screening, PRISMA counts, quote checks (milestone 1) | Works today |
| Outline and evidence per section (milestone 2) | Works today |
| Drafting with quote links and provenance (milestone 3) | Works today |
| Integrity gate: nine checks, read-only checker agent (milestone 4) | Works today |
| Simulated peer review: five reviewer agents, editor decision rules (milestone 5) | Works today |
| Revision (milestone 6) | Planned |
| DOCX export, disclosure and process record (milestone 7) | Planned |
| Published benchmark | Planned |
| Local web app | Planned |

## Drafting and disclosure

Drafting is on by default and is AI-drafted text. Every drafted passage is
recorded as such in a provenance record; gaps are tagged instead of invented, and an AI-use disclosure is always on. Check what you submit against your institution's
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

Apache-2.0, see [LICENSE](LICENSE). Third-party credits and licences are in [NOTICE](NOTICE): the harness template
from [avatar-harness-skills](https://github.com/AbhijeetBabar-2025/avatar-harness-skills) (Apache-2.0), the review
method adapted from [DeerFlow](https://github.com/bytedance/deer-flow) (MIT), and templates from
[Learn Harness Engineering](https://github.com/walkinglabs/learn-harness-engineering) (MIT).
