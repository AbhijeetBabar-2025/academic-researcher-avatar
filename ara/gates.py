"""Stage gates: run_gate(name, slug) returns a list of Problems; an empty list means the gate passes."""
import csv
import hashlib
import json
import os
import re

from ara import apa, citecheck, evidence, ledger, library, outline, paper, paths, provenance, run, screening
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


_LABEL = {"research-plan": "research plan", "research": "research stage", "plan": "plan stage",
          "finalize": "finalize stage"}


def _approval_problem(slug, d, name="research-plan"):
    """A Problem unless approvals/<name>.json is a human approval of stage `name` whose recorded input hashes
    (run.APPROVAL_INPUTS[name]) still match the files (R28) and that the approval ledger records (L4), else None."""
    approval = os.path.join(d, "approvals", name + ".json")
    label = _LABEL[name]
    line = "bash scripts/stage.sh approve %s %s" % (slug, name)
    try:
        with open(approval, "rb") as f:  # one read: parsed and hashed for the ledger from the same bytes
            raw = f.read()
        data = json.loads(raw.decode("utf-8"))
        sha = hashlib.sha256(raw).hexdigest()
        if not isinstance(data, dict):
            raise ValueError("not an object")
    except (OSError, ValueError, RecursionError):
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
    except OSError:  # the intake gate names the missing run; a caller without it (finalize) still fails closed
        return ledger.problem(slug, name, sha) or Problem(
            "the %s approval of %s cannot be checked" % (name, slug),
            "run.json is missing or unreadable, so its sha-256 cannot be compared with the one the approval records",
            "restore run.json of %s, then run the gate again" % slug)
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
    return ledger.problem(slug, name, sha)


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
    keymap = apa.cite_keys(recs)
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
    path = outline.path(slug)
    if not os.path.isfile(path):
        problems.append(Problem("outline.md is missing for run %s" % slug, "%s does not exist" % path,
                                "run: python3 -m ara template outline %s, then fill it in %s" % (slug, path)))
    else:
        try:
            problems += _outline_problems(slug, outline.read(slug))
        except Problem as p:
            problems.append(p)
    problems += [Problem("research gate: " + p.what, p.why, p.fix) for p in gate_research(slug)]
    p = _approval_problem(slug, paths.run_dir(slug), "research")
    if p:
        problems.append(p)
    return problems


def plan_warnings(slug):
    """WARNING lines for ara gate plan (never Problems): matrix.csv DOIs that no quote id in outline.md comes from."""
    path = os.path.join(paths.run_dir(slug), "matrix.csv")
    if not os.path.isfile(outline.path(slug)) or not os.path.isfile(path):
        return []
    qdoi = _quote_dois(slug)
    try:
        used = {qdoi[q] for q in outline.read(slug).quote_ids() if q in qdoi}
    except Problem:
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


DRAFT_WORDS_PCT = 10     # rule 8: the body total against run.json target_words
DRAFT_SECTION_PCT = 25   # draft_warnings: a section against its outline Words:


def _ws(text):
    return re.sub(r"\s+", " ", text).strip()


def _draft_sections(doc, want):
    """Rule 3: the '## ' sections of paper.md are `want` (names compared trimmed and without case), in that order."""
    keys = [paper.norm(n) for n in want]
    got = [paper.norm(s.name) for s in doc.sections]
    order = ", ".join(want)
    problems, seen = [], set()
    for s, k in zip(doc.sections, got):
        if k not in keys:
            problems.append(Problem("paper.md has a '## %s' section, which is not an outline section" % s.name,
                                    "the sections are the outline's, then AI Use Disclosure and References: %s" % order,
                                    "make it a '### ' subheading inside a section, or remove it; a new section needs "
                                    "a new outline and a new plan approval"))
        elif k in seen:
            problems.append(Problem("paper.md has '## %s' more than once" % s.name,
                                    "each section appears once: %s" % order, "merge the two '## %s' sections" % s.name))
        seen.add(k)
    for i, (name, k) in enumerate(zip(want, keys)):
        if k not in got:
            place = "after '## %s'" % want[i - 1] if i else "before '## %s'" % want[1]
            problems.append(Problem("paper.md is missing the '## %s' section" % name,
                                    "the sections must be, in this order: %s" % order,
                                    "add '## %s' %s" % (name, place)))
    present = []
    for k in got:
        if k in keys and k not in present:
            present.append(k)
    if present != [k for k in keys if k in present]:
        problems.append(Problem("paper.md sections are out of order",
                                "they are %s but must be %s" % (", ".join(s.name for s in doc.sections), order),
                                "move the sections into this order: %s" % order))
    return problems


