import contextlib
import hashlib
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from ara import cli, corpus, library, paths, run, screening
from ara.adapters import pdf
from ara.util import Problem
from tests.fixtures import make_pdfs

FIX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "fixtures", "pdf")


def _have_pypdf():
    try:
        r = subprocess.run([pdf.python_exe(), "-c", "import pypdf"], capture_output=True, timeout=30)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


HAVE_PYPDF = _have_pypdf()
needs_pypdf = unittest.skipUnless(HAVE_PYPDF, "pypdf is not installed: python3 -m venv .venv && "
                                  ".venv/bin/pip install --require-hashes -r requirements.txt")


class PdfAdapterTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def reason(self, path, **kw):
        with self.assertRaises(Problem) as cm:
            pdf.extract(path, **kw)
        return cm.exception.reason

    @needs_pypdf
    def test_text_pdf_returns_one_string_per_page(self):
        pages = pdf.extract(os.path.join(FIX, "text.pdf"))
        self.assertEqual(len(pages), 2)
        self.assertIn("doi: 10.5555/corpus-1", pages[0])
        self.assertIn("Family firms keep control across generations.", pages[0])
        self.assertIn("Succession planning reduces conflict", pages[1])

    @needs_pypdf
    def test_scan_without_text_is_scan_no_text(self):
        self.assertEqual(self.reason(os.path.join(FIX, "scan.pdf")), "SCAN_NO_TEXT")

    @needs_pypdf
    def test_encrypted_pdf_is_encrypted(self):
        self.assertEqual(self.reason(os.path.join(FIX, "encrypted.pdf")), "ENCRYPTED")

    @needs_pypdf
    def test_301_pages_is_too_many_pages(self):
        p = os.path.join(self.tmp.name, "long.pdf")
        with open(p, "wb") as f:
            f.write(make_pdfs.build_pdf(["page %d" % i for i in range(301)]))
        self.assertEqual(self.reason(p), "TOO_MANY_PAGES")
        self.assertEqual(len(pdf.extract(p, max_pages=301)), 301)

    @needs_pypdf
    def test_garbage_file_is_unreadable_not_a_crash(self):
        p = os.path.join(self.tmp.name, "bad.pdf")
        with open(p, "wb") as f:
            f.write(b"this is not a pdf")
        self.assertEqual(self.reason(p), "UNREADABLE")

    def test_over_50_mb_is_too_large_without_starting_a_worker(self):
        p = os.path.join(self.tmp.name, "big.pdf")
        with open(p, "wb") as f:
            f.truncate(50 * 1024 * 1024 + 1)
        with mock.patch("subprocess.run", side_effect=AssertionError("worker started")):
            self.assertEqual(self.reason(p), "TOO_LARGE")

    def test_timeout_is_timeout(self):
        with mock.patch("subprocess.run", side_effect=subprocess.TimeoutExpired("w", 1)) as m:
            self.assertEqual(self.reason(os.path.join(FIX, "text.pdf"), timeout=7), "TIMEOUT")
        self.assertEqual(m.call_args[1]["timeout"], 7)

    def test_missing_pypdf_names_the_install_command(self):
        out = '{"status": "error", "reason": "PYPDF_MISSING"}'
        done = subprocess.CompletedProcess([], 0, stdout=out, stderr="")
        with mock.patch("subprocess.run", return_value=done):
            with self.assertRaises(Problem) as cm:
                pdf.extract(os.path.join(FIX, "text.pdf"))
        self.assertEqual(cm.exception.reason, "PYPDF_MISSING")
        self.assertIn("python3 -m venv .venv && .venv/bin/pip install --require-hashes -r requirements.txt",
                      cm.exception.fix)

    def test_worker_python_prefers_the_repo_venv(self):
        venv = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(pdf.__file__))), "..", ".venv",
                            "bin", "python")
        with mock.patch("os.path.exists", return_value=True):
            self.assertTrue(pdf.python_exe().endswith(os.path.join(".venv", "bin", "python")), venv)
        with mock.patch("os.path.exists", return_value=False):
            import sys
            self.assertEqual(pdf.python_exe(), sys.executable)


class CorpusScanTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {"ARA_WORKSPACE": self.tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        run.new("my-paper", {"topic": "family firms"})
        self.src = os.path.join(paths.run_dir("my-paper"), "sources")
        os.makedirs(self.src, exist_ok=True)

    def drop(self, name, fixture=None):
        shutil.copy(os.path.join(FIX, fixture or name), os.path.join(self.src, name))

    def scan(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["corpus", "scan", "my-paper"])
        self.err = err.getvalue()
        return code, out.getvalue()

    def rows(self):
        return screening.load("my-paper")

    @needs_pypdf
    def test_text_pdf_saves_text_and_records_a_corpus_row(self):
        self.drop("text.pdf")
        code, _ = self.scan()
        self.assertEqual(code, 0)
        with open(os.path.join(self.src, "10-5555-corpus-1.txt"), encoding="utf-8") as f:
            text = f.read()
        pages = text.split("\f")
        self.assertEqual(len(pages), 2)
        self.assertIn("Family firms keep control", pages[0])
        self.assertIn("Succession planning", pages[1])
        (row,) = self.rows()
        self.assertEqual((row["doi"], row["origin"], row["decision"]), ("10.5555/corpus-1", "corpus", ""))
        self.assertEqual(row["title"], "text.pdf")

    @needs_pypdf
    def test_pdf_itself_is_never_modified(self):
        self.drop("text.pdf")
        p = os.path.join(self.src, "text.pdf")
        with open(p, "rb") as f:
            before = f.read()
        self.scan()
        with open(p, "rb") as f:
            self.assertEqual(f.read(), before)

    @needs_pypdf
    def test_unusable_pdfs_each_get_an_exclude_other_row(self):
        self.drop("scan.pdf")
        self.drop("encrypted.pdf")
        with open(os.path.join(self.src, "broken.pdf"), "wb") as f:
            f.write(b"not a pdf")
        code, _ = self.scan()
        self.assertEqual(code, 0)
        notes = {r["note"].split(";")[0]: r for r in self.rows()}
        self.assertEqual(set(notes), {"SCAN_NO_TEXT", "ENCRYPTED", "UNREADABLE"})
        for r in notes.values():
            self.assertEqual((r["origin"], r["decision"], r["reason_code"]), ("corpus", "exclude", "OTHER"))
        self.assertEqual(os.listdir(self.src).count("scan.txt"), 0)
        screening.prisma("my-paper")

