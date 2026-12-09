import contextlib
import csv
import io
import json
import os
import tempfile
import unittest
from unittest import mock

from ara import cli, library, paths, run, screening
from ara.util import Problem


def work(doi, title, year=2020, wtype="article", source="journal", retracted=False):
    w = {"doi": "https://doi.org/" + doi if doi else None, "title": title, "publication_year": year,
         "type": wtype, "is_retracted": retracted, "authorships": [],
         "primary_location": {"source": {"display_name": "J", "type": source}},
         "abstract_inverted_index": {"Hello": [0], "world": [1]}}
    return w


class ScreeningTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {"ARA_WORKSPACE": self.tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        run.new("my-paper", {"topic": "family firms", "year_from": 2015, "year_to": 2024})
        self.fx = os.path.join(self.tmp.name, "fx.json")
        self.set_fixture("family firms", [work("10.1/aaa", "Alpha study"), work("10.1/bbb", "Beta study")])
        os.environ["ARA_FIXTURES"] = self.fx

    def set_fixture(self, phrase, works, key=None):
        try:
            with open(self.fx, encoding="utf-8") as f:
                data = json.load(f)
        except IOError:
            data = {}
        data[key or "openalex:search:" + phrase] = {"meta": {"count": len(works)}, "results": works}
        with open(self.fx, "w", encoding="utf-8") as f:
            json.dump(data, f)

