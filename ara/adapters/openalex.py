"""OpenAlex journal-article search."""
import urllib.parse

from ara.adapters.http import get_json
from ara.library import norm_doi
from ara.util import Problem


def search(query, year_from=None, year_to=None, limit=25):
    """Returns (filters, data) where data is the raw OpenAlex answer."""
    filters = ["type:article", "has_doi:true", "primary_location.source.type:journal", "is_retracted:false"]
    filters.append("title_and_abstract.search:" + query.replace(",", " "))
    if year_from:
        filters.append("from_publication_date:%d-01-01" % year_from)
    if year_to:
        filters.append("to_publication_date:%d-12-31" % year_to)
    q = urllib.parse.urlencode({
        "filter": ",".join(filters), "per_page": str(limit),
        "select": "doi,title,publication_year,authorships,primary_location,cited_by_count,"
                  "abstract_inverted_index,open_access,type,is_retracted",
    })
    data = get_json("https://api.openalex.org/works?" + q, "openalex:search:" + query)
    if data is None:
        raise Problem("OpenAlex returned 404 for the search", "the API address may have changed",
                      "check https://docs.openalex.org and update ara/adapters/openalex.py")
    return filters, data


def work(doi):
    """The OpenAlex record (DOI and abstract only) for a DOI, or None when OpenAlex has no such DOI."""
    q = urllib.parse.urlencode({"select": "doi,abstract_inverted_index"})
    return get_json("https://api.openalex.org/works/doi:%s?%s" % (urllib.parse.quote(doi), q), "openalex:work:" + doi)


def abstract(w):
    """The abstract text of an OpenAlex work, rebuilt from its inverted index ("" when it has none)."""
    inv = (w or {}).get("abstract_inverted_index") or {}
    return " ".join(word for _, word in sorted((p, word) for word, ps in inv.items() for p in ps))


def results(data):
    out = []
    for w in data.get("results", []):
        src = (w.get("primary_location") or {}).get("source") or {}
        out.append({
            "doi": norm_doi(w.get("doi") or ""),
            "title": w.get("title") or "",
            "year": w.get("publication_year"),
            "authors": [a["author"]["display_name"] for a in w.get("authorships") or []],
            "journal": src.get("display_name", ""),
            "cited_by": w.get("cited_by_count", 0),
            "type": w.get("type") or "",
            "source_type": src.get("type") or "",
            "retracted": bool(w.get("is_retracted")),
            "is_oa": (w.get("open_access") or {}).get("is_oa", False),
            "oa_url": (w.get("open_access") or {}).get("oa_url"),
            "abstract": abstract(w),
        })
    return out
