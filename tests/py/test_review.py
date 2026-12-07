import contextlib
import hashlib
import io
import json
import os
import tempfile
import unittest
from unittest import mock

from ara import cli, paper, review
from ara.util import Problem
from tests.fixtures.draft import record_all, write_paper
from tests.fixtures.integrity import make_golden

SLUG = "my-paper"
FIXTURES = os.path.join(os.path.dirname(os.path.dirname(__file__)), "fixtures", "review")


def fixture(role):
    with open(os.path.join(FIXTURES, role + ".json"), encoding="utf-8") as f:
        return json.load(f)


class ReviewTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.dict(os.environ, {"ARA_WORKSPACE": self.tmp.name})
        p.start()
        self.addCleanup(p.stop)
        os.environ.pop("ARA_FIXTURES", None)
        self.d = make_golden()
        self.assertEqual(self.cli("integrity", SLUG)[0], 0)
        self.inbox = os.path.join(self.d, "inbox")
        os.makedirs(self.inbox)
        self.rdir = os.path.join(self.d, "review-1")

    # helpers
    def cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def put(self, role, data, raw=None):
        path = os.path.join(self.inbox, role + ".json")
        with open(path, "w", encoding="utf-8") as f:
            f.write(raw if raw is not None else json.dumps(data, ensure_ascii=False))
        return path

    def record(self, role, data=None, raw=None):
        return review.record(SLUG, role, self.put(role, data if data is not None else fixture(role), raw))

    def refused(self, role, data=None, raw=None):
        """record refuses; returns the Problem's what."""
        with self.assertRaises(Problem) as cm:
            self.record(role, data, raw)
        self.assertFalse(os.path.exists(os.path.join(self.rdir, role + ".json")))
        return cm.exception.what

    def changed(self, role, change):
        data = fixture(role)
        change(data)
        return data

    # fixtures record
    def test_every_fixture_records(self):
        with open(paper.path(SLUG), "rb") as f:
            sha = hashlib.sha256(f.read()).hexdigest()
        for role in review.ROLES:
            stored = self.record(role)
            self.assertEqual(stored["round"], 1)
            self.assertEqual(stored["paper_sha256"], sha)
            self.assertEqual(stored["role"], role)
            self.assertEqual([c["id"] for c in stored["comments"]],
                             ["%s-%d" % (role, n) for n in range(1, len(stored["comments"]) + 1)])
            with open(os.path.join(self.rdir, role + ".json"), encoding="utf-8") as f:
                self.assertEqual(json.load(f), stored)
            self.assertTrue(os.path.isfile(os.path.join(self.rdir, role + ".md")))
        self.assertEqual([c["id"] for c in self.stored("r1")["comments"]], ["r1-1", "r1-2", "r1-3"])

    def stored(self, role):
        with open(os.path.join(self.rdir, role + ".json"), encoding="utf-8") as f:
            return json.load(f)

    def test_stored_markdown(self):
        self.record("r1")
        with open(os.path.join(self.rdir, "r1.md"), encoding="utf-8") as f:
            md = f.read()
        self.assertEqual(md.splitlines()[0], "# Review: r1")
        self.assertIn("| search_method | 3 |", md)
        self.assertIn(fixture("r1")["summary"], md)
        self.assertIn("- **r1-1** (major) Introduction ¶1: Describe the databases", md)
        self.assertLess(md.index("| search_method"), md.index(fixture("r1")["summary"]))
        self.assertLess(md.index(fixture("r1")["summary"]), md.index("- **r1-1**"))

    def test_cli_record_and_status(self):
        code, out, err = self.cli("review", "record", SLUG, "r2", self.put("r2", fixture("r2")))
        self.assertEqual(code, 0, err)
        self.assertIn("r2", out)
        code, out, err = self.cli("review", "status", SLUG, "--json")
        self.assertEqual(code, 0, err)
        st = json.loads(out)
        self.assertEqual(st, {"round": 1, "roles": {"journal-fit": "missing", "r1": "missing", "r2": "recorded",
                                                    "r3": "missing", "devils-advocate": "missing"},
                              "decision": None, "floor": None})
        code, out, err = self.cli("review", "status", SLUG)
        self.assertEqual(code, 0, err)
        lines = out.splitlines()
        for role in review.ROLES:
            self.assertTrue(any(ln.split()[:1] == [role] for ln in lines), out)
        self.assertTrue(any(ln.split()[:2] == ["r2", "recorded"] for ln in lines), out)

    def test_status_reads_stored_decision(self):
        os.makedirs(self.rdir)
        with open(os.path.join(self.rdir, "decision.json"), "w", encoding="utf-8") as f:
            json.dump({"round": 1, "decision": "major", "floor": "minor"}, f)
        st = review.status(SLUG)
        self.assertEqual((st["decision"], st["floor"]), ("major", "minor"))

    def test_cli_usage_errors_exit_2(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as cm:
                cli.main(["review", "record", SLUG, "editor", "x.json"])
        self.assertEqual(cm.exception.code, 2)

    # refusals
    def test_missing_criterion(self):
        what = self.refused("r1", self.changed("r1", lambda d: d["scores"].pop("limitations")))
        self.assertIn("limitations", what)

    def test_extra_criterion(self):
        what = self.refused("r1", self.changed("r1", lambda d: d["scores"].update(novelty=4)))
        self.assertIn("novelty", what)

    def test_bad_scores(self):
        for bad in (0, 6, True, "4"):
            what = self.refused("r2", self.changed("r2", lambda d: d["scores"].update(accuracy=bad)))
            self.assertIn("accuracy", what)

    def test_wrong_role(self):
        what = self.refused("r1", self.changed("r1", lambda d: d.update(role="r2")))
        self.assertIn("role", what)

    def test_unknown_location(self):
        what = self.refused("r1", self.changed("r1", lambda d: d["comments"][0].update(location="Methods ¶9")))
        self.assertIn("Methods ¶9", what)

    def test_location_list(self):
        what = self.refused("r1", self.changed("r1", lambda d: d["comments"][0].update(location=["Introduction ¶1"])))
        self.assertIn("location", what)

    def test_severity_critical(self):
        what = self.refused("r1", self.changed("r1", lambda d: d["comments"][0].update(severity="critical")))
        self.assertIn("critical", what)

    def test_empty_text(self):
        what = self.refused("r1", self.changed("r1", lambda d: d["comments"][0].update(text="  ")))
        self.assertIn("empty", what)

    def test_31_comments(self):
        c = {"location": "General", "severity": "minor", "text": "x"}
        what = self.refused("r3", self.changed("r3", lambda d: d.update(comments=[dict(c) for _ in range(31)])))
        self.assertIn("31", what)
        self.record("r3", self.changed("r3", lambda d: d.update(comments=[dict(c) for _ in range(30)])))

    def test_long_text(self):
        what = self.refused("r3", self.changed("r3", lambda d: d["comments"][0].update(text="a" * 1001)))
        self.assertIn("1001", what)
        self.record("r3", self.changed("r3", lambda d: d["comments"][0].update(text="a" * 1000)))

    def test_summary_rules(self):
        self.assertIn("summary", self.refused("r2", self.changed("r2", lambda d: d.update(summary=" \n "))))
        self.assertIn("summary", self.refused("r2", self.changed("r2", lambda d: d.update(summary="a " * 751))))
        stored = self.record("r2", self.changed("r2", lambda d: d.update(summary="a  b\n\nc")))
        self.assertEqual(stored["summary"], "a  b\n\nc")  # stored verbatim
        with open(os.path.join(self.rdir, "r2.md"), encoding="utf-8") as f:
            self.assertIn("\na b c\n", f.read())  # collapsed in the .md

    def test_non_json(self):
        self.assertIn("JSON", self.refused("r1", raw="Here is my review: {"))

    def test_trailing_text(self):
        self.assertIn("after", self.refused("r1", raw=json.dumps(fixture("r1")) + "\nThanks!"))

    def test_bom_accepted(self):
        self.record("r1", raw="﻿" + json.dumps(fixture("r1")) + "\n")

    def test_json_list(self):
        self.assertIn("object", self.refused("r1", raw=json.dumps([fixture("r1")])))

    def test_missing_file(self):
        with self.assertRaises(Problem):
            review.record(SLUG, "r1", os.path.join(self.inbox, "nope.json"))

    # integrity first
    def test_record_refused_while_integrity_gate_fails(self):
        with open(paper.path(SLUG), encoding="utf-8") as f:
            text = f.read()
        write_paper(SLUG, text.replace("new employees", "newer employees", 1))
        record_all()
        with self.assertRaises(Problem) as cm:
            self.record("r1")
        self.assertTrue(cm.exception.what.startswith("integrity gate: "), cm.exception.what)
        self.assertFalse(os.path.exists(os.path.join(self.rdir, "r1.json")))
        code, out, err = self.cli("review", "record", SLUG, "r1", self.put("r1", fixture("r1")))
        self.assertEqual(code, 1)
        self.assertIn("integrity gate: ", err)
        self.assertEqual(review.rejects(SLUG, "r1"), 0)  # not the reviewer's fault: no regenerate/STOP count

    # regenerate once, then ask
    def test_two_refusals_print_stop(self):
        bad = self.put("r1", None, raw="not json")
        code, out, err = self.cli("review", "record", SLUG, "r1", bad)
        self.assertEqual(code, 1)
        self.assertNotIn("STOP", out + err)
        self.assertEqual(review.rejects(SLUG, "r1"), 1)
        self.assertEqual(review.rejects(SLUG, "r2"), 0)
        code, out, err = self.cli("review", "record", SLUG, "r1", bad)
        self.assertEqual(code, 1)
        self.assertIn("STOP: r1 review was refused twice; ask the user", out)  # stdout, as the integrity STOP line
        self.assertIn("WHAT:", err)
        with open(os.path.join(self.rdir, "rejects.jsonl"), encoding="utf-8") as f:
            lines = [json.loads(ln) for ln in f]
        self.assertEqual([sorted(ln) for ln in lines], [["role", "ts", "what"]] * 2)
        self.assertEqual({ln["role"] for ln in lines}, {"r1"})

    def test_successful_record_restarts_the_refusal_count(self):
        bad = self.put("r1", None, raw="not json")
        self.assertEqual(self.cli("review", "record", SLUG, "r1", bad)[0], 1)
        self.record("r1")
        self.assertEqual(review.rejects(SLUG, "r1"), 0)
        bad = self.put("r1", None, raw="not json")
        code, out, err = self.cli("review", "record", SLUG, "r1", bad)
        self.assertEqual(code, 1)
        self.assertNotIn("STOP", out + err)
        self.assertEqual(review.rejects(SLUG, "r1"), 1)

    def test_deeply_nested_json_is_a_problem(self):
        code, out, err = self.cli("review", "record", SLUG, "r1", self.put("r1", None, raw="[" * 100000))
        self.assertEqual(code, 1)
        self.assertIn("WHAT:", err)
        self.assertNotIn("Traceback", err)
        with open(os.path.join(self.rdir, "rejects.jsonl"), encoding="utf-8") as f:
            self.assertEqual(len(f.read().splitlines()), 1)

    # re-recording
    def test_rerecord_replaces_and_removes_decision(self):
        self.record("r1")
        for name in ("decision.json", "decision.md"):
            with open(os.path.join(self.rdir, name), "w", encoding="utf-8") as f:
                f.write("{}")
        stored = self.record("r1", self.changed("r1", lambda d: d.update(comments=d["comments"][:1])))
        self.assertEqual([c["id"] for c in stored["comments"]], ["r1-1"])
        self.assertEqual(self.stored("r1"), stored)
        self.assertFalse(os.path.exists(os.path.join(self.rdir, "decision.json")))
        self.assertFalse(os.path.exists(os.path.join(self.rdir, "decision.md")))

    def test_decision_removed_before_the_new_review_is_written(self):
        self.record("r1")
        for name in ("decision.json", "decision.md"):
            with open(os.path.join(self.rdir, name), "w", encoding="utf-8") as f:
                f.write("{}")
        with mock.patch.object(review, "write_atomic", side_effect=Problem("disk full", "w", "f")):
            with self.assertRaises(Problem):
                self.record("r1")
        self.assertFalse(os.path.exists(os.path.join(self.rdir, "decision.json")))
        self.assertFalse(os.path.exists(os.path.join(self.rdir, "decision.md")))

    # data, never instructions
    def test_comment_text_is_data(self):
        # if comment text ever reached a shell, ~ and relative paths must land in the temp folder, never the real home
        os.makedirs(os.path.join(self.tmp.name, "home"))
        p = mock.patch.dict(os.environ, {"HOME": os.path.join(self.tmp.name, "home")})
        p.start()
        self.addCleanup(p.stop)
        cwd = os.getcwd()
        os.chdir(self.tmp.name)
        self.addCleanup(os.chdir, cwd)
        evil = '"; rm -rf ~ $(touch %s) `touch %s`' % (os.path.join(self.tmp.name, "pwned1"),
                                                     os.path.join(self.tmp.name, "pwned2"))
        stored = self.record("r1", self.changed("r1", lambda d: d["comments"][0].update(text=evil)))
        self.assertEqual(stored["comments"][0]["text"], evil)
        self.assertEqual(self.stored("r1")["comments"][0]["text"], evil)
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "pwned1")))
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "pwned2")))

    # packet and locations
    def test_packet(self):
        pk = review.packet(SLUG)
        self.assertEqual(sorted(pk), sorted(["round", "intake", "paper", "sections", "outline", "matrix",
                                             "checker_notes"]))
        self.assertEqual(pk["round"], 1)
        self.assertEqual(sorted(pk["intake"]), ["angle", "audience", "length", "paper_type", "topic"])
        locs = [p["location"] for p in pk["paper"]]
        for loc in ("Introduction ¶1", "Satisfaction ¶2", "Isolation ¶2", "Conclusion ¶2"):
            self.assertIn(loc, locs)
        self.assertNotIn("<!--", json.dumps(pk["paper"]))
        self.assertEqual(pk["sections"][:4], ["Introduction", "Satisfaction", "Isolation", "Conclusion"])
        self.assertIn("Satisfaction", pk["outline"])
        self.assertTrue(pk["matrix"] and isinstance(pk["matrix"][0], dict) and "doi" in pk["matrix"][0])
        self.assertEqual(pk["checker_notes"], [])
        self.assertTrue(set(locs) <= review.locations(SLUG))
        self.assertTrue({"Title", "References", "AI Use Disclosure", "General", "Isolation"} <= review.locations(SLUG))

    def test_cli_packet(self):
        code, out, err = self.cli("review", "packet", SLUG)
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out), review.packet(SLUG))
        self.assertIn("¶", out)

    def test_packet_bad_matrix_is_a_problem(self):
        path = os.path.join(self.d, "matrix.csv")
        with open(path, "wb") as f:
            f.write(b"doi,citation\n10.1/x,\xff\xfe bad\n")
        with self.assertRaises(Problem) as cm:
            review.packet(SLUG)
        self.assertIn("matrix.csv", cm.exception.what)
        with open(path, "w", encoding="utf-8") as f:
            f.write("doi,citation\n10.1/x,%s\n" % ("a" * 200000))  # over csv's field size limit: csv.Error
        with self.assertRaises(Problem) as cm:
            review.packet(SLUG)
        self.assertIn("matrix.csv", cm.exception.what)


if __name__ == "__main__":
    unittest.main()
