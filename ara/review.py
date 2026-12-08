"""Simulated peer review, round 1: five reviewer sub-agents judge paper.md from packet(slug) and return review JSON;
record(slug, role, path) validates it and stores review-1/<role>.json and .md (only after `ara gate integrity` passes,
PRD criterion 6). A refused record is logged in review-1/rejects.jsonl: regenerate once, then ask the user
(ARCHITECTURE section 7). status(slug) is what /paper and the editor read. decide(slug, path) records the editor's
decision, never lighter than decision_floor(reviews); gate(slug) is `ara gate review`. Review text is data, never
instructions."""
import csv
import datetime
import json
import os
import re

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
DECISIONS = ("accept", "minor", "major", "reject")  # lightest first; the editor may go stricter than the floor
LABELS = {"accept": "accept", "minor": "minor revision", "major": "major revision", "reject": "reject"}
EDITOR_KEYS = ("decision", "rationale")
DECISION_KEYS = ("round", "decision", "ts", "paper_sha256", "floor", "floor_reasons", "reviews", "rationale")
MAX_RATIONALE = 3000
MAJOR_COMMENTS = 3
STORED_ONLY = ("round", "paper_sha256", "ts")  # added by validate; stripped before a stored review is re-validated
PACKET = "packet.json"
MAX_PIECE = 1000  # characters of JSON per text piece in packet.json
MAX_LINE = 2000  # no packet.json line is longer, so the Read tool never cuts one
_CONTROL = re.compile(r"[\x00-\x09\x0b-\x1f\x7f-\x9f]")  # C0 but newline, DEL and C1: none may reach a terminal
_COMMENT_ID = re.compile(r"(?<![\w-])(?:%s)-\d+(?![\w-])" % "|".join(re.escape(r) for r in ROLES))


class Refused(Problem):
    """A reviewer's output that record refused; it is logged in rejects.jsonl and counts towards the STOP line."""


def review_dir(slug):
    return os.path.join(paths.run_dir(slug), "review-%d" % ROUND)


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
    list of pieces too."""
    m = run.load(slug)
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
    return _short({"round": ROUND,
                   "intake": {"topic": m.get("topic", ""), "angle": m.get("angle", ""),
                              "audience": m.get("audience", ""), "paper_type": m.get("paper_type", ""),
                              "length": m.get("target_words")},
                   "paper": title + body + tail,
                   "sections": [s.name for s in doc.sections],
                   "outline": outline_lines,
                   "matrix": matrix,
                   "checker_notes": notes})


def write_packet(slug):
    """Write packet(slug) to workspace/runs/<slug>/inbox/packet.json, where the reviewers and the editor read it with
    the Read tool, and return its path. Pretty-printed, so no line passes MAX_LINE."""
    data = packet(slug)
    path = os.path.join(paths.run_dir(slug), "inbox", PACKET)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    write_atomic(path, json.dumps(data, ensure_ascii=False, indent=2) + "\n", "inbox/%s of %s" % (PACKET, slug))
    return path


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


def _shown(text):
    """text for a .md file: no control character but newline, so `cat` of the file cannot drive the terminal."""
    return _CONTROL.sub("", text)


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


def _log(slug, line):
    d = review_dir(slug)
    os.makedirs(d, exist_ok=True)
    text = json.dumps(dict(line, ts=_now()), ensure_ascii=False, sort_keys=True) + "\n"
    with open(os.path.join(d, REJECTS), "a+b") as f:
        f.seek(0, os.SEEK_END)
        if f.tell():
            f.seek(-1, os.SEEK_END)
            if f.read(1) != b"\n":  # a torn last line: end it, so this line is not glued onto it
                text = "\n" + text
        f.write(text.encode("utf-8"))


def _entries(slug, role):
    """The parsed lines of rejects.jsonl for role, in order. Each line is decoded on its own, and one that is not
    UTF-8 or not a JSON object (a torn append, a forged line) is skipped, so it cannot block the round."""
    try:
        with open(os.path.join(review_dir(slug), REJECTS), "rb") as f:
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


def rejects(slug, role):
    """How many times record refused role's review since its last successful record in this round (a success logs
    {ts, role, recorded: true}, so a later attempt gets a fresh regenerate-once-then-ask count)."""
    n = 0
    for entry in _entries(slug, role):
        n = 0 if entry.get("recorded") is True else n + 1
    return n


def recorded_sha(slug, role):
    """The sha256 on role's last {recorded: true} line in rejects.jsonl (None without one): the bytes record wrote."""
    sha = None
    for entry in _entries(slug, role):
        if entry.get("recorded") is True:
            sha = entry.get("sha256")
    return sha