    def search(self, phrase="family firms", qid="Q1", *extra):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["search", phrase, "--run", "my-paper", "--qid", qid] + list(extra))
        return code, out.getvalue()

    def rows(self):
        with open(os.path.join(paths.run_dir("my-paper"), "screening.csv"), encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))

    def decide(self, fn):
        rows = self.rows()
        for r in rows:
            fn(r)
        screening.save("my-paper", rows)

    def test_columns_and_raw_file(self):
        code, _ = self.search()
        self.assertEqual(code, 0)
        with open(os.path.join(paths.run_dir("my-paper"), "screening.csv"), encoding="utf-8") as f:
            self.assertEqual(f.readline().strip(), "doi,title,year,origin,query_id,decision,reason_code,note")
        rows = self.rows()
        self.assertEqual([r["doi"] for r in rows], ["10.1/aaa", "10.1/bbb"])
        self.assertEqual(rows[0]["origin"], "search")
        self.assertEqual(rows[0]["query_id"], "Q1")
        self.assertEqual((rows[0]["decision"], rows[0]["reason_code"]), ("", ""))
        raw = os.path.join(paths.run_dir("my-paper"), "raw", "Q1-1.json")
        self.assertTrue(os.path.isfile(raw))
        self.search()
        self.assertTrue(os.path.isfile(os.path.join(paths.run_dir("my-paper"), "raw", "Q1-2.json")))
        self.search(qid="Q2")
        self.assertTrue(os.path.isfile(os.path.join(paths.run_dir("my-paper"), "raw", "Q2-1.json")))

    def test_second_identical_search_adds_nothing(self):
        self.search()
        before = self.rows()
        code, out = self.search()
        self.assertEqual(code, 0)
        self.assertEqual(self.rows(), before)
        self.assertEqual(len(before), 2)
        self.assertIn("0 new", out)

    def test_doi_variants_are_one_row(self):
        self.set_fixture("family firms", [work("10.1/AAA", "Alpha study"),
                                          work("10.1/aaa", "Alpha study")])
        self.search()
        rows = self.rows()
        self.assertEqual([r["decision"] for r in rows], ["", "duplicate"])
        self.assertEqual({r["doi"] for r in rows}, {"10.1/aaa"})
        self.search()
        self.assertEqual(len(self.rows()), 2)

    def test_other_query_same_paper_is_duplicate_row(self):
        self.search()
        self.set_fixture("other", [work("https://doi.org/10.1/AAA", "Alpha study")], None)
        self.search("other", "Q2")
        rows = self.rows()
        self.assertEqual(len(rows), 3)
        self.assertEqual((rows[2]["decision"], rows[2]["reason_code"], rows[2]["query_id"]),
                         ("duplicate", "DUPLICATE", "Q2"))
        self.assertIn("10.1/aaa", rows[2]["note"])
        self.search("other", "Q2")
        self.assertEqual(len(self.rows()), 3)

    def test_duplicate_by_normalised_title(self):
        self.set_fixture("family firms", [work("10.1/aaa", "Alpha: Study!"), work("10.1/ccc", "alpha   study")])
        self.search()
        rows = self.rows()
        self.assertEqual(rows[1]["reason_code"], "DUPLICATE")
        self.assertIn("10.1/aaa", rows[1]["note"])

    def test_auto_exclusions(self):
        self.set_fixture("family firms", [
            work(None, "No doi paper"),
            work("10.1/old", "Old paper", year=2001),
            work("10.1/ret", "Retracted paper", retracted=True),
            work("10.1/book", "A book", wtype="book"),
            work("10.1/conf", "A conference", source="conference"),
            work("10.1/ok", "Fine paper"),
        ])
        self.search()
        got = {r["title"]: (r["decision"], r["reason_code"]) for r in self.rows()}
        self.assertEqual(got["No doi paper"], ("exclude", "NO_DOI"))
        self.assertEqual(got["Old paper"], ("exclude", "OUT_OF_RANGE"))
        self.assertEqual(got["Retracted paper"], ("exclude", "RETRACTED"))
        self.assertEqual(got["A book"], ("exclude", "NOT_PEER_REVIEWED_VENUE"))
        self.assertEqual(got["A conference"], ("exclude", "NOT_PEER_REVIEWED_VENUE"))
        self.assertEqual(got["Fine paper"], ("", ""))

    def test_year_window_defaults_to_run_and_openalex_filter(self):
        calls = []
        real = cli.openalex.search

        def spy(q, yf, yt, limit):
            calls.append((yf, yt))
            return real(q, yf, yt, limit)
        with mock.patch.object(cli.openalex, "search", spy):
            self.search()
            self.search("family firms", "Q3", "--from", "2019")
        self.assertEqual(calls, [(2015, 2024), (2019, 2024)])
        filters, _ = cli.openalex.search("family firms", 2015, 2024, 5)
        self.assertIn("title_and_abstract.search:family firms", filters)
        self.assertIn("is_retracted:false", filters)

    def test_qid_validation(self):
        for argv in (["search", "x", "--run", "my-paper"], ["search", "x", "--run", "my-paper", "--qid", "q1"],
                     ["search", "x", "--run", "my-paper", "--qid", "Q"], ["search", "x", "--qid", "Q1"]):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
                cli.main(argv)
            self.assertEqual(cm.exception.code, 2, argv)

    def prisma_cli(self):
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = cli.main(["prisma", "my-paper"])
        return code, err.getvalue()

    def test_prisma_equals_screening(self):
        self.set_fixture("family firms", [work("10.1/aaa", "Alpha study"), work("10.1/AAA", "Alpha study"),
                                          work("10.1/bbb", "Beta study"), work("10.1/old", "Old", year=1990),
                                          work("10.1/ccc", "Gamma study")])
        self.search()
        self.set_fixture("two", [work("10.1/bbb", "Beta study"), work("10.1/ddd", "Delta study")])
        self.search("two", "Q2")
        self.search("two", "Q2")
        self.search()
        library.save([{"doi": d, "title": d, "authors": [], "year": 2020} for d in ("10.1/aaa", "10.1/bbb")])

        def fn(r):
            if r["decision"] == "":
                if r["doi"] in ("10.1/aaa", "10.1/bbb"):
                    r["decision"] = "include"
                elif r["doi"] == "10.1/ccc":
                    r["decision"], r["reason_code"] = "exclude", "OTHER"
                    r["note"] = "not about firms"
                else:
                    r["decision"], r["reason_code"] = "exclude", "OFF_TOPIC"
        self.decide(fn)
        rows = self.rows()
        self.assertEqual(len(rows), 7)
        code, _ = self.prisma_cli()
        self.assertEqual(code, 0)
        p = os.path.join(paths.run_dir("my-paper"), "prisma.json")
        with open(p, encoding="utf-8") as f:
            text = f.read()
        self.assertTrue(text.endswith("}\n"))
        self.assertIn('\n  "identified"', text)
        d = json.loads(text)
        self.assertEqual(d["identified"], {"search": 7, "corpus": 0})
        self.assertEqual(d["duplicates_removed"], 2)
        self.assertEqual(d["screened"], 5)
        self.assertEqual(d["excluded_by_reason"], {"OFF_TOPIC": 1, "OTHER": 1, "OUT_OF_RANGE": 1})
        self.assertEqual(d["included"], 2)
        self.assertEqual(d["screened"], d["identified"]["search"] + d["identified"]["corpus"] - d["duplicates_removed"])
        self.assertEqual(d["screened"], d["included"] + sum(d["excluded_by_reason"].values()))
        self.assertEqual(d["identified"]["search"], len(rows))
        self.assertEqual(d["included"], sum(1 for r in rows if r["decision"] == "include"))

    def test_undecided_row_fails_naming_doi_and_writes_nothing(self):
        self.search()
        code, err = self.prisma_cli()
        self.assertEqual(code, 1)
        self.assertIn("10.1/aaa", err)
        self.assertIn("10.1/bbb", err)
        self.assertFalse(os.path.exists(os.path.join(paths.run_dir("my-paper"), "prisma.json")))

    def test_other_without_note_fails(self):
        self.search()
        library.save([{"doi": "10.1/bbb", "title": "b", "authors": [], "year": 2020}])

        def fn(r):
            if r["doi"] == "10.1/aaa":
                r["decision"], r["reason_code"] = "exclude", "OTHER"
            else:
                r["decision"] = "include"
        self.decide(fn)
        with self.assertRaises(Problem) as cm:
            screening.prisma("my-paper")
        self.assertIn("10.1/aaa", cm.exception.what + cm.exception.why)

    def test_bad_decisions_all_listed(self):
        self.set_fixture("family firms", [work("10.1/aaa", "A"), work("10.1/bbb", "B"),
                                          work("10.1/ccc", "C"), work("10.1/ddd", "D")])
        self.search()
        rows = self.rows()
        rows[0]["decision"] = "maybe"
        rows[1]["decision"], rows[1]["reason_code"] = "exclude", "BOGUS"
        rows[2]["decision"] = "exclude"
        rows[3]["decision"] = "include"
        screening.save("my-paper", rows)
        with self.assertRaises(Problem) as cm:
            screening.prisma("my-paper")
        msg = cm.exception.what + "\n" + cm.exception.why
        for d in ("10.1/aaa", "10.1/bbb", "10.1/ccc", "10.1/ddd"):
            self.assertIn(d, msg)
        self.assertFalse(os.path.exists(os.path.join(paths.run_dir("my-paper"), "prisma.json")))

    def test_include_must_be_in_library(self):
        self.search()
        self.decide(lambda r: r.update(decision="include"))
        library.save([{"doi": "10.1/aaa", "title": "a", "authors": [], "year": 2020}])
        with self.assertRaises(Problem) as cm:
            screening.prisma("my-paper")
        self.assertIn("10.1/bbb", cm.exception.what + cm.exception.why)
        self.assertNotIn("10.1/aaa", cm.exception.what + cm.exception.why)

    def test_save_never_writes_a_bare_carriage_return_unquoted(self):
        self.search()
        rows = self.rows()
        rows[0]["title"] = "Alpha\rstudy"
        rows[1]["note"] = "one\r\ntwo"
        screening.save("my-paper", rows)
        back = screening.load("my-paper")
        self.assertEqual(len(back), 2)
        self.assertEqual([r["doi"] for r in back], ["10.1/aaa", "10.1/bbb"])
        self.assertNotIn("\r", "".join(r["title"] + r["note"] for r in back))
        self.assertEqual(back[0]["title"].split(), ["Alpha", "study"])

    def test_corpus_rows_counted(self):
        screening.save("my-paper", [{"doi": "10.1/aaa", "title": "A", "year": "2020", "origin": "corpus",
                                     "query_id": "", "decision": "exclude", "reason_code": "NO_ACCESS", "note": ""}])
        d = screening.prisma("my-paper")
        self.assertEqual(d["identified"], {"search": 0, "corpus": 1})
        self.assertEqual(d["screened"], 1)

    # minors: search --out may only write under library/raw/ or a run's raw/
    def search_out(self, out):
        o, e = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
            code = cli.main(["search", "family firms", "--out", out])
        return code, e.getvalue()

    def test_search_out_allows_library_raw_and_run_raw(self):
        for rel in ("library/raw/x.json", "runs/my-paper/raw/x.json"):
            code, err = self.search_out(os.path.join(paths.workspace(), rel))
            self.assertEqual(code, 0, err)
            self.assertTrue(os.path.isfile(os.path.join(paths.workspace(), rel)))

    def test_search_out_refuses_existing_raw(self):
        ws = paths.workspace()
        for rel in ("runs/my-paper/raw/Q1-1.json", "library/raw/a.json"):
            path = os.path.join(ws, rel)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(b"keep me\n")
            code, err = self.search_out(path)
            self.assertEqual(code, 1, rel)
            self.assertIn("already exists", err)
            self.assertIn("--run <slug> --qid Qn", err)
            with open(path, "rb") as f:
                self.assertEqual(f.read(), b"keep me\n", rel)

    def test_search_out_refuses_protected_run_files(self):
        ws = paths.workspace()
        for rel in ("runs/my-paper/cost.jsonl", "runs/my-paper/approvals/finalize.json",
                    "runs/my-paper/response-final.json", "runs/my-paper/raw/../run.json"):
            path = os.path.join(ws, rel)
            existed = os.path.exists(path)
            before = None
            if existed:
                with open(path, "rb") as f:
                    before = f.read()
            code, err = self.search_out(path)
            self.assertEqual(code, 1, rel)
            self.assertEqual(os.path.exists(path), existed, rel)
            if existed:
                with open(path, "rb") as f:
                    self.assertEqual(f.read(), before, rel)

    def test_search_out_refuses_file_created_during_search(self):
        from ara.adapters import openalex
        path = os.path.join(paths.workspace(), "library", "raw", "race.json")
        real_search = openalex.search

        def racing(*a, **k):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "wb") as f:
                f.write(b"planted\n")
            return real_search(*a, **k)

        with mock.patch.object(openalex, "search", racing):
            code, err = self.search_out(path)
        self.assertEqual(code, 1, err)
        self.assertIn("already exists", err)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), b"planted\n")

    def test_search_out_refuses_other_places(self):
        ws = paths.workspace()
        os.makedirs(os.path.join(ws, "library", "raw"), exist_ok=True)
        os.symlink(self.tmp.name, os.path.join(ws, "library", "raw", "link"))
        for out in (os.path.join(ws, "library", "refs.json"), os.path.join(ws, "runs", "my-paper", "run.json"),
                    os.path.join(ws, "library", "raw", "..", "refs.json"),
                    os.path.join(ws, "library", "raw", "link", "x.json"), os.path.join(ws, "..", "evil.json"),
                    "evil.json"):
            before = os.path.exists(out)
            code, err = self.search_out(out)
            self.assertEqual(code, 1, out)
            self.assertIn("WHAT:", err)
            self.assertIn("library/raw/", err)
            self.assertEqual(os.path.exists(out), before, out)


if __name__ == "__main__":
    unittest.main()
