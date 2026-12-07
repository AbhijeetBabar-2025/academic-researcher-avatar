import os
import unittest

from ara import outline

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

TEXT = """# Remote work and wellbeing
<!-- a hint that is ignored -->

## Introduction
Purpose: Frame the question.
Words: 500
- Remote work spread quickly [Q1]

## Isolation
Purpose: Show the cost of isolation.
Words: 1000
- Isolation lowers wellbeing [Q2] [Q1]
- Long-term effects are unknown [MATERIAL GAP: no longitudinal studies]
- An empty gap [MATERIAL GAP: ]
Some prose that is neither a field nor a claim.

## Conclusion
Purpose: Close.
Words: 300
- No evidence here
"""


class OutlineParseTest(unittest.TestCase):
    def setUp(self):
        self.o = outline.parse(TEXT)

    def test_title(self):
        self.assertEqual(self.o.titles, ["Remote work and wellbeing"])

    def test_sections_in_order(self):
        self.assertEqual([s.name for s in self.o.sections], ["Introduction", "Isolation", "Conclusion"])

    def test_fields(self):
        s = self.o.sections[1]
        self.assertEqual(s.purposes, ["Show the cost of isolation."])
        self.assertEqual(s.words, ["1000"])

    def test_claims_quote_ids_and_gaps(self):
        claims = self.o.sections[1].claims
        self.assertEqual(len(claims), 3)
        self.assertEqual(claims[0].qids, ["Q2", "Q1"])
        self.assertEqual(claims[0].gaps, [])
        self.assertEqual(claims[1].qids, [])
        self.assertEqual(claims[1].gaps, ["no longitudinal studies"])
        self.assertEqual(claims[2].gaps, [""])
        self.assertEqual(self.o.sections[2].claims[0].qids, [])
        self.assertEqual(self.o.sections[2].claims[0].gaps, [])

    def test_quote_ids_over_the_outline(self):
        self.assertEqual(self.o.quote_ids(), ["Q1", "Q2"])

    def test_gap_without_colon_has_empty_text(self):
        o = outline.parse("# T\n## A\n- claim [MATERIAL GAP]\n")
        self.assertEqual(o.sections[0].claims[0].gaps, [""])

    def test_comment_lines_are_not_sections(self):
        o = outline.parse("# T\n<!--\n## Hidden\n-->\n## Shown\n")
        self.assertEqual([s.name for s in o.sections], ["Shown"])

    def test_two_titles_are_both_kept(self):
        self.assertEqual(outline.parse("# A\n# B\n").titles, ["A", "B"])

    # fix round 1
    def test_star_and_plus_bullets_are_claims(self):
        o = outline.parse("# T\n## A\n- one [Q1]\n* two\n+ three [Q2]\n")
        self.assertEqual([c.text for c in o.sections[0].claims], ["one [Q1]", "two", "three [Q2]"])

    def test_claim_has_text_needs_a_letter_outside_tags(self):
        o = outline.parse("# T\n## A\n- [Q1]\n- — [Q1]\n- 42 [MATERIAL GAP: x]\n- a claim [Q1]\n")
        self.assertEqual([c.has_text for c in o.sections[0].claims], [False, False, False, True])

    def test_heading_without_space_is_recorded_with_its_line(self):
        o = outline.parse("# T\n## A\n- c [Q1]\n##B\n- d [Q2]\n#Title\n")
        self.assertEqual(o.bad_headings, [(4, "##B"), (6, "#Title")])
        # still read as a heading, so its lines are not merged into the previous section
        self.assertEqual([s.name for s in o.sections], ["A", "B"])
        self.assertEqual(o.titles, ["T", "Title"])

    def test_heading_without_space_keeps_line_numbers_after_comments(self):
        o = outline.parse("# T\n<!-- a\nb -->\n##B\n")
        self.assertEqual(o.bad_headings, [(4, "##B")])

    def test_unclosed_comment_is_flagged(self):
        self.assertTrue(outline.parse("# T\n<!-- never closed\n## A\n").unclosed_comment)
        self.assertFalse(outline.parse("# T\n<!-- closed -->\n## A\n").unclosed_comment)

    def test_fenced_code_is_ignored(self):
        o = outline.parse("# T\n## A\nPurpose: p\n```\nPurpose: q\nWords: 9\n- fenced [Q9]\n## Fake\n```\n"
                          "~~~\n- tilde [Q8]\n~~~\nWords: 10\n- real [Q1]\n")
        s = o.sections
        self.assertEqual([x.name for x in s], ["A"])
        self.assertEqual(s[0].purposes, ["p"])
        self.assertEqual(s[0].words, ["10"])
        self.assertEqual([c.text for c in s[0].claims], ["real [Q1]"])

    def test_bad_tags_are_recorded(self):
        c = outline.parse("# T\n## A\n- x [Q1,Q2] and [Q3, Q4] [material gap: y] [Material Gap: z]\n").sections[0].claims[0]
        self.assertEqual(c.bad_tags, ["[Q1,Q2]", "[Q3, Q4]", "[material gap: y]", "[Material Gap: z]"])
        self.assertEqual(c.qids, [])
        self.assertEqual(c.gaps, [])
    # task 2 parser minors
    def test_horizontal_rules_are_not_claims(self):
        o = outline.parse("# T\n## A\n* * *\n- - -\n_ _ _\n- real [Q1]\n")
        self.assertEqual([c.text for c in o.sections[0].claims], ["real [Q1]"])

    def test_fence_closes_only_on_its_own_marker(self):
        o = outline.parse("# T\n## A\n```\n~~~\n- hidden [Q9]\n```\n- real [Q1]\n")
        self.assertEqual([c.text for c in o.sections[0].claims], ["real [Q1]"])
        self.assertIsNone(o.unclosed_fence)
        o = outline.parse("# T\n## A\n~~~\n```\n- hidden [Q9]\n~~~\n- real [Q1]\n")
        self.assertEqual([c.text for c in o.sections[0].claims], ["real [Q1]"])

    def test_unclosed_fence_is_flagged_with_its_line(self):
        o = outline.parse("# T\n## A\n- c [Q1]\n```\n- hidden [Q2]\n")
        self.assertEqual(o.unclosed_fence, 4)
        self.assertEqual([c.text for c in o.sections[0].claims], ["c [Q1]"])
        o = outline.parse("# T\n~~~\n```\n")
        self.assertEqual(o.unclosed_fence, 2)

    # CommonMark fences: closed only by a run of the same character at least as long as the opener, nothing after it
    def test_longer_fence_stays_open_across_a_shorter_one(self):
        o = outline.parse("# T\n## A\n````\n```\n- hidden [Q9]\n```\n````\n- real [Q1]\n")
        self.assertEqual([c.text for c in o.sections[0].claims], ["real [Q1]"])
        self.assertIsNone(o.unclosed_fence)
        o = outline.parse("# T\n## A\n~~~~\n~~~\n- hidden [Q9]\n~~~~~\n- real [Q1]\n")
        self.assertEqual([c.text for c in o.sections[0].claims], ["real [Q1]"])
        self.assertIsNone(o.unclosed_fence)

    def test_closing_line_with_an_info_string_does_not_close(self):
        o = outline.parse("# T\n## A\n```\n```python\n- hidden [Q9]\n```  \n- real [Q1]\n")
        self.assertEqual([c.text for c in o.sections[0].claims], ["real [Q1]"])
        self.assertIsNone(o.unclosed_fence)

    def test_long_fence_left_open_is_flagged(self):
        o = outline.parse("# T\n## A\n- c [Q1]\n````\n```\n- hidden [Q2]\n```\n")
        self.assertEqual(o.unclosed_fence, 4)
        self.assertEqual([c.text for c in o.sections[0].claims], ["c [Q1]"])
        self.assertEqual(outline.parse("# T\n```\n```python\n").unclosed_fence, 2)

    # fix round 1: CommonMark allows at most 3 spaces before a fence; 4 or more is not a fence
    def test_fence_indented_four_spaces_is_not_a_fence(self):
        o = outline.parse("# T\n## A\n    ```\n- one [Q1]\n    ```\n- two [Q2]\n")
        self.assertEqual([c.text for c in o.sections[0].claims], ["one [Q1]", "two [Q2]"])
        self.assertIsNone(o.unclosed_fence)
        o = outline.parse("# T\n## A\n   ```\n- hidden [Q9]\n   ```\n- real [Q1]\n")  # 3 spaces still fence
        self.assertEqual([c.text for c in o.sections[0].claims], ["real [Q1]"])

    def test_closer_indented_four_spaces_does_not_close(self):
        o = outline.parse("# T\n## A\n```\n- hidden [Q9]\n    ```\n- still hidden [Q8]\n```\n- real [Q1]\n")
        self.assertEqual([c.text for c in o.sections[0].claims], ["real [Q1]"])
        self.assertIsNone(o.unclosed_fence)

    def test_comment_opener_in_a_fence_or_backticks_is_not_a_comment(self):
        o = outline.parse("# T\n## A\n```\n<!-- example\n```\n- one [Q1]\n")
        self.assertFalse(o.unclosed_comment)
        self.assertEqual([c.text for c in o.sections[0].claims], ["one [Q1]"])
        o = outline.parse("# T\n## A\nUse `<!--` to comment.\n- one [Q1]\n")
        self.assertFalse(o.unclosed_comment)
        self.assertEqual([c.text for c in o.sections[0].claims], ["one [Q1]"])

    def test_real_comment_still_hides_and_fence_in_comment_is_ignored(self):
        o = outline.parse("# T\n## A\n<!--\n```\n-->\n- one [Q1]\n")
        self.assertIsNone(o.unclosed_fence)
        self.assertEqual([c.text for c in o.sections[0].claims], ["one [Q1]"])

    def test_tab_after_hashes_is_no_space(self):
        o = outline.parse("#\tTitle\n##\tHeading\n- c [Q1]\n")
        self.assertEqual(o.bad_headings, [(1, "#\tTitle"), (2, "##\tHeading")])
        self.assertEqual(o.titles, ["Title"])
        self.assertEqual([s.name for s in o.sections], ["Heading"])

    def test_utf8_bom_is_not_part_of_the_title(self):
        self.assertEqual(outline.parse(b"\xef\xbb\xbf# T\n".decode("utf-8-sig")).titles, ["T"])


    # final review I1: a visible line in a section that is not a heading, field, claim or rule is recorded
    def test_unrecognised_lines_in_a_section_are_recorded(self):
        o = outline.parse("# T\nprose before any section\n## A\nPurpose: p\nWords: 5\n### Sub\n1. numbered [Q1]\n"
                          "plain prose [Q2]\n-\tTab claim [Q3]\n---\n* * *\n- real [Q1]\n\n## B\n2) other\n")
        self.assertEqual(o.stray, [(7, "1. numbered [Q1]", "A"), (8, "plain prose [Q2]", "A"),
                                   (9, "-\tTab claim [Q3]", "A"), (15, "2) other", "B")])
        self.assertEqual([c.text for c in o.sections[0].claims], ["real [Q1]"])

    def test_prose_line_of_the_sample_is_recorded(self):
        self.assertEqual(self.o.stray, [(15, "Some prose that is neither a field nor a claim.", "Isolation")])

    def test_every_fence_is_recorded_closed_or_not(self):
        o = outline.parse("# T\n## A\n```\n- hidden [Q9]\n```\n~~~\nx\n~~~\n- real [Q1]\n````\n")
        self.assertEqual(o.fences, [3, 6, 10])
        self.assertEqual(o.unclosed_fence, 10)
        self.assertEqual(o.stray, [])

    def test_template_and_real_run_outline_have_no_unrecognised_lines(self):
        for name in ("templates/outline.md", "tests/fixtures/real-run-2-outline.md"):
            with open(os.path.join(ROOT, name), encoding="utf-8") as f:
                o = outline.parse(f.read())
            self.assertEqual((o.stray, o.fences, o.bad_headings), ([], [], []), name)
        self.assertEqual(len(o.sections), 7)
        self.assertEqual(sum(len(s.claims) for s in o.sections), 26)


if __name__ == "__main__":
    unittest.main()
