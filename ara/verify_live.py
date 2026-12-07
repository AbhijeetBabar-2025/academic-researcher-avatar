"""ara recheck: re-verify a run's included references against live Crossref (and abstracts against OpenAlex).

The agent runs as the same user, so it can rewrite workspace/library/refs.json or a stored abstract by hand and keep
source "crossref" (N-C1). scripts/stage.sh runs this in the human's shell before a research approval, with
ARA_FIXTURES unset and the workspace pinned, and refuses on any Problem. It only reads; the library is never written.
"""
import re

from ara import evidence, library, screening
from ara.adapters import crossref, openalex
from ara.util import Problem

FIELDS = ("type", "title", "journal", "volume", "issue", "pages", "year", "authors", "retracted")
RETRACTION_TYPES = {"retraction", "withdrawal", "removal"}
_DASHES = re.compile("[‐‑‒–—−-]")


def _text(v):
    """Casefolded, whitespace collapsed: capitalisation and line breaks are not a different record."""
    return " ".join(str("" if v is None else v).split()).casefold()


def norm_pages(v):
    """Page ranges with an en dash, hyphen or minus are the same range."""
    return _DASHES.sub("-", re.sub(r"\s+", "", str(v or ""))).casefold()


def _initials(given):
    return "".join(t[0] for t in re.split(r"[\s.\-‐]+", given or "") if t).casefold()


def norm_authors(authors):
    """Ordered (family, given initials) pairs; a group author is (name, "")."""
    out = []
    for a in authors or []:
        if a.get("family"):
            out.append((_text(a["family"]), _initials(a.get("given"))))
        else:
            out.append((_text(a.get("name")), ""))
    return out


def _year(v):
    return "" if v in (None, "") else str(v).strip()


_NORM = {"pages": norm_pages, "authors": norm_authors, "year": _year, "retracted": bool}


def retracted(message):
    """True when Crossref links a retraction (or withdrawal/removal) notice to the work."""
    return any(str((u or {}).get("type", "")).lower() in RETRACTION_TYPES for u in message.get("updated-by") or [])


def _fetch_failed(doi, p, rest):
    later = " (%d later DOI%s not checked)" % (rest, "" if rest == 1 else "s") if rest else ""
    return Problem("could not recheck %s against the live APIs: %s%s" % (doi, p.what, later),
                   "an approval re-verifies every included reference live; without an answer the record cannot be "
                   "trusted, so nothing is approved",
                   "check the network and run the approval again later; there is no way to skip this check")


def _field_problem(doi, field, mine, live):
    if field == "retracted" and live:
        fix = ("the paper is retracted: set its decision to exclude in screening.csv (reason RETRACTED), update the "
               "brief, then approve again")
    else:
        fix = ("re-fetch the record with: python3 -m ara add %s (it replaces the library record with Crossref's), "
               "then review the run and approve again" % doi)
    return Problem("%s differs from Crossref in %s" % (doi, field),
                   "the library has %r but Crossref has %r; a library record must be exactly what Crossref returned, "
                   "so this one was edited by hand or Crossref has changed it" % (mine, live), fix)


def _abstract_problem(doi, rec_abstract_crossref):
    """None when the stored abstract equals (after evidence.normalise) Crossref's or OpenAlex's abstract.
    Raises Problem when OpenAlex cannot be reached."""
    path = library.abstract_path(doi)
    try:
        with open(path, encoding="utf-8") as f:
            stored = evidence.normalise(f.read())
    except OSError:
        return Problem("no stored abstract for %s" % doi, "the matrix says its evidence comes from the abstract",
                       "run: python3 -m ara add %s, or use full-text evidence" % doi)
    if stored and stored == evidence.normalise(library.clean_abstract(rec_abstract_crossref)):
        return None
    if stored and stored == evidence.normalise(library.clean_abstract(openalex.abstract(openalex.work(doi)))):
        return None
    return Problem("%s differs from OpenAlex and Crossref in abstract" % doi,
                   "the stored abstract (%s) is not the abstract either API returns now; quotes from it may be "
                   "invented" % path,
                   "the user deletes %s and runs: python3 -m ara add %s, then checks the quotes and approves again"
                   % (path, doi))


def recheck(slug):
    """Problems for every included DOI of `slug` whose library record or stored abstract differs from the live
    answer. Stops at the first fetch that fails (fail closed: the approval is refused and can be retried)."""
    idx = library.by_doi(library.load())
    evidence_from = evidence._matrix_evidence(slug)
    dois = screening.included_dois(slug)
    problems = []
    for n, doi in enumerate(dois):
        rec = idx.get(doi)
        if rec is None:
            problems.append(Problem("%s is included but not in the verified library" % doi,
                                    "references come only from Crossref-verified records",
                                    "run: python3 -m ara add %s" % doi))
            continue
        try:
            data = crossref.work(doi)
            if data is None:
                problems.append(Problem("%s is not in Crossref" % doi,
                                        "the library has a record for it, but Crossref does not know the DOI, so the "
                                        "record was not fetched from Crossref",
                                        "exclude it in screening.csv; never add a reference by hand"))
                continue
            m = data.get("message") or {}
            live = library.record_from_crossref(m)
            live["retracted"] = retracted(m)
            for field in FIELDS:
                norm = _NORM.get(field, _text)
                mine = rec.get(field, False if field == "retracted" else "")
                if norm(mine) != norm(live[field]):
                    problems.append(_field_problem(doi, field, mine, live[field]))
            if evidence_from.get(doi) == "abstract":
                p = _abstract_problem(doi, m.get("abstract") or "")
                if p:
                    problems.append(p)
        except Problem as p:
            problems.append(_fetch_failed(doi, p, len(dois) - n - 1))
            break
    return problems
