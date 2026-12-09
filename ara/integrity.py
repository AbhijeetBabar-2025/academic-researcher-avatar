"""Integrity gates 1 and 2: nine deterministic checks of paper.md against the library, quotes.csv and the stored
sources.

run_checks(slug) builds the report (integrity-N.json shape plus `inputs`); write(slug, report, n) writes
integrity-N.json, integrity-N.md and a line of integrity-N.history.jsonl (names(n)); gate(slug) is `ara gate integrity`
and gate(slug, 2) the gate-2 part of `ara gate revise` (ara/gate2.py). pairs(slug) is what the
integrity-checker sub-agent reads; store_notes(slug, notes) keeps its judgements in checker_notes, which are advisory
and never change the verdict."""
import csv
import datetime
import hashlib
import json
import os
import re

from ara import apa, citecheck, evidence, gates, ledger, library, method, outline, paper, paths, run, screening
from ara.util import Problem, write_atomic

CHECKS = [
    ("REF_VERIFIED", "References come from verified library metadata"),
    ("CITE_MATCHES_REF", "In-text citations resolve to a References entry"),
    ("REF_CITED", "References are cited in the body"),
    ("QUOTE_IN_SOURCE", "Quotes are found in the stored source text"),
    ("NUMBER_IN_QUOTE", "Numbers appear in a linked quote"),
    ("PARAGRAPH_CITED", "Body paragraphs cite a source and link its quote"),
    ("GAPS_RESOLVED", "No material gap tags remain"),
    ("RETRACTED_SOURCE", "No cited source is retracted"),
    ("DISCLOSURE_PRESENT", "The AI use disclosure is present"),
]


def names(n=1):
    """(report, markdown, history) file names of integrity gate n."""
    return "integrity-%d.json" % n, "integrity-%d.md" % n, "integrity-%d.history.jsonl" % n


REPORT, REPORT_MD, HISTORY = names(1)
STOP_AFTER = 3
JUDGEMENTS = ("supported", "partial", "unsupported")
NOTE_KEYS = ("location", "judgement", "note")
INPUT_FILES = ["quotes.csv", "outline.md", "screening.csv"]
INLINE_MIN_WORDS = 3
INLINE = re.compile(r'"([^"]+)"|“([^”]+)”')
GAP_ANY = re.compile(r"\[\s*material\s+gap", re.I)
_LOCATOR = r",\s*(?i:pp?|paras?|chaps?|ch|secs?|figs?|tables?|ll?)\.?\s*\d+(?:\s*[-\u2013]\s*\d+)?\s*"
LOCATOR = re.compile(_LOCATOR + "$")
NARR_FULL = re.compile(citecheck.NARR.pattern + "(?:%s)?\\)?" % _LOCATOR)
CITE_PART = re.compile(r"^((?:(?:e\.g\.|i\.e\.|see also|see|cf\.),?\s+)?(.+?),\s*(%s))(.*)$" % citecheck._YEARS)
OPERATORS = re.compile("[=<>\u2264\u2265\u00b1]+")
NAME = re.compile(r"^[^\W\d_]+-?\d+(?:-[^\W\d_]+)*$")
FIRST_NUMBER = re.compile(r"[.,]?\d")
_STRIP = "()[]{}<>\"'*_“”‘’"
_LETTER = re.compile(r"[^\W\d_]")
_COMMENT = re.compile(r"<!--.*?-->", re.S)
GAP_FIX = ("resolve the gap in one of two ways, both needing the user's reapproval in their own terminal (stop and ask "
           "the user): back the claim with new evidence (search, screen, quote, the user reapproves research, update "
           "the outline, the user reapproves the plan, then redraft), or drop the claim from the outline (the user "
           "reapproves the plan, then redraft)")


def _sha_file(path):
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return None


