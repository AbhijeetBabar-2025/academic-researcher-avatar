"""The `ara revise` commands (ara/revise.py), kept out of ara/cli.py:

  revise start <slug> [--json]      check the decided round and keep review-1/paper.md; list the comment ids to answer
  revise delta <slug> [--json]      the paragraph delta of paper.md against review-1/paper.md (nothing is written)
  revise respond <slug> <file>      validate the response JSON; write response-1.md/.json and delta-1.md/.json
"""
import json
import os

from ara import delta, paths, revise


def add_parsers(sub):
    rv = sub.add_parser("revise")
    rsub = rv.add_subparsers(dest="revise_cmd", required=True)
    for name in ("start", "delta"):
        p = rsub.add_parser(name)
        p.add_argument("slug")
        p.add_argument("--json", action="store_true")
    rr = rsub.add_parser("respond")
    rr.add_argument("slug")
    rr.add_argument("file")


def cmd_revise(args):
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
    stored = revise.respond(args.slug, args.file)
    n = stored["round"]
    actions = [e["action"] for e in stored["entries"]]
    d = paths.run_dir(args.slug)
    print("recorded response-%d of %s: %d changed, %d declined; files: %s" % (
        n, args.slug, actions.count("changed"), actions.count("declined"),
        ", ".join(os.path.join(d, "%s-%d.%s" % (k, n, x)) for k in ("response", "delta") for x in ("md", "json"))))
    return 0
