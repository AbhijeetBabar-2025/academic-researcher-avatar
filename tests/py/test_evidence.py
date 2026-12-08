import contextlib
import csv
import io
import os
import random
import tempfile
import time
import unittest
from unittest import mock

from ara import citecheck, cli, corpus, evidence, library, paths, run, screening

SENT = "Family firms that plan succession early keep control across generations"
SENT2 = "Digital adoption in small firms rose by 42 percent between 2015 and 2020"
MATRIX_COLS = citecheck.MATRIX_COLUMNS


def slug_of(doi):
    return "".join(c if c.isalnum() else "-" for c in doi).strip("-")


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {"ARA_WORKSPACE": self.tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        run.new("my-paper", {"topic": "family firms"})
        self.dir = paths.run_dir("my-paper")
        self.recs, self.srows, self.mrows = [], [], []

    def paper(self, doi="10.1/aaa", evidence_from="full-text", pages=None, abstract=None, included=True,
              in_library=True, in_matrix=True, scanned=True):
        """Register a paper. pages: list of page strings written to sources/ joined with form feeds; scanned
        also writes a stand-in PDF and its sources/manifest.json entry, as ara corpus scan does."""
        if in_library:
            self.recs.append({"doi": doi, "title": "T " + doi})
            library.save(self.recs)
        self.srows.append({"doi": doi, "title": "T", "year": "2020", "origin": "search", "query_id": "Q1",
                           "decision": "include" if included else "exclude",
                           "reason_code": "" if included else "OFF_TOPIC", "note": ""})
        screening.save("my-paper", self.srows)
        if in_matrix:
            row = {c: "x" for c in MATRIX_COLS}
            row.update(doi=doi, evidence_from=evidence_from, peer_review_confirmed="unknown")
            self.mrows.append(row)
            with open(os.path.join(self.dir, "matrix.csv"), "w", encoding="utf-8", newline="") as f:
                w = csv.DictWriter(f, fieldnames=MATRIX_COLS, lineterminator="\n")
                w.writeheader()
                w.writerows(self.mrows)
        if pages is not None:
            with open(os.path.join(self.dir, "sources", slug_of(doi) + ".txt"), "w", encoding="utf-8") as f:
                f.write("\f".join(pages))
            if scanned:
                with open(os.path.join(self.dir, "sources", slug_of(doi) + ".pdf"), "wb") as f:
                    f.write(b"%PDF-1.4 stand-in for " + doi.encode())
                corpus.record_source("my-paper", slug_of(doi) + ".pdf", slug_of(doi) + ".txt")
        if abstract is not None:
            d = paths.abstracts_dir()
            os.makedirs(d, exist_ok=True)
            with open(os.path.join(d, slug_of(doi) + ".txt"), "w", encoding="utf-8") as f:
                f.write(abstract + "\n")

    def quotes(self, *rows, header=None):
        with open(os.path.join(self.dir, "quotes.csv"), "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(header or evidence.COLUMNS)
            for r in rows:
                w.writerow(r)

    def check(self):
        return evidence.check_quotes("my-paper")

    def whats(self):
        return [p.what for p in self.check()]

    def text(self):
        return "\n".join("%s | %s | %s" % (p.what, p.why, p.fix) for p in self.check())


class NormaliseTest(unittest.TestCase):
    def test_steps(self):
        n = evidence.normalise
        self.assertEqual(n("The  \n  Firms"), "the firms")
        self.assertEqual(n("“quoted” and ‘it’s’"), "\"quoted\" and 'it's'")
        self.assertEqual(n("eﬃcient \ufb01rms ﬂow"), "efficient firms flow")
        self.assertEqual(n("a–b—c−d‐e"), "a-b c-d-e")
        self.assertEqual(n("inter\u00adnational"), "international")
        self.assertEqual(n("inter-\nnational"), "international")
        self.assertEqual(n("inter-  \n  national"), "international")

    def test_hyphens_kept_when_genuine(self):
        n = evidence.normalise
        self.assertEqual(n("a well-known effect"), "a well-known effect")
        self.assertEqual(n("pre-\n1990 data"), "pre-1990 data")       # R22d: before a digit the hyphen is kept
        self.assertEqual(n("Smith-\nJones"), "smith- jones")          # next char is uppercase


class QuoteCheckTest(Base):
    def test_exact_quote_is_clean(self):
        self.paper(pages=["intro", "He wrote: %s. Next." % SENT])
        self.quotes(["Q1", "10.1/AAA", "2", SENT, "claim"])
        self.assertEqual(self.check(), [])

    def test_text_variants_match(self):
        variants = [
            "Family firms that plan succession\nearly keep control   across generations",
            "Family \ufb01rms that plan succession early keep control across generations",
            "Family firms that plan succes-\nsion early keep control across generations",
            "Family firms that plan suc\u00adcession early keep control across generations",
            "FAMILY FIRMS that plan succession early keep control across generations",
        ]
        for v in variants:
            with self.subTest(v=v):
                self.setUp()
                self.paper(pages=["x " + v + " y"])
                self.quotes(["Q1", "10.1/aaa", "1", SENT, ""])
                self.assertEqual(self.check(), [])

    def test_curly_quotes_and_dashes_in_the_quote(self):
        self.paper(pages=['She said "it\'s a well-known, high-risk plan" in 2020.'])
        self.quotes(["Q1", "10.1/aaa", "1", "“it’s a well–known, high–risk plan” in 2020", ""])
        self.assertEqual(self.check(), [])

    def test_one_changed_word_fails(self):
        self.paper(pages=["x " + SENT + " y"])
        self.quotes(["Q1", "10.1/aaa", "1", SENT.replace("plan", "avoid"), ""])
        self.assertEqual(len(self.check()), 1)

    def test_one_changed_number_fails(self):
        self.paper(pages=["x " + SENT2 + " y"])
        self.quotes(["Q1", "10.1/aaa", "1", SENT2.replace("42", "43"), ""])
        self.assertEqual(len(self.check()), 1)
        self.quotes(["Q1", "10.1/aaa", "1", SENT2, ""])
        self.assertEqual(self.check(), [])

    def test_miss_shows_closest_passage_and_ratio(self):
        self.paper(pages=["noise words here. " + SENT2 + ". more noise"])
        self.quotes(["Q1", "10.1/aaa", "1", SENT2.replace("42", "43"), ""])
        t = self.text()
        self.assertIn("closest passage", t)
        self.assertIn("rose by 42 percent", t)
        self.assertRegex(t, r"ratio 0\.\d\d")

    def test_wrong_page_names_the_right_page(self):
        self.paper(pages=["one", "two", "three " + SENT])
        self.quotes(["Q1", "10.1/aaa", "2", SENT, ""])
        t = self.text()
        self.assertIn("page 3", t)
        self.assertEqual(len(self.check()), 1)

    def test_page_span(self):
        self.paper(pages=["a", "Family firms that plan succession", "early keep control across generations", "d"])
        self.quotes(["Q1", "10.1/aaa", "2-3", SENT, ""])
        self.assertEqual(self.check(), [])
        self.quotes(["Q1", "10.1/aaa", "2", SENT, ""])
        self.assertEqual(len(self.check()), 1)
        self.quotes(["Q1", "10.1/aaa", "3-4", SENT, ""])
        self.assertIn("page 2-3", self.text())

    def test_page_forms(self):
        self.paper(pages=["a " + SENT, "b"])
        for bad in ("", "p. 1", "one", "2-1", "0", "3", "1-3", "1,2", "-1"):
            with self.subTest(page=bad):
                self.quotes(["Q1", "10.1/aaa", bad, SENT, ""])
                self.assertEqual(len(self.check()), 1, self.text())
        self.quotes(["Q1", "10.1/aaa", "1-2", SENT, ""])
        self.assertEqual(self.check(), [])

    def test_short_quote_rejected(self):
        self.paper(pages=["x family firms keep control y"])
        self.quotes(["Q1", "10.1/aaa", "1", "family firms keep control", ""])
        self.assertIn("6 words", self.text())
        self.quotes(["Q1", "10.1/aaa", "1", "family firms keep control y", ""])
        self.assertIn("6 words", self.text())   # 5 words
        self.quotes(["Q1", "10.1/aaa", "1", "x family firms keep control y", ""])
        self.assertEqual(self.check(), [])      # exactly 6

    def test_abstract_only_source(self):
        self.paper(evidence_from="abstract", abstract="Intro. " + SENT + ". Outro.")
        self.quotes(["Q1", "10.1/aaa", "", SENT, ""])
        self.assertEqual(self.check(), [])
        self.quotes(["Q1", "10.1/aaa", "1", SENT, ""])      # abstract quotes must have no page
        self.assertIn("page", self.text())
        self.assertEqual(len(self.check()), 1)

    def test_abstract_text_is_not_accepted_for_full_text_row(self):
        self.paper(evidence_from="full-text", abstract=SENT)
        self.quotes(["Q1", "10.1/aaa", "1", SENT, ""])
        t = self.text()
        self.assertIn("python3 -m ara corpus scan my-paper", t)
        self.assertIn("sources/", t)

    def test_full_text_text_is_not_accepted_for_abstract_row(self):
        self.paper(evidence_from="abstract", pages=[SENT], abstract="Something else entirely here, six words plus.")
        self.quotes(["Q1", "10.1/aaa", "", SENT, ""])
        self.assertEqual(len(self.check()), 1)

    def test_missing_abstract_file(self):
        self.paper(evidence_from="abstract")
        self.quotes(["Q1", "10.1/aaa", "", SENT, ""])
        self.assertIn("abstract", self.text())

    def test_no_text_read_row_cannot_be_quoted(self):
        # real run 2: a paper included on its title (no abstract anywhere, full text not obtained) has evidence_from none
        self.paper(evidence_from="none", abstract=SENT)
        self.quotes(["Q1", "10.1/aaa", "", SENT, ""])
        ps = self.check()
        self.assertEqual(len(ps), 1)
        self.assertIn("evidence_from for 10.1/aaa is none", ps[0].what)
        self.assertIn("no text of 10.1/aaa was read", ps[0].why)
        self.assertIn("corpus scan", ps[0].fix)

    # C2: stored source text is trusted only when ara corpus scan wrote it from a PDF that is still there
    def src(self, name):
        return os.path.join(self.dir, "sources", name)

    def test_planted_text_without_manifest_entry_fails(self):
        self.paper(pages=[SENT], scanned=False)
        self.quotes(["Q1", "10.1/aaa", "1", SENT, "findings"])
        t = self.text()
        self.assertIn("manifest", t)
        self.assertIn("corpus scan", t)

    def test_text_changed_after_scan_fails(self):
        self.paper(pages=[SENT])
        with open(self.src("10-1-aaa.txt"), "a", encoding="utf-8") as f:
            f.write(" " + SENT2)
        self.quotes(["Q1", "10.1/aaa", "1", SENT, "findings"])
        self.assertIn("10-1-aaa.txt changed", self.text())

    def test_missing_pdf_fails(self):
        self.paper(pages=[SENT])
        os.remove(self.src("10-1-aaa.pdf"))
        self.quotes(["Q1", "10.1/aaa", "1", SENT, "findings"])
        self.assertIn("10-1-aaa.pdf", self.text())

    def test_changed_pdf_fails(self):
        self.paper(pages=[SENT])
        with open(self.src("10-1-aaa.pdf"), "ab") as f:
            f.write(b"x")
        self.quotes(["Q1", "10.1/aaa", "1", SENT, "findings"])
        self.assertIn("10-1-aaa.pdf changed", self.text())

    def test_strict_mode_reextracts_the_pdf(self):
        self.paper(pages=[SENT])
        self.quotes(["Q1", "10.1/aaa", "1", SENT, "findings"])
        with mock.patch.dict(os.environ, {"ARA_STRICT": "1"}):
            with mock.patch.object(evidence.pdf, "extract", return_value=[SENT]) as m:
                self.assertEqual(self.whats(), [])
            self.assertEqual(m.call_count, 1)
            with mock.patch.object(evidence.pdf, "extract", return_value=["A different text entirely"]):
                self.assertIn("fresh extraction", self.text())
        with mock.patch.object(evidence.pdf, "extract", side_effect=AssertionError("not strict")):
            self.assertEqual(self.whats(), [])  # only strict mode re-extracts

    def test_no_matrix_row(self):
        self.paper(pages=[SENT], in_matrix=False)
        self.quotes(["Q1", "10.1/aaa", "1", SENT, ""])
        t = self.text()
        self.assertIn("matrix", t)
        self.assertEqual(len(self.check()), 1)

    def test_doi_must_be_in_library_and_included(self):
        self.paper(doi="10.1/aaa", pages=[SENT], in_library=False)
        self.paper(doi="10.1/bbb", pages=[SENT], included=False)
        self.quotes(["Q1", "10.1/aaa", "1", SENT, ""], ["Q2", "10.1/bbb", "1", SENT, ""])
        ws = self.whats()
        self.assertEqual(len(ws), 2)
        self.assertTrue(any("10.1/aaa" in w and "library" in w for w in ws))
        self.assertTrue(any("10.1/bbb" in w and "include" in w for w in ws))

    def test_doi_with_url_prefix_is_normalised(self):
        self.paper(pages=[SENT])
        self.quotes(["Q1", "https://doi.org/10.1/AAA", "1", SENT, ""])
        self.assertEqual(self.check(), [])

    def test_ids_unique_and_well_formed(self):
        self.paper(pages=[SENT])
        self.quotes(["Q1", "10.1/aaa", "1", SENT, ""], ["Q1", "10.1/aaa", "1", SENT, ""], ["x2", "10.1/aaa", "1", SENT, ""])
        ws = self.whats()
        self.assertEqual(len(ws), 2)
        self.assertTrue(any("duplicate" in w.lower() for w in ws))
        self.assertTrue(any("x2" in w for w in ws))

    def test_wrong_columns_is_one_problem(self):
        self.paper(pages=[SENT])
        self.quotes(["Q1", "10.1/aaa", "1", SENT, ""], header=["id", "doi", "quote", "page", "used_for"])
        self.assertEqual(len(self.check()), 1)
        self.quotes(header=["id", "doi", "page"])
        self.assertEqual(len(self.check()), 1)

    def test_missing_quotes_file_is_a_problem(self):
        self.assertEqual(len(self.check()), 1)

    def test_all_problems_reported_together(self):
        self.paper(pages=["a " + SENT])
        self.quotes(["Q1", "10.1/aaa", "1", SENT + " zzz", ""], ["Q2", "10.1/aaa", "1", "too short", ""],
                    ["Q3", "10.1/aaa", "1", SENT, ""])
        self.assertEqual(len(self.check()), 2)

    def test_cli(self):
        self.paper(pages=[SENT])
        self.quotes(["Q1", "10.1/aaa", "1", SENT, ""])
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(cli.main(["quotes", "check", "my-paper"]), 0)
        self.assertIn("1 quote", out.getvalue())
        self.quotes(["Q1", "10.1/aaa", "1", SENT + " nope", ""], ["Q2", "10.1/aaa", "1", "short", ""])
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(cli.main(["quotes", "check", "my-paper"]), 1)
        self.assertEqual(err.getvalue().count("WHAT:"), 2)

    def test_large_source_is_fast(self):
        rnd = random.Random(7)
        vocab = ["w%d" % i for i in range(5000)]
        pages = [" ".join(rnd.choice(vocab) for _ in range(550)) for _ in range(300)]   # ~1 MB
        self.assertGreater(sum(len(p) for p in pages), 900000)
        self.paper(pages=pages)
        near = " ".join(pages[150].split()[10:22])
        self.quotes(["Q1", "10.1/aaa", "151", near, ""], ["Q2", "10.1/aaa", "150-151", near.replace("w", "v", 1), ""])
        t0 = time.time()
        probs = self.check()
        dt = time.time() - t0
        print("1MB check: %.2fs" % dt)
        self.assertEqual(len(probs), 1)
        self.assertLess(dt, 2.5)


class FixRound1Test(Base):
    def rejects(self, source, quote, page="1", pages=None):
        self.setUp()
        self.paper(pages=pages or [source])
        self.quotes(["Q1", "10.1/aaa", page, quote, ""])
        self.assertEqual(len(self.check()), 1, "accepted: %r in %r" % (quote, source))

    def accepts(self, source, quote, page="1", pages=None):
        self.setUp()
        self.paper(pages=pages or [source])
        self.quotes(["Q1", "10.1/aaa", page, quote, ""])
        self.assertEqual(self.check(), [], "rejected: %r in %r" % (quote, source))

    def test_match_must_respect_boundaries(self):
        self.rejects("15% of students reported higher anxiety after", "5% of students reported higher anxiety after")
        self.rejects("the effect was -0.3 standard deviations in year two", "0.3 standard deviations in year two")
        self.rejects("the effect was +0.3 standard deviations in year two", "0.3 standard deviations in year two")
        self.rejects("The treated schools showed gains of 125 points", "the treated schools showed gains of 12")
        self.rejects("Stress was unrelated to grades in every cohort we studied", "related to grades in every cohort we studied")
        self.rejects("We cannot confirm that family firms outperform others", "not confirm that family firms outperform others")
        self.rejects("a value of 1.5 standard deviations in year two", "5 standard deviations in year two")

    def test_boundary_allows_punctuation_and_sentence_edges(self):
        self.accepts("the effect was 0.3 standard deviations in year two.", "0.3 standard deviations in year two.")
        self.accepts("the effect was 0.3 standard deviations in year two.", "0.3 standard deviations in year two")
        self.accepts("(the effect was 0.3 standard deviations in year two), and", "the effect was 0.3 standard deviations in year two")
        self.accepts("said: \"the effect was 0.3 standard deviations in year two\"", "the effect was 0.3 standard deviations in year two")

    def test_wrong_page_search_respects_boundaries(self):
        self.setUp()
        self.paper(pages=["one", "15% of students reported higher anxiety after"])
        self.quotes(["Q1", "10.1/aaa", "1", "5% of students reported higher anxiety after", ""])
        self.assertNotIn("page 2", self.text())

    def test_real_compound_split_at_line_end(self):
        src = "firms with a long-\nterm orien-\ntation toward family control"
        self.accepts(src, "a long-term orientation toward family control")
        self.accepts(src, "with a long-term orientation toward family")
        self.accepts("firms with a organi-\nzation toward family control", "with a organization toward family control")
        self.accepts("firms with long-term orientation toward family control", "with long-term orientation toward family control")
        self.accepts(src, "firms with a long-\nterm orien-\ntation toward family control")
        self.rejects(src, "with a long-team orientation toward family control")

    def test_hyphenation_across_page_break_in_span(self):
        self.accepts("x", "a well-established result in the field", page="1-2",
                     pages=["intro text, a well-estab-", "lished result in the field. More."])

    def test_superscripts_do_not_become_digits(self):
        self.rejects("sales increased by 5\u00b9 percent over the year", "sales increased by 51 percent over the year")
        self.rejects("sales increased by 5\u2081 percent over the year", "sales increased by 51 percent over the year")
        self.rejects("sales increased by 5\u207a percent over the year", "sales increased by 5+ percent over the year")

    def test_span_limited_to_two_pages(self):
        self.setUp()
        self.paper(pages=["a " + SENT, "b", "c", "d"])
        self.quotes(["Q1", "10.1/aaa", "1-3", SENT, ""])
        t = self.text()
        self.assertEqual(len(self.check()), 1)
        self.assertIn("at most a 2-page span", t)
        self.quotes(["Q1", "10.1/aaa", "1-2", SENT, ""])
        self.assertEqual(self.check(), [])


class FixRound2Test(Base):
    def hit(self, source, quote):
        return evidence.pattern(evidence.normalise_marked(quote)).search(evidence.normalise_marked(source)) is not None

    def test_r21_must_reject(self):
        cases = [
            ("1,500 students reported higher anxiety than before", "500 students reported higher anxiety than before"),
            ("0,3 standard deviations in the second year", "3 standard deviations in the second year"),
            ("about 1/5 of students reported higher anxiety", "5 of students reported higher anxiety"),
            ("the treated schools showed gains of 12.5 points", "the treated schools showed gains of 12"),
            ("the cohort was numbering 1,500 in total", "the cohort was numbering 1"),
            ("the gains that were 5-fold larger", "the gains that were 5"),
            ("the treated schools showed gains of 10\u2076 points", "the treated schools showed gains of 10 points"),
            ("the measure rose by 1\u00bd points overall", "the measure rose by 11"),
            ("15% of students reported higher anxiety after", "5% of students reported higher anxiety after"),
            ("the effect was -0.3 standard deviations in year two", "0.3 standard deviations in year two"),
            ("The treated schools showed gains of 125 points", "the treated schools showed gains of 12"),
            ("Stress was unrelated to grades in every cohort we studied", "related to grades in every cohort we studied"),
            ("We cannot confirm that family firms outperform others", "not confirm that family firms outperform others"),
            ("firms with un-\nrelated diversification were larger", "related diversification were larger"),
        ]
        for src, q in cases:
            with self.subTest(q=q):
                self.assertFalse(self.hit(src, q), "accepted %r in %r" % (q, src))

    def test_r21_must_match(self):
        em = "the results\u2014which were robust across all specifications"
        cases = [
            (em, "which were robust across all specifications"),
            (em, "the results\u2014which were robust"),
            (em, "the results which were robust"),
            ("the treated schools showed gains of 10\u2076 points", "showed gains of 10^6 points"),
            ("the treated schools showed gains of 10\u2076 points", "showed gains of 10\u2076 points"),
            ("The sample in 2019. 500 students joined later on", "500 students joined later on"),
            ("rates rose from 10\u201320 percent over the period", "rose from 10\u201320 percent over the period"),
            ("rates rose from 10-20 percent over the period", "rose from 10\u201320 percent over the period"),
            ("the measure was CO\u2082 levels in the second year", "the measure was co2 levels in the second year"),
            ("the effect was 0.3 standard deviations in year two.", "0.3 standard deviations in year two."),
        ]
        for src, q in cases:
            with self.subTest(q=q):
                self.assertTrue(self.hit(src, q), "rejected %r in %r" % (q, src))

    def test_normalise_r21(self):
        n = evidence.normalise
        self.assertEqual(n("10\u2076"), "10^6")
        self.assertEqual(n("5\u00b9"), "5^1")
        self.assertEqual(n("CO\u2082"), "co2")
        self.assertEqual(n("a\u2014b\u2015c"), "a b c")
        self.assertEqual(n("a\u2013b\u2212c"), "a-b-c")

    def test_through_check_and_wrong_page(self):
        self.paper(pages=["x", "1,500 students reported higher anxiety than before"])
        self.quotes(["Q1", "10.1/aaa", "1", "500 students reported higher anxiety than before", ""])
        self.assertEqual(len(self.check()), 1)
        self.assertNotIn("page 2", self.text())


class FixRound3Test(Base):
    def hit(self, source, quote):
        return evidence.pattern(evidence.normalise_marked(quote)).search(evidence.normalise_marked(source)) is not None

    def sweep(self, cases, expect):
        for src, q in cases:
            with self.subTest(q=q, src=src):
                self.assertEqual(self.hit(src, q), expect, "%s %r in %r" % ("rejected" if expect else "accepted", q, src))

    def test_a_leading_dot_decimals(self):
        self.sweep([("of .25 standard deviations in year two", "25 standard deviations in year two"),
                    ("\u03b2 = .31 for the main effect overall", "31 for the main effect overall"),
                    ("of ,25 standard deviations in year two", "25 standard deviations in year two")], False)
        self.sweep([("in 2019. 500 students joined later on", "500 students joined later on"),
                    ("of .25 standard deviations in year two", ".25 standard deviations in year two")], True)

    def test_b_after_a_letter_plain_digit(self):
        self.sweep([("\u03c7\u00b2(3) = 12.4 for the full sample", "\u03c72(3) = 12.4 for the full sample"),
                    ("CO\u2082 emissions rose in every region", "co2 emissions rose in every region"),
                    ("the x\u00b2 test was significant overall", "x2 test was significant overall"),
                    ("gains of 10\u2076 points", "gains of 10^6 points"),
                    ("gains of 10\u2076 points", "gains of 10\u2076 points"),
                    ("gains of 10\u207b\u2076 points", "gains of 10^-6 points")], True)
        self.sweep([("R\u00b2 = .25 in the final model", "R = .25 in the final model"),
                    ("gains of 10\u2076 points", "gains of 10 points"),
                    ("gains of 10\u2076 points", "gains of 106 points")], False)

    def test_b_elsewhere_becomes_a_space(self):
        self.assertEqual(evidence.normalise("a \u00b9b"), "a b")
        self.assertEqual(evidence.normalise("(\u00b2)"), "( )")
        self.assertEqual(evidence.normalise("10\u2076 R\u00b2 5+\u00b2"), "10^6 r2 5+^2")

    def test_b_footnote_marker_hint(self):
        self.paper(pages=["family firms\u00b9 outperform others in every sample"])
        self.quotes(["Q1", "10.1/aaa", "1", "family firms outperform others in every sample", ""])
        self.assertEqual(len(self.check()), 1)
        self.assertIn("firms1", self.text())

    def test_c_thin_space_thousands(self):
        for sp in ("\u2009", "\u202f", "\u00a0"):
            self.sweep([("12%s500 students reported higher anxiety" % sp, "500 students reported higher anxiety")], False)
            self.sweep([("12%s500 students reported higher anxiety" % sp, "12,500 students reported higher anxiety")], True)
        self.assertEqual(evidence.normalise("12 500"), "12 500")

    def test_d_line_end_hyphen_before_digit(self):
        self.sweep([("COVID-\n19 cases rose sharply in spring", "19 cases rose sharply in spring"),
                    ("pre-\n1990 data were excluded from analysis", "1990 data were excluded from analysis")], False)
        self.sweep([("COVID-\n19 cases rose sharply in spring", "covid-19 cases rose sharply in spring"),
                    ("pre-\n1990 data were excluded from analysis", "pre-1990 data were excluded from analysis")], True)


class MatrixIncludedTest(Base):
    def verify(self):
        return citecheck.verify_matrix(os.path.join(self.dir, "matrix.csv"), library.by_doi(library.load()), set())

    def test_matrix_doi_must_be_included(self):
        self.paper(doi="10.1/aaa")
        self.paper(doi="10.1/bbb", included=False)
        ps = self.verify()
        self.assertEqual(len(ps), 1)
        self.assertIn("10.1/bbb", ps[0].what)
        self.assertIn("include", ps[0].what + ps[0].why)

    def test_included_matrix_is_clean(self):
        self.paper(doi="10.1/aaa")
        self.assertEqual(self.verify(), [])

    def test_evidence_from_none_is_allowed_and_bad_values_name_it(self):
        # real run 2: a paper included on its title, with no abstract and no full text, has no text to cite
        self.paper(doi="10.1/aaa", evidence_from="none")
        self.assertEqual(self.verify(), [])
        self.paper(doi="10.1/bbb", evidence_from="title")
        ps = self.verify()
        self.assertEqual(len(ps), 1)
        self.assertIn("abstract, full-text or none", ps[0].fix)

    def test_legacy_run_without_screening_csv_is_skipped(self):
        self.paper(doi="10.1/aaa", included=False)
        os.remove(os.path.join(self.dir, "screening.csv"))
        self.assertEqual(self.verify(), [])


class AttachedFullTextTest(Base):
    """R13: a PDF that corpus scan attached to a search-origin row is checked exactly as a corpus paper's text."""

    def scan(self, pages):
        with open(os.path.join(self.dir, "sources", "paper.pdf"), "wb") as f:
            f.write(b"%PDF-1.4 the user's copy")
        with mock.patch.object(corpus.pdf, "extract", return_value=pages), \
                contextlib.redirect_stdout(io.StringIO()):
            corpus.scan("my-paper")

    def quotes_check(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["quotes", "check", "my-paper"])
        return code, out.getvalue() + err.getvalue()

    def test_full_text_quote_of_an_attached_search_paper_is_checked(self):
        self.paper(doi="10.1234/aaa", evidence_from="full-text")
        rows = screening.load("my-paper")
        self.scan(["T\ndoi: 10.1234/aaa", "He wrote: %s. Next." % SENT])  # title T confirms the page-1 DOI
        self.assertEqual(screening.load("my-paper"), rows)
        self.assertEqual(rows[0]["origin"], "search")
        self.quotes(["Q1", "10.1234/aaa", "2", SENT, "claim"])
        self.assertEqual(self.quotes_check(), (0, "quotes ok: 1 quote in my-paper found in the stored source text\n"))
        self.quotes(["Q1", "10.1234/aaa", "2", SENT2, "claim"])
        code, out = self.quotes_check()
        self.assertEqual(code, 1)
        self.assertIn("does not appear in pages 2 of 10.1234/aaa", out)


if __name__ == "__main__":
    unittest.main()
