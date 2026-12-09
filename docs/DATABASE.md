# DATABASE: data model (files)

Purpose: every stored record, its schema, who may write it, and how long it lives. v1 has no SQL database.

## 1. Entities & relationships
```
library/refs.json  (1) ◄──── doi ────  (n) runs/<slug>/screening.csv, matrix.csv, quotes.csv, paper.md
runs/<slug>/run.json (1) ──► (n) approvals/<name>.json, cost.jsonl lines, provenance.jsonl lines
```

### run.json (one per paper)
| Field | Type | Notes |
|---|---|---|
| schema | int | 1 |
| slug | string | `^[a-z0-9-]{3,60}$`, folder name |
| created | date | ISO 8601 |
| topic, angle, instructions | string | user's words, stored verbatim |
| paper_type | enum | empirical-review, literature-review, argumentative, report |
| audience, venue | string | optional |
| target_words | int | 1000 to 15000 |
| year_from, year_to | int | search window |
| citation_style | enum | apa7 (only value in v1) |
| drafting | bool | default true |
| disclosure | object | {ai_drafting: bool, statement: string}; required when drafting is true, and then the statement must not be blank |
| loops | object | {draft_retries: 0-3, revisions: 0-2, frozen: bool}; intake default; the live values come from `ara revise status` (ruling D1: never written back, since run.json is an approval input) |
| token_cap | int | per-run cap for the cost meter |

### feature_list.json (per run)
One feature per stage: ids `stage-intake`, `stage-research`, `stage-plan`, `stage-draft`, `stage-integrity`,
`stage-review`, `stage-revise`, `stage-finalize`. Each has `verification`
`ARA_WORKSPACE='<absolute workspace>' python3 -m ara gate <name> <slug>` (the workspace is pinned, so an ARA_WORKSPACE
set
around verify-feature.sh cannot redirect the gate) and `state` (not_started/active/blocked/passing). Written by
`ara run new`; state changes only via scripts/verify-feature.sh. `ara run status` warns when a verification is not the
pinned gate command.

### library/refs.json (shared across runs)
| Field | Type | Notes |
|---|---|---|
| doi | string | lowercase, unique key |
| type, title, journal, volume, issue, pages, year, authors[] | from Crossref | never edited by hand |
| title_override | string/null | capitalisation only; set by `ara title` |
| retracted | bool | from OpenAlex/Crossref at add time |
| source, verified_at | string, date | provenance of the record: `crossref`, or `fixture` when `ara add` ran with ARA_FIXTURES (refused by every gate unless ARA_FIXTURES is set, and always in strict mode) |

### screening.csv
`doi, title, year, origin (search|corpus), query_id, decision (include|exclude|duplicate), reason_code, note`
Reason codes: `OFF_TOPIC, OUT_OF_RANGE, NOT_PEER_REVIEWED_VENUE, NO_DOI, NOT_IN_CROSSREF, RETRACTED,
DUPLICATE, NO_ACCESS, LANGUAGE, OTHER` (OTHER requires a note).
`NO_ACCESS` means the user cannot obtain the full text (not through the library, the publisher or an open-access copy),
and the paper's title and abstract cannot carry the decision. A record that only lacks an abstract is screened on its
title, or left for the full text; it is never excluded only for lacking an abstract.
Decisions are recorded with `ara screen` (ara/screening.py), never by editing the file. A row id is the row's 1-based
position among the data rows. `ara screen <slug> decide <row-id|doi> include|exclude|duplicate [--reason CODE] [--note
TEXT] [--override]` records one decision; `ara screen <slug> import <file.csv> [--override]` applies a batch from a CSV
with an `id` and/or `doi` column (one of them per line) and `decision, reason, note`. The rules are those of
`ara prisma`:
exclude needs a reason code, include takes none, duplicate takes only DUPLICATE (filled in when left out), OTHER needs a
note; a DOI found on two rows must be named by row id. A batch is validated whole and written all or nothing; a row that
already has a different decision, reason or note changes only with `--override`, and every override is printed.
Writes go to a temporary file that replaces screening.csv (`os.replace`); unchanged rows keep their exact bytes.
`ara screen <slug> list [--undecided|--include|--exclude] [--json]` prints a table, or for a UI a JSON list of
`{id, doi, title, year, venue, decision, reason, note}` (venue from the library, else from the run's raw search files).
The agent's decisions are proposals: the user sees the list and can override any of them. An empty `--note` (or note
cell) keeps the row's note; on a decided row, a different decision, reason or note needs `--override`. The guard
denies the agent `--override` and any direct write to screening.csv (docs/SECURITY.md): only `ara search` (new rows),
`ara corpus scan` (corpus rows, see sources/) and `ara screen` write it. `ara screen` refuses a file whose rows it would
split differently from a csv reader (a bare
line break outside quotes); `save()` turns a carriage return in a field into a quoted newline.
Raw search files: `ara search --run <slug> --qid Qn` writes the next free `runs/<slug>/raw/Qn-<k>.json`, and `--out`
must resolve (symlinks and `..` followed) under `library/raw/` or a run's `raw/`. Both open the file with exclusive
create, so a raw file that screening.csv rows and the search log point to is never replaced: an existing target,
or one that appears during the search, is the Problem `--out <out> already exists`. A search with neither writes
`library/raw/<query-slug>-search-<date>.json` and still overwrites the same query's file of the same day (this
predates M7).

### prisma.json (generated, never hand-written)
`identified{search, corpus}, duplicates_removed, screened, excluded_by_reason{code: n}, included`
Written by `ara prisma <slug>` from screening.csv, only when every row is decided (otherwise it raises a Problem naming
each DOI or title). Counts are rows, so they always equal screening.csv:
- `identified.search` / `identified.corpus` = rows with that `origin`, duplicate rows included (a paper found by a
  second
  query is a second identification). Re-running the same `query_id` and getting the same paper adds no row.
- `duplicates_removed` = rows with `decision=duplicate` (reason `DUPLICATE`: same DOI after `norm_doi`, or same
  normalised
  title, as an earlier row).
- `screened = identified.search + identified.corpus - duplicates_removed`.
- `excluded_by_reason` = rows with `decision=exclude`, counted per `reason_code`; `included` = rows with
  `decision=include`.
- Invariant: `screened = included + sum(excluded_by_reason)`.

### matrix.csv
`doi, citation, research_question, method, sample, key_findings, limitations, evidence_from (abstract|full-text|none),
peer_review_confirmed (yes|unknown)`
`none` means no text was read: the paper was included on its title (no abstract in OpenAlex or Crossref, full text
not obtained); key_findings says so, and a quote from it is a Problem.

### quotes.csv
`id (Q1..), doi, page, quote (verbatim), used_for` — columns exactly in this order; ids unique and `^Q\d+$`.
Checked by `ara quotes check <slug>`, which reports every problem together (exit 1) or exits 0:
- The DOI must be in the library and `include`d in screening.csv, and have a matrix.csv row; that row's `evidence_from`
  picks the text searched: `abstract` searches `library/abstracts/<doi-slug>.txt`, `full-text` searches
  `sources/<doi-slug>.txt` (missing file: put the PDF in `sources/` and run `ara corpus scan <slug>`). An abstract that
  came from ARA_FIXTURES (marked by `library/abstracts/<doi-slug>.fixture`) is refused like a fixture record.
- Full text is trusted only when `sources/manifest.json` has an entry for `<doi-slug>.txt`, its PDF is still in
  `sources/`, and both sha-256 hashes match; in strict mode the PDF is also re-extracted and must equal the stored text.
- `page` is the 1-based PDF page index into `sources/<doi-slug>.txt` (pages are split on `\f`): an integer, or `N-M` for
  a
  quote spanning two pages (R20: M must be N+1; wider spans are rejected, give the page where the quote starts; the raw
  pages
  are joined with a newline before normalising, so a line-end hyphen at the page break is joined). Full-text quotes need
  a page; abstract quotes must leave it empty.
  A quote found on other pages than the one given is reported with the pages where it is.
- A quote has at least 6 words after normalising.
- Quote and source are normalised the same way: NFKC, ligatures expanded, curly quotes made straight, soft hyphens
  removed, the hyphen variants, en dash and minus sign made `-` (they mark ranges and signs), the em dash and horizontal
  bar made a space (they separate words), a hyphen at a line end before a lowercase letter joined, whitespace collapsed,
  casefolded. A thin space, narrow no-break space or no-break space between two digits becomes `,` (a thousands
  separator: `12 500` is not `500`); a plain space between digits stays a space. A hyphen at a line end before a digit
  keeps the hyphen and drops the newline (`COVID-\n19` is `covid-19`). Superscripts and subscripts depend on what
  precedes
  them: after a letter they become the plain digit (`CO₂` is `co2`, `R²` is `r2`, `χ²` is `χ2`; a footnote marker
  glued to
  a word, `firms¹`, becomes `firms1`, so leave it out of the quote at your own risk: the closest-passage hint shows
  it),
  after a digit or `+`/`-`/`−` they become `^` or `_` plus the ASCII form (`10⁶` and `10^6` are the same, `5¹` is
  `5^1`,
  never `51`), and anywhere else they become a space.
