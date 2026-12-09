"""Decided review rounds for the revise tests, on a golden run (tests/fixtures/integrity.py make_golden) whose
integrity report is written.

  decided(slug, decision, scores=None)   records the five fixture reviews (tests/fixtures/review/) and decides
  responded(slug)                        round 1 decided major, Introduction ¶2 reworded, response-1 recorded
  rereviewed(slug, decision)             records the five fixture reviews in the current round and decides
  finalized(slug)                        responded, round 2 decided minor, then `ara integrity <slug> --final`
"""
import contextlib
import io
import json
import os

from ara import cli, paper, paths, review, revise
from ara.decision import decide
from tests.fixtures.draft import record_all, write_paper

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
    rereviewed(slug, decision, scores)


def rereviewed(slug, decision, scores=None):
    """Record the five fixture reviews in the current round (review.current_round) and decide decision, as decided
    does, without writing the integrity report."""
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


INTRO_2 = "This review asks what that change did to the wellbeing of workers."
INTRO_2_NEW = "This review asks how that change affected the wellbeing of remote workers."


def responded(slug):
    """Round 1 decided major; Introduction ¶2 reworded and recorded; response-1 recorded with journal-fit-1 changed
    at Introduction ¶2 and every other comment declined. Returns the stored response."""
    decided(slug, "major")
    with open(paper.path(slug), encoding="utf-8") as f:
        text = f.read()
    write_paper(slug, text.replace(INTRO_2, INTRO_2_NEW, 1))
    record_all(slug)
    revise.start(slug)
    ids = [c["id"] for r in review.ROLES for c in _stored_review(slug, r)["comments"]]
    entries = [{"id": i, "action": "changed", "locations": ["Introduction ¶2"], "text": "Restated the question."}
               if i == "journal-fit-1" else {"id": i, "action": "declined", "text": "Out of scope for a short review."}
               for i in ids]
    path = os.path.join(paths.run_dir(slug), "inbox", "response-1.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"round": 1, "entries": entries}, f, ensure_ascii=False)
    return revise.respond(slug, path)


def finalized(slug):
    """responded, then round 2 decided minor, then integrity gate 2 (`ara integrity <slug> --final`): gate revise
    passes, with review-2, response-1 and delta-1 and no response-2."""
    responded(slug)
    rereviewed(slug, "minor")
    _quiet("integrity", slug, "--final")


def _stored_review(slug, role):
    with open(os.path.join(paths.run_dir(slug), "review-1", role + ".json"), encoding="utf-8") as f:
        return json.load(f)
