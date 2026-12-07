"""Quotes checked against stored source text: every quote in quotes.csv must appear in the paper it cites."""
import csv
import difflib
import os
import re
import unicodedata

from ara import corpus, library, paths, screening
from ara.adapters import http, pdf
from ara.util import Problem, strict

COLUMNS = ["id", "doi", "page", "quote", "used_for"]
MIN_WORDS = 6
ID_RE = re.compile(r"^Q\d+$")
PAGE_RE = re.compile(r"^(\d+)(?:-(\d+))?$")

_LIGATURES = {"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl",
              "ﬅ": "st", "ﬆ": "st"}
_QUOTES = {"‘": "'", "’": "'", "‚": "'", "‛": "'", "′": "'",
           "“": '"', "”": '"', "„": '"', "‟": '"', "″": '"'}
_DASHES = "\u2010\u2011\u2012\u2013\u2212\ufe58\ufe63\uff0d"  # hyphen variants, en dash, minus: ranges and signs
_TRANS = dict((ord(k), v) for k, v in dict(_LIGATURES, **_QUOTES).items())
_TRANS.update((ord(c), "-") for c in _DASHES)
_TRANS[0xAD] = None
_TRANS[0x2014] = _TRANS[0x2015] = " "  # em dash and horizontal bar separate words
_LINE_HYPHEN = re.compile(r"-[^\S\n]*\n\s*(\S)")
MARK = "\x00"
# Superscripts and subscripts are placed by what precedes them (R22), before NFKC would flatten "10\u2076" to "106":
# after a letter they become the plain digit (CO\u2082 = co2, R\u00b2 = r2, a footnote "firms\u00b9" = firms1); after a digit or a
# sign they stay "^6" / "_2" (10\u2076 = 10^6); anywhere else they become a space.
_SUP = set([0xB2, 0xB3, 0xB9] + list(range(0x2070, 0x208F)))
_SUPSUB_RUN = re.compile("[%s]+" % "".join(chr(c) for c in sorted(_SUP) if unicodedata.normalize("NFKC", chr(c)) != chr(c)))
_THIN_DIGITS = re.compile("(?<=\\d)[\u2009\u202f\u00a0](?=\\d)")


def _supsub(m):
    flat = unicodedata.normalize("NFKC", m.group(0))
    prev = m.string[m.start() - 1] if m.start() else " "
    if prev.isalpha():
        return flat
    if prev.isdigit() or prev in "+-\u2212":
        return ("_" if 0x2080 <= ord(m.group(0)[0]) <= 0x208E else "^") + flat
    return " "


def _join(m):
    if m.group(1).isdigit():  # COVID-\n19, pre-\n1990: keep the hyphen, drop the newline
        return "-" + m.group(1)
    return MARK + m.group(1) if m.group(1).islower() else m.group(0)


def normalise_marked(text):
    """Normalise, but leave MARK where a line-end hyphen before a lowercase letter was joined: the hyphen may
    have been a syllable break or part of a real compound, and only the quote can say which."""
    text = _THIN_DIGITS.sub(",", text)  # 12\u2009500 is a thousands separator, so it must not match as 500
    text = unicodedata.normalize("NFKC", _SUPSUB_RUN.sub(_supsub, text)).translate(_TRANS)
    text = _LINE_HYPHEN.sub(_join, text)
    return " ".join(text.split()).casefold()


def normalise(text):
    """Make quote and source comparable: digit-thin-space-digit to ',', superscripts and subscripts placed by what
    precedes them (R22: after a letter the plain digit, after a digit or sign ^N / _N, elsewhere a space), NFKC,
    ligatures, straight quotes, hyphen variants / en dash / minus to '-', em dash to a space, soft hyphens removed,
    a line-end hyphen joined (before a digit it stays '-'; before a lowercase letter it may be a syllable break),
    whitespace collapsed, casefolded."""
    return normalise_marked(text).replace(MARK, "")


