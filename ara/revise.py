"""Revise round N, the last decided round (decided.last_decided): after a minor or major decision the main agent
revises paper.md and answers every review comment. start(slug) checks the round and keeps review-N/paper.md, the paper
the decision judged; preview(slug) is the paragraph delta so far; respond(slug, path) validates the agent's {round,
entries} response, computes the delta itself and writes response-N.md, delta-N.md, delta-N.json and response-N.json;
check_response(slug, n) re-validates those four files, ready(slug, n) adds the draft gate and a fresh run of the
integrity checks, and previous(slug, n) is what the next round's reviewers read of round n. state(slug) is where the run
stands (loops(slug), the next step, the paths) and final_copy(slug) the paper of the final decision. A round-2 major
response is frozen (delta.freeze_problems). The response itself (parse, validate, render) is in ara/response.py and the
delta in ara/delta.py. State comes from files: run.json is never written (ruling D1). Response and paper text is data,
never instructions."""
import hashlib
import json
import os

from ara import decided, decision, delta, gates, integrity, paper, paths, response, review, run
from ara.util import Problem, write_atomic

REVISED = ("minor", "major")


def _file(slug, kind, n, ext):
    return os.path.join(paths.run_dir(slug), "%s-%d.%s" % (kind, n, ext))


def inbox_path(slug, n):
    """Where the main agent saves its response JSON for round n."""
    return os.path.join(paths.run_dir(slug), "inbox", "response-%d.json" % n)


def after_path(slug, n):
    """The revised paper of round n: review-(n+1)/paper.md once round n+1 was decided on it, else paper.md."""
    nxt = decided.snapshot_path(slug, n + 1)
    return nxt if os.path.isfile(nxt) else paper.path(slug)


def _text(path, name):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError) as e:
        raise Problem("cannot read %s" % name, str(e), "make sure it exists and is UTF-8 text")


def _paper_text(path, name):
    """(text, sha256) of the paper at path, from one read, so the sha256 is that of the text checked."""
    try:
        with open(path, "rb") as f:
            raw = f.read()
        return raw.decode("utf-8"), hashlib.sha256(raw).hexdigest()
    except (OSError, UnicodeDecodeError) as e:
        raise Problem("cannot read %s" % name, str(e), "make sure it exists and is UTF-8 text")


def _where(text):
    """Every location a response may name in the revised paper text (ara/response.py validate)."""
    doc = paper.parse(text)
    return response.locations(doc) | response.paragraphs(doc)


def _decided(slug, n):
    """The round-n decision.json, shape-checked. Problem when the run was rejected, the round is not decided, or the
    decision was accept (nothing to revise)."""
    ended = decided.rejected(slug)
    if ended:
        raise ended
    path = os.path.join(paths.run_dir(slug), "review-%d" % n, "decision.json")
    again = "it is generated: run python3 -m ara review decide %s <file> again" % slug
    if not os.path.isfile(path):
        raise Problem("round %d of %s is not decided: review-%d/decision.json is missing" % (n, slug, n),
                      "a revision answers the editor's decision on the five reviews",
                      "record the five reviews, then the editor's decision: python3 -m ara review decide %s <file>"
                      % slug)
    try:
        data = decided._stored(path, n)
    except (OSError, UnicodeDecodeError, ValueError, RecursionError) as e:
        raise Problem("review-%d/decision.json of %s is not valid: %s" % (n, slug, str(e) or type(e).__name__),
                      "revise reads the decision, the reviewed paper's sha256 and the comments from it", again)
    if data["decision"] == "accept":
        raise Problem("round %d of %s was accepted: there is nothing to revise" % (n, slug),
                      "an accepted paper goes straight to integrity gate 2 (PRD flow: accept -> G2)",
                      "run: python3 -m ara integrity %s --final" % slug)
    if data["decision"] not in REVISED:
        raise Problem("review-%d/decision.json of %s holds the decision %s" % (n, slug, json.dumps(data["decision"])),
                      "a revision follows a minor or major decision", again)
    if n >= review.MAX_ROUNDS and data["decision"] != "major":
        raise Problem("round %d of %s was decided %s: there is no further revision" % (n, slug, data["decision"]),
                      "a round-%d minor or accept goes straight to integrity gate 2, with no response-%d (PRD flow: "
                      "accept/minor -> G2); only a round-%d major gets the frozen final revise" % (n, n, n),
                      "run: python3 -m ara integrity %s --final" % slug)
    return data