def _draft_evidence(slug, doc, o):
    """Rules 4-7: quote links resolve and match the paragraph's citations, middle-section paragraphs carry evidence
    (a current method paragraph is exempt), gap tags are kept and well formed."""
    from ara import method  # method imports this module
    problems = []
    qdoi = _quote_dois(slug)
    included = screening.included_dois(slug)
    idx = library.by_doi(library.load())
    keys = apa.cite_keys([idx[x] for x in included if x in idx])
    fams = {k[0] for k in keys}
    planned = {paper.norm(s.name): s for s in o.sections} if o else {}
    ends = {paper.norm(o.sections[0].name), paper.norm(o.sections[-1].name)} if o and o.sections else set()
    cite = "python3 -m ara cite --run %s <doi>" % slug
    for s in doc.sections:
        k = paper.norm(s.name)
        for tag in s.bad_gaps:
            problems.append(Problem("paper.md '%s' has the gap tag %s, which the gate cannot read" % (s.name, tag),
                                    "a gap tag is written [MATERIAL GAP: <what evidence is missing>], in capitals, "
                                    "with text", "write it as in the outline: [MATERIAL GAP: <what is missing>]"))
        if k in paper.NOT_BODY:
            continue
        for i, para in enumerate(s.paragraphs, start=1):
            at = "paper.md '%s' paragraph %d" % (s.name, i)
            cites = citecheck.body_citations(para.text, fams)
            dois = {keys[c] for c in cites if c in keys}
            matched = False
            for q in para.links:
                if q not in qdoi:
                    problems.append(Problem("%s links %s, which is not in quotes.csv" % (at, q),
                                            "a quote link names a quote id of quotes.csv exactly",
                                            "link an existing quote id; new quotes would change quotes.csv, an input "
                                            "of the research approval"))
                elif qdoi[q] not in included:
                    problems.append(Problem("%s links %s, whose paper %s is not included in screening.csv"
                                            % (at, q, qdoi[q]),
                                            "only papers that passed screening may support the text",
                                            "link a quote from an included paper"))
                elif qdoi[q] not in dois:
                    problems.append(Problem("%s links %s, but its paper %s is not cited in that paragraph"
                                            % (at, q, qdoi[q]),
                                            "a quote may only support a paragraph that cites the paper it came from",
                                            "cite the paper in the paragraph (%s) or link a quote from a paper it "
                                            "cites" % cite.replace("<doi>", qdoi[q])))
                else:
                    matched = True
            if cites and not matched:
                problems.append(Problem("%s has an in-text citation but no quote link from a paper it cites" % at,
                                        "every cited paragraph shows a verbatim quote that supports it",
                                        "add <!-- q:Qn --> after the paragraph, with a quote id of quotes.csv from a "
                                        "paper the paragraph cites"))
            if k in planned and k not in ends and not cites and not para.gaps and not para.bad_gaps \
                    and not method.is_current(slug, para):
                problems.append(Problem("%s has neither an in-text citation nor a [MATERIAL GAP: ...] tag" % at,
                                        "in the body sections every paragraph rests on a cited source or says which "
                                        "evidence is missing; only the Introduction and Conclusion may frame",
                                        "cite a paper and link its quote (%s), or tag the missing evidence "
                                        "[MATERIAL GAP: <what is missing>], or fold it into another paragraph" % cite))
        if k in planned:
            allowed = {}
            for c in planned[k].claims:
                for g in c.gaps:
                    if outline.has_letter(g):
                        allowed[_ws(g).lower()] = allowed.get(_ws(g).lower(), 0) + 1
            used = {}
            for g in s.gaps:
                key = _ws(g).lower()
                used[key] = used.get(key, 0) + 1
                if key in allowed and used[key] > allowed[key]:
                    problems.append(Problem("paper.md '%s' has the gap tag [MATERIAL GAP: %s] %d times, but its outline "
                                            "section has it %d time(s)" % (s.name, g, used[key], allowed[key]),
                                            "a gap tag marks one claim the outline found unsupported; a copy on "
                                            "another paragraph would let an uncited claim pass the evidence rule",
                                            "keep the tag only on the paragraph of that claim, or cite the claim"))
                if key not in allowed:
                    problems.append(Problem("paper.md '%s' has the gap tag [MATERIAL GAP: %s], which is not a gap of "
                                            "its outline section" % (s.name, g),
                                            "a gap tag marks evidence the outline already found missing; a new tag "
                                            "would let an uncited claim pass the evidence rule",
                                            "use a gap text of the outline's '%s' exactly, or cite the claim; a new "
                                            "gap needs a new outline and a new plan approval" % s.name))
            want = sum(1 for c in planned[k].claims if any(outline.has_letter(g) for g in c.gaps))
            if len(s.gaps) < want:
                problems.append(Problem("paper.md '%s' has %d [MATERIAL GAP: ...] tag(s), but its outline section has "
                                        "%d gap claim(s)" % (s.name, len(s.gaps), want),
                                        "a gap cannot be filled at the draft stage: new evidence would change "
                                        "quotes.csv, which the research approval covers",
                                        "keep every gap of the outline section as [MATERIAL GAP: <what is missing>] "
                                        "in the paper's '%s'" % s.name))
    return problems


