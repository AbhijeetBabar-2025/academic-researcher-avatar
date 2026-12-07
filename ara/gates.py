"""Stage gates: run_gate(name, slug) returns a list of Problems; an empty list means the gate passes."""
import csv
import hashlib
import json
import os
import re

from ara import apa, citecheck, evidence, library, paths, run, screening
from ara.adapters import http
from ara.util import Problem, strict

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
                        "run: python3 -m ara template rq-brief %s, then fill every section in %s" % (slug, path))]
    with open(path, encoding="utf-8") as f:
        sections = _sections(f.read())
    fill = "fill it in %s" % path
    problems = []
    for name in BRIEF_HEADINGS:
        if name not in sections:
            problems.append(Problem("rq-brief.md has no '## %s' section" % name,
                                    "the brief needs all six headings: %s" % ", ".join(BRIEF_HEADINGS),
                                    "add a line '## %s' and its content, see templates/rq-brief.md (python3 -m ara template rq-brief <slug> writes it into a new run)" % name))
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


_LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")


def _units(findings):
    """Claims in Findings: each blank-line paragraph, and each list item inside a paragraph."""
    out = []
    for block in _paragraphs(findings):
        items, lead = [], []
        for line in block.splitlines():
            if _LIST_ITEM.match(line):
                items.append(line.strip())
            elif items:
                items[-1] += " " + line.strip()
            else:
                lead.append(line.strip())
        if items:
            out += items
            if lead and not " ".join(lead).rstrip().endswith(":"):
                out.append(" ".join(lead))
        else:
            out.append(" ".join(lead))
    return out


def reject_fixtures():
    """Fixture data is refused in strict mode (the human's approval) and whenever ARA_FIXTURES is not set (R28)."""
    return strict() or not http.fixture_mode()


