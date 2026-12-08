"""Run screening: screening.csv rows with reason codes, and prisma.json counts derived from them."""
import csv
import glob
import io
import json
import os
import re

from ara import library, paths
from ara.util import Problem, write_atomic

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


def _no_cr(row):
    """The row with every carriage return made a newline: csv.writer with lineterminator \\n quotes a field holding \\n
    but not a bare \\r, which csv readers then take as the end of the row."""
    return {k: v.replace("\r\n", "\n").replace("\r", "\n") if isinstance(v, str) else v for k, v in row.items()}


def save(slug, rows):
    with open(_csv_path(slug), "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(_no_cr(r) for r in rows)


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


# ara screen: decisions recorded one row at a time or as a batch, and a listing for people and for a UI.
# A row id is the row's 1-based position among the data rows of screening.csv (the header is not a row).
LIST_FIELDS = ["id", "doi", "title", "year", "venue", "decision", "reason", "note"]
IMPORT_DECISION_COLUMNS = ("decision", "reason", "note")


def _raw_records(slug):
    """screening.csv as (header text, [(record text, row dict)]); each text is exactly the bytes read, line ending
    included, so rows that are not changed are written back unchanged. A record ends where its quotes balance."""
    p = _csv_path(slug)
    if not os.path.isfile(p):
        raise Problem("run %s has no screening.csv" % slug, "screening starts from the rows that ara search adds",
                      "check the slug (python3 -m ara run status %s), then run: python3 -m ara search \"<phrase>\" "
                      "--run %s --qid Q1" % (slug, slug))
    with open(p, encoding="utf-8", newline="") as f:
        lines = re.findall(r"[^\n]*\n|[^\n]+\Z", f.read())  # only \n ends a line (not U+2028, \x85, \x0b ...)
    texts, cur = [], ""
    for ln in lines:
        cur += ln
        if cur.count('"') % 2 == 0:
            texts.append(cur)
            cur = ""
    if cur:
        texts.append(cur)
    if not texts:
        raise Problem("screening.csv of %s is empty" % slug, "it needs the header %s" % ",".join(COLUMNS),
                      "run python3 -m ara search with --run %s to recreate the rows" % slug)
    header = next(csv.reader([texts[0]]))
    if header != COLUMNS:
        raise Problem("screening.csv of %s has the columns %s" % (slug, ",".join(header)),
                      "ara screen writes only the columns %s" % ",".join(COLUMNS),
                      "restore the header of runs/%s/screening.csv" % slug)
    records = []
    try:
        for t in texts[1:]:
            vals = next(csv.reader([t]), [])
            records.append([t, {c: (vals[i] if i < len(vals) else "") for i, c in enumerate(COLUMNS)}])
        same = [r for _, r in records] == load(slug)
    except csv.Error:
        same = False
    if not same:
        raise Problem("screening.csv of %s cannot be read row by row safely" % slug,
                      "a field holds a bare line break outside quotes, so csv readers and ara screen would count "
                      "different rows and a decision could land on the wrong one; nothing was changed",
                      "find the row with the stray line break (look for a carriage return), quote or remove it, then "
                      "run the command again")
    return texts[0], records


def _row_text(row, ending):
    buf = io.StringIO()
    csv.DictWriter(buf, fieldnames=COLUMNS, lineterminator=ending).writerow(_no_cr(row))
    return buf.getvalue()


def load_records(slug):
    """screening.csv as (header text, [[record text, row]]) for save_records; (None, []) when it is missing or empty."""
    p = _csv_path(slug)
    if not os.path.isfile(p) or os.path.getsize(p) == 0:
        return None, []
    return _raw_records(slug)


def save_records(slug, header, records):
    """Write [[record text or None, row]] atomically: a record with its text is written exactly as it was read, one
    without in save()'s format, so removing rows that were appended gives back the file as it was before."""
    out = [header if header is not None else ",".join(COLUMNS) + "\n"]
    for text, row in records:
        if not out[-1].endswith("\n"):
            out[-1] += "\n"
        out.append(text if text is not None else _row_text(row, "\n"))
    write_atomic(_csv_path(slug), "".join(out), "screening.csv of %s" % slug)


def _find(records, target):
    """(index, None) for a row id or DOI, or (None, problem text)."""
    target = (target or "").strip()
    if re.match(r"^\d+$", target):
        n = int(target)
        if 1 <= n <= len(records):
            return n - 1, None
        return None, "row %s does not exist (rows are 1-%d)" % (target, len(records))
    doi = library.norm_doi(target)
    hits = [i for i, (_, r) in enumerate(records) if doi and library.norm_doi(r["doi"]) == doi]
    if not hits:
        return None, "no row has the DOI %s" % target
    if len(hits) > 1:
        return None, "the DOI %s is on rows %s; give the row id instead" % (target, ", ".join(str(i + 1) for i in hits))
    return hits[0], None


def check_decision(decision, reason, note):
    """The problems of one decision (empty when valid), by the rules that counts() applies."""
    bad = []
    if decision not in DECISIONS:
        return ["decision %r is not one of %s" % (decision, ", ".join(DECISIONS))]
    if reason and reason not in REASON_CODES:
        bad.append("reason %r is not a reason code (%s)" % (reason, ", ".join(REASON_CODES)))
    elif decision == "exclude" and not reason:
        bad.append("exclude needs a reason code (%s)" % ", ".join(REASON_CODES))
    elif decision == "exclude" and reason == "DUPLICATE":
        bad.append("a DUPLICATE is recorded with the decision duplicate, not exclude")
    elif decision == "include" and reason:
        bad.append("include takes no reason code")
    elif decision == "duplicate" and reason not in ("", "DUPLICATE"):
        bad.append("duplicate takes only the reason DUPLICATE")
    if reason == "OTHER" and not note.strip():
        bad.append("the reason OTHER needs a note saying why")
    return bad


def _decision_text(decision, reason, note):
    return "%s%s%s" % (decision or "undecided", " " + reason if reason else "", ", note %r" % note if note else "")


def _confirm_overrides(slug, overrides, line):
    """Problem unless the person at the terminal answers y (provenance's terminal question, as for --author user): an
    override replaces a recorded decision, which is the user's call. line is the command for the user's own terminal."""
    from ara import provenance  # here, not at the top: provenance imports paper, which imports this module
    line = line or "python3 -m ara screen %s decide <row-id> <decision> [--reason CODE] [--note TEXT] --override" % slug
    shown = "\n".join(provenance._CONTROL.sub("", o) for o in overrides)  # a title or note cannot redraw the screen
    ans = provenance._terminal_answer("%s\nChange these recorded screening decisions of run %s? [y/N] " % (shown, slug))
    if ans is None:
        raise Problem("--override needs the user's answer on a terminal, and there is none, so nothing was changed",
                      "only the user may change a recorded screening decision; the assistant runs commands without a "
                      "terminal, so the answer must come from the user",
                      "the user runs it in their own terminal and answers y: %s" % line)
    if ans not in ("y", "Y", "yes", "Yes", "YES"):
        raise Problem("not confirmed, so nothing was changed",
                      "--override replaces %d recorded decision(s); that needs the answer y" % len(overrides),
                      "to change them, run the command again and answer y: %s" % line)


def decide(slug, changes, override=False, line=None):
    """Apply [(where, target, decision, reason, note)] all or nothing. `where` labels a change in Problems (a line of
    an import file, or the command line); target is a row id, a DOI, or a ValueError saying why the line names no row.
    An empty note keeps the row's note. A decided row whose decision, reason or note would change needs override, and
    the user's y on the terminal (line: the command to print for their own terminal when there is none).
    Returns (applied count, override texts). Raises one Problem listing every problem; then nothing is written."""
    header, records = _raw_records(slug)
    bad, plan, seen = [], [], {}
    for where, target, decision, reason, note in changes:
        decision, reason, note = (decision or "").strip(), (reason or "").strip(), (note or "").strip()
        if decision == "duplicate" and not reason:
            reason = "DUPLICATE"
        idx, miss = (None, str(target)) if isinstance(target, ValueError) else _find(records, target)
        row = records[idx][1] if idx is not None else None
        note = note or (row["note"] if row else "")
        errs = ([miss] if miss else []) + check_decision(decision, reason, note)
        if idx is not None and idx in seen:
            errs.append("row %d is already decided by %s" % (idx + 1, seen[idx]))
        if errs:
            bad.append("%s: %s" % (where, "; ".join(errs)))
            continue
        seen[idx] = where
        old = (row["decision"], row["reason_code"], row["note"])
        if row["decision"] and old != (decision, reason, note) and not override:
            bad.append("%s: row %d (%s) is already decided %s; recording %s needs --override"
                       % (where, idx + 1, row["doi"] or row["title"], _decision_text(*old),
                          _decision_text(decision, reason, note)))
            continue
        plan.append((idx, decision, reason, note))
    if bad:
        raise Problem("no screening decision was recorded for %s: %s" % (slug, " | ".join(bad)),
                      "decisions are validated together and written all or nothing, so screening.csv stays countable",
                      "fix the decisions named above (row ids: python3 -m ara screen %s list) and run the command "
                      "again; reason codes: %s (OTHER needs a note)" % (slug, ", ".join(REASON_CODES)))
    overrides = []
    for idx, decision, reason, note in plan:
        text, row = records[idx]
        old = (row["decision"], row["reason_code"], row["note"])
        if row["decision"] and old != (decision, reason, note):
            overrides.append("override row %d (%s): %s -> %s" % (idx + 1, row["doi"] or row["title"],
                                                                 _decision_text(*old),
                                                                 _decision_text(decision, reason, note)))
        new = dict(row, decision=decision, reason_code=reason, note=note)
        if new != row:
            ending = text[len(text.rstrip("\r\n")):] or "\n"
            records[idx] = [_row_text(new, ending), new]
    if overrides:
        _confirm_overrides(slug, overrides, line)
    if plan:
        write_atomic(_csv_path(slug), header + "".join(t for t, _ in records), "screening.csv of %s" % slug)
    return len(plan), overrides


def read_import(path):
    """[(where, target, decision, reason, note)] from a decisions CSV with columns id and/or doi, decision, reason,
    note. Each line names exactly one row, by id or by DOI."""
    fix = "give a CSV with the header id,doi,decision,reason,note (id or doi may be left out), one decision per line"
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            cols = reader.fieldnames or []
            lines = list(reader)
    except (OSError, UnicodeDecodeError, csv.Error) as e:
        raise Problem("cannot read decisions from %s" % path, str(e), fix)
    if "decision" not in cols or not ({"id", "doi"} & set(cols)):
        raise Problem("%s has the columns %s" % (path, ",".join(cols)),
                      "a decisions file needs a decision column and an id or doi column", fix)
    out = []
    for n, r in enumerate(lines, start=2):
        rid, doi = (r.get("id") or "").strip(), (r.get("doi") or "").strip()
        if rid and doi:
            target = ValueError("give the row id or the DOI, not both")
        elif not (rid or doi):
            target = ValueError("no row id or DOI")
        else:
            target = rid or doi
        out.append(("line %d" % n, target, r.get("decision"), r.get("reason"), r.get("note")))
    return out


def _venues(slug):
    """DOI -> venue: the library's journal, else the journal in the run's raw search files."""
    v = {}
    for p in sorted(glob.glob(os.path.join(paths.run_dir(slug), "raw", "*.json"))):
        try:
            with open(p, encoding="utf-8") as f:
                results = json.load(f).get("results") or []
        except (OSError, ValueError, AttributeError):
            continue
        for r in results:
            if isinstance(r, dict) and r.get("doi") and r.get("journal"):
                v.setdefault(library.norm_doi(r["doi"]), r["journal"])
    for rec in library.load():
        if rec.get("doi") and rec.get("journal"):
            v[library.norm_doi(rec["doi"])] = rec["journal"]
    return v


def listing(slug, which=None):
    """[{id, doi, title, year, venue, decision, reason, note}] for ara screen list; which is None, undecided, include
    or exclude."""
    _, records = _raw_records(slug)
    venues = _venues(slug)
    out = []
    for i, (_, r) in enumerate(records, start=1):
        if which == "undecided" and r["decision"] or which in DECISIONS and r["decision"] != which:
            continue
        out.append({"id": i, "doi": r["doi"], "title": r["title"], "year": r["year"],
                    "venue": venues.get(library.norm_doi(r["doi"]), "") if r["doi"] else "",
                    "decision": r["decision"], "reason": r["reason_code"], "note": r["note"]})
    return out
