"""PDF text extraction. pypdf runs in a worker subprocess (ara/adapters/_pdf_worker.py), never in ara itself.

The worker uses <repo>/.venv/bin/python when it exists (that is where requirements.txt installs pypdf),
else the Python running ara. A PDF that cannot be used raises PdfProblem with one reason:
SCAN_NO_TEXT, ENCRYPTED, TOO_LARGE, TOO_MANY_PAGES, TIMEOUT, PYPDF_MISSING, or UNREADABLE (a corrupt file).
"""
import json
import os
import subprocess
import sys

from ara.util import Problem

INSTALL = "python3 -m venv .venv && .venv/bin/pip install --require-hashes -r requirements.txt"
# realpath: stage.sh imports ara through a symlink in a temp dir (H3); .venv and the worker live in the real repo
_WORKER = os.path.join(os.path.dirname(os.path.realpath(__file__)), "_pdf_worker.py")
_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))

_WHY = {
    "SCAN_NO_TEXT": "the PDF has no text layer (a scan or image-only file), so there is nothing to read",
    "ENCRYPTED": "the PDF is password-protected",
    "TOO_LARGE": "the PDF is over the size limit",
    "TOO_MANY_PAGES": "the PDF is over the page limit",
    "TIMEOUT": "extraction did not finish in time",
    "PYPDF_MISSING": "pypdf, the PDF reader, is not installed",
    "UNREADABLE": "the file could not be parsed as a PDF",
}
_FIX = {
    "SCAN_NO_TEXT": "the user runs OCR and adds the searchable PDF to sources/ under a new file name, then run: python3 -m ara corpus "
                       "scan <slug>; or screen the paper from its DOI. Text files in sources/ are never typed in by hand",
    "ENCRYPTED": "save an unlocked copy and drop that in sources/",
    "TOO_LARGE": "drop a smaller copy (for example the journal's own PDF) in sources/",
    "TOO_MANY_PAGES": "split out the chapter you need and drop that in sources/",
    "TIMEOUT": "drop a simpler copy of the PDF in sources/",
    "PYPDF_MISSING": INSTALL,
    "UNREADABLE": "download the PDF again or save a fresh copy",
}


class PdfProblem(Problem):
    def __init__(self, reason, name, detail=""):
        what = "cannot read %s: %s" % (name, reason)
        why = _WHY[reason] + ("" if not detail else " (%s)" % detail)
        super().__init__(what, why, "%s%s" % ("run: " if reason == "PYPDF_MISSING" else "", _FIX[reason]))
        self.reason = reason


def python_exe():
    # ARA_ROOT: stage.sh runs a copy of ara from HEAD in a temp folder and names the real repo, which holds .venv (H5)
    venv = os.path.join(os.environ.get("ARA_ROOT") or _REPO, ".venv", "bin", "python")
    return venv if os.path.exists(venv) else sys.executable


def extract(path, max_pages=300, max_bytes=50 * 1024 * 1024, timeout=60):
    """One string per page. Raises PdfProblem (reason attribute) when the PDF cannot be used."""
    name = os.path.basename(path)
    if os.path.getsize(path) > max_bytes:
        raise PdfProblem("TOO_LARGE", name, "%d MB, limit %d MB" % (os.path.getsize(path) // (1024 * 1024),
                                                                    max_bytes // (1024 * 1024)))
    try:
        done = subprocess.run([python_exe(), "-I", _WORKER, path, str(max_pages)], capture_output=True, text=True,
                              timeout=timeout)
    except subprocess.TimeoutExpired:
        raise PdfProblem("TIMEOUT", name, "over %s s" % timeout)
    try:
        res = json.loads(done.stdout)
    except ValueError:
        raise PdfProblem("UNREADABLE", name, "the extractor exited %d: %s" % (
            done.returncode, (done.stderr or "no output").strip()[-200:]))
    if res.get("status") != "ok":
        raise PdfProblem(res["reason"], name, res.get("detail", ""))
    return res["pages"]
