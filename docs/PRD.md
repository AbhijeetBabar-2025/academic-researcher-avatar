# PRD: academic-researcher-avatar

Purpose: what we are building, for whom, and what "done" means for v1.

## 1. Product overview
| | |
|---|---|
| Product | academic-researcher-avatar (codename ARA) |
| Platform | Claude Code harness on the user's machine (v1); local web app (milestone 8); hosted app (later phase) |
| Audience | Students, graduate researchers, supervisors who check AI-assisted work |
| Goal | Topic + angle in → reviewed APA-7 paper draft package out, with every reference verified and every claim traceable to a source quote |
| Licence | Apache-2.0, open source |

## 2. Problem & goal
**Problem.** AI research assistants invent or garble citations. ARS's own published showcase paper still had
problems in 21 of 68 references (31%) after three automated integrity rounds, including likely fabrications and
wrong authors. Their quality gates are instructions to the model, which the model can skip.

**Goal.** A harness whose gates are enforced by hooks and scripts, not by prompts, so the failure classes that
matter most (fabricated references, wrong metadata, claims the source does not make) are blocked before a
draft can move forward.

**Success (3 months after start): adoption.**
- Public release on GitHub with a published benchmark (ARA vs plain Claude vs ARS on the same 3 topics).
- Outside users: 20 people who ran a full paper and reported back (issues, discussions), and 500 GitHub stars.
- Quality floor for every release: 0 unverified references in any output that passed the integrity gate.

## 3. Target users
| Persona | Does | Needs | Role |
|---|---|---|---|
| Student | Coursework papers and literature reviews in APA 7 | Real peer-reviewed sources, correct APA, a draft to learn from and edit, disclosure for the course | Researcher |
| Graduate researcher | Thesis or dissertation chapters, systematic reviews | Screening with recorded reasons, PRISMA counts, claim-level traceability, reviewer-style critique | Researcher |
| Supervisor / reviewer | Reads a student's AI-assisted output | Process record: what the AI drafted, which sources, which gates passed, who approved each stage | Reader (no tool access needed) |

## 4. Core features
| # | Feature | Priority |
|---|---|---|
| F1 | Intake: topic, angle, instructions, paper type, audience or venue, length, year range → `run.json` | Must |
| F2 | Research: research-question brief, search plan, OpenAlex search, de-duplication, screening with reason codes, PRISMA counts, Crossref-verified library | Must |
| F3 | Corpus first: the user's own PDFs screened with the same criteria; full text extracted; nothing dropped silently | Must |
| F4 | Evidence matrix with verbatim quotes and page numbers, each quote checked against stored source text | Must |
| F5 | Outline with the evidence behind each section | Must |
| F6 | Drafting (on by default): section by section, every claim cited with a quote link, gaps tagged instead of invented, AI-drafted text recorded | Must |
| F7 | Integrity gate 1 and 2: deterministic checks + checker sub-agent; FAIL blocks progress | Must |
| F8 | Simulated peer review: journal-fit reviewer, 3 reviewers, devil's advocate, editor decision | Must |
| F9 | Revision: point-by-point response, delta report, re-review, max two loops, content freeze | Must |
| F10 | Finalize: APA 7 DOCX (Pandoc), AI-use disclosure, process record | Must |
| F11 | Human approval between stages, which the agent cannot give itself | Must |
| F12 | Per-paper token meter and cost cap | Should |
| F13 | Local web app (intake form, uploads, approvals, live progress, artifact viewer) | Fast-follow |
| F14 | Data analysis with reproducible scripts and APA tables | Fast-follow |
| F15 | Zotero / BibTeX corpus import | Fast-follow |
| F16 | Hosted multi-user app | Defer |

## 5. MVP scope
- **Build now (v1 = milestones 0 to 7):** F1 to F12, Claude Code only, English, APA 7, DOCX.
- **Fast-follow:** F13, F14, F15, more citation styles, Semantic Scholar as a second index.
- **Defer:** F16, LaTeX/PDF typesetting, non-English output.
- **Non-goals, never:** making text look human-written or evading AI detectors; automating ProQuest or other
  licensed databases; claiming authorship for the AI; publishing users' papers or sources.

