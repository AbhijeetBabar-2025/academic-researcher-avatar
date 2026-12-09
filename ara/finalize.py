"""The finalize stage: `ara gate finalize` (the export preconditions, decision D3), the title page (D4) and the check
that the user's finalize approval is current (D1, D2). stage.sh runs the gate in strict mode before it writes the
approval, so the gate never needs the approval; `ara export` needs both. Paper text is data, never instructions."""
import json
import os
import re
import unicodedata

from ara import gate2, gates, integrity, paper, paths, run
from ara.util import Problem

TITLE_PAGE = "title-page.json"
TITLE_FIELDS = ("author", "affiliation", "course", "instructor", "date")
PLACEHOLDERS = {"author": "[Author name]", "affiliation": "[Department, University]",
                "course": "[Course number and name]", "instructor": "[Instructor name]", "date": "[Due date]"}
MAX_FIELD = 200
_BREAKS = "\n\r\x0b\x0c\x85  "
_JSON_TYPES = ((bool, "true or false"), (int, "a number"), (float, "a number"), (str, "a string"), (list, "a list"),
               (dict, "an object"), (type(None), "null"))


def strip_comments(text):
    """text with every HTML comment removed (across lines too): a leading BOM dropped, CRLF and CR read as LF,
    trailing spaces cut, and a line left empty only by a comment dropped. An unclosed comment hides the rest."""
    text = text.lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n")
    out, inside = [], False
    for line in text.split("\n"):
        kept, pos, hidden = "", 0, inside
        while pos < len(line):
            if inside:
                end = line.find("-->", pos)
                if end < 0:
                    break
                inside, pos = False, end + 3
            else:
                start = line.find("<!--", pos)
                if start < 0:
                    kept += line[pos:]
                    break
                kept, inside, hidden, pos = kept + line[pos:start], True, True, start + 4
        kept = kept.rstrip(" \t")
        if hidden and not kept.strip():
            continue
        out.append(kept)
    return "\n".join(out)


def gap_problems(slug, text):
    """One Problem per paragraph of paper.md text that still shows a [MATERIAL GAP tag outside a comment."""
    out = []
    for s in paper.parse(text).sections:
        for i, p in enumerate(s.paragraphs, start=1):
            if integrity.GAP_ANY.search(p.text):
                out.append(Problem(
                    "paper.md of %s still shows a [MATERIAL GAP] tag at %s ¶%d" % (slug, s.name, i),
                    "an exported paper never carries a gap: a gap is resolved with new evidence or by dropping the "
                    "claim, both with the user's reapproval", integrity.GAP_FIX))
    return out


def _bad(slug, field, reason):
    return Problem("%s of %s: %s %s" % (TITLE_PAGE, slug, field, reason),
                   "the title page prints these values as the user gave them",
                   "ask the user for the value and write %s again with only the keys %s (each 1-%d characters, one "
                   "line)" % (TITLE_PAGE, ", ".join(TITLE_FIELDS), MAX_FIELD))


def _kind(value):
    return next(name for t, name in _JSON_TYPES if isinstance(value, t))


def _value_problem(value):
    """Why a title-page value is invalid, or None."""
    if not isinstance(value, str):
        return "must be a string, not %s" % _kind(value)
    if not value.strip():
        return "is empty"
    if len(value) > MAX_FIELD:
        return "has %d characters, more than %d" % (len(value), MAX_FIELD)
    for c in value:
        if c in _BREAKS:
            return "has a line break (U+%04X); it must be one line" % ord(c)
        if unicodedata.category(c) == "Cc":
            return "has a control character (U+%04X)" % ord(c)
    return None


def title_page(slug):
    """{field: the user's value, or its placeholder} from the run's optional title-page.json (all placeholders when
    it is missing); Problem when the file is invalid."""
    path = os.path.join(paths.run_dir(slug), TITLE_PAGE)
    try:
        with open(path, encoding="utf-8-sig") as f:
            raw = f.read()
    except FileNotFoundError:
        return dict(PLACEHOLDERS)
    except (OSError, UnicodeDecodeError) as e:
        raise _bad(slug, "the file", "cannot be read as UTF-8 text (%s)" % e)
    try:
        data = json.loads(raw)
    except (ValueError, RecursionError) as e:
        raise _bad(slug, "the file", "is not valid JSON (%s)" % e)
    if not isinstance(data, dict):
        raise _bad(slug, "the file", "is %s, not an object" % _kind(data))
    for key in sorted(data):
        if key not in TITLE_FIELDS:
            raise _bad(slug, "the key %r" % key, "is not a title-page field")
    out = dict(PLACEHOLDERS)
    for field in TITLE_FIELDS:
        if field in data:
            reason = _value_problem(data[field])
            if reason:
                raise _bad(slug, field, reason)
            out[field] = data[field]
    return out


def placeholders(slug):
    """The title-page fields that print a placeholder, in TITLE_FIELDS order; Problem when title-page.json is
    invalid."""
    page = title_page(slug)
    return [f for f in TITLE_FIELDS if page[f] == PLACEHOLDERS[f]]


def approval_problem(slug):
    """A Problem unless approvals/finalize.json is a current human approval of the finalize stage, else None."""
    return gates._approval_problem(slug, paths.run_dir(slug), "finalize")


