"""Worker for ara.adapters.pdf: python _pdf_worker.py <file> <max_pages>. Prints one JSON object on stdout.

Runs in its own process so a hostile or broken PDF can be timed out and cannot crash ara.
{"status": "ok", "pages": [...]} or {"status": "error", "reason": "<REASON>", "detail": "..."}.
"""
import json
import sys


def _out(obj):
    sys.stdout.write(json.dumps(obj))
    sys.stdout.flush()


def main(path, max_pages):
    try:
        from pypdf import PdfReader
    except ImportError:
        return _out({"status": "error", "reason": "PYPDF_MISSING"})
    try:
        reader = PdfReader(path)
        if reader.is_encrypted and not reader.decrypt(""):  # owner-password-only PDFs open with ""
            return _out({"status": "error", "reason": "ENCRYPTED"})
        n = len(reader.pages)
        if n > max_pages:
            return _out({"status": "error", "reason": "TOO_MANY_PAGES", "detail": "%d pages" % n})
        pages = [p.extract_text() or "" for p in reader.pages]
    except Exception as e:  # any parser failure is a recorded reason, not a crash
        return _out({"status": "error", "reason": "UNREADABLE", "detail": "%s: %s" % (type(e).__name__, e)})
    if not any(p.strip() for p in pages):
        return _out({"status": "error", "reason": "SCAN_NO_TEXT"})
    return _out({"status": "ok", "pages": pages})


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]))
