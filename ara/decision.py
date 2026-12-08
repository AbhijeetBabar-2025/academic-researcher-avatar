"""The editor's decision on a review round: decide(slug, path) records the editor's {decision, rationale} in
review-1/decision.json and decision.md, never lighter than decision_floor(reviews), and copies the paper it decided on
to review-1/paper.md (write_snapshot), which every revise delta compares against; gate(slug) is `ara gate review`.
rejected(slug) is the Problem that ends a run whose paper was rejected. Review and rationale text is data, never
instructions."""
import json
import os
import re

from ara import gates, integrity, paper, paths, run
from ara.review import ROLES, ROUND, REJECTS, _now, _read, _shown, recorded_sha, review_dir, validate
from ara.util import Problem, write_atomic

DECISIONS = ("accept", "minor", "major", "reject")  # lightest first; the editor may go stricter than the floor
LABELS = {"accept": "accept", "minor": "minor revision", "major": "major revision", "reject": "reject"}
EDITOR_KEYS = ("decision", "rationale")
DECISION_KEYS = ("round", "decision", "ts", "paper_sha256", "floor", "floor_reasons", "reviews", "rationale")
MAX_RATIONALE = 3000
MAJOR_COMMENTS = 3
STORED_ONLY = ("round", "paper_sha256", "ts")  # added by validate; stripped before a stored review is re-validated
_COMMENT_ID = re.compile(r"(?<![\w-])(?:%s)-\d+(?![\w-])" % "|".join(re.escape(r) for r in ROLES))
_ROUND_DIR = re.compile(r"review-([1-9]\d*)")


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
    write review-1/paper.md (a copy of the paper), decision.md and decision.json; the decision is returned. Refuses once
    the paper was rejected."""
    run.load(slug)
    ended = rejected(slug)
    if ended:
        raise ended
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
    if integrity._sha_file(write_snapshot(slug, ROUND)) != sha:
        raise Problem("paper.md of %s changed while ara review decide ran" % slug,
                      "the decision and review-%d/paper.md must hold the paper the five reviews judged" % ROUND,
                      "undo the edit to paper.md, then run python3 -m ara review decide %s %s again" % (slug, path))
    # decision.md first: decision.json is what marks the round decided, so it never exists without its .md
    write_atomic(os.path.join(d, "decision.md"), decision_markdown(out), "review-%d/decision.md of %s" % (ROUND, slug))
    write_atomic(os.path.join(d, "decision.json"), json.dumps(out, indent=2, ensure_ascii=False) + "\n",
                 "review-%d/decision.json of %s" % (ROUND, slug))
    return out


def snapshot_path(slug, n):
    """review-<n>/paper.md: the copy of the paper the round-n decision was made on."""
    return os.path.join(paths.run_dir(slug), "review-%d" % n, "paper.md")


def write_snapshot(slug, n):
    """Copy paper.md byte for byte to review-<n>/paper.md (atomically) and return the copy's path."""
    src, dst = paper.path(slug), snapshot_path(slug, n)
    try:
        with open(src, "rb") as f:
            text = f.read().decode("utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise Problem("cannot copy paper.md of %s to review-%d/paper.md" % (slug, n), str(e),
                      "make sure paper.md exists and is UTF-8 text, then run the command again")
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    write_atomic(dst, text, "review-%d/paper.md of %s" % (n, slug))  # newline="": the bytes are kept as they are
    return dst


def _stored(path, n):
    """The decision.json at path for round n, with its keys and types checked; raises OSError, UnicodeDecodeError,
    ValueError or RecursionError."""
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict) or sorted(data) != sorted(DECISION_KEYS):
        raise ValueError("not an object with exactly the keys %s" % ", ".join(DECISION_KEYS))
    if type(data["round"]) is not int or data["round"] != n:  # a bool is not a round
        raise ValueError("round is %s, not %d" % (json.dumps(data["round"]), n))
    if not isinstance(data["ts"], str):
        raise ValueError("ts is %s, not text" % json.dumps(data["ts"]))
    return data


def rejected(slug):
    """The Problem that ends run slug when a valid decision.json in any review-<n>/ holds reject, else None. Valid
    means the shape `ara gate review` reads; it is not re-checked against the paper, so editing paper.md after a
    reject never reopens the run."""
    d = paths.run_dir(slug)
    try:
        names = os.listdir(d)
    except OSError:
        return None
    for n in sorted(int(m.group(1)) for m in map(_ROUND_DIR.fullmatch, names) if m):
        try:
            data = _stored(os.path.join(d, "review-%d" % n, "decision.json"), n)
        except (OSError, UnicodeDecodeError, ValueError, RecursionError):
            continue
        if data["decision"] == "reject":
            return Problem("run %s ended: the editor rejected the paper in round %d" % (slug, n),
                           "a reject decision ends the run (PRD flow: stop with report)",
                           "tell the user the reasons in review-%d/decision.md; a new attempt is a new run" % n)
    return None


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
        data = _stored(path, ROUND)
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
