"""Stage gates: run_gate(name, slug) returns a list of Problems; an empty list means the gate passes."""
import csv
import hashlib
import json
import os
import re

from ara import apa, citecheck, evidence, library, outline, paths, run, screening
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


_H2 = re.compile(r"^##[ \t]+(.*)$", re.M)


def _section_text(text, name):
    """Raw text of '## name' (comments removed), or None."""
    parts = _H2.split(_COMMENT.sub("", text))
    for head, body in zip(parts[1::2], parts[2::2]):
        if head.strip() == name:
            return body
    return None


def _brief_heading_problems(clean):
    """Every '## ' heading of brief.md (comments removed) must be one of BRIEF_SECTIONS, written exactly, and appear
    once: the checks read one section per name, so any other heading would hide its text from the gate."""
    canon = {n.lower(): n for n in BRIEF_SECTIONS}
    problems, seen, twice = [], set(), []
    for head in (h.strip() for h in _H2.findall(clean)):
        key = head.lower()
        name = canon.get(key)
        if name is None:
            problems.append(Problem("brief.md has a '## %s' section, which is not a brief section" % head,
                                    "the gate checks only %s; text under any other '## ' heading is never checked"
                                    % ", ".join(BRIEF_SECTIONS),
                                    "move its text under one of those headings (claims go under '## Findings', each "
                                    "with a citation and a quote id), or make it a '### ' subheading inside one"))
            continue
        if head != name:
            problems.append(Problem("brief.md heading '## %s' is not written as '## %s'" % (head, name),
                                    "headings are matched exactly, so the gate would not check this section",
                                    "write it as '## %s'" % name))
        if key in seen and name not in twice:
            twice.append(name)
        seen.add(key)
    for name in twice:
        problems.append(Problem("brief.md has '## %s' more than once" % name,
                                "the gate checks one section of each name, so a second one would hide its text",
                                "merge them into one '## %s' section" % name))
    return problems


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


_LABEL = {"research-plan": "research plan", "research": "research stage"}


