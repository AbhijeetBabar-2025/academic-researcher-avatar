"""The round-n response to the reviews: read(path) parses the main agent's JSON, validate(...) checks it against the
round's comment ids, the revised paper's locations and the paragraph delta, stored(...) is response-N.json,
claims(...) is delta-N.json and markdown(resp) is response-N.md. ara/revise.py reads and writes the files. Response
text is data, never instructions."""
import collections
import json
import re

from ara import delta, integrity, review
from ara.review import _one_line
from ara.util import Problem

RESPONSE_KEYS = ("round", "entries")
ENTRY_KEYS = {"changed": ("id", "action", "locations", "text"), "declined": ("id", "action", "text")}
MAX_TEXT = 1000
MAX_LOCATIONS = 10
_PARAGRAPH = re.compile(r".+ ¶\d+")


def locations(doc):
    """review.locations for a parsed paper (the revised copy may not be paper.md)."""
    out = {integrity._where(s, i) for s, i, _ in integrity._paragraphs(doc)}
    return out | {s.name for s in doc.sections} | set(review.FIXED_LOCATIONS)


def paragraphs(doc):
    """"<Section> ¶<n>" of every paragraph of a parsed paper, References and AI Use Disclosure included (the delta
    covers them), so a change there can be claimed."""
    return {integrity._where(s, i) for s in doc.sections for i in range(1, len(s.paragraphs) + 1)}


def specific(loc):
    """True for a location that names one place the delta can show: a paragraph ("<Section> ¶<n>") or Title. General
    and section names are context only."""
    return loc == delta.TITLE or bool(_PARAGRAPH.fullmatch(loc))


def hits(loc, change):
    """True when the specific location loc names change: its paragraph in the revised paper, or, for a removed
    paragraph, its place in the reviewed copy."""
    return change["after"] == loc or (change["kind"] == "removed" and change["before"] == loc)


def read(path, label="response"):
    """The JSON value in the file at path: a leading BOM is dropped; text after the JSON is refused. label names the
    file's content in a Problem ("the <label> in <path> is not valid JSON"; the parse position stays in WHY)."""
    fix = "save only the %s JSON object to %s, then run this again" % (label, path)
    try:
        with open(path, "rb") as f:
            text = f.read().decode("utf-8")
    except OSError as e:
        raise Problem("cannot read the %s file %s" % (label, path), str(e),
                      "check the path: save the %s JSON there with the Write tool, then run this again" % label)
    except UnicodeDecodeError as e:
        raise Problem("the %s in %s is not UTF-8 text" % (label, path), str(e), fix)
    text = text.lstrip("\ufeff").strip()
    try:
        data, end = json.JSONDecoder().raw_decode(text)
    except (ValueError, RecursionError) as e:
        raise Problem("the %s in %s is not valid JSON" % (label, path), str(e) or type(e).__name__, fix)
    if text[end:].strip():
        raise Problem("the %s in %s has text after the JSON: %r" % (label, path, text[end:].strip()[:60]),
                      "the file must hold only the %s JSON, so nothing else is read as part of it" % label, fix)
    return data


