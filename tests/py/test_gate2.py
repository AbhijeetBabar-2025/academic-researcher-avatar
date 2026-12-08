"""Integrity gate 2 (`ara integrity <slug> --final`, ara/gate2.py) and `ara gate revise`: zero regressions since gate
1, the content freeze after the final decision, and the rounds, responses and deltas re-validated (ruling D2, D3)."""
import json
import os
import unittest

from ara import decided, gate2, gates, integrity, paper, paths, revise
from ara.util import Problem
from tests.fixtures import rounds
from tests.fixtures.draft import write_paper
from tests.fixtures.integrity import QUOTES
from tests.py.test_gate_research import ABS_B, approve, write_csv
from tests.py.test_review import SLUG
from tests.py.test_revise import CONCL_2, CONCL_2_NEW, ReviseCase, entries

SATISFIED = "higher job satisfaction"


class Gate2Case(ReviseCase):
    def final(self):
        """`ara integrity <slug> --final`: (exit code, stdout + stderr)."""
        code, out, err = self.cli("integrity", SLUG, "--final")
        return code, out + err

    def report2(self):
        with open(os.path.join(self.d, "integrity-2.json"), encoding="utf-8") as f:
            return json.load(f)

    def bytes_of(self, name):
        with open(os.path.join(self.d, name), "rb") as f:
            return f.read()

    def no_report2(self):
        for name in ("integrity-2.json", "integrity-2.md", "integrity-2.history.jsonl"):
            self.assertFalse(os.path.exists(os.path.join(self.d, name)), name)

    def whats(self):
        return [p.what for p in gate2.gate_revise(SLUG)]

    def passes(self):
        self.assertEqual(self.whats(), [])
        self.assertEqual(gates.run_gate("revise", SLUG), [])

    def break_quote(self):
        """A reworded inline quotation (the freeze holds) is no longer in its paragraph's linked quote:
        QUOTE_IN_SOURCE fails at Satisfaction ¶1. (A changed source text is refused by the draft gate first.)"""
        self.edit(SATISFIED, "greater job satisfaction")

    def new_quotes(self, rows):
        """quotes.csv replaced by rows, and research and plan reapproved (the user's route to new evidence)."""
        write_csv(os.path.join(self.d, "quotes.csv"), ["id", "doi", "page", "quote", "used_for"], rows)
        approve(self.d, "research")
        approve(self.d, "plan")

    # the three golden paths (PRD flow): r1 accept -> G2; r2 minor -> G2; r2 major -> response-2 -> G2
    def accepted(self):
        rounds.decided(SLUG, "accept")

    def minor2(self):
        rounds.responded(SLUG)
        rounds.rereviewed(SLUG, "minor")

    def major2(self):
        self.frozen_round()
        self.edit(CONCL_2, CONCL_2_NEW)
        self.respond2(entries({"journal-fit-1": ["Conclusion ¶2"]}))


