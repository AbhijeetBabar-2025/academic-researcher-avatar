"""The `ara revise` commands (ara/revise.py), kept out of ara/cli.py:

  revise start <slug> [--json]      check the decided round and keep review-1/paper.md; list the comment ids to answer
  revise delta <slug> [--json]      the paragraph delta of paper.md against review-1/paper.md (nothing is written)
  revise respond <slug> <file>      validate the response JSON; write response-1.md/.json and delta-1.md/.json
  revise wording <slug> <file>      after the final decision (round 1 accept, round 2 accept or minor): validate the
                                    wording record; write response-final.json
  revise status <slug> [--json]     the round, its decision, the loops, the next step and command, and the paths; read
                                    from files alone, so a new session can resume
"""
import json
import os

from ara import delta, paths, review, revise, wording


def add_parsers(sub):
    rv = sub.add_parser("revise")
    rsub = rv.add_subparsers(dest="revise_cmd", required=True)
    for name in ("start", "delta", "status"):
        p = rsub.add_parser(name)
        p.add_argument("slug")
        p.add_argument("--json", action="store_true")
    for name in ("respond", "wording"):
        rr = rsub.add_parser(name)
        rr.add_argument("slug")
        rr.add_argument("file")


def _command(slug, st):
    """The command line for state st's next step."""
    nxt = st["next"]
    if nxt == "review":
        return ("python3 -m ara review packet %s --out, run the five reviewers on it, record each (python3 -m ara "
                "review record %s <role> <file>), then the editor: python3 -m ara review decide %s <file>"
                % (slug, slug, slug))
    if nxt == "start":
        return "python3 -m ara revise start %s" % slug
    if nxt == "respond":
        return "python3 -m ara revise respond %s %s" % (slug, st["paths"]["inbox"])
    if nxt == "integrity-2":
        return "python3 -m ara integrity %s --final" % slug
    if nxt == "done":
        return "none: integrity gate 2 passed; check the stage with python3 -m ara gate revise %s" % slug
    return "none: the editor rejected the paper; tell the user the reasons in %s" % os.path.join(
        st["paths"]["review_dir"], "decision.md")


def cmd_revise(args):
    if args.revise_cmd == "status":
        st = revise.state(args.slug)
        if args.json:
            print(json.dumps(st, ensure_ascii=False))
            return 0
        loops = st["loops"]
        print("round: %d of %d (decision: %s)" % (st["round"], review.MAX_ROUNDS, st["decision"] or "none"))
        print("loops: %d of %d revisions%s" % (loops["revisions"], review.MAX_ROUNDS,
                                              ", content frozen" if loops["frozen"] else ""))
        for k, v in st["paths"].items():
            print("%s: %s" % (k.replace("_", " "), v))
        print("next: %s" % _command(args.slug, st))
        return 0
    if args.revise_cmd == "start":
        st = revise.start(args.slug)
        if args.json:
            print(json.dumps(st, ensure_ascii=False))
            return 0
        print("revise round %d of %s: the editor decided %s" % (st["round"], args.slug, st["decision"]))
        if st["replaced"]:
            print("WARNING review-%d/paper.md differed from the paper the round-%d decision judged and was replaced "
                  "from paper.md (still the decided paper): a file under review-*/ was changed outside ara; tell the "
                  "user" % (st["round"], st["round"]))
        print("reviewed copy: %s%s" % (st["snapshot"], " (restored from paper.md)" if st["restored"] else ""))
        print("comments to answer (%d): %s" % (len(st["comments"]), ", ".join(st["comments"]) or "none"))
        if st["round"] >= review.MAX_ROUNDS:
            print("frozen: %s" % delta.FREEZE_FIX)
        print("response: %s" % st["inbox"])
        print("next: revise paper.md, record each edited section (python3 -m ara draft record %s \"<section>\"), "
              "save the response there, then run: python3 -m ara revise respond %s %s"
              % (args.slug, args.slug, st["inbox"]))
        return 0
    if args.revise_cmd == "delta":
        d = revise.preview(args.slug)
        print(json.dumps(d, ensure_ascii=False, indent=2) if args.json else delta.markdown(d), end="\n" if args.json
              else "")
        return 0
    if args.revise_cmd == "wording":
        stored = wording.record(args.slug, args.file)
        actions = [e["action"] for e in stored["entries"]]
        print("recorded response-final of %s: %d changed in wording, %d not answered; file: %s" % (
            args.slug, actions.count("wording"), actions.count("not-answered"),
            os.path.abspath(os.path.join(paths.run_dir(args.slug), wording.NAME))))
        return 0
    stored = revise.respond(args.slug, args.file)
    n = stored["round"]
    actions = [e["action"] for e in stored["entries"]]
    d = paths.run_dir(args.slug)
    print("recorded response-%d of %s: %d changed, %d declined; files: %s" % (
        n, args.slug, actions.count("changed"), actions.count("declined"),
        ", ".join(os.path.join(d, "%s-%d.%s" % (k, n, x)) for k in ("response", "delta") for x in ("md", "json"))))
    return 0
