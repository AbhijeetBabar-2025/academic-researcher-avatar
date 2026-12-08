import io
import json
import os
import re
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from ara import cli, gates, paths, run

TEMPLATE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                        "templates", "rq-brief.md")
SAMPLE = {
    "Question": "How do family firms adopt digital tools?",
    "Sub-questions": "- What slows adoption?\n- What speeds it up?",
    "Inclusion criteria": "- Peer-reviewed studies of family firms",
    "Exclusion criteria": "- Opinion pieces",
    "Search phrases": "- family firm digital adoption\n- family business digital transformation\n"
                      "- family enterprise technology uptake",
    "Years": "2015-2024",
}


def brief(overrides=None, drop=()):
    parts = dict(SAMPLE)
    parts.update(overrides or {})
    return "".join("## %s\n%s\n\n" % (k, v) for k, v in parts.items() if k not in drop)


class GateResearchPlanTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        patcher = mock.patch.dict(os.environ, {"ARA_WORKSPACE": self.tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)
        run.new("my-paper", {"topic": "family firms", "year_from": 2015, "year_to": 2024})

    def write(self, text):
        with open(os.path.join(paths.run_dir("my-paper"), "rq-brief.md"), "w", encoding="utf-8") as f:
            f.write(text)

    def gate(self):
        return gates.run_gate("research-plan", "my-paper")

    def text(self):
        return " ".join("%s %s %s" % (p.what, p.why, p.fix) for p in self.gate())

    def test_filled_brief_passes(self):
        self.write(brief())
        self.assertEqual(self.gate(), [])

    def test_missing_file_is_one_problem_pointing_to_template(self):
        problems = self.gate()
        self.assertEqual(len(problems), 1)
        self.assertIn("rq-brief.md", problems[0].what)
        self.assertIn("python3 -m ara template rq-brief my-paper", problems[0].fix)

    def test_each_missing_section_fails_naming_it(self):
        for name in SAMPLE:
            self.write(brief(drop=(name,)))
            problems = self.gate()
            self.assertEqual(len(problems), 1, name)
            self.assertIn("## " + name, problems[0].what)

    def test_empty_section_fails(self):
        self.write(brief({"Question": ""}))
        self.assertIn("## Question", self.text())

    def test_comment_only_section_counts_as_empty(self):
        self.write(brief({"Exclusion criteria": "<!-- hint -->"}))
        problems = self.gate()
        self.assertEqual(len(problems), 1)
        self.assertIn("## Exclusion criteria", problems[0].what)

    def test_copied_unfilled_template_fails_every_section(self):
        with open(TEMPLATE, encoding="utf-8") as f:
            self.write(f.read())
        self.assertGreaterEqual(len(self.gate()), 6)

    def test_template_has_six_headings_with_hints(self):
        with open(TEMPLATE, encoding="utf-8") as f:
            lines = f.read().splitlines()
        self.assertEqual([l for l in lines if l.startswith("## ")],
                         ["## " + k for k in SAMPLE])
        self.assertEqual(len([l for l in lines if l.startswith("<!--") and l.endswith("-->")]), 6)

    def test_template_filled_with_sample_passes(self):
        with open(TEMPLATE, encoding="utf-8") as f:
            text = f.read()
        for name, body in SAMPLE.items():
            text = text.replace("## %s\n" % name, "## %s\n%s\n" % (name, body))
        self.write(text)
        self.assertEqual(self.gate(), [])

    def test_two_phrases_fail(self):
        self.write(brief({"Search phrases": "- one phrase\n- another phrase"}))
        self.assertIn("## Search phrases", self.text())

    def test_duplicate_phrases_count_once(self):
        self.write(brief({"Search phrases": "- Family Firm\n- family firm\n- other phrase"}))
        self.assertIn("## Search phrases", self.text())

    def test_non_bullet_lines_are_not_phrases(self):
        self.write(brief({"Search phrases": "a b\nc d\ne f"}))
        self.assertIn("## Search phrases", self.text())

    def test_years_mismatch_fails(self):
        self.write(brief({"Years": "2010-2024"}))
        problems = self.gate()
        self.assertEqual(len(problems), 1)
        self.assertIn("## Years", problems[0].what)
        self.assertIn("2015-2024", problems[0].fix)

    def test_years_may_sit_in_a_sentence(self):
        self.write(brief({"Years": "Published 2015-2024 only"}))
        self.assertEqual(self.gate(), [])

    def test_all_problems_reported_together(self):
        self.write(brief({"Years": "2000-2001", "Search phrases": "- a"}, drop=("Question",)))
        self.assertEqual(len(self.gate()), 3)


class GateOtherTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        patcher = mock.patch.dict(os.environ, {"ARA_WORKSPACE": self.tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = cli.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_intake_gate_passes_for_valid_run(self):
        run.new("my-paper", {"topic": "family firms"})
        self.assertEqual(gates.run_gate("intake", "my-paper"), [])
        self.assertEqual(self.cli("gate", "intake", "my-paper")[0], 0)

    def test_intake_gate_reports_load_problem(self):
        problems = gates.run_gate("intake", "no-such-run")
        self.assertEqual(len(problems), 1)
        self.assertIn("no run no-such-run", problems[0].what)

    def test_intake_gate_fails_on_invalid_manifest(self):
        d = run.new("my-paper", {"topic": "family firms"})
        p = os.path.join(d, "run.json")
        with open(p, encoding="utf-8") as f:
            m = json.load(f)
        m["year_from"], m["year_to"] = 2030, 2020
        with open(p, "w", encoding="utf-8") as f:
            json.dump(m, f)
        self.assertEqual(len(gates.run_gate("intake", "my-paper")), 1)

    def test_unbuilt_gates_fail_closed(self):
        run.new("my-paper", {"topic": "family firms"})
        self.assertEqual(set(gates._BUILT), set(gates.gate_names()))
        with mock.patch.object(gates, "_BUILT", {}):
            problems = gates.run_gate("intake", "my-paper")
        self.assertEqual(len(problems), 1)
        self.assertIn("gate intake is not implemented yet", problems[0].what)
        # finalize is built (ara/finalize.py): a run that has not reached it fails, without raising
        self.assertTrue(gates.run_gate("finalize", "my-paper"))
        self.assertEqual(self.cli("gate", "finalize", "my-paper")[0], 1)
        # revise is built (ara/gate2.py): a run that has not reached it fails, without raising
        self.assertTrue(gates.run_gate("revise", "my-paper"))
        self.assertEqual(self.cli("gate", "revise", "my-paper")[0], 1)

    def test_unknown_gate_is_usage_error_listing_names(self):
        run.new("my-paper", {"topic": "family firms"})
        code, _, err = self.cli("gate", "bogus", "my-paper")
        self.assertEqual(code, 2)
        for name in ("intake", "research-plan", "finalize"):
            self.assertIn(name, err)

    def test_cli_prints_every_problem_and_exits_1(self):
        run.new("my-paper", {"topic": "family firms"})
        with open(os.path.join(paths.run_dir("my-paper"), "rq-brief.md"), "w", encoding="utf-8") as f:
            f.write("## Question\nx\n")
        code, _, err = self.cli("gate", "research-plan", "my-paper")
        self.assertEqual(code, 1)
        self.assertGreaterEqual(len(re.findall(r"^WHAT:", err, re.M)), 5)

    def test_cli_passes_filled_brief(self):
        run.new("my-paper", {"topic": "family firms", "year_from": 2015, "year_to": 2024})
        with open(os.path.join(paths.run_dir("my-paper"), "rq-brief.md"), "w", encoding="utf-8") as f:
            f.write(brief())
        self.assertEqual(self.cli("gate", "research-plan", "my-paper")[0], 0)


if __name__ == "__main__":
    unittest.main()
