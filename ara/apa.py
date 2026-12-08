"""APA 7 formatting from verified library metadata only."""
import html
import re


def fix_caps(name):
    """Crossref sometimes stores names in capitals (VEST); APA uses normal capitalisation."""
    if name.isupper() and len(re.sub(r"[^A-Z]", "", name)) > 2:
        return re.sub(r"[A-Za-z]+", lambda w: w.group(0).capitalize(), name.lower())
    return name


def initials(given):
    out = []
    for part in given.replace(".", ". ").split():
        if not part:
            continue
        out.append("-".join(p[0].upper() + "." for p in part.split("-") if p))
    return " ".join(out)


def apa_author(a):
    if "name" in a:
        return a["name"]
    i = initials(a.get("given", ""))
    fam = fix_caps(a["family"])
    return "%s, %s" % (fam, i) if i else fam


def apa_authors(authors):
    names = [apa_author(a) for a in authors]
    if not names:
        return ""
    if len(names) == 1:
        return names[0]
    if len(names) <= 20:
        return ", ".join(names[:-1]) + ", & " + names[-1]
    return ", ".join(names[:19]) + ", . . . " + names[-1]


_COMPOUND = re.compile("([-\u2013])")
_TITLE_WORD = re.compile(r"^(?!I$)[A-Z][a-z]*(?:['\u2019][a-z]+)?$")


_SMALL = {"a", "an", "the", "and", "or", "nor", "but", "of", "in", "on", "at", "to", "for", "by", "with", "as",
          "from", "into", "via", "vs", "versus", "per", "than",
          # prepositions many Title Case styles also leave lowercase
          "during", "between", "among", "amid", "through", "within", "without", "about", "after", "before", "over",
          "under", "across", "against", "toward", "towards", "upon"}


def looks_title_case(title):
    """True when a mid-title small word is capitalised, or when every ordinary word (2+) is.
    Sentence-case titles have lowercase ordinary words, so their proper nouns are left alone."""
    ordinary, cap_next = [], False
    for i, tok in enumerate(title.split()):
        w = re.sub(r"[^A-Za-z]", "", tok)
        if w and i > 0 and not cap_next and not (len(w) > 1 and w.isupper()):
            if w.lower() in _SMALL:
                if w[0].isupper():
                    return True
            else:
                ordinary.append(w)
        cap_next = tok.endswith((":", "?", "!", "."))
    return len(ordinary) >= 2 and all(w[0].isupper() for w in ordinary)


def sentence_case(title):
    """APA titles are sentence case. Converts Title Case; leaves acronyms and mixed-case words.
    Always capitalises the first word and the word after a colon. Proper nouns cannot be detected:
    fix them with `python3 -m ara title <doi> "<title>"`."""
    convert = looks_title_case(title)
    out, cap_next, first = [], True, True
    for tok in re.split(r"(\s+)", title):
        if tok.isspace() or not tok:
            out.append(tok)
            continue
        lead, core, trail = re.match(r"^(\W*)(.*?)(\W*)$", tok).groups()
        parts = _COMPOUND.split(core)  # words of a hyphen or en-dash compound, separators kept
        if cap_next:
            if core:
                parts[0] = parts[0][0].upper() + parts[0][1:]
            if convert or first:
                parts[1:] = [p.lower() if _TITLE_WORD.match(p) else p for p in parts[1:]]
            out.append(lead + "".join(parts) + trail)
        elif not convert:
            out.append(tok)
        else:
            out.append(lead + "".join(p.lower() if _TITLE_WORD.match(p) else p for p in parts) + trail)
        cap_next = tok.endswith((":", "?", "!"))
        first = False
    return "".join(out)


def year_of(r):
    return str(r["year"]) if r.get("year") else "n.d."


def author_key(r):
    """Lowercase first-author family name (or title when there is no author) and year: what an in-text citation names."""
    a = r["authors"][0] if r["authors"] else None
    fam = ((a.get("family") or a.get("name")) if a else None) or r["title"]
    return (fam.lower(), year_of(r))


def suffixes(records):
    """{doi: 'a'|'b'|... } for records sharing first author and year (APA-7 2022a, 2022b), ordered by title.
    Records with a unique author-year are absent from the result."""
    groups = {}
    for r in records:
        groups.setdefault(author_key(r), {})[r["doi"]] = r
    out = {}
    for group in groups.values():
        if len(group) > 1:
            for i, r in enumerate(sorted(group.values(), key=lambda x: ((x.get("title_override") or x["title"]).lower(), x["doi"]))):
                out[r["doi"]] = chr(ord("a") + i)
    return out


def cite_keys(records):
    """{(first-author family, year + a/b suffix): doi}: what each record's in-text citation resolves to, with the
    suffixes assigned over `records` (pass all of a run's included papers)."""
    sfx = suffixes(records)
    return {(author_key(r)[0], year_of(r) + sfx.get(r["doi"], "")): r["doi"] for r in records}


def reference_parts(r, suffix=""):
    """The APA reference of r as [(text, italic)]: the journal and the volume are italic. reference() joins them,
    and the export renders them, so `ara apa` and the exported paper print the same text."""
    title = r.get("title_override") or sentence_case(r["title"])
    end = "" if title.endswith(("?", "!", ".")) else "."
    who = apa_authors(r["authors"])
    if who:
        lead = "%s%s (%s). %s%s" % (who, "" if who.endswith(".") else ".", year_of(r) + suffix, title, end)
    else:
        lead = "%s%s (%s)." % (title, end, year_of(r) + suffix)
    src = [(html.unescape(r["journal"]), True)] if r.get("journal") else []
    if r.get("volume"):
        src += [(", ", False), ("%s" % r["volume"], True)] + ([("(%s)" % r["issue"], False)] if r.get("issue") else [])
    if r.get("pages"):
        src.append((", " + r["pages"].replace("-", "–"), False))
    tail = (". https://doi.org/%s" if src else " https://doi.org/%s") % r["doi"]
    out = []
    for text, italic in [(lead + " " if src else lead, False)] + src + [(tail, False)]:
        if out and not italic and not out[-1][1]:  # neighbouring plain parts read as one
            out[-1] = (out[-1][0] + text, False)
        else:
            out.append((text, italic))
    return out


def reference(r, suffix=""):
    return "".join("*%s*" % text if italic else text for text, italic in reference_parts(r, suffix))


def sort_key(r):
    a = r["authors"][0] if r["authors"] else {"name": r["title"]}
    return ((a.get("family") or a.get("name", "")).lower(), year_of(r), (r.get("title_override") or r["title"]).lower())


def cite_names(r, narrative=False):
    fam = [fix_caps(a["family"]) if a.get("family") else a.get("name") for a in r["authors"]] or [r["title"]]
    if len(fam) == 1:
        return fam[0]
    if len(fam) == 2:
        return "%s %s %s" % (fam[0], "and" if narrative else "&", fam[1])
    return "%s et al." % fam[0]


def citations(r, suffix=""):
    y = year_of(r) + suffix
    return "(%s, %s)" % (cite_names(r), y), "%s (%s)" % (cite_names(r, True), y)