def _sha_record(rec):
    return hashlib.sha256(json.dumps(rec, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def inputs(slug, cited=None):
    """sha-256 of quotes.csv, outline.md, screening.csv and of each cited DOI's library record (keys sorted)."""
    d = paths.run_dir(slug)
    out = {n: _sha_file(os.path.join(d, n)) for n in INPUT_FILES}
    if cited is None:
        try:
            cited = paper.cited_dois(slug)
        except Problem:
            cited = []  # the draft gate reports it
    lib = library.by_doi(library.load())
    out["library"] = {doi: (_sha_record(lib[doi]) if doi in lib else None) for doi in sorted(cited)}
    return out


def _quotes(slug):
    """quotes.csv id -> (normalised DOI, quote text)."""
    path = os.path.join(paths.run_dir(slug), "quotes.csv")
    if not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8", newline="") as f:
        return {(r.get("id") or "").strip(): (library.norm_doi(r.get("doi") or ""), r.get("quote") or "")
                for r in csv.DictReader(f)}


def _cite_part(part):
    """What is left of one ';' part of a parenthetical once its citation is removed: '' for a citation (with at most a
    page locator after the year), the text after the year for a citation followed by more (Smith, 2020, 63% of
    managers), the part itself when it is no citation (n = 1,500)."""
    m = CITE_PART.match(part.strip())
    if not m or not _LETTER.match(m.group(2).strip()[:1] or "0"):
        return part
    rest = m.group(4)
    return "" if not rest.strip() or LOCATOR.match(rest) else rest


def _strip_citations(text):
    """text without narrative citations (Smith (2020, p. 4)), the citation parts of parentheticals (other parts and
    text after a year, other than a page locator, are kept), DOIs and gap tags."""
    def paren(m):
        kept = [k for k in (_cite_part(x) for x in m.group(1).split(";")) if k.strip()]
        return "(%s)" % "; ".join(kept) if kept else " "
    text = outline.GAP_CASE.sub(" ", outline.GAP.sub(" ", text))
    text = NARR_FULL.sub(" ", text)
    text = citecheck.PAREN.sub(paren, text)
    return citecheck.DOI_RE.sub(" ", text)


def number_tokens(text):
    """Number tokens of prose (normalised as quotes are): whitespace-separated runs holding a digit, split at '=', '<',
    '>', the signs and '±', outer brackets, quotation marks and end punctuation removed, a unit or percent glued to
    them kept (47%, 3.5-point, 1,200). A name is not a number: letters, an optional '-', digits, optional '-word's
    (COVID-19, Q3, H1, Study2, CO2, pre-2020). Any other run with a letter before its first digit is read from that
    digit (n=1,200 -> 1,200, p<.001 -> .001, US$4,000 -> 4,000). Citations are removed first."""
    out = []
    for run_ in evidence.normalise(_strip_citations(text)).split():
        for chunk in OPERATORS.split(run_):
            prev = None
            while chunk != prev:
                prev = chunk
                chunk = chunk.strip(_STRIP).rstrip(".,;:!?").lstrip("$\u00a3\u20ac~\u2248")
            if not chunk or not any(c.isdigit() for c in chunk) or NAME.match(chunk):
                continue
            if _LETTER.match(chunk):
                chunk = chunk[FIRST_NUMBER.search(chunk).start():]
            out.append(chunk)
    return out


def unquoted_numbers(text, quotes):
    """The number tokens of text that no quote holds, matched on the quote boundary rules (evidence.pattern)."""
    marked = [evidence.normalise_marked(q) for q in quotes]
    return [t for t in number_tokens(text) if not any(evidence.pattern(t).search(q) for q in marked)]


def inline_quotations(text):
    """Text inside "..." or curly quotes of at least INLINE_MIN_WORDS words (a line break inside is a space). One ','
    or '.' just before the closing mark is dropped: APA puts the citing sentence's comma or period there."""
    out = []
    for m in INLINE.finditer(text):
        q = " ".join((m.group(1) or m.group(2)).split())
        if q[-1:] in (",", "."):
            q = q[:-1].rstrip()
        if len(evidence.normalise(q).split()) >= INLINE_MIN_WORDS:
            out.append(q)
    return out


class _Report(object):
    def __init__(self):
        self.counts = dict((cid, [0, 0]) for cid, _ in CHECKS)
        self.failures = []

    def ok(self, check, n=1):
        self.counts[check][0] += n

    def fail(self, check, location, what, why, fix):
        self.counts[check][1] += 1
        self.failures.append({"check": check, "location": location, "what": what, "why": why, "fix": fix})


def _paragraphs(doc, names=None):
    """(section, 1-based index, paragraph) of body sections (or of the sections named, normalised)."""
    for s in doc.sections:
        k = paper.norm(s.name)
        if k in paper.NOT_BODY or (names is not None and k not in names):
            continue
        for i, p in enumerate(s.paragraphs, start=1):
            yield s, i, p


def _where(s, i):
    return "%s ¶%d" % (s.name, i)


def _references(r, slug, text, idx, sfx, cited):
    _, entries = citecheck.split_references(text)
    if entries is None:
        r.fail("REF_VERIFIED", paper.REFERENCES, "paper.md has no '## References' section",
               "every cited source must be listed from verified metadata",
               "add '## References' with the output of: python3 -m ara refs %s --paper" % slug)
        return
    reject = gates.reject_fixtures()
    for n, e in enumerate(entries, start=1):
        at = "References line %d" % n
        ds = [library.norm_doi(x) for x in citecheck.DOI_RE.findall(e)]
        rec = idx.get(ds[0]) if ds else None
        if not ds:
            r.fail("REF_VERIFIED", at, "reference without a DOI: %.70s" % e,
                   "every reference must trace to verified library metadata",
                   "replace it with a line from: python3 -m ara refs %s --paper" % slug)
        elif rec is None:
            r.fail("REF_VERIFIED", at, "DOI %s is not in the verified library" % ds[0],
                   "an unverified DOI may be invented or mistyped", "run python3 -m ara add %s; %s"
                   % (ds[0], library.ALIAS_HINT))
        elif reject and rec.get("source") == "fixture":
            r.fail("REF_VERIFIED", at, "the library record of %s came from a test fixture" % ds[0],
                   "ARA_FIXTURES answers from a local file, so this record was never checked with Crossref",
                   "run: python3 -m ara add %s  (without ARA_FIXTURES)" % ds[0])
        else:
            want = apa.reference(rec, sfx.get(rec["doi"], ""))
            if re.sub(r"\s+", " ", e).strip() != want:
                r.fail("REF_VERIFIED", at, "reference for %s differs from APA-7 of its verified record" % rec["doi"],
                       "hand-typed references drift from the real record (authors, year, suffix, pages)",
                       "replace the line with: %s" % want)
            else:
                r.ok("REF_VERIFIED")
        if not ds:
            continue
        if ds[0] in cited:
            r.ok("REF_CITED")
        else:
            r.fail("REF_CITED", at, "reference %s is never cited in the body" % ds[0],
                   "APA requires every reference to be cited",
                   "cite it in the paragraph its evidence supports (python3 -m ara cite --run %s %s), or remove "
                   "the line" % (slug, ds[0]))


def run_checks(slug):
    """The integrity report of a run: {verdict, ts, paper_sha256, inputs, checks, failures, checker_notes}."""
    doc = paper.read(slug)
    with open(paper.path(slug), encoding="utf-8-sig") as f:
        text = f.read()
    o = outline.read(slug)
    manifest = run.load(slug)
    included = screening.included_dois(slug)
    idx = library.by_doi(library.load())
    inc_recs = [idx[x] for x in included if x in idx]
    sfx = apa.suffixes(inc_recs)
    keys = apa.cite_keys(inc_recs)
    fams = {k[0] for k in keys}
    cited = {keys[c] for c in citecheck.body_citations(doc.body_text(), fams) if c in keys}
    quotes = _quotes(slug)
    r = _Report()

    _references(r, slug, text, idx, sfx, cited)
    _, entries = citecheck.split_references(text)
    ref_dois = set()
    for e in entries or []:
        ds = citecheck.DOI_RE.findall(e)
        if ds:
            ref_dois.add(library.norm_doi(ds[0]))

    for s, i, p in _paragraphs(doc):
        for fam, yr in sorted(citecheck.body_citations(p.text, fams)):
            label = "(%s, %s)" % (fam.title(), yr)
            if (fam, yr) not in keys:
                r.fail("CITE_MATCHES_REF", _where(s, i), "in-text citation %s matches no included paper" % label,
                       "every in-text citation must resolve to one References entry (a/b suffixes over the "
                       "included papers)",
                       "fix the name or year with: python3 -m ara cite --run %s <doi>, or remove the citation" % slug)
            elif keys[(fam, yr)] not in ref_dois:
                r.fail("CITE_MATCHES_REF", _where(s, i), "in-text citation %s has no References entry" % label,
                       "APA requires every in-text citation to appear in the reference list",
                       "replace References with the output of: python3 -m ara refs %s --paper" % slug)
            else:
                r.ok("CITE_MATCHES_REF")

    # QUOTE_IN_SOURCE: linked quotes against the stored text, inline quotations against the linked quotes
    first_link = {}
    for s, i, p in _paragraphs(doc):
        for q in p.links:
            first_link.setdefault(q, _where(s, i))
    bad = {}
    for prob in evidence.check_quotes(slug):
        m = re.search(r"\bquote (Q\d+)\b", prob.what)
        if not m:
            r.fail("QUOTE_IN_SOURCE", "quotes.csv", prob.what, prob.why, prob.fix)
        elif m.group(1) in first_link:
            bad.setdefault(m.group(1), prob)
    for q in sorted(first_link, key=lambda x: int(x[1:])):
        if q not in quotes:
            r.fail("QUOTE_IN_SOURCE", first_link[q], "linked quote %s is not in quotes.csv" % q,
                   "a quote link must name a quote that was checked against its source",
                   "link an existing quote id of quotes.csv")
        elif q in bad:
            r.fail("QUOTE_IN_SOURCE", first_link[q], bad[q].what, bad[q].why, bad[q].fix)
        else:
            r.ok("QUOTE_IN_SOURCE")
    for s, i, p in _paragraphs(doc):
        linked = [quotes[q][1] for q in p.links if q in quotes]
        for iq in inline_quotations(p.text):
            rx = evidence.pattern(evidence.normalise_marked(iq))
            if any(rx.search(evidence.normalise_marked(t)) for t in linked):
                r.ok("QUOTE_IN_SOURCE")
                continue
            words = evidence.normalise(iq).split()
            best = max([evidence.closest(words, evidence.normalise(t)) for t in linked] or [("", 0.0)],
                       key=lambda x: x[1])
            fix = ("quote the words exactly as the linked quote has them, or paraphrase without quotation marks; "
                   "closest passage (ratio %.2f): \"%s\"" % (best[1], best[0]) if linked else
                   "link the quote these words come from (<!-- q:Qn --> after the paragraph), or paraphrase without "
                   "quotation marks")
            r.fail("QUOTE_IN_SOURCE", _where(s, i), "inline quotation \"%s\" is not in a quote linked to its "
                   "paragraph" % evidence.normalise(iq),
                   "words in quotation marks claim to be the source's own words; they must match a verified quote",
                   fix)

    planned = [paper.norm(x.name) for x in o.sections]
    for s, i, p in _paragraphs(doc, set(planned)):
        if method.is_current(slug, p):
            continue  # the method paragraph's numbers come from the run data it equals
        linked = [quotes[q][1] for q in p.links if q in quotes]
        tokens = number_tokens(p.text)
        missing = unquoted_numbers(p.text, linked)
        r.ok("NUMBER_IN_QUOTE", len(tokens) - len(missing))
        for t in missing:
            r.fail("NUMBER_IN_QUOTE", _where(s, i),
                   "the number %s is in no quote linked to its paragraph" % t if linked else
                   "the number %s is in a paragraph with no quote link" % t,
                   "every number in the prose must come from a verified quote, or it may be invented or misread",
                   "use the number exactly as a linked quote gives it (same unit, same form), link the quote it comes "
                   "from, or remove it; spelled-out numbers are not checked")

    middle = set(planned[1:-1])
    for s, i, p in _paragraphs(doc, middle):
        if method.is_current(slug, p):
            continue  # the method paragraph cites no source: it states the run's own data
        cites = citecheck.body_citations(p.text, fams)
        dois = {keys[c] for c in cites if c in keys}
        if cites and any(q in quotes and quotes[q][0] in dois for q in p.links):
            r.ok("PARAGRAPH_CITED")
        else:
            r.fail("PARAGRAPH_CITED", _where(s, i),
                   "paragraph has no in-text citation" if not cites else
                   "paragraph links no quote from a paper it cites",
                   "in the body sections every paragraph rests on a cited source and shows its verbatim quote",
                   "cite a paper and link its quote (python3 -m ara cite --run %s <doi>, then <!-- q:Qn -->), or fold "
                   "the paragraph into another" % slug)

    for s in doc.sections:
        for i, p in enumerate(s.paragraphs, start=1):
            for m in GAP_ANY.finditer(p.text):
                end = p.text.find("]", m.start())
                tag = p.text[m.start():end + 1 if end >= 0 else None]
                r.fail("GAPS_RESOLVED", _where(s, i), "gap tag %s remains" % tag,
                       "a draft with an unresolved material gap does not reach review (the user's decision)", GAP_FIX)
    hidden = [(text.count("\n", 0, m.start()) + 1, m.group(0)) for m in _COMMENT.finditer(text)]
    hidden += [(n, ln) for n, ln in enumerate(text.split("\n"), start=1) if ln.lstrip().startswith("#")]
    for n, chunk in sorted(hidden):
        if GAP_ANY.search(chunk):
            r.fail("GAPS_RESOLVED", "paper.md line %d" % n, "a gap tag remains in a comment or heading",
                   "a draft with an unresolved material gap does not reach review (the user's decision)", GAP_FIX)
    if not r.counts["GAPS_RESOLVED"][1]:
        r.ok("GAPS_RESOLVED")

    for doi in sorted(cited | ref_dois):
        rec = idx.get(doi)
        if rec is not None and rec.get("retracted") is True:
            r.fail("RETRACTED_SOURCE", "References", "cited source %s is retracted" % doi,
                   "a retracted paper cannot support a claim",
                   "remove its citations and quote links and cite another paper; new evidence needs the user's "
                   "reapproval of research (stop and ask the user)")
        elif rec is not None:
            r.ok("RETRACTED_SOURCE")

    dis = gates.disclosure_problems(doc, manifest)
    for prob in dis:
        r.fail("DISCLOSURE_PRESENT", paper.DISCLOSURE, prob.what, prob.why, prob.fix)
    if not dis:
        r.ok("DISCLOSURE_PRESENT")

    checks = [{"id": cid, "name": name, "passed": r.counts[cid][0], "failed": r.counts[cid][1]} for cid, name in CHECKS]
    order = [cid for cid, _ in CHECKS]
    failures = sorted(r.failures, key=lambda f: order.index(f["check"]))
    return {"verdict": "PASS" if not failures else "FAIL",
            "ts": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "paper_sha256": _sha_file(paper.path(slug)), "inputs": inputs(slug, sorted(cited)),
            "checks": checks, "failures": failures, "checker_notes": []}


def _sentence(s):
    s = s.strip()
    return s if s.endswith((".", "!", "?")) else s + "."


def markdown(report):
    out = ["**Verdict: %s**" % report["verdict"], "", "| Check | Passed | Failed |", "|---|---|---|"]
    out += ["| %s | %d | %d |" % (c["id"], c["passed"], c["failed"]) for c in report["checks"]]
    if "regressions" in report:  # gate 2
        out += ["", "## Regressions since gate 1", ""] + (["- %s" % c for c in report["regressions"]] or ["None."])
    out += ["", "## Failures", ""]
    out += ["- **%s** %s: %s %s %s" % (f["check"], f["location"], _sentence(f["what"]), _sentence(f["why"][:1].upper()
            + f["why"][1:]), _sentence(f["fix"][:1].upper() + f["fix"][1:])) for f in report["failures"]] or ["None."]
    out += ["", "## Checker notes (advisory)", ""]
    out += ["- %s (%s): %s" % (n.get("location"), n.get("judgement"), n.get("note"))
            for n in report.get("checker_notes") or []] or ["None."]
    return "\n".join(out) + "\n"


def _write_report(slug, report, n=1):
    """integrity-n.json and integrity-n.md, each through a temporary file that then replaces it (never truncated)."""
    d = paths.run_dir(slug)
    name, md, _ = names(n)
    write_atomic(os.path.join(d, name), json.dumps(report, indent=2, ensure_ascii=False) + "\n",
                 "%s of %s" % (name, slug))
    write_atomic(os.path.join(d, md), markdown(report), "%s of %s" % (md, slug))


def write(slug, report, n=1):
    """Write integrity-n.json and integrity-n.md, and append the verdict to integrity-n.history.jsonl."""
    d = paths.run_dir(slug)
    _write_report(slug, report, n)
    with open(os.path.join(d, names(n)[2]), "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": report["ts"], "paper_sha256": report["paper_sha256"],
                            "verdict": report["verdict"]}, sort_keys=True) + "\n")


