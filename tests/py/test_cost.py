import io
import json
import os
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from ara import cli, cost, paths, run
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

    def _env(self, **env):
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _folder(self, name):
        d = os.path.join(self.tmp.name, name)
        os.makedirs(d, exist_ok=True)
        return d

    def _copy(self, dest, mtime=None, replace=None):
        with open(FIXTURE, encoding="utf-8") as f:
            text = f.read()
        if replace:
            text = text.replace(*replace)
        with open(dest, "w", encoding="utf-8") as f:
            f.write(text)
        if mtime is not None:
            os.utime(dest, (mtime, mtime))
        return dest

    def test_encode_project(self):
        self.assertEqual(cost.encode_project("/Users/a.b/My Papers/ara_x-1"), "-Users-a-b-My-Papers-ara-x-1")

    def test_session_picks_newest(self):
        d = self._folder("tx")
        self._env(ARA_FIXTURES=os.path.join(self.tmp.name, "fx.json"), ARA_TRANSCRIPT_DIR=d)
        now = time.time()
        self._copy(os.path.join(d, "old.jsonl"), now - 100)
        self._copy(os.path.join(d, "new.jsonl"), now)
        os.makedirs(os.path.join(d, "sub"))
        self._copy(os.path.join(d, "sub", "agent.jsonl"), now + 100)
        with open(os.path.join(d, "notes.txt"), "w") as f:
            f.write("x")
        os.utime(os.path.join(d, "notes.txt"), (now + 200, now + 200))
        self.assertEqual(cost.session_transcript("my-paper"), os.path.join(d, "new.jsonl"))

    def test_override_needs_fixtures(self):
        cfg = os.path.join(self.tmp.name, "cfg")
        proj = os.path.join(cfg, "projects", cost.encode_project(os.getcwd()))
        os.makedirs(proj)
        self._copy(os.path.join(proj, "s.jsonl"))
        self._env(ARA_TRANSCRIPT_DIR=os.path.join(self.tmp.name, "x"), CLAUDE_CONFIG_DIR=cfg)
        os.environ.pop("ARA_FIXTURES", None)
        self.assertEqual(cost.session_transcript("my-paper"), os.path.join(proj, "s.jsonl"))

    def test_no_transcript_is_a_problem(self):
        d = self._folder("empty")
        self._env(ARA_FIXTURES=os.path.join(self.tmp.name, "fx.json"), ARA_TRANSCRIPT_DIR=d)
        with self.assertRaises(Problem) as ctx:
            cost.session_transcript("my-paper")
        self.assertIn("no Claude Code transcript", ctx.exception.what)
        self.assertIn(d, ctx.exception.why)
        self.assertIn("python3 -m ara cost my-paper <transcript.jsonl>", ctx.exception.fix)

    def test_partial_last_line(self):
        path = self._copy(os.path.join(self.tmp.name, "partial.jsonl"))
        with open(path, "a", encoding="utf-8") as f:
            f.write('{"type": "assist')
        self.assertEqual(cost.measure([path])["tokens"]["total"], 3165)

    def test_run_total_per_session(self):
        lines = [{"sessions": ["a"], "tokens": {"total": 100}}, {"sessions": ["a"], "tokens": {"total": 300}},
                 {"sessions": ["b"], "tokens": {"total": 50}}]
        self.assertEqual(cost.run_total(lines), 350)
        self.assertEqual(cost.run_total(lines + [{"tokens": {"total": 7}}, {"sessions": [], "tokens": {"total": 9}}]),
                         359)

    def test_read_lines_skips_malformed(self):
        run.new("my-paper", {"topic": "t", "token_cap": 100000})
        self.assertEqual(cost.read_lines("my-paper"), [])
        with open(os.path.join(paths.run_dir("my-paper"), "cost.jsonl"), "w", encoding="utf-8") as f:
            f.write('{"sessions":["a"],"tokens":{"total":5}}\n[1]\n{"tokens":{"total":"x"}}\n{"bro\n'
                    '{"sessions":["b"],"tokens":{"total":6}}\n')
        self.assertEqual([x["tokens"]["total"] for x in cost.read_lines("my-paper")], [5, 6])

    def test_read_lines_non_utf8(self):
        run.new("my-paper", {"topic": "t", "token_cap": 100000})
        with open(os.path.join(paths.run_dir("my-paper"), "cost.jsonl"), "wb") as f:
            f.write(b'{"sessions":["a"],"tokens":{"total":5}}\n\xff\xfe{"bad\n{"sessions":["b"],"tokens":{"total":6}}\n')
        self.assertEqual([x["tokens"]["total"] for x in cost.read_lines("my-paper")], [5, 6])

    def test_check_run_total_boundaries(self):
        # run total = earlier lines (other sessions) + 3165 from FIXTURE; cap 10000: 7999 -> 0, 8000 -> 1, 10000 -> 2
        for earlier, want in ((4834, 0), (4835, 1), (6835, 2)):
            slug = "edge-%d" % earlier
            run.new(slug, {"topic": "t", "token_cap": 10000})
            with open(os.path.join(paths.run_dir(slug), "cost.jsonl"), "w", encoding="utf-8") as f:
                f.write(json.dumps({"sessions": ["earlier"], "tokens": {"total": earlier}}) + "\n")
            with redirect_stdout(io.StringIO()):
                self.assertEqual(cost.check(slug, [FIXTURE]), want, earlier)

    def test_check_thresholds_across_sessions(self):
        run.new("my-paper", {"topic": "t", "token_cap": 5000})
        self.assertEqual(cost.check("my-paper", [FIXTURE]), 0)
        other = self._copy(os.path.join(self.tmp.name, "other.jsonl"), replace=('"sessionId":"s1"', '"sessionId":"other"'))
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(cost.check("my-paper", [other]), 2)
        self.assertIn("COST: 6,330 / 5,000 tokens (126%). This session: 3,165.", out.getvalue())

    def test_cli_session(self):
        run.new("my-paper", {"topic": "t", "token_cap": 100000})
        d = self._folder("tx")
        self._env(ARA_FIXTURES=os.path.join(self.tmp.name, "fx.json"), ARA_TRANSCRIPT_DIR=d)
        self._copy(os.path.join(d, "s.jsonl"))
        with redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["cost", "my-paper", "--session"]), 0)
        with open(os.path.join(paths.run_dir("my-paper"), "cost.jsonl"), encoding="utf-8") as f:
            self.assertEqual(json.loads(f.read().splitlines()[-1])["tokens"]["total"], 3165)
        for argv in (["cost", "my-paper"], ["cost", "my-paper", "--session", "x.jsonl"]):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as ctx:
                cli.main(argv)
            self.assertEqual(ctx.exception.code, 2, argv)
        os.remove(os.path.join(d, "s.jsonl"))
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(cli.main(["cost", "my-paper", "--session"]), 1)
        self.assertIn("WHAT:", err.getvalue())


if __name__ == "__main__":
    unittest.main()
