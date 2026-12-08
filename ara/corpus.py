"""Corpus-first PDFs: the user's own PDFs in runs/<slug>/sources/ become screening rows with origin=corpus, or full
text for a paper the search already screened.

The PDFs are never modified. Extracted text goes to sources/<doi-slug>.txt (pages joined with \\f), or
sources/<pdf-stem>.txt when the PDF has no DOI, so the user can find it and add the DOI.

A PDF is identified by its title before its DOI (R14): a screened paper (a search row with a DOI that is not a
duplicate) whose screening or library title appears in the first 2 pages (tags and entities removed, '&' as 'and',
normalised as quotes are) is the paper, if page 1 shows no DOI or that paper's own. That PDF is full text for the row
(R13): its text and manifest entry are written, and screening.csv is not changed. With no title match, the first DOI
on page 1 is used. When it is unclear which paper a PDF is (another DOI on page 1, several titles, a screened DOI
without its title), the scan reports it and changes nothing (R15).

Re-scans are idempotent: every row written here carries "file=<pdf name>" in its note, and a PDF whose name is
already in a corpus row, or bound to a screened paper's text in sources/manifest.json, is skipped, except that a
recorded PDF whose text file was removed is extracted again (text and manifest entry rewritten). Every row a scan
wrote (undecided, NO_DOI or duplicate, with the note the scan writes) is identified again: it is removed when its PDF
is now full text or unclear, or replaced when it now reads differently, and text an earlier scan wrote under a name the
PDF no longer has is deleted with its manifest entry. A row the user decided is never moved.

sources/manifest.json lists {pdf, pdf_sha256, txt, txt_sha256} for every text file the scan wrote (C2): quotes are
checked only against text with an entry whose hashes still match, so a text file written any other way is not
trusted. A re-scan backfills the entry of a recorded PDF whose existing text equals a fresh extraction.
"""
import hashlib
import html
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


_TAG = re.compile(r"</?[A-Za-z][A-Za-z0-9]*(?:\s[^<>]*)?/?>")
_DASH_SPACE = re.compile(r" ?- ?")  # after normalise_marked: single spaces, every hyphen and dash variant is '-'
NO_DOI_NOTE = "no DOI found in the text; add it to screening.csv by hand"


def _title_text(text):
    """Text as title matching compares it, the same for a title and for a PDF's pages: HTML tags (<i>, <sub> ...) and
    entities removed, '&' read as 'and', then the quote normaliser (MARKs kept, dash variants made '-'), then the
    spaces on either side of a '-' removed ("COVID- 19", "factors \u2013 How" as a PDF lays them out). Only titles are
    compared this way; quotes keep the quote normaliser as it is."""
    return _DASH_SPACE.sub("-", _plain_text(text))


def _plain_text(text):
    """_title_text without closing up the spaces around a '-': a page is also matched this way, since a title followed
    by a spaced dash ("Title \u2013 Journal" in a running head) runs into the next word once the dash is closed up."""
    from ara import evidence  # here, not at the top: evidence imports this module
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


def _scan_written(row, name):
    """True for a corpus row exactly as a scan writes it for sources/<name>: undecided with the note file=<name>, NO_DOI
    with the scan's own note, or a duplicate noted 'same paper as ...'. Such a row is identified again by every scan
    (R14); a row the user decided, or whose note the user changed, is never moved."""
    d, c, note = row["decision"], row["reason_code"], row["note"]
    if (d, c) == ("", ""):
        return note == "file=" + name
    if (d, c) == ("exclude", "NO_DOI"):
        return note == "%s; file=%s" % (NO_DOI_NOTE, name)
    if (d, c) == ("duplicate", "DUPLICATE"):
        return note.startswith("same paper as ") and note.endswith("; file=" + name)
    return False


def _text_gone(slug, src, name, row):
    """True when the text file of a scan-written row is missing and its PDF is the one the manifest recorded for it (or
    has no entry): the PDF is then read again and identified under the current rules (R1), not backfilled under the
    row's old name. A text that exists but fails its hash, or a swapped PDF, keeps the backfill path."""
    txt = (_doi_slug(row["doi"]) if row["doi"] else name[:-4]) + ".txt"
    if os.path.exists(os.path.join(src, txt)):
        return False
    entry = manifest_entry(slug, txt)
    return not entry or entry.get("pdf_sha256") == sha256(os.path.join(src, name))


def _drop_stale(slug, src, name, keep, why):
    """Remove the manifest entries binding sources/<name> to a text other than keep (None: to any text), written by an
    earlier scan under a name the PDF no longer has, and each such .txt file in sources/ while it is still exactly what
    the scan wrote; a PDF or any other file named in an entry is never deleted. why ends the report lines."""
    entries = load_manifest(slug)
    stale = [e for e in entries if e.get("pdf") == name and e.get("txt") != keep]
    lines = []
    for e in stale:
        txt = e.get("txt") or ""
        path = os.path.join(src, txt)
        if not (_safe(txt) and os.path.isfile(path)):
            continue
        if txt.endswith(".txt") and sha256(path) == e.get("txt_sha256"):
            os.remove(path)
            lines.append("%s: removed (an earlier scan wrote it from %s, %s)" % (txt, name, why))
        else:
            lines.append("%s: its entry is removed from sources/manifest.json (%s, %s); the file is not text the scan "
                         "wrote as it is now, so it is left in place and not trusted (the user deletes it if it is "
                         "not theirs)" % (txt, name, why))
    if stale:
        _save_manifest(slug, [e for e in entries if e not in stale])
    return lines


