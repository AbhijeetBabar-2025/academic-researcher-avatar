"""ara recheck: every included reference re-fetched from Crossref (and abstracts from OpenAlex) at approval (N-C1)."""
import contextlib
import io
import json
import os
import tempfile
import unittest
import urllib.error
from unittest import mock

from ara import cli, library, paths, verify_live
from tests.py.test_gate_research import ABS_A, ABS_B, make_run


def crossref_msg(doi, title, journal, volume, issue, page, year, authors, **extra):
    m = {"DOI": doi, "type": "journal-article", "title": [title], "container-title": [journal], "volume": volume,
         "issue": issue, "page": page, "issued": {"date-parts": [[year]]},
         "author": [{"given": g, "family": f} for g, f in authors]}
    m.update(extra)
    return {"message": m}


def inverted(text):
    inv = {}
    for i, w in enumerate(text.split()):
        inv.setdefault(w, []).append(i)
    return {"abstract_inverted_index": inv}


def fixtures():
    """Live answers that match make_run()'s library (RECS) and stored abstracts."""
    return {
        "crossref:10.1234/aaa": crossref_msg("10.1234/aaa", "Remote work and satisfaction", "Work Journal", "1", "2",
                                             "1-10", 2020, [("Ann", "Smith")]),
        "crossref:10.1234/bbb": crossref_msg("10.1234/bbb", "Isolation and wellbeing", "Health Review", "3", "4",
                                             "11-20", 2021, [("Bo", "Jones")]),
        "openalex:work:10.1234/aaa": inverted(ABS_A),
        "openalex:work:10.1234/bbb": inverted(ABS_B),
    }


class RecheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.fx = os.path.join(self.tmp.name, "fx.json")
        p = mock.patch.dict(os.environ, {"ARA_WORKSPACE": os.path.join(self.tmp.name, "ws"), "ARA_FIXTURES": self.fx})
        p.start()
        self.addCleanup(p.stop)
        os.makedirs(os.environ["ARA_WORKSPACE"])
        self.d = make_run()
        self.answers(fixtures())

    def answers(self, data):
        with open(self.fx, "w", encoding="utf-8") as f:
            json.dump(data, f)

    def edit_record(self, doi, **changes):
        lib = library.by_doi(library.load())
        lib[doi].update(changes)
        library.save(lib)

    def whats(self):
        return [p.what for p in verify_live.recheck("my-paper")]

    def test_matching_records_pass(self):
        self.assertEqual(self.whats(), [])

    def test_edited_title_fails_and_names_the_field(self):
        self.edit_record("10.1234/aaa", title="Remote work and great satisfaction")
        w = self.whats()
        self.assertEqual(len(w), 1, w)
        self.assertIn("10.1234/aaa", w[0])
        self.assertIn("title", w[0])

    def test_edited_author_fails(self):
        self.edit_record("10.1234/bbb", authors=[{"given": "Bo", "family": "James"}])
        w = self.whats()
        self.assertEqual(len(w), 1, w)
        self.assertIn("authors", w[0])
        self.assertIn("10.1234/bbb", w[0])

    def test_added_author_fails(self):
        self.edit_record("10.1234/aaa", authors=[{"given": "Ann", "family": "Smith"}, {"given": "Al", "family": "Ng"}])
        self.assertTrue(any("authors" in w for w in self.whats()))

    def test_each_compared_field_is_named(self):
        for field, value in (("type", "book-chapter"), ("journal", "Other Journal"), ("volume", "9"), ("issue", "9"),
                             ("pages", "1-99"), ("year", 1999), ("retracted", True)):
            with self.subTest(field=field):
                self.edit_record("10.1234/aaa", **{field: value})
                w = self.whats()
                self.assertEqual(len(w), 1, w)
                self.assertIn(field, w[0])
                self.edit_record("10.1234/aaa", **{field: dict(type="journal-article", journal="Work Journal",
                                                               volume="1", issue="2", pages="1-10", year=2020,
                                                               retracted=False)[field]})

    def test_crossref_retraction_fails_a_record_that_says_not_retracted(self):
        fx = fixtures()
        fx["crossref:10.1234/aaa"]["message"]["updated-by"] = [{"type": "retraction", "DOI": "10.1234/notice"}]
        self.answers(fx)
        w = self.whats()
        self.assertEqual(len(w), 1, w)
        self.assertIn("retracted", w[0])

    def test_changed_abstract_fails(self):
        with open(library.abstract_path("10.1234/aaa"), "w", encoding="utf-8") as f:
            f.write(ABS_A.replace("higher", "much higher") + "\n")
        w = self.whats()
        self.assertEqual(len(w), 1, w)
        self.assertIn("abstract", w[0])
        self.assertIn("10.1234/aaa", w[0])

    def test_missing_abstract_fails(self):
        os.remove(library.abstract_path("10.1234/bbb"))
        self.assertTrue(any("abstract" in w and "10.1234/bbb" in w for w in self.whats()))

    def test_abstract_only_checked_for_abstract_evidence(self):
        import csv
        path = os.path.join(self.d, "matrix.csv")
        with open(path, encoding="utf-8", newline="") as f:
            rows = list(csv.DictReader(f))
            cols = list(rows[0])
        rows[1]["evidence_from"] = "full-text"
        with open(path, "w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
        fx = fixtures()
        del fx["openalex:work:10.1234/bbb"]  # would be "no fixture" if it were fetched
        self.answers(fx)
        self.assertEqual(self.whats(), [])

    def test_crossref_abstract_also_accepted(self):
        """ara add stores Crossref's abstract when no search stored one first; it is an API answer too."""
        fx = fixtures()
        fx["crossref:10.1234/aaa"]["message"]["abstract"] = "<jats:p>" + ABS_A + "</jats:p>"
        fx["openalex:work:10.1234/aaa"] = inverted("A different abstract wording from OpenAlex for the same paper")
        self.answers(fx)
        self.assertEqual(self.whats(), [])

    def test_normalised_differences_are_not_flagged(self):
        fx = fixtures()
        fx["crossref:10.1234/aaa"] = crossref_msg("10.1234/aaa", "REMOTE  work and\nSatisfaction", "work  journal",
                                                  "1", "2", "1–10", 2020, [("A.", "Smith")])
        self.answers(fx)
        self.assertEqual(self.whats(), [])

    def test_title_override_is_not_flagged(self):
        self.edit_record("10.1234/aaa", title_override="Remote Work and Satisfaction")
        self.assertEqual(self.whats(), [])

    def test_doi_crossref_does_not_know_fails(self):
        fx = fixtures()
        fx["crossref:10.1234/aaa"] = None
        self.answers(fx)
        w = self.whats()
        self.assertEqual(len(w), 1, w)
        self.assertIn("not in Crossref", w[0])

    def test_included_doi_missing_from_library_fails(self):
        lib = library.load()
        library.save([r for r in lib if r["doi"] != "10.1234/bbb"])
        self.assertTrue(any("10.1234/bbb" in w and "library" in w for w in self.whats()))

    def test_network_error_fails_closed(self):
        os.environ.pop("ARA_FIXTURES")
        with mock.patch("ara.adapters.http.urllib.request.urlopen", side_effect=urllib.error.URLError("offline")), \
                mock.patch("ara.adapters.http.time.sleep"):
            ps = verify_live.recheck("my-paper")
        self.assertTrue(ps)
        self.assertTrue(any("could not recheck" in p.what for p in ps), [p.what for p in ps])
        self.assertTrue(all("skip" not in p.fix or "no way to skip" in p.fix for p in ps))

    def test_recheck_writes_nothing(self):
        before = {}
        for base, _, files in os.walk(paths.workspace()):
            for n in files:
                p = os.path.join(base, n)
                before[p] = os.stat(p).st_mtime_ns
        self.edit_record("10.1234/aaa", title="Forged")
        before[paths.library_path()] = os.stat(paths.library_path()).st_mtime_ns
        verify_live.recheck("my-paper")
        after = {}
        for base, _, files in os.walk(paths.workspace()):
            for n in files:
                p = os.path.join(base, n)
                after[p] = os.stat(p).st_mtime_ns
        self.assertEqual(before, after)

    def test_cli_recheck_exit_codes(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(cli.main(["recheck", "my-paper"]), 0)
        self.assertIn("2", out.getvalue())
        self.edit_record("10.1234/aaa", title="Forged")
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            self.assertEqual(cli.main(["recheck", "my-paper"]), 1)
        self.assertIn("WHAT:", err.getvalue())
        self.assertIn("FIX:", err.getvalue())


class NormaliseTest(unittest.TestCase):
    def test_authors_by_family_and_initials(self):
        a = verify_live.norm_authors([{"family": "Smith", "given": "Ann Marie"}, {"name": "WHO Group"}])
        self.assertEqual(a, [("smith", "am"), ("who group", "")])
        self.assertEqual(verify_live.norm_authors([{"family": "Lee", "given": "Joo-Heon"}]),
                         verify_live.norm_authors([{"family": "LEE", "given": "J.-H."}]))

    def test_pages_dash(self):
        self.assertEqual(verify_live.norm_pages("12–20"), verify_live.norm_pages("12-20"))
        self.assertNotEqual(verify_live.norm_pages("12-21"), verify_live.norm_pages("12-20"))


if __name__ == "__main__":
    unittest.main()
