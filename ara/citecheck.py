"""Check a document's DOIs, reference entries and in-text citations against the verified library."""
import csv
import os
import re

from ara.apa import author_key, citations, reference, suffixes, year_of
from ara.library import ALIAS_HINT, by_doi, norm_doi
from ara.util import Problem

# a DOI may hold balanced parentheses, 10.9770/jesi.2024.11.4(6); an unbalanced ')' ends it, as in "(see 10.1234/x)"
DOI_RE = re.compile(r"10\.\d{4,9}/(?:[^\s<>\"'()\]]|\([^\s<>\"'()\]]*\))+")
MATRIX_COLUMNS = ["doi", "citation", "research_question", "method", "sample", "key_findings",
                  "limitations", "evidence_from", "peer_review_confirmed"]
EVIDENCE_FROM = ("abstract", "full-text", "none")  # none: included on its title, no text read, cannot be quoted

PAREN = re.compile(r"\(([^()]*?(?:\d{4}[a-z]?|n\.d\.)[^()]*)\)")
_YEAR = r"(?:\d{4}[a-z]?|n\.d\.)"
_YEARS = r"%s(?:,\s*%s)*" % (_YEAR, _YEAR)  # APA-7: one author, several works, (Smith, 2020a, 2020b)
PART = re.compile(r"^(?:(?:e\.g\.|i\.e\.|see also|see|cf\.),?\s+)?(.+?),\s*(%s)(?:,\s*.*)?$" % _YEARS)
# Surname particles (van, von, de, del, da, le, la, ...): "Van Slyke", "de la Cruz", "von Neumann" (N2).
_PARTICLE = r"(?:[Vv][ao]n|[Dd]e[lnr]?|[Dd][aiu]|[Dd][oa]s|[Ll][ae]|[Tt]er)"
_SURNAME = r"(?:%s\s+)*[A-Z][\w'’-]+" % _PARTICLE
# Up to two capitalised words before the surname are captured too, so a multi-word surname ("Garcia Marquez") can
# be resolved against the references; body_citations picks the longest known form.
NARR = re.compile(r"\b((?:[A-Z][\w'’-]+\s+){0,2}%s)(?: et al\.| (?:and|&) %s)? \((%s)"
                  % (_SURNAME, _SURNAME, _YEARS))
_PARTICLE_RE = re.compile(_PARTICLE + r"$")


def first_family(names):
    return re.split(r"\s+(?:&|and|et al\.)|,", names.strip())[0].strip()


def _narrative_family(words, known):
    """The family name in the words before a narrative year: the longest trailing run in `known`, else the run from
    the first particle (Van Slyke), else the last word (As Smith -> smith)."""
    low = [w.lower() for w in words]
    for i in range(len(low)):
        if " ".join(low[i:]) in known:
            return " ".join(low[i:])
    for i, w in enumerate(words[:-1]):
        if _PARTICLE_RE.match(w):
            return " ".join(low[i:])
    return low[-1]


def body_citations(text, known=()):
    """(family, year) pairs cited in text. known: lower-case family names of the references, used to pick a
    multi-word narrative surname."""
    known = set(known)
    found = set()
    for group in PAREN.findall(text):
        for part in group.split(";"):
            m = PART.match(part.strip())
            if m and not re.match(r"^%s$" % _YEARS, m.group(1)):  # "(2022a, 2022b)" after a narrative name
                for yr in re.split(r",\s*", m.group(2)):
                    found.add((first_family(m.group(1)).lower(), yr))
    for fam, yrs in NARR.findall(text):
        for yr in re.split(r",\s*", yrs):
            found.add((_narrative_family(fam.split(), known), yr))
    return found


def split_references(text):
    m = re.search(r"^##\s+References\s*$", text, flags=re.M | re.I)
    if not m:
        return text, None
    rest = text[m.end():]
    nxt = re.search(r"^##\s", rest, flags=re.M)
    section = rest[:nxt.start()] if nxt else rest
    body = text[:m.start()] + (rest[nxt.start():] if nxt else "")
    section = re.sub(r"<!--.*?-->", "", section, flags=re.S)  # a comment (the templates put one here) is no reference
    entries = [re.sub(r"^\s*(?:[-*]|\d+\.)\s+", "", ln).strip() for ln in section.splitlines()]
    return body, [e for e in entries if e]