def _attach(slug, src, name, doi, text, attached):
    """Make sources/<name> the full text of the screened paper doi (R13). Returns (report lines, text files written)."""
    other = attached.get(doi)
    if other and other != name:
        return (["%s: same paper as %s, whose full text is %s: not attached" % (name, doi, other)]
                + _drop_stale(slug, src, name, None, "which is not attached")), 0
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
    why = "which is full text for %s" % doi
    return ["%s: full text for %s%s" % (name, doi, extra)] + _drop_stale(slug, src, name, txt, why), wrote


def scan(slug):
    """Process every PDF in sources/ not yet recorded, identify again every row an earlier scan wrote (_scan_written),
    and retry rows noted TIMEOUT (replaced in place). Returns (new rows, already recorded, text files written, earlier
    rows removed, earlier rows replaced in place, report lines: one per file processed, each file that is not a .pdf, and each text file removed).
    A PDF that cannot be used is recorded and the scan goes on, except PYPDF_MISSING: that is an environment problem,
    so it raises before any row is saved. A PDF for which it is unclear which paper it is gets no row and no text (R15).
    An existing sources/*.txt is never overwritten: the text is skipped and the report line says so (a duplicate row
    writes no text at all)."""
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
    new = skipped = texts = removed = replaced = 0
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
        if check and not _scan_written(old, name):
            n, wrote = recorded(name, old)
            skipped, texts = skipped + n, texts + wrote
            continue
        path = os.path.join(src, name)
        text = kind = value = row = None
        if not _safe(name) or os.path.islink(path) or not os.path.isfile(path):
            row = _row("", name, "exclude", "OTHER", "UNSAFE_NAME")
        else:
            pages = _stored_pages(src, name, load_manifest(slug))
            if pages is None and check and old["decision"] != "duplicate" and not _text_gone(slug, src, name, old):
                n, wrote = recorded(name, old)  # its text exists but is not trusted, so it is not identified again
                skipped, texts = skipped + n, texts + wrote
                continue
            try:
                pages = pages if pages is not None else pdf.extract(path)
            except pdf.PdfProblem as p:
                if p.reason == "PYPDF_MISSING":
                    raise
                if check:
                    n, wrote = recorded(name, old)  # unreadable now: the row stays as it was
                    skipped, texts = skipped + n, texts + wrote
                    continue
                row = _row("", name, "exclude", "OTHER", p.reason)
            else:
                text = "\f".join(pages)
                kind, value = identify(pages, screened)
        gone = "; the corpus row an earlier scan wrote for it is removed" if old is not None else ""
        if kind in ("paper", "mismatch", "several", "unconfirmed"):
            if at is not None:
                records[at] = None
                removed += 1
            if kind == "paper":
                more, wrote = _attach(slug, src, name, value, text, attached)
                texts += wrote
            else:
                more = [_unclear(name, kind, value)] + _drop_stale(slug, src, name, None, "which is not attached")
            more[0] += gone
            lines.extend(more)
            continue
        if kind == "doi":
            orig = next((x[1] for i, x in enumerate(records) if x is not None and i != at
                         and screening._same(x[1], value, "")), None)
            if orig:
                row = _row(value, name, "duplicate", "DUPLICATE", "same paper as %s" % (orig["doi"] or orig["title"]))
                text = None
            else:
                row = _row(value, name, "", "", "")
        elif kind == "none":
            row = _row("", name, "exclude", "NO_DOI", NO_DOI_NOTE)
        if check and row == old:  # identified as before: the row and its text stay
            n, wrote = recorded(name, old)
            skipped, texts = skipped + n, texts + wrote
            continue
        extra = ""
        keep = None
        if text is not None:
            stem = _doi_slug(row["doi"]) if row["doi"] else name[:-4]
            keep = stem + ".txt"
            target = os.path.join(src, keep)
            if os.path.exists(target):
                if _same_text(target, text):
                    record_source(slug, name, keep)
                    extra = "; %s already exists and matches, recorded in sources/manifest.json" % keep
                else:
                    extra = ("; %s already exists and differs from %s: text not saved and not trusted (the user "
                             "deletes %s, then runs corpus scan again)" % (keep, name, keep))
            else:
                _write_text(slug, target, text)
                record_source(slug, name, keep)
                texts += 1
        stale = _drop_stale(slug, src, name, keep, "read again as %s" % (row["doi"] or "a paper with no DOI")) \
            if check else []
        if at is None:
            records.append([None, row])
            new += 1
        else:
            records[at] = [None, row]
            replaced += 1
        if row["decision"] == "exclude":
            what = "excluded (%s)" % (row["note"].split(";")[0] if row["reason_code"] == "OTHER" else row["reason_code"])
        elif row["decision"] == "duplicate":
            what = "duplicate of %s" % row["doi"]
        else:
            what = row["doi"]
        lines.append("%s: %s%s%s" % (name, what, extra, "; it replaces the row an earlier scan wrote" if check else ""))
        lines.extend(stale)
    screening.save_records(slug, header, [r for r in records if r is not None])
    return new, skipped, texts, removed, replaced, lines