def _draft_references(slug, doc, path):
    """Rule 9: References equals ara refs --paper, and citecheck finds nothing."""
    problems = []
    ref = doc.section(paper.REFERENCES)
    included = screening.included_dois(slug)
    idx = library.by_doi(library.load())
    sfx = apa.suffixes([idx[x] for x in included if x in idx])
    try:
        cited = paper.cited_dois(slug)
    except Problem as p:
        return [p]  # an included DOI missing from the library (the research gate reports it too)
    if ref is not None:
        have = [_ws(ln) for p in ref.paragraphs for ln in p.lines]
        want = [_ws(apa.reference(idx[d], sfx.get(d, ""))) for d in cited]
        if have != want:
            problems.append(Problem("paper.md References differ from the papers it cites",
                                    "References must be the output of ara refs --paper line for line: the included "
                                    "papers cited in the text, in APA order",
                                    "replace the section's lines with the output of: python3 -m ara refs %s --paper"
                                    % slug))
    seen = {p.what for p in problems}
    for p in citecheck.verify_file(path, idx, os.path.join(paths.run_dir(slug), "matrix.csv"), suffix_dois=included):
        if p.what not in seen:
            seen.add(p.what)
            problems.append(p)
    return problems


def disclosure_problems(doc, manifest):
    """Rule 10, first half: with drafting on, a non-blank disclosure.statement that the visible text of the
    '## AI Use Disclosure' section equals (whitespace normalised). [] with drafting off or no manifest."""
    if not manifest or manifest.get("drafting") is False:
        return []
    dis = doc.section(paper.DISCLOSURE)
    stmt = _ws((manifest.get("disclosure") or {}).get("statement") or "")
    if not stmt:
        return [Problem("run.json disclosure.statement is blank, but drafting is true",
                        "the AI use disclosure is always on when the AI drafts; an empty statement discloses nothing",
                        "stop and ask the user to set disclosure.statement in run.json; run.json changes, so every "
                        "approval is given again")]
    if dis is not None and stmt != _ws(" ".join(dis.visible)):
        return [Problem("paper.md '## %s' is not exactly the run's disclosure statement" % paper.DISCLOSURE,
                        "run.json drafting is true, so the section holds disclosure.statement word for word "
                        "(whitespace aside) and nothing else: added text could qualify or contradict it",
                        "make the text of '## %s' exactly: %s" % (paper.DISCLOSURE, stmt))]
    return []


