import contextlib
import hashlib
import io
import os
import tempfile
import unittest
from unittest import mock

from ara import cli, outline, paper, paths, run
from tests.py.test_gate_plan import OUTLINE
from tests.py.test_gate_research import RECS, approve, make_run

PAPER = """# Remote work and wellbeing

## Introduction
<!-- Purpose: hint, not counted -->
Remote work spread quickly (Smith, 2020). <!-- q:Q1 -->
Fine words here.

## Satisfaction
Workers who chose schedules were happier (Smith, 2020). <!-- q: Q1 -->

### A subheading
More text follows.

## Isolation
Isolation lowered wellbeing (Jones, 2021). <!--q:Q2-->
[MATERIAL GAP: no longitudinal studies of remote newcomers]

## Conclusion
Gains depend on who chooses.

## AI Use Disclosure
Drafted with AI assistance under direction.

## References
Smith, A. (2020). Remote work and satisfaction.
"""


class ParseTest(unittest.TestCase):
    def test_sections_title_and_order(self):
        p = paper.parse(PAPER)
        self.assertEqual(p.titles, ["Remote work and wellbeing"])
        self.assertEqual([s.name for s in p.sections], ["Introduction", "Satisfaction", "Isolation", "Conclusion",
                                                        "AI Use Disclosure", "References"])
        self.assertEqual(p.problems, [])

    def test_text_before_the_first_section_is_a_problem(self):
        p = paper.parse(PAPER.replace("# Remote work and wellbeing\n",
                                      "# Remote work and wellbeing\n<!-- a note -->\n\nRemote work cuts burnout by 47 "
                                      "percent.\n", 1))
        self.assertEqual(len(p.problems), 1, [x.what for x in p.problems])
        self.assertIn("line 4", p.problems[0].what)
        self.assertIn("before the first section", p.problems[0].what)
        # a comment, a blank line and the title are fine there
        p = paper.parse("<!-- draft -->\n\n" + PAPER)
        self.assertEqual(p.problems, [])

    def test_hash_line_without_a_space_is_a_problem_naming_the_line(self):
        for bad in ("#Remote work cuts burnout by 40 percent.", "##Remote work", "###Remote work", "  #Remote work"):
            p = paper.parse(PAPER.replace("More text follows.", bad))
            self.assertEqual(len(p.problems), 1, bad)
            self.assertIn("line 12", p.problems[0].what, bad)
            self.assertIn(bad.strip(), p.problems[0].what, bad)
        p = paper.parse(PAPER.replace("More text follows.", "#### Fine subheading\nText."))
        self.assertEqual(p.problems, [])

    def test_quote_link_variants(self):
        p = paper.parse(PAPER)
        self.assertEqual(p.sections[0].paragraphs[0].links, ["Q1"])
        self.assertEqual(p.sections[1].paragraphs[0].links, ["Q1"])
        self.assertEqual(p.sections[2].paragraphs[0].links, ["Q2"])
        self.assertEqual(p.sections[2].links, ["Q2"])

    def test_malformed_links_are_problems_with_the_exact_fix(self):
        for bad in ("<!-- q:Q1,Q2 -->", "<!-- q:3 -->", "<!-- q: -->"):
            p = paper.parse(PAPER.replace("<!--q:Q2-->", bad))
            self.assertEqual(len(p.sections[2].bad_links), 1, bad)
            self.assertEqual(len(p.problems), 1, bad)
            self.assertIn("<!-- q:Q1 --> <!-- q:Q2 -->", p.problems[0].fix)
            self.assertEqual(p.sections[2].links, [], bad)

    def test_other_comments_are_ignored(self):
        p = paper.parse(PAPER.replace("Fine words here.", "Fine <!-- note --> words here."))
        self.assertEqual(p.problems, [])
        self.assertEqual(p.sections[0].paragraphs[0].links, ["Q1"])

    def test_comment_only_line_links_to_the_open_paragraph(self):
        p = paper.parse("# T\n\n## A\nSome text (Smith, 2020).\n<!-- q:Q4 -->\n\nNext paragraph.\n")
        self.assertEqual([x.links for x in p.sections[0].paragraphs], [["Q4"], []])

    def test_heading_inside_a_comment_is_not_a_section(self):
        p = paper.parse("# T\n\n## A\n<!--\n## Hidden\n-->\nText.\n")
        self.assertEqual([s.name for s in p.sections], ["A"])

    def test_gap_tags(self):
        p = paper.parse(PAPER)
        s = p.sections[2]
        self.assertEqual(s.gaps, ["no longitudinal studies of remote newcomers"])
        self.assertEqual(s.bad_gaps, [])
        self.assertEqual(s.paragraphs[0].gaps, s.gaps)
        bad = paper.parse("# T\n\n## A\nx [MATERIAL GAP: ] y [material gap: z]\n")
        self.assertEqual(len(bad.sections[0].bad_gaps), 2)
        self.assertEqual(bad.sections[0].gaps, [])

    def test_fence_and_unclosed_comment_are_problems(self):
        p = paper.parse("# T\n\n## A\n```\ncode\n```\n")
        self.assertEqual(len(p.problems), 1)
        self.assertIn("fence", p.problems[0].what)
        p = paper.parse("# T\n\n## A\ntext <!-- never closed\nmore\n")
        self.assertTrue(p.unclosed_comment)
        self.assertEqual(len(p.problems), 1)
        self.assertIn("<!--", p.problems[0].what)

    def test_crlf_and_bom_give_the_same_hashes(self):
        base = [(s.name, s.sha256) for s in paper.parse(PAPER).sections]
        crlf = PAPER.replace("\n", "\r\n")
        bom = "﻿" + PAPER
        self.assertEqual([(s.name, s.sha256) for s in paper.parse(crlf).sections], base)
        self.assertEqual([(s.name, s.sha256) for s in paper.parse(bom).sections], base)
        self.assertEqual(paper.parse(bom).titles, ["Remote work and wellbeing"])

    def test_section_hash_rules(self):
        a = "line one  \nline two\t\n"
        b = "\n\nline one\nline two\n\n\n"
        self.assertEqual(paper.section_hash(a), paper.section_hash(b))
        self.assertEqual(paper.section_hash(a), hashlib.sha256(b"line one\nline two").hexdigest())
        self.assertNotEqual(paper.section_hash(a), paper.section_hash(a + "<!-- c -->\n"))  # comments are kept
        s = paper.parse("# T\n\n## A\n\nBody  \n\n## B\nx\n").sections[0]
        self.assertEqual(s.sha256, hashlib.sha256(b"Body").hexdigest())

    def test_stray_title_mid_body_stays_in_its_section(self):
        p = paper.parse("# T\n\n## A\nFirst para.\n# Stray\nSecond para.\n\n## B\nx\n")
        self.assertEqual(p.titles, ["T", "Stray"])
        a = p.sections[0]
        self.assertEqual([s.name for s in p.sections], ["A", "B"])
        self.assertEqual([x.text for x in a.paragraphs], ["First para.", "Second para."])
        self.assertEqual(a.sha256, hashlib.sha256(b"First para.\n# Stray\nSecond para.").hexdigest())
        self.assertEqual(a.words, 4)

    def test_words_ignore_comments_gaps_disclosure_and_references(self):
        text = ("# Title words\n\n## A\n<!-- ten hidden words here -->\nOne two don't well-known [MATERIAL GAP: skip me please]\n"
                "\n## AI Use Disclosure\nignored ignored ignored\n\n## References\nSmith 2020 ignored\n")
        p = paper.parse(text)
        self.assertEqual(p.sections[0].words, 4)
        self.assertEqual(p.sections[1].words, 0)
        self.assertEqual(p.words, 4)


