import hashlib
import json
import os
import unittest
from unittest import mock

from ara import decided, decision, gates, integrity, paper, review, revise
from ara.util import Problem
from tests.fixtures import rounds
from tests.fixtures.draft import record_all, write_paper
from tests.py.test_review import SLUG, ReviewCase


class DecisionTest(ReviewCase):
    def test_golden_round_floor_is_minor(self):
        self.record_round()
        reviews = [self.stored(r) for r in review.ROLES]
        floor, reasons = decision.decision_floor(reviews)
        self.assertEqual(floor, "minor")
        self.assertIn("r1 left 3 comments", reasons)
        self.assertIn("journal-fit left 1 comment", reasons)
        self.assertIn("journal-fit contribution scored 3", reasons)

    def test_decide_refuses_accept_over_minor_floor(self):
        self.record_round()
        p = self.decide_refused("accept", "Fine as it is.")
        self.assertIn("minor", p.what)
        self.assertIn("r1 left 3 comments", p.what + p.why)

    def test_decide_refuses_reject_over_minor_floor(self):
        self.record_round()
        p = self.decide_refused("reject")
        self.assertIn("reject", p.what)
        self.assertIn("major", p.what + p.why)

    def test_decide_allows_major_over_minor_floor(self):
        self.record_round()
        with open(paper.path(SLUG), "rb") as f:
            sha = hashlib.sha256(f.read()).hexdigest()
        out = self.decide("major", "Major: r1-1 and devils-advocate-1 need new evidence.")
        with open(os.path.join(self.rdir, "decision.json"), encoding="utf-8") as f:
            stored = json.load(f)
        self.assertEqual(stored, out)
        self.assertEqual(list(stored), ["round", "decision", "ts", "paper_sha256", "floor", "floor_reasons", "reviews",
                                        "rationale"])
        self.assertEqual((stored["round"], stored["decision"], stored["floor"]), (1, "major", "minor"))
        self.assertEqual(stored["paper_sha256"], sha)
        self.assertEqual(stored["reviews"], [self.stored(r) for r in review.ROLES])
        self.assertIn("r1 left 3 comments", stored["floor_reasons"])
        self.assertEqual(stored["rationale"], "Major: r1-1 and devils-advocate-1 need new evidence.")
        self.assertEqual((review.status(SLUG)["decision"], review.status(SLUG)["floor"]), ("major", "minor"))
        with open(os.path.join(self.rdir, "decision.md"), encoding="utf-8") as f:
            md = f.read()
        self.assertIn("major", md.splitlines()[0])
        self.assertIn("- r1 left 3 comments", md)
        self.assertIn("Major: r1-1 and devils-advocate-1 need new evidence.", md)
        self.assertIn("| r1 | search_method | 3 |", md)
        self.assertIn("| devils-advocate | overreach | 3 |", md)
        self.assertLess(md.index("r1 left 3 comments"), md.index("Major: r1-1"))
        self.assertLess(md.index("Major: r1-1"), md.index("| r1 | search_method"))

    def test_decide_minor_on_the_floor(self):
        self.record_round()
        self.assertEqual(self.decide("minor")["decision"], "minor")

    def test_decide_refuses_rationale_without_comment_id(self):
        self.record_round()
        p = self.decide_refused("minor", "Several small fixes are needed.")
        self.assertIn("comment id", p.what)
        self.decide_refused("minor", "Fix r1-9 first.")  # no such comment
        self.decide_refused("minor", "Fix xr1-1 and r1-1x first.")  # not whole tokens
        self.assertEqual(self.decide("minor", "Fix r1-3.")["decision"], "minor")

    def test_accept_needs_no_comment_id(self):
        def clean(role, data):
            data["comments"] = []
            data["scores"] = {c: 4 for c in data["scores"]}
        self.record_round(clean)
        out = self.decide("accept", "All five reviewers are satisfied.")
        self.assertEqual((out["decision"], out["floor"], out["floor_reasons"]), ("accept", "accept", []))

    def test_decide_refuses_bad_editor_json(self):
        self.record_round()
        self.decide_refused(None, raw="not json")
        self.decide_refused(None, raw=json.dumps({"decision": "minor", "rationale": "r1-1", "extra": 1}))
        self.assertIn("decision", self.decide_refused("revise", "r1-1").what)
        self.assertIn("rationale", self.decide_refused("minor", "  ").what)
        self.assertIn("3001", self.decide_refused("minor", "r1-1 " + "a" * 2996).what)
        self.assertIn("rationale", self.decide_refused(None, raw=json.dumps({"decision": "minor",
                                                                             "rationale": ["r1-1"]})).what)

    def test_decide_refuses_missing_roles(self):
        for role in ("journal-fit", "r1", "r2"):
            self.record(role)
        p = self.decide_refused("minor")
        self.assertIn("r3", p.what)
        self.assertIn("devils-advocate", p.what)

    def test_decide_refuses_stale_reviews(self):
        self.record_round()
        self.edit_paper()
        p = self.decide_refused("minor")
        self.assertIn("stale", p.what)
        self.assertIn("record", p.fix)

    def test_decide_refuses_reject_unless_floor_major_and_allows_it_then(self):
        self.record_round(lambda role, d: d["scores"].update(search_method=1) if role == "r1" else None)
        out = self.decide("reject", "Reject: r1-1 shows the search cannot be reproduced.")
        self.assertEqual((out["decision"], out["floor"]), ("reject", "major"))
        self.assertEqual(out["floor_reasons"], ["r1 search_method scored 1"])
        self.assertEqual(decision.gate(SLUG), [])  # a valid reject completes the round

    def test_tab_and_cr_become_spaces_in_markdown(self):
        self.record_round()
        self.decide("minor", "Fix r1-1: a\tb\rc\x1bd")
        with open(os.path.join(self.rdir, "decision.md"), encoding="utf-8", newline="") as f:
            md = f.read()
        self.assertIn("Fix r1-1: a b cd", md)
        self.assertNotIn("\x1b", md)

    def test_reject_ends_the_run(self):
        self.record_round(lambda role, d: d["scores"].update(search_method=1) if role == "r1" else None)
        self.write_decision({"decision": "reject"})  # not a valid decision.json: it ends nothing
        self.assertIsNone(decided.rejected(SLUG))
        self.decide("major", "Major: r1-1 first.")
        self.assertIsNone(decided.rejected(SLUG))
        os.remove(os.path.join(self.rdir, "decision.json"))  # a decided round is closed: undecide it by hand here
        self.decide("reject", "Reject: r1-1 shows the search cannot be reproduced.")
        with open(os.path.join(self.rdir, "rejects.jsonl"), "rb") as f:
            log = f.read()
        for stage in ("revise", "finalize"):
            problems = gates.run_gate(stage, SLUG)
            self.assertEqual(len(problems), 1, [p.what for p in problems])
            self.assertIn("ended", problems[0].what)
            self.assertIn("reject", problems[0].what)
        ended = problems[0]
        self.assertEqual(ended.what, "run my-paper ended: the editor rejected the paper in round 1")
        with self.assertRaises(Problem) as cm:
            self.record("r1", raw="not json")  # would be a logged refusal in a live run
        self.assertEqual((cm.exception.what, cm.exception.why, cm.exception.fix), (ended.what, ended.why, ended.fix))
        with self.assertRaises(Problem) as cm:
            self.decide("reject", "Reject: r1-1 again.")
        self.assertEqual((cm.exception.what, cm.exception.why, cm.exception.fix), (ended.what, ended.why, ended.fix))
        with open(os.path.join(self.rdir, "rejects.jsonl"), "rb") as f:
            self.assertEqual(f.read(), log)

    def test_cli_decide(self):
        self.record_round()
        code, out, err = self.cli("review", "decide", SLUG, self.editor("minor"))
        self.assertEqual(code, 0, err)
        self.assertIn("minor", out)
        self.assertIn("decision.md", out)
        code, out, err = self.cli("review", "decide", SLUG, self.editor("accept", "ok"))
        self.assertEqual(code, 1)
        self.assertIn("WHAT:", err)

    # gate review
    def edit_paper(self):
        with open(paper.path(SLUG), encoding="utf-8") as f:
            text = f.read()
        write_paper(SLUG, text.replace("new employees", "newer employees", 1))

    def golden_round(self):
        self.record_round()
        self.decide("minor")

    def whats(self):
        return [p.what for p in decision.gate(SLUG)]

    def test_gate_golden_round_passes(self):
        self.golden_round()
        self.assertEqual(decision.gate(SLUG), [])
        code, out, err = self.cli("gate", "review", SLUG)
        self.assertEqual(code, 0, err)
        self.assertIn("gate review passed", out)

    def test_gate_missing_role(self):
        self.golden_round()
        os.remove(os.path.join(self.rdir, "r3.json"))
        whats = self.whats()
        self.assertTrue(any("r3" in w and "missing" in w for w in whats), whats)
        self.assertEqual(self.cli("gate", "review", SLUG)[0], 1)

    def rewrite(self, role, change, resign=False):
        """Hand-edit review-1/<role>.json; with resign, also forge a matching recorded line in rejects.jsonl."""
        data = self.stored(role)
        change(data)
        path = os.path.join(self.rdir, role + ".json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        if resign:
            with open(path, "rb") as f:
                sha = hashlib.sha256(f.read()).hexdigest()
            with open(os.path.join(self.rdir, "rejects.jsonl"), "a", encoding="utf-8") as f:
                line = {"ts": "2026-12-07T00:00:00Z", "role": role, "recorded": True, "sha256": sha}
                f.write(json.dumps(line) + "\n")

    def changed_msg(self, role):
        return "review-1/%s.json was changed after `ara review record`" % role

    def test_record_logs_the_sha256_of_the_stored_review(self):
        self.record("r1")
        with open(os.path.join(self.rdir, "r1.json"), "rb") as f:
            sha = hashlib.sha256(f.read()).hexdigest()
        with open(os.path.join(self.rdir, "rejects.jsonl"), encoding="utf-8") as f:
            last = json.loads(f.read().splitlines()[-1])
        self.assertEqual((last["role"], last["recorded"], last["sha256"]), ("r1", True, sha))

    def test_decide_refuses_review_edited_after_record(self):
        self.record_round()
        self.rewrite("r1", lambda d: d["comments"][0].update(severity="minor"))
        p = self.decide_refused("minor")
        self.assertIn(self.changed_msg("r1"), p.what)

    def test_gate_review_edited_after_decide(self):
        self.golden_round()
        self.rewrite("r1", lambda d: d["comments"][0].update(severity="minor"))
        self.assertTrue(any(self.changed_msg("r1") in w for w in self.whats()), self.whats())

    def test_missing_recorded_line_is_refused(self):
        self.record_round()
        path = os.path.join(self.rdir, "rejects.jsonl")
        with open(path, encoding="utf-8") as f:
            lines = [ln for ln in f.read().splitlines() if json.loads(ln).get("role") != "r2"]
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        self.assertIn(self.changed_msg("r2"), self.decide_refused("minor").what)
        self.assertTrue(any(self.changed_msg("r2") in w for w in self.whats()))

    def test_torn_or_undecodable_rejects_line_does_not_block_the_round(self):
        for role in review.ROLES[:2]:
            self.record(role)
        with open(os.path.join(self.rdir, "rejects.jsonl"), "ab") as f:
            f.write('{"role": "r2", "what": "comment 1 names Intro ¶'.encode("utf-8")[:-1])  # torn inside ¶
        bad = self.put("r2", None, raw="not json")
        code, out, err = self.cli("review", "record", SLUG, "r2", bad)
        self.assertEqual(code, 1)
        self.assertNotIn("Traceback", err)
        self.assertEqual(review.rejects(SLUG, "r2"), 1)  # the torn line is skipped, the new refusal counts
        with open(os.path.join(self.rdir, "rejects.jsonl"), "ab") as f:
            f.write(b'{"role": "r3", "what": "\xff\xfe"}\n')  # a whole line that is not UTF-8
        for role in review.ROLES[2:]:
            self.record(role)
        self.assertEqual(review.rejects(SLUG, "r2"), 0)
        self.decide("minor")
        self.assertEqual(decision.gate(SLUG), [])

    def test_deeply_nested_rejects_line_is_skipped(self):
        self.record_round()
        with open(os.path.join(self.rdir, "rejects.jsonl"), "a", encoding="utf-8") as f:
            f.write("[" * 100000 + "\n" + '{"role": "r1", "x": ' + "[" * 100000 + "\n")
        self.assertEqual(review.rejects(SLUG, "r1"), 0)
        self.assertIsNotNone(review.recorded_sha(SLUG, "r1"))
        code, out, err = self.cli("review", "record", SLUG, "r1", self.put("r1", None, raw="not json"))
        self.assertEqual(code, 1)
        self.assertNotIn("Traceback", err)
        self.assertEqual(review.rejects(SLUG, "r1"), 1)
        self.decide("minor")
        self.assertEqual(decision.gate(SLUG), [])

    def test_gate_hand_edited_score(self):
        self.golden_round()
        self.rewrite("r2", lambda d: d["scores"].update(coverage=5))
        whats = self.whats()
        self.assertTrue(any(self.changed_msg("r2") in w for w in whats), whats)

    def test_gate_hand_edited_score_with_forged_recorded_line(self):
        self.golden_round()
        self.rewrite("r2", lambda d: d["scores"].update(coverage=5), resign=True)
        whats = self.whats()
        self.assertIn("review-1/r2.json of my-paper differs from the r2 review in decision.json: one of them was "
                      "changed by hand", whats)

    def test_gate_hand_edited_score_out_of_range(self):
        self.golden_round()
        self.rewrite("r2", lambda d: d["scores"].update(coverage=9), resign=True)
        whats = self.whats()
        self.assertTrue(any("r2.json" in w and "coverage" in w and "schema" in w for w in whats), whats)

    def test_gate_stored_review_round_true(self):
        self.golden_round()
        self.rewrite("r3", lambda d: d.update(round=True), resign=True)
        whats = self.whats()
        self.assertTrue(any("r3.json" in w for w in whats), whats)

    def write_decision(self, data):
        with open(os.path.join(self.rdir, "decision.json"), "w", encoding="utf-8") as f:
            json.dump(data, f)

    def test_gate_decision_round_true_or_ts_not_text(self):
        self.golden_round()
        good = self.decision_data()
        self.write_decision(dict(good, round=True))
        self.assertTrue(any("decision.json" in w for w in self.whats()), self.whats())
        self.write_decision(dict(good, ts=5))
        self.assertTrue(any("decision.json" in w and "ts" in w for w in self.whats()), self.whats())

    def test_gate_only_decision_stale(self):
        self.golden_round()
        self.write_decision(dict(self.decision_data(), paper_sha256="0" * 64))
        whats = self.whats()
        self.assertTrue(any("decision.json" in w and "stale" in w for w in whats), whats)

    def test_gate_decision_md_hand_edited_or_missing(self):
        self.golden_round()
        path = os.path.join(self.rdir, "decision.md")
        with open(path, "a", encoding="utf-8") as f:
            f.write("Accepted after all.\n")
        self.assertTrue(any("decision.md" in w for w in self.whats()), self.whats())
        os.remove(path)
        self.assertTrue(any("decision.md" in w for w in self.whats()), self.whats())

    def test_decide_writes_decision_md_first(self):
        self.record_round()
        real = decision.write_atomic

        def fail_md(path, text, name):
            if path.endswith("decision.md"):
                raise Problem("disk full", "w", "f")
            return real(path, text, name)
        with mock.patch.object(decision, "write_atomic", side_effect=fail_md):
            with self.assertRaises(Problem):
                self.decide("minor")
        self.assertFalse(os.path.exists(os.path.join(self.rdir, "decision.json")))

    def test_comment_id_after_a_hyphen_does_not_count(self):
        self.record_round()
        self.decide_refused("minor", "See foo-r1-1 and r1-1-x.")

    def test_gate_paper_edited_after_decide_is_a_revision(self):
        # a decided round is judged against review-1/paper.md, so an edit after decide does not make it stale (an
        # edit between record and decide still does: test_decide_refuses_stale_reviews)
        self.golden_round()
        self.edit_paper()
        record_all()
        self.assertEqual(decision.gate(SLUG), [])

    def test_gate_review_after_revision(self):
        rounds.decided(SLUG, "major")
        before = self.decision_data()["paper_sha256"]
        conclusion_2 = "\nFuture work should follow newcomers over several years.\n"
        with open(paper.path(SLUG), encoding="utf-8") as f:
            text = f.read()
        self.assertIn(conclusion_2, text)
        write_paper(SLUG, text.replace(conclusion_2, "\n", 1))  # r3-1 points at Conclusion ¶2, now removed
        record_all()
        self.assertNotIn("Conclusion ¶2", review.locations(SLUG))
        revise.start(SLUG)
        ids = [c["id"] for r in self.decision_data()["reviews"] for c in r["comments"]]
        entries = [{"id": i, "action": "changed", "locations": ["Conclusion ¶2"], "text": "Removed it."} if i == "r3-1"
                   else {"id": i, "action": "declined", "text": "Out of scope."} for i in ids]
        path = os.path.join(self.inbox, "response-1.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"round": 1, "entries": entries}, f)
        revise.respond(SLUG, path)
        self.assertNotEqual(integrity._sha_file(paper.path(SLUG)), before)
        self.assertEqual(integrity._sha_file(decided.reviewed_paper(SLUG, 1)), before)
        self.assertEqual(decided.reviewed_paper(SLUG, 1), decided.snapshot_path(SLUG, 1))
        self.assertEqual(decision.gate(SLUG), [])
        self.assertEqual(decision.gate(SLUG, 1), [])
        code, out, err = self.cli("gate", "review", SLUG)
        self.assertEqual(code, 0, err)
        # round 1 is still checked: an edited review is caught against its recorded sha256
        self.rewrite("r1", lambda d: d["comments"][0].update(severity="minor"))
        self.assertTrue(any(self.changed_msg("r1") in w for w in self.whats()), self.whats())

    def test_gate_review_copy_tampered(self):
        rounds.responded(SLUG)
        self.assertEqual(decision.gate(SLUG), [])
        copy = decided.snapshot_path(SLUG, 1)
        with open(copy, "rb") as f:
            good = f.read()
        with open(copy, "ab") as f:
            f.write(b"\nA paragraph no reviewer saw.\n")
        whats = self.whats()
        self.assertTrue(any(w.startswith("review-1/paper.md of my-paper") for w in whats), whats)
        os.remove(copy)
        whats = self.whats()
        self.assertTrue(any(w.startswith("review-1/paper.md of my-paper is missing") for w in whats), whats)
        self.assertEqual(decided.reviewed_paper(SLUG, 1), paper.path(SLUG))
        with open(copy, "wb") as f:
            f.write(good)
        self.assertEqual(decision.gate(SLUG), [])

    def test_gate_decision_downgraded_by_hand(self):
        self.golden_round()
        path = os.path.join(self.rdir, "decision.json")
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        data["decision"] = "accept"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        whats = self.whats()
        self.assertTrue(any("accept" in w and "minor" in w for w in whats), whats)
        data["floor"], data["floor_reasons"] = "accept", []
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        self.assertTrue(decision.gate(SLUG))

    def test_gate_decision_missing_or_invalid(self):
        self.record_round()
        self.assertTrue(any("decision.json" in w for w in self.whats()))
        os.makedirs(self.rdir, exist_ok=True)
        with open(os.path.join(self.rdir, "decision.json"), "w", encoding="utf-8") as f:
            f.write("{not json")
        self.assertTrue(any("decision.json" in w for w in self.whats()))

    def test_gate_decision_with_changed_reviews_or_rationale(self):
        self.golden_round()
        path = os.path.join(self.rdir, "decision.json")
        with open(path, encoding="utf-8") as f:
            good = json.load(f)
        bad = json.loads(json.dumps(good))
        bad["reviews"][1]["scores"]["search_method"] = 5
        with open(path, "w", encoding="utf-8") as f:
            json.dump(bad, f)
        self.assertTrue(any("decision.json" in w for w in self.whats()))
        bad = dict(good, rationale="No ids here.")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(bad, f)
        self.assertTrue(any("comment id" in w for w in self.whats()))

    def test_gate_fails_while_integrity_gate_fails(self):
        self.golden_round()
        os.remove(os.path.join(self.d, "integrity-1.json"))
        problems = decision.gate(SLUG)
        self.assertTrue(problems)
        self.assertTrue(all(p.what.startswith("integrity gate: ") for p in problems), [p.what for p in problems])

    def test_decided_review_judged_on_another_paper_is_not_called_stale(self):
        self.golden_round()
        self.rewrite("r2", lambda d: d.update(paper_sha256="0" * 64), resign=True)
        whats = self.whats()
        self.assertTrue(any("review-1/r2.json of my-paper judged another paper than review-1/decision.json" in w
                            for w in whats), whats)
        self.assertFalse(any("stale" in w for w in whats), whats)

    def assert_restore_fix(self, problems, name):
        """Every Problem of a decided round asks the user to restore a file and names no command that is refused."""
        self.assertTrue(problems)
        for p in problems:
            self.assertNotIn("ara review record", p.fix, p.what)
            self.assertNotIn("ara review decide", p.fix, p.what)
            self.assertIn("stop and ask the user", p.fix, p.what)
            self.assertIn("cannot be recorded or decided again", p.fix, p.what)
        self.assertTrue(any("restore %s" % name in p.fix for p in problems), [p.fix for p in problems])

    def test_decided_round_fix_is_restore_not_record(self):
        self.golden_round()
        path = os.path.join(self.rdir, "r1.json")
        with open(path, "rb") as f:
            good = f.read()
        self.rewrite("r1", lambda d: d["comments"][0].update(severity="minor"))
        self.assert_restore_fix(decision.gate(SLUG, 1), "review-1/r1.json")
        self.rewrite("r1", lambda d: d["comments"][0].update(severity="minor"), resign=True)
        self.assert_restore_fix(decision.gate(SLUG, 1), "review-1/r1.json")
        with open(path, "wb") as f:
            f.write(good)
        with open(os.path.join(self.rdir, "rejects.jsonl"), "a", encoding="utf-8") as f:  # the good bytes again
            f.write(json.dumps({"ts": "2026-12-07T00:00:00Z", "role": "r1", "recorded": True,
                                "sha256": hashlib.sha256(good).hexdigest()}) + "\n")
        self.assertEqual(decision.gate(SLUG, 1), [])
        dpath = os.path.join(self.rdir, "decision.json")
        with open(dpath, encoding="utf-8") as f:
            data = json.load(f)
        self.write_decision(dict(data, floor="accept"))
        self.assert_restore_fix(decision.gate(SLUG, 1), "review-1/decision.json")
        self.write_decision(dict(data, rationale="No ids here."))
        self.assert_restore_fix(decision.gate(SLUG, 1), "review-1/decision.json")
        bad = json.loads(json.dumps(data))
        bad["reviews"][1]["scores"]["search_method"] = 5
        self.write_decision(bad)
        self.assert_restore_fix(decision.gate(SLUG, 1), "review-1/")
        self.write_decision(data)
        os.remove(os.path.join(self.rdir, "decision.md"))
        self.assert_restore_fix(decision.gate(SLUG, 1), "review-1/decision.md")
        with open(os.path.join(self.rdir, "paper.md"), "a", encoding="utf-8") as f:
            f.write("tampered\n")
        self.assert_restore_fix(decision.gate(SLUG, 1), "review-1/paper.md")

    def test_undecided_round_fix_still_names_record_and_decide(self):
        self.record_round()
        problems = decision.gate(SLUG, 1)
        self.assertEqual(len(problems), 1)
        self.assertIn("ara review decide", problems[0].fix)
        self.rewrite("r1", lambda d: d["comments"][0].update(severity="minor"))
        fixes = [p.fix for p in decision.gate(SLUG, 1)]
        self.assertTrue(any("python3 -m ara review record my-paper r1" in f for f in fixes), fixes)
        self.assertIn("python3 -m ara review record my-paper r1", self.decide_refused("minor").fix)

class FloorTest(unittest.TestCase):
    def five(self, change=None):
        out = [{"role": r, "scores": {c: 4 for c in review.CRITERIA[r]}, "summary": "s", "comments": []}
               for r in review.ROLES]
        if change:
            change({r["role"]: r for r in out})
        return out

    def test_all_fours_and_fives_no_comments_is_accept(self):
        def fives(by):
            by["r2"]["scores"]["accuracy"] = 5
        self.assertEqual(decision.decision_floor(self.five(fives)), ("accept", []))

    def test_one_minor_comment_is_minor(self):
        def one(by):
            by["r3"]["comments"].append({"location": "General", "severity": "minor", "text": "t"})
        self.assertEqual(decision.decision_floor(self.five(one)), ("minor", ["r3 left 1 comment"]))

    def test_one_score_of_3_is_minor(self):
        def three(by):
            by["journal-fit"]["scores"]["audience"] = 3
        self.assertEqual(decision.decision_floor(self.five(three)), ("minor", ["journal-fit audience scored 3"]))

    def test_one_score_of_1_is_major(self):
        def one(by):
            by["r1"]["scores"]["search_method"] = 1
        self.assertEqual(decision.decision_floor(self.five(one)), ("major", ["r1 search_method scored 1"]))

    def test_three_major_comments_across_roles_is_major(self):
        def majors(by):
            for r in ("r1", "r2", "devils-advocate"):
                by[r]["comments"].append({"location": "General", "severity": "major", "text": "t"})
        self.assertEqual(decision.decision_floor(self.five(majors)), ("major", ["3 major comments in total"]))

    def test_two_major_comments_is_minor(self):
        def majors(by):
            by["r1"]["comments"] += [{"location": "General", "severity": "major", "text": "t"}] * 2
        self.assertEqual(decision.decision_floor(self.five(majors)), ("minor", ["r1 left 2 comments"]))

if __name__ == "__main__":
    unittest.main()
