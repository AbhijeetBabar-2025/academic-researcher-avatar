import contextlib
import io
import json
import os
import tempfile
import unittest
from unittest import mock

from ara import cli, citecheck, gates, integrity, library, paper, screening
from tests.fixtures.draft import record_all, write_paper
from tests.fixtures.integrity import make_golden
from tests.py.test_gate_research import RECS, write_csv

SLUG = "my-paper"
MARKER = "<!-- ara:method -->"
ABSTRACTS = "Only the abstracts of the included papers were read; no full text was read."


class MethodTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.dict(os.environ, {"ARA_WORKSPACE": self.tmp.name})
        p.start()
        self.addCleanup(p.stop)
        os.environ.pop("ARA_FIXTURES", None)
        self.d = make_golden()

    # helpers
    def render(self):
        from ara import method
        return method.render(SLUG)

    def read(self):
        with open(paper.path(SLUG), encoding="utf-8") as f:
            return f.read()

    def paste(self, before, text=None, marker=MARKER):
        """Put the method paragraph (and its marker) under '### Method' just before the '## <before>' heading."""
        text = self.render() if text is None else text
        block = "### Method\n%s\n%s\n\n" % (text, marker) if marker else "### Method\n%s\n\n" % text
        doc = self.read()
        self.assertIn("## %s\n" % before, doc)
        write_paper(SLUG, doc.replace("## %s\n" % before, block + "## %s\n" % before, 1))
        record_all()

    def matrix(self, values):
        """screening.csv and matrix.csv with one included search row per evidence_from value."""
        recs = []
        for i, ev in enumerate(values):
            r = dict(RECS[0], doi="10.9999/m%d" % i, title="Paper %d" % i)
            recs.append((r, ev))
        library.save(list(library.load()) + [r for r, _ in recs])
        rows = [{"doi": r["doi"], "title": r["title"], "year": str(r["year"]), "origin": "search", "query_id": "Q1",
                 "decision": "include", "reason_code": "", "note": ""} for r, _ in recs]
        screening.save(SLUG, rows)
        mrows = []
        for r, ev in recs:
            m = {c: "x" for c in citecheck.MATRIX_COLUMNS}
            m.update(doi=r["doi"], evidence_from=ev, peer_review_confirmed="unknown")
            mrows.append(m)
        write_csv(os.path.join(self.d, "matrix.csv"), citecheck.MATRIX_COLUMNS, mrows)

    def failing(self):
        return {c["id"] for c in integrity.run_checks(SLUG)["checks"] if c["failed"]}

    def cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    # facts and render
    def test_facts_shape(self):
        from ara import method
        f = method.facts(SLUG)
        self.assertEqual(f["sources"], ["OpenAlex"])
        self.assertEqual(f["phrases"], ["one", "two", "three"])
        self.assertEqual((f["year_from"], f["year_to"]), (2015, 2024))
        self.assertEqual((f["inclusion"], f["exclusion"]), (["a"], ["a"]))
        self.assertEqual(f["prisma"], screening.counts(SLUG))
        self.assertEqual(f["evidence"], {"full-text": 0, "abstract": 2, "none": 0})
        self.assertEqual(method.MARK, "ara:method")

    def test_render_states_run_facts(self):
        text = self.render()
        with open(os.path.join(self.d, "prisma.json"), encoding="utf-8") as f:
            pr = json.load(f)
        self.assertIn("OpenAlex", text)
        for phrase in ("one", "two", "three"):
            self.assertIn("*%s*" % phrase, text)
        self.assertIn("from 2015 to 2024", text)
        self.assertIn("Inclusion criteria: a.", text)
        ident = pr["identified"]["search"] + pr["identified"]["corpus"]
        self.assertIn("Of %d records identified" % ident, text)
        self.assertIn("%d duplicates were removed" % pr["duplicates_removed"], text)
        self.assertIn("%d were screened" % pr["screened"], text)
        self.assertIn("%d was excluded (OFF_TOPIC 1)" % sum(pr["excluded_by_reason"].values()), text)
        self.assertIn("%d were included" % pr["included"], text)
        self.assertTrue(text.startswith("Method. Records were identified by searching OpenAlex with 3 phrases "
                                        "(*one*; *two*; *three*) for work published from 2015 to 2024."), text)
        self.assertNotIn("\n", text)

    def test_render_abstracts_only(self):
        self.assertTrue(self.render().endswith(" " + ABSTRACTS), self.render())

    def test_render_mixed_evidence(self):
        self.matrix(["full-text"] * 2 + ["abstract"] * 3 + ["none"])
        self.assertTrue(self.render().endswith(
            " The full text was read for 2 of the 6 included papers, only the abstract for 3, and 1 was included on "
            "its title alone."), self.render())

    def test_render_no_full_text_with_title_only_rows(self):
        self.matrix(["abstract"] * 4 + ["none"] * 2)
        self.assertTrue(self.render().endswith(
            " No full text was read: only the abstract was read for 4 of the 6 included papers, and 2 were included "
            "on their titles alone."), self.render())

    def test_render_all_full_text(self):
        self.matrix(["full-text"] * 3)
        self.assertTrue(self.render().endswith(" The full text of all 3 included papers was read."), self.render())

    def test_render_refuses_an_included_paper_without_evidence(self):
        from ara import method
        from ara.util import Problem
        self.matrix(["abstract", ""])
        with self.assertRaises(Problem) as cm:
            method.render(SLUG)
        self.assertIn("10.9999/m1", cm.exception.what)

    def test_render_corpus_origin(self):
        rows = screening.load(SLUG)
        rows.append({"doi": "", "title": "own.pdf", "year": "", "origin": "corpus", "query_id": "",
                     "decision": "exclude", "reason_code": "NO_DOI", "note": "file: own.pdf"})
        screening.save(SLUG, rows)
        self.assertIn("from 2015 to 2024, and 1 PDF supplied by the author.", self.render())
        rows = [dict(r, origin="corpus", query_id="") for r in screening.load(SLUG)]
        screening.save(SLUG, rows)
        text = self.render()
        self.assertIn("Records were identified from 4 PDFs supplied by the author.", text)
        self.assertNotIn("OpenAlex", text)

    def test_render_has_no_quotation_marks(self):
        path = os.path.join(self.d, "rq-brief.md")
        with open(path, encoding="utf-8") as f:
            brief = f.read()
        with open(path, "w", encoding="utf-8") as f:
            f.write(brief.replace("- one\n", '- "remote work" wellbeing\n')
                    .replace("## Inclusion criteria\n- a\n", "## Inclusion criteria\n- studies of “hybrid work”\n"))
        text = self.render()
        for mark in ('"', "“", "”"):
            self.assertNotIn(mark, text)
        self.assertIn("*remote work wellbeing*", text)
        self.assertIn("studies of hybrid work", text)

    # the marked paragraph in the gates
    def test_marked_paragraph_passes_draft_and_integrity(self):
        self.paste("Satisfaction")
        doc = paper.read(SLUG)
        marked = [p for p in doc.section("Introduction").paragraphs if p.method]
        self.assertEqual(len(marked), 1)
        self.assertEqual(gates.gate_draft(SLUG), [])
        report = integrity.run_checks(SLUG)
        self.assertEqual(report["verdict"], "PASS", report["failures"])

    def test_marked_paragraph_in_a_middle_section_passes(self):
        self.paste("Isolation")
        self.assertEqual(gates.gate_draft(SLUG), [])
        report = integrity.run_checks(SLUG)
        self.assertEqual(report["verdict"], "PASS", report["failures"])

    def test_edited_method_paragraph_fails(self):
        text = self.render()
        self.assertIn("2 were included", text)
        self.paste("Satisfaction", text.replace("2 were included", "5 were included"))
        problems = gates.gate_draft(SLUG)
        hits = [p for p in problems if "method paragraph" in p.what]
        self.assertEqual(len(hits), 1, [p.what for p in problems])
        self.assertIn("python3 -m ara method %s" % SLUG, hits[0].fix)
        self.assertIn("NUMBER_IN_QUOTE", self.failing())

    def test_edited_middle_method_paragraph_loses_both_exemptions(self):
        self.paste("Isolation", self.render().replace("3 were screened", "4 were screened"))
        whats = [p.what for p in gates.gate_draft(SLUG)]
        self.assertTrue(any("neither an in-text citation" in w for w in whats), whats)
        self.assertTrue({"NUMBER_IN_QUOTE", "PARAGRAPH_CITED"} <= self.failing())

    def test_rewrapped_method_paragraph_is_current(self):
        self.paste("Satisfaction", self.render().replace(" Of ", "\nOf ", 1))
        self.assertEqual(gates.gate_draft(SLUG), [])

    def test_unmarked_copy_gets_no_exemption(self):
        self.paste("Satisfaction", marker="")
        self.assertIn("NUMBER_IN_QUOTE", self.failing())

    def test_paragraph_goes_stale_when_run_data_changes(self):
        self.paste("Satisfaction")
        with open(os.path.join(self.d, "rq-brief.md"), encoding="utf-8") as f:
            brief = f.read()
        with open(os.path.join(self.d, "rq-brief.md"), "w", encoding="utf-8") as f:
            f.write(brief.replace("- three\n", "- three\n- four\n"))
        whats = [p.what for p in gates.gate_draft(SLUG)]
        self.assertTrue(any("method paragraph" in w for w in whats), whats)

    def test_two_method_markers_is_a_problem(self):
        self.paste("Satisfaction")
        self.paste("Isolation")
        doc = paper.read(SLUG)
        self.assertTrue(any("ara:method" in p.what for p in doc.problems), [p.what for p in doc.problems])
        self.assertTrue(any("ara:method" in p.what for p in gates.gate_draft(SLUG)))

    def test_marker_with_spaces_attaches(self):
        doc = paper.parse("# T\n\n## S\nSome text.\n<!--   ara:method  -->\n\nOther text.\n")
        self.assertEqual([p.method for p in doc.sections[0].paragraphs], [True, False])
        self.assertEqual(doc.problems, [])

    def test_cli_method_prints_paragraph_then_marker(self):
        code, out, err = self.cli("method", SLUG)
        self.assertEqual(code, 0, err)
        lines = out.rstrip("\n").split("\n")
        self.assertEqual(lines, [self.render(), MARKER])


if __name__ == "__main__":
    unittest.main()
