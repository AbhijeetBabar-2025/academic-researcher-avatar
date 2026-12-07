"""Corpus-first PDFs: the user's own PDFs in runs/<slug>/sources/ become screening rows with origin=corpus.

The PDFs are never modified. Extracted text goes to sources/<doi-slug>.txt (pages joined with \\f), or
sources/<pdf-stem>.txt when the PDF has no DOI, so the user can find it and add the DOI.

Re-scans are idempotent: every row written here carries "file=<pdf name>" in its note, and a PDF whose name
is already in a corpus row is skipped, except that a recorded PDF whose text file was removed is extracted again
(text and manifest entry rewritten).

sources/manifest.json lists {pdf, pdf_sha256, txt, txt_sha256} for every text file the scan wrote (C2): quotes are
checked only against text with an entry whose hashes still match, so a text file written any other way is not
trusted. A re-scan backfills the entry of a recorded PDF whose existing text equals a fresh extraction.
"""
import hashlib
import json
import os
import re

from ara import library, paths, screening
from ara.adapters import pdf
from ara.citecheck import DOI_RE
from ara.util import Problem

_FILE_RE = re.compile(r"file=(.+)$")


MANIFEST = "manifest.json"


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def _sources(slug):
    return os.path.join(paths.run_dir(slug), "sources")


def load_manifest(slug):
    """The entries of sources/manifest.json ([] when there is none or it is unreadable)."""
    path = os.path.join(_sources(slug), MANIFEST)
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    return [e for e in data if isinstance(e, dict)] if isinstance(data, list) else []


def manifest_entry(slug, txt):
    return next((e for e in load_manifest(slug) if e.get("txt") == txt), None)


def record_source(slug, pdf_name, txt_name):
    """Bind sources/<txt_name> to sources/<pdf_name> in the manifest (replacing an entry for the same text)."""
    src = _sources(slug)
    entries = [e for e in load_manifest(slug) if e.get("txt") != txt_name]
    entries.append({"pdf": pdf_name, "pdf_sha256": sha256(os.path.join(src, pdf_name)),
                    "txt": txt_name, "txt_sha256": sha256(os.path.join(src, txt_name))})
    with open(os.path.join(src, MANIFEST), "w", encoding="utf-8") as f:
        json.dump(sorted(entries, key=lambda e: e["txt"]), f, indent=2, ensure_ascii=False)
        f.write("\n")


def _same_text(path, text):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read() == text


def _backfill(slug, src, name, row):
    """Report line for a recorded PDF whose existing text has no manifest entry, after recording it when the text
    equals a fresh extraction. A recorded PDF whose text file is gone is extracted again and its text and manifest
    entry rewritten (N-I4). Returns (report line or None, True when a text file was written)."""
    stem = _doi_slug(row["doi"]) if row["doi"] else name[:-4]
    txt = stem + ".txt"
    path = os.path.join(src, name)
    if not os.path.isfile(os.path.join(src, txt)):
        if row["reason_code"] == "OTHER" or ".." in name or "/" in name or os.path.islink(path) or not os.path.isfile(path):
            return None, False  # the PDF was never readable, or its name is unsafe: no text was ever written
        entry = manifest_entry(slug, txt)
        if entry and entry.get("pdf_sha256") != sha256(path):
            raise Problem("%s changed since it was recorded, and %s is missing" % (name, txt),
                          "the manifest binds %s to the PDF as scanned earlier; writing it again from a different file "
                          "would trust text from a swapped PDF" % txt,
                          "the user checks %s, then removes its entry from sources/manifest.json and runs: "
                          "python3 -m ara corpus scan %s" % (name, slug))
        try:
            text = "\f".join(pdf.extract(path))
        except pdf.PdfProblem as p:
            if p.reason == "PYPDF_MISSING":
                raise
            return "%s: %s is missing and %s could not be read again (%s)" % (name, txt, name, p.reason), False
        with open(os.path.join(src, txt), "w", encoding="utf-8") as f:
            f.write(text)
        record_source(slug, name, txt)
        return "%s: %s written again from the PDF and recorded in sources/manifest.json" % (name, txt), True
    if manifest_entry(slug, txt):
        return None, False
    try:
        text = "\f".join(pdf.extract(os.path.join(src, name)))
    except pdf.PdfProblem as p:
        return "%s: %s not recorded in sources/manifest.json (%s)" % (name, txt, p.reason), False
    if _same_text(os.path.join(src, txt), text):
        record_source(slug, name, txt)
        return "%s: %s recorded in sources/manifest.json" % (name, txt), False
    return ("%s: %s differs from %s: not trusted (the user deletes %s, then runs corpus scan again)"
            % (name, txt, name, txt)), False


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
            line, wrote = _backfill(slug, src, name, rows[at]) if rows[at]["decision"] != "duplicate" else (None, False)
            texts += wrote
            if line:
                lines.append(line)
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
                if _same_text(target, text):
                    record_source(slug, name, stem + ".txt")
                    extra = "; %s.txt already exists and matches, recorded in sources/manifest.json" % stem
                else:
                    extra = ("; %s.txt already exists and differs from %s: text not saved and not trusted (the user "
                             "deletes %s.txt, then runs corpus scan again)" % (stem, name, stem))
            else:
                with open(target, "w", encoding="utf-8") as f:
                    f.write(text)
                record_source(slug, name, stem + ".txt")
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