def _approval_problem(slug, d):
    """A Problem unless approvals/research-plan.json is a human approval of this exact run.json and rq-brief.md
    (the input hashes it records, R28), else None."""
    approval = os.path.join(d, "approvals", "research-plan.json")
    line = "bash scripts/stage.sh approve %s research-plan" % slug
    try:
        with open(approval, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("not an object")
    except (OSError, ValueError):
        return Problem("the research plan has no human approval for %s" % slug, "%s is missing or unreadable" % approval,
                       "stop and ask the user to run: %s" % line)
    if data.get("approved_by") != "human" or data.get("stage") != "research-plan":
        return Problem("the research-plan approval of %s is not a human approval of this stage" % slug,
                       "approved_by is %r and stage is %r; it must be \"human\" and \"research-plan\""
                       % (data.get("approved_by"), data.get("stage")),
                       "stop and ask the user to run: %s" % line)
    try:
        with open(os.path.join(d, "run.json"), "rb") as f:
            now = hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return None  # the missing run is reported by the intake gate
    again = "the user must approve again; stop and ask them to run: bash scripts/stage.sh reapprove %s research-plan" % slug
    if data.get("run_sha256") != now:
        return Problem("run.json changed after the research plan was approved for %s" % slug,
                       "the approval records sha-256 %s but run.json is now %s" % (data.get("run_sha256"), now), again)
    stale = run.stale_inputs(slug, "research-plan", data)
    if stale is None:
        return Problem("the research-plan approval of %s has no input hashes" % slug,
                       "it was given before approvals recorded the sha-256 of %s"
                       % " and ".join(run.APPROVAL_INPUTS["research-plan"]), again)
    if stale:
        return Problem("%s changed after the research plan was approved for %s" % (", ".join(stale), slug),
                       "the approval records the sha-256 of each input; the current files differ", again)
    return None


def gate_research(slug):
    problems = list(gate_intake(slug))
    d = paths.run_dir(slug)
    p = _approval_problem(slug, d)
    if p:
        problems.append(p)
    problems += [x for x in gate_research_plan(slug) if x.what not in {y.what for y in problems}]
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
    idx = library.by_doi(lib)
    included = screening.included_dois(slug)
    if reject_fixtures():
        for doi in included:
            if idx.get(doi, {}).get("source") == "fixture":
                problems.append(Problem("%s in the library came from a test fixture, not from Crossref" % doi,
                                        "ARA_FIXTURES answers from a local file, so this record was never verified",
                                        "run: python3 -m ara add %s  (without ARA_FIXTURES); a DOI Crossref does not "
                                        "know cannot be used" % doi))
    matrix = os.path.join(d, "matrix.csv")
    seen = {x.what for x in problems}

    def add(ps):
        for x in ps:
            if x.what not in seen:
                seen.add(x.what)
                problems.append(x)

    add(citecheck.verify_matrix(matrix, idx, set(included)))
    add(evidence.check_quotes(slug))
    brief = os.path.join(d, "brief.md")
    if not os.path.isfile(brief):
        problems.append(Problem("brief.md is missing for run %s" % slug, "%s does not exist" % brief,
                                "run: python3 -m ara template brief %s, then fill every section in %s; build "
                                "References with: python3 -m ara refs %s" % (slug, brief, slug)))
        return problems
    with open(brief, encoding="utf-8") as f:
        text = f.read()
    clean = _COMMENT.sub("", text)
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
    qdoi = {}
    qpath = os.path.join(d, "quotes.csv")
    if os.path.isfile(qpath):
        with open(qpath, encoding="utf-8", newline="") as f:
            qdoi = {(r.get("id") or "").strip(): library.norm_doi(r.get("doi") or "") for r in csv.DictReader(f)}
    for q in sorted(set(_QID.findall(clean)) - set(qdoi)):
        problems.append(Problem("brief.md cites %s, which is not in quotes.csv" % q, "quote ids must exist in quotes.csv",
                                "add %s to quotes.csv or cite an existing id" % q))
    recs = [idx[x] for x in included if x in idx]
    sfx = apa.suffixes(recs)
    keymap = {(apa.author_key(r)[0], apa.year_of(r) + sfx.get(r["doi"], "")): r["doi"] for r in recs}
    findings = _section_text(text, "Findings")
    if findings and findings.strip():
        for i, para in enumerate(_units(findings), start=1):
            cites = citecheck.body_citations(para, {k[0] for k in keymap})
            qids = _QID.findall(para)
            if not cites:
                problems.append(Problem("brief.md Findings paragraph %d has no in-text citation" % i,
                                        "every claim must name its source, for example (Smith, 2020)",
                                        "add the citation printed by: python3 -m ara cite --run %s <doi>" % slug))
            if not qids:
                problems.append(Problem("brief.md Findings paragraph %d cites no quote id" % i,
                                        "every finding must trace to a verbatim quote in quotes.csv",
                                        "add a quote id like [Q1] to paragraph %d, or add the quote to quotes.csv" % i))
            dois = {keymap[c] for c in cites if c in keymap}
            for q in qids:
                if q in qdoi and qdoi[q] not in dois:
                    problems.append(Problem("brief.md Findings paragraph %d cites %s, but %s is not cited in that paragraph"
                                            % (i, q, qdoi[q]),
                                            "a quote may only support a claim that cites the paper it came from",
                                            "cite that paper in paragraph %d (python3 -m ara cite --run %s %s) or use another quote"
                                            % (i, slug, qdoi[q])))
    expected = [apa.reference(r, sfx.get(r["doi"], "")) for r in sorted(recs, key=apa.sort_key)]
    _, refs = citecheck.split_references(text)
    if refs is not None and [re.sub(r"\s+", " ", e) for e in refs] != expected:
        problems.append(Problem("brief.md References differ from the included papers",
                                "References must be exactly the output of ara refs, same papers in the same order",
                                "replace the section with the output of: python3 -m ara refs %s" % slug))
    add(citecheck.verify_file(brief, idx, matrix, suffix_dois=included))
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
