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


def _unchanged(loc, changes):
    """Why a change claimed at loc is not in the delta, or None when it is."""
    if loc == "General":
        return None if changes else "the paper is unchanged"
    if any(c["after"] == loc or c["section"] == loc for c in changes):
        return None
    if loc == delta.TITLE:
        return "the title is unchanged"
    return "that paragraph is unchanged" if _PARAGRAPH.fullmatch(loc) else "that section is unchanged"


def read(path):
    """The JSON value in the file at path: a leading BOM is dropped; text after the JSON is refused."""
    fix = "save only the response JSON object to %s, then run this again" % path
    try:
        with open(path, "rb") as f:
            text = f.read().decode("utf-8")
    except OSError as e:
        raise Problem("cannot read the response file %s" % path, str(e),
                      "check the path: save the response JSON there with the Write tool, then run this again")
    except UnicodeDecodeError as e:
        raise Problem("the response in %s is not UTF-8 text" % path, str(e), fix)
    text = text.lstrip("\ufeff").strip()
    try:
        data, end = json.JSONDecoder().raw_decode(text)
    except (ValueError, RecursionError) as e:
        raise Problem("the response in %s is not valid JSON" % path, str(e) or type(e).__name__, fix)
    if text[end:].strip():
        raise Problem("the response in %s has text after the JSON: %r" % (path, text[end:].strip()[:60]),
                      "the file must hold only the response JSON, so nothing else is read as part of it", fix)
    return data


def validate(n, raw, comments, where, changes, source, slug, inbox):
    """The response's entries as [{id, action, [locations], text}] in comment order, or one Problem naming every id
    or field that is wrong (a response is recorded whole or not at all)."""
    ids = [c["id"] for c in comments]
    fix = ("write only {\"round\": %d, \"entries\": [one entry per comment id: {\"id\", \"action\": \"changed\", "
           "\"locations\": [1 to %d locations of the revised paper], \"text\": what changed} or {\"id\", \"action\": "
           "\"declined\", \"text\": the reason}]}, each text 1 to %d characters, to %s; the ids are %s; locations are "
           "as in python3 -m ara review packet %s, and python3 -m ara revise delta %s shows what changed"
           % (n, MAX_LOCATIONS, MAX_TEXT, inbox, ", ".join(ids), slug, slug))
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
        if action not in ENTRY_KEYS:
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
            bad += ["%s names location %s, which is not in the paper" % (cid, json.dumps(x, ensure_ascii=False))
                    for x in locs if x not in where]
            bad += ["%s claims a change at %s, but %s" % (cid, x, _unchanged(x, changes))
                    for x in locs if x in where and _unchanged(x, changes)]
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
    """delta-N.json: the changes, each with the ids of the changed entries whose locations name it or its section."""
    out = []
    for c in changes:
        ids = [e["id"] for e in resp["entries"] if e["action"] == "changed"
               and any(x in (c["after"], c["section"]) for x in e["locations"])]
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
