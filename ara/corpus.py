"""Corpus-first PDFs: the user's own PDFs in runs/<slug>/sources/ become screening rows with origin=corpus.

The PDFs are never modified. Extracted text goes to sources/<doi-slug>.txt (pages joined with \\f), or
sources/<pdf-stem>.txt when the PDF has no DOI, so the user can find it and add the DOI.

Re-scans are idempotent: every row written here carries "file=<pdf name>" in its note, and a PDF whose name
is already in a corpus row is skipped.
"""
import os
import re

from ara import library, paths, screening
from ara.adapters import pdf
from ara.citecheck import DOI_RE
from ara.util import Problem

_FILE_RE = re.compile(r"file=(.+)$")


def _doi_slug(doi):
    return re.sub(r"[^a-z0-9]+", "-", doi).strip("-")


def _recorded_files(rows):
    return {m.group(1) for r in rows if r["origin"] == "corpus" for m in [_FILE_RE.search(r["note"])] if m}


def _row(doi, name, decision, code, note):
    return {"doi": doi, "title": name, "year": "", "origin": "corpus", "query_id": "",
            "decision": decision, "reason_code": code, "note": "%s; file=%s" % (note, name) if note else "file=" + name}


def scan(slug):
    """Process every PDF in sources/ not yet recorded. Returns (new rows, already recorded, text files written)."""
    src = os.path.join(paths.run_dir(slug), "sources")
    if not os.path.isdir(src):
        raise Problem("run %s has no sources/ folder" % slug, "corpus scan reads the PDFs you put in runs/%s/sources/" % slug,
                      "create the run with: python3 -m ara run new %s --topic <topic>, then copy your PDFs into its sources/ folder" % slug)
    rows = screening.load(slug)
    seen = _recorded_files(rows)
    new = skipped = texts = 0
    for name in sorted(os.listdir(src)):
        if not name.lower().endswith(".pdf"):
            continue
        if name in seen:
            skipped += 1
            continue
        path = os.path.join(src, name)
        if ".." in name or "/" in name or os.path.islink(path) or not os.path.isfile(path):
            rows.append(_row("", name, "exclude", "OTHER", "UNSAFE_NAME"))
            new += 1
            continue
        try:
            pages = pdf.extract(path)
        except pdf.PdfProblem as p:
            rows.append(_row("", name, "exclude", "OTHER", p.reason))
            new += 1
            continue
        text = "\f".join(pages)
        m = DOI_RE.search(text)
        doi = library.norm_doi(m.group(0)) if m else ""
        stem = _doi_slug(doi) if doi else name[:-4]
        with open(os.path.join(src, stem + ".txt"), "w", encoding="utf-8") as f:
            f.write(text)
        texts += 1
        if not doi:
            rows.append(_row("", name, "exclude", "NO_DOI", "no DOI found in the text; add it to screening.csv by hand"))
        else:
            orig = next((x for x in rows if screening._same(x, doi, "")), None)
            if orig:
                rows.append(dict(_row(doi, name, "duplicate", "DUPLICATE", "same paper as %s" % (orig["doi"] or orig["title"]))))
            else:
                rows.append(_row(doi, name, "", "", ""))
        new += 1
    screening.save(slug, rows)
    return new, skipped, texts
