import contextlib
import csv
import io
import json
import os
import shlex
import tempfile
import unittest
from unittest import mock

from ara import cli, library, paths, run, screening
from tests.py.test_screening import work

SLUG = "my-paper"
CONFIRM = mock.patch("ara.provenance._terminal_answer", return_value="y")  # the user answers y at the terminal


class ScreenTest(unittest.TestCase):
    """ara screen: decide one row, import a batch (all or nothing), list for people and for a UI."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {"ARA_WORKSPACE": self.tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        tty = mock.patch("ara.provenance._terminal_answer", return_value=None)  # no terminal unless a test answers
        self.answer = tty.start()
        self.addCleanup(tty.stop)
        run.new(SLUG, {"topic": "remote work", "year_from": 2015, "year_to": 2024})
        fx = os.path.join(self.tmp.name, "fx.json")
        works = [work("10.1/aaa", "Alpha study"), work("10.1/bbb", "Beta study"), work("10.1/ccc", "Gamma, \"quoted\" study"),
                 work("10.1/old", "Old study", year=1990)]
        two = [work("10.1/bbb", "Beta study"), work("10.1/ddd", "Delta study")]
        with open(fx, "w", encoding="utf-8") as f:
            json.dump({"openalex:search:remote work": {"meta": {"count": 4}, "results": works},
                       "openalex:search:two": {"meta": {"count": 2}, "results": two}}, f)
        os.environ["ARA_FIXTURES"] = fx
        self.cli("search", "remote work", "--run", SLUG, "--qid", "Q1")
        self.cli("search", "two", "--run", SLUG, "--qid", "Q2")
        # rows: 1 aaa, 2 bbb, 3 ccc, 4 old (auto OUT_OF_RANGE), 5 bbb (auto duplicate), 6 ddd

    # helpers
    def cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = cli.main(list(argv))
            except SystemExit as e:  # argparse usage errors
                code = e.code
        return code, out.getvalue(), err.getvalue()

    def path(self):
        return os.path.join(paths.run_dir(SLUG), "screening.csv")

    def raw(self):
        with open(self.path(), "rb") as f:
            return f.read()

    def rows(self):
        with open(self.path(), encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))

    def batch(self, text):
        p = os.path.join(self.tmp.name, "decisions.csv")
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
        return p

    # decide
    def test_decide_by_doi_and_by_row_id(self):
        code, out, err = self.cli("screen", SLUG, "decide", "10.1/aaa", "include", "--note", "on topic")
        self.assertEqual(code, 0, err)
        code, out, err = self.cli("screen", SLUG, "decide", "3", "exclude", "--reason", "OFF_TOPIC")
        self.assertEqual(code, 0, err)
        rows = self.rows()
        self.assertEqual((rows[0]["decision"], rows[0]["reason_code"], rows[0]["note"]), ("include", "", "on topic"))
        self.assertEqual((rows[2]["decision"], rows[2]["reason_code"]), ("exclude", "OFF_TOPIC"))

    def test_decide_changes_only_that_row_byte_for_byte(self):
        before = self.raw().split(b"\n")
        self.assertEqual(self.cli("screen", SLUG, "decide", "6", "include")[0], 0)
        after = self.raw().split(b"\n")
        self.assertEqual(len(before), len(after))
        changed = [i for i, (a, b) in enumerate(zip(before, after)) if a != b]
        self.assertEqual(changed, [6], (before, after))  # header is line 0, row 6 is line 6
        self.assertTrue(after[6].endswith(b",search,Q2,include,,"), after[6])
        self.assertIn(b'"Gamma, ""quoted"" study"', self.raw())

    def test_decide_unknown_row(self):
        for target in ("10.1/zzz", "99", "0"):
            code, out, err = self.cli("screen", SLUG, "decide", target, "include")
            self.assertEqual(code, 1, target)
            self.assertIn("WHAT:", err)
            self.assertIn("FIX:", err)
        self.assertEqual(self.rows()[0]["decision"], "")

    def test_decide_doi_on_two_rows_needs_row_id(self):
        code, out, err = self.cli("screen", SLUG, "decide", "10.1/bbb", "include")
        self.assertEqual(code, 1)
        self.assertIn("rows 2, 5", err)

    def test_exclude_needs_a_known_reason(self):
        self.assertEqual(self.cli("screen", SLUG, "decide", "1", "exclude")[0], 1)
        code, out, err = self.cli("screen", SLUG, "decide", "1", "exclude", "--reason", "BOGUS")
        self.assertEqual(code, 1)
        for c in screening.REASON_CODES:
            self.assertIn(c, err)
        self.assertEqual(self.cli("screen", SLUG, "decide", "1", "exclude", "--reason", "DUPLICATE")[0], 1)
        self.assertEqual(self.rows()[0]["decision"], "")

    def test_other_needs_a_note(self):
        self.assertEqual(self.cli("screen", SLUG, "decide", "1", "exclude", "--reason", "OTHER")[0], 1)
        self.assertEqual(self.cli("screen", SLUG, "decide", "1", "exclude", "--reason", "OTHER", "--note", " ")[0], 1)
        self.assertEqual(self.cli("screen", SLUG, "decide", "1", "exclude", "--reason", "OTHER", "--note", "a review")[0], 0)

    def test_include_takes_no_reason_and_duplicate_gets_its_code(self):
        self.assertEqual(self.cli("screen", SLUG, "decide", "1", "include", "--reason", "OFF_TOPIC")[0], 1)
        self.assertEqual(self.cli("screen", SLUG, "decide", "6", "duplicate", "--note", "same as Delta")[0], 0)
        self.assertEqual(self.rows()[5]["reason_code"], "DUPLICATE")
        self.assertEqual(self.cli("screen", SLUG, "decide", "1", "duplicate", "--reason", "OFF_TOPIC")[0], 1)

    def test_bad_decision_is_a_usage_error(self):
        self.assertEqual(self.cli("screen", SLUG, "decide", "1", "maybe")[0], 2)

    def test_changing_a_decision_needs_override_and_is_reported(self):
        code, out, err = self.cli("screen", SLUG, "decide", "4", "include")  # auto OUT_OF_RANGE
        self.assertEqual(code, 1)
        self.assertIn("--override", err)
        self.assertEqual(self.rows()[3]["reason_code"], "OUT_OF_RANGE")
        with CONFIRM:
            code, out, err = self.cli("screen", SLUG, "decide", "4", "include", "--override")
        self.assertEqual(code, 0, err)
        self.assertIn("override row 4", out)
        self.assertIn("exclude OUT_OF_RANGE, note 'published 1990, outside 2015-2024' -> include", out)

    # C1: an override is the user's own decision, confirmed with y on their terminal like an approval
    def own_line(self, *words):
        return "ARA_WORKSPACE=%s python3 -m ara %s" % (shlex.quote(self.tmp.name), " ".join(shlex.quote(w) for w in words))

    def test_override_without_a_terminal_is_refused_with_the_users_line(self):
        before = self.raw()
        code, out, err = self.cli("screen", SLUG, "decide", "4", "include", "--note", "on topic after all", "--override")
        self.assertEqual(code, 1, out)
        self.assertEqual(self.raw(), before)
        self.assertIn("WHAT:", err)
        self.assertIn("their own terminal", err)
        self.assertIn(self.own_line("screen", SLUG, "decide", "4", "include", "--note", "on topic after all",
                                    "--override"), err)

    def test_import_override_without_a_terminal_prints_the_import_line(self):
        p = self.batch("id,decision,reason,note\n1,include,,\n4,include,,\n")
        before = self.raw()
        code, out, err = self.cli("screen", SLUG, "import", p, "--override")
        self.assertEqual(code, 1, out)
        self.assertEqual(self.raw(), before)
        self.assertIn(self.own_line("screen", SLUG, "import", p, "--override"), err)

    def test_override_answered_n_changes_nothing(self):
        before = self.raw()
        with mock.patch("ara.provenance._terminal_answer", return_value="n") as ask:
            code, out, err = self.cli("screen", SLUG, "decide", "4", "include", "--override")
        self.assertEqual(code, 1, out)
        self.assertIn("not confirmed", err)
        self.assertEqual(self.raw(), before)
        self.assertIn("override row 4", ask.call_args[0][0])  # the question shows what would change

    def test_override_answered_y_is_recorded(self):
        with CONFIRM as ask:
            code, out, err = self.cli("screen", SLUG, "decide", "4", "include", "--override")
        self.assertEqual(code, 0, err)
        self.assertEqual(ask.call_count, 1)
        self.assertEqual(self.rows()[3]["decision"], "include")

    def test_override_question_strips_control_characters_from_a_title(self):
        with open(self.path(), "rb") as f:
            data = f.read()
        data = data.replace(b"10.1/old", b"").replace(b"Old study", b"Old \x1b[2Jstudy\x07")
        with open(self.path(), "wb") as f:
            f.write(data)
        with mock.patch("ara.provenance._terminal_answer", return_value="n") as ask:
            code, out, err = self.cli("screen", SLUG, "decide", "4", "include", "--override")
        self.assertEqual(code, 1, err)
        question = ask.call_args[0][0]
        self.assertIn("Old [2Jstudy", question)  # the title is shown, minus the escape and bell
        for ch in "\x1b\x07":
            self.assertNotIn(ch, question)

    def test_python_caller_without_a_terminal_is_refused_too(self):
        before = self.raw()
        with self.assertRaises(screening.Problem):
            screening.decide(SLUG, [("command line", "4", "include", "", "")], True)
        self.assertEqual(self.raw(), before)

    def test_override_flag_without_a_changed_decision_needs_no_terminal(self):
        code, out, err = self.cli("screen", SLUG, "decide", "1", "include", "--override")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.answer.call_count, 0)

    def test_same_decision_again_is_not_an_override(self):
        self.cli("screen", SLUG, "decide", "1", "include", "--note", "x")
        code, out, err = self.cli("screen", SLUG, "decide", "1", "include", "--note", "x")
        self.assertEqual(code, 0, err)
        self.assertNotIn("override", out)

    def test_missing_run(self):
        code, out, err = self.cli("screen", "no-such-run", "list")
        self.assertEqual(code, 1)
        self.assertIn("WHAT:", err)

    def test_unicode_line_separators_in_a_title_stay_in_one_row(self):
        rows = screening.load(SLUG)
        rows[1]["title"] = "Beta\u2028study\x85with\u2029odd\x0bbreaks\x0c\x1c\x1d\x1e"
        screening.save(SLUG, rows)
        _, records = screening._raw_records(SLUG)
        self.assertEqual([r for _, r in records], screening.load(SLUG))
        self.assertEqual(len(records), 6)
        title = rows[1]["title"]
        self.assertEqual(self.cli("screen", SLUG, "decide", "2", "include")[0], 0)
        back = screening.load(SLUG)
        self.assertEqual(len(back), 6)
        self.assertEqual((back[1]["title"], back[1]["year"], back[1]["origin"], back[1]["query_id"], back[1]["decision"]),
                         (title, "2020", "search", "Q1", "include"))
        self.assertEqual(back[2]["doi"], "10.1/ccc")

    def test_records_that_disagree_with_load_are_refused(self):
        with open(self.path(), "ab") as f:
            f.write(b"10.1/eee,Eps\rilon,2020,search,Q1,,,\n")  # a bare CR splits the row for csv readers
        before = self.raw()
        code, out, err = self.cli("screen", SLUG, "decide", "1", "include")
        self.assertEqual(code, 1)
        self.assertIn("WHAT:", err)
        self.assertEqual(self.raw(), before)

    def test_empty_note_keeps_the_existing_note(self):
        self.cli("screen", SLUG, "decide", "2", "exclude", "--reason", "OFF_TOPIC", "--note", "old note")
        code, out, err = self.cli("screen", SLUG, "decide", "2", "exclude", "--reason", "OFF_TOPIC")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.rows()[1]["note"], "old note")
        self.assertNotIn("override", out)

    def test_automatic_note_survives_a_redecision_without_note(self):
        note = self.rows()[3]["note"]
        self.assertTrue(note)
        with CONFIRM:
            self.assertEqual(self.cli("screen", SLUG, "decide", "4", "include", "--override")[0], 0)
        self.assertEqual(self.rows()[3]["note"], note)

    def test_changed_note_needs_override_and_is_reported(self):
        self.cli("screen", SLUG, "decide", "2", "exclude", "--reason", "OFF_TOPIC", "--note", "old note")
        code, out, err = self.cli("screen", SLUG, "decide", "2", "exclude", "--reason", "OFF_TOPIC", "--note", "new")
        self.assertEqual(code, 1)
        self.assertIn("--override", err)
        self.assertEqual(self.rows()[1]["note"], "old note")
        with CONFIRM:
            code, out, err = self.cli("screen", SLUG, "decide", "2", "exclude", "--reason", "OFF_TOPIC", "--note", "new",
                                      "--override")
        self.assertEqual(code, 0, err)
        self.assertIn("override row 2", out)
        self.assertIn("note", out)
        self.assertEqual(self.rows()[1]["note"], "new")

    def test_import_changed_note_needs_override(self):
        self.cli("screen", SLUG, "decide", "1", "include", "--note", "on topic")
        p = self.batch("id,decision,reason,note\n1,include,,different\n")
        self.assertEqual(self.cli("screen", SLUG, "import", p)[0], 1)
        p = self.batch("id,decision,reason,note\n1,include,,\n")
        self.assertEqual(self.cli("screen", SLUG, "import", p)[0], 0)
        self.assertEqual(self.rows()[0]["note"], "on topic")

    # import
    def test_import_applies_all(self):
        p = self.batch("id,doi,decision,reason,note\n1,,include,,on topic\n,10.1/ccc,exclude,OTHER,a review\n"
                       "6,,exclude,OFF_TOPIC,\n")
        code, out, err = self.cli("screen", SLUG, "import", p)
        self.assertEqual(code, 0, err)
        self.assertIn("3 decision", out)
        rows = self.rows()
        self.assertEqual(rows[0]["decision"], "include")
        self.assertEqual((rows[2]["reason_code"], rows[2]["note"]), ("OTHER", "a review"))
        self.assertEqual(rows[5]["reason_code"], "OFF_TOPIC")

    def test_import_doi_only_columns(self):
        p = self.batch("doi,decision,reason,note\n10.1/aaa,include,,\nhttps://doi.org/10.1/DDD,include,,\n")
        self.assertEqual(self.cli("screen", SLUG, "import", p)[0], 0)
        self.assertEqual(self.rows()[5]["decision"], "include")

    def test_import_is_all_or_nothing_and_lists_every_problem(self):
        before = self.raw()
        p = self.batch("id,decision,reason,note\n1,include,,\n2,exclude,,\n3,exclude,OTHER,\n99,include,,\n"
                       "1,exclude,OFF_TOPIC,\n6,perhaps,,\n")
        code, out, err = self.cli("screen", SLUG, "import", p)
        self.assertEqual(code, 1)
        self.assertEqual(self.raw(), before)
        for line in ("line 3", "line 4", "line 5", "line 6", "line 7"):
            self.assertIn(line, err)
        self.assertNotIn("line 2:", err)

    def test_import_refuses_overwrite_without_override(self):
        p = self.batch("id,decision,reason,note\n1,include,,\n4,include,,\n")
        before = self.raw()
        code, out, err = self.cli("screen", SLUG, "import", p)
        self.assertEqual(code, 1)
        self.assertIn("row 4", err)
        self.assertEqual(self.raw(), before)
        with CONFIRM:
            code, out, err = self.cli("screen", SLUG, "import", p, "--override")
        self.assertEqual(code, 0, err)
        self.assertIn("override row 4", out)
        self.assertEqual(self.rows()[3]["decision"], "include")

    def test_import_bad_header_or_missing_file(self):
        p = self.batch("doi,verdict\n10.1/aaa,include\n")
        code, out, err = self.cli("screen", SLUG, "import", p)
        self.assertEqual(code, 1)
        self.assertIn("decision", err)
        self.assertEqual(self.cli("screen", SLUG, "import", os.path.join(self.tmp.name, "nope.csv"))[0], 1)

    def test_import_row_needs_exactly_one_target(self):
        p = self.batch("id,doi,decision,reason,note\n1,10.1/ccc,include,,\n,,include,,\n")
        code, out, err = self.cli("screen", SLUG, "import", p)
        self.assertEqual(code, 1)
        self.assertIn("line 2", err)
        self.assertIn("line 3", err)

    def test_atomic_write_leaves_no_temp_file(self):
        self.cli("screen", SLUG, "decide", "1", "include")
        self.assertEqual(sorted(f for f in os.listdir(paths.run_dir(SLUG)) if "screening" in f), ["screening.csv"])

    def test_write_failure_keeps_the_old_file(self):
        before = self.raw()
        with mock.patch("ara.screening.os.replace", side_effect=OSError("disk full")):
            code, out, err = self.cli("screen", SLUG, "decide", "1", "include")
        self.assertEqual(code, 1)
        self.assertIn("disk full", err)
        self.assertEqual(self.raw(), before)
        self.assertEqual(sorted(f for f in os.listdir(paths.run_dir(SLUG)) if "screening" in f), ["screening.csv"])

    # list
    def test_list_json_for_a_ui(self):
        library.save([{"doi": "10.1/aaa", "title": "Alpha study", "journal": "Work Journal", "authors": [], "year": 2020}])
        code, out, err = self.cli("screen", SLUG, "list", "--json")
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual(len(data), 6)
        self.assertEqual(sorted(data[0]), ["decision", "doi", "id", "note", "reason", "title", "venue", "year"])
        self.assertEqual((data[0]["id"], data[0]["doi"], data[0]["venue"]), (1, "10.1/aaa", "Work Journal"))
        self.assertEqual(data[5]["venue"], "J")  # from the run's raw search file
        self.assertEqual(data[3]["reason"], "OUT_OF_RANGE")

    def test_list_filters(self):
        self.cli("screen", SLUG, "decide", "1", "include")
        ids = lambda flag: [r["id"] for r in json.loads(self.cli("screen", SLUG, "list", flag, "--json")[1])]
        self.assertEqual(ids("--undecided"), [2, 3, 6])
        self.assertEqual(ids("--include"), [1])
        self.assertEqual(ids("--exclude"), [4])
        self.assertEqual(self.cli("screen", SLUG, "list", "--include", "--exclude")[0], 2)

    def test_list_table(self):
        code, out, err = self.cli("screen", SLUG, "list", "--undecided")
        self.assertEqual(code, 0, err)
        self.assertIn("Alpha study", out)
        self.assertIn("10.1/ddd", out)
        self.assertNotIn("Old study", out)
        self.assertIn("4 rows", out)


if __name__ == "__main__":
    unittest.main()
