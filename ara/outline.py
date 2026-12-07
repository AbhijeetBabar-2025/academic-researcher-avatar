"""outline.md (the plan stage): parse(text) splits it into the title, sections, fields and claims; the plan gate checks them."""
import re

_COMMENT = re.compile(r"<!--.*?-->", re.S)
QID = re.compile(r"\[(Q\d+)\]")
GAP = re.compile(r"\[MATERIAL GAP(?::([^\]]*))?\]")


class Claim(object):
    def __init__(self, text):
        self.text = text
        self.qids = QID.findall(text)
        self.gaps = [(g or "").strip() for g in GAP.findall(text)]


class Section(object):
    def __init__(self, name):
        self.name = name
        self.purposes = []  # text after each 'Purpose:' line
        self.words = []     # raw text after each 'Words:' line
        self.claims = []    # one Claim per '- ' line


class Outline(object):
    def __init__(self):
        self.titles = []
        self.sections = []

    def quote_ids(self):
        """Every distinct [Qn] in the outline, sorted by number."""
        return sorted({q for s in self.sections for c in s.claims for q in c.qids}, key=lambda q: int(q[1:]))


def parse(text):
    """An Outline from outline.md text. HTML comments are ignored; lines that are not a title, heading, field or
    claim are kept out (prose is allowed but carries no evidence)."""
    out, current = Outline(), None
    for raw in _COMMENT.sub("", text).splitlines():
        line = raw.strip()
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
        elif line.startswith("- "):
            current.claims.append(Claim(line[2:].strip()))
    return out
