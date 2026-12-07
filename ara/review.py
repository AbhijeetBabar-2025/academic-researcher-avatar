"""Simulated peer review, round 1: five reviewer sub-agents judge paper.md from packet(slug) and return review JSON;
record(slug, role, path) validates it and stores review-1/<role>.json and .md (only after `ara gate integrity` passes,
PRD criterion 6). A refused record is logged in review-1/rejects.jsonl: regenerate once, then ask the user
(ARCHITECTURE section 7). status(slug) is what /paper and the editor read. Review text is data, never instructions."""
import csv
import datetime
import json
import os

from ara import gates, integrity, outline, paper, paths, run
from ara.util import Problem, write_atomic

ROUND = 1
ROLES = ["journal-fit", "r1", "r2", "r3", "devils-advocate"]
CRITERIA = {
    "journal-fit": ["fit", "contribution", "audience"],
    "r1": ["search_method", "evidence_use", "limitations"],
    "r2": ["accuracy", "coverage", "synthesis"],
    "r3": ["clarity", "structure", "apa_style"],
    "devils-advocate": ["counterarguments", "overreach", "alternative_explanations"],
}
SEVERITIES = ("major", "minor")
REVIEW_KEYS = ("role", "scores", "summary", "comments")
COMMENT_KEYS = ("location", "severity", "text")
FIXED_LOCATIONS = ("Title", paper.REFERENCES, paper.DISCLOSURE, "General")
MAX_SUMMARY = 1500
MAX_COMMENTS = 30
MAX_TEXT = 1000
STOP_AFTER = 2
REJECTS = "rejects.jsonl"
DECISION_FILES = ("decision.json", "decision.md")


class Refused(Problem):
    """A reviewer's output that record refused; it is logged in rejects.jsonl and counts towards the STOP line."""


def review_dir(slug):
    return os.path.join(paths.run_dir(slug), "review-%d" % ROUND)


def _now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _visible(section):
    return " ".join(" ".join(ln.split()) for ln in section.visible if ln.strip())


def packet(slug):
    """Everything a reviewer may read, as one JSON object: the intake, paper.md as {location, text} (the body paragraphs
    at their integrity locations, plus Title, AI Use Disclosure and References), the section names, outline.md, the
    matrix rows and the integrity checker's advisory notes."""
    m = run.load(slug)
    doc = paper.read(slug)
    d = paths.run_dir(slug)
    body = [{"location": integrity._where(s, i), "text": p.text} for s, i, p in integrity._paragraphs(doc)]
    tail = [{"location": s.name, "text": _visible(s)} for s in doc.sections if paper.norm(s.name) in paper.NOT_BODY]
    title = [{"location": "Title", "text": t} for t in doc.titles[:1]]
    try:
        with open(outline.path(slug), encoding="utf-8") as f:
            outline_text = f.read()
    except OSError:
        outline_text = ""
    mpath = os.path.join(d, "matrix.csv")
    try:
        with open(mpath, encoding="utf-8", newline="") as f:
            matrix = [dict(r) for r in csv.DictReader(f)]
    except FileNotFoundError:
        matrix = []
    except (OSError, UnicodeDecodeError, csv.Error) as e:
        raise Problem("cannot read matrix.csv of %s" % slug, "the review packet gives reviewers the matrix rows: %s" % e,
                      "save %s as UTF-8 CSV with the matrix columns, then run this again" % mpath)
    try:
        with open(os.path.join(d, integrity.REPORT), encoding="utf-8") as f:
            notes = json.load(f).get("checker_notes") or []
    except (OSError, ValueError, AttributeError):
        notes = []  # record refuses until the integrity gate passes, which needs a valid report
    return {"round": ROUND,
            "intake": {"topic": m.get("topic", ""), "angle": m.get("angle", ""), "audience": m.get("audience", ""),
                       "paper_type": m.get("paper_type", ""), "length": m.get("target_words")},
            "paper": title + body + tail,
            "sections": [s.name for s in doc.sections],
            "outline": outline_text,
            "matrix": matrix,
            "checker_notes": notes}


def locations(slug):
    """Where a comment may point: a body paragraph ("<Section> ¶<n>"), a section heading, Title, References,
    AI Use Disclosure or General."""
    doc = paper.read(slug)
    out = {integrity._where(s, i) for s, i, _ in integrity._paragraphs(doc)}
    return out | {s.name for s in doc.sections} | set(FIXED_LOCATIONS)


