"""The export Markdown (ara/export.py): the clean paper-final.md text and the in-memory DOCX variant, with the
references from the same code as `ara apa` and `ara refs --paper` (decisions D4, D5, F5, D8)."""
import json
import os

from ara import apa, export, finalize, paper, run
from ara.util import Problem
from tests.fixtures import rounds
from tests.py.test_gate_research import RECS, approve
from tests.py.test_review import SLUG, ReviewCase

PUNCT = "\\`*_{}[]<>()#+-.!|~^$@\"'"
STATEMENT_MARKUP = "Drafted with *AI* help_under [x] direction (Claude)."


class ExportMarkdownTest(ReviewCase):
    def setUp(self):
        super().setUp()
        rounds.finalized(SLUG)
        self.title_page({"author": "A. Student", "course": "PSY 101"})

    # helpers
    def title_page(self, data):
        with open(os.path.join(self.d, finalize.TITLE_PAGE), "w", encoding="utf-8") as f:
            json.dump(data, f)

    def paper_text(self):
        with open(paper.path(SLUG), encoding="utf-8") as f:
            return f.read()

    def write(self, text, binary=None):
        with open(paper.path(SLUG), "wb") as f:
            f.write(binary if binary is not None else text.encode("utf-8"))

    def refs_lines(self):
        code, out, err = self.cli("refs", SLUG, "--paper")
        self.assertEqual(code, 0, err)
        return out.splitlines()

    def section_lines(self, text, heading):
        """The non-blank lines after heading, up to the next heading."""
        lines = text.split("\n")
        start = lines.index(heading) + 1
        out = []
        for ln in lines[start:]:
            if ln.startswith("#"):
                break
            if ln.strip():
                out.append(ln)
        return out

    def assert_in_order(self, text, pieces):
        pos = 0
        for piece in pieces:
            i = text.find(piece, pos)
            self.assertGreaterEqual(i, 0, "%r not found after position %d in:\n%s" % (piece, pos, text))
            pos = i + len(piece)

    # tests
    def test_reference_parts_join_is_reference(self):
        base = dict(RECS[0])
        extra = [dict(base, doi="10.1/none", authors=[]), dict(base, doi="10.1/nojournal", journal=None),
                 dict(base, doi="10.1/ip", volume="7", issue="3", pages="100-120"),
                 dict(base, doi="10.1/nov", volume=None, issue=None, pages=None)]
        for r in RECS + extra:
            with self.subTest(r["doi"]):
                parts = apa.reference_parts(r, "a")
                self.assertTrue(all(isinstance(t, str) and isinstance(i, bool) for t, i in parts))
                joined = "".join("*%s*" % t if i else t for t, i in parts)
                self.assertEqual(apa.reference(r, "a"), joined)
                self.assertEqual(apa.reference(r), "".join("*%s*" % t if i else t for t, i in apa.reference_parts(r)))
        italic = [t for t, i in apa.reference_parts(RECS[0]) if i]
        self.assertEqual(italic, ["Work Journal", "1"])

    def test_reference_texts_equal_ara_apa(self):
        texts = export.reference_texts(SLUG)
        refs = self.refs_lines()
        self.assertEqual(len(texts), 2)
        self.assertEqual(texts, [ln.replace("*", "") for ln in refs])
        dois = paper.cited_dois(SLUG)
        code, out, err = self.cli("apa", "--run", SLUG, *dois)
        self.assertEqual(code, 0, err)
        self.assertEqual(texts, [ln.replace("*", "") for ln in out.splitlines()])
        self.assertEqual([r["doi"] for r, _ in paper.reference_records(SLUG)], dois)

    def test_clean_markdown_references_verbatim(self):
        md = export.markdown(SLUG, False)
        self.assertEqual(self.section_lines(md, "## References"), self.refs_lines())

    def test_md_text(self):
        for c in PUNCT:
            with self.subTest(c):
                self.assertEqual(export.md_text(c), "\\" + c)
        self.assertEqual(export.md_text(PUNCT), "".join("\\" + c for c in PUNCT))
        self.assertEqual(export.md_text("Ab 12 é"), "Ab 12 é")
        self.assertTrue(export.md_text("1. x").startswith("1\\."))

    def test_markers_stripped_both_variants(self):
        text = self.paper_text()
        self.assertIn("<!-- q:Q1 -->", text)
        self.write(text.replace("## Isolation\n", "## Isolation\n<!-- ara:method -->\n<!-- a comment\nspanning "
                                "lines -->\n", 1))
        outs = {}
        for for_docx in (False, True):
            md = export.markdown(SLUG, for_docx)
            for gone in ("<!--", "-->", "q:Q", "ara:method", "spanning"):
                self.assertNotIn(gone, md)
            outs[for_docx] = md
        lf = self.paper_text()
        self.write(None, ("\ufeff" + lf.replace("\n", "\r\n")).encode("utf-8"))
        for for_docx in (False, True):
            self.assertEqual(export.markdown(SLUG, for_docx), outs[for_docx])

    def test_gap_refused(self):
        text = self.paper_text()
        sentence = "Future work should follow newcomers over several years."
        self.write(text.replace(sentence, sentence + " [MATERIAL GAP: no long studies]", 1))
        want = finalize.gap_problems(SLUG, finalize.strip_comments(self.paper_text()))
        self.assertEqual(len(want), 1)
        for for_docx in (False, True):
            with self.assertRaises(Problem) as cm:
                export.markdown(SLUG, for_docx)
            self.assertEqual((cm.exception.what, cm.exception.why, cm.exception.fix),
                             (want[0].what, want[0].why, want[0].fix))
        self.write(text.replace(sentence, sentence + " <!-- [MATERIAL GAP: no long studies] -->", 1))
        self.assertNotIn("MATERIAL GAP", export.markdown(SLUG, True))

    def test_docx_variant_layout(self):
        text = self.paper_text()
        self.write(text.replace("In one sample of 1,200", "### Method\n\nIn one sample of 1,200", 1))
        md = export.markdown(SLUG, True)
        statement = run.load(SLUG)["disclosure"]["statement"]
        self.assert_in_order(md, [
            '::: {custom-style="Title"}\nRemote work and wellbeing\n:::',
            '::: {custom-style="Title Page"}\n%s\n:::' % export.md_text("A. Student"),
            '::: {custom-style="Title Page"}\n%s\n:::' % export.md_text("[Department, University]"),
            '::: {custom-style="Title Page"}\n%s\n:::' % export.md_text("PSY 101"),
            '::: {custom-style="Title Page"}\n%s\n:::' % export.md_text("[Instructor name]"),
            '::: {custom-style="Title Page"}\n%s\n:::' % export.md_text("[Due date]"),
            export.PAGE_BREAK,
            '::: {custom-style="Paper Title"}\nRemote work and wellbeing\n:::',
            "Remote work changed how people schedule their days (Smith, 2020).",
            "\n# Satisfaction\n",
            "\n## Method\n",
            "\n# Isolation\n",
            "\n# Conclusion\n",
            "\n# AI Use Disclosure\n\n%s\n" % export.md_text(statement),
            export.PAGE_BREAK,
            "\n# References\n",
            '::: {custom-style="Bibliography"}\n',
        ])
        self.assertEqual(md.count(export.PAGE_BREAK), 2)
        self.assertNotIn("Introduction", md)
        for old in ("## Satisfaction", "### Method", "## AI Use Disclosure", "## References"):
            self.assertNotIn("\n%s\n" % old, md)
        self.assertEqual(export.PAGE_BREAK,
                         '```{=openxml}\n<w:p><w:r><w:br w:type="page"/></w:r></w:p>\n```')
        bib = md[md.index('::: {custom-style="Bibliography"}\n'):]
        parts = [apa.reference_parts(r, s) for r, s in paper.reference_records(SLUG)]
        self.assertIn(export.references_markdown(parts), bib)
        self.assertIn("*Health Review*", bib)
        self.assertIn("Jones, B\\. \\(2021\\)\\.", bib)
        # review focus 2: a value typed with markup is printed literally
        self.title_page({"author": "Jane *Doe*"})
        md = export.markdown(SLUG, True)
        self.assertIn('::: {custom-style="Title Page"}\n%s\n:::' % export.md_text("Jane *Doe*"), md)
        self.assertIn("Jane \\*Doe\\*", md)

    def test_references_markdown(self):
        parts = [[("A, B. (2020). T. ", False), ("J", True), (", ", False), ("1", True), (". x", False)],
                 [("1. *x* ", False), ("A_b", True)]]
        self.assertEqual(export.references_markdown(parts),
                         "A, B\\. \\(2020\\)\\. T\\. *J*, *1*\\. x\n\n1\\. \\*x\\* *A\\_b*")

    def test_clean_variant_has_no_pandoc_syntax(self):
        md = export.markdown(SLUG, False)
        self.assertNotIn(":::", md)
        self.assertNotIn("{=openxml}", md)
        self.assertTrue(md.startswith("# Remote work and wellbeing\n\nA. Student\n\n[Department, University]\n\n"
                                      "PSY 101\n\n[Instructor name]\n\n[Due date]\n\n## Introduction\n"), md[:300])
        statement = run.load(SLUG)["disclosure"]["statement"]
        self.assertIn("\n## AI Use Disclosure\n\n%s\n\n## References\n\n" % statement, md)
        self.assertTrue(md.endswith("\n") and not md.endswith("\n\n"))

    def test_disclosure_statement_with_markup_is_escaped(self):
        path = os.path.join(self.d, "run.json")
        with open(path, encoding="utf-8") as f:
            m = json.load(f)
        old = m["disclosure"]["statement"]
        m["disclosure"]["statement"] = STATEMENT_MARKUP
        with open(path, "w", encoding="utf-8") as f:
            json.dump(m, f, indent=2)
        self.write(self.paper_text().replace(old, STATEMENT_MARKUP, 1))
        for name in ("research-plan", "research", "plan"):
            approve(self.d, name)
        md = export.markdown(SLUG, True)
        self.assertIn("\n# AI Use Disclosure\n\n%s\n" % export.md_text(STATEMENT_MARKUP), md)
        self.assertIn("\\*AI\\* help\\_under \\[x\\]", md)

    def test_no_disclosure_without_statement(self):
        path = os.path.join(self.d, "run.json")
        with open(path, encoding="utf-8") as f:
            m = json.load(f)
        m["drafting"] = False
        m["disclosure"] = {"ai_drafting": False, "statement": ""}
        with open(path, "w", encoding="utf-8") as f:
            json.dump(m, f, indent=2)
        for for_docx in (False, True):
            md = export.markdown(SLUG, for_docx)
            self.assertNotIn("AI Use Disclosure", md)
            self.assertIn("References\n", md)
