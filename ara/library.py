"""The verified reference library: Crossref-checked metadata in workspace/library/refs.json."""
import datetime
import html
import json
import os
import re
import sys

from ara import paths
from ara.adapters import crossref, http
from ara.apa import citations, fix_caps, sort_key
from ara.util import Problem

# appended to every "not in the verified library" FIX: ara add stores an alias DOI under Crossref's DOI
ALIAS_HINT = "if ara add printed a NOTE that this DOI resolves to another, use that DOI instead"


def norm_doi(s):
    s = s.strip()
    s = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", s, flags=re.I)
    return s.rstrip(".,;").lower()


def by_doi(lib):
    """Index a library (list of records, or an already-indexed dict) by DOI."""
    return lib if isinstance(lib, dict) else {r["doi"]: r for r in lib}


def load():
    path = paths.library_path()
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return sorted(json.load(f), key=lambda r: r["doi"])


def save(lib):
    path = paths.library_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(sorted(by_doi(lib).values(), key=lambda r: r["doi"]), f, indent=2, ensure_ascii=False)
        f.write("\n")


def record_from_crossref(m):
    def first(v):
        return v[0] if isinstance(v, list) and v else (v if isinstance(v, str) else "")
    # APA-7 dates an article by its final (issue) version: prefer the print date over online-first.
    dated = m.get("published-print") or m.get("issued") or {}
    parts = (dated.get("date-parts") or [[None]])[0]
    authors = []
    for a in m.get("author") or []:
        if a.get("family"):
            authors.append({"family": fix_caps(a["family"]), "given": fix_caps(a.get("given", ""))})
        elif a.get("name"):
            authors.append({"name": a["name"]})
    return {
        "doi": norm_doi(m["DOI"]),
        "type": m.get("type", ""),
        "title": re.sub(r"\s+", " ", html.unescape(first(m.get("title")))).strip(),
        "title_override": None,
        "journal": html.unescape(first(m.get("container-title"))),
        "volume": m.get("volume", ""),
        "issue": m.get("issue", ""),
        "pages": m.get("page", "") or m.get("article-number", ""),
        "year": parts[0] if parts and parts[0] else None,
        "authors": authors,
        "source": "crossref",
        "verified_at": datetime.date.today().isoformat(),
    }


def abstract_path(doi):
    return os.path.join(paths.abstracts_dir(), re.sub(r"[^a-z0-9]+", "-", doi).strip("-") + ".txt")


def fixture_marker(doi):
    """<doi-slug>.fixture next to an abstract that came from ARA_FIXTURES, not from an API (R28)."""
    return abstract_path(doi)[:-4] + ".fixture"


def clean_abstract(text):
    """An abstract as stored: tags removed, entities decoded, whitespace collapsed."""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text))).strip()


def write_abstract(doi, text):
    """Store an abstract at workspace/library/abstracts/<doi-slug>.txt (tags removed).
    Never writes an empty abstract and never replaces an existing file: the first source wins, except that a real
    answer replaces an abstract that came from ARA_FIXTURES. Under ARA_FIXTURES a <doi-slug>.fixture marker is
    written too, so strict mode can refuse quotes from it."""
    text = clean_abstract(text)
    if not text:
        return
    path, marker, fx = abstract_path(doi), fixture_marker(doi), http.fixture_mode()
    if os.path.exists(path) and (fx or not os.path.exists(marker)):
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text + "\n")
    if fx:
        open(marker, "w").close()
    elif os.path.exists(marker):
        os.remove(marker)


def add(doi, allow_types=()):
    """Look a DOI up in Crossref and store its metadata. Returns the record; raises Problem."""
    doi = norm_doi(doi)
    if re.search(r"\s", doi):
        raise Problem("%r is not one DOI: it contains whitespace" % doi,
                      "a DOI has no spaces; several DOIs in one argument would be looked up as one",
                      "pass each DOI as its own argument: python3 -m ara add <doi> <doi> ... (in zsh, split a "
                      "list variable with ${=VAR} or use an array)")
    data = crossref.work(doi)
    if data is None:
        raise Problem("%s is not in Crossref" % doi, "a DOI that does not resolve may be invented or mistyped",
                      "check the DOI on the paper's page in ProQuest or the journal; never add it by hand")
    rec = record_from_crossref(data["message"])
    if http.fixture_mode():
        rec["source"] = "fixture"  # R28: never accepted by a strict (approval) gate
    if rec["type"] != "journal-article" and not allow_types:
        raise Problem("%s is a %s, not a journal article" % (doi, rec["type"] or "record of unknown type"),
                      "the library holds peer-reviewed journal articles by default",
                      "use a journal article, or pass --allow-type if your assignment allows this source")
    if not rec["authors"] or not rec["year"]:
        print("note: %s has no %s in Crossref; APA will use the fallback form" %
              (doi, "authors" if not rec["authors"] else "year"), file=sys.stderr)
    key = norm_doi(rec["doi"] or doi)  # an alias DOI resolves to Crossref's DOI: record and abstract both use it
    if key != doi:
        print("NOTE: %s resolves to %s in Crossref; stored and cited as %s; replace %s with %s in screening.csv, "
              "matrix.csv and quotes.csv" % (doi, key, key, doi, key), file=sys.stderr)
    lib = by_doi(load())
    old = lib.get(key)
    if old and old.get("title_override"):
        rec["title_override"] = old["title_override"]
    lib[key] = rec
    save(lib)
    write_abstract(key, data["message"].get("abstract") or "")
    return rec


def lookup(lib, dois):
    idx = by_doi(lib)
    if not dois:
        return sorted(idx.values(), key=sort_key)
    out = []
    for d in dois:
        d = norm_doi(d)
        if d not in idx:
            raise Problem("%s is not in the verified library" % d, "references come only from verified metadata",
                          "run: python3 -m ara add %s" % d)
        out.append(idx[d])
    return sorted(out, key=sort_key)
