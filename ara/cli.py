"""python3 -m ara <command>: scholarly search, verified reference library, APA-7 and citation checks.

  search "<query>" [--from YEAR] [--to YEAR] [--limit N] [--out FILE]
  search "<query>" --run SLUG --qid Q1 [--limit N]    prisma SLUG
  add <doi>... [--allow-type]
  apa [<doi>...] [--run SLUG]      cite <doi>... [--run SLUG]   (a/b suffixes for same author and year)
  title <doi> "<title>" | --clear
  verify <file.md>... [--matrix FILE] [--refs-only]
  run new <slug> --topic T [...]     run status <slug>     run repin <slug>
  template <rq-brief|brief|outline|paper> <slug>   copy a template into the run (paper: built from outline.md; never overwrites)
  refs <slug> [--paper]   APA references of the included papers (--paper: only those paper.md cites)
  draft record <slug> <section>... | --all [--author ai|user]   note who wrote a paper.md section
  method <slug>           the method paragraph from run data, then its <!-- ara:method --> marker line
  corpus scan <slug>
  screen <slug> decide <row-id|doi> include|exclude|duplicate [--reason CODE] [--note TEXT] [--override]
  screen <slug> import <file.csv> [--override]   batch decisions (id or doi, decision, reason, note); all or nothing
  screen <slug> list [--undecided|--include|--exclude] [--json]
  quotes check <slug>
  gate <name> <slug>      gate finalize <slug> --exported   (after ara export: export.json matches the outputs)
  export <slug>           after the user's finalize approval: paper-final.md, paper.docx, process-record.md, export.json
  integrity <slug>        the nine integrity checks of paper.md; writes integrity-1.json/.md (exit 1 on FAIL)
  integrity <slug> --final   integrity gate 2 after the final decision: integrity-2.json/.md with regressions
  integrity pairs <slug>  JSON of each linked paragraph and its quotes (what the integrity-checker reads)
  integrity notes <slug> <file>   store the checker's [{location, judgement, note}]; the verdict never changes
  review packet <slug> [--out]   JSON of everything a reviewer may read (intake, paper, outline, matrix, notes);
                          --out writes it to runs/<slug>/inbox/packet.json and prints that path
  review record <slug> <role> <file>   validate a reviewer's JSON and store review-1/<role>.json/.md
  review status <slug> [--json]        which roles are recorded, the stored decision and floor, the folder and packet
  review decide <slug> <file>          check the editor's decision against the floor; write decision.json/.md
  revise start|delta|respond|wording|status <slug> ...   revise rounds: see ara/cli_revise.py
  recheck <slug>          included references against live Crossref (run by stage.sh approve)
  cost <slug> --session | <transcript>...
"""
import argparse
import csv
import datetime
import json
import os
import re
import shlex
import sys

from ara import apa, citecheck, cli_export, cli_revise, corpus, cost, decision, evidence, finalize, gate2, gates, integrity, library, method, outline, paper, paths, provenance, review, run, screening, verify_live
from ara.adapters import http, openalex
from ara.util import Problem, report


def _next_raw(slug, qid):
    d = os.path.join(paths.run_dir(slug), "raw")
    os.makedirs(d, exist_ok=True)
    n = 1
    while os.path.exists(os.path.join(d, "%s-%d.json" % (qid, n))):
        n += 1
    return os.path.join(d, "%s-%d.json" % (qid, n))


def _exists_problem(out):
    return Problem("--out %s already exists" % out,
                   "a raw search file is a record of what was searched, so --out never replaces one",
                   "use --run <slug> --qid Qn (the next free file is chosen for you), or a new --out name")