## 6. Key user flows
```mermaid
flowchart TD
  A[User: topic + angle] --> B[Intake run.json]
  B --> C[Research: RQ brief + search plan]
  C --> H1{{Human approves}}
  H1 --> D[Search, screen, verify, matrix with quotes]
  D --> H2{{Human approves brief}}
  H2 --> E[Outline with evidence]
  E --> H3{{Human approves outline}}
  H3 --> F[Draft section by section]
  F --> G1{Integrity gate 1}
  G1 -- FAIL, max 3 --> F
  G1 -- PASS --> R[Review: 5 reviewers + editor]
  R --> DEC{Decision}
  DEC -- accept --> G2{Integrity gate 2}
  DEC -- minor/major --> V[Revise + response + delta] --> RR[Re-review]
  RR -- still major --> FZ[Final revise, content frozen] --> G2
  RR -- accept/minor --> G2
  DEC -- reject --> X[Stop with report]
  G2 -- FAIL --> FZ
  G2 -- PASS --> H4{{Human approves}} --> Z[DOCX + disclosure + process record]
```
Corpus-first flow: user drops PDFs in `sources/` → extracted → screened with the same criteria as search
results → search fills gaps → library verified. A PDF of a paper the search already screened (found by its title,
then its first-page DOI) is that paper's full text, not a new record (F3, R13, R14).

## 7. Acceptance criteria (v1)
1. A run on a fixture topic produces every artifact in §8 of ARCHITECTURE without network or tokens (golden run).
2. Every reference in any output is generated from Crossref-verified metadata; a hand-typed or invented
   reference fails the gate.
3. Every quote linked from the draft is found in the stored source text; a changed word fails the gate.
4. Every number in a sentence linked to a quote appears in that quote; a changed number fails the gate.
5. The agent cannot approve a stage, edit an approval, edit the verified library, or write a user-owned draft;
   each attempt is blocked by a guard with a WHAT / WHY / FIX message.
6. A draft cannot reach review while integrity gate 1 fails; the paper cannot be exported while gate 2 fails.
7. The exported DOCX contains the AI-use disclosure and an APA 7 reference list identical to `scholar.py apa`.
8. The process record lists every stage, its result, the approval time, and which sections were AI-drafted.
9. A full live run on a sample topic completes within the per-paper token cap set in `run.json`.
10. `make check` passes on macOS (Bash 3.2) and Linux (Bash 5) with zero tokens and no network.

## 8. Glossary
- **Run**: one paper's folder and manifest (`workspace/runs/<slug>/run.json`).
- **Stage**: a step of the pipeline (intake, research, plan, draft, integrity, review, revise, finalize).
- **Gate**: a script that must pass before a stage can be marked passing.
- **Approval**: a human decision recorded by `scripts/stage.sh approve`; the agent cannot create one.
- **Verified library**: references whose metadata came from Crossref; the only source of citations.
- **Corpus**: PDFs the user supplies; read-only to the agent.
- **Quote link**: a marker tying a sentence in the draft to a verbatim quote from a source.
- **Material gap**: a place where evidence is missing, tagged `[MATERIAL GAP]` instead of filled from memory.
- **Provenance**: the record of which text was drafted by the AI and which by the user.
- **Avatar**: the harness's domain role (here `academic`): instructions, guard rules, feature list, verifier.

## 9. Open questions & assumptions
| # | Item | Status |
|---|---|---|
| Q1 | Research data with human subjects (interviews, surveys) in F14 may need ethics handling | Assumption: out of v1; decide before F14 |
| Q2 | Compliance for the hosted app (GDPR, FERPA, DPDP India) | Defer to the hosted-app blueprint round |
| Q3 | Benchmark topics (3) for the public comparison | Owner: user, before milestone 1 ends |
| Q4 | Whether to add a formatter/linter for Python (ruff) as a dev tool | Owner: Claude, decide in milestone 0b |
| A1 | Users have Claude Code and a plan that covers a full run | Assumption; the cost meter reports real usage |
| A2 | Crossref and OpenAlex stay free without keys | Assumption; adapters isolate them if that changes |

## Decisions & rationale
- Harness, not a prompt pack: gates the model cannot skip are the product's reason to exist.
- References generated, never written: removes the largest documented failure class at its source.
- Drafting on by default, with disclosure and provenance always on: matches the goal (a draft) while keeping
  AI use visible to readers and supervisors.
- Claude Code plan for model cost in v1: no keys, no hosting, lowest barrier for adoption.
