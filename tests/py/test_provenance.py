import contextlib
import hashlib
import io
import json
import os
import tempfile
import unittest
from unittest import mock

from ara import cli, paper, provenance
from ara.util import Problem
from tests.py.test_gate_plan import OUTLINE
from tests.py.test_gate_research import approve, make_run
from tests.py.test_paper import PAPER


class ProvenanceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.dict(os.environ, {"ARA_WORKSPACE": self.tmp.name})
        p.start()
        self.addCleanup(p.stop)
        os.environ.pop("ARA_FIXTURES", None)
        self.d = make_run()
        approve(self.d, "research")
        with open(os.path.join(self.d, "outline.md"), "w", encoding="utf-8") as f:
            f.write(OUTLINE)
        with open(os.path.join(self.d, "paper.md"), "w", encoding="utf-8") as f:
            f.write(PAPER)
        self.log = os.path.join(self.d, "provenance.jsonl")

    def cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def lines(self):
        with open(self.log, encoding="utf-8") as f:
            return [json.loads(x) for x in f.read().splitlines()]

    def test_record_appends_exactly_one_valid_line_with_the_section_hash(self):
        want = paper.parse(PAPER).sections[1]
        line = provenance.record("my-paper", "satisfaction")
        self.assertEqual(self.lines(), [line])
        self.assertEqual(line["section"], "Satisfaction")
        self.assertEqual(line["author"], "ai")
        self.assertEqual(line["sha256"], want.sha256)
        self.assertEqual(line["words"], want.words)
        self.assertRegex(line["ts"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        provenance.record("my-paper", "Satisfaction", "user")
        self.assertEqual([x["author"] for x in self.lines()], ["ai", "user"])
        lines, problems = provenance.load("my-paper")
        self.assertEqual((len(lines), problems), (2, []))

    def test_sha_matches_a_hash_taken_by_hand(self):
        line = provenance.record("my-paper", "Conclusion")
        self.assertEqual(line["sha256"], hashlib.sha256(b"Gains depend on who chooses.").hexdigest())

    def test_unknown_section_names_the_sections_that_exist(self):
        with self.assertRaises(Problem) as c:
            provenance.record("my-paper", "Methods")
        self.assertIn("Methods", c.exception.what)
        for name in ("Introduction", "Satisfaction", "Isolation", "Conclusion"):
            self.assertIn(name, c.exception.why + c.exception.fix)
        self.assertFalse(os.path.exists(self.log))

    def test_bad_author_and_missing_paper_are_problems(self):
        with self.assertRaises(Problem) as c:
            provenance.record("my-paper", "Isolation", "robot")
        self.assertIn("robot", c.exception.what)
        os.remove(os.path.join(self.d, "paper.md"))
        with self.assertRaises(Problem) as c:
            provenance.record("my-paper", "Isolation")
        self.assertIn("paper.md", c.exception.what)
        self.assertFalse(os.path.exists(self.log))

    def test_load_reports_missing_and_invalid_lines(self):
        lines, problems = provenance.load("my-paper")
        self.assertEqual(lines, [])
        self.assertEqual(len(problems), 1)
        good = {"ts": "2026-01-01T00:00:00Z", "section": "A", "author": "ai", "sha256": "a" * 64, "words": 3}
        bad = [dict(good, author="bot"), dict(good, sha256="xyz"), dict(good, words=-1), dict(good, words=True),
               {k: v for k, v in good.items() if k != "ts"}]
        with open(self.log, "w", encoding="utf-8") as f:
            f.write(json.dumps(good) + "\nnot json\n[1]\n" + "".join(json.dumps(b) + "\n" for b in bad))
        lines, problems = provenance.load("my-paper")
        self.assertEqual(lines, [good])
        self.assertEqual(len(problems), 7)

    def test_missing_file_fix_never_offers_all_and_says_ask_the_user(self):
        _, problems = provenance.load("my-paper")
        fix = problems[0].fix
        self.assertNotIn("--all", fix)
        self.assertIn("stop and ask the user", fix)

    def test_invalid_line_fix_says_ask_the_user_not_remove_the_line(self):
        with open(self.log, "w", encoding="utf-8") as f:
            f.write("not json\n")
        _, problems = provenance.load("my-paper")
        self.assertEqual(len(problems), 1)
        self.assertNotIn("remove the line", problems[0].fix)
        self.assertIn("stop and ask the user", problems[0].fix)

    def test_cli_record_sections_all_and_usage(self):
        code, out, err = self.cli("draft", "record", "my-paper", "Introduction", "isolation")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual([x["section"] for x in self.lines()], ["Introduction", "Isolation"])
        code, _, err = self.cli("draft", "record", "my-paper", "Nope", "Conclusion")
        self.assertEqual(code, 1)
        self.assertEqual(len(self.lines()), 2)  # all-or-nothing
        code, _, _ = self.cli("draft", "record", "my-paper", "--all", "--author", "user")
        self.assertEqual(code, 0)
        new = self.lines()[2:]
        self.assertEqual([x["section"] for x in new], ["Introduction", "Satisfaction", "Isolation", "Conclusion"])
        self.assertEqual({x["author"] for x in new}, {"user"})
        with self.assertRaises(SystemExit) as c, contextlib.redirect_stderr(io.StringIO()):
            cli.main(["draft", "record", "my-paper"])
        self.assertEqual(c.exception.code, 2)
        with self.assertRaises(SystemExit) as c, contextlib.redirect_stderr(io.StringIO()):
            cli.main(["draft", "record", "my-paper", "--all", "Introduction"])
        self.assertEqual(c.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
