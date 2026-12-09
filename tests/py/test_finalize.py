"""The finalize gate (`ara gate finalize`, ara/finalize.py) and the finalize approval inputs (decisions D1, D2, D4)."""
import json
import os

from ara import export, finalize, ledger, paper, revise, run, wording
from ara.util import Problem
from tests.fixtures import rounds
from tests.fixtures.integrity import golden_text
from tests.fixtures.ledger import record
from tests.py.test_gate_research import approve
from tests.py.test_review import SLUG, ReviewCase

D1 = ["run.json", "rq-brief.md", "screening.csv", "prisma.json", "matrix.csv", "quotes.csv", "brief.md", "outline.md",
      "paper.md", "provenance.jsonl", "integrity-1.json", "integrity-2.json", "review-1/decision.json",
      "review-2/decision.json", "response-1.json", "response-2.json", "delta-1.json", "delta-2.json",
      "response-final.json", "title-page.json"]
D2 = {"review-2/decision.json", "response-1.json", "response-2.json", "delta-1.json", "delta-2.json",
      "response-final.json", "title-page.json"}
ISO_2 = "The COVID-19 period made this isolation visible (Jones, 2021)."


class FinalizeTest(ReviewCase):
    def accepted(self):
        """Round 1 decided accept, then integrity gate 2: gate revise passes with no round 2 and no responses."""
        rounds.decided(SLUG, "accept")
        self.assertEqual(self.cli("integrity", SLUG, "--final")[0], 0)

    def title(self, raw):
        with open(os.path.join(self.d, finalize.TITLE_PAGE), "w", encoding="utf-8") as f:
            f.write(raw)

    def load_approval(self):
        with open(os.path.join(self.d, "approvals", "finalize.json"), encoding="utf-8") as f:
            return json.load(f)

    def test_inputs_list_is_pinned(self):
        self.assertEqual(run.APPROVAL_INPUTS["finalize"], D1)
        self.assertEqual(run.OPTIONAL_INPUTS, frozenset(D2))

    def test_gate_finalize_passes_after_revise(self):
        self.accepted()
        self.assertEqual(finalize.gate_finalize(SLUG), [])
        code, out, err = self.cli("gate", "finalize", SLUG)
        self.assertEqual(code, 0, err)
        self.assertIn("gate finalize passed for my-paper", out)

    def test_gate_finalize_needs_gate_revise(self):
        rounds.responded(SLUG)
        rounds.rereviewed(SLUG, "minor")
        problems = finalize.gate_finalize(SLUG)
        self.assertTrue(problems)
        for p in problems:
            self.assertTrue(p.what.startswith("revise gate: "), p.what)
        self.assertTrue(any("integrity-2.json" in "%s %s %s" % (p.what, p.why, p.fix) for p in problems))
        self.assertEqual(self.cli("gate", "finalize", SLUG)[0], 1)

    def test_visible_gap_refused(self):
        text = golden_text()
        self.assertIn(ISO_2, text)
        problems = finalize.gap_problems(SLUG, text.replace(ISO_2, ISO_2 + " [MATERIAL GAP: x]", 1))
        self.assertEqual(len(problems), 1)
        self.assertIn("[MATERIAL GAP]", problems[0].what)
        self.assertIn("Isolation ¶2", problems[0].what)
        self.assertIn("paper.md of my-paper", problems[0].what)
        self.assertIn("never carries a gap", problems[0].why)
        self.assertIn("reapprov", problems[0].fix)
        self.assertEqual(finalize.gap_problems(SLUG, text.replace(ISO_2, ISO_2 + " <!-- [MATERIAL GAP: x] -->", 1)),
                         [])

    def test_strip_comments(self):
        text = ("﻿# T\r\n\r\n## A\r\nA sentence (Smith, 2020). <!-- q:Q1 -->\r\n<!-- ara:method -->\r"
                "Next <!-- a\nmulti\nline --> end.\n<!-- q:Q2 --> <!-- q:Q3 -->\nLast.  \n")
        out = finalize.strip_comments(text)
        for gone in ("<!--", "-->", "q:Q", "ara:method", "\r", "﻿", "multi"):
            self.assertNotIn(gone, out)
        self.assertEqual(out, "# T\n\n## A\nA sentence (Smith, 2020).\nNext\n end.\nLast.\n")

    def test_title_page_validation(self):
        cases = [("not json", "{", "the file is not valid JSON"), ("a list", '["A. Student"]', "the file is a list"),
                 ("an unknown key", '{"email": "a@b.c"}', "email"), ("a number", '{"author": 7}', "author"),
                 ("empty", '{"course": ""}', "course"), ("too long", json.dumps({"date": "x" * 201}), "date"),
                 ("a line break", json.dumps({"instructor": "Dr\nX"}), "instructor"),
                 ("a control character", json.dumps({"affiliation": "U\x1bX"}), "affiliation")]
        for label, raw, field in cases:
            with self.subTest(label):
                self.title(raw)
                with self.assertRaises(Problem) as cm:
                    finalize.title_page(SLUG)
                p = cm.exception
                self.assertTrue(p.what.startswith("title-page.json of my-paper: "), p.what)
                self.assertIn(field, p.what[len("title-page.json of my-paper: "):])
                self.assertEqual(p.why, "the title page prints these values as the user gave them")
                self.assertIn("author, affiliation, course, instructor, date (each 1-200 characters, one line)", p.fix)
        self.title(json.dumps({"date": "x" * 200, "author": "A. Student"}))
        self.assertEqual(finalize.title_page(SLUG)["date"], "x" * 200)
        os.remove(os.path.join(self.d, finalize.TITLE_PAGE))
        self.assertEqual(finalize.title_page(SLUG), finalize.PLACEHOLDERS)
        self.assertEqual(finalize.placeholders(SLUG), list(finalize.TITLE_FIELDS))

    def test_invalid_title_page_fails_the_gate(self):
        self.accepted()
        self.title('{"author": 7}')
        problems = finalize.gate_finalize(SLUG)
        self.assertEqual([p.what for p in problems], ["title-page.json of my-paper: author must be a string, not a "
                                                      "number"])
        self.assertEqual(self.cli("gate", "finalize", SLUG)[0], 1)

    def test_gate_warns_placeholders(self):
        self.accepted()
        self.title('{"author": "A. Student"}')
        self.assertEqual(finalize.placeholders(SLUG), ["affiliation", "course", "instructor", "date"])
        code, _, err = self.cli("gate", "finalize", SLUG)
        self.assertEqual(code, 0, err)
        lines = [ln for ln in err.splitlines() if ln.startswith("WARNING")]
        self.assertEqual(len(lines), 1, err)
        self.assertIn("affiliation, course, instructor, date", lines[0])
        self.assertIn("[Department, University]", lines[0])
        self.assertNotIn("author", lines[0].split(":")[0])

    def test_optional_inputs_absent_stay_current(self):
        self.accepted()
        approve(self.d, "finalize")
        inputs = self.load_approval()["inputs"]
        for name in ("review-2/decision.json", "response-1.json", "title-page.json"):
            self.assertEqual(inputs[name], "")
        self.assertIsNone(finalize.approval_problem(SLUG))
        self.title('{"author": "A. Student"}')
        p = finalize.approval_problem(SLUG)
        self.assertIsNotNone(p)
        self.assertIn("title-page.json", p.what)
        self.assertIn("stage.sh reapprove my-paper finalize", p.fix)

    def test_approval_not_in_ledger(self):
        self.accepted()
        approve(self.d, "finalize")
        self.assertIsNone(finalize.approval_problem(SLUG))
        os.remove(ledger.entry_path(SLUG, "finalize"))
        p = finalize.approval_problem(SLUG)
        self.assertIsNotNone(p)
        self.assertEqual(p.what, "the finalize approval of my-paper is not in the approval ledger")
        self.assertIn("stage.sh adopt my-paper", p.fix)

    def test_approval_problem_without_run_json_fails_closed(self):
        self.accepted()
        approve(self.d, "finalize")
        os.remove(os.path.join(self.d, "run.json"))
        p = finalize.approval_problem(SLUG)
        self.assertIsNotNone(p)
        self.assertIn("run.json", "%s %s" % (p.what, p.why))
        os.remove(ledger.entry_path(SLUG, "finalize"))
        p = finalize.approval_problem(SLUG)
        self.assertIsNotNone(p)
        self.assertEqual(p.what, "the finalize approval of my-paper is not in the approval ledger")

    def test_approval_without_response_final_key(self):
        """A finalize approval made before response-final.json was an input (real run 7) stays current while the run
        has none (B5)."""
        rounds.finalized(SLUG)
        approve(self.d, "finalize")
        data = self.load_approval()
        self.assertEqual(data["inputs"].pop("response-final.json"), "")
        with open(os.path.join(self.d, "approvals", "finalize.json"), "w", encoding="utf-8") as f:
            json.dump(data, f)
        record(SLUG, "finalize")  # the user's approval as it was then (stage.sh recorded it)
        self.assertIsNone(finalize.approval_problem(SLUG))
        ids = [c["id"] for c in revise._comments(SLUG, 2, revise._decision(SLUG, 2))]
        path = wording.inbox_path(SLUG)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"round": 2, "entries": [{"id": i, "action": "not-answered", "text": "Out of scope."}
                                               for i in ids]}, f)
        wording.record(SLUG, path)
        p = finalize.approval_problem(SLUG)
        self.assertIsNotNone(p)
        self.assertIn("response-final.json", p.what)
        self.assertNotIn("paper.md", p.what)
        self.assertIn("stage.sh reapprove my-paper finalize", p.fix)

    def test_required_input_recorded_empty_stays_stale(self):
        self.accepted()
        os.remove(os.path.join(self.d, "integrity-2.json"))
        approve(self.d, "finalize")
        self.assertEqual(self.load_approval()["inputs"]["integrity-2.json"], "")
        self.assertEqual(run.stale_inputs(SLUG, "finalize", self.load_approval()), ["integrity-2.json"])

    def test_each_input_change_is_stale(self):
        rounds.finalized(SLUG)
        approve(self.d, "finalize")
        self.assertIsNone(finalize.approval_problem(SLUG))
        for name in ("paper.md", "provenance.jsonl", "integrity-2.json", "review-1/decision.json",
                     "review-2/decision.json", "response-1.json", "delta-1.json"):
            with self.subTest(name):
                path = os.path.join(self.d, name)
                with open(path, "rb") as f:
                    before = f.read()
                with open(path, "ab") as f:
                    f.write(b" ")
                p = finalize.approval_problem(SLUG)
                self.assertIsNotNone(p)
                self.assertIn(name, p.what)
                with open(path, "wb") as f:
                    f.write(before)
                self.assertIsNone(finalize.approval_problem(SLUG))

    def test_pre_m7_approval_is_stale(self):
        self.accepted()
        approve(self.d, "finalize")
        data = self.load_approval()
        data["inputs"] = {n: data["inputs"][n] for n in run._RESEARCH_INPUTS}
        with open(os.path.join(self.d, "approvals", "finalize.json"), "w", encoding="utf-8") as f:
            json.dump(data, f)
        p = finalize.approval_problem(SLUG)
        self.assertIsNotNone(p)
        self.assertIn("paper.md", p.what)
        self.assertIn("stage.sh reapprove my-paper finalize", p.fix)

    def test_gate_refuses_what_export_refuses(self):
        """`ara gate finalize` names the same WHAT as export.markdown for Pandoc syntax and a missing title (final
        review I3), so the user never approves a paper the export then refuses."""
        self.accepted()
        with open(paper.path(SLUG), encoding="utf-8") as f:
            text = f.read()
        title = "# Remote work and wellbeing\n"
        para = "In one sample of 1,200 employees, 47% preferred hybrid work (Smith, 2020)."
        self.assertIn(title, text)
        self.assertIn(para, text)
        cases = {":::": text.replace(para, para + '\n::: {custom-style="Bibliography"}', 1),
                 "{=": text.replace(para, para + ' `<w:p/>`{=openxml}', 1),
                 "<div": text.replace(para, para + '\n<div custom-style="Title">', 1),
                 "title": text.replace(title, "", 1)}
        for label, changed in cases.items():
            with self.subTest(label):
                with open(paper.path(SLUG), "w", encoding="utf-8") as f:
                    f.write(changed)
                with self.assertRaises(Problem) as cm:
                    export.markdown(SLUG, False)
                what = cm.exception.what
                self.assertIn(label, what)
                self.assertIn(what, [p.what for p in finalize.gate_finalize(SLUG)])
                code, _, err = self.cli("gate", "finalize", SLUG)
                self.assertEqual(code, 1)
                self.assertIn(what, err)