def pairs(slug):
    """Each body paragraph with a quote link: {location, paragraph (comments stripped), quotes: [{id, doi, quote}]},
    for the integrity-checker sub-agent to judge. Link ids not in quotes.csv are left out (QUOTE_IN_SOURCE fails them)."""
    quotes = _quotes(slug)
    out = []
    for s, i, p in _paragraphs(paper.read(slug)):
        if p.links:
            out.append({"location": _where(s, i), "paragraph": p.text,
                        "quotes": [{"id": q, "doi": quotes[q][0], "quote": quotes[q][1]}
                                   for q in p.links if q in quotes]})
    return out


def store_notes(slug, notes):
    """Validate the sub-agent's [{location, judgement, note}] against pairs(slug) and store them as checker_notes of
    integrity-1.json (and integrity-1.md). Nothing else in the report changes: notes never decide the verdict."""
    fix = ("give a JSON list of {\"location\", \"judgement\", \"note\"}: location from python3 -m ara integrity pairs %s, "
           "judgement one of %s, note one line" % (slug, ", ".join(JUDGEMENTS)))
    why = "checker notes must name a paragraph the checker was shown and use the fixed judgements"
    from ara import gate2  # gate2 imports this module
    closed = gate2.gate1_closed(slug)
    if closed:
        raise closed
    path = os.path.join(paths.run_dir(slug), REPORT)
    if not os.path.isfile(path):
        raise Problem("run %s has no %s" % (slug, REPORT), "notes are stored in the report of ara integrity",
                      "run: python3 -m ara integrity %s" % slug)
    try:
        with open(path, encoding="utf-8") as f:
            report = json.load(f)
        if not isinstance(report, dict):
            raise ValueError("not an object")
    except ValueError as e:
        raise Problem("%s of %s is not valid JSON" % (REPORT, slug), str(e),
                      "it is generated: run python3 -m ara integrity %s" % slug)
    if not isinstance(notes, list):
        raise Problem("checker notes are not a JSON list", why, fix)
    where = {x["location"] for x in pairs(slug)}
    clean = []
    for n, item in enumerate(notes, start=1):
        if not isinstance(item, dict) or sorted(item) != sorted(NOTE_KEYS):
            raise Problem("checker note %d does not have exactly the keys %s" % (n, ", ".join(NOTE_KEYS)), why, fix)
        for k in NOTE_KEYS:
            if not isinstance(item[k], str):
                raise Problem("checker note %d has a %s that is not text (%s)" % (n, k, type(item[k]).__name__), why,
                              fix)
        if item["judgement"] not in JUDGEMENTS:
            raise Problem("checker note %d has judgement %r" % (n, item["judgement"]), why, fix)
        if item["location"] not in where:
            raise Problem("checker note %d names location %r, which is not in the pairs" % (n, item["location"]),
                          why, fix)
        note = " ".join(item["note"].split())
        if not note:
            raise Problem("checker note %d has an empty note" % n, why, fix)
        clean.append({"location": item["location"], "judgement": item["judgement"], "note": note})
    report["checker_notes"] = clean
    _write_report(slug, report)
    return clean


