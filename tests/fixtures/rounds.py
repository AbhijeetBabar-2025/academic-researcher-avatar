"""Decided review rounds for the revise tests, on a golden run (tests/fixtures/integrity.py make_golden) whose
integrity report is written.

  decided(slug, decision, scores=None)   records the five fixture reviews (tests/fixtures/review/) and decides
"""
import contextlib
import io
import json
import os

from ara import cli, paths, review
from ara.decision import decide

FIXTURES = os.path.join(os.path.dirname(__file__), "review")
RATIONALE = {"accept": "All five reviewers are satisfied.",
             "minor": "Minor: answer r1-1, r1-2 and devils-advocate-1.",
             "major": "Major: r1-1 shows the search is not reported; devils-advocate-1 needs an answer.",
             "reject": "Reject: r1-1 shows the search cannot be reproduced."}


def _quiet(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(list(argv))
    if code:
        raise AssertionError("ara %s failed: %s" % (" ".join(argv), err.getvalue()))


def decided(slug, decision, scores=None):
    """Write the integrity report, record the five fixture reviews and decide decision with RATIONALE. For major and
    reject, r1 search_method is 1 (a major floor); for accept, the reviews have no comments and every score is 4.
    scores maps a role to {criterion: score} overrides, applied last."""
    _quiet("integrity", slug)
    inbox = os.path.join(paths.run_dir(slug), "inbox")
    os.makedirs(inbox, exist_ok=True)
    for role in review.ROLES:
        with open(os.path.join(FIXTURES, role + ".json"), encoding="utf-8") as f:
            data = json.load(f)
        if decision in ("major", "reject") and role == "r1":
            data["scores"]["search_method"] = 1
        if decision == "accept":
            data["comments"] = []
            data["scores"] = {c: 4 for c in data["scores"]}
        data["scores"].update((scores or {}).get(role, {}))
        path = os.path.join(inbox, role + ".json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        review.record(slug, role, path)
    path = os.path.join(inbox, "editor.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"decision": decision, "rationale": RATIONALE[decision]}, f)
    decide(slug, path)