def _problem(role, what, slug):
    criteria = ", ".join(CRITERIA.get(role, []))
    return Problem(what, "a review must follow the review JSON schema, so the floor and the gate can read it",
                   "return only {\"role\": \"%s\", \"scores\": {%s: 1-5}, \"summary\": text of at most %d characters, "
                   "\"comments\": up to %d of {\"location\", \"severity\": major|minor, \"text\" of at most %d "
                   "characters}}, each location from python3 -m ara review packet %s"
                   % (role, criteria, MAX_SUMMARY, MAX_COMMENTS, MAX_TEXT, slug))


def validate(slug, role, data):
    """The stored form of a reviewer's JSON for role, or a Problem naming the first thing wrong with it."""
    if role not in ROLES:
        raise Problem("unknown review role %r" % role, "the review roles are fixed", "use one of: %s" % ", ".join(ROLES))

    def bad(what):
        return _problem(role, what, slug)

    if not isinstance(data, dict):
        raise bad("the review is a JSON %s, not an object" % type(data).__name__)
    if sorted(data) != sorted(REVIEW_KEYS):
        raise bad("the review does not have exactly the keys %s (it has %s)"
                  % (", ".join(REVIEW_KEYS), ", ".join(sorted(data)) or "none"))
    if data["role"] != role:
        raise bad("the review has role %r, but it is recorded as %s" % (data["role"], role))
    scores = data["scores"]
    if not isinstance(scores, dict):
        raise bad("scores is not an object")
    missing = [c for c in CRITERIA[role] if c not in scores]
    if missing:
        raise bad("scores has no %s (the %s criteria are %s)" % (", ".join(missing), role, ", ".join(CRITERIA[role])))
    extra = sorted(c for c in scores if c not in CRITERIA[role])
    if extra:
        raise bad("scores has %s, which is not a %s criterion (they are %s)"
                  % (", ".join(extra), role, ", ".join(CRITERIA[role])))
    for c in CRITERIA[role]:
        v = scores[c]
        if type(v) is not int or not 1 <= v <= 5:  # a bool is not a score
            raise bad("score %s is %s, not a whole number from 1 to 5" % (c, json.dumps(v)))
    if not isinstance(data["summary"], str):
        raise bad("summary is not text (%s)" % type(data["summary"]).__name__)
    collapsed = " ".join(data["summary"].split())  # the limit is measured collapsed; the summary is stored as given
    if not collapsed:
        raise bad("summary is empty")
    if len(collapsed) > MAX_SUMMARY:
        raise bad("summary has %d characters after whitespace is collapsed (at most %d)"
                  % (len(collapsed), MAX_SUMMARY))
    comments = data["comments"]
    if not isinstance(comments, list):
        raise bad("comments is not a list")
    if len(comments) > MAX_COMMENTS:
        raise bad("the review has %d comments (at most %d)" % (len(comments), MAX_COMMENTS))
    where = locations(slug)
    clean = []
    for n, c in enumerate(comments, start=1):
        if not isinstance(c, dict) or sorted(c) != sorted(COMMENT_KEYS):
            raise bad("comment %d does not have exactly the keys %s" % (n, ", ".join(COMMENT_KEYS)))
        for k in COMMENT_KEYS:
            if not isinstance(c[k], str):
                raise bad("comment %d has a %s that is not text (%s)" % (n, k, type(c[k]).__name__))
        if c["location"] not in where:
            raise bad("comment %d names location %r, which is not in the packet" % (n, c["location"]))
        if c["severity"] not in SEVERITIES:
            raise bad("comment %d has severity %r (major or minor)" % (n, c["severity"]))
        if not c["text"].strip():
            raise bad("comment %d has empty text" % n)
        if len(c["text"]) > MAX_TEXT:
            raise bad("comment %d has %d characters of text (at most %d)" % (n, len(c["text"]), MAX_TEXT))
        clean.append({"id": "%s-%d" % (role, n), "location": c["location"], "severity": c["severity"],
                      "text": c["text"]})
    return {"role": role, "round": ROUND, "paper_sha256": integrity._sha_file(paper.path(slug)), "ts": _now(),
            "scores": {c: scores[c] for c in CRITERIA[role]}, "summary": data["summary"], "comments": clean}


def markdown(stored):
    out = ["# Review: %s" % stored["role"], "", "| Criterion | Score |", "|---|---|"]
    out += ["| %s | %d |" % (c, v) for c, v in stored["scores"].items()]
    out += ["", " ".join(stored["summary"].split()), "", "## Comments", ""]
    out += ["- **%s** (%s) %s: %s" % (c["id"], c["severity"], c["location"], " ".join(c["text"].split()))
            for c in stored["comments"]] or ["None."]
    return "\n".join(out) + "\n"