def _plan_approved_at(slug):
    """The `ts` of approvals/plan.json as a datetime, or None when the file is missing or unreadable, the approval
    ledger does not record it (a forged later ts), or its ts is not a YYYY-MM-DDTHH:MM:SSZ timestamp (then every FAIL
    counts: fail closed)."""
    try:
        with open(os.path.join(paths.run_dir(slug), "approvals", "plan.json"), "rb") as f:
            raw = f.read()  # one read: the ts and the ledger's sha-256 come from the same bytes
        if not ledger.recorded(slug, "plan", hashlib.sha256(raw).hexdigest()):
            return None
        return _timestamp(json.loads(raw.decode("utf-8")).get("ts"))
    except (OSError, ValueError, AttributeError, RecursionError):
        return None


def _timestamp(ts):
    """A datetime for an ISO-8601 UTC timestamp as stage.sh and ara write it (YYYY-MM-DDTHH:MM:SSZ), or None."""
    try:
        return datetime.datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError):
        return None


def failures_in_a_row(slug, n=1):
    """Distinct paper.md hashes among the gate-n FAIL verdicts since the last PASS and since the latest plan approval
    (a user-approved change of plan starts a fresh count; the same draft counts once)."""
    path = os.path.join(paths.run_dir(slug), names(n)[2])
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return 0
    since = _plan_approved_at(slug)
    hashes = set()
    for ln in reversed(lines):
        try:
            entry = json.loads(ln)
        except ValueError:
            continue
        if entry.get("verdict") != "FAIL":
            break
        when = _timestamp(entry.get("ts"))
        if since is not None and when is not None and when < since:  # an unreadable entry ts still counts
            break
        hashes.add(entry.get("paper_sha256"))
    return len(hashes)