def _comments(slug, n, data):
    """[{id, role, severity, location, text}] of the round's five reviews, in role order. Each review-n/<role>.json
    still has the sha256 `ara review record` logged and equals its copy in decision.json (they were validated against
    the reviewed paper when they were recorded; paper.md has moved on since, so they are not validated again here)."""
    out = []
    copies = data["reviews"] if isinstance(data["reviews"], list) else []
    for k, role in enumerate(review.ROLES):
        path = os.path.join(paths.run_dir(slug), "review-%d" % n, role + ".json")
        try:
            same = integrity._sha_file(path) == review.recorded_sha(slug, role, n) and \
                decision._same(_load(path)) == decision._same(copies[k])
        except (OSError, UnicodeDecodeError, ValueError, RecursionError, IndexError):
            same = False
        if not same:
            raise Problem("review-%d/%s.json of %s is missing, was changed after ara review record, or differs from "
                          "the %s review in review-%d/decision.json" % (n, role, slug, role, n),
                          "the response answers the comments of the reviews the editor decided on",
                          decided._restore(n, role + ".json"))
        out += [dict(c, role=role) for c in copies[k]["comments"]]
    return out


def _moved_on(slug, n):
    nxt = os.path.join(paths.run_dir(slug), "review-%d" % (n + 1))
    done = [r for r in review.ROLES if os.path.isfile(os.path.join(nxt, r + ".json"))]
    if done:
        raise Problem("round %d of %s has started: %s recorded in review-%d/" % (n + 1, slug, ", ".join(done), n + 1),
                      "the round-%d reviews judged the paper the recorded response-%d describes" % (n + 1, n),
                      "leave response-%d as it is; answer the round-%d reviews instead" % (n, n + 1))


def start(slug):
    """Begin revising the last decided round N: the run is not rejected, the decision is minor or major, the five
    reviews are intact, and review-N/paper.md holds the decided paper (restored from paper.md when it is missing and
    paper.md is unchanged). Returns {round, decision, snapshot, restored, replaced, comments, inbox}; replaced means a
    copy was there but differed from the decided paper (changed outside ara); paths are absolute."""
    n = decided.last_decided(slug)
    data = _decided(slug, n)
    done = loops(slug)["revisions"]
    if done >= review.MAX_ROUNDS:
        raise Problem("loop cap: %s has %d recorded revisions (response-1 and response-2), and a run has at most %d"
                      % (slug, done, review.MAX_ROUNDS),
                      "after the frozen final revise the run goes to integrity gate 2; no round %d exists "
                      "(ARCHITECTURE section 7)" % (review.MAX_ROUNDS + 1),
                      "run: python3 -m ara integrity %s --final (to correct response-%d itself, run python3 -m ara "
                      "revise respond %s %s again)" % (slug, n, slug, inbox_path(slug, n)))
    path, restored = decided.keep_snapshot(slug, n, data["paper_sha256"], backfill=True)
    comments = _comments(slug, n, data)
    return {"round": n, "decision": data["decision"], "snapshot": os.path.abspath(path), "restored": bool(restored),
            "replaced": restored == "replaced",
            "comments": [c["id"] for c in comments], "inbox": os.path.abspath(inbox_path(slug, n))}


def preview(slug):
    """The delta of paper.md so far against the last decided round's copy, {round, before_sha256, after_sha256,
    changes}, without writing."""
    n = decided.last_decided(slug)
    data = _decided(slug, n)
    path, _ = decided.keep_snapshot(slug, n, data["paper_sha256"])
    return {"round": n, "before_sha256": data["paper_sha256"], "after_sha256": integrity._sha_file(paper.path(slug)),
            "changes": delta.compute(_text(path, "review-%d/paper.md of %s" % (n, slug)),
                                     _text(paper.path(slug), "paper.md of %s" % slug))}