class FinalTest(Gate2Case):
    def test_final_refuses_before_final_decision(self):
        rounds.decided(SLUG, "major")
        self.assertEqual(revise.state(SLUG)["next"], "respond")
        code, out = self.final()
        self.assertEqual(code, 1, out)
        self.assertIn("ara revise respond", out)
        problems = gate2.refusals(SLUG)
        self.assertEqual(len(problems), 1, [p.what for p in problems])
        self.assertIn("ara revise respond", problems[0].fix)
        self.no_report2()

    def test_final_refuses_while_round_2_is_undecided(self):
        # carried item 2: after response-1 the next step is round 2, not gate 2
        rounds.responded(SLUG)
        self.assertEqual(revise.state(SLUG)["next"], "review")
        code, out = self.final()
        self.assertEqual(code, 1, out)
        self.assertIn("ara review packet", out)
        self.no_report2()

    def test_final_pass_writes_integrity_2(self):
        self.accepted()
        before = self.bytes_of("integrity-1.json")
        code, out = self.final()
        self.assertEqual(code, 0, out)
        self.assertIn("integrity PASS for my-paper", out)
        self.assertIn(os.path.join(self.d, "integrity-2.md"), out)
        rep = self.report2()
        self.assertEqual((rep["verdict"], rep["regressions"]), ("PASS", []))
        self.assertEqual(rep["paper_sha256"], integrity._sha_file(paper.path(SLUG)))
        self.assertEqual(rep["baseline_sha256"], integrity._sha_file(os.path.join(self.d, "integrity-1.json")))
        self.assertIn("## Regressions since gate 1\n\nNone.\n", self.read("integrity-2.md"))
        self.assertEqual(self.bytes_of("integrity-1.json"), before)
        self.assertEqual(revise.state(SLUG)["next"], "done")  # carried item 4: the shape state reads

    def test_final_regression_fails(self):
        self.accepted()
        self.break_quote()
        code, out = self.final()
        self.assertEqual(code, 1, out)
        rep = self.report2()
        self.assertEqual(rep["verdict"], "FAIL")
        self.assertEqual(rep["regressions"], ["QUOTE_IN_SOURCE"])
        self.assertIn("regressions since gate 1: QUOTE_IN_SOURCE", out)
        self.assertIn("## Regressions since gate 1\n\n- QUOTE_IN_SOURCE\n", self.read("integrity-2.md"))
        self.assertEqual(revise.state(SLUG)["next"], "integrity-2")

    def test_final_refuses_freeze_break_after_accept(self):
        self.accepted()
        self.edit(CONCL_2, CONCL_2 + "\n\nA new closing paragraph.")
        code, out = self.final()
        self.assertEqual(code, 1, out)
        self.assertIn("content is frozen", out)
        self.assertIn("Conclusion ¶3", out)
        self.no_report2()

    def test_final_backfills_copy_for_m5_accept(self):
        # round 1 accepted before decide kept the copy (milestone 5): revise start refuses accept, so --final saves it
        self.accepted()
        snap = decided.snapshot_path(SLUG, 1)
        os.remove(snap)
        before = self.bytes_of("paper.md")
        code, out = self.final()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.report2()["verdict"], "PASS")
        self.assertEqual(self.bytes_of("paper.md"), before)
        self.assertEqual(integrity._sha_file(snap), revise._decision(SLUG, 1)["paper_sha256"])
        self.assertEqual(revise.state(SLUG)["next"], "done")

    def test_final_m5_accept_after_paper_edit(self):
        self.accepted()
        snap = decided.snapshot_path(SLUG, 1)
        os.remove(snap)
        self.edit(SATISFIED, "greater job satisfaction")
        code, out = self.final()
        self.assertEqual(code, 1, out)
        self.assertIn("paper.md has changed since the decision", out)
        self.assertIn("put paper.md back", out)
        self.assertIn("ara integrity my-paper --final", out)
        self.assertNotIn("changed outside ara", out)
        self.assertNotIn("revise start", out)
        self.assertFalse(os.path.exists(snap))
        self.no_report2()

    def test_final_stop_after_3(self):
        self.accepted()
        outs, old = [], SATISFIED
        for word in ("greater", "stronger", "better"):
            new = "%s job satisfaction" % word  # an inline quotation no longer in its linked quote
            self.edit(old, new)
            old = new
            code, out = self.final()
            self.assertEqual(code, 1, out)
            outs.append(out)
        self.assertEqual(integrity.failures_in_a_row(SLUG, 2), 3)
        self.assertEqual(integrity.failures_in_a_row(SLUG), 0)  # gate 1's history is its own
        self.assertNotIn("STOP:", outs[1])
        self.assertIn("STOP:", outs[2])

    def test_non_final_integrity_refused_once_round_1_is_decided(self):
        # carried item 1: a plain re-run would overwrite the gate-1 evidence
        rounds.decided(SLUG, "major")
        before = self.bytes_of("integrity-1.json")
        history = self.bytes_of("integrity-1.history.jsonl")
        code, out, err = self.cli("integrity", SLUG)
        self.assertEqual(code, 1, out)
        self.assertIn("WHAT:", err)
        self.assertIn("--final", err)
        self.assertEqual(self.bytes_of("integrity-1.json"), before)
        self.assertEqual(self.bytes_of("integrity-1.history.jsonl"), history)

    def test_final_usage(self):
        with self.assertRaises(SystemExit) as cm:
            self.cli("integrity", "pairs", SLUG, "--final")
        self.assertEqual(cm.exception.code, 2)

    def test_final_missing_run_json(self):
        self.accepted()
        os.remove(os.path.join(self.d, "run.json"))
        code, out = self.final()
        self.assertEqual(code, 1, out)
        self.assertIn("run.json", out)
        self.no_report2()


