"""The golden run (decision F8): a complete fixture run from intake to export, with no network and no tokens, built on
the integrity and rounds fixtures. `make golden` runs its end-to-end test (tests/py/test_golden_run.py).

  make_exported(slug)   builds it in the current ARA_WORKSPACE (ARA_FIXTURES set) and returns the run folder

Each stage feature is marked passing the way a real run marks it, through scripts/verify-feature.sh, so the process
record shows "passed"; finalize is verified (its --exported form) only after the export, so the record cannot show it.
"""
import contextlib
import io
import json
import os
import subprocess

from ara import cli, finalize, paper, paths
from tests.fixtures import rounds
from tests.fixtures.draft import record_all, write_paper
from tests.fixtures.integrity import make_golden, write_raw
from tests.py.test_gate_research import approve

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TRANSCRIPT = os.path.join(ROOT, "tests", "fixtures", "transcript.jsonl")
TITLE_PAGE = {"author": "A. Student", "course": "PSY 101: Research Methods"}
WORDING = ("Future work should follow newcomers over several years.",
           "Future studies should follow newcomers over several years.")


def _ara(*argv):
    """`python3 -m ara <argv>` in process; AssertionError unless it exits 0."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(list(argv))
    if code:
        raise AssertionError("ara %s exited %s: %s%s" % (" ".join(argv), code, out.getvalue(), err.getvalue()))
    return out.getvalue()


def _verify(d, *stages):
    """Mark each stage feature passing with scripts/verify-feature.sh, which runs the run's pinned gate command."""
    for stage in stages:
        p = subprocess.run(["bash", os.path.join(ROOT, "scripts", "verify-feature.sh"),
                            os.path.join(d, "feature_list.json"), "stage-" + stage],
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, universal_newlines=True)
        if p.returncode:
            raise AssertionError("verify-feature.sh stage-%s exited %d: %s" % (stage, p.returncode, p.stdout))


def make_exported(slug="my-paper"):
    """Intake through export: draft, cost, round 1 major with response-1, the round-2 packet, round 2 minor, the F2
    wording pass, integrity gate 2, gate revise, the title page, the user's finalize approval and `ara export`."""
    d = make_golden(slug)
    write_raw(d, "Q1-1", "one")  # the golden screening.csv has its search rows under Q1; method.facts needs raw/
    _verify(d, "intake", "research", "plan", "draft")
    _ara("cost", slug, TRANSCRIPT)
    rounds.responded(slug)
    _verify(d, "integrity", "review")
    _ara("review", "packet", slug, "--out")
    rounds.rereviewed(slug, "minor")
    with open(paper.path(slug), encoding="utf-8") as f:
        text = f.read()
    if text.count(WORDING[0]) != 1:
        raise AssertionError("paper.md of %s has %d copies of the wording-pass sentence, not 1"
                             % (slug, text.count(WORDING[0])))
    write_paper(slug, text.replace(*WORDING))
    record_all(slug)
    _ara("integrity", slug, "--final")
    _ara("gate", "revise", slug)
    _verify(d, "revise")
    with open(os.path.join(d, finalize.TITLE_PAGE), "w", encoding="utf-8") as f:
        json.dump(TITLE_PAGE, f)
    approve(d, "finalize")
    _ara("export", slug)
    _verify(d, "finalize")
    assert paths.run_dir(slug) == d
    return d
