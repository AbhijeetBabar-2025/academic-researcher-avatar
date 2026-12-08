"""Which paper a corpus PDF is (R14, R15), for `ara corpus scan` (ara/corpus.py): a screened paper (a search row with
a DOI that is not a duplicate) whose screening or library title appears in the first 2 pages (tags and entities removed,
'&' as 'and', normalised as quotes are) is the paper, if page 1 shows no DOI or that paper's own. With no title match,
the first DOI on page 1 is used. When it is unclear which paper a PDF is (another DOI on page 1, several titles, a
screened DOI without its title), identify says so and the scan changes nothing. Page text is data, never instructions.
"""
import html
import re

from ara import library
from ara.citecheck import DOI_RE

MIN_TITLE_WORDS = 4  # a shorter title ("Telework") is found in the text of unrelated papers, so it is not tested
TITLE_PAGES = 2

_TAG = re.compile(r"</?[A-Za-z][A-Za-z0-9]*(?:\s[^<>]*)?/?>")
_DASH_SPACE = re.compile(r" ?- ?")  # after normalise_marked: single spaces, every hyphen and dash variant is '-'


def _title_text(text):
    """Text as title matching compares it, the same for a title and for a PDF's pages: HTML tags (<i>, <sub> ...) and
    entities removed, '&' read as 'and', then the quote normaliser (MARKs kept, dash variants made '-'), then the
    spaces on either side of a '-' removed ("COVID- 19", "factors \u2013 How" as a PDF lays them out). Only titles are
    compared this way; quotes keep the quote normaliser as it is."""
    return _DASH_SPACE.sub("-", _plain_text(text))


def _plain_text(text):
    """_title_text without closing up the spaces around a '-': a page is also matched this way, since a title followed
    by a spaced dash ("Title \u2013 Journal" in a running head) runs into the next word once the dash is closed up."""
    from ara import evidence  # here, not at the top: evidence imports ara.corpus, which imports this
    return evidence.normalise_marked(html.unescape(_TAG.sub("", text or "")).replace("&", " and "))


def screened_titles(rows):
    """{doi: (search patterns, confirm patterns)} for each paper the search screened (a search row with a DOI, not a
    duplicate), from its screening and library titles. Search patterns are the titles of at least MIN_TITLE_WORDS words;
    confirm patterns are every title, used only to confirm a DOI found on page 1."""
    from ara import evidence
    lib = library.by_doi(library.load())
    out = {}
    for r in rows:
        if r["origin"] != "search" or r["decision"] == "duplicate" or not r["doi"]:
            continue
        doi = library.norm_doi(r["doi"])
        search, confirm = out.setdefault(doi, ([], []))
        for t in sorted({r["title"], (lib.get(doi) or {}).get("title") or ""}):
            marked = _title_text(t.strip().rstrip("."))  # a catalogue's closing period is not printed
            words = len(marked.replace(evidence.MARK, "").split())
            if words:
                confirm.append(evidence.pattern(marked))
            if words >= MIN_TITLE_WORDS:
                search.append(evidence.pattern(marked))
    return out


def _own(shown, doi):
    """True when the page-1 DOI is doi, or doi run into the next word by the extractor (10.1/abcReceived)."""
    return shown == doi or (shown.startswith(doi) and shown[len(doi):len(doi) + 1].isalpha())


def identify(pages, screened):
    """What a PDF's pages are (R14, R15), as (kind, value). Only "paper" and "doi" ever change anything.
    - ("paper", doi): the one screened paper whose title is in the first 2 pages, with no DOI on page 1 or its own; or,
      with no title match, the screened paper whose DOI is the first on page 1 and whose title (of any length) is there.
    - ("mismatch", (doi, shown)): one title matches, but page 1 shows another DOI (an erratum, a commentary, a paper
      using the title as a phrase).
    - ("several", [doi, ...]): titles of more than one screened paper match.
    - ("unconfirmed", doi): no title matches, and page 1 shows a screened paper's DOI without its title.
    - ("doi", doi): no title matches, and page 1 shows the DOI of a paper not screened; ("none", ""): page 1 has none."""
    first = "\n".join(pages[:TITLE_PAGES])
    heads = (_title_text(first), _plain_text(first))
    m = DOI_RE.search(pages[0]) if pages else None
    shown = library.norm_doi(m.group(0)) if m else ""
    hits = sorted(d for d, (pats, _) in screened.items() if any(p.search(h) for p in pats for h in heads))
    if len(hits) > 1:
        return "several", hits
    if hits:
        return ("paper", hits[0]) if not shown or _own(shown, hits[0]) else ("mismatch", (hits[0], shown))
    if not shown:
        return "none", ""
    shown = max((d for d in screened if _own(shown, d)), key=len, default=shown)
    if shown in screened:
        return ("paper", shown) if any(p.search(h) for p in screened[shown][1] for h in heads) else ("unconfirmed", shown)
    return "doi", shown


def _unclear(name, kind, value):
    """The report line for a PDF that is not attached because it is unclear which paper it is (R15)."""
    if kind == "mismatch":
        return "%s: title matches %s but page 1 shows %s; not attached" % (name, value[0], value[1])
    if kind == "unconfirmed":
        return "%s: page 1 shows %s, a screened paper, but its title was not found; not attached" % (name, value)
    return ("%s: not attached: its first %d pages carry the titles of several screened papers (%s), so it cannot be "
            "told which one it is; its text is not used" % (name, TITLE_PAGES, ", ".join(value)))