    @needs_pypdf
    def test_text_without_doi_is_excluded_no_doi_and_text_is_kept(self):
        self.drop("nodoi.pdf")
        self.scan()
        (row,) = self.rows()
        self.assertEqual((row["origin"], row["decision"], row["reason_code"], row["title"]),
                         ("corpus", "exclude", "NO_DOI", "nodoi.pdf"))
        with open(os.path.join(self.src, "nodoi.txt"), encoding="utf-8") as f:
            self.assertIn("No identifier appears", f.read())

    @needs_pypdf
    def test_pdf_of_a_screened_paper_is_its_full_text_not_a_new_row(self):
        # R13: text.pdf's page 1 carries the DOI and the (short, so only confirming) title of a screened row
        screening.record("my-paper", "Q1", [{"doi": "10.5555/corpus-1", "title": "Corpus Paper One", "year": 2020}])
        before = self.rows()
        self.drop("text.pdf")
        _, out = self.scan()
        self.assertEqual(self.rows(), before)
        self.assertIn("text.pdf: full text for 10.5555/corpus-1", out)
        self.assertTrue(os.path.exists(os.path.join(self.src, "10-5555-corpus-1.txt")))

    @needs_pypdf
    def test_rescan_adds_no_rows_for_recorded_pdfs(self):
        self.drop("text.pdf")
        self.drop("scan.pdf")
        self.drop("nodoi.pdf")
        self.scan()
        n = len(self.rows())
        self.assertEqual(n, 3)
        _, out = self.scan()
        self.assertEqual(len(self.rows()), n)
        self.assertIn("0 new", out)
        shutil.copy(os.path.join(FIX, "nodoi.pdf"), os.path.join(self.src, "later.pdf"))
        self.scan()
        self.assertEqual(len(self.rows()), n + 1)

    @needs_pypdf
    def test_prisma_counts_corpus_identified(self):
        self.drop("text.pdf")
        self.drop("scan.pdf")
        self.scan()
        rows = self.rows()
        for r in rows:
            if not r["decision"]:
                r.update(decision="exclude", reason_code="OFF_TOPIC")
        screening.save("my-paper", rows)
        self.assertEqual(screening.prisma("my-paper")["identified"]["corpus"], 2)

    def test_unsafe_pdf_name_is_refused_with_a_row_and_no_files_written(self):
        with open(os.path.join(self.src, "a..b.pdf"), "wb") as f:
            f.write(b"x")
        with mock.patch("subprocess.run", side_effect=AssertionError("worker started")):
            self.scan()
        (row,) = self.rows()
        self.assertEqual((row["decision"], row["reason_code"]), ("exclude", "OTHER"))
        self.assertIn("UNSAFE_NAME", row["note"])
        self.assertEqual(sorted(os.listdir(self.src)), ["a..b.pdf"])

