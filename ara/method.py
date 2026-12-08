"""The method paragraph: `ara method <slug>` states how the run found, screened and read its papers, from run data only
(the search files in raw/, run.json, rq-brief.md criteria, screening.csv and the matrix.csv evidence_from of each
included paper).

The drafter pastes the paragraph with a `<!-- ara:method -->` marker after it. While its text equals a fresh render
(whitespace normalised), the draft gate's uncited-paragraph rule and the integrity checks NUMBER_IN_QUOTE and
PARAGRAPH_CITED skip it: its numbers come from the run, not from a source. An edited or stale copy gets no exemption."""
import glob
import json
import os
import re

from ara import evidence, gates, paths, run, screening
from ara.util import Problem

MARK = "ara:method"
LEVELS = ("full-text", "abstract", "none")
# a plain label for every screening.REASON_CODES code (a test fails when one is missing)
LABELS = {"OFF_TOPIC": "off topic", "OUT_OF_RANGE": "published outside the year range",
          "NOT_PEER_REVIEWED_VENUE": "not a peer-reviewed journal article", "NO_DOI": "no DOI",
          "NOT_IN_CROSSREF": "not found in Crossref", "RETRACTED": "retracted", "DUPLICATE": "duplicate",
          "NO_ACCESS": "no access to the text", "LANGUAGE": "language not covered", "OTHER": "other reasons"}
# codes decided from a record's metadata (screening._auto sets them at ingest), not on its title and abstract
AUTO_CODES = ("NO_DOI", "RETRACTED", "NOT_PEER_REVIEWED_VENUE", "OUT_OF_RANGE")
NO_FILTER = "no date filter"
_QUOTES = re.compile("[\"“”]")  # stripped from brief text, so the inline-quotation check never fires
_RANGE = re.compile(r"\b(\d{4})\s*-\s*(\d{4})\b")
_DATE = re.compile(r"^(from|to)_publication_date:(\d{4}-\d\d-\d\d)$")
_SEARCH_FIX = "restore raw/ or re-run the search with: python3 -m ara search \"<query>\" --run %s --qid Qn"


def _items(lines):
    """Brief lines as list items: a leading '- ' and quotation marks removed, trailing '.' or ';' dropped, year ranges
    with an en dash, and the first letter lowercased unless the first word holds another capital (an acronym)."""
    out = []
    for ln in lines:
        item = re.sub(r"\s+", " ", _QUOTES.sub("", ln[2:] if ln.startswith("- ") else ln)).strip().rstrip(".;").strip()
        item = _RANGE.sub("\\1\u2013\\2", item)
        if item and not re.search(r"[A-Z]", item.split(" ")[0][1:]):
            item = item[0].lower() + item[1:]
        if item:
            out.append(item)
    return out


def _searches(slug):
    """[(source, query, (from, to))] of every raw/*.json search file; a date is None when it was not filtered.
    Problem when a file is not a search file."""
    out = []
    for p in sorted(glob.glob(os.path.join(paths.run_dir(slug), "raw", "*.json"))):
        try:
            with open(p, encoding="utf-8") as f:
                data = json.load(f)
            err = "it lacks a source, a query or a filters list"
        except (OSError, ValueError) as e:
            data, err = None, str(e)
        if not (isinstance(data, dict) and isinstance(data.get("source"), str) and isinstance(data.get("query"), str)
                and isinstance(data.get("filters"), list)):
            raise Problem("raw/%s of %s is not a readable search file" % (os.path.basename(p), slug),
                          err + "; the method paragraph states the searches from these files", _SEARCH_FIX % slug)
        dates = {"from": None, "to": None}
        for flt in data["filters"]:
            m = _DATE.match(flt) if isinstance(flt, str) else None
            if m:
                dates[m.group(1)] = m.group(2)
        out.append((data["source"], re.sub(r"\s+", " ", data["query"]).strip(), (dates["from"], dates["to"])))
    return out


