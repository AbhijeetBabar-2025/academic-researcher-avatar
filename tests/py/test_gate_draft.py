import contextlib
import io
import json
import os
import tempfile
import unittest
from unittest import mock

from ara import apa, cli, gates, ledger, library, paper, paths, provenance, run, screening
from tests.fixtures.draft import (BUDGETS, SECTIONS, draft_text, make_draft, record_all, refs_paper, write_paper)
from tests.py.test_gate_plan import OUTLINE
from tests.py.test_gate_research import ABS_A, RECS, approve, write_brief, write_csv


class GateDraftTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.dict(os.environ, {"ARA_WORKSPACE": self.tmp.name, "ARA_TEST_MODE": "1"})
        p.start()
        self.addCleanup(p.stop)
        os.environ.pop("ARA_FIXTURES", None)
        self.d = make_draft()

    # helpers
    def path(self, name):
        return os.path.join(self.d, name)

    def read(self):
        with open(paper.path("my-paper"), encoding="utf-8") as f:
            return f.read()

    def write(self, text, record=True):
        write_paper("my-paper", text)
        if record:
            record_all()

    def edit(self, old, new, record=True):
        text = self.read()
        self.assertIn(old, text)
        self.write(text.replace(old, new, 1), record)

    def gate(self):
        return gates.run_gate("draft", "my-paper")

    def whats(self):
        return [p.what for p in self.gate()]

    def one(self):
        """The gate's only Problem, as 'what why fix'."""
        problems = self.gate()
        self.assertEqual(len(problems), 1, [p.what for p in problems])
        p = problems[0]
        return "%s %s %s" % (p.what, p.why, p.fix)

    def cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def outline(self, text):
        with open(self.path("outline.md"), "w", encoding="utf-8") as f:
            f.write(text)

    def run_json(self, **changes):
        with open(self.path("run.json"), encoding="utf-8") as f:
            m = json.load(f)
        m.update(changes)
        with open(self.path("run.json"), "w", encoding="utf-8") as f:
            json.dump(m, f, indent=2)
        for name in ("research-plan", "research", "plan"):
            approve(self.d, name)

    # the complete fixture
    def test_complete_draft_passes(self):
        self.assertEqual(self.whats(), [])
        code, out, err = self.cli("gate", "draft", "my-paper")
        self.assertEqual(code, 0, err)
        self.assertIn("gate draft passed for my-paper", out)
        self.assertEqual(err, "")

    def test_fixture_matches_the_outline_budgets(self):
        p = paper.read("my-paper")
        self.assertEqual({s.name: s.words for s in p.sections if s.name in BUDGETS}, BUDGETS)
        self.assertEqual(p.words, 3000)

    # rule 1: file
    def test_rule1_missing_paper(self):
        os.remove(paper.path("my-paper"))
        t = self.one()
        self.assertIn("no paper.md", t)
        self.assertIn("python3 -m ara template paper my-paper", t)

    def test_rule1_not_utf8(self):
        with open(paper.path("my-paper"), "ab") as f:
            f.write(b"\xff\xfe bad\n")
        self.assertIn("not UTF-8", self.one())
        code, _, err = self.cli("gate", "draft", "my-paper")
        self.assertEqual(code, 1)
        self.assertNotIn("Traceback", err)

    def test_rule1_code_fence(self):
        self.edit("## Conclusion\n", "## Conclusion\n```\ncode\n```\n\n")
        self.assertIn("code fence", " ".join(self.whats()))

    def test_rule1_unclosed_comment(self):
        self.edit("## AI Use Disclosure", "<!-- never closed\n\n## AI Use Disclosure", record=False)
        self.assertIn("never closed", " ".join(self.whats()))

    # rule 2: one title
    def test_rule2_no_title(self):
        self.edit("# Remote work and wellbeing\n", "")
        self.assertIn("title", self.one())

    def test_rule2_two_titles(self):
        self.edit("# Remote work and wellbeing\n", "# Remote work and wellbeing\n# Another title\n")
        self.assertIn("2 '# ' titles", self.one())

    def test_rule2_stray_title_mid_body_is_one_problem(self):
        self.edit("## Isolation\n", "## Isolation\n# A stray title\n\n")
        t = self.one()
        self.assertIn("2 '# ' titles", t)

    # rule 3: sections
    def test_rule3_missing_section_names_the_order(self):
        text = self.read()
        start, end = text.index("## Isolation"), text.index("## Conclusion")
        self.write(text[:start] + text[end:], record=False)  # the other sections are unchanged, so still recorded
        mine = [w for w in self.whats() if "Isolation" in w and "missing" in w]
        self.assertEqual(len(mine), 1, self.whats())
        p = [x for x in self.gate() if x.what == mine[0]][0]
        self.assertIn("Introduction, Satisfaction, Isolation, Conclusion, AI Use Disclosure, References",
                      p.why + p.fix)

    def test_rule3_extra_section(self):
        self.edit("## Conclusion", "## Methods\nWe searched OpenAlex. [MATERIAL GAP: none needed]\n\n## Conclusion")
        t = self.one()
        self.assertIn("Methods", t)
        self.assertIn("not an outline section", t)

    def test_rule3_wrong_order(self):
        text = self.read()
        sat, iso, con = text.index("## Satisfaction"), text.index("## Isolation"), text.index("## Conclusion")
        self.write(text[:sat] + text[iso:con] + text[sat:iso] + text[con:])
        self.assertIn("order", self.one())

    def test_rule3_references_must_be_last(self):
        text = self.read()
        dis, ref = text.index("## AI Use Disclosure"), text.index("## References")
        self.write(text[:dis] + text[ref:] + "\n" + text[dis:ref])
        self.assertIn("order", self.one())

    def test_rule3_section_twice(self):
        self.edit("## Isolation\n", "## Satisfaction\nAgain (Smith, 2020). <!-- q:Q1 -->\n\n## Isolation\n",
                  record=False)
        whats = self.whats()
        self.assertIn("paper.md has '## Satisfaction' more than once", whats)

    def test_cited_dois_is_empty_when_no_paper_is_included(self):
        self.assertTrue(paper.cited_dois("my-paper"))
        with mock.patch("ara.screening.included_dois", return_value=[]):
            self.assertEqual(paper.cited_dois("my-paper"), [])

    def test_rule3_names_ignore_case_and_whitespace(self):
        self.edit("## Satisfaction\n", "##   satisfaction  \n")
        self.assertEqual(self.whats(), [])

    # rule 4: quote links resolve
    def test_rule4_unknown_quote_id(self):
        self.edit("more satisfied (Smith, 2020). <!-- q:Q1 -->", "more satisfied (Smith, 2020). <!-- q:Q1 --> <!-- q:Q99 -->")
        t = self.one()
        self.assertIn("Q99", t)
        self.assertIn("quotes.csv", t)

    def test_rule4_quote_from_excluded_paper(self):
        write_csv(self.path("quotes.csv"), ["id", "doi", "page", "quote", "used_for"], [
            {"id": "Q1", "doi": "10.1234/aaa", "page": "", "quote": ABS_A, "used_for": "findings"},
            {"id": "Q2", "doi": "10.1234/bbb", "page": "",
             "quote": "Isolation at home was linked to lower wellbeing among new employees in the sample",
             "used_for": "findings"},
            {"id": "Q3", "doi": "10.1234/ccc", "page": "", "quote": "an off topic quote", "used_for": "x"}])
        self.edit("more satisfied (Smith, 2020). <!-- q:Q1 -->", "more satisfied (Smith, 2020). <!-- q:Q1 --> <!-- q:Q3 -->")
        mine = [w for w in self.whats() if w.startswith("paper.md")]
        self.assertEqual(len(mine), 1, self.whats())
        self.assertIn("Q3", mine[0])
        self.assertIn("not included", mine[0])

    # rule 5: links match the citations
    def test_rule5_link_whose_paper_is_not_cited_in_its_paragraph(self):
        self.edit("more satisfied (Smith, 2020). <!-- q:Q1 -->", "more satisfied (Smith, 2020). <!-- q:Q1 --> <!-- q:Q2 -->")
        t = self.one()
        self.assertIn("Satisfaction", t)
        self.assertIn("Q2", t)
        self.assertIn("10.1234/bbb", t)

    def test_rule5_cited_paragraph_without_a_link(self):
        self.edit("more satisfied (Smith, 2020). <!-- q:Q1 -->", "more satisfied (Smith, 2020).")
        t = self.one()
        self.assertIn("Satisfaction", t)
        self.assertIn("no quote link", t)

    def test_rule5_link_on_its_own_line_counts(self):
        self.edit("more satisfied (Smith, 2020). <!-- q:Q1 -->\n", "more satisfied (Smith, 2020).\n<!-- q:Q1 -->\n")
        self.assertEqual(self.whats(), [])

    # rule 6: evidence per paragraph in the middle sections
    UNCITED = "Many people now work from home on some days of the week."

    def test_rule6_middle_paragraph_without_citation_or_gap_fails(self):
        self.edit("## Isolation\n", "## Isolation\n%s\n\n" % self.UNCITED)
        t = self.one()
        self.assertIn("Isolation", t)
        self.assertIn("MATERIAL GAP", t)

    def test_rule6_same_paragraph_in_introduction_and_conclusion_passes(self):
        self.edit("## Introduction\n", "## Introduction\n%s\n\n" % self.UNCITED)
        self.edit("## Conclusion\n", "## Conclusion\n%s\n\n" % self.UNCITED)
        self.assertEqual(self.whats(), [])

    def test_rule6_a_gap_tag_from_the_outline_is_enough(self):
        self.edit("Long-term effects are unknown. [MATERIAL GAP:", "%s [MATERIAL GAP:" % self.UNCITED)
        self.assertEqual(self.whats(), [])

    # rule 7: gaps kept
    def test_rule7_outline_with_two_gaps_against_one_fails(self):
        self.outline(OUTLINE.replace(
            "- Long-term effects are unknown",
            "- Managers were not studied [MATERIAL GAP: no data on managers]\n- Long-term effects are unknown"))
        approve(self.d, "plan")
        t = self.one()
        self.assertIn("Isolation", t)
        self.assertIn("1", t)
        self.assertIn("2", t)

    def test_rule7_gap_cannot_be_filled(self):
        self.edit("Long-term effects are unknown. [MATERIAL GAP: no longitudinal studies of remote newcomers]",
                  "Long-term effects are small (Jones, 2021). <!-- q:Q2 -->")
        self.assertIn("Isolation", self.one())

    def test_rule7_gap_tag_not_in_the_outline_section_fails(self):
        self.edit("## Satisfaction\n", "## Satisfaction\nRemote work cuts burnout by 40 percent. "
                  "[MATERIAL GAP: invented]\n\n")
        t = self.one()
        self.assertIn("Satisfaction", t)
        self.assertIn("invented", t)
        self.assertIn("plan approval", t)

    def test_rule7_gap_tag_from_another_section_fails(self):
        self.edit("## Satisfaction\n", "## Satisfaction\nSome say more. "
                  "[MATERIAL GAP: no longitudinal studies of remote newcomers]\n\n")
        self.assertIn("Satisfaction", self.one())

    def test_rule7_gap_match_ignores_case_and_whitespace(self):
        self.edit("[MATERIAL GAP: no longitudinal studies of remote newcomers]",
                  "[MATERIAL GAP:  No longitudinal\nstudies of REMOTE newcomers ]")
        self.assertEqual(self.whats(), [])

    def test_rule7_a_real_gap_copied_onto_a_new_paragraph_fails(self):
        self.edit("## Isolation\n", "## Isolation\n%s [MATERIAL GAP: no longitudinal studies of remote newcomers]\n\n"
                  % self.UNCITED)
        t = self.one()
        self.assertIn("Isolation", t)
        self.assertIn("no longitudinal studies of remote newcomers", t)

    def test_rule7_bad_gap_tags(self):
        for bad in ("[MATERIAL GAP: ]", "[material gap: no longitudinal studies of remote newcomers]"):
            self.write(draft_text(refs=refs_paper()).replace(
                "[MATERIAL GAP: no longitudinal studies of remote newcomers]", bad))
            mine = [w for w in self.whats() if "gap" in w.lower()]
            self.assertTrue(mine, bad)
            self.assertTrue(any(bad in w or "without text" in w for w in mine), (bad, mine))

    # rule 8: words
    def test_rule8_words_at_plus_10_percent_pass_and_plus_11_fail(self):
        self.write(draft_text({"Satisfaction": 1300}, refs=refs_paper()))
        self.assertEqual(self.whats(), [])
        self.write(draft_text({"Satisfaction": 1330}, refs=refs_paper()))
        t = self.one()
        self.assertIn("3330", t)
        self.assertIn("3000", t)

    def test_rule8_words_below_minus_10_percent_fail(self):
        self.write(draft_text({"Satisfaction": 600, "Isolation": 600}, refs=refs_paper()))
        self.assertIn("2200", self.one())

    def test_section_word_warning_is_printed_and_does_not_fail(self):
        self.write(draft_text({"Satisfaction": 1260, "Isolation": 740}, refs=refs_paper()))
        self.assertEqual(self.whats(), [])
        warnings = gates.draft_warnings("my-paper")
        self.assertEqual(len(warnings), 2, warnings)
        self.assertTrue(all(w.startswith("WARNING") for w in warnings))
        self.assertIn("Satisfaction", warnings[0])
        self.assertIn("Isolation", warnings[1])
        code, out, err = self.cli("gate", "draft", "my-paper")
        self.assertEqual(code, 0, err)
        self.assertIn("gate draft passed", out)
        self.assertIn("WARNING", err)
        self.assertIn("Satisfaction", err)

    def test_section_word_warning_not_at_25_percent(self):
        self.write(draft_text({"Satisfaction": 1250, "Isolation": 750}, refs=refs_paper()))
        self.assertEqual(gates.draft_warnings("my-paper"), [])

    # rule 9: references
    def test_rule9_references_differ_from_refs_paper(self):
        refs = refs_paper()
        self.write(draft_text(refs=refs.splitlines()[0]))
        t = [w for w in self.whats() if "References" in w]
        self.assertTrue(t, self.whats())
        p = [x for x in self.gate() if x.what == t[0]][0]
        self.assertIn("python3 -m ara refs my-paper --paper", p.fix)

    def test_rule9_whitespace_is_normalised(self):
        refs = refs_paper()
        self.write(draft_text(refs="\n".join("  " + ln.replace(" ", "  ") + "  " for ln in refs.splitlines())))
        self.assertEqual(self.whats(), [])

    # real run 3: the skeleton's '<!-- run: ... -->' line stayed above the pasted references and read as a reference
    def test_rule9_comment_in_references_is_ignored(self):
        self.write(draft_text(refs="<!-- run: python3 -m ara refs my-paper --paper -->\n" + refs_paper()))
        self.assertEqual(self.whats(), [])

    def test_rule9_citecheck_problems_fail(self):
        self.edit("more satisfied (Smith, 2020).", "more satisfied (Smith, 2020; Brown, 2019).")
        t = self.one()
        self.assertIn("Brown", t)

    def test_rule9_included_paper_missing_from_library_is_a_problem_not_a_crash(self):
        library.save([RECS[1]])
        whats = self.whats()
        self.assertTrue(any("10.1234/aaa is not in the verified library" in w for w in whats), whats)

    # rule 10: disclosure
    def test_rule10_statement_with_one_word_changed_fails(self):
        self.edit("drafted with AI assistance", "drafted with AI help", record=False)
        t = self.one()
        self.assertIn("AI Use Disclosure", t)

    def test_rule10_statement_whitespace_is_normalised(self):
        self.edit("drafted with AI assistance", "drafted  with\nAI   assistance", record=False)
        self.assertEqual(self.whats(), [])

    def test_rule10_blank_statement_with_drafting_on_fails(self):
        self.edit(run.DEFAULT_STATEMENT, "", record=False)
        self.run_json(disclosure={"ai_drafting": True, "statement": ""})
        whats = self.whats()
        self.assertTrue(any("disclosure.statement" in w for w in whats), whats)
        # the rule itself, for a manifest that reached the gate without run.validate
        manifest = {"drafting": True, "disclosure": {"ai_drafting": True, "statement": "  "}}
        doc = paper.read("my-paper")
        p = [x for x in gates._draft_provenance("my-paper", doc, None, manifest) if "blank" in x.what]
        self.assertEqual(len(p), 1)
        self.assertIn("disclosure.statement", p[0].fix)
        self.assertIn("approv", p[0].fix)

    def test_rule10_disclosure_must_equal_the_statement(self):
        self.edit(run.DEFAULT_STATEMENT, run.DEFAULT_STATEMENT + " The user wrote every section themselves.",
                  record=False)
        t = self.one()
        self.assertIn("AI Use Disclosure", t)
        self.edit(" The user wrote every section themselves.", "\n\n### Note\nNo AI was used.", record=False)
        self.assertIn("AI Use Disclosure", self.one())

    def test_rule1_text_before_the_first_section_fails(self):
        self.edit("# Remote work and wellbeing\n", "# Remote work and wellbeing\n\nRemote work cuts burnout by 47 "
                  "percent.\n")
        self.assertIn("before the first section", self.one())

    def test_rule10_drafting_false_with_an_ai_line_fails(self):
        self.run_json(drafting=False, disclosure={"ai_drafting": False, "statement": ""})
        t = self.one()
        self.assertIn("author ai", t)
        self.assertIn("drafting", t)

    def test_rule10_drafting_false_with_user_lines_only_passes(self):
        os.remove(provenance.path("my-paper"))
        record_all(author="user")
        self.run_json(drafting=False, disclosure={"ai_drafting": False, "statement": ""})
        self.assertEqual(self.whats(), [])

    # rule 11: provenance
    def test_rule11_section_edited_after_record_fails_and_names_it(self):
        self.write(draft_text({"Satisfaction": 1001}, refs=refs_paper()), record=False)
        p = self.gate()
        self.assertEqual(len(p), 1, [x.what for x in p])
        self.assertIn("Satisfaction", p[0].what)
        self.assertIn('python3 -m ara draft record my-paper "Satisfaction"', p[0].fix)
        self.assertIn("--author user", p[0].fix)
        self.assertNotIn("--author ai", p[0].fix)

    def test_rule11_after_record_author_user_passes(self):
        self.write(draft_text({"Satisfaction": 1001}, refs=refs_paper()), record=False)
        self.assertEqual(len(self.gate()), 1)
        with mock.patch("ara.provenance._terminal_answer", return_value="y"):
            provenance.record("my-paper", "Satisfaction", author="user")
        self.assertEqual(self.whats(), [])

    def test_rule11_section_the_user_wrote_names_the_user_and_asks_them_first(self):
        with mock.patch("ara.provenance._terminal_answer", return_value="y"):
            provenance.record("my-paper", "Satisfaction", author="user")
        self.write(draft_text({"Satisfaction": 1001}, refs=refs_paper()), record=False)
        p = self.gate()
        self.assertEqual(len(p), 1, [x.what for x in p])
        self.assertIn("user", p[0].what)
        self.assertTrue(p[0].fix.startswith("stop and ask the user"), p[0].fix)

    def test_rule11_missing_provenance(self):
        os.remove(provenance.path("my-paper"))
        whats = self.whats()
        self.assertIn("provenance.jsonl is missing in run my-paper", whats)

    def test_rule11_invalid_line(self):
        with open(provenance.path("my-paper"), "a", encoding="utf-8") as f:
            f.write("not json\n")
        self.assertIn("provenance.jsonl line 5", self.one())

    def test_rule11_not_utf8_provenance_is_a_problem(self):
        with open(provenance.path("my-paper"), "ab") as f:
            f.write(b"\xff\xfe\n")
        self.assertIn("provenance.jsonl", self.one())
        code, _, err = self.cli("gate", "draft", "my-paper")
        self.assertEqual(code, 1)
        self.assertNotIn("Traceback", err)

    def test_rule11_drafting_false_fix_only_offers_the_user(self):
        os.remove(provenance.path("my-paper"))
        record_all(author="user")
        self.run_json(drafting=False, disclosure={"ai_drafting": False, "statement": ""})
        self.write(draft_text({"Satisfaction": 1001}, refs=refs_paper()), record=False)
        p = self.gate()
        self.assertEqual(len(p), 1, [x.what for x in p])
        self.assertIn("--author user", p[0].fix)
        self.assertNotIn("when the AI drafted", p[0].fix)

    # rule 13: upstream
    def test_rule13_stale_plan_approval_fails(self):
        self.outline(OUTLINE + "\n<!-- a note -->\n")
        t = self.one()
        self.assertIn("outline.md changed after the plan stage was approved", t)
        self.assertIn("reapprove my-paper plan", t)

    def test_rule13_missing_plan_approval_fails(self):
        os.remove(self.path("approvals/plan.json"))
        self.assertIn("no human approval", self.one())

    def test_rule13_plan_approval_not_in_ledger_fails(self):
        os.remove(ledger.entry_path("my-paper", "plan"))
        self.assertIn("the plan approval of my-paper is not in the approval ledger", self.one())

    def test_rule13_plan_gate_problems_are_prefixed(self):
        os.remove(self.path("approvals/research.json"))
        whats = self.whats()
        self.assertTrue(whats)
        self.assertTrue(all(w.startswith("plan gate: ") for w in whats), whats)

    # same first author, same year
    def test_twins_are_cited_as_2020a_and_2020b_and_the_gate_passes(self):
        twin = dict(RECS[0], doi="10.1234/ddd", title="Another Smith study of work")
        abs_d = "Workers in the second Smith study reported fewer commuting hours each week"
        library.save(RECS + [twin])
        with open(os.path.join(paths.abstracts_dir(), "10-1234-ddd.txt"), "w", encoding="utf-8") as f:
            f.write(abs_d + "\n")
        rows = screening.load("my-paper")
        rows.append(dict(rows[0], doi="10.1234/ddd", title=twin["title"], decision="include"))
        screening.save("my-paper", rows)
        screening.prisma("my-paper")
        with open(self.path("matrix.csv"), "a", encoding="utf-8") as f:
            f.write("10.1234/ddd,x,x,x,x,x,x,abstract,unknown\n")
        with open(self.path("quotes.csv"), "a", encoding="utf-8") as f:
            f.write("Q3,10.1234/ddd,,%s,findings\n" % abs_d)
        recs = library.lookup(library.load(), screening.included_dois("my-paper"))
        sfx = apa.suffixes(recs)
        self.assertEqual((sfx["10.1234/ddd"], sfx["10.1234/aaa"]), ("a", "b"))
        write_brief(self.d, findings="Flexible schedules raised satisfaction (Smith, 2020b) [Q1].\n\n"
                                     "Commuting fell (Smith, 2020a) [Q3].\n\nIsolation lowered wellbeing (Jones, 2021) [Q2].",
                    method="Searched OpenAlex; 4 records were screened and 3 included.",
                    refs="\n".join(apa.reference(r, sfx.get(r["doi"], "")) for r in sorted(recs, key=apa.sort_key)))
        self.outline(OUTLINE.replace("- Workers who chose their schedules were more satisfied [Q1]",
                                     "- Workers who chose their schedules were more satisfied [Q1]\n"
                                     "- Commuting time fell [Q3]"))
        approve(self.d, "research")
        approve(self.d, "plan")
        sections = [(n, [p.replace("Smith, 2020)", "Smith, 2020b)") for p in ps]) for n, ps in SECTIONS]
        sections[1] = ("Satisfaction", sections[1][1] + ["Commuting time fell for the same workers (Smith, 2020a). "
                                                          "<!-- q:Q3 -->"])
        self.write(draft_text(sections=sections), record=False)
        self.write(draft_text(sections=sections, refs=refs_paper()))
        self.assertEqual(self.whats(), [])
        refs = refs_paper().splitlines()
        self.assertEqual(len(refs), 3)
        self.assertIn("(2020a)", refs[1])
        self.assertIn("(2020b)", refs[2])

    def test_twins_cited_without_the_suffix_fail(self):
        self.test_twins_are_cited_as_2020a_and_2020b_and_the_gate_passes()
        self.edit("more satisfied (Smith, 2020b)", "more satisfied (Smith, 2020)")
        self.assertTrue(any("ambiguous" in w for w in self.whats()), self.whats())


