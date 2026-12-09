"""The wording-only pass after the final decision (decisions B1 to B4): record(slug, path) is `ara revise wording`.
It validates the main agent's {round, entries} in inbox/wording.json against the final round's comments and
the paragraph delta of paper.md against the final copy (review-K/paper.md), then writes response-final.json. Each
comment of round K is either answered in wording (at the paragraphs that changed) or not answered, with the reason.
check(slug) re-validates the stored file for `ara gate revise`; the file is optional. The content freeze is never
relaxed: record refuses with every freeze Problem. Response and paper text is data, never instructions."""
import collections
import json
import os

from ara import decision, delta, integrity, paper, paths, response, review, revise
from ara.util import Problem, write_atomic

NAME = "response-final.json"
INBOX = "wording.json"  # the agent's draft: a name no guard rule covers, so response-final.json stays protected
ENTRY_KEYS = {"wording": ("id", "action", "locations", "text"), "not-answered": ("id", "action", "text")}
_KEYS = ("round", "entries")


def inbox_path(slug):
    """Where the main agent saves its wording record: runs/<slug>/inbox/wording.json."""
    return os.path.join(paths.run_dir(slug), "inbox", INBOX)


def _path(slug):
    return os.path.join(paths.run_dir(slug), NAME)


def _command(slug):
    return "python3 -m ara revise wording %s %s" % (slug, inbox_path(slug))


def final_round(slug):
    """(K, the round-K decision data) once the final decision is a round-1 accept or a round-2 accept or minor (B2); a
    Problem naming response-final.json otherwise (no final decision yet, a reject, or a round-2 major)."""
    from ara import gate2  # gate2 imports this module inside gate_revise
    name = "%s of %s" % (NAME, slug)
    try:
        st = gate2._final_state(slug)
    except Problem as p:
        raise Problem("%s is not allowed: %s" % (name, p.what),
                      "the wording pass follows the final decision; " + p.why, p.fix)
    k = st["round"]
    data = revise._decision(slug, k)
    if data is None or data["decision"] == "major":
        raise Problem("%s is not allowed: round %d of %s was decided %s" % (name, k, slug, data and data["decision"]),
                      "a round-2 major is answered in response-2 (python3 -m ara revise respond), so it has no "
                      "wording record; %s is written only by ara revise wording after a round-1 accept or a round-2 "
                      "accept or minor" % NAME,
                      "answer the round-2 comments in response-2 (python3 -m ara revise respond %s %s) and leave %s "
                      "unused; if %s exists, stop and ask the user to remove it" % (
                          slug, revise.inbox_path(slug, k), inbox_path(slug), _path(slug)))
    return k, data