def _approval_problem(slug, d, name="research-plan"):
    """A Problem unless approvals/<name>.json is a human approval of stage `name` whose recorded input hashes
    (run.APPROVAL_INPUTS[name]) still match the files (R28), else None."""
    approval = os.path.join(d, "approvals", name + ".json")
    label = _LABEL[name]
    line = "bash scripts/stage.sh approve %s %s" % (slug, name)
    try:
        with open(approval, encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("not an object")
    except (OSError, ValueError):
        return Problem("the %s has no human approval for %s" % (label, slug), "%s is missing or unreadable" % approval,
                       "stop and ask the user to run: %s" % line)
    if data.get("approved_by") != "human" or data.get("stage") != name:
        return Problem("the %s approval of %s is not a human approval of this stage" % (name, slug),
                       "approved_by is %r and stage is %r; it must be \"human\" and \"%s\""
                       % (data.get("approved_by"), data.get("stage"), name),
                       "stop and ask the user to run: %s" % line)
    try:
        with open(os.path.join(d, "run.json"), "rb") as f:
            now = hashlib.sha256(f.read()).hexdigest()
    except OSError:
        return None  # the missing run is reported by the intake gate
    again = "the user must approve again; stop and ask them to run: bash scripts/stage.sh reapprove %s %s" % (slug, name)
    if data.get("run_sha256") != now:
        return Problem("run.json changed after the %s was approved for %s" % (label, slug),
                       "the approval records sha-256 %s but run.json is now %s" % (data.get("run_sha256"), now), again)
    stale = run.stale_inputs(slug, name, data)
    if stale is None:
        return Problem("the %s approval of %s has no input hashes" % (name, slug),
                       "it was given before approvals recorded the sha-256 of %s"
                       % " and ".join(run.APPROVAL_INPUTS[name]), again)
    if stale:
        return Problem("%s changed after the %s was approved for %s" % (", ".join(stale), label, slug),
                       "the approval records the sha-256 of each %sinput; the current files differ"
                       % ("" if name == "research-plan" else name + " "), again)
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
    problems += _brief_heading_problems(clean)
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
    no_text = {doi for doi, ev in evidence._matrix_evidence(slug).items() if ev == "none"}
    for name in ("Findings", "Gaps"):
        body = _section_text(text, name) or ""
        for doi in sorted({keymap[c] for c in citecheck.body_citations(body, {k[0] for k in keymap}) if c in keymap}
                          & no_text):
            problems.append(Problem("brief.md '## %s' cites %s, whose matrix row has evidence_from none" % (name, doi),
                                    "no text of that paper was read (it was included on its title), so it cannot "
                                    "support a finding or a gap",
                                    "cite it only in Method, or add its abstract or full text (put its PDF in "
                                    "runs/%s/sources/ and run python3 -m ara corpus scan %s) and update its matrix row"
                                    % (slug, slug)))
    expected = [apa.reference(r, sfx.get(r["doi"], "")) for r in sorted(recs, key=apa.sort_key)]
    _, refs = citecheck.split_references(text)
    if refs is not None and [re.sub(r"\s+", " ", e) for e in refs] != expected:
        problems.append(Problem("brief.md References differ from the included papers",
                                "References must be exactly the output of ara refs, same papers in the same order",
                                "replace the section with the output of: python3 -m ara refs %s" % slug))
    add(citecheck.verify_file(brief, idx, matrix, suffix_dois=included))
    return problems


PLAN_FIRST, PLAN_LAST = "introduction", ("conclusion", "conclusions")
PLAN_MIN_SECTIONS = 3
PLAN_BUDGET_PCT = 10
_POSITIVE_INT = re.compile(r"^[1-9]\d*$")


def _quote_dois(slug):
    """quotes.csv id -> normalised DOI ({} when the file is missing)."""
    path = os.path.join(paths.run_dir(slug), "quotes.csv")
    if not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8", newline="") as f:
        return {(r.get("id") or "").strip(): library.norm_doi(r.get("doi") or "") for r in csv.DictReader(f)}


def _outline_path(slug):
    return os.path.join(paths.run_dir(slug), "outline.md")


def _read_outline(slug):
    """The parsed outline.md; raises UnicodeDecodeError when it is not UTF-8 (a BOM is allowed)."""
    with open(_outline_path(slug), encoding="utf-8-sig") as f:
        return outline.parse(f.read())


def _plan_name(s):
    return s.name.strip().lower()


def _outline_problems(slug, o):
    """Rules 1-7 of the outline format (docs/DATABASE.md, outline.md) on a parsed outline."""
    problems = []
    for n, line in o.bad_headings:
        hashes = "##" if line.startswith("##") else "#"
        problems.append(Problem("outline.md line %d %r has no space after %s" % (n, line, hashes),
                                "a title is '# <title>' and a section heading '## <heading>'",
                                "add a space after %s on line %d: %s %s" % (hashes, n, hashes, line[len(hashes):].lstrip())))
    if o.unclosed_comment:
        problems.append(Problem("outline.md has an unclosed '<!--' comment",
                                "everything after an unclosed '<!--' is hidden, so its sections would not be checked",
                                "close the comment with '-->' or remove the '<!--'"))
    for n in o.fences:
        if n == o.unclosed_fence:
            problems.append(Problem("outline.md has an unclosed code fence opened at line %d" % n,
                                    "everything after an unclosed fence is hidden, so its sections would not be checked",
                                    "an outline has no code; remove the ``` or ~~~ marker on line %d" % n))
        else:
            problems.append(Problem("outline.md has a code fence at line %d" % n,
                                    "the gate does not read text inside a fence, so a claim there would not be checked",
                                    "an outline has no code; remove the fence (line %d and its closing marker)" % n))
    for n, line, name in o.stray:
        text = line.strip()
        m = re.match(r"^(?:\d+[.)]|[-*+])\s*(.*)$", text)
        if m and m.group(1):
            fix = 'make it a claim line starting with "- " (a dash and a space): - %s' % m.group(1)
        else:
            fix = ("make it a claim line '- <claim> [Qn]' (or with [MATERIAL GAP: ...]), fold it into the Purpose: "
                   "line, or delete it; notes go in <!-- comments -->")
        problems.append(Problem("outline.md line %d %r in section '%s' is not a heading, field, claim or rule"
                                % (n, text, name),
                                "the gate reads only 'Purpose:', 'Words:', claim lines starting with '- ', '* ' or "
                                "'+ ', headings and rules, so text on any other line is never checked",
                                fix))
    tpl = "see templates/outline.md (python3 -m ara template outline <slug> writes it into a new run)"
    if len(o.titles) != 1:
        problems.append(Problem("outline.md has %d '# ' titles, need exactly 1" % len(o.titles),
                                "the outline starts with one '# <working title>' line",
                                "keep a single '# ' line with the working title; %s" % tpl))
    names = [_plan_name(s) for s in o.sections]
    if len(names) < PLAN_MIN_SECTIONS:
        problems.append(Problem("outline.md has %d '## ' sections, need at least %d" % (len(names), PLAN_MIN_SECTIONS),
                                "an outline needs an Introduction, at least one body section and a Conclusion",
                                "add '## ' sections; %s" % tpl))
    if names and names[0] != PLAN_FIRST:
        problems.append(Problem("outline.md's first section is %r, not Introduction" % o.sections[0].name,
                                "the paper opens with an Introduction (compared without case)",
                                "make '## Introduction' the first section"))
    if names and names[-1] not in PLAN_LAST:
        problems.append(Problem("outline.md's last section is %r, not Conclusion" % o.sections[-1].name,
                                "the paper closes with a Conclusion (compared without case; Conclusions also counts)",
                                "make '## Conclusion' the last section"))
    for i, s in enumerate(o.sections):
        if i and names[i] == PLAN_FIRST:
            problems.append(Problem("outline.md section %d '%s' is a second Introduction" % (i + 1, s.name),
                                    "only the first section is the Introduction",
                                    "rename section %d or merge it into the Introduction" % (i + 1)))
        if i != len(names) - 1 and names[i] in PLAN_LAST:
            problems.append(Problem("outline.md section %d '%s' is a second Conclusion" % (i + 1, s.name),
                                    "only the last section is the Conclusion",
                                    "rename section %d or merge it into the Conclusion" % (i + 1)))
        if _plan_name(s) == "references":
            problems.append(Problem("outline.md has a '## %s' section" % s.name,
                                    "references are generated from the included papers, never planned or written",
                                    "remove the section; python3 -m ara refs %s builds the list" % slug))
    qdoi = _quote_dois(slug)
    included = set(screening.included_dois(slug))
    total, budget_ok = 0, True
    last = len(o.sections) - 1
    for i, s in enumerate(o.sections):
        where = "outline.md section %d '%s'" % (i + 1, s.name)
        if len(s.purposes) != 1 or not s.purposes[0]:
            problems.append(Problem("%s has %d 'Purpose:' lines%s, need exactly 1 with text"
                                    % (where, len(s.purposes), " (empty)" if len(s.purposes) == 1 else ""),
                                    "every section states its purpose in one sentence",
                                    "write one line 'Purpose: <one sentence>' under '## %s'" % s.name))
        if len(s.words) != 1 or not _POSITIVE_INT.match(s.words[0]):
            budget_ok = False
            got = "'Words: %s'" % s.words[0] if len(s.words) == 1 else "%d 'Words:' lines" % len(s.words)
            problems.append(Problem("%s has %s, need exactly one 'Words:' line holding a positive integer" % (where, got),
                                    "the section budgets add up to the paper's length (run.json target_words)",
                                    "write one line 'Words: <integer>' under '## %s', for example Words: 600" % s.name))
        else:
            total += int(s.words[0])
        if not s.claims:
            problems.append(Problem("%s has no claim line" % where,
                                    "every section lists the claims it will make, one per '- ', '* ' or '+ ' line",
                                    "add a line '- <claim> [Qn]' (or '[MATERIAL GAP: <what is missing>]') under '## %s'"
                                    % s.name))
        elif i not in (0, last) and not any(c.qids for c in s.claims):
            problems.append(Problem("%s has no claim carrying a quote id [Qn]" % where,
                                    "every body section must rest on at least one verbatim quote from quotes.csv",
                                    "add a quote id from quotes.csv to a claim of '## %s', or merge or drop the section"
                                    % s.name))
        for c in s.claims:
            if not c.has_text:
                problems.append(Problem("%s claim '%s' has no claim text" % (where, c.text),
                                        "a claim says in words what the section will argue; tags alone claim nothing",
                                        "write the claim before its tags, for example '- Flexible schedules raise "
                                        "satisfaction [Q1]'"))
            for tag in c.bad_tags:
                if tag.startswith("[Q"):
                    fix = "write each quote id in its own brackets: %s" % " ".join(
                        "[%s]" % q for q in re.findall(r"Q\d+", tag))
                else:
                    fix = "write it exactly as [MATERIAL GAP: %s]" % tag[1:-1].split(":", 1)[-1].strip() \
                        if ":" in tag else "write it exactly as [MATERIAL GAP: <what evidence is missing>]"
                problems.append(Problem("%s claim '%s' has the tag %s, which the gate cannot read" % (where, c.text, tag),
                                        "quote ids are written [Q1] [Q2] and gap tags [MATERIAL GAP: ...], in capitals",
                                        fix))
            if not c.qids and not c.gaps and not c.bad_tags:
                problems.append(Problem("%s claim '%s' has neither a quote id nor a MATERIAL GAP tag" % (where, c.text),
                                        "every claim shows its evidence, or says which evidence is missing",
                                        "add a quote id like [Q3] from quotes.csv, or "
                                        "[MATERIAL GAP: <what evidence is missing>]"))
            if any(not outline.has_letter(g) for g in c.gaps):
                problems.append(Problem("%s claim '%s' has a MATERIAL GAP tag without text" % (where, c.text),
                                        "a gap tag needs text after the colon, with at least one letter, saying "
                                        "which evidence is missing",
                                        "write it as [MATERIAL GAP: <what evidence is missing>]"))
            for q in c.qids:
                if q not in qdoi:
                    problems.append(Problem("outline.md cites %s (section '%s'), which is not in quotes.csv" % (q, s.name),
                                            "quote ids must match an id in quotes.csv exactly",
                                            "add %s to quotes.csv or cite an existing id" % q))
                elif qdoi[q] not in included:
                    problems.append(Problem("outline.md cites %s (section '%s'), whose paper %s is not included in "
                                            "screening.csv" % (q, s.name, qdoi[q]),
                                            "only papers that passed screening may support a claim",
                                            "use a quote from an included paper, or mark the claim [MATERIAL GAP: ...]"))
    try:
        target = run.load(slug)["target_words"]
    except Problem:
        target = None  # the research gate reports the broken run.json
    if budget_ok and target and o.sections and abs(total - target) * 100 > target * PLAN_BUDGET_PCT:
        lo, hi = target - target * PLAN_BUDGET_PCT // 100, target + target * PLAN_BUDGET_PCT // 100
        problems.append(Problem("outline.md plans %d words in total, but run.json target_words is %d" % (total, target),
                                "the section budgets must add up to within %d%% of the target (%d to %d words)"
                                % (PLAN_BUDGET_PCT, lo, hi),
                                "change the Words: lines so their total is between %d and %d" % (lo, hi)))
    return problems


def gate_plan(slug):
    """outline.md rules 1-7, the research gate in the same mode (8) and a current human research approval (9)."""
    problems = []
    path = _outline_path(slug)
    if not os.path.isfile(path):
        problems.append(Problem("outline.md is missing for run %s" % slug, "%s does not exist" % path,
                                "run: python3 -m ara template outline %s, then fill it in %s" % (slug, path)))
    else:
        try:
            problems += _outline_problems(slug, _read_outline(slug))
        except UnicodeDecodeError as e:
            problems.append(Problem("outline.md is not UTF-8 text", "%s: %s" % (path, e),
                                    "save %s as UTF-8 (plain text, no other encoding)" % path))
    problems += [Problem("research gate: " + p.what, p.why, p.fix) for p in gate_research(slug)]
    p = _approval_problem(slug, paths.run_dir(slug), "research")
    if p:
        problems.append(p)
    return problems


def plan_warnings(slug):
    """WARNING lines for ara gate plan (never Problems): matrix.csv DOIs that no quote id in outline.md comes from."""
    path = os.path.join(paths.run_dir(slug), "matrix.csv")
    if not os.path.isfile(_outline_path(slug)) or not os.path.isfile(path):
        return []
    qdoi = _quote_dois(slug)
    try:
        used = {qdoi[q] for q in _read_outline(slug).quote_ids() if q in qdoi}
    except UnicodeDecodeError:
        return []  # the gate reports it
    with open(path, encoding="utf-8", newline="") as f:
        ev = {library.norm_doi(r.get("doi") or ""): (r.get("evidence_from") or "").strip() for r in csv.DictReader(f)}
    out = []
    for doi in sorted(set(ev) - {""} - used):
        if ev[doi] == "none":
            out.append("WARNING %s in matrix.csv is never used in outline.md: it has evidence_from none (no text read), "
                       "so it cannot be quoted; to use it, scan its PDF with python3 -m ara corpus scan %s" % (doi, slug))
        else:
            out.append("WARNING %s in matrix.csv is never used in outline.md (no [Qn] quotes it): use it or drop it on "
                       "purpose" % doi)
    return out


_BUILT = {"intake": gate_intake, "research-plan": gate_research_plan, "research": gate_research, "plan": gate_plan}


def run_gate(stage, slug):
    """Problems for gate `stage` on run `slug`. Unbuilt gates fail closed. Unknown names raise ValueError."""
    if stage not in gate_names():
        raise ValueError(stage)
    if stage in _BUILT:
        return _BUILT[stage](slug)
    return [Problem("gate %s is not implemented yet" % stage,
                    "this gate is built in a later step, so it cannot pass",
                    "do not mark stage-%s passing until its gate exists" % stage)]
