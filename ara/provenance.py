"""provenance.jsonl: who last wrote each paper.md section. `ara draft record` appends a line with the section's
current sha-256; the draft gate compares it to the file."""
import datetime
import json
import os
import re

from ara import paper, paths
from ara.util import Problem

AUTHORS = ("ai", "user")
_SHA = re.compile(r"[0-9a-f]{64}")
_TS = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d")


def path(slug):
    return os.path.join(paths.run_dir(slug), "provenance.jsonl")


def _find(p, slug, name):
    s = p.section(name)
    if s is None:
        have = ", ".join(x.name for x in p.sections) or "none"
        raise Problem("paper.md of %s has no section %r" % (slug, name), "its sections are: %s" % have,
                      "use one of those names exactly")
    return s


def record_many(slug, sections, author="ai"):
    """Append one line per section name (all names are checked first, so a bad name writes nothing). Returns the lines."""
    if author not in AUTHORS:
        raise Problem("unknown author %r" % author, "provenance records who wrote a section: ai or user",
                      "use --author ai or --author user")
    p = paper.read(slug)
    found = [_find(p, slug, n) for n in sections]
    ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    lines = [{"ts": ts, "section": s.name, "author": author, "sha256": s.sha256, "words": s.words} for s in found]
    with open(path(slug), "a", encoding="utf-8") as f:
        for ln in lines:
            f.write(json.dumps(ln, ensure_ascii=False) + "\n")
    return lines


def record(slug, section, author="ai"):
    """Append one provenance line for a section of paper.md and return it."""
    return record_many(slug, [section], author)[0]


def _invalid(n, ln):
    if not isinstance(ln, dict):
        return "is not a JSON object"
    ts, sec, au, sha, w = (ln.get(k) for k in ("ts", "section", "author", "sha256", "words"))
    if not (isinstance(ts, str) and _TS.match(ts)):
        return "has no ISO ts"
    if not (isinstance(sec, str) and sec):
        return "has no section"
    if au not in AUTHORS:
        return "has author %r, not ai or user" % (au,)
    if not (isinstance(sha, str) and _SHA.fullmatch(sha)):
        return "has no 64-hex sha256"
    if not (isinstance(w, int) and not isinstance(w, bool) and w >= 0):
        return "has no words count (an int of 0 or more)"
    return None


def load(slug):
    """(valid lines, Problems). A missing file is one Problem; every invalid line is one Problem."""
    p = path(slug)
    if not os.path.isfile(p):
        return [], [Problem("provenance.jsonl is missing in run %s" % slug,
                            "it records who wrote each section of paper.md",
                            'if no section was drafted yet, record each section you draft with: python3 -m ara draft '
                            'record %s "<Section>"; if sections were drafted before, the file was removed and with it '
                            "the user's own --author user lines: stop and ask the user" % slug)]
    try:
        with open(p, encoding="utf-8") as f:
            text = f.read()
    except UnicodeDecodeError as e:
        return [], [Problem("provenance.jsonl of %s is not UTF-8 text" % slug,
                            "%s: %s; only python3 -m ara draft record writes it, so it was changed by other means" % (p, e),
                            "stop and ask the user to repair it; the record of who wrote each section cannot be "
                            "rebuilt by the agent")]
    lines, problems = [], []
    for n, raw in enumerate(text.splitlines(), start=1):
        if not raw.strip():
            continue
        try:
            ln = json.loads(raw)
        except ValueError:
            ln = None
        why = "is not valid JSON" if ln is None and not raw.strip().startswith("null") else _invalid(n, ln)
        if why:
            problems.append(Problem("provenance.jsonl line %d %s" % (n, why),
                                    "each line needs ts, section, author (ai or user), sha256 and words",
                                    "stop and ask the user to repair it; only python3 -m ara draft record writes "
                                    "provenance.jsonl, and the agent never edits it"))
        else:
            lines.append(ln)
    return lines, problems