def _paper_problems(slug):
    """The draft gate's Problems (prefixed `draft gate: `) and the failures of a fresh run of the integrity checks on
    paper.md (named by check id)."""
    out = [Problem("draft gate: " + p.what, p.why, p.fix) for p in gates.gate_draft(slug)]
    try:
        report = integrity.run_checks(slug)
    except Problem as p:
        return out + [p]
    return out + [Problem("%s %s: %s" % (f["check"], f["location"], f["what"]), f["why"], f["fix"])
                  for f in report["failures"]]


def respond(slug, path):
    """Validate the response to the last decided round N in path against the decided reviews and the revised
    paper.md, then write response-N.md, delta-N.md, delta-N.json and response-N.json (in that order, each atomically);
    the stored response is returned. Refuses unless start has kept review-N/paper.md, while round N+1 has a recorded
    review, and while the revised paper fails the draft gate or the integrity checks. Running it again before round
    N+1 replaces all four."""
    n = decided.last_decided(slug)
    data = _decided(slug, n)
    snap, _ = decided.keep_snapshot(slug, n, data["paper_sha256"])
    _moved_on(slug, n)
    comments = _comments(slug, n, data)
    raw = response.read(path)
    before = data["paper_sha256"]
    after_text, after = _paper_text(paper.path(slug), "paper.md of %s" % slug)
    before_text = _text(snap, "review-%d/paper.md of %s" % (n, slug))
    if n >= review.MAX_ROUNDS:  # _decided: round 2 is major, so the content is frozen (ruling D3)
        _raise_all(delta.freeze_problems(slug, before_text, after_text), "")
    changes = delta.compute(before_text, after_text)
    entries = response.validate(n, raw, comments, _where(after_text), changes, path, slug, inbox_path(slug, n))
    problems = _paper_problems(slug)  # the draft gate and the checks read paper.md themselves: its sha is compared below
    if integrity._sha_file(paper.path(slug)) != after:
        raise Problem("paper.md of %s changed while ara revise respond ran" % slug,
                      "the response, the delta and the checks must all be of one version of the paper",
                      "finish the edit, record it (python3 -m ara draft record %s \"<section>\"), then run python3 -m "
                      "ara revise respond %s %s again" % (slug, slug, path))
    _raise_all(problems, "the revised paper must pass the draft gate and the integrity checks before the response is "
                         "recorded; ")
    stored = response.stored(n, entries, comments, review._now(), before, after)
    d = response.claims(n, before, after, changes, stored)
    name = "of %s" % slug
    try:
        os.remove(_file(slug, "response", n, "json"))  # first: response-N.json marks the round answered
    except FileNotFoundError:
        pass
    write_atomic(_file(slug, "response", n, "md"), response.markdown(stored), "response-%d.md %s" % (n, name))
    write_atomic(_file(slug, "delta", n, "md"), delta.markdown(d), "delta-%d.md %s" % (n, name))
    write_atomic(_file(slug, "delta", n, "json"), json.dumps(d, indent=2, ensure_ascii=False) + "\n",
                 "delta-%d.json %s" % (n, name))
    write_atomic(_file(slug, "response", n, "json"), json.dumps(stored, indent=2, ensure_ascii=False) + "\n",
                 "response-%d.json %s" % (n, name))
    return stored


def _raise_all(problems, why):
    """Raise the first of problems (why put before its WHY), its FIX naming how many more there are and what they
    are; nothing when there are none."""
    if problems:
        p = problems[0]
        more = "; %d more Problem(s): %s" % (len(problems) - 1, "; ".join(q.what for q in problems[1:])) \
            if len(problems) > 1 else ""
        raise Problem(p.what, why + p.why, p.fix + more)


def _load(path):
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError("not an object")
    return data