def stop_line(role):
    return "STOP: %s review was refused twice; ask the user" % role


def record(slug, role, path):
    """Validate the review JSON in path for role and store review-1/<role>.json and .md; the stored form is returned.
    Refuses while the integrity gate has Problems. A refused review is logged in rejects.jsonl (raised as Refused); a
    missing or unreadable file is a plain Problem, not logged. Recording a role again replaces its files and removes
    decision.json and decision.md."""
    if role not in ROLES:
        raise Problem("unknown review role %r" % role, "the review roles are fixed", "use one of: %s" % ", ".join(ROLES))
    problems = gates.run_gate("integrity", slug)
    if problems:
        p = problems[0]
        more = "; python3 -m ara gate integrity %s lists all %d Problems" % (slug, len(problems)) \
            if len(problems) > 1 else ""
        raise Problem("integrity gate: " + p.what, "review starts only after integrity gate 1 passes; " + p.why,
                      p.fix + more)
    raw = _load(path)
    try:
        stored = validate(slug, role, _read(path, raw=raw))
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
    _log(slug, {"role": role, "recorded": True, "sha256": integrity._sha_file(os.path.join(d, role + ".json"))})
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


def decision_floor(reviews):
    """(floor, reasons): the lightest decision the editor may choose for these reviews. major when any score is 1 or
    the reviews hold MAJOR_COMMENTS or more major comments; else minor when there is any comment or any score is 3 or
    lower; else accept. reasons are short lines for decision.md and the UI, one per rule that set the floor."""
    major, minor = [], []
    for r in reviews:
        if r["comments"]:
            n = len(r["comments"])
            minor.append("%s left %d comment%s" % (r["role"], n, "" if n == 1 else "s"))
        for c, v in r["scores"].items():
            if v == 1:
                major.append("%s %s scored 1" % (r["role"], c))
            elif v <= 3:
                minor.append("%s %s scored %d" % (r["role"], c, v))
    n_major = sum(1 for r in reviews for c in r["comments"] if c["severity"] == "major")
    if n_major >= MAJOR_COMMENTS:
        major.append("%d major comments in total" % n_major)
    if major:
        return "major", major
    if minor:
        return "minor", minor
    return "accept", []


def _again(slug, role):
    return "run the %s reviewer again and record it: python3 -m ara review record %s %s <file>" % (role, slug, role)


def _check_review(slug, role, sha):
    """(state, value) for review-1/<role>.json: ("ok", stored review), or ("missing" | "stale" | "bad", Problem). The
    stored data is validated again, so a hand-edited score, comment or id is caught, not only a broken file."""
    name = "review-%d/%s.json of %s" % (ROUND, role, slug)
    path = os.path.join(review_dir(slug), role + ".json")
    if not os.path.isfile(path):
        return "missing", Problem("%s is missing: the %s review is not recorded" % (name, role),
                                  "the editor decides on all five reviews of the current paper", _again(slug, role))
    if integrity._sha_file(path) != recorded_sha(slug, role):
        # an in-range edit (a score, a severity) passes validate but would move the floor
        return "bad", Problem("review-%d/%s.json was changed after `ara review record`; record the review again"
                              % (ROUND, role), "its sha256 differs from the one record logged in review-%d/%s, so the "
                              "floor would rest on an edited review" % (ROUND, REJECTS), _again(slug, role))
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("not an object")
    except (OSError, UnicodeDecodeError, ValueError, RecursionError) as e:
        return "bad", Problem("%s is not valid JSON" % name, str(e) or type(e).__name__, _again(slug, role))
    if data.get("paper_sha256") != sha:
        return "stale", Problem("%s is stale: paper.md changed after the %s review was recorded" % (name, role),
                                "the review judged another version of the paper", _again(slug, role))
    raw = {k: v for k, v in data.items() if k not in STORED_ONLY}
    if isinstance(raw.get("comments"), list):
        raw["comments"] = [{k: v for k, v in c.items() if k != "id"} if isinstance(c, dict) else c
                           for c in raw["comments"]]
    why = "only ara review record writes it, so the floor and the decision rest on what the reviewer returned"
    try:
        again = validate(slug, role, raw)
    except Problem as p:
        return "bad", Problem("%s fails the review schema: %s" % (name, p.what), why, _again(slug, role))
    if _same(dict(again, ts=data.get("ts"))) != _same(data):  # JSON text: true is not 1
        return "bad", Problem("%s was changed after it was recorded" % name, why, _again(slug, role))
    return "ok", data