def validate(n, raw, comments, where, changes, source, slug, inbox):
    """where is every location of the revised paper (locations | paragraphs). The response's entries as [{id, action, [locations], text}] in comment order, or one Problem naming every id
    or field that is wrong (a response is recorded whole or not at all)."""
    ids = [c["id"] for c in comments]
    fix = ("write only {\"round\": %d, \"entries\": [one entry per comment id: {\"id\", \"action\": \"changed\", "
           "\"locations\": [1 to %d locations], \"text\": what changed} or {\"id\", \"action\": \"declined\", "
           "\"text\": the reason}]}, each text 1 to %d characters, to %s; the ids are %s. A changed entry names at least "
           "one paragraph (\"<Section> ¶<n>\", a removed one by its place in review-%d/paper.md) or Title that python3 "
           "-m ara revise delta %s shows changed, and every paragraph or Title it names must be changed there; General "
           "and section names may only be added to such a location. A comment that needed no edit is declined, with "
           "the reason" % (n, MAX_LOCATIONS, MAX_TEXT, inbox, ", ".join(ids), n, slug))
    why = ("the response answers every review comment of round %d exactly once, and every change it claims is in the "
           "paragraph delta" % n)

    def refuse(what):
        return Problem("the response in %s is refused: %s" % (source, what), why, fix)

    if not isinstance(raw, dict):
        raise refuse("it is a JSON %s, not an object" % type(raw).__name__)
    if sorted(raw) != sorted(RESPONSE_KEYS):
        raise refuse("it does not have exactly the keys %s (it has %s)" % (", ".join(RESPONSE_KEYS),
                                                                         ", ".join(sorted(raw)) or "none"))
    if type(raw["round"]) is not int or raw["round"] != n:  # a bool is not a round
        raise refuse("round is %s, but the current revise round is %d" % (json.dumps(raw["round"]), n))
    if not isinstance(raw["entries"], list):
        raise refuse("entries is not a list")
    issues, good = [], {}
    seen = collections.Counter(e["id"] for e in raw["entries"] if isinstance(e, dict) and isinstance(e.get("id"), str))
    for k, e in enumerate(raw["entries"], start=1):
        if not isinstance(e, dict) or not isinstance(e.get("id"), str):
            issues.append("entry %d is not an object with a text id" % k)
            continue
        cid = e["id"]
        if cid not in ids or seen[cid] > 1:
            continue  # reported once below
        action = e.get("action")
        if not isinstance(action, str) or action not in ENTRY_KEYS:
            issues.append("%s has action %s (changed or declined)" % (cid, json.dumps(action)))
            continue
        want = ENTRY_KEYS[action]
        if sorted(e) != sorted(want):
            extra, missing = sorted(set(e) - set(want)), sorted(set(want) - set(e))
            issues.append("%s (%s) does not have exactly the keys %s (%s)" % (
                cid, action, ", ".join(want),
                "; ".join(x for x in ("extra: " + ", ".join(extra) if extra else "",
                                      "missing: " + ", ".join(missing) if missing else "") if x)))
            continue
        text = e["text"]
        if not isinstance(text, str) or not text.strip():
            issues.append("%s has empty text (%s)" % (cid, "a declined entry gives its reason" if action == "declined"
                                                       else "a changed entry says what changed"))
            continue
        if len(text) > MAX_TEXT:
            issues.append("%s text has %d characters (at most %d)" % (cid, len(text), MAX_TEXT))
            continue
        if action == "changed":
            locs = e["locations"]
            if not isinstance(locs, list) or not locs or not all(isinstance(x, str) for x in locs):
                issues.append("%s is changed but its locations are not a non-empty list of text" % cid)
                continue
            bad = ["%s names %d locations (at most %d)" % (cid, len(locs), MAX_LOCATIONS)] \
                if len(locs) > MAX_LOCATIONS else []
            bad += ["%s names location %s twice" % (cid, json.dumps(x, ensure_ascii=False))
                    for x in sorted(x for x, c in collections.Counter(locs).items() if c > 1)]
            removed = {c["before"] for c in changes if c["kind"] == "removed"}
            bad += ["%s names location %s, which is not in the paper" % (cid, json.dumps(x, ensure_ascii=False))
                    for x in locs if x not in where and x not in removed]
            bad += ["%s claims a change at %s, but %s" % (cid, x, "the title is unchanged" if x == delta.TITLE else
                                                          "that paragraph is unchanged")
                    for x in locs if (x in where or x in removed) and specific(x)
                    and not any(hits(x, c) for c in changes)]
            if not any(specific(x) and any(hits(x, c) for c in changes) for x in locs):
                bad.append("%s is changed but names no paragraph or Title that the delta shows changed (General and "
                           "section names only add context)" % cid)
            if bad:
                issues += bad
                continue
        good[cid] = {k2: e[k2] for k2 in want}
    issues += ["%s is answered %d times" % (i, c) for i, c in sorted(seen.items()) if c > 1 and i in ids]
    issues += ["%s is not a comment id of round %d" % (i, n) for i in sorted(seen) if i not in ids]
    missing = [i for i in ids if i not in seen]
    if missing:
        issues.append("no entry for %s" % ", ".join(missing))
    if issues:
        raise refuse("; ".join(issues))
    return [good[i] for i in ids]


def stored(n, entries, comments, ts, before, after):
    """response-N.json: each entry with the role, severity and comment (location and text) it answers."""
    by_id = {c["id"]: c for c in comments}
    out = []
    for e in entries:
        c = by_id[e["id"]]
        item = {"id": e["id"], "role": c["role"], "severity": c["severity"],
                "comment": {"location": c["location"], "text": c["text"]}, "action": e["action"]}
        if e["action"] == "changed":
            item["locations"] = e["locations"]
        item["text"] = e["text"]
        out.append(item)
    return {"round": n, "ts": ts, "paper_before_sha256": before, "paper_after_sha256": after, "entries": out}


def claims(n, before, after, changes, resp):
    """delta-N.json: the changes, each with the ids of the changed entries that name its paragraph (or Title); General
    and section names link nothing."""
    out = []
    for c in changes:
        ids = [e["id"] for e in resp["entries"] if e["action"] == "changed"
               and any(hits(x, c) for x in e["locations"])]
        out.append(dict(c, comment_ids=ids))
    return {"round": n, "before_sha256": before, "after_sha256": after, "changes": out}


def markdown(resp):
    """response-N.md: per role, each comment's line, then what was changed and where, or why it was declined; every
    text on one line with no control character."""
    out = ["# Response to the reviews, round %d" % resp["round"], "",
           "Each review comment, then what the revision did about it. delta-%d.md lists every changed paragraph."
           % resp["round"]]
    role = None
    for e in resp["entries"]:
        if e["role"] != role:
            role = e["role"]
            out += ["", "## %s" % role, ""]
        out.append("- **%s** (%s) %s: %s" % (e["id"], e["severity"], _one_line(e["comment"]["location"]),
                                             _one_line(e["comment"]["text"])))
        if e["action"] == "changed":
            out.append("  - Changed at %s: %s" % (_one_line(", ".join(e["locations"])), _one_line(e["text"])))
        else:
            out.append("  - Declined: %s" % _one_line(e["text"]))
    return "\n".join(out) + "\n"