def stop_line(slug, n=1):
    return ("STOP: integrity has failed on %d different versions of paper.md in a row; stop and ask the user whether "
            "to change the scope, the sources or the angle before drafting again (ARCHITECTURE section 7)"
            % failures_in_a_row(slug, n))


def is_gap_problem(p):
    """A draft gate Problem about a gap tag that is still in paper.md (malformed, repeated, or not an outline gap): it
    still gets a report, so GAPS_RESOLVED can locate the tag. A Problem about a missing tag (an outline gap filled
    without new evidence) is not one."""
    return not p.what.startswith("plan gate: ") and " has the gap tag " in p.what


def with_draft_problems(report, problems):
    """report with every draft gate Problem let through (is_gap_problem) added as a GAPS_RESOLVED failure at
    'draft gate', so the verdict is never PASS while the draft gate has Problems."""
    for p in problems:
        report["failures"].append({"check": "GAPS_RESOLVED", "location": "draft gate", "what": "draft gate: " + p.what,
                                   "why": p.why, "fix": p.fix})
        for c in report["checks"]:
            if c["id"] == "GAPS_RESOLVED":
                c["failed"] += 1
    order = [cid for cid, _ in CHECKS]
    report["failures"].sort(key=lambda f: order.index(f["check"]))
    report["verdict"] = "PASS" if not report["failures"] else "FAIL"
    return report