class GateReviseTest(Gate2Case):
    def test_gate_revise_golden_paths(self):
        for name, path in (("r1 accept", self.accepted), ("r2 minor", self.minor2), ("r2 major", self.major2)):
            with self.subTest(name):
                self.fresh()
                path()
                self.assertEqual(self.final()[0], 0)
                self.passes()
                code, out, _ = self.cli("gate", "revise", SLUG)
                self.assertEqual(code, 0)
                self.assertIn("gate revise passed for my-paper", out)

    def test_missing_integrity_2(self):
        self.accepted()
        whats = self.whats()
        self.assertEqual(len(whats), 1, whats)
        self.assertIn("integrity-2.json", whats[0])

    def test_paper_edited_after_integrity_2(self):
        self.accepted()
        self.assertEqual(self.final()[0], 0)
        self.passes()
        self.edit("This review asks", "This review examines")
        whats = self.whats()
        self.assertTrue(any("paper.md changed after integrity-2.json" in w for w in whats), whats)
        self.assertEqual(revise.state(SLUG)["next"], "integrity-2")

    def test_freeze_break_after_integrity_2(self):
        # carried item 3: an edit after the final decision is frozen in gate revise too
        self.accepted()
        self.assertEqual(self.final()[0], 0)
        self.edit(CONCL_2, CONCL_2 + "\n\nA new closing paragraph.")
        whats = self.whats()
        self.assertTrue(any(w.startswith("content is frozen") and "Conclusion ¶3" in w for w in whats), whats)

    def test_hand_edited_delta_1(self):
        self.minor2()
        self.assertEqual(self.final()[0], 0)
        path = os.path.join(self.d, "delta-1.json")
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        d["changes"][0]["comment_ids"] = []
        with open(path, "w", encoding="utf-8") as f:
            f.write(json.dumps(d, indent=2, ensure_ascii=False) + "\n")
        whats = self.whats()
        self.assertTrue(any(w.startswith("delta-1.json of my-paper") for w in whats), whats)

    def test_hand_edited_response_1_md(self):
        self.minor2()
        self.assertEqual(self.final()[0], 0)
        with open(os.path.join(self.d, "response-1.md"), "a", encoding="utf-8") as f:
            f.write("An added line.\n")
        whats = self.whats()
        self.assertTrue(any(w.startswith("response-1.md of my-paper") for w in whats), whats)

    def test_missing_response_2_after_r2_major(self):
        self.frozen_round()
        whats = self.whats()
        self.assertEqual(len(whats), 1, whats)
        self.assertIn("respond", whats[0])
        self.assertIn("ara revise respond", gate2.gate_revise(SLUG)[0].fix)

    def test_paper_edited_after_response_2(self):
        # carried item 5: the edit makes response-2 stale; the next step is to record it again (fix round 1)
        self.major2()
        self.assertEqual(self.final()[0], 0)
        self.edit("This review asks", "This review examines")
        problems = gate2.gate_revise(SLUG)
        self.assertEqual(len(problems), 1, [p.what for p in problems])
        self.assertIn("ara revise respond", problems[0].fix)
        code, out = self.final()
        self.assertEqual(code, 1, out)
        self.assertIn("ara revise respond", out)
        self.respond2(entries({"journal-fit-1": ["Conclusion ¶2"]}))
        self.assertEqual(self.final()[0], 0)
        self.passes()

    def test_round_2_undecided(self):
        # carried item 2: gate review passes after response-1, gate revise does not
        rounds.responded(SLUG)
        self.assertEqual(gates.run_gate("review", SLUG), [])
        problems = gate2.gate_revise(SLUG)
        self.assertEqual(len(problems), 1, [p.what for p in problems])
        self.assertIn("ara review packet", problems[0].fix)

    def test_rejected_run(self):
        rounds.decided(SLUG, "reject")
        whats = self.whats()
        self.assertEqual(whats, ["run my-paper ended: the editor rejected the paper in round 1"])
        code, out = self.final()
        self.assertEqual(code, 1)
        self.assertIn("ended", out)
        self.no_report2()

    def test_missing_run_json_is_a_problem(self):
        # carried item 6: a Problem raised underneath is collected, not raised
        self.accepted()
        self.assertEqual(self.final()[0], 0)
        os.remove(os.path.join(self.d, "run.json"))
        whats = self.whats()
        self.assertIn("no run my-paper", whats)

    def test_baseline_changed_after_integrity_2(self):
        self.accepted()
        self.assertEqual(self.final()[0], 0)
        with open(os.path.join(self.d, "integrity-1.json"), "a", encoding="utf-8") as f:
            f.write("\n")
        whats = self.whats()
        self.assertTrue(any("integrity-1.json changed after integrity-2.json" in w for w in whats), whats)

    def test_export_blocked_while_gate_2_fails(self):
        # TESTING row 6
        self.accepted()
        self.break_quote()
        self.assertEqual(self.final()[0], 1)
        self.assertTrue(gates.run_gate("revise", SLUG))
        self.assertTrue(gates.run_gate("finalize", SLUG))
        self.assertEqual(self.cli("gate", "revise", SLUG)[0], 1)


