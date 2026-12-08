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

from ara import cli, integrity, paper, review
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
        self.assertTrue(out.strip().endswith(" " + os.path.join(self.rdir, "r2.md")), out)  # absolute: /paper passes it on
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
            self.assertIn("First line r1-1.[2J]0;owned31m\nSecond line devils-advocate-1.", f.read())
        self.assertEqual(self.decision_data()["rationale"], rationale)  # decision.json keeps it as given
        self.assertEqual(review.gate(SLUG), [])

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


    # editor decision
    def record_round(self, change=None):
        for role in review.ROLES:
            data = fixture(role)
            if change:
                change(role, data)
            self.record(role, data)

    def editor(self, decision, rationale="Address r1-1 and devils-advocate-1 first.", raw=None):
        path = os.path.join(self.inbox, "editor.json")
        with open(path, "w", encoding="utf-8") as f:
            f.write(raw if raw is not None else json.dumps({"decision": decision, "rationale": rationale}))
        return path

    def decide(self, decision, rationale="Address r1-1 and devils-advocate-1 first.", raw=None):
        return review.decide(SLUG, self.editor(decision, rationale, raw))

    def decide_refused(self, decision, rationale="Address r1-1 and devils-advocate-1 first.", raw=None):
        with self.assertRaises(Problem) as cm:
            self.decide(decision, rationale, raw)
        self.assertFalse(os.path.exists(os.path.join(self.rdir, "decision.json")))
        return cm.exception

    def test_golden_round_floor_is_minor(self):
        self.record_round()
        reviews = [self.stored(r) for r in review.ROLES]
        floor, reasons = review.decision_floor(reviews)
        self.assertEqual(floor, "minor")
        self.assertIn("r1 left 3 comments", reasons)
        self.assertIn("journal-fit left 1 comment", reasons)
        self.assertIn("journal-fit contribution scored 3", reasons)

    def test_decide_refuses_accept_over_minor_floor(self):
        self.record_round()
        p = self.decide_refused("accept", "Fine as it is.")
        self.assertIn("minor", p.what)
        self.assertIn("r1 left 3 comments", p.what + p.why)

    def test_decide_refuses_reject_over_minor_floor(self):
        self.record_round()
        p = self.decide_refused("reject")
        self.assertIn("reject", p.what)
        self.assertIn("major", p.what + p.why)

    def test_decide_allows_major_over_minor_floor(self):
        self.record_round()
        with open(paper.path(SLUG), "rb") as f:
            sha = hashlib.sha256(f.read()).hexdigest()
        out = self.decide("major", "Major: r1-1 and devils-advocate-1 need new evidence.")
        with open(os.path.join(self.rdir, "decision.json"), encoding="utf-8") as f:
            stored = json.load(f)
        self.assertEqual(stored, out)
        self.assertEqual(list(stored), ["round", "decision", "ts", "paper_sha256", "floor", "floor_reasons", "reviews",
                                        "rationale"])
        self.assertEqual((stored["round"], stored["decision"], stored["floor"]), (1, "major", "minor"))
        self.assertEqual(stored["paper_sha256"], sha)
        self.assertEqual(stored["reviews"], [self.stored(r) for r in review.ROLES])
        self.assertIn("r1 left 3 comments", stored["floor_reasons"])
        self.assertEqual(stored["rationale"], "Major: r1-1 and devils-advocate-1 need new evidence.")
        self.assertEqual((review.status(SLUG)["decision"], review.status(SLUG)["floor"]), ("major", "minor"))
        with open(os.path.join(self.rdir, "decision.md"), encoding="utf-8") as f:
            md = f.read()
        self.assertIn("major", md.splitlines()[0])
        self.assertIn("- r1 left 3 comments", md)
        self.assertIn("Major: r1-1 and devils-advocate-1 need new evidence.", md)
        self.assertIn("| r1 | search_method | 3 |", md)
        self.assertIn("| devils-advocate | overreach | 3 |", md)
        self.assertLess(md.index("r1 left 3 comments"), md.index("Major: r1-1"))
        self.assertLess(md.index("Major: r1-1"), md.index("| r1 | search_method"))

    def test_decide_minor_on_the_floor(self):
        self.record_round()
        self.assertEqual(self.decide("minor")["decision"], "minor")

    def test_decide_refuses_rationale_without_comment_id(self):
        self.record_round()
        p = self.decide_refused("minor", "Several small fixes are needed.")
        self.assertIn("comment id", p.what)
        self.decide_refused("minor", "Fix r1-9 first.")  # no such comment
        self.decide_refused("minor", "Fix xr1-1 and r1-1x first.")  # not whole tokens
        self.assertEqual(self.decide("minor", "Fix r1-3.")["decision"], "minor")

    def test_accept_needs_no_comment_id(self):
        def clean(role, data):
            data["comments"] = []
            data["scores"] = {c: 4 for c in data["scores"]}
        self.record_round(clean)
        out = self.decide("accept", "All five reviewers are satisfied.")
        self.assertEqual((out["decision"], out["floor"], out["floor_reasons"]), ("accept", "accept", []))

    def test_decide_refuses_bad_editor_json(self):
        self.record_round()
        self.decide_refused(None, raw="not json")
        self.decide_refused(None, raw=json.dumps({"decision": "minor", "rationale": "r1-1", "extra": 1}))
        self.assertIn("decision", self.decide_refused("revise", "r1-1").what)
        self.assertIn("rationale", self.decide_refused("minor", "  ").what)
        self.assertIn("3001", self.decide_refused("minor", "r1-1 " + "a" * 2996).what)
        self.assertIn("rationale", self.decide_refused(None, raw=json.dumps({"decision": "minor",
                                                                             "rationale": ["r1-1"]})).what)

    def test_decide_refuses_missing_roles(self):
        for role in ("journal-fit", "r1", "r2"):
            self.record(role)
        p = self.decide_refused("minor")
        self.assertIn("r3", p.what)
        self.assertIn("devils-advocate", p.what)

    def test_decide_refuses_stale_reviews(self):
        self.record_round()
        self.edit_paper()
        p = self.decide_refused("minor")
        self.assertIn("stale", p.what)
        self.assertIn("record", p.fix)

    def test_decide_refuses_reject_unless_floor_major_and_allows_it_then(self):
        self.record_round(lambda role, d: d["scores"].update(search_method=1) if role == "r1" else None)
        out = self.decide("reject", "Reject: r1-1 shows the search cannot be reproduced.")
        self.assertEqual((out["decision"], out["floor"]), ("reject", "major"))
        self.assertEqual(out["floor_reasons"], ["r1 search_method scored 1"])
        self.assertEqual(review.gate(SLUG), [])  # a valid reject completes the round

    def test_cli_decide(self):
        self.record_round()
        code, out, err = self.cli("review", "decide", SLUG, self.editor("minor"))
        self.assertEqual(code, 0, err)
        self.assertIn("minor", out)
        self.assertIn("decision.md", out)
        code, out, err = self.cli("review", "decide", SLUG, self.editor("accept", "ok"))
        self.assertEqual(code, 1)
        self.assertIn("WHAT:", err)

    # gate review
    def edit_paper(self):
        with open(paper.path(SLUG), encoding="utf-8") as f:
            text = f.read()
        write_paper(SLUG, text.replace("new employees", "newer employees", 1))

    def golden_round(self):
        self.record_round()
        self.decide("minor")

    def whats(self):
        return [p.what for p in review.gate(SLUG)]

    def test_gate_golden_round_passes(self):
        self.golden_round()
        self.assertEqual(review.gate(SLUG), [])
        code, out, err = self.cli("gate", "review", SLUG)
        self.assertEqual(code, 0, err)
        self.assertIn("gate review passed", out)

    def test_gate_missing_role(self):
        self.golden_round()
        os.remove(os.path.join(self.rdir, "r3.json"))
        whats = self.whats()
        self.assertTrue(any("r3" in w and "missing" in w for w in whats), whats)
        self.assertEqual(self.cli("gate", "review", SLUG)[0], 1)

    def rewrite(self, role, change, resign=False):
        """Hand-edit review-1/<role>.json; with resign, also forge a matching recorded line in rejects.jsonl."""
        data = self.stored(role)
        change(data)
        path = os.path.join(self.rdir, role + ".json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        if resign:
            with open(path, "rb") as f:
                sha = hashlib.sha256(f.read()).hexdigest()
            with open(os.path.join(self.rdir, "rejects.jsonl"), "a", encoding="utf-8") as f:
                line = {"ts": "2026-12-07T00:00:00Z", "role": role, "recorded": True, "sha256": sha}
                f.write(json.dumps(line) + "\n")

    def changed_msg(self, role):
        return "review-1/%s.json was changed after `ara review record`; record the review again" % role

    def test_record_logs_the_sha256_of_the_stored_review(self):
        self.record("r1")
        with open(os.path.join(self.rdir, "r1.json"), "rb") as f:
            sha = hashlib.sha256(f.read()).hexdigest()
        with open(os.path.join(self.rdir, "rejects.jsonl"), encoding="utf-8") as f:
            last = json.loads(f.read().splitlines()[-1])
        self.assertEqual((last["role"], last["recorded"], last["sha256"]), ("r1", True, sha))

    def test_decide_refuses_review_edited_after_record(self):
        self.record_round()
        self.rewrite("r1", lambda d: d["comments"][0].update(severity="minor"))
        p = self.decide_refused("minor")
        self.assertIn(self.changed_msg("r1"), p.what)

    def test_gate_review_edited_after_decide(self):
        self.golden_round()
        self.rewrite("r1", lambda d: d["comments"][0].update(severity="minor"))
        self.assertTrue(any(self.changed_msg("r1") in w for w in self.whats()), self.whats())

    def test_missing_recorded_line_is_refused(self):
        self.record_round()
        path = os.path.join(self.rdir, "rejects.jsonl")
        with open(path, encoding="utf-8") as f:
            lines = [ln for ln in f.read().splitlines() if json.loads(ln).get("role") != "r2"]
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        self.assertIn(self.changed_msg("r2"), self.decide_refused("minor").what)
        self.assertTrue(any(self.changed_msg("r2") in w for w in self.whats()))

    def test_torn_or_undecodable_rejects_line_does_not_block_the_round(self):
        for role in review.ROLES[:2]:
            self.record(role)
        with open(os.path.join(self.rdir, "rejects.jsonl"), "ab") as f:
            f.write('{"role": "r2", "what": "comment 1 names Intro ¶'.encode("utf-8")[:-1])  # torn inside ¶
        bad = self.put("r2", None, raw="not json")
        code, out, err = self.cli("review", "record", SLUG, "r2", bad)
        self.assertEqual(code, 1)
        self.assertNotIn("Traceback", err)
        self.assertEqual(review.rejects(SLUG, "r2"), 1)  # the torn line is skipped, the new refusal counts
        with open(os.path.join(self.rdir, "rejects.jsonl"), "ab") as f:
            f.write(b'{"role": "r3", "what": "\xff\xfe"}\n')  # a whole line that is not UTF-8
        for role in review.ROLES[2:]:
            self.record(role)
        self.assertEqual(review.rejects(SLUG, "r2"), 0)
        self.decide("minor")
        self.assertEqual(review.gate(SLUG), [])

    def test_deeply_nested_rejects_line_is_skipped(self):
        self.record_round()
        with open(os.path.join(self.rdir, "rejects.jsonl"), "a", encoding="utf-8") as f:
            f.write("[" * 100000 + "\n" + '{"role": "r1", "x": ' + "[" * 100000 + "\n")
        self.assertEqual(review.rejects(SLUG, "r1"), 0)
        self.assertIsNotNone(review.recorded_sha(SLUG, "r1"))
        code, out, err = self.cli("review", "record", SLUG, "r1", self.put("r1", None, raw="not json"))
        self.assertEqual(code, 1)
        self.assertNotIn("Traceback", err)
        self.assertEqual(review.rejects(SLUG, "r1"), 1)
        self.decide("minor")
        self.assertEqual(review.gate(SLUG), [])

    def test_gate_hand_edited_score(self):
        self.golden_round()
        self.rewrite("r2", lambda d: d["scores"].update(coverage=5))
        whats = self.whats()
        self.assertTrue(any(self.changed_msg("r2") in w for w in whats), whats)

    def test_gate_hand_edited_score_with_forged_recorded_line(self):
        self.golden_round()
        self.rewrite("r2", lambda d: d["scores"].update(coverage=5), resign=True)
        whats = self.whats()
        self.assertIn("review-1/r2.json of my-paper differs from the r2 review in decision.json: one of them was "
                      "changed by hand", whats)

    def test_gate_hand_edited_score_out_of_range(self):
        self.golden_round()
        self.rewrite("r2", lambda d: d["scores"].update(coverage=9), resign=True)
        whats = self.whats()
        self.assertTrue(any("r2.json" in w and "coverage" in w and "schema" in w for w in whats), whats)

    def test_gate_stored_review_round_true(self):
        self.golden_round()
        self.rewrite("r3", lambda d: d.update(round=True), resign=True)
        whats = self.whats()
        self.assertTrue(any("r3.json" in w for w in whats), whats)

    def decision_data(self):
        with open(os.path.join(self.rdir, "decision.json"), encoding="utf-8") as f:
            return json.load(f)

    def write_decision(self, data):
        with open(os.path.join(self.rdir, "decision.json"), "w", encoding="utf-8") as f:
            json.dump(data, f)

    def test_gate_decision_round_true_or_ts_not_text(self):
        self.golden_round()
        good = self.decision_data()
        self.write_decision(dict(good, round=True))
        self.assertTrue(any("decision.json" in w for w in self.whats()), self.whats())
        self.write_decision(dict(good, ts=5))
        self.assertTrue(any("decision.json" in w and "ts" in w for w in self.whats()), self.whats())

    def test_gate_only_decision_stale(self):
        self.golden_round()
        self.write_decision(dict(self.decision_data(), paper_sha256="0" * 64))
        whats = self.whats()
        self.assertTrue(any("decision.json" in w and "stale" in w for w in whats), whats)

    def test_gate_decision_md_hand_edited_or_missing(self):
        self.golden_round()
        path = os.path.join(self.rdir, "decision.md")
        with open(path, "a", encoding="utf-8") as f:
            f.write("Accepted after all.\n")
        self.assertTrue(any("decision.md" in w for w in self.whats()), self.whats())
        os.remove(path)
        self.assertTrue(any("decision.md" in w for w in self.whats()), self.whats())

    def test_decide_writes_decision_md_first(self):
        self.record_round()
        real = review.write_atomic

        def fail_md(path, text, name):
            if path.endswith("decision.md"):
                raise Problem("disk full", "w", "f")
            return real(path, text, name)
        with mock.patch.object(review, "write_atomic", side_effect=fail_md):
            with self.assertRaises(Problem):
                self.decide("minor")
        self.assertFalse(os.path.exists(os.path.join(self.rdir, "decision.json")))

    def test_comment_id_after_a_hyphen_does_not_count(self):
        self.record_round()
        self.decide_refused("minor", "See foo-r1-1 and r1-1-x.")

    def test_gate_paper_edited_after_review(self):
        self.golden_round()
        self.edit_paper()
        record_all()
        whats = self.whats()
        self.assertTrue(any("stale" in w and "r1" in w for w in whats), whats)

    def test_gate_decision_downgraded_by_hand(self):
        self.golden_round()
        path = os.path.join(self.rdir, "decision.json")
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        data["decision"] = "accept"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        whats = self.whats()
        self.assertTrue(any("accept" in w and "minor" in w for w in whats), whats)
        data["floor"], data["floor_reasons"] = "accept", []
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        self.assertTrue(review.gate(SLUG))

    def test_gate_decision_missing_or_invalid(self):
        self.record_round()
        self.assertTrue(any("decision.json" in w for w in self.whats()))
        os.makedirs(self.rdir, exist_ok=True)
        with open(os.path.join(self.rdir, "decision.json"), "w", encoding="utf-8") as f:
            f.write("{not json")
        self.assertTrue(any("decision.json" in w for w in self.whats()))

    def test_gate_decision_with_changed_reviews_or_rationale(self):
        self.golden_round()
        path = os.path.join(self.rdir, "decision.json")
        with open(path, encoding="utf-8") as f:
            good = json.load(f)
        bad = json.loads(json.dumps(good))
        bad["reviews"][1]["scores"]["search_method"] = 5
        with open(path, "w", encoding="utf-8") as f:
            json.dump(bad, f)
        self.assertTrue(any("decision.json" in w for w in self.whats()))
        bad = dict(good, rationale="No ids here.")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(bad, f)
        self.assertTrue(any("comment id" in w for w in self.whats()))

    def test_gate_fails_while_integrity_gate_fails(self):
        self.golden_round()
        os.remove(os.path.join(self.d, "integrity-1.json"))
        problems = review.gate(SLUG)
        self.assertTrue(problems)
        self.assertTrue(all(p.what.startswith("integrity gate: ") for p in problems), [p.what for p in problems])


class FloorTest(unittest.TestCase):
    def five(self, change=None):
        out = [{"role": r, "scores": {c: 4 for c in review.CRITERIA[r]}, "summary": "s", "comments": []}
               for r in review.ROLES]
        if change:
            change({r["role"]: r for r in out})
        return out

    def test_all_fours_and_fives_no_comments_is_accept(self):
        def fives(by):
            by["r2"]["scores"]["accuracy"] = 5
        self.assertEqual(review.decision_floor(self.five(fives)), ("accept", []))

    def test_one_minor_comment_is_minor(self):
        def one(by):
            by["r3"]["comments"].append({"location": "General", "severity": "minor", "text": "t"})
        self.assertEqual(review.decision_floor(self.five(one)), ("minor", ["r3 left 1 comment"]))

    def test_one_score_of_3_is_minor(self):
        def three(by):
            by["journal-fit"]["scores"]["audience"] = 3
        self.assertEqual(review.decision_floor(self.five(three)), ("minor", ["journal-fit audience scored 3"]))

    def test_one_score_of_1_is_major(self):
        def one(by):
            by["r1"]["scores"]["search_method"] = 1
        self.assertEqual(review.decision_floor(self.five(one)), ("major", ["r1 search_method scored 1"]))

    def test_three_major_comments_across_roles_is_major(self):
        def majors(by):
            for r in ("r1", "r2", "devils-advocate"):
                by[r]["comments"].append({"location": "General", "severity": "major", "text": "t"})
        self.assertEqual(review.decision_floor(self.five(majors)), ("major", ["3 major comments in total"]))

    def test_two_major_comments_is_minor(self):
        def majors(by):
            by["r1"]["comments"] += [{"location": "General", "severity": "major", "text": "t"}] * 2
        self.assertEqual(review.decision_floor(self.five(majors)), ("minor", ["r1 left 2 comments"]))


if __name__ == "__main__":
    unittest.main()
