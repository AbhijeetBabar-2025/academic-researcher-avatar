import contextlib
import csv
import hashlib
import io
import json
import os
import re
import tempfile
import unittest
from unittest import mock

from ara import cli, decision, integrity, paper, review, revise
from ara.util import Problem
from tests.fixtures import rounds
from tests.fixtures.draft import record_all, write_paper
from tests.fixtures.integrity import make_golden

SLUG = "my-paper"
FIXTURES = os.path.join(os.path.dirname(os.path.dirname(__file__)), "fixtures", "review")


def fixture(role):
    with open(os.path.join(FIXTURES, role + ".json"), encoding="utf-8") as f:
        return json.load(f)


class ReviewCase(unittest.TestCase):
    """The golden run with integrity gate 1 passed, and helpers; tests/py/test_decision.py uses it too. No tests."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.dict(os.environ, {"ARA_WORKSPACE": self.tmp.name, "ARA_TEST_MODE": "1"})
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

    def stored(self, role):
        with open(os.path.join(self.rdir, role + ".json"), encoding="utf-8") as f:
            return json.load(f)

    # editor decision
    def record_round(self, change=None):
        for role in review.ROLES:
            data = fixture(role)
            if change:
                change(role, data)
            self.record(role, data)

    def editor(self, choice, rationale="Address r1-1 and devils-advocate-1 first.", raw=None):
        path = os.path.join(self.inbox, "editor.json")
        with open(path, "w", encoding="utf-8") as f:
            f.write(raw if raw is not None else json.dumps({"decision": choice, "rationale": rationale}))
        return path

    def decide(self, choice, rationale="Address r1-1 and devils-advocate-1 first.", raw=None):
        return decision.decide(SLUG, self.editor(choice, rationale, raw))

    def decide_refused(self, choice, rationale="Address r1-1 and devils-advocate-1 first.", raw=None):
        with self.assertRaises(Problem) as cm:
            self.decide(choice, rationale, raw)
        self.assertFalse(os.path.exists(os.path.join(self.rdir, "decision.json")))
        return cm.exception

    def decision_data(self):
        with open(os.path.join(self.rdir, "decision.json"), encoding="utf-8") as f:
            return json.load(f)


class ReviewTest(ReviewCase):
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
        self.assertTrue(out.strip().endswith(" " + os.path.join(self.rdir, "r2.md")), out)  # absolute: /paper passes it on
        code, out, err = self.cli("review", "status", SLUG, "--json")
        self.assertEqual(code, 0, err)
        st = json.loads(out)
        self.assertEqual(st, {"round": 1, "roles": {"journal-fit": "missing", "r1": "missing", "r2": "recorded",
                                                    "r3": "missing", "devils-advocate": "missing"},
                              "decision": None, "floor": None, "dir": self.rdir,
                              "packet": os.path.join(self.inbox, "packet.json")})
        code, out, err = self.cli("review", "status", SLUG)
        self.assertEqual(code, 0, err)
        lines = out.splitlines()
        for role in review.ROLES:
            self.assertTrue(any(ln.split()[:1] == [role] for ln in lines), out)
        self.assertTrue(any(ln.split()[:2] == ["r2", "recorded"] for ln in lines), out)
        self.assertEqual(lines[0], "round: 1 of 2")

    def test_status_prints_folder_and_packet(self):
        # a resumed session finds the round's files from status alone, with nothing taken from the conversation
        packet = os.path.join(self.d, "inbox", "packet.json")
        code, out, err = self.cli("review", "status", SLUG)
        self.assertEqual(code, 0, err)
        self.assertIn("folder: %s\n" % self.rdir, out)
        self.assertIn("packet: %s\n" % packet, out)
        code, out, err = self.cli("review", "status", SLUG, "--json")
        self.assertEqual(code, 0, err)
        st = json.loads(out)
        self.assertEqual((st["dir"], st["packet"]), (self.rdir, packet))
        self.assertTrue(os.path.isabs(st["dir"]) and os.path.isabs(st["packet"]))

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

    def test_missing_or_unreadable_inbox_file_is_not_a_refusal(self):
        for path in (os.path.join(self.inbox, "nope.json"), self.inbox):  # a typo, then a folder
            for _ in range(2):
                code, out, err = self.cli("review", "record", SLUG, "r1", path)
                self.assertEqual(code, 1)
                self.assertIn("WHAT:", err)
                self.assertNotIn("Traceback", err)
                self.assertNotIn("STOP", out + err)
            with self.assertRaises(Problem) as cm:
                review.record(SLUG, "r1", path)
            self.assertNotIsInstance(cm.exception, review.Refused)
        self.assertEqual(review.rejects(SLUG, "r1"), 0)
        self.assertFalse(os.path.exists(os.path.join(self.rdir, "rejects.jsonl")))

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

    def test_control_characters_never_reach_the_markdown(self):
        esc = "\x1b[2J\x1b]0;owned\x07\x9b31m\x00\x7f\r"
        def evil(role, d):
            d["summary"] = esc + d["summary"]
            if d["comments"]:
                d["comments"][0]["text"] = "Fix this" + esc + " now"
        self.record_round(evil)
        self.assertEqual(self.stored("r1")["comments"][0]["text"], "Fix this" + esc + " now")  # stored as given
        rationale = "First line r1-1." + esc + "\nSecond line devils-advocate-1."
        self.decide("minor", rationale)
        bad = re.compile(r"[\x00-\x09\x0b-\x1f\x7f-\x9f]")
        for name in [r + ".md" for r in review.ROLES] + ["decision.md"]:
            with open(os.path.join(self.rdir, name), encoding="utf-8", newline="") as f:
                md = f.read()
            self.assertIsNone(bad.search(md), "%s holds %r" % (name, bad.findall(md)))
        with open(os.path.join(self.rdir, "r1.md"), encoding="utf-8") as f:
            self.assertIn("Fix this[2J]0;owned31m now", f.read())
        with open(os.path.join(self.rdir, "decision.md"), encoding="utf-8") as f:
            # the \r that ends esc becomes a space
            self.assertIn("First line r1-1.[2J]0;owned31m \nSecond line devils-advocate-1.", f.read())
        self.assertEqual(self.decision_data()["rationale"], rationale)  # decision.json keeps it as given
        self.assertEqual(decision.gate(SLUG), [])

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
        self.assertIn("## Satisfaction", pk["outline"])  # outline.md as a list of lines
        self.assertTrue(all(isinstance(p["text"], list) for p in pk["paper"]))
        refs = next(p["text"] for p in pk["paper"] if p["location"] == "References")
        self.assertEqual(len(refs), 2)  # one item per reference
        self.assertTrue(refs[0].startswith("Jones, B. (2021)."), refs)
        self.assertTrue(pk["matrix"] and isinstance(pk["matrix"][0], dict) and "doi" in pk["matrix"][0])
        self.assertEqual(pk["checker_notes"], [])
        self.assertTrue(set(locs) <= review.locations(SLUG))
        self.assertTrue({"Title", "References", "AI Use Disclosure", "General", "Isolation"} <= review.locations(SLUG))

    def test_cli_packet(self):
        code, out, err = self.cli("review", "packet", SLUG)
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out), review.packet(SLUG))
        self.assertIn("¶", out)

    def packet_lines(self):
        """Write the packet with the CLI; (printed path, its lines)."""
        code, out, err = self.cli("review", "packet", SLUG, "--out")
        self.assertEqual(code, 0, err)
        path = out.strip()
        self.assertEqual(path, os.path.join(self.d, "inbox", "packet.json"))
        self.assertTrue(os.path.isabs(path))
        with open(path, encoding="utf-8") as f:
            text = f.read()
        self.assertEqual(json.loads(text), review.packet(SLUG))
        self.assertEqual(sorted(os.listdir(os.path.dirname(path))), ["packet.json"])  # no temporary file left
        return path, text.splitlines()

    def assert_short_lines(self, lines):
        longest = max(len(ln) for ln in lines)
        self.assertLessEqual(longest, review.MAX_LINE, "a packet.json line has %d characters" % longest)

    def test_cli_packet_out_writes_the_inbox_file(self):
        _, lines = self.packet_lines()
        self.assert_short_lines(lines)
        pk = review.packet(SLUG)
        doc = paper.read(SLUG)
        body = {integrity._where(s, i): p.text for s, i, p in integrity._paragraphs(doc)}
        self.assertTrue(any(len(t) > review.MAX_PIECE for t in body.values()))  # the fixture has long paragraphs
        for p in pk["paper"]:
            if p["location"] in body:
                self.assertEqual("".join(p["text"]), body[p["location"]])  # pieces join back to the paragraph
                self.assertTrue(all(len(json.dumps(t, ensure_ascii=False)) <= review.MAX_PIECE for t in p["text"]))

    def test_packet_lines_stay_short_for_long_text(self):
        long_para = " ".join("word%d" % n for n in range(1500))  # over 8000 characters
        self.assertGreater(len(long_para), 8000)
        unbroken = "x" * 9000 + '"\\' * 500  # no space to cut at; quotes and backslashes double when encoded
        with open(paper.path(SLUG), encoding="utf-8") as f:
            text = f.read()
        write_paper(SLUG, text.replace("Future work should follow newcomers over several years.",
                                       "Future work should follow newcomers. " + long_para + " " + unbroken, 1))
        with open(os.path.join(self.d, "outline.md"), "a", encoding="utf-8") as f:
            f.write("- " + long_para + "\n")
        mpath = os.path.join(self.d, "matrix.csv")
        with open(mpath, encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
        rows[0]["key_findings"] = long_para
        with open(mpath, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        _, lines = self.packet_lines()
        self.assert_short_lines(lines)
        pk = review.packet(SLUG)
        para = next(p["text"] for p in pk["paper"] if p["location"] == "Conclusion ¶2")
        self.assertEqual("".join(para), "Future work should follow newcomers. " + long_para + " " + unbroken)
        self.assertEqual("".join(pk["matrix"][0]["key_findings"]), long_para)
        self.assertIn("- " + long_para, "".join(pk["outline"]))  # a long outline line is cut into several items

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


class RoundTwoTest(ReviewCase):
    """Round 2 (the re-review): the same roles, schema and floor in review-2/, after a recorded response-1."""
    def setUp(self):
        super().setUp()
        self.r2dir = os.path.join(self.d, "review-2")

    def sha(self, path):
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()

    def test_round2_packet_has_previous_round(self):
        self.assertNotIn("previous", review.packet(SLUG))
        self.assertEqual(review.current_round(SLUG), 1)
        rounds.responded(SLUG)
        self.assertEqual(review.current_round(SLUG), 2)
        self.assertEqual(review.review_dir(SLUG), self.r2dir)
        self.assertEqual(review.review_dir(SLUG, 1), self.rdir)
        pk = review.packet(SLUG)
        self.assertEqual(pk["round"], 2)
        prev = pk["previous"]
        self.assertEqual(sorted(prev), ["changes", "comments", "response", "round"])
        self.assertEqual(prev["round"], 1)
        ids = [c["id"] for r in self.decision_data()["reviews"] for c in r["comments"]]
        self.assertEqual(len(ids), 9)
        self.assertEqual([c["id"] for c in prev["comments"]], ids)
        self.assertEqual(prev["comments"][1], {
            "id": "r1-1", "role": "r1", "severity": "major", "location": "Introduction ¶1",
            "text": "Describe the databases, search strings and date range used to find the studies."})
        self.assertEqual([e["id"] for e in prev["response"]], ids)
        self.assertEqual(prev["response"][0], {"id": "journal-fit-1", "action": "changed",
                                               "locations": ["Introduction ¶2"], "text": "Restated the question."})
        self.assertEqual(prev["response"][1], {"id": "r1-1", "action": "declined",
                                               "text": "Out of scope for a short review."})
        self.assertEqual(prev["changes"], [{"after": "Introduction ¶2", "kind": "changed",
                                            "comment_ids": ["journal-fit-1"]}])
        para = next(p["text"] for p in pk["paper"] if p["location"] == "Introduction ¶2")
        self.assertEqual("".join(para), rounds.INTRO_2_NEW)  # the packet shows the revised paper
        path = review.write_packet(SLUG)
        with open(path, encoding="utf-8") as f:
            text = f.read()
        self.assertEqual(json.loads(text), pk)
        longest = max(len(ln) for ln in text.split("\n"))
        self.assertLessEqual(longest, review.MAX_LINE, "a packet.json line has %d characters" % longest)

    def test_round2_record_and_decide(self):
        rounds.responded(SLUG)
        one = self.decision_data()
        stored = self.record("r1")
        self.assertEqual(stored["round"], 2)
        self.assertEqual(stored["paper_sha256"], self.sha(paper.path(SLUG)))
        self.assertEqual([c["id"] for c in stored["comments"]], ["r1-1", "r1-2", "r1-3"])  # ids are per round
        for name in ("r1.json", "r1.md", "rejects.jsonl"):
            self.assertTrue(os.path.isfile(os.path.join(self.r2dir, name)), name)
        self.assertEqual(self.decision_data(), one)  # round 1 keeps its decision
        st = review.status(SLUG)
        self.assertEqual((st["round"], st["dir"], st["roles"]["r1"], st["roles"]["r2"], st["decision"]),
                         (2, self.r2dir, "recorded", "missing", None))
        # a refusal is logged and counted in review-2/, and its FIX names the round
        with self.assertRaises(review.Refused) as cm:
            self.record("r2", raw="not json")
        self.assertIn("this is the round-2 r2 review: ", cm.exception.fix)
        self.assertEqual((review.rejects(SLUG, "r2"), review.rejects(SLUG, "r2", 1)), (1, 0))
        with self.assertRaises(review.Refused) as cm:
            self.record("r2", self.changed("r2", lambda d: d["scores"].update(coverage=9)))
        self.assertIn("this is the round-2 r2 review: ", cm.exception.fix)
        self.assertEqual(review.rejects(SLUG, "r2"), 2)
        for role in review.ROLES:
            if role != "r1":
                self.record(role)
        # the editor floor rules are unchanged: the golden reviews give minor
        with self.assertRaises(Problem) as cm:
            self.decide("accept", "Fine as it is.")
        self.assertIn("lighter than the floor minor", cm.exception.what)
        self.assertFalse(os.path.exists(os.path.join(self.r2dir, "decision.json")))
        out = self.decide("minor")
        self.assertEqual((out["round"], out["decision"], out["floor"]), (2, "minor", "minor"))
        self.assertEqual(out["paper_sha256"], self.sha(paper.path(SLUG)))
        with open(os.path.join(self.r2dir, "decision.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f), out)
        self.assertTrue(os.path.isfile(os.path.join(self.r2dir, "decision.md")))
        self.assertEqual(self.sha(os.path.join(self.r2dir, "paper.md")), out["paper_sha256"])
        self.assertEqual(self.decision_data(), one)
        st = review.status(SLUG)
        self.assertEqual((st["round"], st["decision"], st["floor"]), (2, "minor", "minor"))
        code, out, err = self.cli("review", "status", SLUG)
        self.assertEqual(code, 0, err)
        self.assertIn("round: 2 of 2\n", out)
        self.assertIn("folder: %s\n" % self.r2dir, out)
        self.assertEqual(decision.gate(SLUG), [])
        self.assertEqual(decision.gate(SLUG, 1), [])
        self.assertEqual(decision.gate(SLUG, 2), [])

    def test_round2_record_refuses_stale_response(self):
        rounds.responded(SLUG)
        with open(paper.path(SLUG), encoding="utf-8") as f:
            text = f.read()
        write_paper(SLUG, text.replace("Future work should follow", "Future studies should follow", 1))
        record_all(SLUG)
        with self.assertRaises(Problem) as cm:
            self.record("r1")
        p = cm.exception
        self.assertNotIsInstance(p, review.Refused)  # not the reviewer's fault: no regenerate/STOP count
        self.assertTrue(p.what.startswith("revise round 1: "), p.what)
        self.assertIn("response-1.json of my-paper is stale", p.what)
        self.assertIn("ara revise respond", p.fix)
        self.assertFalse(os.path.exists(os.path.join(self.r2dir, "r1.json")))
        self.assertEqual(review.rejects(SLUG, "r1"), 0)

    def test_loop_cap_no_round_3(self):
        rounds.responded(SLUG)
        rounds.rereviewed(SLUG, "major")
        with open(os.path.join(self.r2dir, "decision.json"), "rb") as f:
            before = f.read()
        with self.assertRaises(Problem) as cm:
            self.record("r1")
        self.assertIn("loop cap", cm.exception.what)
        self.assertIn("2", cm.exception.what)
        code, _, err = self.cli("review", "record", SLUG, "r1", os.path.join(self.inbox, "r1.json"))
        self.assertEqual(code, 1)
        self.assertIn("loop cap", err)
        with open(os.path.join(self.r2dir, "decision.json"), "rb") as f:
            self.assertEqual(f.read(), before)  # the round-2 decision stands
        self.assertFalse(os.path.exists(os.path.join(self.d, "review-3")))


    def test_closed_round_1_refuses_record_and_decide(self):
        # decide round 1, start the revision, edit paper.md, then record r1 for round 1: refused, nothing changes
        rounds.decided(SLUG, "major")
        revise.start(SLUG)
        with open(paper.path(SLUG), encoding="utf-8") as f:
            text = f.read()
        write_paper(SLUG, text.replace(rounds.INTRO_2, rounds.INTRO_2_NEW, 1))
        record_all(SLUG)
        names = ("decision.json", "decision.md", "r1.json", "rejects.jsonl", "paper.md")

        def files():
            out = {}
            for name in names:
                with open(os.path.join(self.rdir, name), "rb") as f:
                    out[name] = f.read()
            return out

        before = files()
        with self.assertRaises(Problem) as cm:
            self.record("r1")
        p = cm.exception
        self.assertNotIsInstance(p, review.Refused)
        self.assertIn("round 1 of my-paper is decided (major)", p.what)
        self.assertIn("python3 -m ara revise", p.fix)
        with self.assertRaises(Problem) as cm:
            self.decide("major", "Major: r1-1 first.")
        self.assertIn("round 1 of my-paper is decided (major)", cm.exception.what)
        code, _, err = self.cli("review", "record", SLUG, "r1", os.path.join(self.inbox, "r1.json"))
        self.assertEqual(code, 1)
        self.assertIn("is decided", err)
        self.assertEqual(files(), before)
        self.assertEqual(review.rejects(SLUG, "r1", 1), 0)
        self.assertEqual(decision.gate(SLUG, 1), [])
        self.assertEqual(self.cli("gate", "review", SLUG)[0], 0)

    def test_closed_round_names_the_next_step(self):
        rounds.decided(SLUG, "accept")
        with self.assertRaises(Problem) as cm:
            self.record("r1")
        self.assertIn("round 1 of my-paper is decided (accept)", cm.exception.what)
        self.assertIn("integrity gate 2", cm.exception.fix)
        self.assertIn("python3 -m ara integrity my-paper --final", cm.exception.fix)

    def test_closed_round_2_refuses_record_and_decide(self):
        rounds.responded(SLUG)
        rounds.rereviewed(SLUG, "minor")
        with open(os.path.join(self.r2dir, "decision.json"), "rb") as f:
            before = f.read()
        with self.assertRaises(Problem) as cm:
            self.decide("major", "Major: r1-1 first.")
        self.assertIn("loop cap", cm.exception.what)
        self.assertIn("round 2 of my-paper is decided (minor)", cm.exception.what)
        self.assertIn("integrity gate 2", cm.exception.fix)
        with open(os.path.join(self.r2dir, "decision.json"), "rb") as f:
            self.assertEqual(f.read(), before)
        self.assertEqual(decision.gate(SLUG), [])

    def test_packet_refuses_a_changed_response(self):
        rounds.responded(SLUG)
        path = os.path.join(self.d, "response-1.json")
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        data["entries"][1]["text"] = "Done, see the new paragraph."
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        with self.assertRaises(Problem) as cm:
            review.packet(SLUG)
        self.assertIn("response-1.md of my-paper is missing or differs", cm.exception.what)
        self.assertIn("python3 -m ara revise respond", cm.exception.fix)

if __name__ == "__main__":
    unittest.main()
