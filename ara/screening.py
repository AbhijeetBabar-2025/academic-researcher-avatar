"""Run screening: screening.csv rows with reason codes, and prisma.json counts derived from them."""
import csv
import json
import os
import re

from ara import library, paths
from ara.util import Problem

COLUMNS = ["doi", "title", "year", "origin", "query_id", "decision", "reason_code", "note"]
DECISIONS = ("include", "exclude", "duplicate")
REASON_CODES = ("OFF_TOPIC", "OUT_OF_RANGE", "NOT_PEER_REVIEWED_VENUE", "NO_DOI", "NOT_IN_CROSSREF", "RETRACTED",
                "DUPLICATE", "NO_ACCESS", "LANGUAGE", "OTHER")


def norm_title(t):
    return " ".join(re.sub(r"[^a-z0-9 ]", "", re.sub(r"\s+", " ", (t or "").casefold())).split())


def _csv_path(slug):
    return os.path.join(paths.run_dir(slug), "screening.csv")


def load(slug):
    p = _csv_path(slug)
    if not os.path.isfile(p):
        return []
    with open(p, encoding="utf-8", newline="") as f:
        return [{c: (r.get(c) or "") for c in COLUMNS} for r in csv.DictReader(f)]


def save(slug, rows):
    with open(_csv_path(slug), "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def _same(row, doi, ntitle):
    return bool((doi and library.norm_doi(row["doi"]) == doi) or (ntitle and norm_title(row["title"]) == ntitle))


def _auto(r, year_from, year_to):
    """The deterministic exclusion for a result from its own fields, or None."""
    if not r["doi"]:
        return "NO_DOI", "the record has no DOI"
    if r.get("retracted"):
        return "RETRACTED", "the source marks this record as retracted"
    if (r.get("type") and r["type"] not in ("article", "journal-article")) or \
            (r.get("source_type") and r["source_type"] != "journal"):
        return "NOT_PEER_REVIEWED_VENUE", "type %s in a %s source, not a journal article" % (
            r.get("type") or "unknown", r.get("source_type") or "unknown")
    y = r.get("year")
    if y and ((year_from and y < year_from) or (year_to and y > year_to)):
        return "OUT_OF_RANGE", "published %s, outside %s-%s" % (y, year_from, year_to)
    return None


def record(slug, qid, results, year_from=None, year_to=None):
    """Append search results as screening rows. Returns (rows added, rows skipped as already recorded).
    A result already recorded under the same qid is skipped (a re-run is not a new identification); a paper
    already recorded under another qid, or earlier in this batch, becomes a DUPLICATE row."""
    rows = load(slug)
    before = list(rows)
    added = skipped = 0
    for r in results:
        doi = library.norm_doi(r["doi"] or "")
        nt = norm_title(r["title"])
        if any(x["query_id"] == qid and x["origin"] == "search" and _same(x, doi, nt) for x in before):
            skipped += 1
            continue
        row = {"doi": doi, "title": r["title"], "year": "" if r.get("year") is None else str(r["year"]),
               "origin": "search", "query_id": qid, "decision": "", "reason_code": "", "note": ""}
        orig = next((x for x in rows if _same(x, doi, nt)), None)
        if orig:
            row.update(decision="duplicate", reason_code="DUPLICATE",
                       note="same paper as %s" % (orig["doi"] or orig["title"]))
        else:
            auto = _auto(dict(r, doi=doi), year_from, year_to)
            if auto:
                row.update(decision="exclude", reason_code=auto[0], note=auto[1])
        rows.append(row)
        added += 1
    save(slug, rows)
    return added, skipped


def counts(slug):
    """Validate every decision and return the PRISMA numbers derived from screening.csv (nothing is written).
    Raises one Problem listing all problems."""
    rows = load(slug)
    lib = library.by_doi(library.load())
    bad = []
    for r in rows:
        who = r["doi"] or r["title"]
        d, c = r["decision"], r["reason_code"]
        if not d:
            bad.append("%s is undecided" % who)
        elif d not in DECISIONS:
            bad.append("%s has unknown decision %r" % (who, d))
        elif d == "exclude" and not c:
            bad.append("%s is excluded without a reason code" % who)
        if c and c not in REASON_CODES:
            bad.append("%s has unknown reason code %r" % (who, c))
        if d == "duplicate" and c != "DUPLICATE":
            bad.append("%s is a duplicate without the DUPLICATE code" % who)
        if d == "exclude" and c == "DUPLICATE":
            bad.append("%s is excluded as DUPLICATE; its decision must be duplicate" % who)
        if c == "OTHER" and not r["note"].strip():
            bad.append("%s uses OTHER without a note" % who)
        if d == "include" and library.norm_doi(r["doi"]) not in lib:
            bad.append("%s is included but its DOI is not in the verified library" % who)
    if bad:
        raise Problem("screening.csv of %s cannot be counted: %s" % (slug, "; ".join(bad)),
                      "PRISMA counts must equal screening.csv, so every row needs a valid decision",
                      "fix the rows above in runs/%s/screening.csv (add included papers with: python3 -m ara add <doi>; %s), "
                      "then run: python3 -m ara prisma %s" % (slug, library.ALIAS_HINT, slug))
    excluded = {}
    for r in rows:
        if r["decision"] == "exclude":
            excluded[r["reason_code"]] = excluded.get(r["reason_code"], 0) + 1
    dups = sum(1 for r in rows if r["decision"] == "duplicate")
    ident = {o: sum(1 for r in rows if r["origin"] == o) for o in ("search", "corpus")}
    data = {"identified": ident, "duplicates_removed": dups,
            "screened": ident["search"] + ident["corpus"] - dups,
            "excluded_by_reason": dict(sorted(excluded.items())),
            "included": sum(1 for r in rows if r["decision"] == "include")}
    return data


def included_dois(slug):
    return sorted({library.norm_doi(r["doi"]) for r in load(slug) if r["decision"] == "include"})


def prisma(slug):
    """Write and return prisma.json computed by counts()."""
    data = counts(slug)
    with open(os.path.join(paths.run_dir(slug), "prisma.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    return data