def check_response(slug, n):
    """Problems with round n's recorded response: the four files exist, response-n.json is current for the revised
    paper (after_path) and is what respond gives again for its entries, and delta-n.json and both .md files equal
    what respond writes for it. [] when they hold."""
    try:
        data = _decided(slug, n)
        snap, _ = decided.keep_snapshot(slug, n, data["paper_sha256"])
        comments = _comments(slug, n, data)
    except Problem as p:
        return [p]
    fix = "run python3 -m ara revise respond %s %s again" % (slug, inbox_path(slug, n))
    rname = "response-%d.json of %s" % (n, slug)
    rpath = _file(slug, "response", n, "json")
    if not os.path.isfile(rpath):
        return [Problem("%s is missing: the round-%d comments are not answered" % (rname, n),
                        "every review comment gets a recorded answer before the next round",
                        "save the response JSON to %s and run python3 -m ara revise respond %s %s"
                        % (inbox_path(slug, n), slug, inbox_path(slug, n)))]
    why = "only ara revise respond writes it, from the response and the paragraph delta it computes"
    try:
        stored = _load(rpath)
        keys = response.ENTRY_KEYS
        raw = {"round": stored.get("round"),
               "entries": [{k: e[k] for k in keys.get(e.get("action"), keys["declined"]) if k in e}
                           for e in stored.get("entries")]}
    except (OSError, UnicodeDecodeError, ValueError, RecursionError, AttributeError, TypeError) as e:
        return [Problem("%s is not valid: %s" % (rname, str(e) or type(e).__name__), why, fix)]
    apath = after_path(slug, n)
    shown = os.path.relpath(apath, paths.run_dir(slug))
    after_text, after = _paper_text(apath, "%s of %s" % (shown, slug))
    if stored.get("paper_after_sha256") != after:
        return [Problem("%s is stale: %s changed after ara revise respond" % (rname, shown),
                        "the response and the delta describe another version of the paper", fix)]
    changes = delta.compute(_text(snap, "review-%d/paper.md of %s" % (n, slug)), after_text)
    try:
        entries = response.validate(n, raw, comments, _where(after_text), changes, rname, slug, inbox_path(slug, n))
    except Problem as p:
        return [Problem(p.what, why, fix)]
    again = response.stored(n, entries, comments, stored.get("ts"), data["paper_sha256"], after)
    if not isinstance(stored.get("ts"), str) or decision._same(again) != decision._same(stored):
        return [Problem("%s was changed after ara revise respond" % rname, why, fix)]
    problems = []
    d = response.claims(n, data["paper_sha256"], after, changes, again)
    expected = [(_file(slug, "response", n, "md"), response.markdown(again)),
                (_file(slug, "delta", n, "json"), json.dumps(d, indent=2, ensure_ascii=False) + "\n"),
                (_file(slug, "delta", n, "md"), delta.markdown(d))]
    for path, text in expected:
        try:
            with open(path, encoding="utf-8", newline="") as f:
                same = f.read() == text
        except (OSError, UnicodeDecodeError):
            same = False
        if not same:
            problems.append(Problem("%s of %s is missing or differs from what ara revise respond computes"
                                    % (os.path.basename(path), slug), why, fix))
    return problems


def ready(slug, n):
    """check_response(slug, n), then the draft gate and a fresh run of the integrity checks on paper.md: what round
    n+1 needs before its reviews are recorded."""
    return check_response(slug, n) + _paper_problems(slug)


def previous(slug, n):
    """What the round-(n+1) reviewers read of round n (the packet's previous): {round, comments: [{id, role, severity,
    location, text}], response: [the entries as the main agent gave them], changes: [{after, kind, comment_ids}]},
    from the decided reviews, response-n.json and delta-n.json, once check_response finds them intact and current."""
    problems = check_response(slug, n)
    if problems:
        raise problems[0]
    data = _decided(slug, n)
    try:
        stored, d = _load(_file(slug, "response", n, "json")), _load(_file(slug, "delta", n, "json"))
        keys = response.ENTRY_KEYS
        entries = [{k: e[k] for k in keys[e["action"]]} for e in stored["entries"]]
        changes = [{k: c[k] for k in ("after", "kind", "comment_ids")} for c in d["changes"]]
    except (OSError, UnicodeDecodeError, ValueError, RecursionError, KeyError, TypeError) as e:
        raise Problem("the recorded response-%d of %s cannot be read: %s" % (n, slug, str(e) or type(e).__name__),
                      "the round-%d packet shows the reviewers the round-%d response and its changes" % (n + 1, n),
                      "run python3 -m ara revise respond %s %s again" % (slug, inbox_path(slug, n)))
    return {"round": n, "comments": _comments(slug, n, data), "response": entries, "changes": changes}