def pattern(quote_marked):
    """A regex for a normalised quote (with MARKs) that matches normalised source text (with MARKs) only on
    boundaries (R21). Before the match: no word character, MARK, '+', '-' or '^' (so 15 is not 5, -0.3 is not 0.3,
    unrelated is not related, 10^6 is not 6), and not a digit plus '.', ',', '/' or the fraction slash (so 1,500
    is not 500, 1/5 is not 5), and no digit directly after '.' or ',' (.25 is not 25). After it: no word character, MARK, '-' or '^' (5-fold is not 5, 10^6 is not 10),
    and not '.', ',', '/' or the fraction slash plus a digit (12.5 is not 12). A '-' in the quote matches a real
    hyphen or a MARK; a MARK in the quote matches a hyphen, a MARK or nothing; between two letters a MARK in the
    source is skipped (syllable break). Written 'longterm' also matches 'long-term' split at a line end."""
    out = []
    for i, c in enumerate(quote_marked):
        if c == MARK:
            out.append("(?:-|\x00)?")
        elif c == "-":
            out.append("(?:-|\x00)")
        else:
            out.append(re.escape(c))
            if c.isalpha() and quote_marked[i + 1:i + 2].isalpha():
                out.append("\x00?")
    return re.compile("(?<![\\w\x00+\\-^])(?<!\\d[.,/\u2044])(?!(?<=[.,])\\d)" + "".join(out)
                      + "(?![\\w\x00\\-^])(?![.,/\u2044]\\d)")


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
    """(first, last) 1-based from a page locator, or (what, fix) strings on error. A span is two adjacent pages."""
    fix = "use a number from 1 to %d, or N-M with M = N+1" % npages
    m = PAGE_RE.match(page)
    if not m:
        return "page %r is not a number or a span like 4-5" % page, fix
    a = int(m.group(1))
    b = int(m.group(2) or a)
    if a < 1 or b < a:
        return "page %r is not a valid 1-based page or span" % page, fix
    if m.group(2) and b != a + 1:
        return ("page span %r is wider than two pages" % page,
                "give the page where the quote starts and use at most a 2-page span, like %d-%d" % (a, a + 1))
    if b > npages:
        return "page %r is beyond the %d pages of the stored text" % (page, npages), fix
    return a, b


def _miss(where, qid, norm_q, searched):
    passage, ratio = closest(norm_q.split(), searched)
    return Problem("quote %s does not appear in %s" % (qid, where),
                   "every quote must be verbatim in the stored source, or it may be misquoted or invented",
                   "correct the quote or its page; closest passage (ratio %.2f): \"%s\"" % (ratio, passage))


def _source_problem(slug, dslug, path):
    """None when sources/<dslug>.txt is trusted: ara corpus scan wrote it (sources/manifest.json), its PDF is still
    there, both hashes match, and in strict mode it equals a fresh extraction of the PDF (C2, R28)."""
    txt = dslug + ".txt"
    rescan = "the user deletes sources/%s, then runs: python3 -m ara corpus scan %s" % (txt, slug)
    entry = corpus.manifest_entry(slug, txt)
    if not entry:
        return Problem("sources/%s has no entry in sources/manifest.json" % txt,
                       "only text that python3 -m ara corpus scan extracted from a PDF is trusted; a text file written "
                       "any other way could hold a quote the paper never makes",
                       "put the paper's PDF in runs/%s/sources/ and run: python3 -m ara corpus scan %s (if an old %s "
                       "is in the way, the user deletes it first)" % (slug, slug, txt))
    name = entry.get("pdf") or ""
    pdf_path = os.path.join(os.path.dirname(path), name)
    if not name or "/" in name or not os.path.isfile(pdf_path):
        return Problem("the PDF %s behind sources/%s is missing" % (name or "(none)", txt),
                       "quotes are checked against text extracted from a PDF the user supplied",
                       "the user puts %s back in runs/%s/sources/" % (name, slug))
    if sha256_or_none(pdf_path) != entry.get("pdf_sha256"):
        return Problem("%s changed after ara corpus scan read it" % name, "the stored text no longer belongs to this PDF",
                       rescan)
    if not os.path.isfile(path):
        return Problem("sources/%s is missing" % txt, "the text of %s was removed after ara corpus scan wrote it" % name,
                       "run: python3 -m ara corpus scan %s (it extracts the text again from the recorded PDF)" % slug)
    if sha256_or_none(path) != entry.get("txt_sha256"):
        return Problem("sources/%s changed after ara corpus scan wrote it" % txt,
                       "only the text ara extracted from the PDF is trusted", rescan)
    if strict():
        try:
            fresh = "\f".join(pdf.extract(pdf_path))
        except pdf.PdfProblem as p:
            return Problem("strict check could not re-extract %s: %s" % (name, p.reason), p.why, p.fix)
        if fresh != _read(path):
            return Problem("sources/%s differs from a fresh extraction of %s" % (txt, name),
                           "the stored text must be exactly what ara extracts from the PDF", rescan)
    return None


