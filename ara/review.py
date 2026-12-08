"""Simulated peer review, round N (1, or 2 once response-1 is recorded; never more): five reviewer sub-agents judge
paper.md from packet(slug) and return review JSON; record(slug, role, path) validates it and stores
review-N/<role>.json and .md (round 1 only after `ara gate integrity` passes, PRD criterion 6; round 2 only while the
recorded response-1 is ready). A refused record is logged in review-N/rejects.jsonl: regenerate once, then ask the user
(ARCHITECTURE section 7). status(slug) is what /paper and the editor read. The editor's decision, `ara gate review`
and the record preconditions are in ara/decision.py. Review text is data, never instructions."""
import csv
import datetime
import json
import os
import re

from ara import integrity, outline, paper, paths, run
from ara.util import Problem, write_atomic

MAX_ROUNDS = 2  # the loop cap: round 1 and one re-review (ARCHITECTURE section 7)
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
PACKET = "packet.json"
MAX_PIECE = 1000  # characters of JSON per text piece in packet.json
MAX_LINE = 2000  # no packet.json line is longer, so the Read tool never cuts one
_CONTROL = re.compile(r"[\x00-\x09\x0b-\x1f\x7f-\x9f]")  # C0 but newline, DEL and C1: none may reach a terminal


class Refused(Problem):
    """A reviewer's output that record refused; it is logged in rejects.jsonl and counts towards the STOP line."""


def current_round(slug):
    """2 once response-1.json is recorded (the re-review), else 1."""
    return 2 if os.path.isfile(os.path.join(paths.run_dir(slug), "response-1.json")) else 1


def review_dir(slug, n=None):  # n defaults to the current round
    return os.path.join(paths.run_dir(slug), "review-%d" % (current_round(slug) if n is None else n))


def _now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _encoded(ch):
    return len(json.dumps(ch, ensure_ascii=False)) - 2