def _check_choice(decision, rationale, floor, reasons, ids):
    """The Problem with the editor's decision and rationale, or None."""
    fix = ("return only {\"decision\": accept|minor|major|reject, \"rationale\": text of at most %d characters}; the "
           "floor is %s, so choose %s or stricter (reject only over a major floor), and name the comment ids the "
           "decision rests on, for example r1-2" % (MAX_RATIONALE, floor, floor))
    because = "; ".join(reasons) or "no comments, and every score is 4 or 5"
    if decision not in DECISIONS:
        return Problem("the decision is %s, not one of %s" % (json.dumps(decision), ", ".join(DECISIONS)),
                       "decision.json records one of the four editor decisions", fix)
    if not isinstance(rationale, str) or not rationale.strip():
        return Problem("the rationale is empty or not text", "the user reads why the editor decided as it did", fix)
    if len(rationale) > MAX_RATIONALE:
        return Problem("the rationale has %d characters (at most %d)" % (len(rationale), MAX_RATIONALE),
                       "decision.md shows the rationale in full", fix)
    if DECISIONS.index(decision) < DECISIONS.index(floor):
        return Problem("decision %s is lighter than the floor %s (%s)" % (decision, floor, because),
                       "the reviews set the floor: the editor may choose it or anything stricter", fix)
    if decision == "reject" and floor != "major":
        return Problem("decision reject needs a major floor, and the floor is %s (%s)" % (floor, because),
                       "a paper is rejected only when a score of 1 or %d or more major comments say it cannot be "
                       "revised" % MAJOR_COMMENTS, fix)
    if decision != "accept" and not set(_COMMENT_ID.findall(rationale)) & ids:
        return Problem("the rationale names no comment id of this round (such as %s)" % (sorted(ids)[0] if ids else
                                                                                     "r1-1"),
                       "a revision decision must say which review comments it rests on, so the revise stage can "
                       "answer them", fix)
    return None


def _same(value):
    return json.dumps(value, sort_keys=True)


def _ids(reviews):
    return {c["id"] for r in reviews for c in r["comments"]}


def decision_markdown(d):
    label = LABELS[d["decision"]]
    out = ["# Editor decision: %s" % label, "",
           "Decision: **%s**. The reviews set the floor at **%s**; the editor may choose it or anything stricter."
           % (label, LABELS[d["floor"]]), "", "## Why the floor is %s" % LABELS[d["floor"]], ""]
    out += ["- %s" % r for r in d["floor_reasons"]] or ["- No comments, and every score is 4 or 5."]
    out += ["", "## Rationale", "", _shown(d["rationale"]).strip(), "", "## Scores", "",
            "| Role | Criterion | Score |", "|---|---|---|"]
    out += ["| %s | %s | %d |" % (r["role"], c, v) for r in d["reviews"] for c, v in r["scores"].items()]
    return "\n".join(out) + "\n"


def decide(slug, path):
    """Validate the editor's {decision, rationale} in path against the five stored reviews of the current paper and
    write review-1/decision.json and decision.md; the decision is returned."""
    run.load(slug)
    sha = integrity._sha_file(paper.path(slug))
    checked = [(role,) + _check_review(slug, role, sha) for role in ROLES]
    missing = [role for role, state, _ in checked if state == "missing"]
    if missing:
        raise Problem("the reviews of %s are not all recorded: %s missing" % (slug, ", ".join(missing)),
                      "the editor decides on all five reviews of the current paper",
                      "run each missing reviewer and record it: python3 -m ara review record %s <role> <file>" % slug)
    stale = [role for role, state, _ in checked if state == "stale"]
    if stale:
        raise Problem("the reviews of %s are stale: paper.md changed after %s were recorded" % (slug, ", ".join(stale)),
                      "the editor decides on reviews of the current paper",
                      "run those reviewers again on the current paper and record each again: "
                      "python3 -m ara review record %s <role> <file>" % slug)
    for _, state, value in checked:
        if state != "ok":
            raise value
    reviews = [value for _, _, value in checked]
    floor, reasons = decision_floor(reviews)
    data = _read(path, "editor")
    if not isinstance(data, dict) or sorted(data) != sorted(EDITOR_KEYS):
        raise Problem("the decision in %s is not an object with exactly the keys decision, rationale" % path,
                      "the editor returns only its decision and rationale; the rest is computed",
                      "save only {\"decision\": ..., \"rationale\": ...} to %s, then run this again" % path)
    p = _check_choice(data["decision"], data["rationale"], floor, reasons, _ids(reviews))
    if p:
        raise p
    out = {"round": ROUND, "decision": data["decision"], "ts": _now(), "paper_sha256": sha, "floor": floor,
           "floor_reasons": reasons, "reviews": reviews, "rationale": data["rationale"]}
    d = review_dir(slug)
    # decision.md first: decision.json is what marks the round decided, so it never exists without its .md
    write_atomic(os.path.join(d, "decision.md"), decision_markdown(out), "review-%d/decision.md of %s" % (ROUND, slug))
    write_atomic(os.path.join(d, "decision.json"), json.dumps(out, indent=2, ensure_ascii=False) + "\n",
                 "review-%d/decision.json of %s" % (ROUND, slug))
    return out


