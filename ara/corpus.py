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
    """Process every PDF in sources/ not yet recorded, and retry rows noted TIMEOUT (replaced in place).
    Returns (new rows, already recorded, text files written, one report line per file processed).
    A PDF that cannot be used is recorded and the scan goes on, except PYPDF_MISSING: that is an environment
    problem, so it raises before any row is saved. An existing sources/*.txt is never overwritten: the text
    is skipped and the report line says so (a duplicate row writes no text at all)."""
    src = os.path.join(paths.run_dir(slug), "sources")
    if not os.path.isdir(src):
        raise Problem("run %s has no sources/ folder" % slug, "corpus scan reads the PDFs you put in runs/%s/sources/" % slug,
                      "create the run with: python3 -m ara run new %s --topic <topic>, then copy your PDFs into its sources/ folder" % slug)
    rows = screening.load(slug)
    index = {}
    for i, r in enumerate(rows):
        m = _FILE_RE.search(r["note"]) if r["origin"] == "corpus" else None
        if m:
            index[m.group(1)] = i
    new = skipped = texts = 0
    lines = []
    for name in sorted(os.listdir(src)):
        if not name.lower().endswith(".pdf"):
            continue
        at = index.get(name)
        if at is not None and not rows[at]["note"].startswith("TIMEOUT"):
            skipped += 1
            continue
        path = os.path.join(src, name)
        text = None
        if ".." in name or "/" in name or os.path.islink(path) or not os.path.isfile(path):
            row = _row("", name, "exclude", "OTHER", "UNSAFE_NAME")
        else:
            try:
                text = "\f".join(pdf.extract(path))
            except pdf.PdfProblem as p:
                if p.reason == "PYPDF_MISSING":
                    raise
                row = _row("", name, "exclude", "OTHER", p.reason)
        if text is not None:
            m = DOI_RE.search(text)
            doi = library.norm_doi(m.group(0)) if m else ""
            orig = next((x for i, x in enumerate(rows) if i != at and screening._same(x, doi, "")), None) if doi else None
            if orig:
                row = _row(doi, name, "duplicate", "DUPLICATE", "same paper as %s" % (orig["doi"] or orig["title"]))
                text = None
            elif doi:
                row = _row(doi, name, "", "", "")
            else:
                row = _row("", name, "exclude", "NO_DOI", "no DOI found in the text; add it to screening.csv by hand")
        extra = ""
        if text is not None:
            stem = _doi_slug(row["doi"]) if row["doi"] else name[:-4]
            target = os.path.join(src, stem + ".txt")
            if os.path.exists(target):
                extra = "; %s.txt already exists, text not saved" % stem
            else:
                with open(target, "w", encoding="utf-8") as f:
                    f.write(text)
                texts += 1
        if at is None:
            rows.append(row)
        else:
            rows[at] = row
        new += 1
        if row["decision"] == "exclude":
            what = "excluded (%s)" % (row["note"].split(";")[0] if row["reason_code"] == "OTHER" else row["reason_code"])
        elif row["decision"] == "duplicate":
            what = "duplicate of %s" % row["doi"]
        else:
            what = row["doi"]
        lines.append("%s: %s%s" % (name, what, extra))
    screening.save(slug, rows)
    return new, skipped, texts, lines
