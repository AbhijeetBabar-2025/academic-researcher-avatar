import json
import os
import tempfile
import unittest
from unittest import mock

from ara import cost, paths, run
from ara.util import Problem

FIXTURE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fixtures", "transcript.jsonl")


class CostTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        patcher = mock.patch.dict(os.environ, {"ARA_WORKSPACE": self.tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_measure_dedupes_by_message_id(self):
        line = cost.measure([FIXTURE])
        self.assertEqual(line["tokens"]["total"], 3165)
        self.assertEqual(line["turns"], 2)

    def test_check_thresholds(self):
        for cap, want in ((100000, 0), (3500, 1), (3000, 2)):
            slug = "cap-%d" % cap
            run.new(slug, {"topic": "t", "token_cap": cap})
            self.assertEqual(cost.check(slug, [FIXTURE]), want, cap)

    def test_check_appends_to_cost_jsonl(self):
        run.new("my-paper", {"topic": "t", "token_cap": 100000})
        cost.check("my-paper", [FIXTURE])
        cost.check("my-paper", [FIXTURE])
        with open(os.path.join(paths.run_dir("my-paper"), "cost.jsonl"), encoding="utf-8") as f:
            lines = [json.loads(x) for x in f if x.strip()]
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0]["task"], "my-paper")
        self.assertEqual(lines[0]["tokens"]["total"], 3165)

    def test_missing_transcript_is_a_problem(self):
        with self.assertRaises(Problem):
            cost.measure([os.path.join(self.tmp.name, "nope.jsonl")])


if __name__ == "__main__":
    unittest.main()
