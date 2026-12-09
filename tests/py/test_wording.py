"""`ara revise wording` (ara/wording.py): the wording-only pass after the final decision, recorded per comment in
response-final.json (decisions B1 to B4)."""
import hashlib
import json
import os

from ara import delta, gate2, paper, revise, wording
from ara.util import Problem
from tests.fixtures import rounds
from tests.fixtures.golden_run import WORDING
from tests.py.test_review import SLUG
from tests.py.test_revise import CONCL_2, CONCL_2_NEW, ReviseCase, entries


class WordingTest(ReviseCase):
    def wording_edit(self):
        """Reword the Conclusion sentence (golden_run.WORDING), record it; the location of the single change."""
        self.edit(*WORDING)
        changes = delta.compute(self.read(os.path.join("review-2", "paper.md")), self.text())
        self.assertEqual(len(changes), 1)
        return changes[0]["after"]

    def ids(self, k=2):
        return [c["id"] for c in revise._comments(SLUG, k, revise._decision(SLUG, k))]

    def put(self, data, raw=None):
        path = wording.inbox_path(SLUG)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(raw if raw is not None else json.dumps(data, ensure_ascii=False))
        return path

    def entries(self, loc):
        ids = self.ids()
        return [{"id": ids[0], "action": "wording", "locations": [loc], "text": "Plainer wording."}] + \
            [{"id": i, "action": "not-answered", "text": "Needs new evidence; the freeze forbids it."}
             for i in ids[1:]]

    def stored_path(self):
        return os.path.join(self.d, wording.NAME)

    def refused(self, data, raw=None):
        with self.assertRaises(Problem) as cm:
            wording.record(SLUG, self.put(data, raw))
        self.assertFalse(os.path.exists(self.stored_path()))
        self.assertIn("response-final", cm.exception.what)
        return cm.exception

    def test_records_after_round2_minor(self):
        rounds.finalized(SLUG)
        loc = self.wording_edit()
        ents = self.entries(loc)
        code, out, err = self.cli("revise", "wording", SLUG, self.put({"round": 2, "entries": ents}))
        self.assertEqual(code, 0, err)
        self.assertTrue(os.path.isfile(self.stored_path()))
        self.assertIn("recorded response-final of my-paper: 1 changed in wording, %d not answered; file: %s"
                      % (len(ents) - 1, os.path.abspath(self.stored_path())), out)
        stored = json.loads(self.read(wording.NAME))
        self.assertEqual(sorted(stored), ["entries", "paper_after_sha256", "paper_before_sha256", "round", "ts"])
        self.assertEqual(stored["round"], 2)
        with open(paper.path(SLUG), "rb") as f:
            self.assertEqual(stored["paper_after_sha256"], hashlib.sha256(f.read()).hexdigest())
        self.assertEqual([e["id"] for e in stored["entries"]], self.ids())
        for e in stored["entries"]:
            for key in ("role", "severity", "comment"):
                self.assertIn(key, e)
            self.assertEqual(sorted(e["comment"]), ["location", "text"])
        self.assertEqual(stored["entries"][0]["locations"], [loc])
        self.assertNotIn("locations", stored["entries"][1])
        self.assertEqual(wording.load(SLUG), stored)

    def test_round1_accept_allowed(self):
        rounds.decided(SLUG, "accept")
        self.assertEqual(self.cli("integrity", SLUG, "--final")[0], 0)
        stored = wording.record(SLUG, self.put({"round": 1, "entries": []}))
        self.assertEqual((stored["round"], stored["entries"]), (1, []))
        os.remove(self.stored_path())
        p = self.refused({"round": 2, "entries": []})
        self.assertIn("round is 2", p.what)

    def test_refused_states(self):
        self.assertIn("no final decision", self.refused({"round": 1, "entries": []}).what)  # no decision
        rounds.decided(SLUG, "major")
        p = self.refused({"round": 1, "entries": []})  # round 1 major, no response-1
        self.assertIn("revise respond", p.fix)

    def test_round2_major_refused(self):
        self.frozen_round()
        p = self.refused({"round": 2, "entries": []})  # no response-2 yet
        self.assertIn("revise respond", p.fix)
        self.edit(CONCL_2, CONCL_2_NEW)
        self.respond2(entries({"journal-fit-1": ["Conclusion ¶2"]}))
        p = self.refused({"round": 2, "entries": []})  # response-2 recorded: still a major
        self.assertIn("major", p.what)
        with open(self.stored_path(), "w", encoding="utf-8") as f:
            json.dump({"round": 2, "entries": []}, f)
        problems = wording.check(SLUG)
        self.assertEqual(len(problems), 1)
        self.assertTrue(problems[0].what.startswith("response-final.json of my-paper"), problems[0].what)
        self.assertIn(wording.inbox_path(SLUG), problems[0].fix)

    def test_validation_issues(self):
        rounds.finalized(SLUG)
        loc = self.wording_edit()
        ids = self.ids()
        ents = self.entries(loc)
        ents[1] = {"id": ids[1], "action": "changed", "locations": [loc], "text": "x"}
        ents[2] = {"id": ids[2], "action": "wording", "locations": ["Introduction ¶1"], "text": "x"}
        ents[3] = {"id": ids[3], "action": "wording", "locations": ["General"], "text": "x"}
        ents[4] = dict(ents[4], text=" ")
        ents[5] = dict(ents[5], text="x" * 1001)
        ents[6] = dict(ents[6], extra=1)
        ents = ents[:-1] + [{"id": "r9-9", "action": "not-answered", "text": "x"}, dict(ents[0])]
        what = self.refused({"round": 2, "entries": ents}).what
        for part in ("r9-9 is not a comment id", "%s is answered 2 times" % ids[0], "no entry for %s" % ids[-1],
                     '%s has action "changed"' % ids[1], "that paragraph is unchanged",
                     "%s is wording but names no paragraph or Title" % ids[3], "%s has empty text" % ids[4],
                     "1001 characters", "extra: extra"):
            self.assertIn(part, what)
        p = self.refused({"round": 1, "entries": self.entries(loc)})
        self.assertIn("round is 1", p.what)
        for bad, shown in ((["wording"], '["wording"]'), ({"a": 1}, '{"a": 1}')):  # unhashable: no TypeError
            ents = self.entries(loc)
            ents[1]["action"] = bad
            self.assertIn("%s has action %s" % (ids[1], shown), self.refused({"round": 2, "entries": ents}).what)
            code, _, err = self.cli("revise", "wording", SLUG, self.put({"round": 2, "entries": ents}))
            self.assertEqual(code, 1, err)
            for part in ("WHAT", "WHY", "FIX"):
                self.assertIn(part, err)
            self.assertNotIn("Traceback", err)
            self.assertFalse(os.path.exists(self.stored_path()))

    def test_read_refusals_name_the_wording_record(self):
        rounds.finalized(SLUG)
        path = wording.inbox_path(SLUG)
        for raw, part in (("not json", "is not valid JSON"),
                          ('{"round": 2, "entries": []} thanks', "has text after the JSON")):
            p = self.refused(None, raw)
            self.assertTrue(p.what.startswith("the wording record for response-final.json in %s %s" % (path, part)),
                            p.what)
            self.assertNotIn("response JSON", p.fix)
            self.assertIn("python3 -m ara revise wording my-paper %s" % path, p.fix)

    def test_read_refusal_keeps_position(self):
        rounds.finalized(SLUG)
        path = wording.inbox_path(SLUG)
        p = self.refused(None, raw='{"round": 2,, "entries": []}')
        self.assertEqual(p.what, "the wording record for response-final.json in %s is not valid JSON" % path)
        self.assertEqual(p.what.count(path), 1)
        self.assertIn("line 1 column", p.why)
        self.assertIn("python3 -m ara revise wording", p.fix)

    def test_freeze_holds(self):
        rounds.finalized(SLUG)
        loc = self.wording_edit()
        self.edit(WORDING[1], WORDING[1] + "\n\nA new closing paragraph.")
        with self.assertRaises(Problem) as cm:
            wording.record(SLUG, self.put({"round": 2, "entries": self.entries(loc)}))
        self.assertIn(delta.FREEZE_FIX, cm.exception.fix)
        self.assertFalse(os.path.exists(self.stored_path()))

    def test_gate_revise_checks_it(self):
        rounds.finalized(SLUG)
        loc = self.wording_edit()
        path = self.put({"round": 2, "entries": self.entries(loc)})
        wording.record(SLUG, path)
        self.assertEqual(self.cli("integrity", SLUG, "--final")[0], 0)
        self.assertEqual([p.what for p in gate2.gate_revise(SLUG)], [])
        self.edit(WORDING[1], WORDING[1].replace("several", "many"))
        problems = [p for p in gate2.gate_revise(SLUG) if p.what.startswith("response-final.json of my-paper")]
        self.assertEqual(len(problems), 1)
        self.assertIn("response-final.json of my-paper is stale", problems[0].what)
        self.assertIn("python3 -m ara revise wording my-paper %s" % path, problems[0].fix)
        wording.record(SLUG, path)
        self.assertEqual(self.cli("integrity", SLUG, "--final")[0], 0)
        self.assertEqual([p.what for p in gate2.gate_revise(SLUG)], [])
        stored = json.loads(self.read(wording.NAME))
        stored["entries"][0]["comment"]["text"] += " (edited)"
        with open(self.stored_path(), "w", encoding="utf-8") as f:
            json.dump(stored, f)
        problems = gate2.gate_revise(SLUG)
        self.assertEqual(len(problems), 1)
        self.assertIn("response-final.json of my-paper was changed after ara revise wording", problems[0].what)
        self.assertIn(path, problems[0].fix)
        os.remove(self.stored_path())
        self.assertEqual(gate2.gate_revise(SLUG), [])
        self.assertEqual(wording.check(SLUG), [])
        self.assertIsNone(wording.load(SLUG))
