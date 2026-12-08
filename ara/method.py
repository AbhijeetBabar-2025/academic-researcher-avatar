"""The method paragraph: `ara method <slug>` states how the run found, screened and read its papers, from run data only
(rq-brief.md, run.json, screening.csv and the matrix.csv evidence_from of each included paper).

The drafter pastes the paragraph with a `<!-- ara:method -->` marker after it. While its text equals a fresh render
(whitespace normalised), the draft gate's uncited-paragraph rule and the integrity checks NUMBER_IN_QUOTE and
PARAGRAPH_CITED skip it: its numbers come from the run, not from a source. An edited or stale copy gets no exemption."""
import os
import re

from ara import evidence, gates, paths, run, screening
from ara.util import Problem

MARK = "ara:method"
LEVELS = ("full-text", "abstract", "none")
_QUOTES = re.compile("[\"“”]")  # stripped from brief text, so the inline-quotation check never fires


def _items(lines):
    """Brief lines as items: a leading '- ' and quotation marks removed, trailing '.' or ';' dropped."""
    out = []
    for ln in lines:
        item = re.sub(r"\s+", " ", _QUOTES.sub("", ln[2:] if ln.startswith("- ") else ln)).strip().rstrip(".;").strip()
        if item:
            out.append(item)
    return out


def facts(slug):
    """The run data the paragraph states. Problem when rq-brief.md is missing, screening.csv cannot be counted, or an
    included paper has no matrix.csv evidence_from of abstract, full-text or none."""
    manifest = run.load(slug)
    path = os.path.join(paths.run_dir(slug), "rq-brief.md")
    if not os.path.isfile(path):
        raise Problem("run %s has no rq-brief.md" % slug, "the method paragraph states the brief's search phrases "
                      "and criteria", "write the brief first: python3 -m ara template rq-brief %s" % slug)
    with open(path, encoding="utf-8") as f:
        brief = gates._sections(f.read())
    phrases, seen = [], set()
    for p in _items(ln for ln in brief.get("Search phrases", []) if ln.startswith("- ")):
        if p.casefold() not in seen:
            seen.add(p.casefold())
            phrases.append(p)
    prisma = screening.counts(slug)
    recorded = evidence._matrix_evidence(slug)
    counts = dict((k, 0) for k in LEVELS)
    missing = []
    for doi in screening.included_dois(slug):
        if recorded.get(doi) in counts:
            counts[recorded[doi]] += 1
        else:
            missing.append(doi)
    if missing:
        raise Problem("matrix.csv of %s has no evidence_from for the included paper(s) %s" % (slug, ", ".join(missing)),
                      "the method paragraph states what was read of each included paper, from the matrix only",
                      "give each included paper a matrix.csv row with evidence_from abstract, full-text or none")
    ident = prisma["identified"]
    return {"sources": (["OpenAlex"] if ident["search"] else []) + (["author PDFs"] if ident["corpus"] else []),
            "phrases": phrases, "year_from": manifest["year_from"], "year_to": manifest["year_to"],
            "inclusion": _items(brief.get("Inclusion criteria", [])),
            "exclusion": _items(brief.get("Exclusion criteria", [])), "prisma": prisma, "evidence": counts}


def _n(n, one, many):
    return "%d %s" % (n, one if n == 1 else many)


def _evidence_sentence(ev):
    full, abstract, none = ev["full-text"], ev["abstract"], ev["none"]
    total = full + abstract + none
    title = "%s included on %s" % ("1 was" if none == 1 else "%d were" % none,
                                   "its title alone" if none == 1 else "their titles alone")
    if total == 0:
        return "No paper was included."
    if full == total:
        return "The full text of %s was read." % ("the 1 included paper" if total == 1
                                                 else "all %d included papers" % total)
    if abstract == total:
        return "Only the abstracts of the included papers were read; no full text was read."
    if none == total:
        return "No full text or abstract was read: %s." % title
    if full == 0:
        return "No full text was read: only the abstract was read for %d of the %d included papers, and %s." % (
            abstract, total, title)
    parts = (["only the abstract for %d" % abstract] if abstract else []) + ([title] if none else [])
    return "The full text was read for %d of the %d included papers, %s." % (
        full, total, "and " + parts[0] if len(parts) == 1 else "%s, and %s" % tuple(parts))


def render(slug):
    """The method paragraph, one line of fixed copy with the run's facts (digits for numbers, lists joined by '; ')."""
    f = facts(slug)
    p = f["prisma"]
    search, corpus = p["identified"]["search"], p["identified"]["corpus"]
    if not search and not corpus:
        raise Problem("screening.csv of %s has no rows" % slug, "the method paragraph states how records were "
                      "identified, and none were", "search and screen first, then run: python3 -m ara method %s" % slug)
    pdfs = "%s supplied by the author" % _n(corpus, "PDF", "PDFs")
    if search:
        found = ("Records were identified by searching OpenAlex with %s (%s) for work published from %d to %d"
                 % (_n(len(f["phrases"]), "phrase", "phrases"), "; ".join("*%s*" % x for x in f["phrases"]),
                    f["year_from"], f["year_to"]))
        found += ", and %s." % pdfs if corpus else "."
    else:
        found = "Records were identified from %s." % pdfs
    excluded = sum(p["excluded_by_reason"].values())
    codes = ", ".join("%s %d" % kv for kv in sorted(p["excluded_by_reason"].items()))
    out = ["Method.", found,
           "Inclusion criteria: %s." % ("; ".join(f["inclusion"]) or "none stated"),
           "Exclusion criteria: %s." % ("; ".join(f["exclusion"]) or "none stated"),
           "Of %s identified, %s removed, %s screened on title and abstract, %s excluded%s, and %s included." % (
               _n(search + corpus, "record", "records"),
               "1 duplicate was" if p["duplicates_removed"] == 1 else "%d duplicates were" % p["duplicates_removed"],
               "1 was" if p["screened"] == 1 else "%d were" % p["screened"],
               "1 was" if excluded == 1 else "%d were" % excluded, " (%s)" % codes if codes else "",
               "1 was" if p["included"] == 1 else "%d were" % p["included"]),
           _evidence_sentence(f["evidence"])]
    return " ".join(out)


def _ws(text):
    return re.sub(r"\s+", " ", text).strip()


def is_current(slug, para):
    """True when para is marked and its text equals a fresh render (whitespace normalised); False when the run data
    cannot be rendered."""
    if not getattr(para, "method", False):
        return False
    try:
        return _ws(para.text) == _ws(render(slug))
    except Problem:
        return False


def problems(slug, doc):
    """A Problem for each marked paragraph of doc whose text is not a fresh render."""
    out = []
    for s in doc.sections:
        for i, para in enumerate(s.paragraphs, start=1):
            if para.method and not is_current(slug, para):
                out.append(Problem(
                    "paper.md '%s' paragraph %d is marked as the method paragraph (<!-- %s -->) but is not what "
                    "ara method renders now" % (s.name, i, MARK),
                    "the method paragraph is exempt from the evidence and number checks only while it states the "
                    "run's own data word for word; an edited or stale copy could state anything",
                    "replace the paragraph with the first line printed by: python3 -m ara method %s (or remove the "
                    "marker and cite its claims)" % slug))
    return out


def print_paragraph(slug):
    """`ara method <slug>`: the paragraph, then the marker line."""
    print(render(slug))
    print("<!-- %s -->" % MARK)
    return 0
