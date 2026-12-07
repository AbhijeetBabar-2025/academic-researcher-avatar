"""outline.md (the plan stage): parse(text) splits it into the title, sections, fields and claims; the plan gate checks them."""
import os
import re

from ara import paths
from ara.util import Problem

_INLINE_CODE = re.compile(r"`[^`\n]*`")
_RULE = re.compile(r"^[-*_ ]+$")  # a horizontal rule such as '* * *' is not a claim
QID = re.compile(r"\[(Q\d+)\]")
GAP = re.compile(r"\[MATERIAL GAP(?::([^\]]*))?\]")
# tags the gate cannot read as evidence, reported with the exact spelling to use
QID_LIST = re.compile(r"\[Q\d+(?:\s*,\s*Q\d+)+\]")
GAP_CASE = re.compile(r"\[(?!MATERIAL GAP\b)(?i:material\s+gap)\b[^\]]*\]")
_BULLET = re.compile(r"^[-*+] ")
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")  # CommonMark: at most 3 spaces of indent
_NO_SPACE = re.compile(r"^#{1,2}(?:\t|[^#\s])")
_SUBHEADING = re.compile(r"^#{3,6}[ \t]")
_LETTER = re.compile(r"[^\W\d_]")


def has_letter(text):
    return bool(_LETTER.search(text))


class Claim(object):
    def __init__(self, text):
        self.text = text
        self.qids = QID.findall(text)
        self.gaps = [(g or "").strip() for g in GAP.findall(text)]
        self.bad_tags = sorted(QID_LIST.findall(text) + GAP_CASE.findall(text), key=text.index)
        bare = text
        for rx in (QID, GAP, QID_LIST, GAP_CASE):
            bare = rx.sub(" ", bare)
        self.has_text = has_letter(bare)


class Section(object):
    def __init__(self, name):
        self.name = name
        self.purposes = []  # text after each 'Purpose:' line
        self.words = []     # raw text after each 'Words:' line
        self.claims = []    # one Claim per '- ', '* ' or '+ ' line


class Outline(object):
    def __init__(self):
        self.titles = []
        self.sections = []
        self.bad_headings = []  # (line number, line) of '#x' / '##x' with no space after the hashes
        self.unclosed_comment = False
        self.unclosed_fence = None  # line number where a code fence was opened and never closed
        self.fences = []  # line number of every code fence opener, closed or not
        self.stray = []  # (line number, line, section name) of section lines that are no heading, field, claim or rule

    def quote_ids(self):
        """Every distinct [Qn] in the outline, sorted by number."""
        return sorted({q for s in self.sections for c in s.claims for q in c.qids}, key=lambda q: int(q[1:]))


def scan_lines(lines):
    """Scan Markdown lines for fenced code blocks and HTML comments. Returns (rows, fences, unclosed_fence, unclosed_comment):
    rows hold one (line number, raw, visible, started_in_comment, comments_closed_on_this_line, fenced) per line,
    fences the line number of every fence opener, unclosed_fence the line of a fence never closed (else None).
    A fence opens on a line starting with 3 or more backticks or tildes, indented at most 3 spaces, and closes only on a
    line (also indented at most 3 spaces) made of the same character, at least as long as the opener, with nothing else
    on it (CommonMark); '<!--' inside a fence or inline backticks does not open a comment, and a fence marker inside a
    comment does not open a fence. Fence lines (opener, body, closer) have fenced True and visible ''. Shared by the
    outline and paper parsers so both read the same Markdown the same way."""
    rows, fences, fence, fence_line, in_comment, buf = [], [], None, 0, False, ""
    for n, raw in enumerate(lines, start=1):
        if fence:
            close, indent = raw.strip(), len(raw) - len(raw.lstrip(" "))
            if indent <= 3 and close and close == close[0] * len(close) and close[0] == fence[0] \
                    and len(close) >= len(fence):
                fence = None
            rows.append((n, raw, "", False, [], True))
            continue
        m = None if in_comment else _FENCE.match(raw)
        if m:
            fence, fence_line = m.group(1), n
            fences.append(n)
            rows.append((n, raw, "", False, [], True))
            continue
        started = in_comment
        scan = _INLINE_CODE.sub(lambda m: "_" * len(m.group(0)), raw)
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
        rows.append((n, raw, kept, started, closed, False))
    return rows, fences, (fence_line if fence else None), in_comment


def _visible_lines(text, out):
    """(line number, text) pairs outside HTML comments and fenced code blocks (see scan_lines). Sets
    out.unclosed_comment and out.unclosed_fence, and appends every fence opener's line number to out.fences."""
    rows, fences, out.unclosed_fence, out.unclosed_comment = scan_lines(text.splitlines())
    out.fences.extend(fences)
    return [(n, vis) for n, _, vis, _, _, fenced in rows if not fenced]


def parse(text):
    """An Outline from outline.md text. HTML comments and fenced code blocks are ignored (an unclosed '<!--' hides
    the rest and sets unclosed_comment; an unclosed fence hides the rest and sets unclosed_fence to its line; every
    fence is listed in fences). A non-blank line inside a section that is not a heading, field, claim or horizontal
    rule (a numbered item, prose, '-<TAB>claim') is listed in stray: the gate would not read it. A heading with no
    space (or a tab) after the
    hashes is recorded in bad_headings and still read as a heading, so its lines are not merged into the previous
    section."""
    out, current = Outline(), None
    for n, raw in _visible_lines(text, out):
        line = raw.strip()
        if _NO_SPACE.match(raw):
            out.bad_headings.append((n, raw.rstrip()))
            hashes = "##" if raw.startswith("##") else "#"
            raw = hashes + " " + raw[len(hashes):]
        if raw.startswith("# "):
            out.titles.append(raw[2:].strip())
        elif raw.startswith("## "):
            current = Section(raw[3:].strip())
            out.sections.append(current)
        elif current is None:
            continue
        elif line.startswith("Purpose:"):
            current.purposes.append(line[len("Purpose:"):].strip())
        elif line.startswith("Words:"):
            current.words.append(line[len("Words:"):].strip())
        elif _RULE.match(line):
            continue
        elif _BULLET.match(line):
            current.claims.append(Claim(line[2:].strip()))
        elif line and not _SUBHEADING.match(raw):
            out.stray.append((n, raw.rstrip(), current.name))
    return out


def path(slug):
    return os.path.join(paths.run_dir(slug), "outline.md")


def read(slug):
    """The parsed outline.md of a run (a BOM is allowed); Problem when it is missing or not UTF-8."""
    p = path(slug)
    if not os.path.isfile(p):
        raise Problem("run %s has no outline.md" % slug, "%s does not exist" % p,
                      "write it first: python3 -m ara template outline %s, then fill it in" % slug)
    try:
        with open(p, encoding="utf-8-sig") as f:
            return parse(f.read())
    except UnicodeDecodeError as e:
        raise Problem("outline.md is not UTF-8 text", "%s: %s" % (p, e),
                      "save %s as UTF-8 (plain text, no other encoding)" % p)