def _draft_provenance(slug, doc, o, manifest):
    """Rules 10 and 11: the disclosure statement, and a current provenance line for every outline section."""
    problems = []
    lines, bad = provenance.load(slug)
    problems += bad
    drafting = manifest.get("drafting") is not False if manifest else True
    problems += disclosure_problems(doc, manifest)
    if manifest and not drafting:
        ai = sorted({ln["section"] for ln in lines if ln["author"] == "ai"})
        if ai:
            problems.append(Problem("provenance.jsonl has author ai lines (%s), but run.json drafting is false"
                                    % ", ".join(ai),
                                    "with drafting off the AI must not write any part of the paper",
                                    "stop and ask the user; only they can resolve it: rewrite those sections "
                                    "themselves and correct provenance.jsonl, or turn drafting on (run.json changes, "
                                    "so every approval is given again)"))
    if o is None or (bad and not lines):
        return problems  # the plan gate reports the outline; a missing or unreadable log is already one Problem
    latest = {}
    for ln in lines:
        latest[paper.norm(ln["section"])] = ln
    for s in o.sections:
        ps = doc.section(s.name)
        if ps is None:
            continue  # rule 3 reports it
        ln = latest.get(paper.norm(s.name))
        if ln is not None and ln["sha256"] == ps.sha256:
            continue
        rec = 'python3 -m ara draft record %s "%s"' % (slug, ps.name)
        if ln is not None and ln["author"] == "user":
            fix = ("stop and ask the user: the user wrote its last recorded version. If they edited it again, they run "
                   "in their own terminal: %s --author user. Only if they asked the AI to rewrite it, run: %s"
                   % (rec, rec))
        elif drafting:
            fix = ("when the AI drafted the change, run: %s; when the user edited it, stop and tell the user to run "
                   "it themselves: %s --author user (the agent never records the user's text, and never records it "
                   "as its own)" % (rec, rec))
        else:
            fix = "drafting is off, so the user wrote it: stop and ask the user to run: %s --author user" % rec
        problems.append(Problem("paper.md '%s' %s" % (ps.name, "has no provenance line" if ln is None
                                                       else "changed after its last provenance line (by the %s)"
                                                       % ("user" if ln["author"] == "user" else "AI")),
                                "provenance.jsonl records who wrote each section; its latest line for the section "
                                "must hold the section's current sha-256",
                                fix))
    return problems