class CarriedFixesTest(unittest.TestCase):
    """Task 1 review minors: non-UTF-8 inputs are Problems, never tracebacks."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.dict(os.environ, {"ARA_WORKSPACE": self.tmp.name, "ARA_TEST_MODE": "1"})
        p.start()
        self.addCleanup(p.stop)
        os.environ.pop("ARA_FIXTURES", None)
        self.d = make_draft()

    def cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_provenance_load_not_utf8_is_a_problem(self):
        with open(provenance.path("my-paper"), "wb") as f:
            f.write(b"\xff\xfe\n")
        lines, problems = provenance.load("my-paper")
        self.assertEqual(lines, [])
        self.assertEqual(len(problems), 1)
        self.assertIn("UTF-8", problems[0].what)

    def test_record_all_with_non_utf8_outline_is_a_problem(self):
        with open(os.path.join(self.d, "outline.md"), "ab") as f:
            f.write(b"\xff\xfe bad\n")
        code, _, err = self.cli("draft", "record", "my-paper", "--all")
        self.assertEqual(code, 1)
        self.assertNotIn("Traceback", err)
        self.assertIn("UTF-8", err)

    def test_template_paper_with_non_utf8_outline_is_a_problem(self):
        os.remove(paper.path("my-paper"))
        with open(os.path.join(self.d, "outline.md"), "ab") as f:
            f.write(b"\xff\xfe bad\n")
        code, _, err = self.cli("template", "paper", "my-paper")
        self.assertEqual(code, 1)
        self.assertIn("UTF-8", err)


if __name__ == "__main__":
    unittest.main()