def facts(slug):
    """The run data the paragraph states. Problem when rq-brief.md is missing, screening.csv cannot be counted, a raw
    search file is unreadable, or an included paper has no matrix.csv evidence_from of abstract, full-text or none."""
    manifest = run.load(slug)
    path = os.path.join(paths.run_dir(slug), "rq-brief.md")
    if not os.path.isfile(path):
        raise Problem("run %s has no rq-brief.md" % slug, "the method paragraph states the brief's criteria",
                      "write the brief first: python3 -m ara template rq-brief %s" % slug)
    with open(path, encoding="utf-8") as f:
        brief = gates._sections(f.read())
    searches = _searches(slug)
    phrases, windows = [], {}
    for _, query, window in searches:
        if query not in phrases:
            phrases.append(query)
        if query not in windows.setdefault(window, []):
            windows[window].append(query)
    prisma = screening.counts(slug)
    recorded = evidence._matrix_evidence(slug)
    counts = dict((k, 0) for k in LEVELS)
    missing = []
    for doi in screening.included_dois(slug):
        if recorded.get(doi) in counts:
            counts[recorded[doi]] += 1
        else:
            missing.append(doi)
    if missing:
        raise Problem("matrix.csv of %s has no evidence_from for the included paper(s) %s" % (slug, ", ".join(missing)),
                      "the method paragraph states what was read of each included paper, from the matrix only",
                      "give each included paper a matrix.csv row with evidence_from abstract, full-text or none")
    return {"sources": sorted({s for s, _, _ in searches}) + (["author PDFs"] if prisma["identified"]["corpus"] else []),
            "phrases": phrases, "windows": windows, "year_from": manifest["year_from"],
            "year_to": manifest["year_to"], "inclusion": _items(brief.get("Inclusion criteria", [])),
            "exclusion": _items(brief.get("Exclusion criteria", [])), "prisma": prisma, "evidence": counts}


def _n(n, one, many):
    return "%d %s" % (n, one if n == 1 else many)


def _were(n):
    return "1 was" if n == 1 else "%d were" % n


def _bounds(window):
    """(from, to) as years when they are whole years, else as dates; None when not filtered."""
    lo, hi = window
    return (lo[:4] if lo and lo.endswith("-01-01") else lo), (hi[:4] if hi and hi.endswith("-12-31") else hi)


def _label(window):
    lo, hi = _bounds(window)
    if lo and hi:
        return "%s\u2013%s" % (lo, hi)
    return "%s onward" % lo if lo else "up to %s" % hi if hi else NO_FILTER


def _search_sentence(f, corpus):
    sources = [s for s in f["sources"] if s != "author PDFs"]
    found = "Records were identified by searching %s with %s (listed in the run's search log)" % (
        " and ".join(sources), _n(len(f["phrases"]), "search query", "search queries"))
    windows = f["windows"]
    if list(windows) == [(None, None)]:
        found += ", with no date filter recorded; the run's intake window was %d\u2013%d" % (
            f["year_from"], f["year_to"])
    elif len(windows) == 1:
        lo, hi = _bounds(list(windows)[0])
        found += " for work published %s" % ("from %s to %s" % (lo, hi) if lo and hi else
                                             "from %s onward" % lo if lo else "up to %s" % hi)
    else:  # never one window that some query did not use
        parts = sorted((-len(q), _label(w) == NO_FILTER, _label(w)) for w, q in windows.items())
        parts = ["%s (%s)" % (label, _n(-n, "query", "queries")) for n, _, label in parts]
        found += " for work published in date windows that differed between queries: %s and %s" % (
            ", ".join(parts[:-1]), parts[-1])
    return found + (", and %s supplied by the author." % _n(corpus, "PDF", "PDFs") if corpus else ".")


def _evidence_sentence(ev):
    full, abstract, none = ev["full-text"], ev["abstract"], ev["none"]
    total = full + abstract + none
    title = "%s included on %s" % (_were(none), "its title alone" if none == 1 else "their titles alone")
    if total == 0:
        return "No paper was included."
    if full == total:
        return "The full text of %s was read." % ("the 1 included paper" if total == 1
                                                 else "all %d included papers" % total)
    if abstract == total:
        return "Only the abstracts of the included papers were read; no full text was read."
    if none == total:
        return "No full text or abstract was read: %s." % title
    if full == 0:
        return "No full text was read: only the abstract was read for %d of the %d included papers, and %s." % (
            abstract, total, title)
    parts = (["only the abstract for %d" % abstract] if abstract else []) + ([title] if none else [])
    return "The full text was read for %d of the %d included papers, %s." % (
        full, total, "and " + parts[0] if len(parts) == 1 else "%s, and %s" % tuple(parts))


