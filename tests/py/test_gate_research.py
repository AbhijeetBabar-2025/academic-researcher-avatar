import contextlib
import csv
import io
import json
import os
import tempfile
import unittest
from unittest import mock

from ara import apa, cli, citecheck, gates, library, paths, run, screening

ABS_A = "Remote workers reported higher job satisfaction when they chose their own schedules"
ABS_B = "Isolation at home was linked to lower wellbeing among new employees in the sample"
RECS = [
    {"doi": "10.1234/aaa", "type": "journal-article", "title": "Remote work and satisfaction", "journal": "Work Journal",
     "volume": "1", "issue": "2", "pages": "1-10", "year": 2020, "authors": [{"given": "Ann", "family": "Smith"}],
     "title_override": None, "retracted": False, "source": "crossref", "verified_at": "2026-01-01"},
    {"doi": "10.1234/bbb", "type": "journal-article", "title": "Isolation and wellbeing", "journal": "Health Review",
     "volume": "3", "issue": "4", "pages": "11-20", "year": 2021, "authors": [{"given": "Bo", "family": "Jones"}],
     "title_override": None, "retracted": False, "source": "crossref", "verified_at": "2026-01-01"},
]


def write_csv(path, cols, rows):
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


class GateResearchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.dict(os.environ, {"ARA_WORKSPACE": self.tmp.name})
        p.start()
        self.addCleanup(p.stop)
        run.new("my-paper", {"topic": "remote work", "year_from": 2015, "year_to": 2024})
        self.d = paths.run_dir("my-paper")
        library.save(RECS)
        os.makedirs(paths.abstracts_dir())
        for doi, text in (("10.1234/aaa", ABS_A), ("10.1234/bbb", ABS_B)):
            with open(os.path.join(paths.abstracts_dir(), doi.replace("/", "-").replace(".", "-") + ".txt"),
                      "w", encoding="utf-8") as f:
                f.write(text + "\n")
        with open(os.path.join(self.d, "rq-brief.md"), "w", encoding="utf-8") as f:
            f.write("## Question\nx\n## Sub-questions\n- a\n## Inclusion criteria\n- a\n## Exclusion criteria\n- a\n"
                    "## Search phrases\n- one\n- two\n- three\n## Years\n2015-2024\n")
        self.approve("research-plan")
        rows = [{"doi": r["doi"], "title": r["title"], "year": str(r["year"]), "origin": "search", "query_id": "Q1",
                 "decision": "include", "reason_code": "", "note": ""} for r in RECS]
        rows.append({"doi": "10.1234/ccc", "title": "Off topic", "year": "2019", "origin": "search", "query_id": "Q1",
                     "decision": "exclude", "reason_code": "OFF_TOPIC", "note": ""})
        screening.save("my-paper", rows)
        screening.prisma("my-paper")
        mrows = []
        for r in RECS:
            m = {c: "x" for c in citecheck.MATRIX_COLUMNS}
            m.update(doi=r["doi"], evidence_from="abstract", peer_review_confirmed="unknown")
            mrows.append(m)
        write_csv(os.path.join(self.d, "matrix.csv"), citecheck.MATRIX_COLUMNS, mrows)
        write_csv(os.path.join(self.d, "quotes.csv"), ["id", "doi", "page", "quote", "used_for"], [
            {"id": "Q1", "doi": "10.1234/aaa", "page": "", "quote": ABS_A, "used_for": "findings"},
            {"id": "Q2", "doi": "10.1234/bbb", "page": "", "quote": ABS_B, "used_for": "findings"}])
        self.brief()

    def approve(self, name, by="human"):
        with open(os.path.join(self.d, "approvals", name + ".json"), "w", encoding="utf-8") as f:
            json.dump({"stage": name, "approved_by": by}, f)

    def brief(self, findings=None, method=None):
        refs = "\n".join(apa.reference(r) for r in sorted(RECS, key=apa.sort_key))
        findings = findings or ("Workers with flexible schedules were more satisfied (Smith, 2020) [Q1].\n\n"
                                "Isolation lowered wellbeing (Jones, 2021) [Q2].")
        method = method or "Searched OpenAlex; 3 records were screened and 2 included."
        with open(os.path.join(self.d, "brief.md"), "w", encoding="utf-8") as f:
            f.write("## Question\nDoes remote work help?\n\n## Method\n%s\n\n## Findings\n%s\n\n"
                    "## Gaps\nNo long-term studies.\n\n## References\n%s\n" % (method, findings, refs))

    def gate(self):
        return gates.run_gate("research", "my-paper")

    def text(self):
        return " | ".join("%s %s %s" % (p.what, p.why, p.fix) for p in self.gate())

    def test_complete_run_passes(self):
        self.assertEqual([p.what for p in self.gate()], [])

    def test_missing_approval_fails(self):
        os.remove(os.path.join(self.d, "approvals", "research-plan.json"))
        self.assertIn("research-plan", self.text())

    def test_approval_not_by_human_fails(self):
        os.remove(os.path.join(self.d, "approvals", "research-plan.json"))
        self.approve("research-plan", by="agent")
        self.assertIn("human", self.text())

    def test_mutated_quote_fails(self):
        write_csv(os.path.join(self.d, "quotes.csv"), ["id", "doi", "page", "quote", "used_for"], [
            {"id": "Q1", "doi": "10.1234/aaa", "page": "",
             "quote": ABS_A.replace("higher", "lower"), "used_for": "findings"},
            {"id": "Q2", "doi": "10.1234/bbb", "page": "", "quote": ABS_B, "used_for": "findings"}])
        self.assertIn("Q1", self.text())

    def test_included_doi_without_matrix_row_fails(self):
        write_csv(os.path.join(self.d, "matrix.csv"), citecheck.MATRIX_COLUMNS, [
            dict({c: "x" for c in citecheck.MATRIX_COLUMNS}, doi="10.1234/aaa", evidence_from="abstract",
                 peer_review_confirmed="unknown")])
        self.assertIn("10.1234/bbb", self.text())

    def test_stale_prisma_fails_with_fix(self):
        path = os.path.join(self.d, "prisma.json")
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        d["included"] = 5
        with open(path, "w", encoding="utf-8") as f:
            json.dump(d, f)
        self.assertTrue(any("python3 -m ara prisma my-paper" in p.fix for p in self.gate()))

    def test_missing_prisma_fails(self):
        os.remove(os.path.join(self.d, "prisma.json"))
        self.assertIn("python3 -m ara prisma my-paper", self.text())

    def test_undecided_screening_fails(self):
        rows = screening.load("my-paper")
        rows[2]["decision"] = ""
        rows[2]["reason_code"] = ""
        screening.save("my-paper", rows)
        self.assertIn("undecided", self.text())

    def test_findings_paragraph_without_qid_fails(self):
        self.brief(findings="Workers were satisfied (Smith, 2020) [Q1].\n\nIsolation hurt (Jones, 2021).")
        problems = self.gate()
        self.assertEqual(len(problems), 1)
        self.assertIn("Findings", problems[0].what)

    def test_findings_qid_must_exist(self):
        self.brief(findings="Workers were satisfied (Smith, 2020) [Q1].\n\nIsolation hurt (Jones, 2021) [Q9].")
        self.assertIn("Q9", self.text())

    def test_missing_brief_fails(self):
        os.remove(os.path.join(self.d, "brief.md"))
        self.assertIn("brief.md", self.text())

    def test_missing_section_fails(self):
        path = os.path.join(self.d, "brief.md")
        with open(path, encoding="utf-8") as f:
            t = f.read().replace("## Gaps", "## Holes")
        with open(path, "w", encoding="utf-8") as f:
            f.write(t)
        self.assertIn("## Gaps", self.text())

    def test_method_without_prisma_numbers_fails(self):
        self.brief(method="We searched some databases.")
        self.assertIn("Method", self.text())

    def test_hand_typed_reference_fails(self):
        path = os.path.join(self.d, "brief.md")
        with open(path, encoding="utf-8") as f:
            t = f.read().replace("Work Journal", "Wrok Journal")
        with open(path, "w", encoding="utf-8") as f:
            f.write(t)
        self.assertIn("APA-7", self.text())

    def test_same_author_same_year_references_are_ambiguous(self):
        twin = dict(RECS[0], doi="10.1234/ccc", title="Another paper")
        library.save(RECS + [twin])
        refs = "\n".join(apa.reference(r) for r in sorted(RECS + [twin], key=apa.sort_key))
        path = os.path.join(self.d, "brief.md")
        with open(path, encoding="utf-8") as f:
            t = f.read()
        with open(path, "w", encoding="utf-8") as f:
            f.write(t[:t.index("## References")] + "## References\n" + refs + "\n")
        self.assertIn("share the in-text citation", self.text())

    def test_all_problems_reported_together(self):
        os.remove(os.path.join(self.d, "approvals", "research-plan.json"))
        os.remove(os.path.join(self.d, "prisma.json"))
        self.assertGreaterEqual(len(self.gate()), 2)

    def test_refs_command_prints_included_references_only(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli.main(["refs", "my-paper"]), 0)
        self.assertEqual(out.getvalue().splitlines(), [apa.reference(r) for r in sorted(RECS, key=apa.sort_key)])

    def test_refs_command_without_included_papers_fails(self):
        screening.save("my-paper", [])
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(cli.main(["refs", "my-paper"]), 1)
        self.assertIn("FIX:", err.getvalue())


if __name__ == "__main__":
    unittest.main()
