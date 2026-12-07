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

from ara import cli, corpus, paths, run, screening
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
    def test_doi_already_screened_becomes_a_duplicate_row(self):
        screening.record("my-paper", "Q1", [{"doi": "10.5555/corpus-1", "title": "Other", "year": 2020}])
        self.drop("text.pdf")
        self.scan()
        row = self.rows()[-1]
        self.assertEqual((row["origin"], row["decision"], row["reason_code"]), ("corpus", "duplicate", "DUPLICATE"))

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


if __name__ == "__main__":
    unittest.main()