def sha256_or_none(path):
    try:
        return corpus.sha256(path)
    except OSError:
        return None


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
    problems, seen, cache, trusted = [], set(), {}, {}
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
                                    "quotes may only come from verified papers",
                                    "run python3 -m ara add %s; %s" % (doi, library.ALIAS_HINT)))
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
        if ev == "none":
            problems.append(Problem("quote %s: matrix evidence_from for %s is none" % (qid, doi),
                                    "no text of %s was read (it was included on its title), so nothing can be quoted"
                                    % doi,
                                    "quote another paper, or put its PDF in runs/%s/sources/, run python3 -m ara corpus "
                                    "scan %s and set evidence_from to full-text" % (slug, slug)))
            continue
        if ev not in ("abstract", "full-text"):
            problems.append(Problem("quote %s: matrix evidence_from for %s is %r" % (qid, doi, ev),
                                    "the checker needs to know where to look",
                                    "set evidence_from to abstract or full-text in matrix.csv"))
            continue
        marked_q = normalise_marked(row["quote"] or "")
        norm_q = marked_q.replace(MARK, "")
        rx = pattern(marked_q)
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
            if (strict() or not http.fixture_mode()) and os.path.exists(library.fixture_marker(doi)):
                problems.append(Problem("quote %s: the stored abstract of %s came from a test fixture" % (qid, doi),
                                        "ARA_FIXTURES answers from a local file, so this abstract was never fetched "
                                        "from a scholarly API",
                                        "run: python3 -m ara add %s  (without ARA_FIXTURES) to fetch the real abstract"
                                        % doi))
                continue
            if not rx.search(normalise_marked(_read(path))):
                problems.append(_miss("the abstract of %s" % doi, qid, norm_q, normalise(_read(path))))
            continue
        path = os.path.join(paths.run_dir(slug), "sources", dslug + ".txt")
        if not os.path.isfile(path):
            problems.append(Problem("quote %s: no stored full text for %s" % (qid, doi),
                                    "full-text quotes are checked against sources/%s.txt" % dslug,
                                    "put the PDF in runs/%s/sources/ and run python3 -m ara corpus scan %s (the same scan "
                                    "writes the text again when the PDF is recorded but its text file was deleted)"
                                    % (slug, slug)))
            continue
        if path not in trusted:
            trusted[path] = _source_problem(slug, dslug, path)
            if trusted[path]:
                problems.append(trusted[path])
        if trusted[path]:
            continue
        if path not in cache:
            cache[path] = (_read(path).split("\f"), {})
        raw, marked = cache[path]

        def text_of(a, b):
            """Normalised text of pages a..b (1-based); raw pages are joined by a newline first so a line-end
            hyphen at a page break is joined like any other."""
            key = (a, b)
            if key not in marked:
                marked[key] = normalise_marked("\n".join(raw[a - 1:b]))
            return marked[key]

        if not page:
            problems.append(Problem("quote %s: no page for a full-text quote" % qid,
                                    "a reader must be able to find the quote", "set page to the PDF page number, or N-M for a span"))
            continue
        span = _page_range(page, len(raw))
        if isinstance(span[0], str):
            problems.append(Problem("quote %s: %s" % (qid, span[0]),
                                    "page is the 1-based PDF page index into the stored text", span[1]))
            continue
        a, b = span
        searched = text_of(a, b)
        if rx.search(searched):
            continue
        found = [str(n) for n in range(1, len(raw) + 1) if rx.search(text_of(n, n))]
        if not found:
            found = ["%d-%d" % (n, n + 1) for n in range(1, len(raw)) if rx.search(text_of(n, n + 1))][:3]
        if found:
            where = ", ".join("page %s" % n for n in found[:5])
            problems.append(Problem("quote %s is not on page %s of %s" % (qid, page, doi),
                                    "the quote is in the stored text, but not where page says",
                                    "set page to the right one: found on %s" % where))
        else:
            problems.append(_miss("pages %s of %s" % (page, doi), qid, norm_q, searched.replace(MARK, "")))
    return problems
