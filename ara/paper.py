"""paper.md (the draft stage): parse(text) splits it into sections, paragraphs, quote links and gap tags; skeleton()
builds the first version from outline.md; section_hash() is what provenance.jsonl records. The draft gate reads these."""
import hashlib
import os
import re

from ara import apa, citecheck, library, paths, screening
from ara.outline import _FENCE, _INLINE_CODE, GAP, GAP_CASE, has_letter
from ara.util import Problem

QUOTE_LINK = re.compile(r"\s*q:\s*(Q\d+)\s*")  # the text between '<!--' and '-->'
_WORD = re.compile(r"[^\W_]+(?:['’-][^\W_]+)*")
DISCLOSURE = "AI Use Disclosure"
REFERENCES = "References"
NOT_BODY = (DISCLOSURE.lower(), REFERENCES.lower())  # sections whose words are not counted
LINK_FIX = "write one comment per quote, each holding a single id: <!-- q:Q1 --> <!-- q:Q2 -->"


def section_hash(text):
    """sha-256 of a section's text (after its '## ' line): trailing whitespace stripped from each line, leading and
    trailing blank lines dropped, lines joined with LF. Comments are kept, so a changed quote link changes the hash."""
    lines = [ln.rstrip() for ln in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def norm(name):
    return name.strip().lower()


class Paragraph(object):
    def __init__(self):
        self.lines = []
        self.links = []  # quote ids linked to this paragraph, in order
        self.gaps = []   # text of each well-formed [MATERIAL GAP: text]
        self.bad_gaps = []  # empty gap tags and gap tags in the wrong case

    @property
    def text(self):
        return " ".join(self.lines)

    def finish(self):
        self.gaps, self.bad_gaps = gap_tags(self.text)


def gap_tags(text):
    """(well-formed gap texts, malformed gap tags) in text."""
    good, bad = [], []
    for m in GAP.finditer(text):
        body = (m.group(1) or "").strip()
        (good if has_letter(body) else bad).append(body if has_letter(body) else m.group(0))
    bad += GAP_CASE.findall(text)
    return good, bad


class Section(object):
    def __init__(self, name, line):
        self.name = name
        self.line = line
        self.raw_lines = []  # every line after the heading, comments included
        self.paragraphs = []
        self.links = []      # every well-formed quote id, in order
        self.bad_links = []  # (line number, comment text) of 'q:' comments that are not one id
        self.gaps = []
        self.bad_gaps = []
        self.words = 0

    @property
    def raw(self):
        return "\n".join(self.raw_lines)

    @property
    def sha256(self):
        return section_hash(self.raw)


class Paper(object):
    def __init__(self):
        self.titles = []
        self.sections = []
        self.fences = []  # line number of every code fence opener
        self.unclosed_comment = False
        self.problems = []  # Problems for the file as a whole: fences, an unclosed comment, malformed quote links

    @property
    def words(self):
        return sum(s.words for s in self.sections)

    def section(self, name):
        for s in self.sections:
            if norm(s.name) == norm(name):
                return s
        return None

    def body_text(self):
        """Prose of every section except the disclosure and the references, comments removed."""
        return "\n\n".join(p.text for s in self.sections if norm(s.name) not in NOT_BODY for p in s.paragraphs)


def _scan(text):
    """[(raw line, visible text, started inside a comment, [comments closed on this line], in a fence)] per line.
    A fence opens on a line of 3+ backticks or tildes (indent at most 3) and closes on the same character, at least as
    long; '<!--' inside a fence or inline code opens nothing, and a fence marker inside a comment opens nothing."""
    out, fence, in_comment, buf, fences = [], None, False, "", []
    for n, raw in enumerate(text.split("\n"), start=1):
        if fence:
            close, indent = raw.strip(), len(raw) - len(raw.lstrip(" "))
            if indent <= 3 and close and close == close[0] * len(close) and close[0] == fence[0] \
                    and len(close) >= len(fence):
                fence = None
            out.append((raw, "", False, [], True))
            continue
        m = None if in_comment else _FENCE.match(raw)
        if m:
            fence = m.group(1)
            fences.append(n)
            out.append((raw, "", False, [], True))
            continue
        started = in_comment
        scan = _INLINE_CODE.sub(lambda mm: "_" * len(mm.group(0)), raw)
        kept, closed, pos = "", [], 0
        while pos < len(raw):
            if in_comment:
                end = raw.find("-->", pos)
                if end < 0:
                    buf, pos = buf + raw[pos:] + "\n", len(raw)
                else:
                    closed.append(buf + raw[pos:end])
                    in_comment, buf, pos = False, "", end + 3
            else:
                start = scan.find("<!--", pos)
                if start < 0:
                    kept, pos = kept + raw[pos:], len(raw)
                else:
                    kept, in_comment, pos = kept + raw[pos:start], True, start + 4
        out.append((raw, kept, started, closed, False))
    return out, fences, in_comment


def parse(text):
    """A Paper from paper.md text (a leading BOM is dropped and CRLF read as LF). HTML comments are kept in a
    section's raw text (they are hashed) but are not prose. A comment 'q:Q3' is a quote link and attaches to the
    paragraph it sits in (a comment on a line of its own, to the paragraph above); another comment that starts with
    'q:' is malformed."""
    text = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    paper = Paper()
    lines, paper.fences, paper.unclosed_comment = _scan(text)
    current, para = None, None
    for n, (raw, vis, started, comments, fenced) in enumerate(lines, start=1):
        if not started and not fenced and raw.startswith("## ") and vis.startswith("## "):
            current, para = Section(vis[3:].strip(), n), None
            paper.sections.append(current)
            continue
        if not started and not fenced and vis.startswith("# ") and not vis.startswith("##"):
            paper.titles.append(vis[2:].strip())
            current, para = None, None
            continue
        if current is None:
            continue
        current.raw_lines.append(raw)
        if fenced:
            continue
        links = []
        for c in comments:
            m = QUOTE_LINK.fullmatch(c)
            if m:
                links.append(m.group(1))
            elif c.strip().startswith("q:"):
                current.bad_links.append((n, c))
        current.links += links
        comment_only = bool(raw.strip()) and not vis.strip()
        if comment_only or started and not vis.strip():
            target = para or (current.paragraphs[-1] if current.paragraphs else None)
            if target is not None:
                target.links += links
            continue
        if not vis.strip():
            para = None
            continue
        if vis.lstrip().startswith("#"):  # a sub-heading
            para = None
            continue
        if para is None:
            para = Paragraph()
            current.paragraphs.append(para)
        para.lines.append(vis.strip())
        para.links += links
    for s in paper.sections:
        for p in s.paragraphs:
            p.finish()
            s.gaps += p.gaps
            s.bad_gaps += p.bad_gaps
        if norm(s.name) not in NOT_BODY:
            prose = "\n".join(re.sub(r"\s+", " ", GAP_CASE.sub(" ", GAP.sub(" ", p.text))) for p in s.paragraphs)
            s.words = len(_WORD.findall(prose))
        for n, c in s.bad_links:
            paper.problems.append(Problem(
                "paper.md line %d: quote link <!--%s--> in '%s' is not one id" % (n, c, s.name),
                "a quote link names exactly one quote, as <!-- q:Q3 -->, so the gate can match it to its paragraph",
                LINK_FIX))
    for n in paper.fences:
        paper.problems.append(Problem("paper.md line %d opens a code fence" % n,
                                      "the gate cannot read paragraphs inside a fenced block", "remove the code fence"))
    if paper.unclosed_comment:
        paper.problems.append(Problem("paper.md has a '<!--' that is never closed",
                                      "everything after it is hidden from the gate", "close it with '-->' or remove it"))
    return paper


def skeleton(outline, statement, slug="<slug>"):
    """paper.md text: the title and every outline section (its Purpose, Words and claims in a comment), then the
    disclosure (holding statement, or nothing when it is empty) and the references."""
    def safe(s):
        return s.replace("-->", "-- >")
    out = ["# %s" % (outline.titles[0] if outline.titles else "Untitled"), ""]
    for s in outline.sections:
        out += ["## %s" % s.name, "<!--"]
        out += ["Purpose: %s" % safe(x) for x in s.purposes]
        out += ["Words: %s" % safe(x) for x in s.words]
        out += ["Claims to cover (write prose, cite each paper as (Author, Year), and link a quote from it after the paragraph):"]
        out += ["- %s" % safe(c.text) for c in s.claims]
        out += ["-->", ""]
    out += ["## %s" % DISCLOSURE, ""] + ([statement.strip(), ""] if statement.strip() else [])
    out += ["## %s" % REFERENCES, "", "<!-- run: python3 -m ara refs %s --paper -->" % slug, ""]
    return "\n".join(out)


def path(slug):
    return os.path.join(paths.run_dir(slug), "paper.md")


def read(slug):
    """The parsed paper.md of a run; Problem when it is missing or not UTF-8."""
    p = path(slug)
    if not os.path.isfile(p):
        raise Problem("run %s has no paper.md" % slug, "%s does not exist" % p,
                      "create the skeleton with: python3 -m ara template paper %s" % slug)
    try:
        with open(p, encoding="utf-8-sig") as f:
            return parse(f.read())
    except UnicodeDecodeError as e:
        raise Problem("paper.md of %s is not UTF-8 text" % slug, str(e), "save it as UTF-8")


def cited_dois(slug):
    """DOIs of the included papers that paper.md cites in its prose (a/b suffixes over all included papers), in APA order."""
    paper = read(slug)
    recs = library.lookup(library.load(), screening.included_dois(slug))
    sfx = apa.suffixes(recs)
    keys = {(apa.author_key(r)[0], apa.year_of(r) + sfx.get(r["doi"], "")): r for r in recs}
    cited = citecheck.body_citations(paper.body_text(), {k[0] for k in keys})
    return [r["doi"] for r in sorted(recs, key=apa.sort_key) if (apa.author_key(r)[0], apa.year_of(r) + sfx.get(r["doi"], "")) in cited]
