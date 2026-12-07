import unittest

from ara import outline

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


if __name__ == "__main__":
    unittest.main()
