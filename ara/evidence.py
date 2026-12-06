"""Quotes checked against stored source text: every quote in quotes.csv must appear in the paper it cites."""
import csv
import difflib
import os
import re
import unicodedata

from ara import corpus, library, paths, screening
from ara.util import Problem

COLUMNS = ["id", "doi", "page", "quote", "used_for"]
MIN_WORDS = 6
ID_RE = re.compile(r"^Q\d+$")
PAGE_RE = re.compile(r"^(\d+)(?:-(\d+))?$")

_LIGATURES = {"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl",
              "ﬅ": "st", "ﬆ": "st"}
_QUOTES = {"‘": "'", "’": "'", "‚": "'", "‛": "'", "′": "'",
           "“": '"', "”": '"', "„": '"', "‟": '"', "″": '"'}
_DASHES = "‐‑‒–—―−﹘﹣－"
_TRANS = dict((ord(k), v) for k, v in dict(_LIGATURES, **_QUOTES).items())
_TRANS.update((ord(c), "-") for c in _DASHES)
_TRANS[0xAD] = None
_LINE_HYPHEN = re.compile(r"-[^\S\n]*\n\s*(\S)")


def _join(m):
    return m.group(1) if m.group(1).islower() else m.group(0)


def normalise(text):
    """Make quote and source comparable: NFKC, ligatures, straight quotes, dashes to '-', soft hyphens removed,
    a hyphen at a line end before a lowercase letter joined, whitespace collapsed, casefolded."""
    text = unicodedata.normalize("NFKC", text).translate(_TRANS)
    text = _LINE_HYPHEN.sub(_join, text)
    return " ".join(text.split()).casefold()


