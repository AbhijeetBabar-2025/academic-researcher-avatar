"""The loop cap, the round-2 transitions and the content freeze (ruling D2, D3)."""
import json
import os
import unittest

from ara import delta, paths, revise, run
from ara.util import Problem
from tests.fixtures import rounds
from tests.fixtures.integrity import golden_text
from tests.py.test_review import SLUG
from tests.py.test_revise import CONCL_2, CONCL_2_NEW, INTRO_2, INTRO_2_NEW, ReviseCase, entries

SAT_1 = "Smith (2020) found that “remote workers reported\nhigher job satisfaction” when they chose their own schedules."
SAT_2 = "In one sample of 1,200 employees, 47% preferred hybrid work (Smith, 2020). <!-- q:Q3 -->"
ISO_1 = "Isolation at home lowered wellbeing among new employees (Jones, 2021). <!-- q:Q2 -->"
ISO_2 = "The COVID-19 period made this isolation visible (Jones, 2021). <!-- q:Q2 -->"
STATEMENT = run.DEFAULT_STATEMENT


class ReviseRound2Test(ReviseCase):
    def drafting_off(self):
        """Set run.json drafting to false (the user writes the paper; the draft gate then leaves the disclosure be)."""
        path = os.path.join(self.d, "run.json")
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        data["drafting"] = False
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)

    def test_loop_cap_revisions_never_exceed_2(self):
        self.frozen_round()
        self.edit(CONCL_2, CONCL_2_NEW)
        self.respond2(entries({"journal-fit-1": ["Conclusion ¶2"]}))
        self.assertEqual(revise.loops(SLUG), {"revisions": 2, "frozen": True})
        with self.assertRaises(Problem) as cm:
            revise.start(SLUG)
        self.assertIn("loop cap", cm.exception.what)
        self.assertIn("python3 -m ara integrity my-paper --final", cm.exception.fix)
        code, _, err = self.cli("revise", "start", SLUG)
        self.assertEqual(code, 1)
        self.assertIn("loop cap", err)

    def test_round2_minor_or_accept_goes_to_gate_2(self):
        # D2: a round-2 minor or accept has no response-2; start, delta and respond name gate 2
        for verdict in ("minor", "accept"):
            with self.subTest(verdict):
                if verdict == "accept":
                    self.fresh()
                    self.inbox = os.path.join(paths.run_dir(SLUG), "inbox")
                rounds.responded(SLUG)
                rounds.rereviewed(SLUG, verdict)
                for call in (lambda: revise.start(SLUG), lambda: revise.preview(SLUG), lambda: self.respond2()):
                    with self.assertRaises(Problem) as cm:
                        call()
                    self.assertIn("round 2 of my-paper", cm.exception.what)
                    self.assertIn("integrity gate 2", cm.exception.why)
                    self.assertIn("python3 -m ara integrity my-paper --final", cm.exception.fix)
                self.assertFalse(os.path.exists(os.path.join(paths.run_dir(SLUG), "response-2.json")))

    def test_freeze_allows_wording_and_citation_form(self):
        before = golden_text()
        for after in (before.replace(INTRO_2, INTRO_2_NEW),
                      before.replace("# Remote work and wellbeing", "# Remote work and worker wellbeing"),
                      before.replace(SAT_1, "Remote workers reported “higher job satisfaction” when they chose their "
                                            "own schedules (Smith, 2020)."),
                      before.replace("## Conclusion", "## Conclusions"),
                      before.replace("\n", "\r\n")):
            self.assertNotEqual(after, before)
            self.assertEqual(delta.freeze_problems(SLUG, before, after), [], after[:80])
        # with drafting on, the draft gate ties the disclosure word for word to run.json, which only the user changes:
        # a statement that gains a number or a paragraph is not frozen
        for after in (before.replace(STATEMENT, STATEMENT.rstrip(".") + "; 3 of 12 sources were read as abstracts."),
                      before.replace("\n\n## References", "\n\nThe model was Claude Opus 5.5.\n\n## References")):
            self.assertNotEqual(after, before)
            self.assertEqual(delta.freeze_problems(SLUG, before, after), [], after[-300:])

    def test_freeze_refuses(self):
        before = golden_text()
        method = before.replace(INTRO_2, INTRO_2 + " <!-- ara:method -->")
        head, rest = before.split("## Satisfaction\n", 1)
        body, tail = rest.split("\n## Isolation", 1)
        one, two = body.strip("\n").split("\n\n")
        swapped = "%s## Satisfaction\n%s\n\n%s\n\n## Isolation%s" % (head, two, one, tail)
        cases = [
            ("an added quote link", before, before.replace(ISO_2, ISO_2 + " <!-- q:Q1 -->"), "Isolation ¶2"),
            ("a removed citation", before, before.replace("(Jones, 2021; Smith, 2020)", "(Smith, 2020)"),
             "Conclusion ¶1"),
            ("a new number", before, before.replace(INTRO_2, INTRO_2.replace("workers", "1,200 workers")),
             "Introduction ¶2"),
            ("a changed number", before, before.replace("47% preferred", "48% preferred"), "Satisfaction ¶2"),
            ("a paragraph added", before, before.replace(CONCL_2, CONCL_2 + "\n\nA new closing paragraph."),
             "Conclusion ¶3"),
            ("two paragraphs swapped", before, swapped, "Satisfaction ¶1"),
            ("a paragraph split in two", before, before.replace(ISO_1 + "\n", ISO_1 + "\n\n"), "Isolation ¶1"),
            ("a method marker removed", method, before, "Introduction ¶2"),
            # with drafting false the draft gate does not compare the AI Use Disclosure with run.json, so the freeze
            # keeps new claims out of it (drafting_off below)
            ("a paragraph added to the disclosure", before,
             before.replace("\n\n## References",
                           "\n\nRemote work raised output by 12% in every firm.\n\n## References"),
             "AI Use Disclosure ¶2"),
            ("a number added to the disclosure", before,
             before.replace(STATEMENT, STATEMENT.rstrip(".") + " in 12% of firms."), "AI Use Disclosure ¶1"),
        ]
        self.drafting_off()
        for name, old, new, where in cases:
            with self.subTest(name):
                self.assertNotEqual(old, new)
                problems = delta.freeze_problems(SLUG, old, new)
                self.assertEqual(len(problems), 1, [p.what for p in problems])
                self.assertTrue(problems[0].what.startswith("content is frozen"), problems[0].what)
                self.assertIn(where, problems[0].what)
                self.assertEqual(problems[0].fix, delta.FREEZE_FIX)

    def test_round2_major_response_is_frozen(self):
        self.frozen_round()
        self.edit(CONCL_2, CONCL_2 + "\n\nA new closing paragraph.")
        with self.assertRaises(Problem) as cm:
            self.respond2(entries({"journal-fit-1": ["Conclusion ¶3"]}))
        self.assertTrue(cm.exception.what.startswith("content is frozen"), cm.exception.what)
        self.assertIn("Conclusion ¶3", cm.exception.what)
        self.assertEqual(cm.exception.fix, delta.FREEZE_FIX)
        for name in ("response-2.json", "response-2.md", "delta-2.json", "delta-2.md"):
            self.assertFalse(os.path.exists(os.path.join(self.d, name)), name)
        self.assertIn("frozen: %s\n" % delta.FREEZE_FIX, self.cli("revise", "start", SLUG)[1])


if __name__ == "__main__":
    unittest.main()