def verify_file(path, lib, matrix=None, refs_only=False, suffix_dois=None):
    """suffix_dois: the DOIs a/b suffixes are assigned over (default: the references listed in the file)."""
    lib = by_doi(lib)
    problems = []
    with open(path, encoding="utf-8") as f:
        text = f.read()
    for d in sorted({norm_doi(x) for x in DOI_RE.findall(text)}):
        if d not in lib:
            problems.append(Problem("%s: DOI %s is not in the verified library" % (path, d),
                                    "an unverified DOI may be invented or mistyped",
                                    "run python3 -m ara add %s; if Crossref rejects it, remove the source; %s" % (d, ALIAS_HINT)))
    body, refs = split_references(text)
    if refs is None:
        problems.append(Problem("%s: no '## References' section" % path, "APA work needs a reference list",
                                "add '## References' with lines from: python3 -m ara apa <doi>..."))
        return problems
    ref_recs = []
    for e in refs:
        ds = [norm_doi(x) for x in DOI_RE.findall(e)]
        if not ds:
            problems.append(Problem("%s: reference without a DOI: %.70s" % (path, e),
                                    "every reference must trace to verified metadata",
                                    "use a source with a DOI and paste its line from python3 -m ara apa"))
            continue
        r = lib.get(ds[0])
        if not r:
            continue  # already reported above
        ref_recs.append(r)
    sfx = suffixes([lib[d] for d in suffix_dois if d in lib] if suffix_dois is not None else ref_recs)
    for e in refs:
        ds = [norm_doi(x) for x in DOI_RE.findall(e)]
        r = lib.get(ds[0]) if ds else None
        if r is None:
            continue
        want = reference(r, sfx.get(r["doi"], ""))
        if re.sub(r"\s+", " ", e) != want:
            problems.append(Problem("%s: reference for %s does not match APA-7 from verified metadata" % (path, r["doi"]),
                                    "hand-typed references drift from the real record (authors, year, suffix, pages)",
                                    "replace the line with: %s" % want))
    keys = {}
    for r in ref_recs:
        keys[author_key(r)[0], year_of(r) + sfx.get(r["doi"], "")] = r
    if not refs_only:
        cited = body_citations(body, {k[0] for k in keys})
        hit = set()
        for fam, yr in sorted(cited):
            if (fam, yr) in keys:
                hit.add((fam, yr))
                continue
            twins = sorted(k for k in keys if k[0] == fam and k[1][:4] == yr[:4] and k[1] != yr and len(yr) == 4)
            if twins:
                hit.update(twins)
                problems.append(Problem("%s: in-text citation (%s, %s) is ambiguous" % (path, fam.title(), yr),
                                        "several references share this author and year, so APA-7 gives them letters: %s"
                                        % ", ".join(k[1] for k in twins),
                                        "use the exact in-text citation printed by: python3 -m ara cite --run <slug> <doi>"))
            else:
                problems.append(Problem("%s: in-text citation (%s, %s) has no matching reference" % (path, fam.title(), yr),
                                        "APA requires every in-text citation to appear in the reference list",
                                        "fix the name or year (a letter suffix must exist in References), or add the source: "
                                        "python3 -m ara cite <doi>"))
        for k, r in sorted(keys.items()):
            if k not in hit and k not in cited:
                problems.append(Problem("%s: reference %s is never cited in the text" % (path, r["doi"]),
                                        "APA requires every reference to be cited",
                                        "cite it as %s, or remove it from References" % citations(r, sfx.get(r["doi"], ""))[0]))
    if matrix is not None:
        problems += verify_matrix(matrix, lib, {r["doi"] for r in ref_recs})
    return problems


def verify_matrix(path, lib, needed):
    if not os.path.exists(path):
        return [Problem("matrix %s does not exist" % path, "the brief's claims must trace to per-paper evidence",
                        "create it with columns: " + ",".join(MATRIX_COLUMNS))]
    problems = []
    with open(path, encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        cols = reader.fieldnames or []
        rows = list(reader)
    missing = [c for c in MATRIX_COLUMNS if c not in cols]
    if missing:
        return [Problem("%s: missing columns %s" % (path, ", ".join(missing)), "the matrix layout is fixed",
                        "use the header: " + ",".join(MATRIX_COLUMNS))]
    have = set()
    for i, row in enumerate(rows, start=2):
        d = norm_doi(row["doi"])
        have.add(d)
        if d not in lib:
            problems.append(Problem("%s line %d: %s is not in the verified library" % (path, i, d),
                                    "matrix rows must be real papers", "run python3 -m ara add %s; %s" % (d, ALIAS_HINT)))
        if row["evidence_from"] not in EVIDENCE_FROM:
            problems.append(Problem("%s line %d: evidence_from is %r" % (path, i, row["evidence_from"]),
                                    "readers must know whether a finding came from the abstract or the full text",
                                    "set it to abstract, full-text or none (none: no text was read, the paper was "
                                    "included on its title; say so in key_findings)"))
        if not row["key_findings"].strip():
            problems.append(Problem("%s line %d: key_findings is empty" % (path, i),
                                    "a paper with no findings recorded cannot support the brief",
                                    "record what the paper found, or drop it"))
        if row["peer_review_confirmed"] not in ("yes", "unknown"):
            problems.append(Problem("%s line %d: peer_review_confirmed is %r" % (path, i, row["peer_review_confirmed"]),
                                    "only the user can confirm peer review (ProQuest 'Peer reviewed' filter)",
                                    "set it to unknown; the user changes it to yes after checking"))
    shot = os.path.join(os.path.dirname(os.path.abspath(path)), "screening.csv")
    if os.path.isfile(shot):  # legacy runs have a matrix but no screening.csv: nothing to check against
        with open(shot, encoding="utf-8", newline="") as f:
            included = {norm_doi(r.get("doi") or "") for r in csv.DictReader(f) if r.get("decision") == "include"}
        for d in sorted(have - included):
            problems.append(Problem("%s: %s is not an included paper in screening.csv" % (path, d),
                                    "matrix rows must be papers that passed screening, so the review stays traceable",
                                    "set its decision to include in %s, or remove the row" % shot))
    for d in sorted(needed - have):
        problems.append(Problem("%s: no matrix row for cited paper %s" % (path, d),
                                "every cited paper needs extracted evidence", "add a row for %s" % d))
    return problems