    def test_pypdf_missing_is_one_problem_and_no_rows(self):
        self.drop("text.pdf")
        self.drop("nodoi.pdf")
        out = '{"status": "error", "reason": "PYPDF_MISSING"}'
        with mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, stdout=out, stderr="")):
            code, _ = self.scan()
        self.assertEqual(code, 1)
        self.assertEqual(self.rows(), [])
        self.assertIn("python3 -m venv .venv && .venv/bin/pip install --require-hashes -r requirements.txt", self.err)

    @needs_pypdf
    def test_timeout_row_is_retried_and_replaced(self):
        self.drop("text.pdf")
        with mock.patch("ara.adapters.pdf.extract", side_effect=pdf.PdfProblem("TIMEOUT", "text.pdf")):
            self.scan()
        (row,) = self.rows()
        self.assertTrue(row["note"].startswith("TIMEOUT"))
        _, out = self.scan()
        (row,) = self.rows()
        self.assertEqual((row["doi"], row["decision"]), ("10.5555/corpus-1", ""))
        self.assertTrue(os.path.exists(os.path.join(self.src, "10-5555-corpus-1.txt")))

    @needs_pypdf
    def test_scan_prints_a_line_per_file(self):
        self.drop("scan.pdf")
        self.drop("encrypted.pdf")
        self.drop("text.pdf")
        self.drop("nodoi.pdf")
        _, out = self.scan()
        self.assertIn("scan.pdf: excluded (SCAN_NO_TEXT)", out)
        self.assertIn("encrypted.pdf: excluded (ENCRYPTED)", out)
        self.assertIn("nodoi.pdf: excluded (NO_DOI)", out)
        self.assertIn("text.pdf: 10.5555/corpus-1", out)

    @needs_pypdf
    def test_owner_password_only_pdf_extracts(self):
        self.drop("owner-only.pdf")
        self.scan()
        (row,) = self.rows()
        self.assertEqual((row["doi"], row["decision"]), ("10.5555/corpus-1", ""))
        self.assertEqual(len(pdf.extract(os.path.join(FIX, "owner-only.pdf"))), 2)

    @needs_pypdf
    def test_duplicate_pdf_keeps_the_first_text(self):
        self.drop("b-text.pdf", "text.pdf")
        with open(os.path.join(self.src, "a-other.pdf"), "wb") as f:
            f.write(make_pdfs.build_pdf(["doi: 10.5555/corpus-1\nA different paper entirely."]))
        self.scan()
        with open(os.path.join(self.src, "10-5555-corpus-1.txt"), encoding="utf-8") as f:
            self.assertIn("A different paper entirely", f.read())
        dup = [r for r in self.rows() if r["decision"] == "duplicate"]
        self.assertEqual([r["title"] for r in dup], ["b-text.pdf"])

    @needs_pypdf
    def test_existing_text_file_is_never_overwritten(self):
        self.drop("notes.pdf", "nodoi.pdf")
        mine = os.path.join(self.src, "notes.txt")
        with open(mine, "wb") as f:
            f.write(b"my own notes\n")
        _, out = self.scan()
        with open(mine, "rb") as f:
            self.assertEqual(f.read(), b"my own notes\n")
        self.assertIn("notes.txt already exists", out)
        self.assertEqual(sorted(os.listdir(self.src)), ["notes.pdf", "notes.txt"])

    # C2: sources/manifest.json binds each text file to its PDF
    def manifest(self):
        with open(os.path.join(self.src, "manifest.json"), encoding="utf-8") as f:
            return json.load(f)

    def fake_pdf(self, name, pages):
        with open(os.path.join(self.src, name), "wb") as f:
            f.write(b"%PDF-1.4 " + name.encode())
        return mock.patch.object(corpus.pdf, "extract", return_value=pages)

    def sha(self, name):
        with open(os.path.join(self.src, name), "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()

    def test_scan_records_the_manifest(self):
        with self.fake_pdf("a.pdf", ["doi: 10.5555/m-1 text"]):
            self.scan()
        self.assertEqual(self.manifest(), [{"pdf": "a.pdf", "pdf_sha256": self.sha("a.pdf"), "txt": "10-5555-m-1.txt",
                                            "txt_sha256": self.sha("10-5555-m-1.txt")}])

    def test_rescan_backfills_the_manifest_only_for_matching_text(self):
        self.fake_pdf("a.pdf", [])
        self.fake_pdf("b.pdf", [])
        two = mock.patch.object(corpus.pdf, "extract",
                                side_effect=lambda p: ["doi: 10.5555/m-%s text" % ("1" if p.endswith("a.pdf") else "2")])
        with two:
            self.scan()
        os.remove(os.path.join(self.src, "manifest.json"))  # a run scanned before manifests existed
        with open(os.path.join(self.src, "10-5555-m-2.txt"), "w", encoding="utf-8") as f:
            f.write("doi: 10.5555/m-2 a planted quote")
        with two:
            _, out = self.scan()
        self.assertEqual([e["pdf"] for e in self.manifest()], ["a.pdf"])
        self.assertIn("10-5555-m-2.txt differs from b.pdf", out)

    def test_planted_text_before_first_scan_is_not_trusted(self):
        with open(os.path.join(self.src, "10-5555-m-1.txt"), "w", encoding="utf-8") as f:
            f.write("doi: 10.5555/m-1 a planted quote")
        with self.fake_pdf("a.pdf", ["doi: 10.5555/m-1 text"]):
            _, out = self.scan()
        self.assertFalse(os.path.exists(os.path.join(self.src, "manifest.json")))
        self.assertIn("differs from a.pdf", out)

    def test_worker_runs_in_isolated_mode(self):
        out = '{"status": "ok", "pages": ["x"]}'
        with mock.patch("subprocess.run", return_value=subprocess.CompletedProcess([], 0, stdout=out, stderr="")) as m:
            pdf.extract(os.path.join(FIX, "text.pdf"))
        cmd = m.call_args[0][0]
        self.assertEqual(cmd[1], "-I")

    def test_missing_sources_folder_is_a_problem(self):
        shutil.rmtree(self.src)
        code, _ = self.scan()
        self.assertEqual(code, 1)

    # N-I4: a recorded PDF whose text file is gone is re-extracted by the next scan
    def test_rescan_recovers_a_recorded_pdf_whose_text_is_missing(self):
        with self.fake_pdf("a.pdf", ["doi: 10.5555/m-1 text"]):
            self.scan()
        os.remove(os.path.join(self.src, "10-5555-m-1.txt"))
        with self.fake_pdf("a.pdf", ["doi: 10.5555/m-1 text"]):
            code, out = self.scan()
        self.assertEqual(code, 0)
        self.assertEqual(len(self.rows()), 1)
        with open(os.path.join(self.src, "10-5555-m-1.txt"), encoding="utf-8") as f:
            self.assertEqual(f.read(), "doi: 10.5555/m-1 text")
        self.assertEqual([e["txt"] for e in self.manifest()], ["10-5555-m-1.txt"])
        self.assertEqual(self.manifest()[0]["txt_sha256"], self.sha("10-5555-m-1.txt"))
        self.assertIn("1 text files written", out)
        self.assertIn("10-5555-m-1.txt", out)

    def test_rescan_does_not_recover_text_for_a_duplicate_or_failed_pdf(self):
        with self.fake_pdf("a.pdf", ["doi: 10.5555/m-1 text"]):
            self.scan()
        with self.fake_pdf("b.pdf", ["doi: 10.5555/m-1 same paper"]):
            self.scan()
        self.fake_pdf("c.pdf", [])
        with mock.patch.object(corpus.pdf, "extract", side_effect=pdf.PdfProblem("SCAN_NO_TEXT", "c.pdf")):
            self.scan()
        before = sorted(os.listdir(self.src))
        self.scan()
        self.assertEqual(sorted(os.listdir(self.src)), before)

    def test_rescan_refuses_to_rebind_a_swapped_pdf(self):
        with self.fake_pdf("a.pdf", ["doi: 10.5555/m-1 text"]):
            self.scan()
        before = self.manifest()
        os.remove(os.path.join(self.src, "10-5555-m-1.txt"))
        with open(os.path.join(self.src, "a.pdf"), "wb") as f:
            f.write(b"%PDF-1.4 a different file")
        with mock.patch.object(corpus.pdf, "extract", return_value=["doi: 10.5555/m-1 planted quote"]):
            code, out = self.scan()
        self.assertEqual(code, 1)
        self.assertIn("changed since it was recorded", self.err)
        self.assertIn("corpus scan", self.err)
        self.assertFalse(os.path.exists(os.path.join(self.src, "10-5555-m-1.txt")))
        self.assertEqual(self.manifest(), before)

    def test_backfill_leaves_a_tampered_text_with_an_entry_alone(self):
        from ara import evidence
        with self.fake_pdf("a.pdf", ["doi: 10.5555/m-1 text"]):
            self.scan()
        txt = os.path.join(self.src, "10-5555-m-1.txt")
        with open(txt, "w", encoding="utf-8") as f:
            f.write("a planted quote")
        before = self.manifest()
        with self.fake_pdf("a.pdf", ["doi: 10.5555/m-1 text"]) as ex:
            _, out = self.scan()
            ex.assert_not_called()
        self.assertIn("0 text files written", out)
        with open(txt, encoding="utf-8") as f:
            self.assertEqual(f.read(), "a planted quote")
        self.assertEqual(self.manifest(), before)
        self.assertIn("changed after ara corpus scan wrote it",
                      evidence._source_problem("my-paper", "10-5555-m-1", txt).what)

    def test_missing_text_message_says_scan_rebuilds_it(self):
        from ara import evidence
        with self.fake_pdf("a.pdf", ["doi: 10.5555/m-1 text"]):
            self.scan()
        txt = os.path.join(self.src, "10-5555-m-1.txt")
        os.remove(txt)
        p = evidence._source_problem("my-paper", "10-5555-m-1", txt)
        t = "%s %s %s" % (p.what, p.why, p.fix)
        self.assertIn("is missing", p.what)
        self.assertIn("python3 -m ara corpus scan my-paper", p.fix)
        self.assertNotIn("changed after", t)
        self.assertNotIn("user deletes", t)


class AttachFullTextTest(unittest.TestCase):
    """R13, R14: a PDF of a paper already in screening.csv is full text for that row, found by its title first."""

    S1 = ("10.5555/s-1", "Remote work and employee wellbeing in small firms")
    S2 = ("10.5555/s-2", "Hybrid schedules and team trust across three countries")
    S3 = ("10.5555/s-3", "Mastering new technologies: Does it relate to teleworkers' (in)voluntariness and well-being?")

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.dict(os.environ, {"ARA_WORKSPACE": self.tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        run.new("my-paper", {"topic": "telework"})
        self.src = os.path.join(paths.run_dir("my-paper"), "sources")
        os.makedirs(self.src, exist_ok=True)
        self.pages = {}

    def screened(self, *papers, lib_titles=None):
        """Included search rows for (doi, title) papers, with library records (lib_titles: doi -> library title)."""
        screening.record("my-paper", "Q1", [{"doi": d, "title": t, "year": 2020} for d, t in papers])
        screening.save("my-paper", [dict(r, decision="include") for r in screening.load("my-paper")])
        library.save(list(library.load()) + [{"doi": d, "title": (lib_titles or {}).get(d, t)} for d, t in papers])

    def pdf(self, name, pages):
        with open(os.path.join(self.src, name), "wb") as f:
            f.write(b"%PDF-1.4 " + name.encode())
        self.pages[name] = pages

    def scan(self):
        out, err = io.StringIO(), io.StringIO()
        ex = mock.patch.object(corpus.pdf, "extract", side_effect=lambda p: list(self.pages[os.path.basename(p)]))
        with ex as m, contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(["corpus", "scan", "my-paper"])
        self.err, self.extracted = err.getvalue(), m.call_count
        self.assertEqual(code, 0, self.err)
        return out.getvalue()

    def csv_sha(self):
        with open(os.path.join(paths.run_dir("my-paper"), "screening.csv"), "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()

    def manifest(self):
        with open(os.path.join(self.src, "manifest.json"), encoding="utf-8") as f:
            return json.load(f)

    def text(self, txt):
        with open(os.path.join(self.src, txt), encoding="utf-8") as f:
            return f.read()

    def test_screened_paper_gets_text_and_manifest_entry_and_no_row(self):
        self.screened(self.S1)
        sha = self.csv_sha()
        self.pdf("a.pdf", [self.S1[1] + "\nby A. Author\ndoi: 10.5555/s-1", "Second page text."])
        out = self.scan()
        self.assertEqual(self.csv_sha(), sha)
        self.assertIn("a.pdf: full text for 10.5555/s-1", out)
        self.assertIn("0 new rows", out)
        self.assertEqual(self.text("10-5555-s-1.txt"), "\f".join(self.pages["a.pdf"]))
        (e,) = self.manifest()
        self.assertEqual((e["pdf"], e["txt"]), ("a.pdf", "10-5555-s-1.txt"))
        self.assertEqual(screening.load("my-paper")[0]["decision"], "include")
        screening.prisma("my-paper")

    def test_rescan_of_an_attached_pdf_is_idempotent_from_the_manifest(self):
        self.screened(self.S1)
        self.pdf("a.pdf", [self.S1[1]])
        self.scan()
        sha, man = self.csv_sha(), self.manifest()
        out = self.scan()
        self.assertEqual((self.csv_sha(), self.manifest()), (sha, man))
        self.assertEqual(self.extracted, 0)
        self.assertIn("0 new rows, 1 PDFs already recorded, 0 text files written", out)

    def test_attached_text_removed_is_written_again(self):
        self.screened(self.S1)
        self.pdf("a.pdf", [self.S1[1]])
        self.scan()
        os.remove(os.path.join(self.src, "10-5555-s-1.txt"))
        out = self.scan()
        self.assertEqual(self.text("10-5555-s-1.txt"), self.S1[1])
        self.assertIn("1 text files written", out)

    def test_title_beats_a_reference_list_doi(self):
        self.screened(self.S1, lib_titles={self.S1[0]: self.S1[1] + "."})
        rows = screening.load("my-paper")
        rows[0]["title"] = "Remote work"
        screening.save("my-paper", rows)
        self.pdf("a.pdf", [self.S1[1], "References\ndoi: 10.5465/annals.2017.0033"])
        out = self.scan()
        self.assertIn("a.pdf: full text for 10.5555/s-1", out)
        self.assertEqual(len(screening.load("my-paper")), 1)
        self.assertFalse(os.path.exists(os.path.join(self.src, "10-5465-annals-2017-0033.txt")))

    def test_doiless_manuscript_matches_the_library_title_across_lines(self):
        self.screened(self.S3)
        rows = screening.load("my-paper")
        rows[0]["title"] = "MASTERING NEW TECHNOLOGIES"  # too short to test, so only the library title can match
        screening.save("my-paper", rows)
        self.pdf("content.pdf", ["Author manuscript\nMastering new technologies: Does it relate to teleworkers’\n"
                                 "(in)voluntariness and well-\nbeing?", "body"])
        out = self.scan()
        self.assertIn("content.pdf: full text for 10.5555/s-3", out)
        self.assertFalse(os.path.exists(os.path.join(self.src, "content.txt")))
        self.assertEqual(len(screening.load("my-paper")), 1)

    def test_title_on_page_two_counts_but_not_on_page_three(self):
        self.screened(self.S1, self.S2)
        self.pdf("a.pdf", ["cover page", self.S1[1]])
        self.pdf("b.pdf", ["cover", "blank", self.S2[1]])
        out = self.scan()
        self.assertIn("a.pdf: full text for 10.5555/s-1", out)
        self.assertIn("b.pdf: excluded (NO_DOI)", out)

    def test_several_title_matches_attach_nothing(self):
        self.screened(self.S1, self.S2)
        sha = self.csv_sha()
        self.pdf("a.pdf", [self.S1[1] + "\n" + self.S2[1] + "\ndoi: 10.5555/s-1"])
        out = self.scan()
        self.assertEqual(self.csv_sha(), sha)
        self.assertIn("a.pdf: not attached", out)
        self.assertIn("10.5555/s-1, 10.5555/s-2", out)
        self.assertFalse(os.path.exists(os.path.join(self.src, "manifest.json")))

    def test_doi_is_taken_from_the_first_page_only(self):
        self.pdf("a.pdf", ["A paper nobody screened", "References\ndoi: 10.9999/ref-1"])
        out = self.scan()
        (row,) = screening.load("my-paper")
        self.assertEqual((row["doi"], row["reason_code"]), ("", "NO_DOI"))
        self.assertIn("a.pdf: excluded (NO_DOI)", out)

    def test_first_page_doi_of_a_screened_paper_without_its_title_changes_nothing(self):
        # I2, R15: it may be the paper with its title garbled, or a paper citing it: report, add no row, write no text
        self.screened(self.S1)
        sha = self.csv_sha()
        self.pdf("a.pdf", ["Another paper entirely\nsee doi: 10.5555/s-1"])
        out = self.scan()
        self.assertEqual(self.csv_sha(), sha)
        self.assertIn("a.pdf: page 1 shows 10.5555/s-1, a screened paper, but its title was not found; not attached",
                      out)
        self.assertEqual(sorted(os.listdir(self.src)), ["a.pdf"])

    def test_first_page_doi_attaches_when_a_short_screened_title_confirms_it(self):
        self.screened(("10.5555/s-9", "Telework"))
        self.pdf("a.pdf", ["Telework\ndoi: 10.5555/s-9"])
        out = self.scan()
        self.assertIn("a.pdf: full text for 10.5555/s-9", out)
        self.assertEqual(len(screening.load("my-paper")), 1)

    def test_second_pdf_of_an_attached_paper_is_reported_not_attached(self):
        self.screened(self.S1)
        self.pdf("a.pdf", [self.S1[1] + "\nfirst copy"])
        self.pdf("b.pdf", [self.S1[1] + "\nsecond copy"])
        sha = self.csv_sha()
        out = self.scan()
        self.assertIn("a.pdf: full text for 10.5555/s-1", out)
        self.assertIn("b.pdf: same paper as 10.5555/s-1, whose full text is a.pdf: not attached", out)
        self.assertEqual(self.csv_sha(), sha)
        self.assertEqual([e["pdf"] for e in self.manifest()], ["a.pdf"])
        self.assertIn("first copy", self.text("10-5555-s-1.txt"))

    def test_files_without_pdf_extension_are_listed(self):
        self.screened(self.S1)
        self.pdf("a.pdf", [self.S1[1]])
        with open(os.path.join(self.src, "paper.PDF.download"), "wb") as f:
            f.write(b"%PDF-1.4")
        out = self.scan()
        self.assertIn("not a .pdf: paper.PDF.download; rename it to end in .pdf", out)
        self.assertNotIn("not a .pdf: manifest.json", out)
        self.assertNotIn("not a .pdf: 10-5555-s-1.txt", out)

    def test_rescan_migrates_rows_and_files_the_old_scan_wrote(self):
        """The old scan appended a duplicate row (no text), a row and text under a reference-list DOI, and a NO_DOI
        row with <stem>.txt; a re-scan removes all three rows, giving back screening.csv byte for byte."""
        self.screened(self.S1, self.S2, self.S3)
        sha = self.csv_sha()
        self.pdf("a.pdf", [self.S1[1] + "\ndoi: 10.5555/s-1", "x"])
        self.pdf("b.pdf", ["Abstract only\n" + self.S2[1], "References doi: 10.5465/annals.2017.0033"])
        self.pdf("content.pdf", [self.S3[1], "no identifier"])
        pdfs = {}
        for n in self.pages:
            with open(os.path.join(self.src, n), "rb") as f:
                pdfs[n] = f.read()
        old = [{"doi": "10.5555/s-1", "title": "a.pdf", "year": "", "origin": "corpus", "query_id": "",
                "decision": "duplicate", "reason_code": "DUPLICATE", "note": "same paper as 10.5555/s-1; file=a.pdf"},
               {"doi": "10.5465/annals.2017.0033", "title": "b.pdf", "year": "", "origin": "corpus", "query_id": "",
                "decision": "", "reason_code": "", "note": "file=b.pdf"},
               {"doi": "", "title": "content.pdf", "year": "", "origin": "corpus", "query_id": "",
                "decision": "exclude", "reason_code": "NO_DOI",
                "note": "no DOI found in the text; add it to screening.csv by hand; file=content.pdf"}]
        screening.save("my-paper", screening.load("my-paper") + old)
        for name, txt in (("b.pdf", "10-5465-annals-2017-0033.txt"), ("content.pdf", "content.txt")):
            with open(os.path.join(self.src, txt), "w", encoding="utf-8") as f:
                f.write("\f".join(self.pages[name]))
            corpus.record_source("my-paper", name, txt)
        self.assertNotEqual(self.csv_sha(), sha)
        out = self.scan()
        self.assertEqual(self.csv_sha(), sha)
        for name, doi in (("a.pdf", "10.5555/s-1"), ("b.pdf", "10.5555/s-2"), ("content.pdf", "10.5555/s-3")):
            self.assertIn("%s: full text for %s" % (name, doi), out)
        self.assertEqual(sorted((e["pdf"], e["txt"]) for e in self.manifest()),
                         [("a.pdf", "10-5555-s-1.txt"), ("b.pdf", "10-5555-s-2.txt"),
                          ("content.pdf", "10-5555-s-3.txt")])
        for gone in ("10-5465-annals-2017-0033.txt", "content.txt"):
            self.assertFalse(os.path.exists(os.path.join(self.src, gone)))
            self.assertIn("%s: removed" % gone, out)
        for n, data in pdfs.items():
            with open(os.path.join(self.src, n), "rb") as f:
                self.assertEqual(f.read(), data)
        out = self.scan()  # the migration is idempotent
        self.assertEqual(self.csv_sha(), sha)
        self.assertIn("0 new rows, 3 PDFs already recorded, 0 text files written", out)

    def test_duplicate_of_a_screened_row_whose_pdf_lacks_its_title_becomes_a_corpus_row(self):
        self.screened(self.S1)
        self.pdf("a.pdf", ["Some cited paper\ndoi: 10.9999/own-1", "References doi: 10.5555/s-1"])
        screening.save("my-paper", screening.load("my-paper") + [{
            "doi": "10.5555/s-1", "title": "a.pdf", "year": "", "origin": "corpus", "query_id": "",
            "decision": "duplicate", "reason_code": "DUPLICATE", "note": "same paper as 10.5555/s-1; file=a.pdf"}])
        out = self.scan()
        self.assertIn("0 new rows", out)
        self.assertIn("0 earlier rows removed, 1 earlier rows replaced", out)
        rows = screening.load("my-paper")
        self.assertEqual([(r["doi"], r["decision"]) for r in rows], [("10.5555/s-1", "include"), ("10.9999/own-1", "")])
        self.assertTrue(os.path.exists(os.path.join(self.src, "10-9999-own-1.txt")))

    # I1, R15: one title match attaches only when page 1 shows no DOI or that paper's own DOI
    def assert_untouched(self, name, out, title_doi, shown):
        self.assertIn("%s: title matches %s but page 1 shows %s; not attached" % (name, title_doi, shown), out)
        self.assertEqual(sorted(os.listdir(self.src)), [name])

    def test_title_phrase_in_an_unscreened_abstract_attaches_nothing(self):
        self.screened(("10.5555/s-1", "Remote work and productivity"))
        sha = self.csv_sha()
        self.pdf("x.pdf", ["An unscreened study\ndoi: 10.9999/x-1\nAbstract: we ask whether remote work and "
                           "productivity rise together."])
        out = self.scan()
        self.assertEqual(self.csv_sha(), sha)
        self.assert_untouched("x.pdf", out, "10.5555/s-1", "10.9999/x-1")

    def test_correction_notice_with_its_own_doi_attaches_nothing(self):
        self.screened(self.S2)
        sha = self.csv_sha()
        self.pdf("erratum.pdf", ["Correction to: " + self.S2[1] + "\ndoi: 10.9999/corr-1"])
        out = self.scan()
        self.assertEqual(self.csv_sha(), sha)
        self.assert_untouched("erratum.pdf", out, "10.5555/s-2", "10.9999/corr-1")

    def test_commentary_citing_the_title_on_page_two_attaches_nothing(self):
        self.screened(self.S2)
        sha = self.csv_sha()
        self.pdf("comment.pdf", ["A short commentary\ndoi: 10.9999/com-1", "References\nSmith (2020). " + self.S2[1]])
        out = self.scan()
        self.assertEqual(self.csv_sha(), sha)
        self.assert_untouched("comment.pdf", out, "10.5555/s-2", "10.9999/com-1")

    def test_page_one_doi_of_another_screened_paper_attaches_nothing(self):
        self.screened(self.S1, self.S2)
        self.pdf("a.pdf", [self.S1[1] + "\ndoi: 10.5555/s-2"])
        out = self.scan()
        self.assert_untouched("a.pdf", out, "10.5555/s-1", "10.5555/s-2")

    # I2: catalogue titles carry markup the PDF does not print
    def test_html_markup_entities_and_ampersand_do_not_block_a_title_match(self):
        self.screened(("10.5555/s-5", "<i>Remote</i> work &amp; employee wellbeing in CO<sub>2</sub> firms"),
                      ("10.5555/s-6", "Hybrid schedules & team trust across three countries"))
        self.pdf("a.pdf", ["Remote work & employee wellbeing in CO2 firms\ndoi: 10.5555/s-5"])
        self.pdf("b.pdf", ["Hybrid schedules and team trust across three countries"])
        out = self.scan()
        self.assertIn("a.pdf: full text for 10.5555/s-5", out)
        self.assertIn("b.pdf: full text for 10.5555/s-6", out)
        self.assertEqual(len(screening.load("my-paper")), 2)

    # I3: every row an earlier scan wrote is identified again; wrong-name text never stays trusted
    def old_row(self, name, doi="", decision="", code="", note=None):
        return {"doi": doi, "title": name, "year": "", "origin": "corpus", "query_id": "", "decision": decision,
                "reason_code": code, "note": note or "file=" + name}

    def old_text(self, name, txt):
        with open(os.path.join(self.src, txt), "w", encoding="utf-8") as f:
            f.write("\f".join(self.pages[name]))
        corpus.record_source("my-paper", name, txt)

    def assert_untrusted(self, txt):
        from ara import evidence
        self.assertFalse(os.path.exists(os.path.join(self.src, txt)))
        self.assertNotIn(txt, [e["txt"] for e in corpus.load_manifest("my-paper")])
        self.assertIsNotNone(evidence._source_problem("my-paper", txt[:-4], os.path.join(self.src, txt)))

    def test_old_wrong_doi_row_whose_pdf_is_now_ambiguous_is_removed_with_its_text(self):
        self.screened(self.S1, self.S2)
        sha = self.csv_sha()
        self.pdf("b.pdf", [self.S1[1] + "\n" + self.S2[1], "References doi: 10.5465/annals.2017.0033"])
        screening.save("my-paper", screening.load("my-paper") + [self.old_row("b.pdf", "10.5465/annals.2017.0033")])
        self.old_text("b.pdf", "10-5465-annals-2017-0033.txt")
        out = self.scan()
        self.assertEqual(self.csv_sha(), sha)
        self.assertIn("b.pdf: not attached", out)
        self.assertIn("10-5465-annals-2017-0033.txt: removed", out)
        self.assert_untrusted("10-5465-annals-2017-0033.txt")
        self.assertIn("1 earlier rows removed", out)

    def test_second_pdf_with_an_old_wrong_doi_row_loses_row_and_text(self):
        self.screened(self.S1)
        sha = self.csv_sha()
        self.pdf("a.pdf", [self.S1[1] + "\ndoi: 10.5555/s-1"])
        self.pdf("b.pdf", [self.S1[1], "References doi: 10.5465/annals.2017.0033"])
        screening.save("my-paper", screening.load("my-paper") + [
            self.old_row("a.pdf", "10.5555/s-1", "duplicate", "DUPLICATE", "same paper as 10.5555/s-1; file=a.pdf"),
            self.old_row("b.pdf", "10.5465/annals.2017.0033")])
        self.old_text("b.pdf", "10-5465-annals-2017-0033.txt")
        out = self.scan()
        self.assertEqual(self.csv_sha(), sha)
        self.assertIn("b.pdf: same paper as 10.5555/s-1, whose full text is a.pdf: not attached", out)
        self.assert_untrusted("10-5465-annals-2017-0033.txt")
        self.assertEqual([e["pdf"] for e in self.manifest()], ["a.pdf"])

    def test_old_undecided_row_under_a_doi_not_on_page_one_is_read_again(self):
        self.pdf("b.pdf", ["An unscreened paper\ndoi: 10.9999/own-2", "References doi: 10.5465/annals.2017.0033"])
        screening.save("my-paper", [self.old_row("b.pdf", "10.5465/annals.2017.0033")])
        self.old_text("b.pdf", "10-5465-annals-2017-0033.txt")
        self.scan()
        (row,) = screening.load("my-paper")
        self.assertEqual((row["doi"], row["decision"], row["note"]), ("10.9999/own-2", "", "file=b.pdf"))
        self.assert_untrusted("10-5465-annals-2017-0033.txt")
        self.assertEqual([(e["pdf"], e["txt"]) for e in self.manifest()], [("b.pdf", "10-9999-own-2.txt")])

    def test_no_doi_row_with_a_note_the_user_wrote_is_left_alone(self):
        self.screened(self.S3)
        self.pdf("content.pdf", [self.S3[1]])
        screening.save("my-paper", screening.load("my-paper") + [
            self.old_row("content.pdf", "", "exclude", "NO_DOI", "checked by me: preprint; file=content.pdf")])
        sha = self.csv_sha()
        self.scan()
        self.assertEqual(self.csv_sha(), sha)

    def real_run_shape(self):
        """The old scan's state: 21 duplicate rows, 2 rows under reference-list DOIs (with text), 1 NO_DOI manuscript
        (with text). Returns (screening.csv sha256 before those rows, the screened papers)."""
        papers = [("10.5555/r-%d" % i, "Telework study number %d of employee outcomes" % i) for i in range(30)]
        self.screened(*papers)
        sha = self.csv_sha()
        old = []
        for i in range(21):
            name = "dup%02d.pdf" % i
            self.pdf(name, [papers[i][1] + "\ndoi: " + papers[i][0], "References doi: 10.9999/ref-%d" % i])
            old.append(self.old_row(name, papers[i][0], "duplicate", "DUPLICATE",
                                    "same paper as %s; file=%s" % (papers[i][0], name)))
        for i, ref in ((21, "10.5465/annals.2017.0033"), (22, "10.3390/ijerph20095736")):
            name = "cited%d.pdf" % i
            self.pdf(name, ["Accepted manuscript\n" + papers[i][1], "References doi: " + ref])
            old.append(self.old_row(name, ref))
        self.pdf("content.pdf", ["Author manuscript\n" + papers[23][1], "body"])
        old.append(self.old_row("content.pdf", "", "exclude", "NO_DOI",
                                "no DOI found in the text; add it to screening.csv by hand; file=content.pdf"))
        screening.save("my-paper", screening.load("my-paper") + old)
        self.old_text("cited21.pdf", "10-5465-annals-2017-0033.txt")
        self.old_text("cited22.pdf", "10-3390-ijerph20095736.txt")
        self.old_text("content.pdf", "content.txt")
        return sha, papers

    def test_real_run_shape_migrates_to_the_pre_scan_bytes(self):
        sha, papers = self.real_run_shape()
        out = self.scan()
        self.assertEqual(self.csv_sha(), sha, out)
        self.assertIn("0 new rows", out)
        self.assertIn("24 earlier rows removed", out)
        for txt in ("10-5465-annals-2017-0033.txt", "10-3390-ijerph20095736.txt", "content.txt"):
            self.assert_untrusted(txt)
        self.assertEqual(sorted(e["txt"] for e in self.manifest()),
                         sorted(corpus._doi_slug(d) + ".txt" for d, _ in papers[:24]))
        out = self.scan()
        self.assertEqual(self.csv_sha(), sha)
        self.assertIn("0 new rows, 24 PDFs already recorded, 0 text files written to sources/, 0 earlier rows removed",
                      out)

    def test_real_run_shape_with_wrong_name_text_deleted_migrates_in_one_scan(self):
        # R1: the user deleted the wrong-name text files first; the re-scan must not write them again and trust them
        sha, papers = self.real_run_shape()
        for txt in ("10-5465-annals-2017-0033.txt", "10-3390-ijerph20095736.txt", "content.txt"):
            os.remove(os.path.join(self.src, txt))
        out = self.scan()
        self.assertEqual(self.csv_sha(), sha, out)
        self.assertIn("24 earlier rows removed", out)
        for txt in ("10-5465-annals-2017-0033.txt", "10-3390-ijerph20095736.txt", "content.txt"):
            self.assert_untrusted(txt)
        self.assertEqual(sorted(e["txt"] for e in self.manifest()),
                         sorted(corpus._doi_slug(d) + ".txt" for d, _ in papers[:24]))

    def test_old_row_whose_text_was_edited_keeps_the_backfill_path(self):
        self.screened(self.S1)
        self.pdf("b.pdf", [self.S1[1], "References doi: 10.5465/annals.2017.0033"])
        screening.save("my-paper", screening.load("my-paper") + [self.old_row("b.pdf", "10.5465/annals.2017.0033")])
        self.old_text("b.pdf", "10-5465-annals-2017-0033.txt")
        with open(os.path.join(self.src, "10-5465-annals-2017-0033.txt"), "w", encoding="utf-8") as f:
            f.write("a planted quote")
        sha = self.csv_sha()
        self.scan()
        self.assertEqual(self.extracted, 0)
        self.assertEqual(self.csv_sha(), sha)

    # minor: pypdf can run the DOI into the next word
    def test_page_one_doi_glued_to_the_next_word_is_the_papers_own(self):
        self.screened(self.S1, ("10.5555/s-9", "Telework"))
        self.pdf("a.pdf", [self.S1[1] + "\nhttps://doi.org/10.5555/s-1Received 3 May 2020"])
        self.pdf("b.pdf", ["Telework\ndoi: 10.5555/s-9Accepted"])
        out = self.scan()
        self.assertIn("a.pdf: full text for 10.5555/s-1", out)
        self.assertIn("b.pdf: full text for 10.5555/s-9", out)

    def test_page_one_doi_that_extends_the_row_doi_with_a_digit_is_another_doi(self):
        self.screened(self.S1)
        self.pdf("a.pdf", [self.S1[1] + "\ndoi: 10.5555/s-12"])
        out = self.scan()
        self.assertIn("a.pdf: title matches 10.5555/s-1 but page 1 shows 10.5555/s-12; not attached", out)

    # fix round 3 (real re-scan): spacing around a hyphen or dash must not block a title match
    def test_spaces_around_hyphens_in_the_pdf_still_match_the_title(self):
        self.screened(("10.5555/sasaki", "Telework during the COVID-19 pandemic: A cross-sectional study"),
                      ("10.5555/haapakangas", "Office or home? The push and pull factors \u2013 How are perceived "
                                              "office conditions related to remote work"))
        self.pdf("sasaki.pdf", ["Telework during the COVID- 19 \npandemic: A cross- sectional study"])
        self.pdf("haapakangas.pdf", ["Office or home? The push and\npull factors\u2013 How are perceived\n"
                                     "of\ufb01ce conditions related to remote work"])
        out = self.scan()
        self.assertIn("sasaki.pdf: full text for 10.5555/sasaki", out)
        self.assertIn("haapakangas.pdf: full text for 10.5555/haapakangas", out)
        self.assertEqual(len(screening.load("my-paper")), 2)

    def test_title_followed_by_a_spaced_dash_still_matches(self):
        # a running head "Title – Journal": closing up the dash runs the title into the next word
        self.screened(("10.5555/burnout", "Burnout among remote software workers"),
                      ("10.5555/trust", "Hybrid schedules and team trust"))
        self.pdf("burnout.pdf", ["Burnout among remote software workers – Journal of Work\nWe surveyed 300 staff."])
        self.pdf("trust.pdf", ["Hybrid schedules and team trust - Work Studies\ndoi: 10.5555/trust"])
        sha = self.csv_sha()
        out = self.scan()
        self.assertIn("burnout.pdf: full text for 10.5555/burnout", out)
        self.assertIn("trust.pdf: full text for 10.5555/trust", out)
        self.assertNotIn("NO_DOI", out)
        self.assertEqual(self.csv_sha(), sha)

    def test_closing_up_a_spaced_dash_does_not_loosen_a_short_title(self):
        # "Work - life balance" is two words once the dash is closed up: too short to find a paper by its title
        self.screened(("10.5555/wlb", "Work - life balance"), ("10.5555/sc", "Self-care"))
        self.pdf("a.pdf", ["Work-life balance in a paper nobody screened"])
        self.pdf("b.pdf", ["Self care routines\ndoi: 10.5555/sc"])
        out = self.scan()
        self.assertIn("a.pdf: excluded (NO_DOI)", out)
        self.assertIn("b.pdf: page 1 shows 10.5555/sc, a screened paper, but its title was not found; not attached", out)
        self.assertNotIn("full text for", out)

    def test_stale_entry_naming_a_pdf_never_deletes_it(self):
        self.screened(self.S1)
        self.pdf("a.pdf", [self.S1[1]])
        self.pdf("victim.pdf", ["Victim paper\ndoi: 10.9999/v-1"])
        screening.save("my-paper", screening.load("my-paper") + [
            self.old_row("a.pdf", "10.5555/s-1", "duplicate", "DUPLICATE", "same paper as 10.5555/s-1; file=a.pdf")])
        with open(os.path.join(self.src, "manifest.json"), "w", encoding="utf-8") as f:
            json.dump([{"pdf": "a.pdf", "pdf_sha256": "x", "txt": "victim.pdf",
                        "txt_sha256": hashlib.sha256(b"%PDF-1.4 victim.pdf").hexdigest()}], f)
        self.scan()
        self.assertTrue(os.path.exists(os.path.join(self.src, "victim.pdf")))
        self.assertNotIn("victim.pdf", [e["txt"] for e in self.manifest()])

    def test_user_decided_corpus_row_is_left_alone(self):
        self.screened(self.S1)
        self.pdf("a.pdf", [self.S1[1] + "\ndoi: 10.9999/own-1"])
        screening.save("my-paper", screening.load("my-paper") + [{
            "doi": "10.9999/own-1", "title": "a.pdf", "year": "", "origin": "corpus", "query_id": "",
            "decision": "include", "reason_code": "", "note": "file=a.pdf"}])
        sha = self.csv_sha()
        self.scan()
        self.assertEqual(self.csv_sha(), sha)


if __name__ == "__main__":
    unittest.main()
