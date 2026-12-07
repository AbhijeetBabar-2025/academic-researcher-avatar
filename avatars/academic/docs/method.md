# Method: literature review and paper appraisal

Adapted from DeerFlow's `systematic-literature-review` and `academic-paper-review` skills
(bytedance/deer-flow, MIT licence; see NOTICE). Changes: peer-reviewed journals through OpenAlex and Crossref
in place of arXiv preprints; references generated from verified metadata; drafting is optional, disclosed and recorded in provenance, and the user's own drafts stay read-only.

## 1. Plan
Use what the user gave you; ask only when the answer changes the review.
- Question: the user's wording, keeping population, context, comparison and time window.
- Scope: a useful starting number of papers (default 10-20) and a year range (default the last 10 years).
- Output: brief + matrix (default), or annotated bibliography, outline, or appraisal of one paper.

## 2. Search
- Turn the question into 2-4 short concept phrases ("family business succession", not the whole sentence).
- Run `python3 -m ara search` once per phrase. Do not retry the same phrase; refine it only when results are
  empty or off-topic, and log the refinement.
- Screen titles and abstracts against the question. Record why papers were excluded in the Search log.
- Show the user the shortlist (author, year, title, journal, cited-by, open access or not). They choose
  which to add; then run `python3 -m ara add` on those DOIs.
- Say plainly: this covers what OpenAlex indexes, not every database; ProQuest may hold more.

## 3. Extract (one matrix row per paper)
research_question, method, sample, key_findings, limitations, evidence_from.
- Read the open-access full text when `oa_url` exists; otherwise work from the abstract and say so.
- Findings only from the text you read. An empty finding is better than an invented one.
- For more than ~8 papers, extract in batches (sub-agents if available), each returning rows for the DOIs it
  was given; check every DOI came back before you synthesise.

## 4. Synthesise
- Themes: recurring directions supported by two or more papers; do not force a set number.
- Convergences, disagreements (with the method differences that may explain them), gaps.
- If the set is too small or too varied, say so instead of inventing themes.

## 5. Appraise one paper (when asked "is this a good source?")
- Metadata: authors, journal, year, type (empirical, theoretical, review).
- Claims vs evidence: each main claim, the evidence for it, and Strong / Moderate / Weak.
- Rate 1-5 with a reason: soundness, sample and design, statistical rigour, generalisability, relevance to the
  user's question.
- Strengths and weaknesses, each with where in the paper and why it matters.
- Say what you could not check (for example, abstract only).

## 6. Feedback on the user's draft
- Read `workspace/drafts/<file>`; run `python3 -m ara verify <draft> --refs-only` and report every problem.
- Comment by location: unclear argument, claim without a source, source that does not support the claim,
  APA errors, structure. Ask questions; suggest what to look up. Never supply replacement paragraphs.

## 7. Save and present
Save the brief and matrix, run `verify.sh`, then show the user: a short summary, the theme names, the paper
count, any coverage gaps, and the file paths.