def validate(k, raw, comments, where, changes, source, slug):
    """The entries as [{id, action, [locations], text}] in comment order, or one Problem naming every id or field that
    is wrong. A wording entry follows respond's changed entry: every paragraph or Title it names changed in the delta,
    and it names at least one; General and section names add context only."""
    ids = [c["id"] for c in comments]
    fix = ("write only {\"round\": %d, \"entries\": [one entry per comment id: {\"id\", \"action\": \"wording\", "
           "\"locations\": [1 to %d locations], \"text\": what the wording pass changed} or {\"id\", \"action\": "
           "\"not-answered\", \"text\": the reason}]}, each text 1 to %d characters, to %s; the ids are %s. A wording "
           "entry names at least one paragraph (\"<Section> ¶<n>\") or Title of paper.md that changed against "
           "review-%d/paper.md, the final copy, and every paragraph or Title it names must have changed; General and "
           "section names may only be added to such a location. Then run %s"
           % (k, response.MAX_LOCATIONS, response.MAX_TEXT, inbox_path(slug), ", ".join(ids) or "none", k,
              _command(slug)))
    why = ("the wording record answers every comment of the final round %d once, in wording or not at all, and every "
           "change it claims is in the paragraph delta" % k)

    def refuse(what):
        return Problem("%s is refused: %s" % (source, what), why, fix)

    if not isinstance(raw, dict):
        raise refuse("it is a JSON %s, not an object" % type(raw).__name__)
    if sorted(raw) != sorted(_KEYS):
        raise refuse("it does not have exactly the keys %s (it has %s)" % (", ".join(_KEYS),
                                                                         ", ".join(sorted(raw)) or "none"))
    if type(raw["round"]) is not int or raw["round"] != k:  # a bool is not a round
        raise refuse("round is %s, but the final round is %d" % (json.dumps(raw["round"]), k))
    if not isinstance(raw["entries"], list):
        raise refuse("entries is not a list")
    issues, good = [], {}
    seen = collections.Counter(e["id"] for e in raw["entries"] if isinstance(e, dict) and isinstance(e.get("id"), str))
    removed = {c["before"] for c in changes if c["kind"] == "removed"}
    for n, e in enumerate(raw["entries"], start=1):
        if not isinstance(e, dict) or not isinstance(e.get("id"), str):
            issues.append("entry %d is not an object with a text id" % n)
            continue
        cid, action = e["id"], e.get("action")
        if cid not in ids or seen[cid] > 1:
            continue  # reported once below
        if not isinstance(action, str) or action not in ENTRY_KEYS:
            issues.append("%s has action %s (wording or not-answered)" % (cid, json.dumps(action)))
            continue
        want = ENTRY_KEYS[action]
        if sorted(e) != sorted(want):
            extra, missing = sorted(set(e) - set(want)), sorted(set(want) - set(e))
            issues.append("%s (%s) does not have exactly the keys %s (%s)" % (
                cid, action, ", ".join(want), "; ".join(x for x in ("extra: " + ", ".join(extra) if extra else "",
                                                                     "missing: " + ", ".join(missing) if missing
                                                                     else "") if x)))
            continue
        text = e["text"]
        if not isinstance(text, str) or not text.strip():
            issues.append("%s has empty text (%s)" % (cid, "a not-answered entry gives its reason"
                                                       if action == "not-answered" else "say what changed"))
            continue
        if len(text) > response.MAX_TEXT:
            issues.append("%s text has %d characters (at most %d)" % (cid, len(text), response.MAX_TEXT))
            continue
        if action == "wording":
            locs = e["locations"]
            if not isinstance(locs, list) or not locs or not all(isinstance(x, str) for x in locs):
                issues.append("%s is wording but its locations are not a non-empty list of text" % cid)
                continue
            bad = ["%s names %d locations (at most %d)" % (cid, len(locs), response.MAX_LOCATIONS)] \
                if len(locs) > response.MAX_LOCATIONS else []
            bad += ["%s names location %s twice" % (cid, json.dumps(x, ensure_ascii=False))
                    for x in sorted(x for x, c in collections.Counter(locs).items() if c > 1)]
            bad += ["%s names location %s, which is not in the paper" % (cid, json.dumps(x, ensure_ascii=False))
                    for x in locs if x not in where and x not in removed]
            bad += ["%s claims a change at %s, but %s" % (cid, x, "the title is unchanged" if x == delta.TITLE else
                                                          "that paragraph is unchanged")
                    for x in locs if (x in where or x in removed) and response.specific(x)
                    and not any(response.hits(x, c) for c in changes)]
            if not any(response.specific(x) and any(response.hits(x, c) for c in changes) for x in locs):
                bad.append("%s is wording but names no paragraph or Title that the delta shows changed (General and "
                           "section names only add context)" % cid)
            if bad:
                issues += bad
                continue
        good[cid] = {k2: e[k2] for k2 in want}
    issues += ["%s is answered %d times" % (i, c) for i, c in sorted(seen.items()) if c > 1 and i in ids]
    issues += ["%s is not a comment id of round %d" % (i, k) for i in sorted(seen) if i not in ids]
    missing = [i for i in ids if i not in seen]
    if missing:
        issues.append("no entry for %s" % ", ".join(missing))
    if issues:
        raise refuse("; ".join(issues))
    return [good[i] for i in ids]


def stored(k, entries, comments, ts, before, after):
    """response-final.json (B3): each entry with the role, severity and comment (location and text) it answers."""
    by_id = {c["id"]: c for c in comments}
    out = []
    for e in entries:
        c = by_id[e["id"]]
        item = {"id": e["id"], "role": c["role"], "severity": c["severity"],
                "comment": {"location": c["location"], "text": c["text"]}, "action": e["action"]}
        if e["action"] == "wording":
            item["locations"] = e["locations"]
        item["text"] = e["text"]
        out.append(item)
    return {"round": k, "ts": ts, "paper_before_sha256": before, "paper_after_sha256": after, "entries": out}


