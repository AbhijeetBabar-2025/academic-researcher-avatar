"""Stage gates: run_gate(name, slug) returns a list of Problems; an empty list means the gate passes."""
import csv
import json
import os
import re

from ara import citecheck, evidence, library, paths, run, screening
from ara.util import Problem

BRIEF_HEADINGS = ["Question", "Sub-questions", "Inclusion criteria", "Exclusion criteria",
                  "Search phrases", "Years"]
BRIEF_SECTIONS = ["Question", "Method", "Findings", "Gaps", "References"]
_QID = re.compile(r"\[(Q\d+)\]")
MIN_PHRASES = 3
_COMMENT = re.compile(r"<!--.*?-->", re.S)
_YEARS = re.compile(r"\b(\d{4})\s*-\s*(\d{4})\b")


def gate_names():
    return ["intake", "research-plan"] + [s for s in run.STAGES if s != "intake"]


def _sections(text):
    """Map each '## ' heading to its body lines, HTML comments removed and blank lines dropped."""
    out, current = {}, None
    for line in _COMMENT.sub("", text).splitlines():
        if line.startswith("## "):
            current = line[3:].strip()
            out.setdefault(current, [])
        elif current is not None and line.strip():
            out[current].append(line.strip())
    return out


def gate_intake(slug):
    try:
        run.load(slug)
    except Problem as p:
        return [p]
    return []


def gate_research_plan(slug):
    try:
        manifest = run.load(slug)
    except Problem as p:
        return [p]
    path = os.path.join(paths.run_dir(slug), "rq-brief.md")
    if not os.path.isfile(path):
        return [Problem("rq-brief.md is missing for run %s" % slug, "%s does not exist" % path,
                        "copy templates/rq-brief.md to %s and fill every section" % path)]
    with open(path, encoding="utf-8") as f:
        sections = _sections(f.read())
    fill = "fill it in %s" % path
    problems = []
    for name in BRIEF_HEADINGS:
        if name not in sections:
            problems.append(Problem("rq-brief.md has no '## %s' section" % name,
                                    "the brief needs all six headings: %s" % ", ".join(BRIEF_HEADINGS),
                                    "add a line '## %s' and its content, see templates/rq-brief.md" % name))
        elif not sections[name]:
            problems.append(Problem("rq-brief.md '## %s' section is empty" % name,
                                    "a section with only template hints or blank lines counts as empty", fill))
    phrases = sections.get("Search phrases")
    if phrases:
        distinct = {l[2:].strip().lower() for l in phrases if l.startswith("- ") and l[2:].strip()}
        if len(distinct) < MIN_PHRASES:
            problems.append(Problem("rq-brief.md '## Search phrases' has %d distinct phrase(s), need %d"
                                    % (len(distinct), MIN_PHRASES),
                                    "phrases are bullet lines starting with '- ', counted without case",
                                    "add bullet lines until there are at least %d different phrases" % MIN_PHRASES))
    years = sections.get("Years")
    if years:
        want = "%d-%d" % (manifest["year_from"], manifest["year_to"])
        found = ["%s-%s" % m for m in _YEARS.findall(" ".join(years))]
        if want not in found:
            problems.append(Problem("rq-brief.md '## Years' does not match run.json",
                                    "run.json has %s but the brief has %s" % (want, ", ".join(found) or "no YYYY-YYYY range"),
                                    "write %s under '## Years'" % want))
    return problems


def _paragraphs(text):
    """Blank-line separated blocks of the lines in a '## ' section's raw text, comments removed."""
    return [b.strip() for b in re.split(r"\n\s*\n", text) if b.strip()]


def _section_text(text, name):
    """Raw text of '## name' (comments removed), or None."""
    parts = re.split(r"^## (.*)$", _COMMENT.sub("", text), flags=re.M)
    for head, body in zip(parts[1::2], parts[2::2]):
        if head.strip() == name:
            return body
    return None


