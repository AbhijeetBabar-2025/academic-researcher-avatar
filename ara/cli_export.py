"""The `ara export` command (ara/export.py) and `ara gate finalize --exported` (ara/finalize.py), kept out of
ara/cli.py:

  export <slug>                      after the user's finalize approval: paper-final.md, paper.docx (with Pandoc),
                                     process-record.md and, last, export.json
  gate finalize <slug> --exported    the finalize gate, a current approval, and export.json matching the outputs
"""
import os
import sys

from ara import export, finalize, paths
from ara.adapters import pandoc
from ara.util import report


def add_parsers(sub):
    sub.add_parser("export").add_argument("slug")


def cmd_export(args):
    try:
        manifest = export.run(args.slug)
    except export.Refused as r:
        for p in r.problems:
            report(p)
        print("nothing exported for %s: %d Problem(s) (above)" % (args.slug, len(r.problems)), file=sys.stderr)
        return 1
    d = paths.run_dir(args.slug)
    print("exported %s:" % args.slug)
    for name in list(manifest["files"]) + [export.MANIFEST]:
        print("  %s" % os.path.abspath(os.path.join(d, name)))
    for line in finalize.warnings(args.slug):
        print(line, file=sys.stderr)
    if manifest["format"] == "markdown":
        report(pandoc.missing_problem(args.slug))
    return 0


def cmd_gate_exported(args):
    """`ara gate <name> <slug> --exported`: finalize only, else a usage error (exit 2)."""
    if args.name != "finalize":
        print("--exported applies only to the finalize gate: python3 -m ara gate finalize %s --exported" % args.slug,
              file=sys.stderr)
        return 2
    problems = finalize.gate_exported(args.slug)
    for p in problems:
        report(p)
    for line in finalize.warnings(args.slug):
        print(line, file=sys.stderr)
    if not problems:
        print("gate finalize passed for %s (exported)" % args.slug)
    return 1 if problems else 0