def gate(slug, n=1):
    """`ara gate integrity` (n 1): the draft gate passes, integrity-n.json is current (paper and inputs) and PASS, and
    the nine checks, run again now, pass. The checks decide, not the stored verdict: a report edited or copied into
    place cannot pass the gate, and a source text changed after the report is checked again. Once round 1 is decided
    (ruling D6, fix round 1), integrity-1 is the historical record of review-1/paper.md: it must be intact, PASS and
    of that copy (the round-1 decision's sha256); the current inputs are not compared and the checks are not run
    again, since evidence changed after round 1 goes through the user's reapproval and gate 2 runs every check on the
    current paper against the current inputs."""
    upstream = [Problem("draft gate: " + p.what, p.why, p.fix) for p in gates.gate_draft(slug)]
    report = names(n)[0]
    path = os.path.join(paths.run_dir(slug), report)
    closed = n == 1 and os.path.isfile(os.path.join(paths.run_dir(slug), "review-1", "decision.json"))
    rerun = ("stop and ask the user: round 1 is decided, so ara never writes %s again; restore it, or review-1/paper.md, "
             "if either was changed outside ara" % report if closed else
             "run: python3 -m ara integrity %s%s" % (slug, " --final" if n == 2 else ""))
    if not os.path.isfile(path):
        return [Problem("run %s has no %s" % (slug, report), "the integrity gate reads the report of ara integrity",
                        rerun)] + upstream
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("not an object")
    except ValueError as e:
        return [Problem("%s of %s is not valid JSON" % (report, slug), str(e),
                        "it is generated: %s" % rerun)] + upstream
    from ara import decided  # decided imports this module
    copy = decided.history_copy(slug, data.get("paper_sha256")) if n == 1 else None
    if copy is not None:  # the record of round 1: not compared with the current inputs
        if data.get("verdict") == "PASS":
            return upstream
        return [Problem("%s has verdict %s" % (report, data.get("verdict")),
                        "review-1 judged a paper whose integrity report must be PASS", rerun)] + upstream
    problems = []
    if data.get("paper_sha256") != _sha_file(paper.path(slug)):
        problems.append(Problem("paper.md changed after %s was written (the report is stale)" % report,
                                "the report checked another version of the paper", rerun))
    old, now = data.get("inputs") or {}, inputs(slug)
    for name in INPUT_FILES:
        if old.get(name) != now[name]:
            problems.append(Problem("%s changed after %s was written (the report is stale)" % (name, report),
                                    "the report checked the paper against the earlier %s" % name, rerun))
    oldlib, nowlib = old.get("library") or {}, now["library"]
    for doi in sorted(set(oldlib) | set(nowlib)):
        if oldlib.get(doi) != nowlib.get(doi):
            problems.append(Problem("the library record of %s changed after %s was written (the report is stale)"
                                    % (doi, report),
                                    "the report checked the paper against the earlier record, or the paper now "
                                    "cites another set of sources", rerun))
    try:
        fresh = run_checks(slug)
    except Problem as e:
        return problems + [e] + upstream
    for f in fresh["failures"]:
        problems.append(Problem("%s %s: %s" % (f["check"], f["location"], f["what"]), f["why"],
                                "%s; then %s" % (f["fix"], rerun)))
    verdict = data.get("verdict")
    if not fresh["failures"] and verdict == "FAIL":
        problems.append(Problem("%s has verdict FAIL" % report, "a failed report never passes the gate", rerun))
    elif not fresh["failures"] and verdict != "PASS":
        problems.append(Problem("%s has verdict %r" % (report, verdict), "the verdict is PASS or FAIL", rerun))
    return problems + upstream