def _check_out(out):
    """--out must resolve (symlinks and .. followed) to a place under library/raw/ or a run's raw/ folder."""
    real = os.path.realpath(out)
    ws = os.path.realpath(paths.workspace())
    parts = os.path.relpath(real, ws).split(os.sep) if real.startswith(ws + os.sep) else []
    if (len(parts) >= 3 and parts[:2] == ["library", "raw"]) or (len(parts) >= 4 and parts[0] == "runs" and parts[2] == "raw"):
        if os.path.lexists(real):
            raise _exists_problem(out)
        return
    raise Problem("--out %s is outside the raw search folders" % out,
                  "search results may only be saved under workspace/library/raw/ or workspace/runs/<slug>/raw/, so a "
                  "search cannot overwrite the library, a run file or code",
                  "use --out workspace/library/raw/<name>.json, or drop --out; with --run the file is placed for you")


def cmd_search(args):
    if args.out and not args.run:
        _check_out(args.out)
    if args.run:
        manifest = run.load(args.run)
        if args.year_from is None:
            args.year_from = manifest["year_from"]
        if args.year_to is None:
            args.year_to = manifest["year_to"]
        args.out = args.out or _next_raw(args.run, args.qid)
    filters, data = openalex.search(args.query, args.year_from, args.year_to, args.limit)
    results = openalex.results(data)
    for r in results:
        if r["doi"] and r["abstract"]:
            library.write_abstract(r["doi"], r["abstract"])
    today = datetime.date.today().isoformat()
    slug = re.sub(r"[^a-z0-9]+", "-", args.query.lower()).strip("-")[:50]
    out = args.out or os.path.join(paths.raw_dir(), "%s-search-%s.json" % (slug, today))
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    payload = {"source": "fixture" if http.fixture_mode() else "OpenAlex", "query": args.query, "filters": filters, "retrieved": today,
               "total_matches": (data.get("meta") or {}).get("count"), "results": results}
    try:
        # "x" fails if the file appeared (or a symlink was planted) since _check_out ran
        f = open(out, "x" if args.out else "w", encoding="utf-8")
    except FileExistsError:
        raise _exists_problem(out)
    with f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
        f.write("\n")
    rel = os.path.relpath(os.path.abspath(out), paths.root())
    log = paths.search_log_path()
    os.makedirs(os.path.dirname(log), exist_ok=True)
    with open(log, "a", encoding="utf-8") as f:
        f.write(json.dumps({"date": today, "query": args.query, "filters": filters,
                            "total_matches": payload["total_matches"], "returned": len(results),
                            "raw": rel}) + "\n")
    print("%d of %s matches saved to %s" % (len(results), payload["total_matches"], rel))
    if args.run:
        added, skipped = screening.record(args.run, args.qid, results, args.year_from, args.year_to)
        print("screening.csv: %d new rows, %d already recorded for %s" % (added, skipped, args.qid))
    for r in results:
        print("- %s (%s) %s. %s. doi:%s" % (", ".join(r["authors"][:3]), r["year"], r["title"], r["journal"], r["doi"]))
    return 0


def cmd_prisma(args):
    d = screening.prisma(args.slug)
    print("prisma.json written: %d identified, %d duplicates removed, %d screened, %d included" % (
        d["identified"]["search"] + d["identified"]["corpus"], d["duplicates_removed"], d["screened"], d["included"]))
    return 0


def _suffixes(slug):
    """APA a/b suffixes over the run's included papers, or over the whole library without a run."""
    lib = library.load()
    return apa.suffixes(library.lookup(lib, screening.included_dois(slug)) if slug else lib)


def cmd_refs(args):
    dois = screening.included_dois(args.slug)
    if not dois:
        raise Problem("run %s has no included papers" % args.slug, "references are generated from the included rows of screening.csv",
                      "screen the papers, then run: python3 -m ara prisma %s" % args.slug)
    if args.paper:
        records = paper.reference_records(args.slug)
        if not records:
            raise Problem("paper.md of %s cites no included paper" % args.slug,
                          "--paper lists the papers cited in the prose of paper.md, and found none",
                          "cite included papers as (Author, Year) in paper.md, then run this again")
    else:
        sfx = _suffixes(args.slug)
        records = [(r, sfx.get(r["doi"], "")) for r in library.lookup(library.load(), dois)]
    for r, suffix in records:
        print(apa.reference(r, suffix))
    return 0


