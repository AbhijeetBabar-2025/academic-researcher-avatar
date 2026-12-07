"""Crossref work lookup (the verification source)."""
import urllib.parse

from ara.adapters.http import get_json


def work(doi):
    """The Crossref API answer for a DOI, or None when Crossref has no such DOI."""
    return get_json("https://api.crossref.org/works/" + urllib.parse.quote(doi), "crossref:" + doi)