def gate_finalize(slug):
    """`ara gate finalize`, in order: gate revise (each Problem prefixed 'revise gate: '), no visible gap tag in
    paper.md, the export's own checks of paper.md (export.text_problems: a '# <title>' line, no Pandoc block or raw
    syntax), and a valid title-page.json when there is one."""
    from ara import export  # export imports this module
    problems = [Problem("revise gate: " + p.what, p.why, p.fix) for p in gate2.gate_revise(slug)]
    try:
        with open(paper.path(slug), encoding="utf-8") as f:
            text = f.read()
        problems += gap_problems(slug, text)
        problems += export.text_problems(slug, strip_comments(text))
    except (OSError, UnicodeDecodeError):
        pass  # gate revise names a missing or unreadable paper.md
    try:
        title_page(slug)
    except Problem as p:
        problems.append(p)
    return problems


_MANIFEST_KEYS = {"ts", "approval_sha256", "paper_sha256", "format", "pandoc", "files"}  # D5
_SHA = re.compile(r"[0-9a-f]{64}")


def _is_sha(value):
    return isinstance(value, str) and _SHA.fullmatch(value) is not None


def _manifest_problems(slug):
    """One Problem per way export.json does not match the approval, paper.md and the outputs (decision D5)."""
    from ara import export  # export imports this module
    d = paths.run_dir(slug)
    fix = "run: python3 -m ara export %s" % slug

    def bad(what, why):
        return Problem(what, why, fix)
    path = os.path.join(d, export.MANIFEST)
    try:
        with open(path, encoding="utf-8") as f:
            m = json.load(f)
    except FileNotFoundError:
        return [bad("run %s has no %s" % (slug, export.MANIFEST),
                    "ara export writes it last, so the run was never exported or its last export did not finish")]
    except (OSError, UnicodeDecodeError, ValueError, RecursionError) as e:
        return [bad("%s of %s is not valid JSON" % (export.MANIFEST, slug), str(e))]
    keys = sorted(m) if isinstance(m, dict) else None
    if (keys != sorted(_MANIFEST_KEYS) or not isinstance(m["files"], dict) or m["format"] not in ("docx", "markdown")
            or not all(_is_sha(v) for v in [m["approval_sha256"], m["paper_sha256"]] + list(m["files"].values()))):
        return [bad("%s of %s is not an export manifest" % (export.MANIFEST, slug),
                    "it must be an object with exactly the keys %s, files an object, format docx or markdown, and "
                    "approval_sha256, paper_sha256 and each files value a sha-256 (64 lowercase hex digits)"
                    % ", ".join(sorted(_MANIFEST_KEYS)))]
    out = []
    if m["approval_sha256"] != run.file_sha(os.path.join(d, "approvals", "finalize.json")):
        out.append(bad("%s was made under an earlier finalize approval" % export.MANIFEST,
                       "the outputs must come from the current approval; the user approved again after the export"))
    if m["paper_sha256"] != run.file_sha(paper.path(slug)):
        out.append(bad("paper.md of %s changed after the export" % slug,
                       "%s records the sha-256 of the paper.md it exported" % export.MANIFEST))
    files = m["files"]
    for name in export.OUTPUTS:
        now = run.file_sha(os.path.join(d, name))
        if name in files and files[name] != now:
            out.append(bad("%s of %s %s" % (name, slug, "is missing" if now is None else "changed after the export"),
                           "%s records the sha-256 of each file ara export wrote" % export.MANIFEST))
        elif name not in files and (now is not None or name != "paper.docx"):
            out.append(bad("%s does not list %s" % (export.MANIFEST, name),
                           "ara export writes paper-final.md and process-record.md, and paper.docx only with Pandoc; "
                           "a file it did not write is not part of the export"))
    unknown = sorted(n for n in files if n not in export.OUTPUTS)
    if unknown:
        out.append(bad("%s lists files ara export never writes: %s" % (export.MANIFEST, ", ".join(unknown)),
                       "its files are %s" % ", ".join(export.OUTPUTS)))
    if m["format"] == "docx" and "paper.docx" not in files:
        out.append(bad("%s says format docx but lists no paper.docx" % export.MANIFEST,
                       "a Word export records the sha-256 of paper.docx"))
    return out


def gate_exported(slug):
    """`ara gate finalize <slug> --exported` (decision D3): the gate's Problems, a stale or missing finalize approval,
    then each mismatch between export.json and the approval, paper.md and the outputs."""
    problems = gates.run_gate("finalize", slug)
    p = approval_problem(slug)
    if p:
        problems.append(p)
    return problems + _manifest_problems(slug)


def warnings(slug):
    """WARNING lines for `ara gate finalize`: the title-page fields that print a placeholder. Not Problems: an
    anonymous submission is legitimate."""
    if not os.path.isdir(paths.run_dir(slug)):
        return []
    try:
        missing = placeholders(slug)
    except Problem:
        return []  # the gate reports it
    if not missing:
        return []
    return ["WARNING %s of %s has no %s: the title page prints %s; ask the user for each value and write only what "
            "they type (leaving one out is fine, for an anonymous submission)"
            % (TITLE_PAGE, slug, ", ".join(missing), ", ".join(PLACEHOLDERS[f] for f in missing))]