- A match must sit on boundaries. Before it: no word character, MARK (a joined line-end hyphen), `+`, `-` or `^`; not a
  digit
  plus `.`, `,`, `/` or the fraction slash; and no digit directly after `.` or `,`. After it: no word character, MARK,
  `-` or
  `^`; and not `.`, `,`, `/` or the fraction slash plus a digit. So `5%` is not found in `15%`, `0.3` not in `-0.3`,
  `500` not in `1,500`, `5` not in `1/5`, `12` not in `12.5`, `25` not in `.25`, `5` not in `5-fold`, `10` not in
  `10^6`,
  `19` not in `COVID-19`, and `related` not in `unrelated`. A sentence-final period before a number is fine
  (`2019. 500 students`).
- A source hyphen at a line end is kept as a marker that matches either a hyphen or nothing in the quote, so both
  `long-term`
  and a syllable break `organi-zation` match.
  Known limits (not handled; they can wrongly pass or fail): Swiss `1'500`; ratios `1:5`; glued symbols that are dropped
  (`~ < ± $ €`); `10×10`; em-dash ranges; an unspaced en dash used as a sentence dash; superscript letters
  (`ᵃ ª º`); a plain
  space as a thousands separator; footnote markers glued to words.
  Nothing else is forgiven: one changed word or number is a miss, and the fix shows the closest passage with its ratio.

### outline.md (plan stage)
Written from `templates/outline.md` by `python3 -m ara template outline <slug>` (never overwrites), then filled by the
agent:
```
# <working title>

## <Section heading>
Purpose: <one sentence>
Words: <integer>
- <claim the section will make> [Q3] [Q7]
- <claim> [MATERIAL GAP: <what evidence is missing>]
```
Parsed by `ara/outline.py`: the file is read as UTF-8 (a BOM is allowed; other bytes are a Problem); HTML comments are
ignored, and an unclosed `<!--` is a Problem; claim lines start with `- `, `* ` or `+ `; a `#Title` or `##Heading` with
no space is a Problem naming the line. An outline has no code: every code fence (``` or ~~~, indented at most 3
spaces) is a Problem naming its line, closed or not, because the gate does not read the text inside it; an unclosed
fence is reported as unclosed. Inside a section, every non-blank line must be a heading (`### ` subheadings are
allowed), a `Purpose:` line, a `Words:` line, a claim line or a horizontal rule (`---`, `* * *`); any other line (a
numbered `1. claim`, plain prose, `-<TAB>claim`) is a Problem naming the line, and for a numbered or tab bullet the FIX
says to start it with `- `.
`ara gate plan <slug>` checks:
1. Exactly one `# ` title.
2. At least 3 `## ` sections; the first is `Introduction`, the last `Conclusion` (or `Conclusions`), compared
   case-insensitively and whitespace-trimmed; no other section may be named Introduction or Conclusion(s); no
   `References` section (references are generated).
3. Every section has exactly one `Purpose:` line (with text) and one `Words:` line holding a positive integer.
4. Every section has at least one claim line; every section other than the first and the last has at least one claim
   carrying a `[Qn]`. A claim needs text with at least one letter once its tags are removed.
5. Every `[Qn]` matches a quotes.csv `id` exactly, and that quote's DOI is `include`d in screening.csv.
6. Every claim has a `[Qn]` or a `[MATERIAL GAP: …]` tag; a gap tag needs text with a letter after the colon. A tag
   the
   gate cannot read (`[Q1,Q2]`, `[material gap: …]`) is a Problem whose FIX gives the exact spelling (`[Q1] [Q2]`).
7. The `Words:` total is within ±10% of run.json `target_words` (3000 allows 2700 to 3300); the Problem shows both.
8. The research gate passes in the same mode (strict or not); its Problems are passed through prefixed
   `research gate: `.
9. `approvals/research.json` exists, has `approved_by: "human"` and `stage: "research"`, and its `inputs` sha-256 values
   match the current files; otherwise the Problem says the research inputs changed and the user must reapprove research.

A matrix.csv DOI that no `[Qn]` in the outline comes from is printed by `ara gate plan` as a `WARNING` line on stderr;
it never fails the gate.

### paper.md (draft stage)
`python3 -m ara template paper <slug>` builds the skeleton from outline.md and run.json (never overwrites): the title,
every outline section with its Purpose, Words and claims in a comment, `## AI Use Disclosure` holding
`disclosure.statement` (empty when drafting is off) and `## References`. The agent (or the user) writes the prose:
```
# <title>

## Introduction
Prose paragraphs. A paragraph that cites a paper links a quote from it: (Smith, 2020) <!-- q:Q3 -->
A gap stays tagged: [MATERIAL GAP: no study measured X]

## <outline sections, same names, same order>
### optional subheadings
## Conclusion

## AI Use Disclosure
<run.json disclosure.statement, verbatim>

## References
<output of: python3 -m ara refs <slug> --paper>
```
Parsed by `ara/paper.py`: UTF-8 (a BOM is allowed), CRLF read as LF. A quote link is `<!-- q:Q3 -->`, one id per
comment; any other comment starting with `q:` is a Problem whose FIX gives `<!-- q:Q1 --> <!-- q:Q2 -->`; other comments
are ignored. A link on a line of its own belongs to the paragraph above. A comment `<!-- ara:method -->` (whitespace
allowed inside) marks the paragraph it sits in, or the paragraph above, as the method paragraph; a second marker
anywhere
in paper.md is a Problem. Gap tags follow the outline's rules. A
paragraph is a blank-line separated block of non-heading lines. A stray `# ` line inside a section stays in that section
(its hash includes it) and counts as a second title. A heading is `#`s, a space, then text: a line of `#`s followed
directly by text (`#Remote work…`, `##Results`) is a Problem naming the line. Only the `# ` title, comments and blank
lines may come before the first `## ` section; any other text there is a Problem ("text before the first section"), as
no rule would check, count or hash it. Words are the tokens `[^\W_]+(?:['’-][^\W_]+)*` of paragraph prose:
comments, gap tags, headings, the title, the disclosure and the references are not counted.

**Section hash**: the sha-256 of a `## ` section's text after its heading, up to the next `## `: comments kept, trailing
whitespace stripped from each line, leading and trailing blank lines dropped, lines joined with LF, UTF-8.

`ara gate draft <slug>` checks:
1. paper.md exists and is UTF-8, with no code fence, no unclosed `<!--`, no text before the first section and no
   heading without a space after its `#`s.
2. Exactly one `# ` title.
3. The `## ` sections are the outline's sections in the same order (names compared trimmed and case-insensitively),
   then `AI Use Disclosure`, then `References` last. A missing section (the Problem names the expected order), an extra
   or repeated section, and a wrong order are each a Problem.
4. Every quote link's id is in quotes.csv, and that quote's DOI is `include`d in screening.csv.
5. In every paragraph, every quote link's paper is cited in that paragraph (APA in-text citation, resolved with the
   a/b suffix keys of the brief rule: `apa.cite_keys` over the included papers), and every paragraph with an in-text
   citation links at least one quote from a paper it cites.
6. In every outline section other than the first and the last, every paragraph has an in-text citation or a
   `[MATERIAL GAP: …]` tag; the Introduction and Conclusion may have uncited framing paragraphs.
7. Each section keeps at least as many well-formed gap tags as its outline section has `[MATERIAL GAP: …]` claims (a
   gap
   cannot be filled here: new evidence would change quotes.csv, a research approval input). A gap tag without text or
   in the wrong case is a Problem. Every gap tag must match a gap text of the same outline section (whitespace
   normalised, case ignored); an unmatched tag is a Problem whose FIX says a new gap needs a new outline and a new plan
   approval. Whether the prose around a matched gap claims more than the gap allows (an invented number next to a kept
   tag) is a semantic question this gate cannot answer: it is left to the integrity gate.
8. The body word total is within ±10% of run.json `target_words` (3000 allows 2700 to 3300).
9. `## References` equals `ara refs <slug> --paper` line for line (whitespace normalised), and
   `citecheck.verify_file(paper, library, matrix, suffix_dois=included)` adds no Problem.
10. With `drafting` true, `disclosure.statement` must not be blank (its FIX: the user sets it, which means every
    approval is given again), and the visible text of `## AI Use Disclosure` (comments aside, subheadings included)
    equals the statement after whitespace is normalised: nothing may be added to qualify or contradict it. With
    `drafting` false, any provenance line with `author: ai` is a Problem.