def closest(qwords, text):
    """The window of len(qwords) words from text most like the quote, as (passage, ratio)."""
    words = text.split()
    n = len(qwords)
    if not words:
        return "", 0.0
    if len(words) <= n:
        sm = difflib.SequenceMatcher(None, words, qwords, autojunk=False)
        return " ".join(words), sm.ratio()
    sm = difflib.SequenceMatcher(None, autojunk=False)
    sm.set_seq2(qwords)
    step = max(1, n // 5)
    starts = list(range(0, len(words) - n + 1, step))
    if starts[-1] != len(words) - n:
        starts.append(len(words) - n)
    best, at = -1.0, 0
    for i in starts:
        sm.set_seq1(words[i:i + n])
        if sm.real_quick_ratio() <= best or sm.quick_ratio() <= best:
            continue
        r = sm.ratio()
        if r > best:
            best, at = r, i
    return " ".join(words[at:at + n]), best


def _read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _matrix_evidence(slug):
    path = os.path.join(paths.run_dir(slug), "matrix.csv")
    out = {}
    if os.path.isfile(path):
        with open(path, encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                out.setdefault(library.norm_doi(r.get("doi") or ""), (r.get("evidence_from") or "").strip())
    return out


def _page_range(page, npages):
    """(first, last) 1-based from a page locator, or an error string."""
    m = PAGE_RE.match(page)
    if not m:
        return "page %r is not a number or a span like 4-5" % page
    a = int(m.group(1))
    b = int(m.group(2) or a)
    if a < 1 or b < a:
        return "page %r is not a valid 1-based page or span" % page
    if b > npages:
        return "page %r is beyond the %d pages of the stored text" % (page, npages)
    return a, b


def _miss(where, qid, norm_q, searched):
    passage, ratio = closest(norm_q.split(), searched)
    return Problem("quote %s does not appear in %s" % (qid, where),
                   "every quote must be verbatim in the stored source, or it may be misquoted or invented",
                   "correct the quote or its page; closest passage (ratio %.2f): \"%s\"" % (ratio, passage))


def check_quotes(slug):
    """Check runs/<slug>/quotes.csv against sources/ and abstracts. Returns every Problem found."""
    qpath = os.path.join(paths.run_dir(slug), "quotes.csv")
    if not os.path.isfile(qpath):
        return [Problem("run %s has no quotes.csv" % slug, "quotes are checked against the stored source text",
                        "create runs/%s/quotes.csv with the header: %s" % (slug, ",".join(COLUMNS)))]
    with open(qpath, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        cols = reader.fieldnames or []
        rows = list(reader)
    if cols != COLUMNS:
        return [Problem("quotes.csv of %s has columns %s" % (slug, ",".join(cols) or "(none)"),
                        "the quotes layout is fixed so the checker can find each field",
                        "use exactly this header, in this order: %s" % ",".join(COLUMNS))]
    lib = library.by_doi(library.load())
    included = {library.norm_doi(r["doi"]) for r in screening.load(slug) if r["decision"] == "include"}
    evidence_from = _matrix_evidence(slug)
    problems, seen, cache = [], set(), {}
    for i, row in enumerate(rows, start=2):
        qid = (row["id"] or "").strip()
        label = "quotes.csv line %d" % i
        if not ID_RE.match(qid):
            problems.append(Problem("%s: id %r is not Q followed by digits" % (label, qid),
                                    "quote ids are Q1, Q2, ... so the draft can cite them",
                                    "rename it, for example Q%d" % (i - 1)))
        elif qid in seen:
            problems.append(Problem("%s: duplicate id %s" % (label, qid), "each quote needs its own id",
                                    "give this quote an unused id"))
        seen.add(qid)
        doi = library.norm_doi(row["doi"] or "")
        if doi not in lib:
            problems.append(Problem("quote %s: %s is not in the verified library" % (qid, doi),
                                    "quotes may only come from verified papers", "run python3 -m ara add %s" % doi))
            continue
        if doi not in included:
            problems.append(Problem("quote %s: %s is not included in screening.csv" % (qid, doi),
                                    "only papers that passed screening may be quoted",
                                    "set its decision to include in runs/%s/screening.csv, or quote another paper" % slug))
            continue
        ev = evidence_from.get(doi)
        if not ev:
            problems.append(Problem("quote %s: no matrix row for %s" % (qid, doi),
                                    "the matrix row says whether the evidence came from the abstract or the full text",
                                    "add a row for %s to runs/%s/matrix.csv" % (doi, slug)))
            continue
        if ev not in ("abstract", "full-text"):
            problems.append(Problem("quote %s: matrix evidence_from for %s is %r" % (qid, doi, ev),
                                    "the checker needs to know where to look",
                                    "set evidence_from to abstract or full-text in matrix.csv"))
            continue
        norm_q = normalise(row["quote"] or "")
        if len(norm_q.split()) < MIN_WORDS:
            problems.append(Problem("quote %s is shorter than %d words" % (qid, MIN_WORDS),
                                    "a very short quote matches almost any text, so it proves nothing",
                                    "quote at least %d words, or paraphrase and cite without a quote" % MIN_WORDS))
            continue
        page = (row["page"] or "").strip()
        dslug = corpus._doi_slug(doi)
        if ev == "abstract":
            if page:
                problems.append(Problem("quote %s: page %r given for an abstract quote" % (qid, page),
                                        "abstracts have no pages", "leave page empty for %s" % doi))
                continue
            path = os.path.join(paths.abstracts_dir(), dslug + ".txt")
            if not os.path.isfile(path):
                problems.append(Problem("quote %s: no stored abstract for %s" % (qid, doi),
                                        "abstract quotes are checked against workspace/library/abstracts/",
                                        "run python3 -m ara add %s to fetch it, or use a full-text source" % doi))
                continue
            if norm_q not in normalise(_read(path)):
                problems.append(_miss("the abstract of %s" % doi, qid, norm_q, normalise(_read(path))))
            continue
        path = os.path.join(paths.run_dir(slug), "sources", dslug + ".txt")
        if not os.path.isfile(path):
            problems.append(Problem("quote %s: no stored full text for %s" % (qid, doi),
                                    "full-text quotes are checked against sources/%s.txt" % dslug,
                                    "put the PDF in runs/%s/sources/ and run python3 -m ara corpus scan %s" % (slug, slug)))
            continue
        if path not in cache:
            cache[path] = [normalise(p) for p in _read(path).split("\f")]
        pages = cache[path]
        if not page:
            problems.append(Problem("quote %s: no page for a full-text quote" % qid,
                                    "a reader must be able to find the quote", "set page to the PDF page number, or N-M for a span"))
            continue
        span = _page_range(page, len(pages))
        if isinstance(span, str):
            problems.append(Problem("quote %s: %s" % (qid, span), "page is the 1-based PDF page index into the stored text",
                                    "use a number from 1 to %d, or N-M" % len(pages)))
            continue
        a, b = span
        searched = " ".join(pages[a - 1:b])
        if norm_q in searched:
            continue
        found = [n for n in range(1, len(pages) + 1) if norm_q in pages[n - 1]]
        if not found:
            found = [(x, y) for x in range(1, len(pages)) for y in (x + 1,) if norm_q in pages[x - 1] + " " + pages[x]]
            found = ["%d-%d" % f for f in found[:3]]
        if found:
            where = ", ".join("page %s" % n for n in found[:5])
            problems.append(Problem("quote %s is not on page %s of %s" % (qid, page, doi),
                                    "the quote is in the stored text, but not where page says",
                                    "set page to the right one: found on %s" % where))
        else:
            problems.append(_miss("pages %s of %s" % (page, doi), qid, norm_q, searched))
    return problems

