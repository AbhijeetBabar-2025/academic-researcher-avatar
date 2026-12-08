"""The paragraph delta between the paper a review round judged and the revised paper: compute(before, after) lists the
changed, added and removed paragraphs per section, then the title; markdown(d) renders delta-N.json as delta-N.md.
Only ara writes the delta (ara/revise.py), so the model never reports its own changes. freeze_problems(slug, before,
after) is the content freeze after the final decision (ruling D3). Paper text is data."""
import collections
import difflib

from ara import apa, citecheck, integrity, library, method, paper, run, screening
from ara.review import _one_line
from ara.util import Problem

TITLE = "Title"
FREEZE_FIX = ("content is frozen after round 2 (ARCHITECTURE §7): change only wording, citation form and layout, and "
              "keep every number exactly as written; answer comments that need new claims or evidence as declined, "
              "with the reason")
FREEZE_WHY = ("after the final decision a claim is anchored by its paragraph, its quote links, its cited DOIs and its "
              "numbers, so no anchor may appear, disappear or move: a claim no reviewer saw must not reach export")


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


def _cite_resolver(slug):
    """f(text) -> the set of works text cites: the DOI of each included paper a citation resolves to (apa.cite_keys
    over all included papers, so the narrative and parenthetical forms are one work), else "<family> <year>"."""
    included = screening.included_dois(slug)
    keys = apa.cite_keys(library.lookup(library.load(), included)) if included else {}
    families = {k[0] for k in keys}
    return lambda text: {keys.get(c, "%s %s" % c) for c in citecheck.body_citations(text, families)}


def _anchors(p, cites, numbers=True):
    """What a paragraph's claims are anchored by: sorted quote links, cited works, number tokens (none when numbers is
    false) and the method mark."""
    return {"quote links": sorted(p.links), "cited works": sorted(cites(p.text)),
            "numbers": sorted(collections.Counter(integrity.number_tokens(p.text)).elements()) if numbers else [],
            "method marker": p.method}


def _shown_anchor(value):
    if isinstance(value, bool):
        return "present" if value else "absent"
    return ", ".join(value) or "none"


def _frozen_sections(doc, disclosure):
    """Every section but References (rendered from the library; the draft gate checks it against the citations), and
    but the AI Use Disclosure unless disclosure is true."""
    skip = {paper.norm(paper.REFERENCES)} | (set() if disclosure else {paper.norm(paper.DISCLOSURE)})
    return [s for s in doc.sections if paper.norm(s.name) not in skip]


def _frozen(where, what):
    return Problem("content is frozen: %s: %s" % (where, what), FREEZE_WHY, FREEZE_FIX)


def freeze_problems(slug, before_text, after_text):
    """The content freeze (ruling D3): one Problem per section of after_text (the revised paper) that breaks it
    against before_text (the last reviewed copy), naming the section and its first paragraph that breaks it. Sections
    match by position (a renamed heading is wording); per section the paragraph count is the same, and per paragraph
    the sorted quote-link ids, the cited works (resolved, so citation form may change), the multiset of number tokens
    (compared as written, so 1,617 -> 1617 is refused; not for a marked paragraph that is a fresh `ara method`
    render, whose numbers are the run's data) and the method marker are the same. The title and wording may
    change. References are left to the draft gate, and so is the AI Use Disclosure while run.json drafting is true
    (rule 10 ties it word for word to the user's disclosure.statement); with drafting false it is frozen like the
    body. [] when the freeze holds."""
    frozen = run.load(slug).get("drafting") is False  # as gates.disclosure_problems reads it
    old = _frozen_sections(paper.parse(before_text), frozen)
    new = _frozen_sections(paper.parse(after_text), frozen)
    if len(old) != len(new):
        names = [s.name for s in new]
        k = next((i for i, (a, b) in enumerate(zip(old, new)) if paper.norm(a.name) != paper.norm(b.name)),
                 min(len(old), len(new)))
        where = names[k] if k < len(names) else "after %s" % (names[-1] if names else "the title")
        return [_frozen(where, "the paper has %d sections besides References, the reviewed paper %d (a section was "
                               "added, removed, split or merged)" % (len(new), len(old)))]
    cites = _cite_resolver(slug)
    out = []
    for a, b in zip(old, new):
        if len(a.paragraphs) != len(b.paragraphs):
            texts = [[" ".join(p.text.split()) for p in s.paragraphs] for s in (a, b)]
            i = next((i for i, (x, y) in enumerate(zip(*texts)) if x != y), min(map(len, texts)))
            out.append(_frozen("%s ¶%d" % (b.name, i + 1), "%s has %d paragraphs, the reviewed paper %d (a paragraph "
                               "was added, removed, split or merged)" % (b.name, len(b.paragraphs), len(a.paragraphs))))
            continue
        broken = []
        for i, (p, q) in enumerate(zip(a.paragraphs, b.paragraphs)):
            # a marked paragraph that is a fresh `ara method` render states the run's data, not claims: the draft gate
            # demands the new render when run data changes, so its numbers are not frozen (the marker still is)
            numbers = not (p.method and q.method and method.is_current(slug, q))
            was, now = _anchors(p, cites, numbers), _anchors(q, cites, numbers)
            diff = ["%s %s, the reviewed paper %s" % (k, _shown_anchor(now[k]), _shown_anchor(was[k]))
                    for k in was if was[k] != now[k]]
            if diff:
                broken.append((i, diff))
        if broken:
            (i, diff), more = broken[0], [j for j, _ in broken[1:]]
            also = " (also %s)" % ", ".join("¶%d" % (j + 1) for j in more) if more else ""
            out.append(_frozen("%s ¶%d" % (b.name, i + 1), "%s; a paragraph's anchors may not change or move between "
                               "paragraphs%s" % ("; ".join(diff), also)))
    return out