def gate_draft(slug):
    """paper.md rules 1-12 (docs/DATABASE.md, paper.md) and the plan gate with a current human plan approval (13)."""
    upstream = [Problem("plan gate: " + p.what, p.why, p.fix) for p in gate_plan(slug)]
    p = _approval_problem(slug, paths.run_dir(slug), "plan")
    if p:
        upstream.append(p)
    try:
        doc = paper.read(slug)  # rule 1: exists and is UTF-8
    except Problem as p:
        return [p] + upstream
    problems = list(doc.problems)  # rule 1: code fences, an unclosed comment (and malformed quote links)
    if len(doc.titles) != 1:
        problems.append(Problem("paper.md has %d '# ' titles, need exactly 1" % len(doc.titles),
                                "the paper starts with one '# <title>' line; any other '# ' line is a second title",
                                "keep one '# <title>' line at the top; make any other '# ' line a '### ' subheading"))
    try:
        o = outline.read(slug)
    except Problem:
        o = None  # the plan gate reports it
    try:
        manifest = run.load(slug)
    except Problem:
        manifest = None  # the plan gate reports it
    if o is not None:
        problems += _draft_sections(doc, [s.name for s in o.sections] + [paper.DISCLOSURE, paper.REFERENCES])
    problems += _draft_evidence(slug, doc, o)
    from ara import method  # method imports this module
    problems += method.problems(slug, doc)  # rule 12
    if manifest:
        target = manifest["target_words"]
        if abs(doc.words - target) * 100 > target * DRAFT_WORDS_PCT:
            lo, hi = target - target * DRAFT_WORDS_PCT // 100, target + target * DRAFT_WORDS_PCT // 100
            problems.append(Problem("paper.md has %d words, but run.json target_words is %d" % (doc.words, target),
                                    "the body must be within %d%% of the target (%d to %d words); prose only: "
                                    "comments, gap tags, headings, the disclosure and the references are not counted"
                                    % (DRAFT_WORDS_PCT, lo, hi),
                                    "shorten or lengthen the sections (outline.md gives each a Words: budget) until "
                                    "the total is between %d and %d" % (lo, hi)))
    problems += _draft_references(slug, doc, paper.path(slug))
    problems += _draft_provenance(slug, doc, o, manifest)
    return problems + upstream


def draft_warnings(slug):
    """WARNING lines for ara gate draft (never Problems): sections more than DRAFT_SECTION_PCT away from their
    outline Words: budget."""
    try:
        doc, o = paper.read(slug), outline.read(slug)
    except Problem:
        return []  # the gate reports it
    out = []
    for s in o.sections:
        ps = doc.section(s.name)
        if ps is None or len(s.words) != 1 or not _POSITIVE_INT.match(s.words[0]):
            continue
        budget = int(s.words[0])
        if abs(ps.words - budget) * 100 > budget * DRAFT_SECTION_PCT:
            out.append("WARNING paper.md section '%s' has %d words, %d%% away from its outline budget of %d (more "
                       "than %d%%): check it says what the outline planned, no more and no less"
                       % (ps.name, ps.words, round(abs(ps.words - budget) * 100.0 / budget), budget, DRAFT_SECTION_PCT))
    return out


def gate_integrity(slug):
    """The integrity report is current and PASS, and the draft gate passes (the body is in ara/integrity.py)."""
    from ara import integrity  # integrity imports this module
    return integrity.gate(slug)


def gate_review(slug):
    """The five reviews and the editor's decision are valid and current (the body is in ara/decision.py)."""
    from ara import decision  # decision imports this module
    return decision.gate(slug)


def gate_revise(slug):
    """The rounds, responses, deltas, the freeze and integrity gate 2 (the body is in ara/gate2.py)."""
    from ara import gate2  # gate2 imports this module
    return gate2.gate_revise(slug)


def gate_finalize(slug):
    """gate revise, no visible gap tag and a valid title page (the body is in ara/finalize.py)."""
    from ara import finalize  # finalize imports this module
    return finalize.gate_finalize(slug)


_BUILT = {"intake": gate_intake, "research-plan": gate_research_plan, "research": gate_research, "plan": gate_plan,
          "draft": gate_draft, "integrity": gate_integrity, "review": gate_review, "revise": gate_revise,
          "finalize": gate_finalize}


def run_gate(stage, slug):
    """Problems for gate `stage` on run `slug`. Unbuilt gates fail closed. Unknown names raise ValueError. After a
    reject decision, revise and finalize give only the Problem that says the run ended."""
    if stage not in gate_names():
        raise ValueError(stage)
    if stage in ("revise", "finalize"):
        from ara import decided  # decided imports this module
        ended = decided.rejected(slug)
        if ended:
            return [ended]  # a rejected paper has nothing to revise or finalize
    if stage in _BUILT:
        return _BUILT[stage](slug)
    return [Problem("gate %s is not implemented yet" % stage,
                    "this gate is built in a later step, so it cannot pass",
                    "do not mark stage-%s passing until its gate exists" % stage)]