class FixRound1Test(Gate2Case):
    def test_notes_refused_once_round_1_is_decided(self):
        # I1: notes would rewrite integrity-1.json, the record of round 1
        rounds.decided(SLUG, "accept")
        before = self.bytes_of("integrity-1.json")
        notes = os.path.join(self.inbox, "notes.json")
        with open(notes, "w", encoding="utf-8") as f:
            json.dump([{"location": "Satisfaction ¶1", "judgement": "supported", "note": "x"}], f)
        code, out, err = self.cli("integrity", "notes", SLUG, notes)
        self.assertEqual(code, 1, out)
        self.assertIn("never rewritten", err)
        self.assertIn("--final", err)
        with self.assertRaises(Problem) as cm:
            integrity.store_notes(SLUG, [])
        self.assertIn("round 1 of my-paper is decided", cm.exception.what)
        self.assertEqual(self.bytes_of("integrity-1.json"), before)

    def test_new_evidence_after_round_1_keeps_gate_1(self):
        # I2: once round 1 is decided, gate 1 is judged on review-1/paper.md only, not on the current inputs
        rounds.decided(SLUG, "major")
        self.new_quotes(QUOTES + [{"id": "Q4", "doi": "10.1234/bbb", "page": "", "quote": ABS_B,
                                   "used_for": "findings"}])
        self.assertEqual(gates.run_gate("integrity", SLUG), [])
        self.assertEqual(gates.run_gate("review", SLUG), [])

    def test_unapproved_evidence_after_round_1_fails_gate_1(self):
        # ruling R10's safety: gate 1 skips the input hashes after round 1, but the approval check still fires
        rounds.decided(SLUG, "major")
        rows = QUOTES + [{"id": "Q4", "doi": "10.1234/bbb", "page": "", "quote": ABS_B, "used_for": "findings"}]
        write_csv(os.path.join(self.d, "quotes.csv"), ["id", "doi", "page", "quote", "used_for"], rows)
        for stage in ("integrity", "review"):
            whats = [p.what for p in gates.run_gate(stage, SLUG)]
            self.assertTrue(any("quotes.csv changed after" in w and "approved" in w for w in whats), (stage, whats))

    def test_final_checks_the_current_quotes(self):
        # I2: gate 2 runs the checks against the new quotes.csv: Q1 no longer holds the inline quotation
        self.accepted()
        rows = [dict(q, quote="when they chose their own schedules") if q["id"] == "Q1" else q for q in QUOTES]
        self.new_quotes(rows)
        self.assertEqual(gates.run_gate("review", SLUG), [])
        code, out = self.final()
        self.assertEqual(code, 1, out)
        self.assertEqual(self.report2()["regressions"], ["QUOTE_IN_SOURCE"])
        self.new_quotes(QUOTES)
        self.assertEqual(self.final()[0], 0)
        self.passes()

    def test_state_not_done_when_gate_2_does_not_hold(self):
        # minor 1: a stale response-2 is respond; a bad baseline is integrity-2
        self.major2()
        self.assertEqual(self.final()[0], 0)
        self.assertEqual(revise.state(SLUG)["next"], "done")
        self.edit("This review asks", "This review examines")
        self.assertEqual(revise.state(SLUG)["next"], "respond")
        self.fresh()
        self.accepted()
        self.assertEqual(self.final()[0], 0)
        self.assertEqual(revise.state(SLUG)["next"], "done")
        with open(os.path.join(paths.run_dir(SLUG), "integrity-1.json"), "a", encoding="utf-8") as f:  # fresh run
            f.write("\n")
        self.assertEqual(revise.state(SLUG)["next"], "integrity-2")

    def test_invalid_run_json_is_a_problem(self):
        # carried item 6: an unparsable run.json is collected by gate revise and refused by --final
        self.accepted()
        self.assertEqual(self.final()[0], 0)
        with open(os.path.join(self.d, "run.json"), "w", encoding="utf-8") as f:
            f.write("{not json")
        self.assertTrue(gate2.gate_revise(SLUG))
        code, out = self.final()
        self.assertEqual(code, 1, out)
        self.assertIn("run.json", out)

    def test_baseline_with_failed_checks_is_refused(self):
        # minor 5: a PASS gate-1 report has no failed check, so the regressions cannot be falsified through it
        self.accepted()
        path = os.path.join(self.d, "integrity-1.json")
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        data["checks"][3]["failed"] = 1
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        code, out = self.final()
        self.assertEqual(code, 1, out)
        self.assertIn("integrity-1.json of my-paper is missing or not valid", out)
        self.no_report2()

    def test_draft_problems_listed_once(self):
        # minor 4: gate 1 (inside the review gate) and gate 2 both carry the draft gate
        self.accepted()
        self.assertEqual(self.final()[0], 0)
        with open(paper.path(SLUG), encoding="utf-8") as f:
            text = f.read()
        write_paper(SLUG, text.replace("This review asks", "This review examines"))  # not recorded
        whats = self.whats()
        draft = [p.what for p in gates.gate_draft(SLUG)]
        self.assertTrue(draft)
        for w in draft:
            self.assertEqual(sum(w in x for x in whats), 1, (w, whats))


if __name__ == "__main__":
    unittest.main()
