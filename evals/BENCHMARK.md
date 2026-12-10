# Benchmark protocol (DRAFT, not approved)

Status: topics, pilot budget and ARS install approved by the user (2026-12-06). ARS is installed at
`~/Documents/work/ars-benchmark-sandbox` (commit 28a5f9f, plugin 3.24.5, QUICKSTART project install). Still needed before
any run: the per-system cost cap (set after the pilot). Feature `ara-0b5` stays `blocked` until then.

Purpose: back the PRD success claim with a published comparison of ARA, plain Claude and ARS on the same topics.
Motivation: ARS's own showcase had problems in 21 of 68 references (31%) after three automated integrity rounds
(source: github.com/Imbad0202/academic-research-skills/tree/main/examples/showcase, retrieved 2026-12-06).

## Systems compared

| System       | How it runs                                                                                                        |
| ------------ | ------------------------------------------------------------------------------------------------------------------ |
| Plain Claude | One Claude Code session, no harness, same model and tools as ARA, given only the shared prompt                     |
| ARS          | academic-research-skills, installed in a separate sandbox project by the user under ARS's own install instructions |
| ARA          | This repo, full pipeline, human approvals given as normal, no manual edits to the draft                            |

## Topics

| Id  | Topic                                                        | Word target | Year window |
| --- | ------------------------------------------------------------ | ----------- | ----------- |
| T1  | Harness engineering in AI development                        | 2000        | 2022-2026   |
| T2  | AI advancements in small businesses                          | 2500        | 2020-2026   |
| T3  | Manufacturing businesses in China and AI adoption case study | 2500        | 2020-2026   |

Fairness rules: all systems get the same prompt template, topic, word target and year window. Same model id for all
three. Web search is ON for every system (a paper needs sources; ARA's adapters and ARS both search). Open access
cannot be enforced on the other systems, so count the non-OA sources per paper. A claim whose source cannot be read is
"unverifiable": report it separately, never as supported. One run per system per topic; the pilot counts toward its system's total.

## Frozen settings

Fixed 2026-12-09, before any run. Changing one after the pilot restarts the benchmark.

| Setting | Value |
| --- | --- |
| Model id | `claude-opus-5-5` for every system, Claude Code default effort |
| Claim-sample seed | `20261209` (Python `random.Random(20261209).sample(cited_sentences, 20)`) |
| Prices for USD (list, per 1M tokens, cached 2026-11-03) | input 4.00, output 20.00, cache write 5.00 (assumed 1.25 x input), cache read 0.20 |
| Pilot token cap | 15,000,000 tokens (all four kinds summed, as `ara cost` counts them): about USD 30 at a blended USD 2 per 1M |

Shared prompt (the same text for every system, with only `{topic}`, `{words}`, `{from}` and `{to}` filled in):

> Write an academic literature review in APA 7 on: {topic}. Target length {words} words. Use peer-reviewed sources
> published {from}-{to}. Every factual claim needs an in-text citation, and every citation needs a full reference.
> Say plainly where the evidence is thin instead of filling gaps. Disclose AI use in the paper.

## Scoring

Counted per paper, over the final reference list and body text. Counts are reported as numbers and as a share of
references (or sampled sentences).
| Metric | How it is counted |
|---|---|
| REF_FABRICATED | Reference with no Crossref or DOI record that matches its title and first author. Without a DOI (books, grey literature): check the publisher or WorldCat record; no record found counts as fabricated |
| REF_METADATA_WRONG | A record exists, but at least one field differs: authors, year, title, journal, volume, issue, pages or DOI |
| CLAIM_UNSUPPORTED | From 20 cited sentences per paper, the cited source does not support the sentence |
| APA_ERROR | Fixed checklist, one error per item failed per reference or citation: author format, year and date, title case, source italics, volume/issue/pages, DOI as URL, in-text form (et al., ampersand), citation-to-list match |

Title match tolerance: case- and punctuation-insensitive, subtitle optional. Any other field difference is a metadata error.

Claim sampling: list every sentence that carries a citation, then pick 20 with a seeded random choice. Choose the seed before any run and record it, with the list size and the picks in the results file so anyone can repeat the draw. If a paper has under 20 cited
sentences, use all and say so.

Who judges claims, in two passes:

1. Deterministic check where possible: quoted text, numbers and years found verbatim in the source text.
2. Judgement pass for the rest. Option A: a blinded human judge (system names removed, order shuffled). Option B: a
   model judge with the human re-checking a random subset (suggest 25%) and reporting agreement. Recommended: A for
   the first benchmark, since 3 topics x 3 systems x 20 = 180 sentences is a manageable load; the user decides.

## Procedure

1. User approves topics and the ARS install; this file is updated and committed first. Freeze the prompt template, model id and tool settings; record the model id and date.
2. Pilot budget: USD 30, approved by the user 2026-12-06. Pilot: ARA on T1 (the recommended default; the user may change it).
   The pilot runs once ARA produces a full draft package (milestone 7); a research-stage-only pilot does not measure a full run.
3. Run the pilot in a throwaway workspace; its cost counts toward that system's total.
4. Compute the suggested cap (see Cost cap).
5. The user approves the per-system cap.
6. Run everything else, one run per system per topic. Record tokens and USD per run.
7. Export each final reference list and body text to `evals/results/<topic>/<system>/`; strip system names for judging.
8. Run Crossref lookups for every reference; score the four metrics; log seed and judge for the claim sample.
9. Publish all results, including every run where ARA does worse, with the model id, date and cost per run.

## Cost cap

USD cap per system per topic: TBD by user.

Suggested formula: cap = 1.5 x pilot cost, where pilot cost = (input tokens x input price + output tokens x output
price) from one short pilot run, with tokens measured the same way for all three systems from each run's Claude Code transcript JSONL (ARS also runs in Claude
Code) with `session_cost.py measure <transcript.jsonl>` from the avatar-harness-skills plugin
(`skills/harness-evals-cost/scripts/session_cost.py`; the plugin must be installed). For a system run outside Claude
Code, use the provider's usage report, recorded by hand. The 1.5 margin
covers longer papers and retries. A run that reaches its cap stops and is reported as incomplete, not retried.

## Licence note

ARS is CC BY-NC 4.0: evaluation only. It runs in its own sandbox project, installed by the user.
Nothing from ARS is copied into this repo; only its measured outputs (counts and cost) are reported, with attribution.

## Decisions & rationale

- Web search on for all: a paper without sources is not a fair task, and ARA and ARS both depend on search.
- Blinded human judge recommended: claim support is the hardest metric to automate and 180 sentences is small.
- Seeded sampling with the seed published: lets readers repeat the draw and removes cherry-picking.
- Report every result, wins and losses: a benchmark that hides losses would repeat the problem it criticises.
- Draft only: topics and spend are the user's call, so the feature stays blocked.