def cmd_add(args):
    failed = 0
    for raw in args.dois:
        try:
            rec = library.add(raw, allow_types=("any",) if args.allow_type else ())
            print("added %s: %s" % (rec["doi"], apa.citations(rec)[0]))
        except Problem as p:
            report(p)
            failed += 1
    return 1 if failed else 0


def cmd_apa(args):
    sfx = _suffixes(args.run)
    for r in library.lookup(library.load(), args.dois):
        print(apa.reference(r, sfx.get(r["doi"], "")))
    return 0


def cmd_title(args):
    lib = library.by_doi(library.load())
    r = library.lookup(lib, [args.doi])[0]
    if args.clear:
        r["title_override"] = None
    else:
        if not args.text:
            raise Problem("no title given", "title needs the corrected title or --clear",
                          'run: python3 -m ara title %s "<title>"' % r["doi"])
        new = re.sub(r"\s+", " ", args.text).strip()
        if new.lower() != r["title"].lower():
            raise Problem("the new title changes words, not only capitalisation",
                          "the title must stay exactly as published; only capitalisation follows APA",
                          "keep the words of: %s" % r["title"])
        r["title_override"] = new
    library.save(lib)
    print(apa.reference(r))
    return 0


def cmd_cite(args):
    sfx = _suffixes(args.run)
    for r in library.lookup(library.load(), args.dois):
        p, n = apa.citations(r, sfx.get(r["doi"], ""))
        print("%s  |  %s  |  %s" % (p, n, r["doi"]))
    return 0


def cmd_verify(args):
    lib, problems = library.load(), []
    for p in args.files:
        problems += citecheck.verify_file(p, lib, args.matrix, args.refs_only)
    for p in problems:
        report(p)
    if not problems:
        print("verified: %s" % ", ".join(args.files))
    return 1 if problems else 0


def cmd_run(args):
    if args.run_cmd == "new":
        intake = {"topic": args.topic, "angle": args.angle, "instructions": args.instructions,
                  "paper_type": args.paper_type, "words": args.words, "year_from": args.year_from,
                  "year_to": args.year_to, "token_cap": args.token_cap, "drafting": not args.no_drafting}
        intake = {k: v for k, v in intake.items() if v is not None}
        d = run.new(args.slug, intake)
        print("created %s" % os.path.relpath(d, paths.root()))
    elif args.run_cmd == "repin":
        n = run.repin(args.slug)
        print("repinned %s: %d stage verification%s rewritten to the pinned gate command" % (args.slug, n, "" if n == 1 else "s"))
    else:
        print("\n".join(run.status(args.slug)))
    return 0


def cmd_template(args):
    target = run.template(args.slug, args.name)
    print("wrote %s: fill every section" % os.path.relpath(target, paths.root()))
    return 0


def cmd_draft(args):
    if args.all:
        if not os.path.isfile(outline.path(args.slug)):
            raise Problem("run %s has no outline.md" % args.slug, "--all records every outline section",
                          "name the sections instead: python3 -m ara draft record %s <section>..." % args.slug)
        names = [s.name for s in outline.read(args.slug).sections]
    else:
        names = args.sections
    before = provenance.latest_authors(args.slug)
    if args.all and args.author == "ai":
        theirs = [n for n in names if before.get(paper.norm(n)) == "user"]
        if theirs:
            raise Problem("--all would record %s as ai, but the user wrote their last recorded version"
                          % ", ".join(theirs),
                          "--all must not relabel who wrote a section; a section changes author only when it is named",
                          "name the sections instead: python3 -m ara draft record %s <section>...; name a section the "
                          "user wrote only if the user asked the AI to rewrite it" % args.slug)
    lines = provenance.record_many(args.slug, names, args.author)
    for ln in lines:
        was = before.get(paper.norm(ln["section"]))
        print("recorded %s by %s: %d words, sha256 %s%s" % (ln["section"], ln["author"], ln["words"], ln["sha256"][:12],
                                                         "" if was in (None, ln["author"]) else
                                                         " (its last recorded version was by the %s)" % was))
    return 0


