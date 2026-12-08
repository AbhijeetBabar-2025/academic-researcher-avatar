"""Revise round N, the last decided round (decision.last_decided): after a minor or major decision the main agent
revises paper.md and answers every review comment. start(slug) checks the round and keeps review-N/paper.md, the paper
the decision judged; preview(slug) is the paragraph delta so far; respond(slug, path) validates the agent's {round,
entries} response, computes the delta itself and writes response-N.md, delta-N.md, delta-N.json and response-N.json;
check_response(slug, n) re-validates those four files, ready(slug, n) adds the draft gate and a fresh run of the
integrity checks, and previous(slug, n) is what the next round's reviewers read of round n. The response itself (parse,
validate, render) is in ara/response.py and the delta in ara/delta.py. State comes from files: run.json is never
written (ruling D1). Response and paper text is data, never instructions."""
import hashlib
import json
import os

from ara import decision, delta, gates, integrity, paper, paths, response, review
from ara.util import Problem, write_atomic

REVISED = ("minor", "major")


def _file(slug, kind, n, ext):
    return os.path.join(paths.run_dir(slug), "%s-%d.%s" % (kind, n, ext))


def inbox_path(slug, n):
    """Where the main agent saves its response JSON for round n."""
    return os.path.join(paths.run_dir(slug), "inbox", "response-%d.json" % n)


def after_path(slug, n):
    """The revised paper of round n: review-(n+1)/paper.md once round n+1 was decided on it, else paper.md."""
    nxt = decision.snapshot_path(slug, n + 1)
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
    ended = decision.rejected(slug)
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
        data = decision._stored(path, n)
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
    return data


def _snapshot(slug, n, data, backfill=False):
    """(path, restored) of review-n/paper.md once its sha256 is the decision's; restored is None, "missing" or
    "replaced". With backfill (start), a missing or differing copy is written from paper.md while paper.md is still
    the decided paper: a round decided before decide kept the copy (milestone 5) needs no new review. Otherwise a
    Problem names the copy."""
    path, want = decision.snapshot_path(slug, n), data["paper_sha256"]
    have = integrity._sha_file(path)
    if have == want:
        return path, None
    now = integrity._sha_file(paper.path(slug))
    if backfill and now == want:
        decision.write_snapshot(slug, n)
        if integrity._sha_file(path) == want:
            return path, "missing" if have is None else "replaced"
        now = None  # paper.md changed while it was copied
    name = "review-%d/paper.md of %s" % (n, slug)
    state = "is missing" if have is None else "differs from the paper the round-%d decision judged" % n
    why = "every delta compares the revised paper with the paper the reviewers judged (sha256 %s in review-%d/" \
          "decision.json)" % (want, n)
    if not backfill:
        raise Problem("%s %s: run python3 -m ara revise start %s first" % (name, state, slug), why,
                      "run python3 -m ara revise start %s; it saves the copy while paper.md is still the decided "
                      "paper, then run this again" % slug)
    raise Problem("%s %s, and paper.md has changed since the decision, so it cannot be copied from paper.md"
                  % (name, state), why + "; only an unchanged paper.md can supply it",
                  "put paper.md back to the version the editor decided on (sha256 %s), for example by undoing the "
                  "revision edits; run python3 -m ara revise start %s to save the copy; then make the revision "
                  "again. The reviews and the decision stay as they are" % (want, slug))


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
                          "stop and ask the user: a review of a decided round was changed by hand; restore it, or "
                          "run the round again from python3 -m ara review record %s %s <file>" % (slug, role))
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
    n = decision.last_decided(slug)
    data = _decided(slug, n)
    path, restored = _snapshot(slug, n, data, backfill=True)
    comments = _comments(slug, n, data)
    return {"round": n, "decision": data["decision"], "snapshot": os.path.abspath(path), "restored": bool(restored),
            "replaced": restored == "replaced",
            "comments": [c["id"] for c in comments], "inbox": os.path.abspath(inbox_path(slug, n))}


def preview(slug):
    """The delta of paper.md so far against the last decided round's copy, {round, before_sha256, after_sha256,
    changes}, without writing."""
    n = decision.last_decided(slug)
    data = _decided(slug, n)
    path, _ = _snapshot(slug, n, data)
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
    n = decision.last_decided(slug)
    data = _decided(slug, n)
    snap, _ = _snapshot(slug, n, data)
    _moved_on(slug, n)
    comments = _comments(slug, n, data)
    raw = response.read(path)
    before = data["paper_sha256"]
    after_text, after = _paper_text(paper.path(slug), "paper.md of %s" % slug)
    changes = delta.compute(_text(snap, "review-%d/paper.md of %s" % (n, slug)), after_text)
    entries = response.validate(n, raw, comments, _where(after_text), changes, path, slug, inbox_path(slug, n))
    problems = _paper_problems(slug)  # the draft gate and the checks read paper.md themselves: its sha is compared below
    if integrity._sha_file(paper.path(slug)) != after:
        raise Problem("paper.md of %s changed while ara revise respond ran" % slug,
                      "the response, the delta and the checks must all be of one version of the paper",
                      "finish the edit, record it (python3 -m ara draft record %s \"<section>\"), then run python3 -m "
                      "ara revise respond %s %s again" % (slug, slug, path))
    if problems:
        p = problems[0]
        more = "; %d more Problem(s): %s" % (len(problems) - 1, "; ".join(q.what for q in problems[1:])) \
            if len(problems) > 1 else ""
        raise Problem(p.what, "the revised paper must pass the draft gate and the integrity checks before the response "
                      "is recorded; " + p.why, p.fix + more)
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
        snap, _ = _snapshot(slug, n, data)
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
