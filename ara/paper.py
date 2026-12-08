"""paper.md (the draft stage): parse(text) splits it into sections, paragraphs, quote links and gap tags; skeleton()
builds the first version from outline.md; section_hash() is what provenance.jsonl records. The draft gate reads these."""
import hashlib
import os
import re

from ara import apa, citecheck, library, paths, screening
from ara.outline import GAP, GAP_CASE, has_letter, scan_lines
from ara.util import Problem

QUOTE_LINK = re.compile(r"\s*q:\s*(Q\d+)\s*")  # the text between '<!--' and '-->'
METHOD_MARK = re.compile(r"\s*ara:method\s*")  # marks the paragraph `ara method` rendered (ara/method.py)
_WORD = re.compile(r"[^\W_]+(?:['’-][^\W_]+)*")
DISCLOSURE = "AI Use Disclosure"
REFERENCES = "References"
NOT_BODY = (DISCLOSURE.lower(), REFERENCES.lower())  # sections whose words are not counted
_HEADING = re.compile(r"#{1,6}(?: |$)")  # '#'s then a space (or nothing): a heading; '#x' is malformed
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
        self.method = False  # carries an <!-- ara:method --> marker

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
        self.visible = []    # those lines without their comments (fenced lines left out)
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


def parse(text):
    """A Paper from paper.md text (a leading BOM is dropped and CRLF read as LF). HTML comments are kept in a
    section's raw text (they are hashed) but are not prose. A comment 'q:Q3' is a quote link and attaches to the
    paragraph it sits in (a comment on a line of its own, to the paragraph above); another comment that starts with
    'q:' is malformed. A comment 'ara:method' marks its paragraph the same way; a second one is a Problem."""
    text = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    paper = Paper()
    lines, paper.fences, _, paper.unclosed_comment = scan_lines(text.split("\n"))
    current, para = None, None
    marks = []  # line number of every method marker
    for n, raw, vis, started, comments, fenced in lines:
        if not started and not fenced and raw.startswith("## ") and vis.startswith("## "):
            current, para = Section(vis[3:].strip(), n), None
            paper.sections.append(current)
            continue
        title = not started and not fenced and vis.startswith("# ") and not vis.startswith("##")
        if title:
            paper.titles.append(vis[2:].strip())
        shown = vis.strip()
        bad_heading = not fenced and shown.startswith("#") and not _HEADING.match(shown)
        if bad_heading:
            paper.problems.append(Problem(
                "paper.md line %d %r has no space after its #" % (n, shown),
                "a heading is '#'s, a space, then text; the gate would read this line as a subheading, so it would "
                "skip the evidence and word rules",
                "add a space after the #s (### <subheading>), or remove the #s if the line is prose"))
        if current is None:
            if shown and not title and not bad_heading and not fenced:
                paper.problems.append(Problem(
                    "paper.md line %d: text before the first section: %r" % (n, shown[:80]),
                    "only the '# <title>' line may come before the first '## ' section; text there is not checked, "
                    "counted or recorded by any rule",
                    "move the text into a section, or remove it"))
            continue
        current.raw_lines.append(raw)  # a stray '# ' line stays in its section (and its hash); rule 2 reports it
        if not fenced:
            current.visible.append(vis)
        if title:
            para = None
            continue
        if fenced:
            continue
        links, marked = [], False
        for c in comments:
            m = QUOTE_LINK.fullmatch(c)
            if m:
                links.append(m.group(1))
            elif METHOD_MARK.fullmatch(c):
                marks.append(n)
                marked = True
            elif c.strip().startswith("q:"):
                current.bad_links.append((n, c))
        current.links += links
        comment_only = bool(raw.strip()) and not vis.strip()
        if comment_only or started and not vis.strip():
            target = para or (current.paragraphs[-1] if current.paragraphs else None)
            if target is not None:
                target.links += links
                target.method = target.method or marked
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
        para.method = para.method or marked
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
    if len(marks) > 1:
        paper.problems.append(Problem(
            "paper.md has %d <!-- ara:method --> markers (lines %s), need at most 1"
            % (len(marks), ", ".join(str(n) for n in marks)),
            "the marker exempts one paragraph, the method paragraph, from the evidence and number checks",
            "keep the marker only after the paragraph printed by: python3 -m ara method <slug>"))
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


def read(slug, source=None):
    """The parsed paper.md of a run, or of the paper file source (a reviewed copy such as review-1/paper.md); Problem
    when it is missing or not UTF-8."""
    p = source or path(slug)
    name = os.path.relpath(p, paths.run_dir(slug)) if source else "paper.md"
    if not os.path.isfile(p):
        raise Problem("run %s has no %s" % (slug, name), "%s does not exist" % p,
                      "create the skeleton with: python3 -m ara template paper %s" % slug)
    try:
        with open(p, encoding="utf-8-sig") as f:
            return parse(f.read())
    except UnicodeDecodeError as e:
        raise Problem("%s of %s is not UTF-8 text" % (name, slug), str(e), "save it as UTF-8")


def cited_dois(slug, source=None):
    """DOIs of the included papers that paper.md (or the paper file source) cites in its prose (a/b suffixes over all
    included papers), in APA order."""
    paper = read(slug, source)
    included = screening.included_dois(slug)
    if not included:
        return []  # library.lookup of no DOIs is the whole library
    recs = library.lookup(library.load(), included)
    keys = apa.cite_keys(recs)
    cited = {keys[c] for c in citecheck.body_citations(paper.body_text(), {k[0] for k in keys}) if c in keys}
    return [r["doi"] for r in sorted(recs, key=apa.sort_key) if r["doi"] in cited]


def reference_records(slug):
    """[(record, a/b suffix)] of the papers paper.md cites, in APA order, with the suffixes assigned over every
    included paper: what `ara refs <slug> --paper` prints and the export renders."""
    included = screening.included_dois(slug)
    if not included:
        return []
    recs = library.lookup(library.load(), included)
    sfx = apa.suffixes(recs)
    cited = set(cited_dois(slug))
    return [(r, sfx.get(r["doi"], "")) for r in recs if r["doi"] in cited]