def cmd_corpus(args):
    new, skipped, texts, removed, replaced, lines = corpus.scan(args.slug)
    print("corpus scan %s: %d new rows, %d PDFs already recorded, %d text files written to sources/, %d earlier rows "
          "removed, %d earlier rows replaced" % (args.slug, new, skipped, texts, removed, replaced))
    for line in lines:
        print(line)
    return 0


def _print_applied(slug, n, overrides):
    for o in overrides:
        print(o)
    print("screening.csv of %s: %d decision%s recorded%s; undecided rows left: %d" % (
        slug, n, "" if n == 1 else "s", " (%d changed with --override)" % len(overrides) if overrides else "",
        len(screening.listing(slug, "undecided"))))


def _own_terminal_line(*words):
    """The exact command for the user to run in their own terminal, with the workspace pinned when one is set."""
    ws = os.environ.get("ARA_WORKSPACE")
    line = " ".join(shlex.quote(w) for w in ("python3", "-m", "ara") + words)
    return "ARA_WORKSPACE=%s %s" % (shlex.quote(os.path.abspath(ws)), line) if ws else line


def cmd_screen(args):
    if args.screen_cmd == "decide":
        words = ["screen", args.slug, "decide", args.target, args.decision]
        words += (["--reason", args.reason] if args.reason else []) + (["--note", args.note] if args.note else [])
        n, overrides = screening.decide(args.slug, [("command line", args.target, args.decision, args.reason, args.note)],
                                        args.override, _own_terminal_line(*(words + ["--override"])))
        _print_applied(args.slug, n, overrides)
        if args.decision == "include":
            print("next: python3 -m ara add <doi> for each included paper, then python3 -m ara prisma %s" % args.slug)
        return 0
    if args.screen_cmd == "import":
        n, overrides = screening.decide(args.slug, screening.read_import(args.file), args.override,
                                        _own_terminal_line("screen", args.slug, "import", os.path.abspath(args.file),
                                                           "--override"))
        _print_applied(args.slug, n, overrides)
        return 0
    rows = screening.listing(args.slug, args.which)
    if args.json:
        print(json.dumps(rows, indent=2, ensure_ascii=False))
        return 0
    print("%4s  %-9s  %-23s  %-4s  %-30s  %s" % ("id", "decision", "reason", "year", "doi", "title"))
    for r in rows:
        print("%4d  %-9s  %-23s  %-4s  %-30s  %s" % (r["id"], r["decision"] or "-", r["reason"] or "-", r["year"],
                                                    r["doi"], r["title"][:70]))
    print("%d row%s" % (len(rows), "" if len(rows) == 1 else "s"))
    return 0


def cmd_quotes(args):
    problems = evidence.check_quotes(args.slug)
    for p in problems:
        report(p)
    if not problems:
        with open(os.path.join(paths.run_dir(args.slug), "quotes.csv"), encoding="utf-8", newline="") as f:
            n = max(0, sum(1 for _ in csv.reader(f)) - 1)
        print("quotes ok: %d quote%s in %s found in the stored source text" % (n, "" if n == 1 else "s", args.slug))
    return 1 if problems else 0


def cmd_gate(args):
    if args.name not in gates.gate_names():
        print("unknown gate %r; valid gates: %s" % (args.name, ", ".join(gates.gate_names())), file=sys.stderr)
        return 2
    if args.exported:
        return cli_export.cmd_gate_exported(args)
    problems = gates.run_gate(args.name, args.slug)
    for p in problems:
        report(p)
    warnings = {"plan": gates.plan_warnings, "draft": gates.draft_warnings, "finalize": finalize.warnings}.get(args.name)
    if warnings:
        for line in warnings(args.slug):
            print(line, file=sys.stderr)
    if not problems:
        print("gate %s passed for %s" % (args.name, args.slug))
    return 1 if problems else 0


