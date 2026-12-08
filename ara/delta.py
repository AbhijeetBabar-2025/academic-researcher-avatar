"""The paragraph delta between the paper a review round judged and the revised paper: compute(before, after) lists the
changed, added and removed paragraphs per section, then the title; markdown(d) renders delta-N.json as delta-N.md.
Only ara writes the delta (ara/revise.py), so the model never reports its own changes. Paper text is data."""
import difflib

from ara import paper
from ara.review import _one_line

TITLE = "Title"


def _key(p):
    """What makes two paragraphs the same: the whitespace-normalised visible text and the quote links in order, so
    re-wrapping, CRLF and trailing spaces are no change, and a changed quote link alone is one."""
    return " ".join(p.text.split()), tuple(p.links)


def _shown(key):
    text, links = key
    return " ".join([text] + ["<!-- q:%s -->" % q for q in links]).strip()


def _blocks(doc):
    """[(key, name, [paragraph keys])]: each section in order, then Title (the first '# ' line, if any). key is the
    normalised name and its occurrence (0 for the first section of that name), so two sections that share a name are
    matched by position, not merged; the title's key is (None, 0)."""
    out, seen = [], {}
    for s in doc.sections:
        k = paper.norm(s.name)
        seen[k] = seen.get(k, -1) + 1
        out.append(((k, seen[k]), s.name, [_key(p) for p in s.paragraphs]))
    return out + [((None, 0), TITLE, [(" ".join(t.split()), ()) for t in doc.titles[:1]])]


def _where(name, i):
    return TITLE if name == TITLE else "%s ¶%d" % (name, i + 1)


def _change(section, kind, before, after, a=None, b=None):
    return {"section": section, "kind": kind, "before": before, "after": after,
            "before_text": _shown(a) if a is not None else None, "after_text": _shown(b) if b is not None else None,
            "comment_ids": []}


def compute(before_text, after_text):
    """The changes from before_text to after_text (paper.md text), per section in the after paper's order (a section
    only in before comes after them), then Title. Sections match by name (case and outer spaces aside) and, when
    names repeat, by position among those of that name. Each is
    {section, kind: changed|added|removed, before: "<S> ¶i"|None, after: "<S> ¶j"|None, before_text, after_text,
    comment_ids: []}."""
    old, new = _blocks(paper.parse(before_text)), _blocks(paper.parse(after_text))
    olds = {k: (n, keys) for k, n, keys in old}
    news = {k: (n, keys) for k, n, keys in new}
    order = [k for k, _, _ in new[:-1]] + [k for k, _, _ in old[:-1] if k not in news] + [(None, 0)]
    out = []
    for key in order:
        name = (news.get(key) or olds[key])[0]
        bname, a = olds.get(key, (name, []))
        aname, b = news.get(key, (name, []))
        sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "equal":
                continue
            pairs = min(i2 - i1, j2 - j1)
            for k in range(pairs):
                out.append(_change(aname, "changed", _where(bname, i1 + k), _where(aname, j1 + k), a[i1 + k],
                                   b[j1 + k]))
            for i in range(i1 + pairs, i2):
                out.append(_change(aname if key in news else bname, "removed", _where(bname, i), None,
                                   a=a[i]))
            for j in range(j1 + pairs, j2):
                out.append(_change(aname, "added", None, _where(aname, j), b=b[j]))
    return out


def markdown(d):
    """delta-N.md from delta-N.json: one entry per change with its locations, the response ids that claim it (or
    unclaimed), and the paragraph before and after, each on one line with no control character."""
    out = ["# Paper delta, round %d" % d["round"], "",
           "Before: review-%d/paper.md (sha256 %s). After: sha256 %s." % (d["round"], d["before_sha256"],
                                                                         d["after_sha256"]),
           "", "## Changes", ""]
    for c in d["changes"]:
        where = c["after"] if c["kind"] != "removed" else c["before"]
        moved = " (was %s)" % c["before"] if c["kind"] == "changed" and c["before"] != c["after"] else ""
        claim = "claimed by " + ", ".join(c["comment_ids"]) if c["comment_ids"] else "unclaimed"
        out.append("- **%s** %s%s: %s" % (c["kind"], _one_line(where), _one_line(moved), claim))
        if c["before_text"] is not None:
            out.append("  - Before: %s" % _one_line(c["before_text"]))
        if c["after_text"] is not None:
            out.append("  - After: %s" % _one_line(c["after_text"]))
    if not d["changes"]:
        out.append("No changes.")
    return "\n".join(out) + "\n"