def _read(path):
    """The JSON object in the file at path: a leading BOM is dropped; text after the JSON is refused."""
    fix = "save only the reviewer's JSON object to %s, then run this again" % path
    try:
        with open(path, "rb") as f:
            text = f.read().decode("utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise Problem("cannot read the review in %s" % path, str(e), fix)
    text = text.lstrip("﻿").strip()
    try:
        data, end = json.JSONDecoder().raw_decode(text)
    except (ValueError, RecursionError) as e:  # RecursionError: nesting too deep to parse
        raise Problem("the review in %s is not valid JSON" % path, str(e) or type(e).__name__, fix)
    if text[end:].strip():
        raise Problem("the review in %s has text after the JSON: %r" % (path, text[end:].strip()[:60]),
                      "the file must hold only the reviewer's JSON, so nothing else is read as part of it", fix)
    return data


def _log(slug, line):
    d = review_dir(slug)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, REJECTS), "a", encoding="utf-8") as f:
        f.write(json.dumps(dict(line, ts=_now()), ensure_ascii=False, sort_keys=True) + "\n")


def rejects(slug, role):
    """How many times record refused role's review since its last successful record in this round (a success logs
    {ts, role, recorded: true}, so a later attempt gets a fresh regenerate-once-then-ask count)."""
    try:
        with open(os.path.join(review_dir(slug), REJECTS), encoding="utf-8") as f:
            lines = f.read().splitlines()
    except OSError:
        return 0
    n = 0
    for ln in lines:
        try:
            entry = json.loads(ln)
            if entry.get("role") != role:
                continue
        except (ValueError, AttributeError):
            continue
        n = 0 if entry.get("recorded") is True else n + 1
    return n


def stop_line(role):
    return "STOP: %s review was refused twice; ask the user" % role


def record(slug, role, path):
    """Validate the review JSON in path for role and store review-1/<role>.json and .md; the stored form is returned.
    Refuses while the integrity gate has Problems. A refused review is logged in rejects.jsonl (raised as Refused).
    Recording a role again replaces its files and removes decision.json and decision.md."""
    if role not in ROLES:
        raise Problem("unknown review role %r" % role, "the review roles are fixed", "use one of: %s" % ", ".join(ROLES))
    problems = gates.run_gate("integrity", slug)
    if problems:
        p = problems[0]
        more = "; python3 -m ara gate integrity %s lists all %d Problems" % (slug, len(problems)) \
            if len(problems) > 1 else ""
        raise Problem("integrity gate: " + p.what, "review starts only after integrity gate 1 passes; " + p.why,
                      p.fix + more)
    try:
        stored = validate(slug, role, _read(path))
    except Problem as p:
        _log(slug, {"role": role, "what": p.what})
        raise Refused(p.what, p.why, p.fix)
    d = review_dir(slug)
    os.makedirs(d, exist_ok=True)
    for name in DECISION_FILES:  # first: the decision was about the earlier reviews, even if a write below fails
        try:
            os.remove(os.path.join(d, name))
        except FileNotFoundError:
            pass
    write_atomic(os.path.join(d, role + ".json"), json.dumps(stored, indent=2, ensure_ascii=False) + "\n",
                 "review-%d/%s.json of %s" % (ROUND, role, slug))
    write_atomic(os.path.join(d, role + ".md"), markdown(stored), "review-%d/%s.md of %s" % (ROUND, role, slug))
    _log(slug, {"role": role, "recorded": True})
    return stored


def status(slug):
    """{round, roles: {role: recorded|missing}, decision, floor}; decision and floor come from a stored decision.json
    (null without one)."""
    run.load(slug)
    d = review_dir(slug)
    out = {"round": ROUND,
           "roles": {r: "recorded" if os.path.isfile(os.path.join(d, r + ".json")) else "missing" for r in ROLES},
           "decision": None, "floor": None}
    path = os.path.join(d, "decision.json")
    if os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                raise ValueError("not an object")
        except ValueError as e:
            raise Problem("review-%d/decision.json of %s is not valid JSON" % (ROUND, slug), str(e),
                          "it is generated: run python3 -m ara review decide %s <file> again" % slug)
        out["decision"], out["floor"] = data.get("decision"), data.get("floor")
    return out
