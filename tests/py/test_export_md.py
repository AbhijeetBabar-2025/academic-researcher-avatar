"""The export Markdown (ara/export.py): the clean paper-final.md text and the in-memory DOCX variant, with the
references from the same code as `ara apa` and `ara refs --paper` (decisions D4, D5, F5, D8)."""
import json
import os

from ara import apa, export, finalize, paper, run
from ara.util import Problem
from tests.fixtures import rounds
from tests.py.test_gate_research import RECS, approve
from tests.py.test_review import SLUG, ReviewCase

PUNCT = "\\`*_{}[]<>()#+-.!|~^$@\"'&"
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
        golden = {  # as `ara apa` printed them before reference_parts existed (HEAD 4a37885)
            "10.1234/aaa": "Smith, A. (2020a). Remote work and satisfaction. *Work Journal*, *1*(2), 1–10. "
                           "https://doi.org/10.1234/aaa",
            "10.1/nojournal": "Smith, A. (2020a). Remote work and satisfaction. , *1*(2), 1–10. "
                              "https://doi.org/10.1/nojournal",
            "10.1/ip": "Remote work and satisfaction. (2020a). *Work Journal*, *7*(3), 100–120. https://doi.org/10.1/ip",
        }
        for r in RECS[:1] + [dict(base, doi="10.1/nojournal", journal=None),
                             dict(base, doi="10.1/ip", authors=[], volume="7", issue="3", pages="100-120")]:
            with self.subTest("golden " + r["doi"]):
                self.assertEqual(apa.reference(r, "a"), golden[r["doi"]])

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
        self.assertEqual(export.md_text("Cats &amp; dogs &copy; x"), "Cats \\&amp; dogs \\&copy; x")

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
                 [("1. *x* ", False), ("A_b", True)], [("Cats &amp; dogs. ", False), ("R&amp;D", True)]]
        self.assertEqual(export.references_markdown(parts),
                         "A, B\\. \\(2020\\)\\. T\\. *J*, *1*\\. x\n\n1\\. \\*x\\* *A\\_b*\n\n"
                         "Cats \\&amp; dogs\\. *R\\&amp;D*")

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

    def assert_body_refused(self, insert, label):
        """paper.md with insert appended to Satisfaction ¶2: markdown() refuses it, naming Satisfaction ¶2."""
        text = self.paper_text()
        para = "In one sample of 1,200 employees, 47% preferred hybrid work (Smith, 2020)."
        self.assertIn(para, text)
        self.write(text.replace(para, para + insert, 1))
        for for_docx in (False, True):
            with self.assertRaises(Problem) as cm:
                export.markdown(SLUG, for_docx)
            p = cm.exception
            self.assertIn("Satisfaction ¶2", p.what)
            self.assertIn("paper.md of my-paper", p.what)
            self.assertIn(label, p.what)
            self.assertTrue(p.why and p.fix)

    def test_fenced_div_in_body_refused(self):
        self.assert_body_refused('\n::: {custom-style="Bibliography"}', ":::")
        with self.assertRaises(Problem) as cm:
            export.markdown(SLUG, False)
        self.assertIn("bash scripts/stage.sh reapprove my-paper finalize", cm.exception.fix)
        self.write(self.paper_text().replace("\n::: {", "\n   :::: {", 1))
        with self.assertRaises(Problem):
            export.markdown(SLUG, True)

    def test_raw_attribute_in_body_refused(self):
        self.assert_body_refused(' `<w:p><w:r><w:br w:type="page"/></w:r></w:p>`{=openxml}', "{=")

    def test_spaced_raw_attribute_in_body_refused(self):
        self.assert_body_refused(' `<w:p/>`{ =openxml }', "{=")

    def test_html_div_in_body_refused(self):
        self.assert_body_refused('\n<div custom-style="Title">', "<div")
        self.write(self.paper_text().replace('<div custom-style="Title">', "x </DIV>", 1))
        with self.assertRaises(Problem) as cm:
            export.markdown(SLUG, True)
        self.assertIn("Satisfaction ¶2", cm.exception.what)

    def test_title_syntax_refused(self):
        text = self.paper_text()
        for title, label in (("::: Note", ":::"), ("Work `<w:p/>`{=openxml}", "{="), ("<div>Work", "<div")):
            with self.subTest(title):
                self.write(text.replace("# Remote work and wellbeing\n", "# %s\n" % title, 1))
                for for_docx in (False, True):
                    with self.assertRaises(Problem) as cm:
                        export.markdown(SLUG, for_docx)
                    self.assertIn("the title", cm.exception.what)
                    self.assertIn(label, cm.exception.what)

    def test_colons_in_prose_allowed(self):
        text = self.paper_text()
        self.write(text.replace("Future work should", "Note: a ratio of 3:1 and a::b; {x = 1} divide the work; "
                                "Future work should", 1).replace("# Remote work and wellbeing\n",
                                                                 "# Remote work: a::b {x = 1} divide\n", 1))
        md = export.markdown(SLUG, True)
        self.assertIn("ratio of 3:1 and a::b; {x = 1} divide the work;", md)
        self.assertIn("Remote work: a::b {x = 1} divide", md)

    def test_missing_or_undecodable_paper_is_a_problem(self):
        self.write(None, b"# T\n\n## Introduction\n\xff\xfe bad\n")
        with self.assertRaises(Problem) as cm:
            export.markdown(SLUG, True)
        self.assertIn("paper.md of my-paper is not UTF-8 text", cm.exception.what)
        os.remove(paper.path(SLUG))
        with self.assertRaises(Problem) as cm:
            export.markdown(SLUG, False)
        self.assertIn("run my-paper has no paper.md", cm.exception.what)

    def test_title_list_marker_escaped_in_docx(self):
        text = self.paper_text()
        cases = {"2020. Remote work": "2020\\. Remote work", "- x": "\\- x", "> x": "\\> x", "+ x": "\\+ x",
                 "* x": "\\* x", "(a) x": "\\(a\\) x", "i. x": "i\\. x", "#2 x": "#2 x",
                 "*Italic* title": "*Italic* title"}
        for title, want in cases.items():
            with self.subTest(title):
                self.write(text.replace("# Remote work and wellbeing\n", "# %s\n" % title, 1))
                md = export.markdown(SLUG, True)
                self.assertIn('::: {custom-style="Title"}\n%s\n:::' % want, md)
                self.assertIn('::: {custom-style="Paper Title"}\n%s\n:::' % want, md)
                self.assertTrue(export.markdown(SLUG, False).startswith("# %s\n" % title))

    def test_comment_inside_paragraph(self):
        text = self.paper_text()
        old = "Future work should follow newcomers over several years."
        self.write(text.replace(old, "Future work should <!-- a\nb --> follow newcomers over several years.", 1))
        for for_docx in (False, True):
            md = export.markdown(SLUG, for_docx)
            self.assertNotIn("-->", md)
            self.assertIn("\n\nFuture work should\n follow newcomers over several years.\n\n", md)
