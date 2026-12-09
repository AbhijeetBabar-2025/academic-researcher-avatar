"""Pandoc, the one system tool ara uses: Markdown to DOCX. Every Pandoc call in ara goes through this module.

With ARA_FIXTURES set, the key "pandoc:path" (a path, or null for missing) replaces the PATH lookup, as the other
adapters answer from that file. Without the key, Pandoc is looked up on PATH.
"""
import json
import os
import re
import shutil
import subprocess
import tempfile

from ara.util import Problem

MIN_VERSION = (2, 9)
INSTALL = ("macOS: brew install pandoc; Debian/Ubuntu: sudo apt-get install pandoc; "
           "other systems: https://pandoc.org/installing.html")
TIMEOUT = 120
# The Markdown reader. Paper text is data: a body YAML block, raw HTML and raw TeX print as text instead of becoming
# metadata or a dropped raw block. The export needs only fenced_divs (custom styles) and raw_attribute ({=openxml}).
READER = "markdown-smart-yaml_metadata_block-raw_html-raw_tex"


def find():
    """The pandoc executable, or None."""
    fx = os.environ.get("ARA_FIXTURES")
    if fx:
        with open(fx, encoding="utf-8") as f:
            canned = json.load(f)
        if "pandoc:path" in canned:
            return canned["pandoc:path"]
    return shutil.which("pandoc")


def version(exe):
    """Pandoc's version as a tuple, e.g. (3, 1, 3); () when it cannot be run or read."""
    try:
        r = subprocess.run([exe, "--version"], capture_output=True, timeout=TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return ()
    m = re.search(r"(\d+(?:\.\d+)*)", r.stdout.decode("utf-8", "replace").split("\n", 1)[0])
    return tuple(int(n) for n in m.group(1).split(".")) if r.returncode == 0 and m else ()


def available():
    """(exe, "3.1.3"), or None when Pandoc is missing or older than MIN_VERSION."""
    exe = find()
    if not exe:
        return None
    v = version(exe)
    return (exe, ".".join(str(n) for n in v)) if v >= MIN_VERSION else None


def missing_problem(slug):
    """The notice export prints when there is no usable Pandoc. An old Pandoc is named, and the fix says to upgrade."""
    why = ("ara export writes paper.docx through Pandoc with the APA reference document; "
           "without it only paper-final.md is written")
    fix = "install Pandoc (%s), then run: python3 -m ara export %s" % (INSTALL, slug)
    exe = find()
    v = version(exe) if exe else ()
    if v and v < MIN_VERSION:
        why += "; the Pandoc at %s is version %s, older than %s" % (
            exe, ".".join(str(n) for n in v), ".".join(str(n) for n in MIN_VERSION))
        fix = "upgrade Pandoc to %s or newer (%s), then run: python3 -m ara export %s" % (
            ".".join(str(n) for n in MIN_VERSION), INSTALL, slug)
    return Problem("Pandoc is not installed (or older than 2.9), so no Word file was made", why, fix)


def _exe():
    exe = find()
    if not exe:
        raise Problem("Pandoc is not installed", "the Word file is made by Pandoc", "install Pandoc (%s)" % INSTALL)
    return exe


def _run(argv, what):
    try:
        r = subprocess.run(argv, capture_output=True, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        raise Problem(what, "Pandoc did not finish in %d seconds" % TIMEOUT, "run the same command again")
    except OSError as e:
        raise Problem(what, "Pandoc could not be started (%s)" % e, "check the Pandoc install: %s" % INSTALL)
    if r.returncode != 0:
        err = r.stderr.decode("utf-8", "replace").strip()[-2000:] or "no error message"
        raise Problem(what, "Pandoc exited with %d: %s" % (r.returncode, err),
                      "fix the cause Pandoc names, then run the same command again")
    return r.stdout


def default_reference_docx():
    """Pandoc's own default reference.docx, the input of ara.refdoc."""
    data = _run([_exe(), "--print-default-data-file", "reference.docx"], "could not read Pandoc's reference.docx")
    if not data.startswith(b"PK"):
        raise Problem("could not read Pandoc's reference.docx", "Pandoc printed something that is not a docx",
                      "check the Pandoc install: %s" % INSTALL)
    return data


def _remove(path):
    try:
        os.remove(path)
    except FileNotFoundError:
        pass


def to_docx(markdown, reference_doc, out_path):
    """Convert Markdown to out_path with the reference document. On any failure out_path does not exist."""
    folder = os.path.dirname(os.path.abspath(out_path))
    name = os.path.basename(out_path)
    md = None
    tmp = "%s.tmp.%d" % (out_path, os.getpid())
    ok = False
    try:
        exe = _exe()
        fd, md = tempfile.mkstemp(prefix=".%s." % name, suffix=".md", dir=folder)
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(markdown)
        _run([exe, "-f", READER, "-t", "docx", "--reference-doc", reference_doc, "-o", tmp, md],
             "Pandoc could not make %s" % name)
        try:
            os.replace(tmp, out_path)
        except OSError as e:
            raise Problem("could not write %s: %s" % (name, e), "Pandoc ran, but its output could not be moved "
                          "into place", "check that %s is writable and the disk has space, then run the same "
                          "command again" % folder)
        ok = True
    finally:
        if md:
            _remove(md)
        _remove(tmp)
        if not ok:
            _remove(out_path)  # an earlier file would be stale