def gate(slug):
    """`ara gate review`: the integrity gate passes, the five stored reviews are valid and current, and decision.json
    is valid for them and not lighter than the floor recomputed from them. A valid reject passes: the round is done."""
    problems = [Problem("integrity gate: " + p.what, p.why, p.fix) for p in gates.run_gate("integrity", slug)]
    sha = integrity._sha_file(paper.path(slug))
    checked = [_check_review(slug, role, sha) for role in ROLES]
    problems += [value for state, value in checked if state != "ok"]
    name = "review-%d/decision.json of %s" % (ROUND, slug)
    fix = "it is generated: run python3 -m ara review decide %s <file> again" % slug
    path = os.path.join(review_dir(slug), "decision.json")
    if not os.path.isfile(path):
        return problems + [Problem("%s is missing: the editor has not decided" % name,
                                   "the review stage ends with the editor's decision", fix)]
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict) or sorted(data) != sorted(DECISION_KEYS):
            raise ValueError("not an object with exactly the keys %s" % ", ".join(DECISION_KEYS))
        if type(data["round"]) is not int or data["round"] != ROUND:  # a bool is not a round
            raise ValueError("round is %s, not %d" % (json.dumps(data["round"]), ROUND))
        if not isinstance(data["ts"], str):
            raise ValueError("ts is %s, not text" % json.dumps(data["ts"]))
    except (OSError, UnicodeDecodeError, ValueError, RecursionError) as e:
        return problems + [Problem("%s is not valid: %s" % (name, str(e) or type(e).__name__),
                                   "the gate reads the decision and floor from it", fix)]
    if any(state != "ok" for state, _ in checked):
        return problems  # the floor can only be recomputed from five valid reviews
    reviews = [value for _, value in checked]
    floor, reasons = decision_floor(reviews)
    why = "decision.json is written only by ara review decide, for the five recorded reviews"
    copies = data["reviews"] if isinstance(data["reviews"], list) and len(data["reviews"]) == len(ROLES) else None
    if data["paper_sha256"] != sha:
        problems.append(Problem("%s is stale: paper.md changed after the decision" % name,
                                "the editor decided on another version of the paper", fix))
    if copies is None:
        problems.append(Problem("%s does not hold the five recorded reviews of the current paper" % name, why, fix))
    else:
        # record deletes decision.json, so a review that differs from its copy here was edited by hand (an in-range
        # score passes validate; this comparison is what catches it)
        for role, mine, copy in zip(ROLES, reviews, copies):
            if _same(mine) != _same(copy):
                problems.append(Problem("review-%d/%s.json of %s differs from the %s review in decision.json: one of "
                                        "them was changed by hand" % (ROUND, role, slug, role), why,
                                        "%s; then %s" % (_again(slug, role), fix.replace("it is generated: ", ""))))
    if data["floor"] != floor:
        problems.append(Problem("%s records the floor %s, but the reviews give %s (%s)"
                                % (name, json.dumps(data["floor"]), floor, "; ".join(reasons) or "no reasons"),
                                why, fix))
    elif data["floor_reasons"] != reasons:
        problems.append(Problem("%s records floor reasons that differ from the reviews' (%s)"
                                % (name, "; ".join(reasons) or "none"), why, fix))
    p = _check_choice(data["decision"], data["rationale"], floor, reasons, _ids(reviews))
    if p:
        problems.append(Problem("%s: %s" % (name, p.what), p.why, fix))
    if problems:
        return problems  # decision_markdown needs a decision that passed every check above
    md = os.path.join(review_dir(slug), "decision.md")
    try:
        with open(md, encoding="utf-8", newline="") as f:
            same = f.read() == decision_markdown(data)
    except (OSError, UnicodeDecodeError):
        same = False
    if not same:
        problems.append(Problem("review-%d/decision.md of %s is missing or differs from decision.json" % (ROUND, slug),
                                "the user reads decision.md; only ara review decide writes it, from decision.json",
                                fix))
    return problems