class SkeletonTest(unittest.TestCase):
    def test_skeleton_lists_outline_sections_and_passes_rule_3(self):
        o = outline.parse(OUTLINE)
        text = paper.skeleton(o, "A statement.", "my-paper")
        p = paper.parse(text)
        self.assertEqual([s.name for s in p.sections],
                         [s.name for s in o.sections] + ["AI Use Disclosure", "References"])
        self.assertEqual(p.titles, [o.titles[0]])
        self.assertEqual(p.problems, [])
        self.assertIn("Purpose: Show the cost of isolation for new employees.", text)
        self.assertIn("[MATERIAL GAP: no longitudinal studies of remote newcomers]", text)
        self.assertIn("python3 -m ara refs my-paper --paper", text)
        self.assertEqual(p.sections[-2].paragraphs[0].text, "A statement.")
        self.assertEqual(p.words, 0)
        self.assertEqual(p.sections[2].gaps, [])  # the skeleton keeps claims inside comments

    def test_empty_statement_leaves_the_disclosure_empty(self):
        p = paper.parse(paper.skeleton(outline.parse(OUTLINE), "", "my-paper"))
        self.assertEqual(p.sections[-2].paragraphs, [])


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.dict(os.environ, {"ARA_WORKSPACE": self.tmp.name, "ARA_TEST_MODE": "1"})
        p.start()
        self.addCleanup(p.stop)
        os.environ.pop("ARA_FIXTURES", None)
        self.d = make_run()
        approve(self.d, "research")

    def write(self, name, text):
        with open(os.path.join(self.d, name), "w", encoding="utf-8", newline="") as f:
            f.write(text)

    def cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(argv))
        return code, out.getvalue(), err.getvalue()


