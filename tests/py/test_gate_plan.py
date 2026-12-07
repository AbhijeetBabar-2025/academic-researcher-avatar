import contextlib
import io
import json
import os
import tempfile
import unittest
from unittest import mock

from ara import cli, gates, library, run
from tests.py.test_gate_research import approve, make_run, write_csv

OUTLINE = """# Remote work and wellbeing

## Introduction
Purpose: Frame the question of remote work and wellbeing.
Words: 500
- Remote work changed how people schedule their days [Q1]

## Satisfaction
Purpose: Show what flexible schedules do to satisfaction.
Words: 1000
- Workers who chose their schedules were more satisfied [Q1]

## Isolation
Purpose: Show the cost of isolation for new employees.
Words: 1000
- Isolation at home lowered wellbeing [Q2]
- Long-term effects are unknown [MATERIAL GAP: no longitudinal studies of remote newcomers]

## Conclusion
Purpose: Weigh satisfaction against isolation.
Words: 500
- The gains depend on who chooses the schedule [Q1] [Q2]
"""


class GatePlanTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.dict(os.environ, {"ARA_WORKSPACE": self.tmp.name})
        p.start()
        self.addCleanup(p.stop)
        os.environ.pop("ARA_FIXTURES", None)
        self.d = make_run()
        approve(self.d, "research")
        self.outline(OUTLINE)

    def outline(self, text):
        with open(os.path.join(self.d, "outline.md"), "w", encoding="utf-8") as f:
            f.write(text)

    def edit(self, old, new):
        self.assertIn(old, OUTLINE)
        self.outline(OUTLINE.replace(old, new))

    def gate(self):
        return gates.run_gate("plan", "my-paper")

    def whats(self):
        return [p.what for p in self.gate()]

    def text(self):
        return " | ".join("%s %s %s" % (p.what, p.why, p.fix) for p in self.gate())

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

    def test_complete_outline_passes(self):
        self.assertEqual(self.whats(), [])
        code, out, err = self.cli("gate", "plan", "my-paper")
        self.assertEqual(code, 0, err)
        self.assertIn("gate plan passed", out)

    def test_missing_outline_fails_with_template_fix(self):
        os.remove(os.path.join(self.d, "outline.md"))
        t = self.one()
        self.assertIn("outline.md is missing", t)
        self.assertIn("python3 -m ara template outline my-paper", t)

    # rule 1: exactly one '# ' title
    def test_rule1_no_title(self):
        self.edit("# Remote work and wellbeing\n", "")
        self.assertIn("title", self.one())

    def test_rule1_two_titles(self):
        self.edit("# Remote work and wellbeing\n", "# Remote work and wellbeing\n# Another title\n")
        self.assertIn("2 '# ' titles", self.one())

    # rule 2: at least 3 sections, Introduction first, Conclusion last, no References
    def test_rule2_too_few_sections(self):
        self.outline("# T\n\n## Introduction\nPurpose: p.\nWords: 1500\n- c [Q1]\n\n"
                     "## Conclusion\nPurpose: p.\nWords: 1500\n- c [Q2]\n")
        self.assertIn("2 '## ' sections", self.one())

    def test_rule2_first_is_not_introduction(self):
        self.edit("## Introduction", "## Background")
        self.assertIn("Introduction", self.one())

    def test_rule2_last_is_not_conclusion(self):
        self.edit("## Conclusion", "## Summary")
        self.assertIn("Conclusion", self.one())

    def test_rule2_names_ignore_case_and_whitespace_and_accept_conclusions(self):
        self.outline(OUTLINE.replace("## Introduction", "##   introduction  ").replace("## Conclusion", "## CONCLUSIONS"))
        self.assertEqual(self.whats(), [])

    def test_rule2_references_section_is_refused(self):
        self.edit("## Conclusion", "## References\nPurpose: list them.\nWords: 1\n- refs [Q1]\n\n## Conclusion")
        problems = [w for w in self.whats() if "References" in w]
        self.assertEqual(len(problems), 1, self.whats())

    # rule 3: exactly one Purpose and one Words (a positive integer) per section
    def test_rule3_missing_purpose(self):
        self.edit("Purpose: Show what flexible schedules do to satisfaction.\n", "")
        t = self.one()
        self.assertIn("Satisfaction", t)
        self.assertIn("Purpose:", t)

    def test_rule3_two_purposes(self):
        self.edit("Purpose: Show what flexible schedules do to satisfaction.\n",
                  "Purpose: Show what flexible schedules do to satisfaction.\nPurpose: again.\n")
        self.assertIn("2 'Purpose:' lines", self.one())

    def test_rule3_missing_words(self):
        self.edit("Words: 500\n- Remote", "- Remote")
        t = [w for w in self.whats() if "Words:" in w]
        self.assertEqual(len(t), 1, self.whats())
        self.assertIn("Introduction", t[0])

    def test_rule3_words_not_a_positive_integer(self):
        for bad in ("about 1000", "0", "-5", "1,000"):
            self.edit("Words: 1000\n- Workers", "Words: %s\n- Workers" % bad)
            t = [w for w in self.whats() if "Words:" in w]
            self.assertEqual(len(t), 1, (bad, self.whats()))
            self.assertIn("positive integer", t[0])

    # rule 4: a claim per section; body sections carry at least one [Qn]
    def test_rule4_section_without_claims(self):
        self.edit("- Remote work changed how people schedule their days [Q1]\n", "")
        t = self.one()
        self.assertIn("Introduction", t)
        self.assertIn("no claim", t)

    def test_rule4_body_section_without_quote(self):
        self.edit("- Workers who chose their schedules were more satisfied [Q1]",
                  "- Workers who chose their schedules were more satisfied [MATERIAL GAP: no survey yet]")
        t = self.one()
        self.assertIn("Satisfaction", t)
        self.assertIn("[Qn]", t)

    def test_rule4_introduction_may_rest_on_a_gap(self):
        self.edit("- Remote work changed how people schedule their days [Q1]",
                  "- Remote work changed how people schedule their days [MATERIAL GAP: adoption numbers]")
        self.assertEqual(self.whats(), [])

    # rule 5: quote ids exist and come from included papers
    def test_rule5_unknown_quote_id(self):
        self.edit("were more satisfied [Q1]", "were more satisfied [Q99]")
        t = self.one()
        self.assertIn("Q99", t)
        self.assertIn("quotes.csv", t)

    def test_rule5_quote_ids_match_exactly(self):
        self.edit("were more satisfied [Q1]", "were more satisfied [Q01]")
        self.assertIn("Q01", self.one())

    def test_rule5_quote_from_excluded_doi(self):
        write_csv(os.path.join(self.d, "quotes.csv"), ["id", "doi", "page", "quote", "used_for"], [
            {"id": "Q1", "doi": "10.1234/aaa", "page": "", "quote": "Remote workers reported higher job satisfaction "
             "when they chose their own schedules", "used_for": "findings"},
            {"id": "Q2", "doi": "10.1234/bbb", "page": "", "quote": "Isolation at home was linked to lower wellbeing "
             "among new employees in the sample", "used_for": "findings"},
            {"id": "Q3", "doi": "10.1234/ccc", "page": "", "quote": "an off topic quote of six or more words here",
             "used_for": "x"}])
        approve(self.d, "research")
        self.edit("were more satisfied [Q1]", "were more satisfied [Q3]")
        mine = [w for w in self.whats() if w.startswith("outline.md")]
        self.assertEqual(len(mine), 1, self.whats())
        self.assertIn("Q3", mine[0])
        self.assertIn("10.1234/ccc", mine[0])
        self.assertIn("not included", mine[0])

    # rule 6: every claim has a [Qn] or a gap tag with text
    def test_rule6_claim_without_evidence_or_gap(self):
        self.edit("- Long-term effects are unknown [MATERIAL GAP: no longitudinal studies of remote newcomers]",
                  "- Long-term effects are unknown")
        t = self.one()
        self.assertIn("Isolation", t)
        self.assertIn("MATERIAL GAP", t)

    def test_rule6_gap_needs_text(self):
        self.edit("[MATERIAL GAP: no longitudinal studies of remote newcomers]", "[MATERIAL GAP:   ]")
        t = self.one()
        self.assertIn("text after the colon", t)

    # rule 7: Words total within +-10% of run.json target_words (3000 here)
    def words(self, intro):
        self.edit("Words: 500\n- Remote", "Words: %d\n- Remote" % intro)

    def test_rule7_budget_at_plus_10_percent_passes(self):
        self.words(800)  # 3300
        self.assertEqual(self.whats(), [])

    def test_rule7_budget_at_minus_10_percent_passes(self):
        self.words(200)  # 2700
        self.assertEqual(self.whats(), [])

    def test_rule7_budget_at_plus_11_percent_fails(self):
        self.words(830)  # 3330
        t = self.one()
        self.assertIn("3330", t)
        self.assertIn("3000", t)

    def test_rule7_budget_at_minus_11_percent_fails(self):
        self.words(170)  # 2670
        t = self.one()
        self.assertIn("2670", t)
        self.assertIn("3000", t)

    # rule 8: the research gate passes in the same mode
    def test_rule8_research_gate_problems_pass_through_prefixed(self):
        os.remove(os.path.join(self.d, "approvals", "research-plan.json"))
        problems = self.whats()
        self.assertTrue(problems)
        self.assertTrue(all(w.startswith("research gate: ") for w in problems), problems)
        self.assertTrue(any("research plan has no human approval" in w for w in problems), problems)

    def strict_env(self):
        env = {k: v for k, v in os.environ.items() if k != "ARA_FIXTURES"}
        env["ARA_STRICT"] = "1"
        return mock.patch.dict(os.environ, env, clear=True)

    def test_rule8_strict_mode_inherits_fixture_rejection(self):
        lib = library.load()
        lib[0]["source"] = "fixture"
        library.save(lib)
        with mock.patch.dict(os.environ, {"ARA_FIXTURES": os.path.join(self.tmp.name, "fx.json")}):
            self.assertEqual(self.whats(), [])  # not strict, fixtures allowed: the research gate passes
            with self.strict_env():
                w = self.whats()
                self.assertTrue(any(x.startswith("research gate: ") and "fixture" in x for x in w), w)

    # rule 9: a human research approval whose input hashes still match
    def test_rule9_missing_research_approval(self):
        os.remove(os.path.join(self.d, "approvals", "research.json"))
        t = self.one()
        self.assertIn("research", t)
        self.assertIn("stage.sh approve my-paper research", t)

    def test_rule9_approval_not_by_human(self):
        approve(self.d, "research", by="agent")
        self.assertIn("human", self.one())

    def test_rule9_approval_for_another_stage(self):
        approve(self.d, "research", stage="plan")
        self.assertIn("stage.sh approve my-paper research", self.one())

    def test_rule9_research_input_changed_after_approval(self):
        with open(os.path.join(self.d, "brief.md"), "a", encoding="utf-8") as f:
            f.write("\n")
        t = self.one()
        self.assertIn("brief.md changed after", t)
        self.assertIn("research input", t)
        self.assertIn("stage.sh reapprove my-paper research", t)

    def test_rule9_approval_without_input_hashes(self):
        with open(os.path.join(self.d, "approvals", "research.json"), encoding="utf-8") as f:
            data = json.load(f)
        del data["inputs"]
        with open(os.path.join(self.d, "approvals", "research.json"), "w", encoding="utf-8") as f:
            json.dump(data, f)
        self.assertIn("no input hashes", self.one())

    def test_rule9_holds_in_strict_mode_too(self):
        os.remove(os.path.join(self.d, "approvals", "research.json"))
        with mock.patch.dict(os.environ, {"ARA_STRICT": "1"}):
            self.assertIn("stage.sh approve my-paper research", self.text())

    # the plan approval binds the outline too
    def test_plan_approval_inputs_add_outline(self):
        self.assertEqual(run.APPROVAL_INPUTS["plan"], run.APPROVAL_INPUTS["research"] + ["outline.md"])

    def test_new_run_has_pinned_stage_plan_feature(self):
        with open(os.path.join(self.d, "feature_list.json"), encoding="utf-8") as f:
            feats = {x["id"]: x for x in json.load(f)["features"]}
        self.assertEqual(feats["stage-plan"]["verification"], run.verification("my-paper", "plan"))
        self.assertIn("ara gate plan my-paper", feats["stage-plan"]["verification"])

    # a matrix DOI the outline never uses is a warning, not a Problem
    def test_unused_matrix_doi_warns_without_failing(self):
        self.outline(OUTLINE.replace("[Q2]", "[Q1]"))
        self.assertEqual(self.whats(), [])
        code, _, err = self.cli("gate", "plan", "my-paper")
        self.assertEqual(code, 0, err)
        self.assertIn("WARNING", err)
        self.assertIn("10.1234/bbb", err)
        self.assertNotIn("10.1234/aaa", err)

    def test_no_warning_when_every_matrix_doi_is_used(self):
        _, _, err = self.cli("gate", "plan", "my-paper")
        self.assertNotIn("WARNING", err)


if __name__ == "__main__":
    unittest.main()