def _reasons(by_code):
    """' (label, n; label, n)' by count, highest first, or '' when there is none."""
    items = sorted(by_code.items(), key=lambda kv: (-kv[1], LABELS[kv[0]]))
    return " (%s)" % "; ".join("%s, %d" % (LABELS[c], n) for c, n in items) if items else ""


def render(slug):
    """The method paragraph, one line of fixed copy with the run's facts (digits for numbers, lists joined by '; ')."""
    f = facts(slug)
    p = f["prisma"]
    search, corpus = p["identified"]["search"], p["identified"]["corpus"]
    if not search and not corpus:
        raise Problem("screening.csv of %s has no rows" % slug, "the method paragraph states how records were "
                      "identified, and none were", "search and screen first, then run: python3 -m ara method %s" % slug)
    if search and not f["phrases"]:
        raise Problem("run %s has search rows in screening.csv but no search file in raw/" % slug,
                      "the method paragraph states the searches from the files `ara search --run` saved in raw/",
                      _SEARCH_FIX % slug)
    found = _search_sentence(f, corpus) if search else "Records were identified from %s supplied by the author." % (
        _n(corpus, "PDF", "PDFs"))
    auto = dict((c, n) for c, n in p["excluded_by_reason"].items() if c in AUTO_CODES)
    manual = dict((c, n) for c, n in p["excluded_by_reason"].items() if c not in AUTO_CODES)
    removed = "%s removed" % ("1 duplicate was" if p["duplicates_removed"] == 1
                              else "%d duplicates were" % p["duplicates_removed"])
    if auto:
        removed += " and %s excluded automatically on their metadata%s" % (_were(sum(auto.values())), _reasons(auto))
    out = ["Method.", found,
           "Inclusion criteria: %s." % ("; ".join(f["inclusion"]) or "none stated"),
           "Exclusion criteria: %s." % ("; ".join(f["exclusion"]) or "none stated"),
           "Of %s identified, %s; %s screened on title and abstract, of which %s excluded%s and %s included." % (
               _n(search + corpus, "record", "records"), removed, _were(p["screened"] - sum(auto.values())),
               _were(sum(manual.values())), _reasons(manual), _were(p["included"])),
           _evidence_sentence(f["evidence"])]
    return " ".join(out)


def _ws(text):
    return re.sub(r"\s+", " ", text).strip()


def _render(slug):
    """(text, None), or (None, Problem) when the run data cannot be rendered."""
    try:
        return render(slug), None
    except Problem as p:
        return None, p


def is_current(slug, para):
    """True when para is marked and its text equals a fresh render (whitespace normalised); False when the run data
    cannot be rendered."""
    if not getattr(para, "method", False):
        return False
    text, _ = _render(slug)
    return text is not None and _ws(para.text) == _ws(text)


def problems(slug, doc):
    """A Problem for each marked paragraph of doc whose text is not a fresh render (its why names a render failure)."""
    out = []
    for s in doc.sections:
        for i, para in enumerate(s.paragraphs, start=1):
            if para.method and not is_current(slug, para):
                _, fail = _render(slug)
                why = ("the method paragraph is exempt from the evidence and number checks only while it states the "
                       "run's own data word for word; an edited or stale copy could state anything")
                if fail is not None:
                    why = "ara method cannot render it now: %s; %s" % (fail.what, fail.fix)
                out.append(Problem(
                    "paper.md '%s' paragraph %d is marked as the method paragraph (<!-- %s -->) but is not what "
                    "ara method renders now" % (s.name, i, MARK), why,
                    "replace the paragraph with the first line printed by: python3 -m ara method %s (or remove the "
                    "marker and cite its claims)" % slug))
    return out


def print_paragraph(slug):
    """`ara method <slug>`: the paragraph, then the marker line."""
    print(render(slug))
    print("<!-- %s -->" % MARK)
    return 0