def cmd_integrity(args):
    if args.words[0] == "pairs":
        print(json.dumps(integrity.pairs(args.words[1]), indent=2, ensure_ascii=False))
        return 0
    if args.words[0] == "notes":
        slug, path = args.words[1:]
        closed = gate2.gate1_closed(slug)
        if closed:
            raise closed
        try:
            with open(path, encoding="utf-8") as f:
                notes = json.load(f)
        except (OSError, ValueError) as e:
            raise Problem("cannot read checker notes from %s" % path, str(e),
                          "write the checker's JSON list to that file, then run this again")
        stored = integrity.store_notes(slug, notes)
        print("stored %d checker note(s) in %s of %s; the verdict is unchanged" % (len(stored), integrity.REPORT, slug))
        return 0
    args.slug = args.words[0]
    if args.final:
        problems, rep = gate2.final(args.slug)
        for p in problems:
            report(p)
        if problems:
            print("no integrity-2 report for %s: %d Problem(s) (above); fix them first" % (args.slug, len(problems)),
                  file=sys.stderr)
            return 1
        return _print_integrity(args.slug, rep, 2)
    closed = gate2.gate1_closed(args.slug)
    if closed:
        raise closed
    draft = gates.gate_draft(args.slug)
    blocking = [p for p in draft if not integrity.is_gap_problem(p)]
    if blocking:
        for p in blocking:
            report(Problem("draft gate: " + p.what, p.why, p.fix))
        print("no integrity report for %s: the draft gate has %d Problem(s) (above); fix them first"
              % (args.slug, len(blocking)), file=sys.stderr)
        return 1
    rep = integrity.with_draft_problems(integrity.run_checks(args.slug), draft)
    integrity.write(args.slug, rep)
    return _print_integrity(args.slug, rep, 1)


def _print_integrity(slug, rep, n):
    """Print the gate-n report rep of slug; 0 on PASS, else 1 (with the STOP line after 3 FAILs in a row)."""
    print("integrity %s for %s" % (rep["verdict"], slug))
    for c in rep["checks"]:
        print("  %-18s passed %d  failed %d" % (c["id"], c["passed"], c["failed"]))
    for f in rep["failures"]:
        print("- %s %s: %s\n  WHY: %s\n  FIX: %s" % (f["check"], f["location"], f["what"], f["why"], f["fix"]))
    if n == 2:
        print("regressions since gate 1: %s" % (", ".join(rep["regressions"]) or "none"))
    print("report: %s" % os.path.join(paths.run_dir(slug), integrity.names(n)[1]))
    if rep["verdict"] == "PASS":
        return 0
    if integrity.failures_in_a_row(slug, n) >= integrity.STOP_AFTER:
        print(integrity.stop_line(slug, n))
    return 1


def cmd_review(args):
    if args.review_cmd == "packet":
        if args.out:
            print(review.write_packet(args.slug))
        else:
            print(json.dumps(review.packet(args.slug), ensure_ascii=False, indent=2))
        return 0
    if args.review_cmd == "record":
        try:
            stored = review.record(args.slug, args.role, args.file)
        except review.Refused as p:
            report(p)
            if review.rejects(args.slug, args.role) >= review.STOP_AFTER:
                print(review.stop_line(args.role))
            return 1
        print("recorded %s review of %s: %d comment(s) (%s), in %s" % (
            args.role, args.slug, len(stored["comments"]),
            ", ".join(c["id"] for c in stored["comments"]) or "none",
            os.path.join(review.review_dir(args.slug), args.role + ".md")))
        return 0
    if args.review_cmd == "decide":
        d = decision.decide(args.slug, args.file)
        print("decision %s (floor: %s) for %s, in %s" % (d["decision"], d["floor"], args.slug,
                                                         os.path.join(review.review_dir(args.slug), "decision.md")))
        return 0
    st = review.status(args.slug)
    if args.json:
        print(json.dumps(st, ensure_ascii=False))
        return 0
    print("round: %d of %d" % (st["round"], review.MAX_ROUNDS))
    for role in review.ROLES:
        print("%-16s %s" % (role, st["roles"][role]))
    print("decision: %s (floor: %s)" % (st["decision"] or "none", st["floor"] or "none"))
    print("folder: %s" % st["dir"])
    print("packet: %s" % st["packet"])
    return 0