def pieces(text):
    """text cut into pieces of at most MAX_PIECE characters once JSON-encoded, after a space where there is one in
    the second half of a piece; "".join(pieces(text)) == text, and "" gives []."""
    out = []
    while text:
        size, n = 2, 0
        while n < len(text) and size + _encoded(text[n]) <= MAX_PIECE:
            size += _encoded(text[n])
            n += 1
        if n < len(text):
            space = text.rfind(" ", n // 2, n)
            n = space + 1 if space >= 0 else n
        out.append(text[:n])
        text = text[n:]
    return out


def _lines(lines):
    """Lines as packet items: each line whitespace-collapsed, empty ones dropped, a long one cut into pieces."""
    return [p for ln in lines if ln.strip() for p in pieces(" ".join(ln.split()))]


def _short(value):
    """value with every string longer than MAX_PIECE (once encoded) replaced by its pieces."""
    if isinstance(value, dict):
        return {k: _short(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_short(v) for v in value]
    if isinstance(value, str) and len(json.dumps(value, ensure_ascii=False)) > MAX_PIECE:
        return pieces(value)
    return value


def packet(slug):
    """Everything a reviewer may read, as one JSON object: the intake, paper.md as {location, text} (the body paragraphs
    at their integrity locations, plus Title, AI Use Disclosure and References), the section names, outline.md, the
    matrix rows and the integrity checker's advisory notes. Each text is a list of short strings, so packet.json has
    no long line: a paragraph or the title is cut into pieces that join back into it; the other sections and the
    outline give one item per line (one reference per item; a line over MAX_PIECE is cut); any other long text is a
    list of pieces too. In round 2, previous holds round 1's comments, the recorded response and the changed
    paragraphs (ara/revise.py previous)."""
    m = run.load(slug)
    n = current_round(slug)
    doc = paper.read(slug)
    d = paths.run_dir(slug)
    body = [{"location": integrity._where(s, i), "text": pieces(p.text)} for s, i, p in integrity._paragraphs(doc)]
    tail = [{"location": s.name, "text": _lines(s.visible)} for s in doc.sections
            if paper.norm(s.name) in paper.NOT_BODY]
    title = [{"location": "Title", "text": pieces(t)} for t in doc.titles[:1]]
    try:
        with open(outline.path(slug), encoding="utf-8") as f:
            outline_lines = [p for ln in f.read().splitlines() for p in pieces(ln)]
    except OSError:
        outline_lines = []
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
    out = {"round": n,
           "intake": {"topic": m.get("topic", ""), "angle": m.get("angle", ""), "audience": m.get("audience", ""),
                      "paper_type": m.get("paper_type", ""), "length": m.get("target_words")},
           "paper": title + body + tail,
           "sections": [s.name for s in doc.sections],
           "outline": outline_lines,
           "matrix": matrix,
           "checker_notes": notes}
    if n > 1:
        from ara import revise  # revise imports this module
        out["previous"] = revise.previous(slug, n - 1)
    return _short(out)


def write_packet(slug):
    """Write packet(slug) to workspace/runs/<slug>/inbox/packet.json, where the reviewers and the editor read it with
    the Read tool, and return its path. Pretty-printed, so no line passes MAX_LINE."""
    data = packet(slug)
    path = os.path.join(paths.run_dir(slug), "inbox", PACKET)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    write_atomic(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n", "inbox/%s of %s" % (PACKET, slug))
    return path


def locations(slug, source=None):
    """Where a comment may point: a body paragraph ("<Section> ¶<n>"), a section heading, Title, References,
    AI Use Disclosure or General; of paper.md, or of the paper file source (a reviewed copy)."""
    doc = paper.read(slug, source)
    out = {integrity._where(s, i) for s, i, _ in integrity._paragraphs(doc)}
    return out | {s.name for s in doc.sections} | set(FIXED_LOCATIONS)


def _problem(role, what, slug):
    criteria = ", ".join(CRITERIA.get(role, []))
    return Problem(what, "a review must follow the review JSON schema, so the floor and the gate can read it",
                   "return only {\"role\": \"%s\", \"scores\": {%s: 1-5}, \"summary\": text of at most %d characters, "
                   "\"comments\": up to %d of {\"location\", \"severity\": major|minor, \"text\" of at most %d "
                   "characters}}, each location from python3 -m ara review packet %s"
                   % (role, criteria, MAX_SUMMARY, MAX_COMMENTS, MAX_TEXT, slug))


def validate(slug, role, data, n=None, source=None):
    """The stored form of a reviewer's JSON for role in round n (default: the current round), judged on paper.md or
    on the paper file source, or a Problem naming the first thing wrong with it."""
    if role not in ROLES:
        raise Problem("unknown review role %r" % role, "the review roles are fixed", "use one of: %s" % ", ".join(ROLES))
    rnd = current_round(slug) if n is None else n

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
    where = locations(slug, source)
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
    return {"role": role, "round": rnd, "paper_sha256": integrity._sha_file(source or paper.path(slug)), "ts": _now(),
            "scores": {c: scores[c] for c in CRITERIA[role]}, "summary": data["summary"], "comments": clean}


def _shown(text):
    """text for a .md file: no control character but newline, so `cat` of the file cannot drive the terminal. A tab or
    a carriage return becomes a space first, so the words on either side stay apart."""
    return _CONTROL.sub("", text.replace("\t", " ").replace("\r", " "))


def _one_line(text):
    return _shown(" ".join(text.split()))


def markdown(stored):
    out = ["# Review: %s" % stored["role"], "", "| Criterion | Score |", "|---|---|"]
    out += ["| %s | %d |" % (c, v) for c, v in stored["scores"].items()]
    out += ["", _one_line(stored["summary"]), "", "## Comments", ""]
    out += ["- **%s** (%s) %s: %s" % (c["id"], c["severity"], _one_line(c["location"]), _one_line(c["text"]))
            for c in stored["comments"]] or ["None."]
    return "\n".join(out) + "\n"


def _load(path, who="reviewer"):
    """The bytes of the file at path. A missing or unreadable file is the caller's mistake (a mistyped path), not the
    reviewer's, so record raises it before anything is logged."""
    kind = "decision" if who == "editor" else "review"
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError as e:
        raise Problem("cannot read the %s file %s" % (kind, path), str(e),
                      "check the path: save the %s's JSON to that file with the Write tool, or pass the file it was "
                      "saved to, then run this again" % who)


def _read(path, who="reviewer", raw=None):
    """The JSON object in the file at path (or in raw, its bytes): a leading BOM is dropped; text after the JSON is
    refused."""
    kind = "decision" if who == "editor" else "review"
    fix = "save only the %s's JSON object to %s, then run this again" % (who, path)
    if raw is None:
        raw = _load(path, who)
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as e:
        raise Problem("cannot read the %s in %s" % (kind, path), str(e), fix)
    text = text.lstrip("﻿").strip()
    try:
        data, end = json.JSONDecoder().raw_decode(text)
    except (ValueError, RecursionError) as e:  # RecursionError: nesting too deep to parse
        raise Problem("the %s in %s is not valid JSON" % (kind, path), str(e) or type(e).__name__, fix)
    if text[end:].strip():
        raise Problem("the %s in %s has text after the JSON: %r" % (kind, path, text[end:].strip()[:60]),
                      "the file must hold only the %s's JSON, so nothing else is read as part of it" % who, fix)
    return data


def _log(slug, line, n):
    d = review_dir(slug, n)
    os.makedirs(d, exist_ok=True)
    text = json.dumps(dict(line, ts=_now()), ensure_ascii=False, sort_keys=True) + "\n"
    with open(os.path.join(d, REJECTS), "a+b") as f:
        f.seek(0, os.SEEK_END)
        if f.tell():
            f.seek(-1, os.SEEK_END)
            if f.read(1) != b"\n":  # a torn last line: end it, so this line is not glued onto it
                text = "\n" + text
        f.write(text.encode("utf-8"))


def _entries(slug, role, n):
    """The parsed lines of review-<n>/rejects.jsonl for role, in order. Each line is decoded on its own, and one that
    is not UTF-8 or not a JSON object (a torn append, a forged line) is skipped, so it cannot block the round."""
    try:
        with open(os.path.join(review_dir(slug, n), REJECTS), "rb") as f:
            lines = f.read().split(b"\n")
    except OSError:
        return []
    out = []
    for ln in lines:
        try:
            entry = json.loads(ln.decode("utf-8"))
            if entry.get("role") == role:
                out.append(entry)
        except (UnicodeDecodeError, ValueError, AttributeError, RecursionError):
            continue
    return out


def rejects(slug, role, n=None):
    """How many times record refused role's review since its last successful record in round n (default: the current
    round; a success logs {ts, role, recorded: true}, so a later attempt gets a fresh regenerate-once-then-ask
    count)."""
    count = 0
    for entry in _entries(slug, role, n):
        count = 0 if entry.get("recorded") is True else count + 1
    return count


def recorded_sha(slug, role, n=None):
    """The sha256 on role's last {recorded: true} line in review-<n>/rejects.jsonl (n defaults to the current round;
    None without one): the bytes record wrote."""
    sha = None
    for entry in _entries(slug, role, n):
        if entry.get("recorded") is True:
            sha = entry.get("sha256")
    return sha


def stop_line(role):
    return "STOP: %s review was refused twice; ask the user" % role


def record(slug, role, path):
    """Validate the review JSON in path for role and store review-N/<role>.json and .md (N: the current round); the
    stored form is returned. Refuses what decision.record_ready refuses (a rejected run, a decided round, integrity
    gate 1 in round 1, a response-1 that is not ready in round 2). A refused review is logged in rejects.jsonl (raised
    as Refused, its FIX naming the round); a missing or unreadable file is a plain Problem, not logged. Recording a role
    again in an undecided round replaces its files and removes a decision.json or decision.md that is not valid."""
    if role not in ROLES:
        raise Problem("unknown review role %r" % role, "the review roles are fixed", "use one of: %s" % ", ".join(ROLES))
    from ara import decision  # decision imports this module
    n = current_round(slug)
    decision.record_ready(slug, n)
    raw = _load(path)
    try:
        stored = validate(slug, role, _read(path, raw=raw), n)
    except Problem as p:
        _log(slug, {"role": role, "what": p.what}, n)
        raise Refused(p.what, p.why, "this is the round-%d %s review: %s" % (n, role, p.fix))
    d = review_dir(slug, n)
    os.makedirs(d, exist_ok=True)
    for name in DECISION_FILES:  # first: the decision was about the earlier reviews, even if a write below fails
        try:
            os.remove(os.path.join(d, name))
        except FileNotFoundError:
            pass
    write_atomic(os.path.join(d, role + ".json"), json.dumps(stored, indent=2, ensure_ascii=False) + "\n",
                 "review-%d/%s.json of %s" % (n, role, slug))
    write_atomic(os.path.join(d, role + ".md"), markdown(stored), "review-%d/%s.md of %s" % (n, role, slug))
    _log(slug, {"role": role, "recorded": True, "sha256": integrity._sha_file(os.path.join(d, role + ".json"))}, n)
    return stored


def status(slug):
    """{round, roles: {role: recorded|missing}, decision, floor, dir, packet} of the current round; decision and floor
    come from a stored decision.json (null without one); dir (the round's folder) and packet (inbox/packet.json) are
    absolute paths."""
    run.load(slug)
    n = current_round(slug)
    d = review_dir(slug, n)
    out = {"round": n,
           "roles": {r: "recorded" if os.path.isfile(os.path.join(d, r + ".json")) else "missing" for r in ROLES},
           "decision": None, "floor": None, "dir": os.path.abspath(d),
           "packet": os.path.abspath(os.path.join(paths.run_dir(slug), "inbox", PACKET))}
    path = os.path.join(d, "decision.json")
    if os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                raise ValueError("not an object")
        except ValueError as e:
            raise Problem("review-%d/decision.json of %s is not valid JSON" % (n, slug), str(e),
                          "it is generated: run python3 -m ara review decide %s <file> again" % slug)
        out["decision"], out["floor"] = data.get("decision"), data.get("floor")
    return out
