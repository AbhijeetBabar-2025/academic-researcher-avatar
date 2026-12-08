"""revise state: `revise.state`, `revise.loops`, `revise.final_copy` and `ara revise status` (ruling D1, D2)."""
import json
import os
import unittest

from ara import decided, integrity, paper, revise
from tests.fixtures import rounds
from tests.py.test_review import SLUG
from tests.py.test_revise import CONCL_2, CONCL_2_NEW, INTRO_2, INTRO_2_NEW, ReviseCase, entries


class ReviseStateTest(ReviseCase):
    def where(self):
        st = revise.state(SLUG)
        return st["next"], st["round"], st["decision"], (st["loops"]["revisions"], st["loops"]["frozen"])

    def test_state_walk(self):
        self.assertEqual(self.where(), ("review", 1, None, (0, False)))
        rounds.decided(SLUG, "major")
        # decide keeps review-1/paper.md, so the revision can begin at once; start is only needed for a legacy round
        # (test_state_start_only_for_a_missing_or_wrong_copy) and stays harmless to run
        self.assertEqual(self.where(), ("respond", 1, "major", (0, False)))
        self.assertIsNone(revise.final_copy(SLUG))
        revise.start(SLUG)
        self.assertEqual(self.where(), ("respond", 1, "major", (0, False)))
        self.edit(INTRO_2, INTRO_2_NEW)
        self.respond()
        self.assertEqual(self.where(), ("review", 2, None, (1, False)))
        rounds.rereviewed(SLUG, "major")
        self.assertEqual(self.where(), ("respond", 2, "major", (1, True)))
        self.assertEqual(revise.final_copy(SLUG), os.path.join(self.d, "review-2", "paper.md"))
        revise.start(SLUG)
        self.assertEqual(self.where(), ("respond", 2, "major", (1, True)))
        self.edit(CONCL_2, CONCL_2_NEW)
        self.respond2(entries({"journal-fit-1": ["Conclusion ¶2"]}))
        self.assertEqual(self.where(), ("integrity-2", 2, "major", (2, True)))
        st = revise.state(SLUG)
        self.assertEqual(st["paths"], {
            "review_dir": os.path.join(self.d, "review-2"), "packet": os.path.join(self.inbox, "packet.json"),
            "inbox": os.path.join(self.inbox, "response-2.json"), "response": os.path.join(self.d, "response-2.json"),
            "delta": os.path.join(self.d, "delta-2.json"), "integrity": os.path.join(self.d, "integrity-2.json")})
        with open(os.path.join(self.d, "integrity-2.json"), "w", encoding="utf-8") as f:
            json.dump({"verdict": "PASS", "paper_sha256": integrity._sha_file(paper.path(SLUG)),
                       "baseline_sha256": integrity._sha_file(os.path.join(self.d, integrity.REPORT))}, f)
        self.assertEqual(self.where(), ("done", 2, "major", (2, True)))
        # a later edit makes the gate-2 report and response-2 stale: response-2 is recorded again first
        self.edit(CONCL_2_NEW, CONCL_2)
        self.assertEqual(self.where(), ("respond", 2, "major", (2, True)))
        # round 1 accept: straight to gate 2
        self.fresh()
        rounds.decided(SLUG, "accept")
        self.assertEqual(self.where(), ("integrity-2", 1, "accept", (0, False)))
        self.assertEqual(revise.final_copy(SLUG), decided.snapshot_path(SLUG, 1))
        # round 2 minor: gate 2, with no response-2
        self.fresh()
        rounds.responded(SLUG)
        rounds.rereviewed(SLUG, "minor")
        self.assertEqual(self.where(), ("integrity-2", 2, "minor", (1, False)))
        self.assertEqual(revise.final_copy(SLUG), decided.snapshot_path(SLUG, 2))
        # reject: the run ends
        self.fresh()
        rounds.decided(SLUG, "reject")
        self.assertEqual(self.where(), ("stopped", 1, "reject", (0, False)))
        self.assertIsNone(revise.final_copy(SLUG))

    def test_state_start_only_for_a_missing_or_wrong_copy(self):
        # a round decided before decide kept the copy (milestone 5), or a copy changed outside ara: start restores it
        rounds.decided(SLUG, "major")
        snap = decided.snapshot_path(SLUG, 1)
        os.remove(snap)
        self.assertEqual(self.where(), ("start", 1, "major", (0, False)))
        revise.start(SLUG)
        self.assertEqual(self.where(), ("respond", 1, "major", (0, False)))
        with open(snap, "a", encoding="utf-8") as f:
            f.write("tampered\n")
        self.assertEqual(self.where(), ("start", 1, "major", (0, False)))
        revise.start(SLUG)
        self.assertEqual(self.where(), ("respond", 1, "major", (0, False)))

    def test_cli_revise_status_json(self):
        rounds.decided(SLUG, "major")
        code, out, err = self.cli("revise", "status", SLUG, "--json")
        self.assertEqual(code, 0, err)
        st = json.loads(out)
        self.assertEqual(sorted(st), ["decision", "loops", "next", "paths", "round"])
        self.assertEqual((st["round"], st["decision"], st["next"]), (1, "major", "respond"))
        self.assertEqual(st["loops"], {"revisions": 0, "frozen": False})
        self.assertTrue(all(os.path.isabs(v) for v in st["paths"].values()), st["paths"])
        code, out, _ = self.cli("revise", "status", SLUG)
        self.assertEqual(code, 0)
        self.assertIn("round: 1 of 2 (decision: major)\n", out)
        self.assertIn("next: python3 -m ara revise respond my-paper %s\n" % os.path.join(self.inbox, "response-1.json"),
                      out)
        os.remove(decided.snapshot_path(SLUG, 1))  # a legacy round: start first
        out = self.cli("revise", "status", SLUG)[1]
        self.assertIn("next: python3 -m ara revise start my-paper\n", out)


if __name__ == "__main__":
    unittest.main()