def _delta(slug, k):
    """(changes of paper.md against review-K/paper.md, the locations of paper.md, paper.md's sha256)."""
    before = revise._text(revise.final_copy(slug), "review-%d/paper.md of %s" % (k, slug))
    after_text, after = revise._paper_text(paper.path(slug), "paper.md of %s" % slug)
    return delta.compute(before, after_text), revise._where(after_text), after


def record(slug, path):
    """Validate the wording record in path and write response-final.json atomically; the stored record is returned.
    Refuses unless the final decision allows it (final_round), while the content freeze is broken, and while paper.md
    changes during the run. Running it again replaces the file."""
    from ara import gate2  # gate2 imports this module inside gate_revise
    k, data = final_round(slug)
    revise._raise_all(gate2._freeze(slug, {"round": k}), "")
    comments = revise._comments(slug, k, data)
    try:
        raw = response.read(path)
    except Problem as p:
        raise Problem("the wording record for %s in %s: %s" % (NAME, path, p.what),
                      "the file must hold only the wording record JSON object, so nothing else is read as part of it",
                      "save only the wording record ({\"round\": %d, \"entries\": [...]}) to %s with the Write tool, "
                      "then run %s" % (k, inbox_path(slug), _command(slug)))
    changes, where, after = _delta(slug, k)
    entries = validate(k, raw, comments, where, changes, "the wording record for %s in %s" % (NAME, path), slug)
    if integrity._sha_file(paper.path(slug)) != after:
        raise Problem("paper.md of %s changed while ara revise wording ran, so %s was not written" % (slug, NAME),
                      "the wording record and its delta must be of one version of the paper",
                      "finish the edit, record it (python3 -m ara draft record %s \"<section>\"), then run %s again"
                      % (slug, _command(slug)))
    out = stored(k, entries, comments, review._now(), data["paper_sha256"], after)
    write_atomic(_path(slug), json.dumps(out, indent=2, ensure_ascii=False) + "\n", "%s of %s" % (NAME, slug))
    return out


def load(slug):
    """The stored response-final.json, or None when it is missing or unreadable."""
    try:
        return revise._load(_path(slug))
    except (OSError, UnicodeDecodeError, ValueError, RecursionError):
        return None


def check(slug):
    """Problems with response-final.json (B4): [] when it is absent; else it must be allowed (final_round), current
    for paper.md, valid against the final round's comments and delta, and exactly what record gives for its entries."""
    rpath = _path(slug)
    if not os.path.lexists(rpath):
        return []
    name = "%s of %s" % (NAME, slug)
    fix = "run %s again" % _command(slug)
    why = "only ara revise wording writes it, from the wording record and the paragraph delta it computes"
    try:
        k, data = final_round(slug)
        comments = revise._comments(slug, k, data)
    except Problem as p:
        return [p if p.what.startswith(name) else
                Problem("%s cannot be checked: %s" % (name, p.what), p.why, "%s; then %s" % (p.fix, fix))]
    try:
        st = revise._load(rpath)
        raw = {"round": st.get("round"),
               "entries": [{x: e[x] for x in ENTRY_KEYS.get(e.get("action"), ENTRY_KEYS["not-answered"]) if x in e}
                           for e in st.get("entries")]}
    except (OSError, UnicodeDecodeError, ValueError, RecursionError, AttributeError, TypeError) as e:
        return [Problem("%s is not valid: %s" % (name, str(e) or type(e).__name__), why, fix)]
    try:
        changes, where, after = _delta(slug, k)
    except Problem as p:
        return [Problem("%s cannot be checked: %s" % (name, p.what), p.why, "%s; then %s" % (p.fix, fix))]
    if st.get("paper_after_sha256") != after:
        return [Problem("%s is stale: paper.md changed after ara revise wording" % name,
                        "the wording record describes another version of the paper", fix)]
    try:
        entries = validate(k, raw, comments, where, changes, name, slug)
    except Problem as p:
        return [Problem(p.what, why, fix)]
    again = stored(k, entries, comments, st.get("ts"), data["paper_sha256"], after)
    if not isinstance(st.get("ts"), str) or decision._same(again) != decision._same(st):
        return [Problem("%s was changed after ara revise wording" % name, why, fix)]
    return []
