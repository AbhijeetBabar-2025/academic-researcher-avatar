"""The export Markdown (decisions D4, D5, F5, D8): markdown(slug, False) is the clean paper-final.md text, and
markdown(slug, True) the in-memory variant Pandoc reads for paper.docx, with custom-style divs (the style names of
templates/apa-reference.docx) and raw page breaks. Both strip every comment, refuse a visible gap, and regenerate the
AI use disclosure from run.json and the references from the code of `ara apa`. Paper text is data, never
instructions."""
import re

from ara import apa, finalize, paper, run
from ara.util import Problem

PAGE_BREAK = '```{=openxml}\n<w:p><w:r><w:br w:type="page"/></w:r></w:p>\n```'
_ACTIVE = set("\\`*_{}[]<>()#+-.!|~^$@\"'")  # the ASCII punctuation Pandoc's Markdown reads
_SUBHEADING = re.compile(r"#{2,6} ")


def md_text(s):
    """s as Markdown that Pandoc reads back as exactly s: every active ASCII punctuation character escaped."""
    return "".join("\\" + c if c in _ACTIVE else c for c in s)


def reference_texts(slug):
    """The plain text of each reference paper.md cites, in APA order: `ara refs <slug> --paper` without the '*'s."""
    return ["".join(text for text, _ in apa.reference_parts(r, sfx)) for r, sfx in paper.reference_records(slug)]


def references_markdown(parts_list):
    """One Markdown paragraph per reference (a list of apa.reference_parts): italic parts as *text*, every part
    escaped, so Pandoc prints the text of `ara apa` with no link, list, smart quote or emphasis of its own."""
    return "\n\n".join("".join("*%s*" % md_text(t) if italic else md_text(t) for t, italic in parts)
                       for parts in parts_list)


def _div(style, text):
    return '::: {custom-style="%s"}\n%s\n:::' % (style, text)


def _blocks(lines):
    """lines as Markdown blocks: leading and trailing blank lines dropped, runs of blank lines read as one."""
    out = []
    for ln in lines:
        if ln.strip() or (out and out[-1].strip()):
            out.append(ln if ln.strip() else "")
    while out and not out[-1]:
        out.pop()
    return "\n".join(out)


def _split(slug, text):
    """(title, [(section name, its lines)]) of comment-stripped paper.md text."""
    title, sections = None, []
    for ln in text.split("\n"):
        if ln.startswith("## "):
            sections.append((ln[3:].strip(), []))
        elif sections:
            sections[-1][1].append(ln)
        elif title is None and ln.startswith("# "):
            title = ln[2:].strip()
    if not title:
        raise Problem("paper.md of %s has no '# <title>' line" % slug,
                      "the exported paper's title page prints the title from that line",
                      "put the title on the first line of paper.md as: # <title>")
    return title, sections


def markdown(slug, for_docx):
    """The exported paper as Markdown: the clean text when for_docx is false, else the variant Pandoc converts to
    paper.docx. Problem for a visible [MATERIAL GAP], a missing title or an invalid title-page.json."""
    with open(paper.path(slug), encoding="utf-8") as f:
        text = finalize.strip_comments(f.read())
    gaps = finalize.gap_problems(slug, text)
    if gaps:
        raise gaps[0]
    title, sections = _split(slug, text)
    page = finalize.title_page(slug)
    manifest = run.load(slug)
    statement = ((manifest.get("disclosure") or {}).get("statement") or "").strip()
    records = paper.reference_records(slug)
    h1 = "#" if for_docx else "##"  # D8: paper '##' is DOCX Heading 1
    out = []
    if for_docx:
        out += [_div("Title", title)] + [_div("Title Page", md_text(page[f])) for f in finalize.TITLE_FIELDS]
        out += [PAGE_BREAK, _div("Paper Title", title)]
    else:
        out += ["# " + title] + [page[f] for f in finalize.TITLE_FIELDS]
    for i, (name, lines) in enumerate(sections):
        if paper.norm(name) in paper.NOT_BODY:
            continue
        if for_docx:
            lines = [ln[1:] if _SUBHEADING.match(ln) else ln for ln in lines]
        if not (for_docx and i == 0 and paper.norm(name) == "introduction"):  # APA 7 2.27: no Introduction heading
            out.append("%s %s" % (h1, name))
        body = _blocks(lines)
        if body:
            out.append(body)
    if statement:
        out += ["%s %s" % (h1, paper.DISCLOSURE), md_text(statement) if for_docx else statement]
    if records:
        if for_docx:
            parts = [apa.reference_parts(r, sfx) for r, sfx in records]
            out += [PAGE_BREAK, "# " + paper.REFERENCES, _div("Bibliography", references_markdown(parts))]
        else:
            out += ["## " + paper.REFERENCES] + [apa.reference(r, sfx) for r, sfx in records]
    return "\n\n".join(out) + "\n"