11. provenance.jsonl exists, is UTF-8 and every line is valid (below). For every outline section in paper.md, the latest
    line for that section holds the section's current sha-256; otherwise the Problem names the section and its FIX says:
    run `python3 -m ara draft record <slug> "<Section>"` when the AI drafted the change, or stop and tell the user to
    run it with `--author user` when the user edited it (with drafting off, only the second). The Problem names the
    previous author; when it is the user, the FIX starts with "stop and ask the user".
12. **The method paragraph.** `python3 -m ara method <slug>` prints one line of fixed copy built only from run data
    (`ara/method.py`):
    - the searches: the source (only names in `method.SOURCES`, today OpenAlex), the number of search queries
      that contributed records to screening (distinct search `query_id`s in screening.csv), and run.json `year_from` to
      `year_to`. Every value is in a closed vocabulary or
      checked against the approved inputs (screening.csv, rq-brief.md, run.json). raw/ is not approved, so none of its
      free text is shown, and each `raw/*.json` file is only checked:
      - its name is `Qn-k.json`;
      - its `source` is in `SOURCES` (`fixture` included in the refusal);
      - its `from_publication_date`/`to_publication_date` filters equal the run.json years.

      A raw file whose query id has no screening rows (a search whose results were all already recorded) is checked
      but not counted. A screened query id with no raw file is a Problem, and so is any failed check above. No FIX
      tells the user to move or delete a search file;
    - the PDFs supplied by the author (corpus rows);
    - the brief's inclusion and exclusion criteria: quotation marks dropped and year ranges with an en dash; their case
      is never changed (a lowercased proper noun would be an error);
    - the PRISMA counts of `screening.counts`. Exclusions with a metadata code (`NO_DOI`, `RETRACTED`,
      `NOT_PEER_REVIEWED_VENUE`, `OUT_OF_RANGE`) are reported as excluded on their metadata, apart from
      those excluded on title and abstract. They are never called automatic: screening.csv does not record who
      decided. Each reason is a plain label, by count, highest first;
    - what was read of the included papers (matrix.csv `evidence_from`: full text, abstract only, or title alone).

    The paragraph has no run-in label: the drafter pastes it under a `### Method` heading, the only label. It then
    prints `<!-- ara:method -->`. A
    marked paragraph whose text equals a fresh render (whitespace normalised) is exempt from rule 6 and from integrity
    NUMBER_IN_QUOTE and PARAGRAPH_CITED. A marked paragraph that differs (edited, or the run data changed since) is a
    Problem whose FIX is to paste the output of `python3 -m ara method <slug>` again; it gets no exemption. An unmarked
    copy gets none either.
13. The plan gate passes in the same mode (its Problems are passed through prefixed `plan gate: `), and
    `approvals/plan.json` is a current human approval of the plan (inputs: the research inputs and outline.md).

A section more than 25% away from its outline `Words:` is printed by `ara gate draft` as a `WARNING` line on stderr; it
never fails the gate. There is no human approval after the draft: the next gate (integrity) reads the draft directly.

### provenance.jsonl
`{ts, section, author: ai|user, sha256, words}` one line per drafted or user-edited section, appended by
`python3 -m ara draft record <slug> <Section>... | --all [--author ai|user]` (`--all`: every outline section; the
default
author is `ai`). `section` is the paper's own spelling, `sha256` the section hash above, `words` its word count, `ts` an
ISO UTC time. Every name is checked before anything is written, so a wrong name writes nothing. Only `ara draft record`
writes the file. The draft gate reads the latest line per section.

`--author user` is the user's own statement that they wrote the text. **Enforced:** before it writes, `record_many`
(so the CLI and any Python caller) shows the sections on the controlling terminal (`/dev/tty`) and writes only when
the answer there is `y`, as `scripts/stage.sh` confirms approvals. With no terminal (the assistant's commands have
none) it is refused with a Problem telling the user to run it in their own terminal; there is no environment variable
or file that skips the question (the tests answer through a real pseudo-terminal or replace the terminal function).
**Best effort (guard only):** the guard denies `--author user` on the command line, pseudo-terminal tools (`pty`,
`script`, `expect`, `unbuffer`, `socat`) that could type the answer, and shell writes to provenance.jsonl; a script
file the agent writes and then runs can still append a line directly (see SECURITY.md).
`--all` refuses to record a section as `ai` when its latest line is `user`; such a section is recorded as `ai` only
when it is named, and the output says who wrote its last recorded version. A missing or invalid provenance.jsonl
after drafting has begun is a reason to stop and ask the user, never to re-record every section.

### integrity-N.json (generated by `ara integrity`)
`{verdict: PASS|FAIL, ts, paper_sha256, inputs, checks: [{id, name, passed: int, failed: int}], failures: [{check,
location, what, why, fix}], checker_notes: [{location, judgement, note}]}`
`inputs` is `{"quotes.csv": sha256, "outline.md": sha256, "screening.csv": sha256, "library": {doi: sha256}}`, the
last over each cited DOI's library record serialised as JSON with sorted keys. `location` is `<Section> ¶<n>` (the
n-th paragraph of the section), `References line <n>` (the n-th reference entry), or `quotes.csv`, `paper.md line <n>`,
`References` or `AI Use Disclosure`. The verdict is PASS when every check has `failed == 0`. `checker_notes` (sub-agent)
never change the verdict.

`python3 -m ara integrity <slug>` writes `integrity-1.json`, `integrity-1.md` (a verdict line, a table of check, passed
and failed, each failure as `- **CHECK** location: what. Why. Fix.`, then "Checker notes (advisory)") and appends
`{ts, paper_sha256, verdict}` to `integrity-1.history.jsonl` (generated, never edited). It exits 0 on PASS, 1 on FAIL or
a Problem, 2 on a usage error. It writes nothing while `ara gate draft` has Problems (printed prefixed `draft gate: `),
except Problems about a gap tag still in paper.md (malformed, repeated, or not an outline gap), so GAPS_RESOLVED can
locate each tag; a Problem about a missing tag (an outline gap filled without new evidence) blocks the report. Each
draft gate Problem let through is also recorded as a GAPS_RESOLVED failure at location `draft gate`, so the verdict is
never PASS while the draft gate has Problems. When the FAIL verdicts since the last PASS and since the latest plan
approval (`approvals/plan.json` `ts`; a missing or unreadable approval, or a `ts` that is not `YYYY-MM-DDTHH:MM:SSZ`,
counts every FAIL) cover 3 distinct `paper_sha256` values (re-runs on the same paper count once), it prints a `STOP:`
line: the agent stops and asks the user (ARCHITECTURE section 7).

