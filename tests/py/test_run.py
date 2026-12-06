import json
import os
import tempfile
import unittest
from unittest import mock

from ara import paths, run
from ara.util import Problem


class RunTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        patcher = mock.patch.dict(os.environ, {"ARA_WORKSPACE": self.tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def intake(self, **kw):
        base = {"topic": "family firms and digital adoption"}
        base.update(kw)
        return base

    def test_new_creates_manifest_and_stage_features(self):
        d = run.new("my-paper", self.intake())
        self.assertEqual(d, paths.run_dir("my-paper"))
        for sub in ("approvals", "sources", "raw"):
            self.assertTrue(os.path.isdir(os.path.join(d, sub)), sub)
        with open(os.path.join(d, "feature_list.json"), encoding="utf-8") as f:
            text = f.read()
        self.assertTrue(text.endswith("}\n"))
        feats = json.loads(text)["features"]
        self.assertEqual([x["id"] for x in feats], ["stage-" + s for s in run.STAGES])
        self.assertEqual(len(feats), 8)
        self.assertTrue(all(x["state"] == "not_started" for x in feats))
        self.assertEqual(feats[1]["verification"], "python3 -m ara gate research my-paper")
        m = run.load("my-paper")
        self.assertNotIn("stages", m)
        self.assertEqual(m["slug"], "my-paper")
        self.assertEqual(m["topic"], "family firms and digital adoption")
        self.assertTrue(m["drafting"])
        self.assertTrue(m["disclosure"]["ai_drafting"])
        self.assertIn("AI assistance", m["disclosure"]["statement"])
        self.assertEqual(m["loops"], {"draft_retries": 0, "revisions": 0, "frozen": False})

    def test_no_drafting_turns_disclosure_flag_off(self):
        run.new("my-paper", self.intake(drafting=False))
        m = run.load("my-paper")
        self.assertFalse(m["drafting"])
        self.assertFalse(m["disclosure"]["ai_drafting"])

    def test_bad_slug_refused(self):
        for slug in ("../x", "a/b", "AB", "ab", "has space"):
            with self.assertRaises(Problem, msg=slug):
                run.new(slug, self.intake())
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "runs")))
        with self.assertRaises(Problem):
            run.approved("../x", "research")

    def test_existing_run_refused(self):
        run.new("my-paper", self.intake())
        with self.assertRaises(Problem):
            run.new("my-paper", self.intake())

    def test_load_rejects_missing_disclosure_when_drafting(self):
        d = run.new("my-paper", self.intake())
        p = os.path.join(d, "run.json")
        with open(p, encoding="utf-8") as f:
            m = json.load(f)
        del m["disclosure"]
        with open(p, "w", encoding="utf-8") as f:
            json.dump(m, f)
        with self.assertRaises(Problem):
            run.load("my-paper")

    def test_words_out_of_range(self):
        for w in (999, 15001):
            with self.assertRaises(Problem, msg=str(w)):
                run.new("my-paper", self.intake(words=w))
        self.assertFalse(os.path.exists(paths.run_dir("my-paper")))

    def test_bad_paper_type_and_missing_topic(self):
        with self.assertRaises(Problem):
            run.new("my-paper", self.intake(paper_type="poem"))
        with self.assertRaises(Problem):
            run.new("my-paper", {"topic": ""})

    def test_approved_false_until_file(self):
        d = run.new("my-paper", self.intake())
        self.assertFalse(run.approved("my-paper", "research"))
        with open(os.path.join(d, "approvals", "research.json"), "w", encoding="utf-8") as f:
            f.write('{"stage": "research", "approved_by": "human"}\n')
        self.assertTrue(run.approved("my-paper", "research"))
        self.assertFalse(run.approved("my-paper", "plan"))

    def test_approved_unknown_name_refused(self):
        run.new("my-paper", self.intake())
        for name in ("draft", "../run", "a/b"):
            with self.assertRaises(Problem, msg=name):
                run.approved("my-paper", name)


if __name__ == "__main__":
    unittest.main()
