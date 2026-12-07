"""outline.md (the plan stage): parse(text) splits it into the title, sections, fields and claims; the plan gate checks them."""
import re

_COMMENT = re.compile(r"<!--.*?-->", re.S)
QID = re.compile(r"\[(Q\d+)\]")
GAP = re.compile(r"\[MATERIAL GAP(?::([^\]]*))?\]")
# tags the gate cannot read as evidence, reported with the exact spelling to use
QID_LIST = re.compile(r"\[Q\d+(?:\s*,\s*Q\d+)+\]")
GAP_CASE = re.compile(r"\[(?!MATERIAL GAP\b)(?i:material\s+gap)\b[^\]]*\]")
_BULLET = re.compile(r"^[-*+] ")
_FENCE = re.compile(r"^(```|~~~)")
_NO_SPACE = re.compile(r"^#{1,2}[^#\s]")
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

    def quote_ids(self):
        """Every distinct [Qn] in the outline, sorted by number."""
        return sorted({q for s in self.sections for c in s.claims for q in c.qids}, key=lambda q: int(q[1:]))


def parse(text):
    """An Outline from outline.md text. HTML comments and fenced code blocks are ignored (an unclosed '<!--' hides
    the rest and sets unclosed_comment); lines that are not a title, heading, field or claim carry no evidence. A
    heading with no space after the hashes is recorded in bad_headings and still read as a heading, so its lines are
    not merged into the previous section."""
    out, current, fenced = Outline(), None, False
    text = _COMMENT.sub(lambda m: "\n" * m.group(0).count("\n"), text)  # keep line numbers
    if "<!--" in text:
        out.unclosed_comment = True
        text = text[:text.index("<!--")]
    for n, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if _FENCE.match(line):
            fenced = not fenced
            continue
        if fenced:
            continue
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
        elif _BULLET.match(line):
            current.claims.append(Claim(line[2:].strip()))
    return out