The checks (`ara/integrity.py`):
| Id | Passes when |
|---|---|
| REF_VERIFIED | Every References line has a DOI that is in the library, whose record is not `source: fixture` (in strict mode, or without ARA_FIXTURES), and the line equals `apa.reference` of that record (a/b suffix over the included papers). |
| CITE_MATCHES_REF | Every in-text citation of a body paragraph resolves (`apa.cite_keys` over the included papers) to a paper listed in References. |
| REF_CITED | Every References entry is cited in the body. |
| QUOTE_IN_SOURCE | Every linked `[Qn]` is in quotes.csv and found again now in its stored source text (`evidence.check_quotes`; a quotes.csv Problem with no quote id fails at `quotes.csv`). Every inline quotation (text in `"…"` or `“…”` of at least 3 words, a line break inside read as a space, one `,` or `.` just before the closing mark dropped because APA puts the citing sentence's comma or period there) is in one of its paragraph's linked quotes, matched after `evidence.normalise` on the quote boundary rules; a quotation in a paragraph with no link fails. A miss shows the closest passage and its ratio (`evidence.closest`). |
| NUMBER_IN_QUOTE | In the body paragraphs of outline sections (except a current method paragraph, draft rule 12) (not the title, headings, AI Use Disclosure or References), with citations (narrative `Smith (2020, p. 4)` and each citation part of a parenthetical, with at most a page locator after the year), DOIs, gap tags and comments removed, every number token appears in one of the paragraph's linked quotes on the quote boundary rules (R21). Other parts of a parenthetical and text after a citation's year stay: `(n = 1,500; Smith, 2020)` keeps 1,500, `(Smith, 2020, 63% of managers)` keeps 63%. A token is a whitespace-separated run holding a digit, split at `=`, `<`, `>`, `≤`, `≥`, `±`, outer brackets, quotation marks and end punctuation removed, with a glued unit or percent kept: `47%` matches `47%` but not `47 percent`, `3.5-point` and `1,200` match only themselves. A name is not a number: letters, an optional `-`, digits and optional `-word`s (`COVID-19`, `Q3`, `H1`, `Study2`, `CO2`, `pre-2020`). Any other run with a letter before its first digit is read from that digit (`n=1,200` → `1,200`, `p<.001` → `.001`, `US$4,000` → `4,000`, `hybrid/47%` → `47%`). A paragraph with a number and no link fails. Known limit: spelled-out numbers and numbers inside a name-shaped run are not checked. |
| PARAGRAPH_CITED | Every paragraph of every outline section other than the first and the last (except a current method paragraph) has an in-text citation and links a quote from a paper it cites. |
| GAPS_RESOLVED | paper.md has no `[MATERIAL GAP` tag in any case, anywhere (prose, comments, headings). |
| RETRACTED_SOURCE | No cited or referenced DOI's library record has `retracted: true`. |
| DISCLOSURE_PRESENT | With drafting on, `## AI Use Disclosure` equals run.json `disclosure.statement` (the draft gate's rule 10 helper, `gates.disclosure_problems`). |

**Gap decision (the user, 2026-12-07).** GAPS_RESOLVED fails while any gap tag remains, so a draft with gaps does not
reach review. A gap is resolved by backing it with new evidence (search, screen, quote, research reapproval, outline
update, plan reapproval, then redraft) or by dropping the claim from the outline (plan reapproval, then redraft). Both
routes need the user's reapproval in their own terminal.

`ara gate integrity <slug>` fails when `ara gate draft` has Problems (passed through prefixed `draft gate: `), when
integrity-1.json is missing or not valid JSON, when its `paper_sha256` differs from paper.md or any `inputs` hash
differs
from the current files and records (the report is stale: run `ara integrity` again), when the nine checks, run again by
the gate, fail (each failure is then a Problem; the stored failures are not trusted), or when its verdict is not PASS.

**Integrity gate 2.** `integrity-2.json` has the same shape plus `regressions` (the check ids with `failed == 0` in
integrity-1.json and `failed > 0` now, in check order) and `baseline_sha256` (sha256 of the integrity-1.json bytes it
was compared with; a gate-1 report with any `failed > 0` is refused as not valid, since review began only on a PASS
report); `integrity-2.md` adds a "Regressions since gate 1" section, and each verdict is appended to
`integrity-2.history.jsonl` (its own STOP count). `python3 -m ara integrity <slug> --final` writes them only after the
final decision (revise state `integrity-2` or `done`, else a Problem naming the next command), while paper.md keeps the
freeze against the final round's `review-K/paper.md`, and while the draft gate has no Problems (except gap tags, as
gate 1). Once `review-1/decision.json` exists, `ara integrity <slug>` without `--final` and `ara integrity notes`
refuse (FIX: integrity-1 is never rewritten; gate 2, `--final`, checks the revised paper), so no ara command writes
integrity-1.json or its history again.

**Gate 1 after round 1 (ruling, Task 6 fix round 1, refining D6).** Once round 1 is decided (a valid
`review-1/decision.json` whose `paper_sha256` equals `review-1/paper.md` and integrity-1.json's `paper_sha256`),
integrity-1 is a historical record. `ara gate integrity` then checks only that integrity-1.json is intact (valid JSON),
PASS and of `review-1/paper.md`, whether or not paper.md has changed since. It does not compare the current input hashes
(quotes.csv, outline.md, screening.csv, library records) and does not run the checks again: evidence changed after
round 1 (for example full text chosen during a revision, which changes quotes.csv and matrix.csv) goes through the
user's reapproval of research and plan, and gate 2 runs every check on the current paper against the current inputs.
If the report or the copy no longer match, the FIX is to stop and ask the user (restore the file changed outside ara),
never to re-run `ara integrity`. Before round 1 is decided, a changed input still makes the report stale, with FIX
`run: python3 -m ara integrity <slug>`, as above.

`ara gate revise <slug>` fails, in order: on a reject (that Problem only); on each
`ara gate review` Problem (prefixed `review gate: `); when the final decision is not made (one Problem naming the next
command; a round-2 `major` whose response-2 was recorded for another paper.md has the next step `respond`); on each
`revise.check_response` Problem of round 1 (when round 2 is decided) and of round 2 (after a round-2
`major`); on a freeze break; on each `ara gate integrity` rule applied to integrity-2.json (current paper and inputs,
the checks run again, verdict PASS; no review-1 history mode; its draft gate Problems are listed once, through the
review gate); and when integrity-1.json differs from
`baseline_sha256`.

### inbox/
A plain folder under the run. `ara review packet <slug> --out` writes `inbox/packet.json` (atomically, and prints its
absolute path): the packet the reviewers and the editor read with the Read tool. It is the JSON of `ara review packet`,
indented by 2; each paper `text` is a list of strings (a body paragraph or the title cut into pieces of at most 1000
characters of JSON that join back into it; References, AI Use Disclosure and other non-body sections one line per item),
`outline` is outline.md one line per item, and any other string over 1000 characters of JSON is a list of pieces, so no
line of the file passes 2000 characters. /paper saves each sub-agent's JSON (`inbox/<role>.json`) here before
`ara review record` reads it. `record` takes any file path: the file holds only one JSON object (a leading UTF-8 BOM is
accepted; any other text after the object is refused).

### review-N/<role>.json and review-N/<role>.md (written only by `ara review record`)
Roles and their criteria (each an int 1-5; `ara/review.py` `ROLES`, `CRITERIA`): `journal-fit` (fit, contribution,
audience), `r1` (search_method, evidence_use, limitations), `r2` (accuracy, coverage, synthesis), `r3` (clarity,
structure, apa_style), `devils-advocate` (counterarguments, overreach, alternative_explanations).

A reviewer returns `{role, scores: {criterion: int}, summary, comments: [{location, severity: major|minor, text}]}` with
exactly these keys. `role` equals the recorded role; `scores` has exactly the role's criteria, each an int 1-5 (a bool
is
not an int); `summary` is non-empty and at most 1500 characters after whitespace is collapsed; 0-30 comments, each with
non-empty `text` of at most 1000 characters and a `location` from `ara review packet`: a body paragraph
(`"<Section> ¶<n>"`, the integrity locations), a section heading, `Title`, `References`, `AI Use Disclosure` or
`General`.

The stored `<role>.json` is `{role, round: 1, paper_sha256, ts, scores, summary, comments: [{id, location,
severity, text}]}`, with `id` = `<role>-<n>` from 1 (`r1-3`); the summary and comment text are stored verbatim
(whitespace is collapsed, and control characters removed, only in `<role>.md`). `<role>.md` is a heading,
a scores table, the summary and one line per comment, `- **<id>** (<severity>) <location>: <text>`. `record` refuses
while `ara gate integrity` has Problems (prefixed `integrity gate: `). Recording a role again first deletes
`decision.json` and `decision.md`, then replaces both files.

### review-N/rejects.jsonl (append-only)
One line `{ts, role, what}` per review that `ara review record` refused (not UTF-8, not JSON or nested too deep,
text after the JSON, or a schema Problem), and one line `{ts, role, recorded: true, sha256}` per successful record,
where `sha256` is the hash of the `<role>.json` bytes it just wrote. Readers read the file as bytes and decode and parse
each line on its own; a line that is not UTF-8 or not a JSON object (a torn append, a forged or deeply nested line) is
skipped. Of the role's other lines, a `recorded: true` line resets the refusal count and every other line counts as one
refusal; the role's last `recorded` line gives the sha256. A new line is written after a newline, so it never joins a
torn last line. A refusal because the integrity gate fails is not logged, nor is a missing or unreadable file (a
mistyped path): the reviewer's output was not at fault. When a role
has 2 refusals since its last successful record, `record` prints `STOP: <role> review was refused twice; ask the user`
on stdout (as the integrity STOP line) after the Problem.

`ara review status <slug> [--json]` gives `{round, roles: {role: recorded|missing}, decision, floor, dir, packet}`;
`decision` and `floor` are read from a stored `decision.json` (null without one); `dir` (the round's folder) and
`packet`
(`inbox/packet.json`) are absolute paths, printed as `folder:` and `packet:` lines without `--json`.

### review-N/decision.json and decision.md (written only by `ara review decide`)
`{round, decision: accept|minor|major|reject, ts, paper_sha256, floor, floor_reasons: [text], reviews: [<stored review>
x5 in role order], rationale}`
Roles: `journal-fit, r1, r2, r3, devils-advocate`. The editor returns only `{"decision", "rationale"}` (exactly these
keys);
`ara review decide <slug> <file>` reads it like a review file (BOM accepted, trailing text refused), copies the five
stored reviews from disk and computes the rest.

**Decision floor** (`ara/decision.py` `decision_floor`), order `accept < minor < major < reject`:
- `major` when any score is 1, or the five reviews hold 3 or more major comments in total;
- otherwise `minor` when there is any comment, or any score is 3 or lower;
- otherwise `accept`.

`floor_reasons` holds one short line per rule that set the floor, for example `r1 search_method scored 1`,
`3 major comments in total`, `r3 left 2 comments` or `journal-fit audience scored 3` (empty for `accept`).
The editor may choose the floor or anything stricter; `reject` only when the floor is `major`. The rationale is
non-empty, at most 3000 characters, and, unless the decision is `accept`, names at least one comment id of the round as
a
whole token (`r1-2`, with no letter, digit, `_` or `-` right before or after it, so `foo-r1-1` does not count).

`decide` refuses:
- while any role is missing (the Problem lists them);
- while any review's `paper_sha256` differs from paper.md (stale: record the reviews again);
- when a `<role>.json` no longer has the sha256 on the role's last `recorded` line in rejects.jsonl, or has no such
  line ("review-1/<role>.json was changed after ara review record; record the review again"). An in-range edit (a
  score, a severity) passes `validate` but would move the floor. This check and the guard rules on `review-*/`
  (rejects.jsonl included) back each other up;
- when a stored review fails `validate` again.

`decision.md` shows the decision, the floor and its reasons, the rationale (control characters other than newline
removed; decision.json keeps it as given) and a table of every role's scores. `decide`
first copies paper.md to `review-N/paper.md`, then writes decision.md, then decision.json, so decision.json never
exists without its .md or the copy.

`ara gate review <slug>` passes when:
- `ara gate integrity` passes (its Problems are prefixed `integrity gate: `);
- each `<role>.json` exists, still has the sha256 of its last `recorded` line, is current for paper.md and equals what
  `validate` gives for it again (ts aside, compared as JSON text so `true` is not `1`);
- decision.json exists with exactly the keys above (`round` the int 1, `ts` text), is current for paper.md, holds the
  five stored reviews unchanged, records the floor and reasons recomputed from them, and its decision and rationale
  follow the rules above;
- decision.md equals the text `decide` writes for that decision.json.

A decided round is closed: `ara review record` and `ara review decide` refuse it (`ara/decided.py` `closed`), so a
review that differs from its copy in decision.json was edited by hand. A valid `reject` passes: the round is complete,
and it ends the run. Once any `review-N/decision.json` with the
keys and types above holds `reject`, `ara review record`, `ara review decide` and the revise and finalize gates give
only the Problem `run <slug> ended: the editor rejected the paper in round N` (`ara/decided.py` `rejected`).

### review-N/paper.md (written by `ara review decide`, or by `ara revise start` or `--final` for an older round)
A byte copy of the paper.md the round-N decision judged: its sha256 equals `decision.json` `paper_sha256`
(`ara/decided.py` `snapshot_path`, `write_snapshot`). Every revise delta compares against it, so the delta does not
depend on what paper.md held at any other time. It is inside `review-*/`, so the guard rule on that folder protects it.
A round decided before decide kept the copy (milestone 5) has none: `ara revise start` writes it from paper.md while
paper.md still has the decided sha256, and restores a copy that differs the same way; then it also prints a
`WARNING review-N/paper.md differed ... and was replaced` line (`replaced: true` with `--json`), since only a change
outside ara can make the copy differ. Once paper.md has changed, start
refuses, naming `review-N/paper.md` and the decided sha256: put paper.md back to that version, run start, then redo the
edits. The reviews and the decision are never re-run for it. A round 1 accepted before decide kept the copy has no
start (start refuses an accept), so `ara integrity <slug> --final` writes a missing final-round copy the same way
(`ara/gate2.py` `_freeze`); once paper.md has changed it refuses with the same put-back FIX, naming `--final`.

### inbox/response-N.json (written by the main agent)
`{"round": N, "entries": [...]}`, exactly these keys, `round` the current revise round (an int; 1 until round 2 exists),
and one entry per comment id of the round's five reviews, each id exactly once:
- `{"id", "action": "changed", "locations": [...], "text"}`: 1 to 10 distinct locations; `text` says what changed.
  - At least one location is specific: a paragraph, `"<Section> ¶<n>"` (any section, References and AI Use Disclosure
    included), or `Title`, that the delta shows changed. A paragraph names a change whose `after` is it; a removed
    paragraph is named by its place in `review-N/paper.md` (the change's `before`).
  - Every specific location it names must be changed in the delta ("claims a change at Isolation ¶1, but that
    paragraph is unchanged").
  - `General` and section names (`Introduction`, `References`, ...) are context only: allowed next to a specific
    location, never alone ("is changed but names no paragraph or Title that the delta shows changed"). A comment that
    needed no edit is answered `declined`, with the reason.
- `{"id", "action": "declined", "text"}`: `text` is the reason (every declined entry needs one, ruling D4).

Each `text` is non-empty and at most 1000 characters. `ara revise respond <slug> <file>` reads the file as review files
are read (a leading BOM accepted, text after the JSON refused) and refuses the whole response, naming every missing,
repeated or unknown id and every wrong field in one Problem, so no partial response is recorded.

### response-N.json, response-N.md, delta-N.json, delta-N.md (written only by `ara revise respond`)
`response-N.json` is `{round, ts, paper_before_sha256, paper_after_sha256, entries}`: `paper_before_sha256` is
`review-N/paper.md`, `paper_after_sha256` is paper.md when respond ran, and each entry, in review order, is
`{id, role, severity, comment: {location, text}, action, [locations], text}` (the comment copied from `review-N/`).
`response-N.md` lists, per role, `- **<id>** (<severity>) <location>: <comment>` followed by
`  - Changed at <locations>: <text>` or `  - Declined: <reason>` (each on one line, control characters removed).

`delta-N.json` is `{round, before_sha256, after_sha256, changes}`, computed by ara (`ara/delta.py`), never by the
model. Per section in the revised paper's order (a removed section after them; sections that share a name are matched by
position among those of that name), then `Title`, the paragraphs are
matched with `difflib.SequenceMatcher` on (whitespace-normalised text, quote links): re-wrapping, CRLF and trailing
spaces are no change; a changed quote link alone is one. Each change is `{section, kind: changed|added|removed,
before: "<S> ¶i"|null, after: "<S> ¶j"|null, before_text, after_text, comment_ids}`; a replaced run pairs its first
paragraphs as `changed` and the rest are `added` or `removed`. `comment_ids` are the `changed` entries whose specific
locations
name the change (`after`, or `before` for a removed paragraph); `General` and section names link nothing. `delta-N.md`
lists each change with its location, the claiming ids or `unclaimed`, and the
paragraph before and after. `ara revise delta <slug> [--json]` shows the delta so far without writing.

`respond` refuses: when the run was rejected or round N was accepted (FIX: `python3 -m ara integrity <slug> --final`);
until `review-N/paper.md` holds the decided paper (FIX: `ara revise start`); when a review file differs from its
recorded sha256 or its copy in decision.json; once any `review-(N+1)/<role>.json` exists; and while the revised paper
has draft gate Problems (prefixed `draft gate: `) or fails a fresh run of the nine integrity checks (named by check id,
for example `NUMBER_IN_QUOTE Satisfaction ¶2: ...`). paper.md is read once for the delta, the validation and the
recorded sha256; if its sha256 differs after the draft
gate and the checks ran, respond refuses ("paper.md changed while ara revise respond ran"). It writes `response-N.md`,
`delta-N.md`, `delta-N.json`, then
`response-N.json` (each atomically, after removing the old response-N.json), so response-N.json, which marks the round
answered, never exists without the others. Running it again before round N+1 replaces all four. `revise.check_response`
recomputes all four from `review-N/paper.md` and the revised paper and reports a stale or hand-edited file.

### inbox/wording.json (written by the main agent)
The wording-only pass after the final decision, per comment (decision B1). The draft has a name of its own, which no
guard rule covers, so the stored `response-final.json` stays write-protected by the response-name rules (this replaced
B6, which would have widened their inbox exemption). `{"round": K, "entries": [...]}`, exactly these keys, `round` the
final round (an int), and one entry per comment id of round K, each id exactly once:
- `{"id", "action": "wording", "locations": [...], "text"}`: the rules of respond's `changed` entry, against
  `delta.compute(review-K/paper.md, paper.md)`: 1 to 10 distinct locations, at least one specific location (a paragraph
  `"<Section> ¶<n>"` or `Title`) that changed, every specific location it names changed, and `General` and section
  names
  as context only. `text` is the note on the wording.
- `{"id", "action": "not-answered", "text"}`: `text` is the reason the comment was not answered in the wording pass.

Each `text` is non-empty and at most 1000 characters. The file is read as response-N.json is read, and refused whole,
naming every missing, repeated or unknown id and every wrong field in one Problem.

### response-final.json (written only by `ara revise wording`)
`ara revise wording <slug> <file>` (ara/wording.py; the file is `inbox/wording.json`) records it only after the final
decision is a round-1 `accept` or a round-2 `accept` or `minor` (decision B2): before that, after a reject, and after a
round-2 `major` (answered in response-2) it refuses, naming `response-final.json`. It refuses with every content-freeze
Problem (the freeze against `review-K/paper.md` is never relaxed), and when paper.md changes while it runs. It does not
run the draft gate or the integrity checks: `ara integrity <slug> --final` and `ara gate revise` follow it. It prints
`recorded response-final of <slug>: <n> changed in wording, <m> not answered; file: <abs path>`.

The file is `{round, ts, paper_before_sha256, paper_after_sha256, entries}` (decision B3): `paper_before_sha256` is the
final decision's paper, `paper_after_sha256` is paper.md when it was recorded, and each entry, in review order, is
`{id, role, severity, comment: {location, text}, action, [locations], text}` (`locations` for `wording` only). It is
written atomically; running the command again replaces it. There is no .md companion: the process record renders it.

The file is optional. `ara gate revise` re-checks it when it exists (`wording.check`, decision B4): it is refused when
paper.md changed after it was recorded (`response-final.json of <slug> is stale`), when it is not valid against the
final round's comments and the delta, when its fields differ from what `ara revise wording` gives for its entries
(`was changed after ara revise wording`), and when it exists after a round-2 `major`. Every such Problem's FIX names
`python3 -m ara revise wording <slug> <inbox path>`. Known limit: an entry's own `text` edited by hand is valid input,
so the re-check cannot tell it from a recorded one; the guard denies writes to the stored file.

### Revise state, the loop cap and the freeze (derived from files; `ara revise status`)
Nothing is stored: `revise.state` reads the run's files each time, so a new session resumes from them alone.
`ara revise status <slug> [--json]` prints `{round, decision, loops, next, paths}`; the plain form ends with a `next:`
line holding the command to run.
- **Loops (ruling D1).** `revisions` is the number of recorded `response-N.json` files (0 to 2); `frozen` is true once
  the round-2 decision is `major`. run.json `loops` is never written: it is an input of the research, plan and finalize
  approvals, so writing it would make them stale.
- **Transitions (ruling D2).** `round` is the current review round (2 once response-1 is recorded); `next` is one of:
  - `review`: the round is not decided (`ara review packet`, `record`, `decide`);
  - `respond`: round 1 `minor`/`major`, or round 2 `major`, with `review-N/paper.md` kept (decide writes it) and no
    response recorded: revise paper.md and run `ara revise respond <slug> <inbox file>`;
  - `start`: the same, but `review-N/paper.md` is missing (a round decided before decide kept it) or differs from the
    decided paper; `ara revise start` restores it (it is harmless to run at any time);
  - `integrity-2`: round 1 `accept`, round 2 `accept` or `minor` (with no response-2), or response-2 recorded
    (`ara integrity <slug> --final`); `done` once `integrity-2.json` is PASS for the current paper.md and its
    `baseline_sha256` is that of the current integrity-1.json; a response-2 recorded for another paper.md is
    `respond` again (record it for the edited paper);
  - `stopped`: a `reject` in any round ends the run.

  `revise start`, `delta` and `respond` refuse a round-2 `minor` or `accept` (FIX: `python3 -m ara integrity <slug>
  --final`). There is no round 3: `ara review record` refuses with `loop cap`, and once response-2 is recorded
  `ara revise start` refuses with `loop cap` too. `revise.final_copy` is the last reviewed `review-K/paper.md` once the
  final decision exists (round 1 `accept`, or any round-2 decision but `reject`), else none.
- **The freeze (ruling D3, `delta.freeze_problems`).** It compares the current paper with the last reviewed copy and
  applies to response-2 (`ara revise respond` refuses before anything else) and to every edit after the final
  decision, including gate-2 fixes after an `accept`. Sections match by position. References is left to the draft
  gate (it is rendered from the library and checked against the citations). So is the AI Use Disclosure while run.json
  `drafting` is true: rule 10 ties it word for word to `disclosure.statement`, which only the user changes, so a
  statement that gains a number passes. With `drafting: false` no gate compares it with run.json, so it is frozen like
  the body. Every frozen section must keep:
  - the same number of sections, and per section the same number of paragraphs;
  - per paragraph, the same sorted quote-link ids, the same set of cited works (each citation resolved to its DOI
    through `apa.cite_keys` over the included papers, so changing a narrative citation to a parenthetical one of the
    same work passes), the same multiset of `integrity.number_tokens`, and the method marker. The numbers of a marked
    paragraph that is a fresh `ara method` render are not compared: it states the run's data, and the draft gate
    demands the new render when run data changes after the decision, so freezing them would leave no passing edit.

  Wording, the title, section headings, citation form and layout may change. Number tokens are compared as written,
  so a format-only change to a number is refused too (`1,617` -> `1617`, or `five` -> `5`, which adds a token). Each
  break is one Problem per section, naming its first broken paragraph (`content is frozen: Satisfaction ¶1: quote
  links Q3, the reviewed paper Q1; ... (also ¶2)`); so two swapped paragraphs or a split one are refused even when the
  section's totals match. The FIX is `content is frozen after round 2 (ARCHITECTURE §7): change only wording, citation
  form and layout, and keep every number exactly as written; answer comments that need new claims or evidence as
  declined, with the reason`. Its limit: a new uncited sentence with no number inside a paragraph is not caught.

### sources/ (user PDFs, generated text)
The user puts PDFs in `sources/`; `ara corpus scan <slug>` never changes them. Files not ending in `.pdf` are skipped
and listed (`not a .pdf: <name>; rename it to end in .pdf`). Each PDF is identified by its text (R14, R15;
`ara/corpus_match.py`):
- Title first: a screened paper (a `search` row with a DOI that is not a duplicate) whose screening or library title,
  of at least 4 words, appears in the first 2 pages is the paper, when page 1 shows no DOI or that paper's own DOI.
  Titles and pages are compared alike: HTML tags and entities removed, `&` read as `and`, normalised as quotes are,
  then spaces around a hyphen or dash removed (`COVID- 19`); quote checks keep the quote normaliser unchanged. A page
  also matches with those spaces kept, so a title followed by a spaced dash (`Title – Journal`) is still found.
- Then DOI: with no title match, the first DOI on page 1 only. A screened paper's DOI there counts only when one of its
  titles (of any length) is also in the first 2 pages. A DOI the extractor ran into the next word
  (`10.1/abcReceived`) counts as the row's DOI it starts with.
- Unclear means nothing changes (R15): one title but another DOI on page 1 (`<name>: title matches <doi> but page 1
  shows <doi2>; not attached`), a screened paper's DOI without its title (`<name>: page 1 shows <doi>, a screened
  paper, but its title was not found; not attached`), or titles of several screened papers. No row, no text; the
  PDF is read and reported again on every scan.

A PDF of a screened paper is that row's full text (R13): `sources/<doi-slug>.txt` and its manifest entry are written,
screening.csv and PRISMA do not change, the row keeps its decision, and the report line reads `<name>: full text for
<doi>`. A second PDF of the same paper is reported, not attached. Any other PDF becomes a screening row with
`origin=corpus` and `file=<name>` in its note (undecided with a DOI, a duplicate of an earlier corpus row,
`NO_DOI`, or `OTHER` when it cannot be read), with its text in `<doi-slug>.txt` or `<pdf-stem>.txt`.
Re-scans skip a PDF bound to a screened paper's text in the manifest, and every corpus row a scan wrote (undecided,
`NO_DOI` or duplicate, with exactly the note the scan writes) is identified again from its trusted text, or from the
PDF when it is a duplicate or its text file is gone (a text that exists but fails its hash is never re-read). It is
removed when its PDF is now full text or unclear, and replaced when it reads as another DOI; a row
the user decided or whose note was changed stays. Text an earlier scan wrote under a name the PDF no longer has is
deleted with its manifest entry (only a `.txt` in `sources/` still equal to its recorded hash), and the report names
it. The summary counts the earlier rows removed and those replaced in place. The other rows keep their exact bytes, so
removing appended rows gives
back screening.csv as it was before them. Every write goes through a temporary file (`os.replace`).

### sources/manifest.json (generated)
A JSON list of `{pdf, pdf_sha256, txt, txt_sha256}`, one entry per text file, sorted by `txt`. Written only by
`ara corpus scan` when it writes `sources/<doi-slug>.txt` (or `<pdf-stem>.txt`) from a PDF, or when a re-scan finds an
existing text equal to a fresh extraction. A re-scan removes the entries of a PDF that is now full text for a
screened paper under another name. A text file without an entry is never used to check a quote; full text of a
`search` row is checked exactly as a corpus row's.

### approvals/<name>.json
Name is `research-plan`, `research`, `plan` or `finalize`; `stage` holds that name.
`{stage, approved_by: "human", ts, note, run_sha256, inputs: {file: sha256}, rechecked, rechecked_at, head_sha}` written
only by
`scripts/stage.sh approve` or `reapprove`, after the matching gate passed in strict mode (R28: `ARA_STRICT=1`,
ARA_FIXTURES unset, the workspace pinned). `inputs` covers `run.json`, `rq-brief.md` (research-plan) and also
`screening.csv`, `prisma.json`, `matrix.csv`, `quotes.csv`, `brief.md` (research), plus `outline.md` (plan); the gates
refuse an approval whose inputs changed (the plan gate checks the research approval this way). A finalize approval
(milestone 7, decision D1) covers the plan inputs plus `paper.md`, `provenance.jsonl`, `integrity-1.json`,
`integrity-2.json`, `review-1/decision.json`, `review-2/decision.json`, `response-1.json`, `response-2.json`,
`delta-1.json`, `delta-2.json`, `response-final.json` and `title-page.json`; it leaves out `cost.jsonl` (appended every
session), `approvals/`, `inbox/` and checker notes. stage.sh records `""` for a missing file. A recorded `""`, or an
absent key, stays current only for an optional input whose file is still missing (`run.OPTIONAL_INPUTS`, D2:
`review-2/decision.json`, `response-1.json`, `response-2.json`, `delta-1.json`, `delta-2.json`, `response-final.json`,
`title-page.json`, which exist only on some paths; B5: a finalize approval made before `response-final.json` was an
input stays current while the run has none); a required input recorded `""` or absent (a pre-M7 approval lacks
`paper.md`) is stale.
`rechecked` is `true` when `python3 -m ara recheck` re-fetched every included reference from Crossref
(and abstract evidence from OpenAlex) in the same strict environment and found no difference (research, finalize);
`rechecked_at` is that UTC time. A research-plan approval has no included DOIs to recheck: `rechecked: false`,
`rechecked_at: null`. `head_sha` is the commit whose code ran the approval (ara/ and templates/ are copied from it;
`null` outside a git checkout, where the human must always answer at the terminal); the next approval lists the code
commits `head_sha..HEAD`, and asks at the terminal
even with `--yes` when the last approval has no `head_sha` (made before the check existed) or that commit is
gone or not behind HEAD (history rewritten), or when more than 5000 commits follow it (then the list comes from
`git log head_sha..HEAD` over the code folders, run after `git fsck` passed). Commits behind `head_sha` are never listed
again. Before writing, stage.sh also refuses when scripts/ or kernel/ differ from HEAD (uncommitted, untracked and
ignored
files elsewhere are only listed as warnings, since they cannot reach the approval's copy of the code) and asks the human
to confirm every earlier approval of the run, listed with its
`rechecked` state (`--yes` confirms without a terminal). `reapprove` moves the old file
to `approvals/history/<name>-<UTC time>.json`.
stage.sh writes the file with mktemp (mode 0600) and records it in the approval ledger (below) before moving it into
place. Every gate (`_approval_problem` in ara/gates.py) also checks that the ledger records the approval's exact bytes,
hashing the same bytes it parses; an approval that is not in the ledger, or differs from it, is refused, however
correct its hashes. approve and reapprove refuse while any earlier approval of the run is not in the ledger (L7), and
take the commit-list anchor (`head_sha`) only from recorded approvals.

### Approval ledger (outside the repository; written only by `scripts/stage.sh`)
Path: `<home>/.local/share/ara/approvals/<ws-id>/<slug>/<name>.json`. `<home>` comes from the password database
(`pwd.getpwuid(os.getuid()).pw_dir`), never `HOME` or `XDG_*`. `<ws-id>` is the sha-256 of the workspace realpath
(`os.fsencode(os.path.realpath(...))` in ara, `printf '%s' "$(cd "$WS" && pwd -P)"` in stage.sh), so two workspaces
with the same slug get separate entries and a symlinked spelling of the workspace gets the same key. A moved or
renamed workspace reads as not recorded until the user runs `stage.sh adopt <slug>`.
Entry (L1): `{"sha256": <hex of the approval file's bytes>, "slug", "name", "ts": "YYYY-MM-DDTHH:MM:SSZ",
"workspace": <workspace realpath>}`. The reader (`ara/ledger.py`) trusts `sha256`, `slug`, `name` and `workspace`,
which must all match; `ts` is for people and never read. A missing, non-regular or unreadable entry, JSON that is not
one object, or any wrong field is a Problem. In production an entry that resolves inside the repo or the workspace
is refused (L4.2), and a missing password entry is a Problem (fail closed).
History: reapprove, and adopt of an entry that differs, first move the old entry to `<slug>/history/` (reapprove under
the archived approval's basename, adopt as `<name>-<UTC stamp>.json`). Lock: `<slug>/.lock`, a folder made with mkdir
and removed by the EXIT trap only by the process that took it; a held lock is a refusal whose FIX names the lock.
Order (L6): the approval goes to a temp file, the lock is taken, the entry is written (temp file, then mv), the old
approval is archived, and the approval moves into place last, so a crash leaves it missing or unrecorded.
adopt (L8) lists the run's approvals with their ledger state, asks at the terminal (`--yes` does not apply), and
records only the bytes it showed. Writer: stage.sh (bash and jq) only; ara has a reader and no writer.
Seams (tests only): under `ARA_TEST_MODE=1` (stage.sh and ara) or `ARA_FIXTURES` (ara), the base is
`abspath(ARA_LEDGER_DIR)` if set, else `<workspace realpath>/.ara-ledger`. The guard denies setting any of them.

### title-page.json (optional, written by the main agent with the user's own values)
`{"author": "A. Student", "course": "PSY 101: Research Methods"}`: only the keys `author`, `affiliation`, `course`,
`instructor` and `date` (decision D4), each a string of 1 to 200 characters on one line with no control characters.
The APA 7 student title page prints the title (paper.md's `# ` line), then these values; a missing key prints its
placeholder (`[Author name]`, `[Department, University]`, `[Course number and name]`, `[Instructor name]`,
`[Due date]`) and `ara gate finalize` prints a `WARNING` line naming it, which is not a Problem (an anonymous submission
is legitimate). An invalid file is a Problem of `ara gate finalize`. The values come only from the user: they never go
in run.json, which is an input of the research and plan approvals. It is an optional finalize approval input.

### paper-final.md, paper.docx and export.json (written only by `ara export`)
`ara export <slug>` writes them after the user's finalize approval (decisions D5, F3/D6), in this order, after removing
`export.json`, so a failed export never leaves a manifest:
- `paper-final.md`: the clean Markdown export (`export.markdown(slug, False)`): the title page lines, the body with
  every comment stripped, the AI use disclosure from run.json and the references regenerated by the code of `ara apa`;
- `paper.docx`: written through Pandoc with `templates/apa-reference.docx` from the DOCX variant of the same Markdown;
  without a usable Pandoc (missing, or older than 2.9) an earlier `paper.docx` is removed, since it would be stale;
- `process-record.md` (below);
- `export.json`, last, and only when paper.md and `approvals/finalize.json` still have the sha-256 read before the
  checks: otherwise the export stops with `paper.md changed while ara export ran` or `approvals/finalize.json changed
  while ara export ran` (C6), so the outputs all come from one paper and one approval:
  `{"ts": "2026-12-08T10:00:00Z", "approval_sha256": "<sha of approvals/finalize.json>", "paper_sha256": "<sha>",
  "format": "docx", "pandoc": "3.1.3", "files": {"paper-final.md": "<sha>", "paper.docx": "<sha>",
  "process-record.md": "<sha>"}}`. `format` is `markdown` and `pandoc` null when Pandoc was not used, and `files` then
  has no `paper.docx`.

`ara gate finalize <slug> --exported` (the stage-finalize verification) checks that `export.json` has exactly these
keys, that `approval_sha256` is the current `approvals/finalize.json`, that `paper_sha256` is the current paper.md, that
every listed file has its sha-256, and that no `paper.docx` the export did not list exists. A reapproval or an edit
after the export needs `python3 -m ara export <slug>` again, which replaces every output.

### process-record.md (written only by `ara export`, rendered by `ara/record.py`)
What happened in the run, for a supervisor (decisions F2, F6/D9). It is rendered from the run's files only: no clock
and no model, so the same files give the same bytes. Headings, in order:
- `# Process record: <title>` (paper.md's `# ` line), then one line: run, topic, paper type, and `approved for export
  at <finalize ts>`;
- `## Stages`: a table of Stage, Result (the feature state in plain words; the `finalize` row always reads `exported
  now`, because `ara export` is the only caller), Check now (PASS or FAIL when rendered, `gate finalize` in its
  non-exported form for that row; export refuses unless every stage check passes) and Approval (each approval given in
  that stage, with its time and note, or
  `no approval at this stage`);
- `## Approvals`: a table of Approval, Given at, Note and Rechecked against Crossref; earlier approvals from
  `approvals/history/` come first, marked `replaced`;
- `## Integrity checks`: `Gate 1: <verdict>` and `Gate 2: <verdict>`, a table of each check id with passed or failed per
  gate, and `Regressions since gate 1: <ids or none>`;
- `## Peer review`: per decided round, `Round N: <decision label>` with the floor, a reviewer x criterion score table
  and
  the comment counts (major, minor);
- `## Revisions`: per round that asked for a revision, responses changed and declined and the delta's changed, added and
  removed paragraphs; `Round N: no response was recorded.` when there is no response-N, or `No revision was recorded.`;
- `## Comments answered in wording`: from response-final.json, `- **<id>** (<severity>) <location>: <text>` with the
  sub-line `  - Changed in wording at <locations>: <note>` for each final-round comment answered in wording, in comment
  order (`record.answered_in_wording`), or `None.`; with no response-final.json, `No wording pass was recorded per
  comment.`;
- `## Comments not answered (known limits)`: an intro line, then `- **<id>** (<severity>) <location>: <text>` for every
  final-round comment that no recorded response and no wording pass answered (`record.unanswered`: the round-2
  comments after a round-2 accept or minor, less those answered in wording; none after a response-2), each with the
  sub-line `  - Reason: <reason>` when response-final.json gives one, or `None.`. The intro is `response-final.json
  records the wording-only pass: the comments below were not answered in it.`, or, with no response-final.json, the
  F2 line saying the wording-only pass is not recorded per comment;
- `## Who wrote what`: a table of Section, Last written by (`AI` or `the author`), Words and Recorded at, from the
  latest
  provenance.jsonl line of each section;
- `## What was read`: full text, abstract only and title only counts of the included papers (matrix.csv
  `evidence_from`), and the PRISMA counts from screening.csv;
- `## Model use`: a table of Measured at, Turns and Tokens per cost.jsonl line (read by `cost.read_lines`, as the cap
  is), then `Run total: <n> tokens (the latest measure of each session, added up), against a token cap of <cap>.`,
  the total the cap is checked against (`cost.run_total`: the latest line of each distinct sessions list, added up);
  or `No token measure was recorded.`;
- `## AI use disclosure`: run.json `disclosure.statement`, verbatim on one line inside a fenced code block with the info
  string `text`, fenced by backticks one longer than its longest backtick run (at least 3), so nothing in it renders;
- `## Export`: the format line `ara export` passes.

Text taken from files has control characters removed and `\`, `[`, `]`, `!` and `<` escaped, so no link or image
renders, no HTML tag or comment can open and no backslash in the text cancels an escape; `|` is also escaped in table
cells. The fenced disclosure is the one exception: it is shown as written. No sha256 appears.

### cost.jsonl
Token meter lines from `python3 -m ara cost` (avatar, task = run slug, sessions, turns, minutes, tokens, models), one
appended per call. Two forms, exactly one of them per call (both or neither is a usage error, exit 2, printed with
the cost usage `ara cost <slug> --session | ara cost <slug> <transcript>...`):
- `ara cost <slug> --session` measures one file: the newest `*.jsonl` (by mtime, then name) directly in
  `<CLAUDE_CONFIG_DIR, else <home>/.claude>/projects/<encoded cwd>`, where every character of the cwd outside
  `[A-Za-z0-9]` becomes `-` (the cwd as given, then its realpath). Sub-agent transcripts in subfolders are not read.
  No transcript found is a Problem (exit 1). `ARA_TRANSCRIPT_DIR` replaces the folder only while `ARA_FIXTURES` is
  set (tests); the guard denies setting it, `CLAUDE_CONFIG_DIR` and `ARA_FIXTURES` (academic-env-override). A
  `CLAUDE_CONFIG_DIR` set in the user's own shell still wins.
- `ara cost <slug> <transcript>...` measures the files given.

Outside `ARA_FIXTURES`, `<home>` is the password database's home folder (`pwd.getpwuid(os.getuid()).pw_dir`), not
`HOME`; a user with no password entry gets a Problem, and /paper reports it and goes on (the meter is advisory). Every
transcript of both forms must be a regular `.jsonl` file whose realpath's parent folder is the realpath of one of the
candidate folders above, so macOS `/var` and `/private/var` and a symlinked `~/.claude` both work. Anything else is
refused with `<path> is not one of this project's Claude Code transcripts`: a file made elsewhere, a sub-agent
transcript in a subfolder, or a symlink in the folder that points out of it. Under `ARA_FIXTURES` paths are taken as
given (tests, the golden run). Two refusals err on the safe side: an explicit path spelled in a different letter case
is refused, and a cwd long enough that Claude Code shortens its folder name is not metered (both forms refuse, the
Problem names the folder looked for, and the run goes on).

The cap is per run, across sessions: the run total is the latest line for each distinct `sessions` list, added up.
Lines without sessions each count on their own (a `sessions` that is missing, not a list of strings, or empty), and
malformed lines are skipped. After appending its line, `ara cost` prints
`COST: <run total> / <token_cap> tokens (<pct>%). This session: <this line's total>.` and exits 0 under 80% of
`token_cap`, 1 from 80%, 2 at the cap. Two cases overcount, so the meter stops early, never late: explicit transcript
lists that overlap a session are counted twice, and a transcript with no session ids, measured again, adds a new line
that counts on its own.

The file is write-protected: the guard denies Write/Edit of `runs/*/cost.jsonl` (academic-cost-write) and shell writes,
truncation and deletes of it (academic-cost-shell); only a single bare `python3 -m ara` command appends. The guard also
denies writes into `~/.claude/projects/` (academic-transcripts-write/-shell), so the agent cannot plant a transcript
there. The run total is a budget aid, not a tamper-proof control; the remaining residuals are in docs/SECURITY.md
(Runaway cost).

## 2. Conventions
- IDs: DOI for sources (lowercase), `Qn` for quotes, slug for runs. Timestamps ISO 8601 UTC.
- JSON with 2-space indent and a trailing newline; CSV with a header row, UTF-8, RFC 4180 quoting.
- Generated files carry no hand edits; their generator is named in this doc.

## 3. Ownership & tenancy
| Record | Written by | Agent may write? |
|---|---|---|
| library/refs.json | `ara add`, `ara title` | Only through `ara` (guard) |
| run.json | `ara run` commands | Only through `ara` (guard) |
| approvals/ | `scripts/stage.sh approve` / `reapprove` (human) | No (guard) |
| feature_list.json (per run) | `ara run new` creates it; `scripts/verify-feature.sh` sets state | No: Edit/Write and shell writes are denied (academic-run-features-write/-shell); the agent runs verify-feature.sh |
| sources/*.pdf (user corpus) | User | No (read-only) |
| sources/*.txt, sources/manifest.json | `ara corpus scan` only | No: every file in sources/ is denied to Edit/Write and shell writes (guard) |
| user drafts (`drafts/`) | User | No (read-only) |
| title-page.json | Agent, with only the values the user typed | Yes |
| paper-final.md, paper.docx, process-record.md, export.json | `ara export` only | Only through `ara export` |
| all other run artifacts | Agent | Yes, inside `workspace/runs/<slug>/` only |
Single local user in v1; no tenancy. The hosted app will add an owner column to every record (design round).

## 4. Indexes & constraints
- DOI unique in the library; quote ids unique per run; one approval per name (`reapprove` keeps the earlier ones
  in `approvals/history/`).
- Every DOI in screening (included), matrix, quotes and paper must exist in the library.
- `prisma.json` totals must equal screening.csv counts (checked by the research gate).

## 5. Migrations
`schema` field in run.json and the library; `ara migrate` upgrades old files with a backup copy; tests cover each
version step.

## 6. Seed data
- `tests/fixtures/`: canned OpenAlex/Crossref responses, small text PDFs with known content.
- `tests/fixtures/golden_run.py`: builds one complete run, intake to export, that passes every gate; mutations of
  it must fail (`tests/py/test_golden_run.py`, `make golden`).
- No real user data in fixtures; example runs use open-access (CC BY) sources only.

## 7. Sensitive data
- User drafts and unpublished research: stay in `workspace/` on the user's machine; sent only to the model
  (Claude) as part of the session. Never committed (gitignored, plus a guard on `git add workspace`).
- Copyrighted full text (PDFs, extracted text): local only, never committed, never copied into examples.
- No passwords, payments or keys in v1.

## 8. Backups & recovery
- The user's workspace is theirs to back up; `ara export-run <slug>` zips a run for archiving.
- Generated files can be rebuilt from inputs (raw searches, library, quotes); `ara rebuild <slug>` re-runs generators.

## Decisions & rationale
- Files over a database: portable, inspectable, diffable; enough for a single local user.
- Library shared across runs: verifying a DOI once serves every paper.
- Human-only approvals as files: simple, auditable, and guardable by path.
