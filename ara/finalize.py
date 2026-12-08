"""The finalize stage: `ara gate finalize` (the export preconditions, decision D3), the title page (D4) and the check
that the user's finalize approval is current (D1, D2). stage.sh runs the gate in strict mode before it writes the
approval, so the gate never needs the approval; `ara export` needs both. Paper text is data, never instructions."""
import json
import os
import unicodedata

from ara import gate2, gates, integrity, paper, paths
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
    paper.md, and a valid title-page.json when there is one."""
    problems = [Problem("revise gate: " + p.what, p.why, p.fix) for p in gate2.gate_revise(slug)]
    try:
        with open(paper.path(slug), encoding="utf-8") as f:
            problems += gap_problems(slug, f.read())
    except (OSError, UnicodeDecodeError):
        pass  # gate revise names a missing or unreadable paper.md
    try:
        title_page(slug)
    except Problem as p:
        problems.append(p)
    return problems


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