class TemplatePaperTest(Base):
    def test_template_paper_writes_skeleton_and_never_overwrites(self):
        self.write("outline.md", OUTLINE)
        code, out, err = self.cli("template", "paper", "my-paper")
        self.assertEqual((code, err), (0, ""))
        with open(os.path.join(self.d, "paper.md"), encoding="utf-8") as f:
            text = f.read()
        names = [s.name for s in paper.parse(text).sections]
        self.assertEqual(names, ["Introduction", "Satisfaction", "Isolation", "Conclusion", "AI Use Disclosure",
                                 "References"])
        self.assertIn(run.DEFAULT_STATEMENT, text)
        code, _, err = self.cli("template", "paper", "my-paper")
        self.assertEqual(code, 1)
        self.assertIn("already exists", err)

    def test_template_paper_needs_an_outline(self):
        code, _, err = self.cli("template", "paper", "my-paper")
        self.assertEqual(code, 1)
        self.assertIn("outline.md", err)
        self.assertFalse(os.path.exists(os.path.join(self.d, "paper.md")))

    def test_old_templates_still_work(self):
        code, _, _ = self.cli("template", "outline", "my-paper")
        self.assertEqual(code, 0)


class RefsPaperTest(Base):
    def test_refs_paper_lists_only_cited_papers_with_suffixes_over_all_included(self):
        from ara import library, screening
        twin = dict(RECS[0], doi="10.1234/ddd", title="Another Smith study of work")
        library.save(RECS + [twin])
        rows = screening.load("my-paper")
        rows.append(dict(rows[0], doi="10.1234/ddd", title=twin["title"], decision="include"))
        screening.save("my-paper", rows)
        self.write("paper.md", "# T\n\n## Introduction\nA claim (Jones, 2021).\n\n## References\n")
        code, out, err = self.cli("refs", "my-paper", "--paper")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(len(out.strip().splitlines()), 1)
        self.assertIn("Jones", out)
        # Smith 2020 now has a twin, so only the suffixed form counts as a citation of it
        self.write("paper.md", "# T\n\n## Introduction\nA claim (Smith, 2020b) and (Jones, 2021).\n\n"
                   "## References\n")
        code, out, err = self.cli("refs", "my-paper", "--paper")
        lines = out.strip().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertIn("Jones", lines[0])
        self.assertIn("(2020b)", lines[1])
        self.assertEqual(paper.cited_dois("my-paper"), ["10.1234/bbb", "10.1234/aaa"])
        self.write("paper.md", "# T\n\n## Introduction\nA claim (Smith, 2020).\n\n## References\n")
        self.assertEqual(paper.cited_dois("my-paper"), [])  # ambiguous without the suffix: not a match

    def test_refs_paper_needs_paper_md(self):
        code, _, err = self.cli("refs", "my-paper", "--paper")
        self.assertEqual(code, 1)
        self.assertIn("paper.md", err)

    def test_refs_without_flag_is_unchanged(self):
        code, out, _ = self.cli("refs", "my-paper")
        self.assertEqual(code, 0)
        self.assertEqual(len(out.strip().splitlines()), 2)


if __name__ == "__main__":
    unittest.main()
