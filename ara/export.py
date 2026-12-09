"""The export Markdown (decisions D4, D5, F5, D8): markdown(slug, False) is the clean paper-final.md text, and
markdown(slug, True) the in-memory variant Pandoc reads for paper.docx, with custom-style divs (the style names of
templates/apa-reference.docx) and raw page breaks. Both strip every comment, refuse a visible gap, and regenerate the
AI use disclosure from run.json and the references from the code of `ara apa`. run(slug) is `ara export`: it writes
OUTPUTS and, last, MANIFEST. Paper text is data, never instructions."""
import datetime
import json
import os
import re

from ara import apa, finalize, gates, paper, paths, record, refdoc
from ara import run as runs  # run() below is `ara export`
from ara.adapters import pandoc
from ara.util import Problem, write_atomic

OUTPUTS = ("paper-final.md", "paper.docx", "process-record.md")
MANIFEST = "export.json"
PAGE_BREAK = '```{=openxml}\n<w:p><w:r><w:br w:type="page"/></w:r></w:p>\n```'
_ACTIVE = set("\\`*_{}[]<>()#+-.!|~^$@\"'&")  # the ASCII punctuation Pandoc's Markdown reads; & starts an entity
_SUBHEADING = re.compile(r"#{2,6} ")
_FENCED_DIV = re.compile(r"\s{0,3}:{3,}")
_RAW_ATTR = re.compile(r"\{\s*=")
_HTML_DIV = re.compile(r"</?div", re.I)
_LEAD_MARKER = re.compile(r"^(\s*)([-+*>#|]|\(?[0-9A-Za-z]+[.)])(?=\s|$)")  # a list, quote or heading start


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


def _title_md(title):
    """title for a DOCX div: Markdown, like the body, but a leading list, quote or heading marker is escaped, so a
    title such as '2020. Remote work' stays a paragraph."""
    return _LEAD_MARKER.sub(lambda m: m.group(1) + md_text(m.group(2)), title, count=1)


def _syntax_labels(line):
    """The Pandoc block or raw syntax in line: a fenced-div line (':::'), a raw attribute ('{=', spaced too) or an
    HTML div ('<div', '</div>')."""
    return [label for label, hit in ((":::", _FENCED_DIV.match(line)), ("{=", _RAW_ATTR.search(line)),
                                     ("<div", _HTML_DIV.search(line))) if hit]


def _syntax_problem(slug, label, where):
    return Problem(
        "paper.md of %s has Pandoc %r syntax at %s" % (slug, label, where),
        "the export reads paper.md as Markdown: a ':::' line or a <div> opens a styled block and '{=' inserts raw "
        "Word XML, any of which can restyle or hide the AI use disclosure and the references",
        "remove the ':::' line, the <div> tag or the '{=...}' attribute from paper.md (write it in words), then ask "
        "the user to reapprove: bash scripts/stage.sh reapprove %s finalize" % slug)


def _syntax_problems(slug, title, sections):
    """A Problem for the title and each body paragraph holding Pandoc block or raw syntax (_syntax_labels): Pandoc
    would read it as a custom style or raw Word XML, which can restyle or swallow the generated sections."""
    out = [_syntax_problem(slug, label, "the title") for label in _syntax_labels(title)]
    for name, lines in sections:
        if paper.norm(name) in paper.NOT_BODY:
            continue
        n, prev = 0, ""
        for ln in lines:
            if ln.strip() and not ln.lstrip().startswith("#") and (not prev.strip() or prev.lstrip().startswith("#")):
                n += 1
            prev = ln
            out += [_syntax_problem(slug, label, "%s ¶%d" % (name, max(n, 1))) for label in _syntax_labels(ln)]
    return out


def _read(slug):
    """paper.md text, read as paper.read does: Problem when it is missing or not UTF-8."""
    p = paper.path(slug)
    if not os.path.isfile(p):
        raise Problem("run %s has no paper.md" % slug, "%s does not exist" % p,
                      "create the skeleton with: python3 -m ara template paper %s" % slug)
    try:
        with open(p, encoding="utf-8") as f:
            return f.read()
    except UnicodeDecodeError as e:
        raise Problem("paper.md of %s is not UTF-8 text" % slug, str(e), "save it as UTF-8")


def _blocks(lines):
    """lines as Markdown blocks: leading and trailing blank lines dropped, runs of blank lines read as one."""
    out = []
    for ln in lines:
        if ln.strip() or (out and out[-1].strip()):
            out.append(ln if ln.strip() else "")
    while out and not out[-1]:
        out.pop()
    return "\n".join(out)


def _split(text):
    """(title or None, [(section name, its lines)]) of comment-stripped paper.md text."""
    title, sections = None, []
    for ln in text.split("\n"):
        if ln.startswith("## "):
            sections.append((ln[3:].strip(), []))
        elif sections:
            sections[-1][1].append(ln)
        elif title is None and ln.startswith("# "):
            title = ln[2:].strip()
    return title, sections


