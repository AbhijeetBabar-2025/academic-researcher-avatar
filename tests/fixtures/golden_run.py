"""The golden run (decision F8): a complete fixture run from intake to export, with no network and no tokens, built on
the integrity and rounds fixtures. `make golden` runs its end-to-end test (tests/py/test_golden_run.py).

  make_exported(slug)   builds it in the current ARA_WORKSPACE (ARA_FIXTURES set) and returns the run folder

Each stage feature is marked passing the way a real run marks it, through scripts/verify-feature.sh, so the process
record shows "passed"; finalize is verified (its --exported form) only after the export, so the record shows it as
"exported now". After the wording pass the run records it per comment (`ara revise wording` from inbox/wording.json:
the first round-2 comment answered in wording, every other one not answered, with NOT_ANSWERED), and before the export
it measures the session (`ara cost <slug> --session` on a copy of the fixture transcript, through ARA_TRANSCRIPT_DIR).
"""
import contextlib
import io
import json
import os
import shutil
import subprocess
import tempfile
from unittest import mock

from ara import cli, finalize, paper, paths, review, wording
from tests.fixtures import rounds
from tests.fixtures.draft import record_all, write_paper
from tests.fixtures.integrity import make_golden, write_raw
from tests.py.test_gate_research import approve

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TRANSCRIPT = os.path.join(ROOT, "tests", "fixtures", "transcript.jsonl")
TITLE_PAGE = {"author": "A. Student", "course": "PSY 101: Research Methods"}
WORDING = ("Future work should follow newcomers over several years.",
           "Future studies should follow newcomers over several years.")
WORDING_NOTE = "Rephrased the future-work sentence."
NOT_ANSWERED = "Needs a new citation, which the content freeze forbids."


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


def _wording_record(slug, d):
    """Write inbox/wording.json: the first round-2 comment id (in role order) answered in wording at the delta's one
    changed paragraph, every other id not answered; the path is returned."""
    with open(os.path.join(d, "review-2", "decision.json"), encoding="utf-8") as f:
        reviews = {r["role"]: r for r in json.load(f)["reviews"]}
    ids = [c["id"] for role in review.ROLES if role in reviews for c in reviews[role]["comments"]]
    changed = [c["after"] for c in wording.paper_delta(slug, 2)[0] if c["kind"] == "changed"]
    if len(changed) != 1 or not ids:
        raise AssertionError("the wording pass of %s changed %r against review-2/paper.md, not one paragraph, or "
                             "round 2 has no comments (%r)" % (slug, changed, ids))
    entries = [{"id": ids[0], "action": "wording", "locations": changed, "text": WORDING_NOTE}]
    entries += [{"id": i, "action": "not-answered", "text": NOT_ANSWERED} for i in ids[1:]]
    path = wording.inbox_path(slug)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"round": 2, "entries": entries}, f)
    return path


def make_exported(slug="my-paper"):
    """Intake through export: draft, cost, round 1 major with response-1, the round-2 packet, round 2 minor, the F2
    wording pass and its record, integrity gate 2, gate revise, the title page, the user's finalize approval, the
    session's token measure and `ara export`."""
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
    _ara("revise", "wording", slug, _wording_record(slug, d))
    _ara("integrity", slug, "--final")
    _ara("gate", "revise", slug)
    _verify(d, "revise")
    with open(os.path.join(d, finalize.TITLE_PAGE), "w", encoding="utf-8") as f:
        json.dump(TITLE_PAGE, f)
    approve(d, "finalize")
    with tempfile.TemporaryDirectory() as tmp:  # ARA_TRANSCRIPT_DIR counts only while ARA_FIXTURES is set, as here
        shutil.copy(TRANSCRIPT, tmp)
        with mock.patch.dict(os.environ, {"ARA_TRANSCRIPT_DIR": tmp}):
            _ara("cost", slug, "--session")
    _ara("export", slug)
    _verify(d, "finalize")
    assert paths.run_dir(slug) == d
    return d
