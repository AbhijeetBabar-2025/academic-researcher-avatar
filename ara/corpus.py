"""Corpus-first PDFs: the user's own PDFs in runs/<slug>/sources/ become screening rows with origin=corpus, or full
text for a paper the search already screened.

The PDFs are never modified. Extracted text goes to sources/<doi-slug>.txt (pages joined with \\f), or
sources/<pdf-stem>.txt when the PDF has no DOI, so the user can find it and add the DOI.

A PDF is identified by its title before its DOI (R14): a screened paper (a search row with a DOI that is not a
duplicate) whose screening or library title appears in the first 2 pages, normalised as quotes are, is the paper.
That PDF is full text for the row (R13): its text and manifest entry are written, and screening.csv is not changed.
With no title match, the first DOI on page 1 is used, unless it is a screened paper whose title is not there (then it
is a citation, and the PDF is NO_DOI).

Re-scans are idempotent: every row written here carries "file=<pdf name>" in its note, and a PDF whose name is
already in a corpus row, or bound to a screened paper's text in sources/manifest.json, is skipped, except that a
recorded PDF whose text file was removed is extracted again (text and manifest entry rewritten). A re-scan also moves
corpus rows an earlier scan wrote for a screened paper (a duplicate, an undecided row, a NO_DOI exclusion) to full
text: the row is removed and text the old scan wrote under another name is deleted.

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
from ara.util import Problem, write_atomic

_FILE_RE = re.compile(r"file=(.+)$")


MANIFEST = "manifest.json"
MIN_TITLE_WORDS = 4  # a shorter title ("Telework") is found in the text of unrelated papers, so it is not tested
TITLE_PAGES = 2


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


def _save_manifest(slug, entries):
    text = json.dumps(sorted(entries, key=lambda e: e.get("txt") or ""), indent=2, ensure_ascii=False) + "\n"
    write_atomic(os.path.join(_sources(slug), MANIFEST), text, "sources/manifest.json of %s" % slug)


def record_source(slug, pdf_name, txt_name):
    """Bind sources/<txt_name> to sources/<pdf_name> in the manifest (replacing an entry for the same text)."""
    src = _sources(slug)
    entries = [e for e in load_manifest(slug) if e.get("txt") != txt_name]
    entries.append({"pdf": pdf_name, "pdf_sha256": sha256(os.path.join(src, pdf_name)),
                    "txt": txt_name, "txt_sha256": sha256(os.path.join(src, txt_name))})
    _save_manifest(slug, entries)


def _write_text(slug, path, text):
    write_atomic(path, text, "sources/%s of %s" % (os.path.basename(path), slug))


def _same_text(path, text):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read() == text


def _safe(name):
    return bool(name) and ".." not in name and "/" not in name


def _backfill(slug, src, name, row):
    """Report line for a recorded PDF whose existing text has no manifest entry, after recording it when the text
    equals a fresh extraction. A recorded PDF whose text file is gone is extracted again and its text and manifest
    entry rewritten (N-I4). Returns (report line or None, True when a text file was written)."""
    stem = _doi_slug(row["doi"]) if row["doi"] else name[:-4]
    txt = stem + ".txt"
    path = os.path.join(src, name)
    if not os.path.isfile(os.path.join(src, txt)):
        if row["reason_code"] == "OTHER" or not _safe(name) or os.path.islink(path) or not os.path.isfile(path):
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
        _write_text(slug, os.path.join(src, txt), text)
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


def screened_titles(rows):
    """{doi: [title patterns]} for each paper the search screened (a search row with a DOI, not a duplicate). The
    patterns are its screening and library titles of at least MIN_TITLE_WORDS words, normalised as quotes are."""
    from ara import evidence  # here, not at the top: evidence imports this module
    lib = library.by_doi(library.load())
    out = {}
    for r in rows:
        if r["origin"] != "search" or r["decision"] == "duplicate" or not r["doi"]:
            continue
        doi = library.norm_doi(r["doi"])
        pats = out.setdefault(doi, [])
        for t in sorted({r["title"], (lib.get(doi) or {}).get("title") or ""}):
            marked = evidence.normalise_marked(t.strip().rstrip("."))  # a catalogue's closing period is not printed
            if len(marked.replace(evidence.MARK, "").split()) >= MIN_TITLE_WORDS:
                pats.append(evidence.pattern(marked))
    return out


def identify(pages, screened):
    """What a PDF's pages are (R14), as (kind, value): ("paper", doi) for the one screened paper whose title is in the
    first 2 pages; ("several", [doi, ...]) when titles of more than one are. With no title match, the first DOI on page
    1: ("paper", doi) for a screened paper whose titles are too short to test, ("cited", doi) for a screened paper
    whose title is absent (a citation, not the paper), ("doi", doi) for a paper not screened; ("none", "") when page 1
    has no DOI."""
    from ara import evidence
    head = evidence.normalise_marked("\n".join(pages[:TITLE_PAGES]))
    hits = sorted(d for d, pats in screened.items() if any(p.search(head) for p in pats))
    if len(hits) == 1:
        return "paper", hits[0]
    if hits:
        return "several", hits
    m = DOI_RE.search(pages[0]) if pages else None
    doi = library.norm_doi(m.group(0)) if m else ""
    if not doi:
        return "none", ""
    if doi in screened:
        return ("cited" if screened[doi] else "paper"), doi
    return "doi", doi


def _stored_pages(src, name, entries):
    """The pages of sources/<name> from the text a manifest entry binds to it while both hashes still match, or None."""
    for e in entries:
        txt = e.get("txt") or ""
        t = os.path.join(src, txt)
        if e.get("pdf") == name and _safe(txt) and os.path.isfile(t) and e.get("txt_sha256") == sha256(t) \
                and e.get("pdf_sha256") == sha256(os.path.join(src, name)):
            with open(t, encoding="utf-8") as f:
                return f.read().split("\f")
    return None


def _rescan(row, screened):
    """True for a corpus row an earlier scan wrote that may be a screened paper (R13, R14): a duplicate of one, an
    undecided row, or a NO_DOI exclusion. A decision the user made is never moved."""
    if row["decision"] == "duplicate":
        return library.norm_doi(row["doi"]) in screened
    return (row["decision"], row["reason_code"]) in (("", ""), ("exclude", "NO_DOI"))


def _drop_stale(slug, src, name, keep, doi):
    """Remove the manifest entries binding sources/<name> to a text other than keep (written by an earlier scan under
    the wrong name), and each such text file while it is still exactly what the scan wrote. Returns report lines."""
    entries = load_manifest(slug)
    stale = [e for e in entries if e.get("pdf") == name and e.get("txt") != keep]
    lines = []
    for e in stale:
        txt = e.get("txt") or ""
        path = os.path.join(src, txt)
        if _safe(txt) and os.path.isfile(path) and sha256(path) == e.get("txt_sha256"):
            os.remove(path)
            lines.append("%s: removed (an earlier scan wrote it from %s, which is full text for %s)" % (txt, name, doi))
        elif _safe(txt) and os.path.isfile(path):
            lines.append("%s: its entry is removed from sources/manifest.json (%s is full text for %s); the file "
                         "changed after the scan wrote it, so it is left in place and not trusted (the user deletes "
                         "it)" % (txt, name, doi))
    if stale:
        _save_manifest(slug, [e for e in entries if e not in stale])
    return lines


def _attach(slug, src, name, doi, text, attached):
    """Make sources/<name> the full text of the screened paper doi (R13). Returns (report lines, text files written)."""
    other = attached.get(doi)
    if other and other != name:
        return ["%s: same paper as %s, whose full text is %s: not attached" % (name, doi, other)], 0
    txt = _doi_slug(doi) + ".txt"
    target = os.path.join(src, txt)
    extra, wrote = "", 0
    if os.path.exists(target):
        if _same_text(target, text):
            record_source(slug, name, txt)
            attached[doi] = name
        else:
            extra = ("; %s already exists and differs from %s: text not saved and not trusted (the user deletes %s, "
                     "then runs corpus scan again)" % (txt, name, txt))
    else:
        _write_text(slug, target, text)
        record_source(slug, name, txt)
        attached[doi] = name
        wrote = 1
    return ["%s: full text for %s%s" % (name, doi, extra)] + _drop_stale(slug, src, name, txt, doi), wrote


def scan(slug):
    """Process every PDF in sources/ not yet recorded, and retry rows noted TIMEOUT (replaced in place).
    Returns (new rows, already recorded, text files written, report lines: one per file processed, each file that is
    not a .pdf, and each text file removed). A PDF that cannot be used is recorded and the scan goes on, except
    PYPDF_MISSING: that is an environment problem, so it raises before any row is saved. An existing sources/*.txt is
    never overwritten: the text is skipped and the report line says so (a duplicate row writes no text at all)."""
    src = _sources(slug)
    if not os.path.isdir(src):
        raise Problem("run %s has no sources/ folder" % slug, "corpus scan reads the PDFs you put in runs/%s/sources/" % slug,
                      "create the run with: python3 -m ara run new %s --topic <topic>, then copy your PDFs into its sources/ folder" % slug)
    header, records = screening.load_records(slug)
    screened = screened_titles([r for _, r in records])
    by_slug = dict((_doi_slug(d), d) for d in screened)
    attached = {}  # screened DOI -> the PDF that is its full text
    for e in load_manifest(slug):
        txt, name = e.get("txt") or "", e.get("pdf") or ""
        if txt.endswith(".txt") and txt[:-4] in by_slug and _safe(name) and os.path.isfile(os.path.join(src, name)):
            attached.setdefault(by_slug[txt[:-4]], name)
    index = {}
    for i, (_, r) in enumerate(records):
        m = _FILE_RE.search(r["note"]) if r["origin"] == "corpus" else None
        if m:
            index[m.group(1)] = i
    new = skipped = texts = 0
    lines = []

    def recorded(name, row):
        line, wrote = _backfill(slug, src, name, row) if row["decision"] != "duplicate" else (None, False)
        if line:
            lines.append(line)
        return 1, wrote

    for name in sorted(os.listdir(src)):
        if not name.lower().endswith(".pdf"):
            if name != MANIFEST and not name.endswith(".txt") and not name.startswith(".") and ".tmp." not in name:
                lines.append("not a .pdf: %s; rename it to end in .pdf" % name)
            continue
        at = index.get(name)
        old = records[at][1] if at is not None else None
        mine = next((d for d, p in sorted(attached.items()) if p == name), None)
        if old is None and mine:
            n, wrote = recorded(name, {"doi": mine, "reason_code": "", "decision": ""})
            skipped, texts = skipped + n, texts + wrote
            continue
        check = old is not None and not old["note"].startswith("TIMEOUT")  # a row an earlier scan wrote
        if check and not _rescan(old, screened):
            n, wrote = recorded(name, old)
            skipped, texts = skipped + n, texts + wrote
            continue
        path = os.path.join(src, name)
        text = kind = value = row = None
        if not _safe(name) or os.path.islink(path) or not os.path.isfile(path):
            row = _row("", name, "exclude", "OTHER", "UNSAFE_NAME")
        else:
            pages = _stored_pages(src, name, load_manifest(slug))
            if pages is None and check and old["decision"] != "duplicate":
                n, wrote = recorded(name, old)  # its text is not trusted, so it is not identified again
                skipped, texts = skipped + n, texts + wrote
                continue
            try:
                pages = pages if pages is not None else pdf.extract(path)
            except pdf.PdfProblem as p:
                if p.reason == "PYPDF_MISSING":
                    raise
                row = _row("", name, "exclude", "OTHER", p.reason)
            else:
                text = "\f".join(pages)
                kind, value = identify(pages, screened)
        if check and kind != "paper" and (old["decision"] != "duplicate" or kind is None):
            n, wrote = recorded(name, old)  # still not a screened paper (or unreadable now): the row stays
            skipped, texts = skipped + n, texts + wrote
            continue
        gone = "; the corpus row an earlier scan wrote for it is removed" if check else ""
        if kind in ("paper", "several"):
            if at is not None:
                records[at] = None
            if kind == "paper":
                more, wrote = _attach(slug, src, name, value, text, attached)
                more[0] += gone
                lines.extend(more)
                texts += wrote
            else:
                lines.append("%s: not attached: its first %d pages carry the titles of several screened papers (%s), "
                             "so it cannot be told which one it is%s; its text is not used" % (
                                 name, TITLE_PAGES, ", ".join(value), gone))
            continue
        if kind == "doi":
            orig = next((x[1] for i, x in enumerate(records) if x is not None and i != at
                         and screening._same(x[1], value, "")), None)
            if orig:
                row = _row(value, name, "duplicate", "DUPLICATE", "same paper as %s" % (orig["doi"] or orig["title"]))
                text = None
            else:
                row = _row(value, name, "", "", "")
        elif kind == "cited":
            row = _row("", name, "exclude", "NO_DOI", "the DOI on its first page, %s, is a screened paper whose title "
                       "is not in its first %d pages, so it is taken as a citation; add the paper's own DOI to "
                       "screening.csv by hand" % (value, TITLE_PAGES))
        elif kind == "none":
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
                _write_text(slug, target, text)
                record_source(slug, name, stem + ".txt")
                texts += 1
        if at is None:
            records.append([None, row])
        else:
            records[at] = [None, row]
        new += 1
        if row["decision"] == "exclude":
            what = "excluded (%s)" % (row["note"].split(";")[0] if row["reason_code"] == "OTHER" else row["reason_code"])
        elif row["decision"] == "duplicate":
            what = "duplicate of %s" % row["doi"]
        else:
            what = row["doi"]
        lines.append("%s: %s%s%s" % (name, what, extra, gone))
    screening.save_records(slug, header, [r for r in records if r is not None])
    return new, skipped, texts, lines