def cmd_recheck(args):
    problems = verify_live.recheck(args.slug)
    for p in problems:
        report(p)
    if not problems:
        n = len(screening.included_dois(args.slug))
        print("recheck ok: %d included reference%s of %s match live Crossref" % (n, "" if n == 1 else "s", args.slug))
    return 1 if problems else 0


def cmd_cost(args):
    return cost.check(args.slug, [cost.accepted(t, args.slug)
                                  for t in ([cost.session_transcript(args.slug)] if args.session else args.transcripts)])


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ara", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search")
    s.add_argument("query")
    s.add_argument("--from", dest="year_from", type=int)
    s.add_argument("--to", dest="year_to", type=int)
    s.add_argument("--limit", type=int, default=25)
    s.add_argument("--out")
    s.add_argument("--run")
    s.add_argument("--qid")
    pr = sub.add_parser("prisma")
    pr.add_argument("slug")
    rf = sub.add_parser("refs")
    rf.add_argument("slug")
    rf.add_argument("--paper", action="store_true")
    a = sub.add_parser("add")
    a.add_argument("dois", nargs="+")
    a.add_argument("--allow-type", action="store_true")
    t = sub.add_parser("title")
    t.add_argument("doi")
    t.add_argument("text", nargs="?")
    t.add_argument("--clear", action="store_true")
    for name in ("apa", "cite"):
        sp = sub.add_parser(name)
        sp.add_argument("dois", nargs="*")
        sp.add_argument("--run")
    v = sub.add_parser("verify")
    v.add_argument("files", nargs="+")
    v.add_argument("--matrix")
    v.add_argument("--refs-only", action="store_true")
    r = sub.add_parser("run")
    rsub = r.add_subparsers(dest="run_cmd", required=True)
    rn = rsub.add_parser("new")
    rn.add_argument("slug")
    rn.add_argument("--topic", required=True)
    rn.add_argument("--angle")
    rn.add_argument("--instructions")
    rn.add_argument("--paper-type", dest="paper_type", choices=run.PAPER_TYPES)
    rn.add_argument("--words", type=int)
    rn.add_argument("--from", dest="year_from", type=int)
    rn.add_argument("--to", dest="year_to", type=int)
    rn.add_argument("--token-cap", dest="token_cap", type=int)
    rn.add_argument("--no-drafting", action="store_true")
    rsub.add_parser("status").add_argument("slug")
    rsub.add_parser("repin").add_argument("slug")
    tp = sub.add_parser("template")
    tp.add_argument("name", choices=run.TEMPLATES + run.GENERATED)
    tp.add_argument("slug")
    dr = sub.add_parser("draft")
    dsub = dr.add_subparsers(dest="draft_cmd", required=True)
    dc = dsub.add_parser("record")
    dc.add_argument("slug")
    dc.add_argument("sections", nargs="*")
    dc.add_argument("--author", choices=provenance.AUTHORS, default="ai")
    dc.add_argument("--all", action="store_true")
    co = sub.add_parser("corpus")
    csub = co.add_subparsers(dest="corpus_cmd", required=True)
    csub.add_parser("scan").add_argument("slug")
    sc = sub.add_parser("screen")
    sc.add_argument("slug")
    scsub = sc.add_subparsers(dest="screen_cmd", required=True)
    sd = scsub.add_parser("decide")
    sd.add_argument("target", metavar="row-id|doi")
    sd.add_argument("decision", choices=screening.DECISIONS)
    sd.add_argument("--reason", default="", metavar="CODE")
    sd.add_argument("--note", default="")
    sd.add_argument("--override", action="store_true")
    si = scsub.add_parser("import")
    si.add_argument("file")
    si.add_argument("--override", action="store_true")
    sl = scsub.add_parser("list")
    which = sl.add_mutually_exclusive_group()
    for w in ("undecided", "include", "exclude"):
        which.add_argument("--" + w, dest="which", action="store_const", const=w)
    sl.add_argument("--json", action="store_true")
    qu = sub.add_parser("quotes")
    qsub = qu.add_subparsers(dest="quotes_cmd", required=True)
    qsub.add_parser("check").add_argument("slug")
    g = sub.add_parser("gate")
    g.add_argument("name")
    g.add_argument("slug")
    g.add_argument("--exported", action="store_true")
    it = sub.add_parser("integrity", usage="ara integrity <slug> [--final] | pairs <slug> | notes <slug> <file>")
    it.add_argument("words", nargs="+", metavar="args")
    it.add_argument("--final", action="store_true")
    rv = sub.add_parser("review")
    rvsub = rv.add_subparsers(dest="review_cmd", required=True)
    rp = rvsub.add_parser("packet")
    rp.add_argument("slug")
    rp.add_argument("--out", action="store_true")
    rr = rvsub.add_parser("record")
    rr.add_argument("slug")
    rr.add_argument("role", choices=review.ROLES)
    rr.add_argument("file")
    rs = rvsub.add_parser("status")
    rs.add_argument("slug")
    rs.add_argument("--json", action="store_true")
    rd = rvsub.add_parser("decide")
    rd.add_argument("slug")
    rd.add_argument("file")
    cli_revise.add_parsers(sub)
    cli_export.add_parsers(sub)
    sub.add_parser("recheck").add_argument("slug")
    sub.add_parser("method").add_argument("slug")
    c = sub.add_parser("cost", usage="ara cost <slug> --session | ara cost <slug> <transcript>...")
    c.add_argument("slug")
    c.add_argument("transcripts", nargs="*")
    c.add_argument("--session", action="store_true")
    args = ap.parse_args(argv)
    if args.cmd == "search":
        if args.run and not re.match(r"^Q\d+$", args.qid or ""):
            ap.error("--qid Q1 (Q followed by digits) is required with --run")
        if args.qid and not args.run:
            ap.error("--qid only applies with --run <slug>")
        if args.run and args.out:
            ap.error("--out cannot be combined with --run (raw files go to runs/<slug>/raw/)")
    if args.cmd == "integrity" and len(args.words) != {"pairs": 2, "notes": 3}.get(args.words[0], 1):
        ap.error("integrity takes <slug>, pairs <slug>, or notes <slug> <file>")
    if args.cmd == "integrity" and args.final and args.words[0] in ("pairs", "notes"):
        ap.error("--final only applies to integrity <slug>")
    if args.cmd == "draft" and bool(args.all) == bool(args.sections):
        ap.error("give one or more section names, or --all (not both)")
    if args.cmd == "cost" and bool(args.session) == bool(args.transcripts):
        c.error("give --session or one or more transcript paths (not both)")
    try:
        return {"search": cmd_search, "prisma": cmd_prisma, "refs": cmd_refs, "add": cmd_add, "apa": cmd_apa, "cite": cmd_cite,
                "title": cmd_title, "verify": cmd_verify, "run": cmd_run, "template": cmd_template, "draft": cmd_draft, "corpus": cmd_corpus, "screen": cmd_screen, "quotes": cmd_quotes, "gate": cmd_gate,
                "integrity": cmd_integrity, "review": cmd_review, "revise": cli_revise.cmd_revise, "export": cli_export.cmd_export, "recheck": cmd_recheck, "cost": cmd_cost,
                "method": lambda a: method.print_paragraph(a.slug)}[args.cmd](args)
    except Problem as p:
        report(p)
        return 1