def gate_research(slug):
    problems = gate_intake(slug)
    if problems:
        return problems
    d = paths.run_dir(slug)
    approval = os.path.join(d, "approvals", "research-plan.json")
    try:
        with open(approval, encoding="utf-8") as f:
            ok = json.load(f).get("approved_by") == "human"
    except (OSError, ValueError, AttributeError):
        ok = False
    if not ok:
        problems.append(Problem("the research plan has no human approval for %s" % slug,
                                "%s is missing or its approved_by is not \"human\"" % approval,
                                "stop and ask the user to run: bash scripts/stage.sh approve %s research-plan" % slug))
    problems += gate_research_plan(slug)
    prisma = None
    try:
        counts = screening.counts(slug)
        path = os.path.join(d, "prisma.json")
        fix = "run: python3 -m ara prisma %s" % slug
        if not os.path.isfile(path):
            problems.append(Problem("prisma.json is missing for %s" % slug,
                                    "the PRISMA counts must be written from screening.csv", fix))
        else:
            with open(path, encoding="utf-8") as f:
                stored = json.load(f)
            if stored != counts:
                problems.append(Problem("prisma.json of %s does not match screening.csv" % slug,
                                        "screening.csv changed after prisma.json was written (stale counts)", fix))
        prisma = counts
    except Problem as p:
        problems.append(p)
    except ValueError:
        problems.append(Problem("prisma.json of %s is not valid JSON" % slug, "it must be generated, never hand-written",
                                "run: python3 -m ara prisma %s" % slug))
    lib = library.load()
    included = set(screening.included_dois(slug))
    matrix = os.path.join(d, "matrix.csv")
    seen = set()

    def add(ps):
        for p in ps:
            if p.what not in seen:
                seen.add(p.what)
                problems.append(p)

    add(citecheck.verify_matrix(matrix, library.by_doi(lib), included))
    add(evidence.check_quotes(slug))
    brief = os.path.join(d, "brief.md")
    if not os.path.isfile(brief):
        problems.append(Problem("brief.md is missing for run %s" % slug, "%s does not exist" % brief,
                                "copy templates/brief.md to %s and fill every section; build References with: "
                                "python3 -m ara refs %s" % (brief, slug)))
        return problems
    with open(brief, encoding="utf-8") as f:
        text = f.read()
    for name in BRIEF_SECTIONS:
        body = _section_text(text, name)
        if body is None:
            problems.append(Problem("brief.md has no '## %s' section" % name,
                                    "the brief needs the headings: %s" % ", ".join(BRIEF_SECTIONS),
                                    "add '## %s' as in templates/brief.md" % name))
        elif not body.strip():
            problems.append(Problem("brief.md '## %s' section is empty" % name,
                                    "template hints alone count as empty", "fill it in %s" % brief))
    method = _section_text(text, "Method")
    if method and prisma:
        nums = set(re.findall(r"\b\d+\b", method))
        missing = [k for k in ("screened", "included") if str(prisma[k]) not in nums]
        if missing:
            problems.append(Problem("brief.md '## Method' does not state the PRISMA %s count" % " and ".join(missing),
                                    "Method must summarise screening with the numbers from prisma.json (screened %d, included %d)"
                                    % (prisma["screened"], prisma["included"]),
                                    "write those numbers into Method"))
    findings = _section_text(text, "Findings")
    if findings and findings.strip():
        qids = set()
        qpath = os.path.join(d, "quotes.csv")
        if os.path.isfile(qpath):
            with open(qpath, encoding="utf-8", newline="") as f:
                qids = {(r.get("id") or "").strip() for r in csv.DictReader(f)}
        for i, para in enumerate(_paragraphs(findings), start=1):
            cited = _QID.findall(para)
            if not cited:
                problems.append(Problem("brief.md Findings paragraph %d cites no quote id" % i,
                                        "every finding must trace to a verbatim quote in quotes.csv",
                                        "add a quote id like [Q1] to paragraph %d, or add the quote to quotes.csv" % i))
            for q in cited:
                if q not in qids:
                    problems.append(Problem("brief.md Findings paragraph %d cites %s, which is not in quotes.csv" % (i, q),
                                            "quote ids must exist in quotes.csv",
                                            "add %s to quotes.csv or cite an existing id" % q))
    add(citecheck.verify_file(brief, lib, matrix))
    return problems


_BUILT = {"intake": gate_intake, "research-plan": gate_research_plan, "research": gate_research}


def run_gate(stage, slug):
    """Problems for gate `stage` on run `slug`. Unbuilt gates fail closed. Unknown names raise ValueError."""
    if stage not in gate_names():
        raise ValueError(stage)
    if stage in _BUILT:
        return _BUILT[stage](slug)
    return [Problem("gate %s is not implemented yet" % stage,
                    "this gate is built in a later step, so it cannot pass",
                    "do not mark stage-%s passing until its gate exists" % stage)]