def _decision(slug, n):
    """The round-n decision.json, shape-checked, or None (missing or not valid)."""
    try:
        return decided._stored(os.path.join(paths.run_dir(slug), "review-%d" % n, "decision.json"), n)
    except (OSError, UnicodeDecodeError, ValueError, RecursionError):
        return None


def loops(slug):
    """{revisions, frozen} (ruling D1): revisions is the number of recorded response-N.json (0 to 2); frozen is true
    once the round-2 decision is major."""
    last = _decision(slug, review.MAX_ROUNDS)
    return {"revisions": sum(1 for n in range(1, review.MAX_ROUNDS + 1)
                             if os.path.isfile(_file(slug, "response", n, "json"))),
            "frozen": bool(last and last["decision"] == "major")}


def final_copy(slug):
    """The last reviewed review-K/paper.md once the final decision exists (round 1 accept; round 2 accept, minor or
    major), else None (no decision yet, a revision to come, or a reject). The path is returned even when the file is
    missing: gate 2 reports that."""
    if decided.rejected(slug):
        return None
    k = decided.last_decided(slug)
    data = _decision(slug, k)
    final = data and (data["decision"] == "accept" or k >= review.MAX_ROUNDS)
    return decided.snapshot_path(slug, k) if final else None


def _gate2_passed(slug):
    """integrity-2.json says PASS for the current paper.md, against the current integrity-1.json."""
    try:
        data = _load(os.path.join(paths.run_dir(slug), "integrity-2.json"))
    except (OSError, UnicodeDecodeError, ValueError, RecursionError):
        return False
    return data.get("verdict") == "PASS" and data.get("paper_sha256") == integrity._sha_file(paper.path(slug)) and \
        data.get("baseline_sha256") == integrity._sha_file(os.path.join(paths.run_dir(slug), integrity.REPORT))


def _stale_response(slug, n):
    """response-n.json was recorded for another paper.md than the current one (or cannot be read)."""
    try:
        return _load(_file(slug, "response", n, "json")).get("paper_after_sha256") != \
            integrity._sha_file(paper.path(slug))
    except (OSError, UnicodeDecodeError, ValueError, RecursionError):
        return True


def state(slug):
    """Where run slug stands, from its files alone: {round, decision, loops, next, paths}. round is the current review
    round (2 once response-1 is recorded); decision is its decision or None; next is one of:
    - review: the round is not decided;
    - start: a minor or major (round 2: major) decision whose review-N/paper.md is missing or differs from the
      decided paper (decide keeps it, so only a round decided before it did, or a copy changed outside ara);
    - respond: such a decision with its review-N/paper.md kept, and no response recorded (revise and answer), or a
      round-2 major whose response-2 was recorded for another paper.md (record it again);
    - integrity-2: an accept, a round-2 minor, or response-2 recorded; done once integrity-2.json passes for paper.md;
    - stopped: the editor rejected the paper.
    paths are absolute: review_dir, packet, inbox (the response JSON to write), response, delta, integrity."""
    run.load(slug)
    ended = decided.rejected(slug)
    n = decided.last_decided(slug) if ended else review.current_round(slug)
    data = _decision(slug, n)
    d = data and data["decision"]
    answered = os.path.isfile(_file(slug, "response", n, "json"))
    if ended:
        nxt = "stopped"
    elif d is None:
        nxt = "review"
    elif d == "accept" or (n >= review.MAX_ROUNDS and (d != "major" or (answered and not _stale_response(slug, n)))):
        nxt = "done" if _gate2_passed(slug) else "integrity-2"
    elif integrity._sha_file(decided.snapshot_path(slug, n)) != data["paper_sha256"]:
        nxt = "start"  # a legacy round (no copy) or a copy changed outside ara: start restores it
    else:
        nxt = "respond"
    rd = paths.run_dir(slug)
    out = {"review_dir": review.review_dir(slug, n), "packet": os.path.join(rd, "inbox", review.PACKET),
           "inbox": inbox_path(slug, n), "response": _file(slug, "response", n, "json"),
           "delta": _file(slug, "delta", n, "json"), "integrity": os.path.join(rd, "integrity-2.json")}
    return {"round": n, "decision": d, "loops": loops(slug), "next": nxt,
            "paths": {k: os.path.abspath(v) for k, v in out.items()}}
