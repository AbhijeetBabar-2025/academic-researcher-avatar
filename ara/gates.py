"""Stage gates: run_gate(name, slug) returns a list of Problems; an empty list means the gate passes."""
import os
import re

from ara import paths, run
from ara.util import Problem

BRIEF_HEADINGS = ["Question", "Sub-questions", "Inclusion criteria", "Exclusion criteria",
                  "Search phrases", "Years"]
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


_BUILT = {"intake": gate_intake, "research-plan": gate_research_plan}


def run_gate(stage, slug):
    """Problems for gate `stage` on run `slug`. Unbuilt gates fail closed. Unknown names raise ValueError."""
    if stage not in gate_names():
        raise ValueError(stage)
    if stage in _BUILT:
        return _BUILT[stage](slug)
    return [Problem("gate %s is not implemented yet" % stage,
                    "this gate is built in a later step, so it cannot pass",
                    "do not mark stage-%s passing until its gate exists" % stage)]