def text_problems(slug, text):
    """Every Problem the export finds in comment-stripped paper.md text besides a gap: a missing '# <title>' line, or
    else the Pandoc block or raw syntax of _syntax_problems. `ara gate finalize` calls this too (decision D3), so the
    gate the user approves on refuses what the export refuses."""
    title, sections = _split(text)
    if not title:
        return [Problem("paper.md of %s has no '# <title>' line" % slug,
                        "the exported paper's title page prints the title from that line",
                        "put the title on the first line of paper.md as: # <title>")]
    return _syntax_problems(slug, title, sections)


def markdown(slug, for_docx):
    """The exported paper as Markdown: the clean text when for_docx is false, else the variant Pandoc converts to
    paper.docx. Problem for a missing or non-UTF-8 paper.md, a visible [MATERIAL GAP], a ':::' line or '{=' in the
    body, a missing title or an invalid title-page.json."""
    text = finalize.strip_comments(_read(slug))
    gaps = finalize.gap_problems(slug, text)
    if gaps:
        raise gaps[0]
    problems = text_problems(slug, text)
    if problems:
        raise problems[0]
    title, sections = _split(text)
    page = finalize.title_page(slug)
    manifest = runs.load(slug)
    statement = ((manifest.get("disclosure") or {}).get("statement") or "").strip()
    records = paper.reference_records(slug)
    h1 = "#" if for_docx else "##"  # D8: paper '##' is DOCX Heading 1
    out = []
    if for_docx:
        out += [_div("Title", _title_md(title))]
        out += [_div("Title Page", md_text(page[f])) for f in finalize.TITLE_FIELDS]
        out += [PAGE_BREAK, _div("Paper Title", _title_md(title))]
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


class Refused(Problem):
    """`ara export` refused: the first Problem's WHAT/WHY/FIX, and every Problem in .problems."""
    def __init__(self, problems):
        super().__init__(problems[0].what, problems[0].why, problems[0].fix)
        self.problems = problems


def preconditions(slug):
    """Every Problem that stops an export, in order: the finalize approval (current, decision F1), each run.STAGES
    gate (a failing one prefixed '<stage> gate: ', D9: the record never ships a FAIL), then `ara gate finalize`.
    A Problem already listed is not repeated."""
    out = []
    p = finalize.approval_problem(slug)
    if p:
        out.append(p)
    for stage in runs.STAGES:
        out += [Problem("%s gate: %s" % (stage, x.what), x.why, x.fix) for x in gates.run_gate(stage, slug)]
    out += finalize.gate_finalize(slug)
    seen, unique = set(), []
    for p in out:
        what = re.sub(r"^(\w+ gate: )+", "", p.what)
        if (what, p.why) not in seen:
            seen.add((what, p.why))
            unique.append(p)
    return unique


def _remove(path):
    try:
        os.remove(path)
    except FileNotFoundError:
        pass


def run(slug):
    """`ara export`: refuse (Refused, nothing written) unless preconditions() is empty; else remove export.json, write
    paper-final.md, paper.docx through Pandoc (or remove an earlier one when there is no usable Pandoc, decision
    F3/D6) and process-record.md, then export.json last (D5), unless paper.md or the finalize approval changed
    meanwhile (C6: re-checked after the manifest's last read, just before export.json). Returns the manifest written."""
    d = paths.run_dir(slug)
    paper_sha = runs.file_sha(paper.path(slug))  # before the checks, so the text checked is the text exported
    approval_sha = runs.file_sha(os.path.join(d, "approvals", "finalize.json"))
    problems = preconditions(slug)
    if problems:
        raise Refused(problems)
    tool = pandoc.available()
    exported_as = ("Word (DOCX) through Pandoc %s, with paper-final.md" % tool[1] if tool
                   else "Markdown only (Pandoc not installed): paper-final.md")
    clean = markdown(slug, False)
    for_docx = markdown(slug, True) if tool else None
    text = record.render(slug, exported_as)
    _remove(os.path.join(d, MANIFEST))  # a failed export never leaves a manifest
    write_atomic(os.path.join(d, "paper-final.md"), clean, "paper-final.md of %s" % slug)
    docx = os.path.join(d, "paper.docx")
    if tool:
        pandoc.to_docx(for_docx, refdoc.PATH, docx)
    else:
        _remove(docx)  # it would be stale
    write_atomic(os.path.join(d, "process-record.md"), text, "process-record.md of %s" % slug)
    manifest = {"ts": datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"), "approval_sha256": approval_sha,
                "paper_sha256": paper_sha, "format": "docx" if tool else "markdown",
                "pandoc": tool[1] if tool else None,
                "files": {n: runs.file_sha(os.path.join(d, n)) for n in OUTPUTS if tool or n != "paper.docx"}}
    if runs.file_sha(paper.path(slug)) != paper_sha:
        raise Problem("paper.md changed while ara export ran",
                      "the outputs must all come from the approved paper.md, so no export.json was written",
                      "leave paper.md alone while ara export runs, then run: python3 -m ara export %s" % slug)
    if runs.file_sha(os.path.join(d, "approvals", "finalize.json")) != approval_sha:  # C6
        raise Problem("approvals/finalize.json changed while ara export ran",
                      "the outputs must all come from one finalize approval, so no export.json was written",
                      "check python3 -m ara run status %s, then run: python3 -m ara export %s" % (slug, slug))
    write_atomic(os.path.join(d, MANIFEST), json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
                 "%s of %s" % (MANIFEST, slug))
    return manifest
