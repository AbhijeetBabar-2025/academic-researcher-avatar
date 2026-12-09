"""`ara export` (ara/export.py run, ara/cli_export.py) and `ara gate finalize --exported` (decisions F1, D3, D5,
F3/D6, F6/D9): the outputs, the manifest written last, and the refusals that write nothing."""
import io
import json
import os
import stat
import zipfile
from unittest import mock

from ara import export, finalize, ledger, paper, record, refdoc, run
from ara.adapters import pandoc
from ara.util import Problem
from tests.fixtures import rounds
from tests.fixtures.docx import needs_pandoc, paragraphs, part
from tests.fixtures.draft import record_all, write_paper
from tests.py.test_gate_research import approve
from tests.py.test_review import SLUG, ReviewCase
from tests.py.test_revise import CONCL_2, CONCL_2_NEW

ALL = ("paper-final.md", "paper.docx", "process-record.md", "export.json")  # export.OUTPUTS, then MANIFEST
D5_KEYS = {"ts", "approval_sha256", "paper_sha256", "format", "pandoc", "files"}


class ExportTest(ReviewCase):
    def setUp(self):
        super().setUp()
        # a raw search file as `ara search --run` writes it: method.facts checks screened searches against raw/
        with open(os.path.join(self.d, "raw", "Q1-1.json"), "w", encoding="utf-8") as f:
            json.dump({"source": "OpenAlex", "query": "one", "filters": [
                "type:article", "has_doi:true", "title_and_abstract.search:one", "from_publication_date:2015-01-01",
                "to_publication_date:2024-12-31"], "retrieved": "2026-01-01", "total_matches": 3, "results": []}, f)
        rounds.finalized(SLUG)
        with open(os.path.join(self.d, finalize.TITLE_PAGE), "w", encoding="utf-8") as f:
            json.dump({"author": "A. Student", "course": "PSY 101: Research Methods"}, f)
        approve(self.d, "finalize")

    # helpers
    def path(self, name):
        return os.path.join(self.d, name)

    def fixture(self, canned):
        path = os.path.join(self.tmp.name, "fixtures.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(canned, f)
        os.environ["ARA_FIXTURES"] = path  # ReviewCase's patch.dict restores the environment

    def no_pandoc(self):
        self.fixture({"pandoc:path": None})

    def fake_pandoc(self, body):
        exe = os.path.join(self.tmp.name, "pandoc")
        with open(exe, "w", encoding="utf-8") as f:
            f.write("#!/bin/sh\n" + body)
        os.chmod(exe, os.stat(exe).st_mode | stat.S_IXUSR)
        self.fixture({"pandoc:path": exe})

    def manifest(self):
        with open(self.path(export.MANIFEST), encoding="utf-8") as f:
            return json.load(f)

    def read(self, name):
        with open(self.path(name), encoding="utf-8") as f:
            return f.read()

    def refused(self):
        """export.run refuses with a Problem and writes none of the outputs; returns every Problem."""
        with self.assertRaises(Problem) as cm:
            export.run(SLUG)
        for name in ALL:
            self.assertFalse(os.path.exists(self.path(name)), name)
        code, out, err = self.cli("export", SLUG)
        self.assertEqual(code, 1, out)
        self.assertIn("WHAT: ", err)
        for name in ALL:
            self.assertFalse(os.path.exists(self.path(name)), name)
        return getattr(cm.exception, "problems", [cm.exception])

    def gate_exported(self):
        return self.cli("gate", "finalize", SLUG, "--exported")

    def reword(self):
        """A late wording edit to a Conclusion sentence, recorded with `ara draft record`."""
        text = self.read("paper.md")
        self.assertIn(CONCL_2, text)
        write_paper(SLUG, text.replace(CONCL_2, CONCL_2_NEW, 1))
        record_all(SLUG)

    # tests
    def test_outputs_and_manifest_names(self):
        self.assertEqual(export.OUTPUTS, ("paper-final.md", "paper.docx", "process-record.md"))
        self.assertEqual(export.MANIFEST, "export.json")

    def test_refuses_without_approval(self):
        os.remove(self.path("approvals/finalize.json"))
        problems = self.refused()
        self.assertIn("bash scripts/stage.sh approve my-paper finalize", problems[0].fix)

    def test_refuses_approval_not_in_ledger(self):
        os.remove(ledger.entry_path(SLUG, "finalize"))
        problems = self.refused()
        self.assertIn("the finalize approval of my-paper is not in the approval ledger", [p.what for p in problems])

    def test_gate_exported_refuses_approval_not_in_ledger(self):
        self.no_pandoc()
        self.assertEqual(self.cli("export", SLUG)[0], 0)
        self.assertEqual(finalize.gate_exported(SLUG), [])
        os.remove(ledger.entry_path(SLUG, "finalize"))
        whats = [p.what for p in finalize.gate_exported(SLUG)]
        self.assertIn("the finalize approval of my-paper is not in the approval ledger", whats)
        self.assertEqual(self.gate_exported()[0], 1)

    def test_refuses_stale_approval(self):
        self.reword()
        problems = self.refused()
        self.assertIn("paper.md", problems[0].what)
        self.assertIn("reapprove", problems[0].fix)

    def test_refuses_failing_stage_gate(self):
        os.remove(self.path("integrity-2.json"))
        problems = self.refused()
        self.assertTrue(any(p.what.startswith("revise gate: ") for p in problems), [p.what for p in problems])
        whats = [p.what for p in problems]
        self.assertEqual(len(whats), len(set(whats)), whats)  # the finalize gate repeats gate revise: listed once

    def test_without_pandoc(self):
        self.no_pandoc()
        with open(self.path("paper.docx"), "wb") as f:
            f.write(b"an earlier export")
        code, out, err = self.cli("export", SLUG)
        self.assertEqual(code, 0, err)
        for name in ("paper-final.md", "process-record.md", "export.json"):
            self.assertTrue(os.path.isfile(self.path(name)), name)
            self.assertIn(self.path(name), out)
        self.assertFalse(os.path.exists(self.path("paper.docx")))
        self.assertTrue(out.startswith("exported my-paper:"), out)
        m = self.manifest()
        self.assertEqual(set(m), D5_KEYS)
        self.assertEqual((m["format"], m["pandoc"]), ("markdown", None))
        self.assertEqual(sorted(m["files"]), ["paper-final.md", "process-record.md"])
        self.assertIn("WHAT: Pandoc is not installed", err)
        fix = [ln for ln in err.splitlines() if ln.startswith("FIX: ")]
        self.assertTrue(any("brew install pandoc" in ln for ln in fix), err)
        self.assertIn("WARNING title-page.json of my-paper has no affiliation, instructor, date", err)
        self.assertIn("Format: Markdown only (Pandoc not installed): paper-final.md", self.read("process-record.md"))
        self.assertEqual(self.read("paper-final.md"), export.markdown(SLUG, False))
        self.assertEqual(self.gate_exported()[0], 0)

    def test_pandoc_failure_leaves_no_manifest(self):
        self.no_pandoc()
        self.assertEqual(self.cli("export", SLUG)[0], 0)
        self.assertTrue(os.path.isfile(self.path("export.json")))
        self.fake_pandoc('if [ "$1" = "--version" ]; then echo "pandoc 3.1.3"; exit 0; fi\necho boom >&2\nexit 1\n')
        code, out, err = self.cli("export", SLUG)
        self.assertEqual(code, 1, out)
        self.assertFalse(os.path.exists(self.path("export.json")))
        self.assertFalse(os.path.exists(self.path("paper.docx")))
        self.assertIn("WHAT: Pandoc could not make paper.docx", err)
        self.assertIn("boom", err)
        self.assertNotIn("exported my-paper", out)
        self.assertEqual(self.gate_exported()[0], 1)

    def test_paper_changed_during_export(self):
        self.no_pandoc()
        real = export.markdown

        def edit_then_markdown(slug, for_docx):
            with open(paper.path(slug), "a", encoding="utf-8") as f:
                f.write("\n")
            return real(slug, for_docx)
        export.markdown = edit_then_markdown
        self.addCleanup(setattr, export, "markdown", real)
        with self.assertRaises(Problem) as cm:
            export.run(SLUG)
        self.assertEqual(cm.exception.what, "paper.md changed while ara export ran")
        self.assertFalse(os.path.exists(self.path("export.json")))

    def test_approval_changed_during_export(self):
        self.no_pandoc()
        real = record.render

        def touch_then_render(slug, exported_as):
            with open(self.path(os.path.join("approvals", "finalize.json")), "a", encoding="utf-8") as f:
                f.write(" ")
            return real(slug, exported_as)
        with mock.patch.object(record, "render", touch_then_render):
            with self.assertRaises(Problem) as cm:
                export.run(SLUG)
        self.assertEqual(cm.exception.what, "approvals/finalize.json changed while ara export ran")
        self.assertIn("one finalize approval", cm.exception.why)
        self.assertIn("python3 -m ara export %s" % SLUG, cm.exception.fix)
        self.assertFalse(os.path.exists(self.path("export.json")))

    def change_during_manifest(self, name, target):
        """Append to target the first time export.runs.file_sha reads a path ending name (the manifest build)."""
        real, done = export.runs.file_sha, []

        def hook(path):
            if path.endswith(name) and not done:
                done.append(1)
                with open(target, "a", encoding="utf-8") as f:
                    f.write(" ")
            return real(path)
        return mock.patch.object(export.runs, "file_sha", hook)

    def test_approval_changed_during_manifest_build(self):
        self.no_pandoc()
        with self.change_during_manifest("paper-final.md", self.path(os.path.join("approvals", "finalize.json"))):
            with self.assertRaises(Problem) as cm:
                export.run(SLUG)
        self.assertEqual(cm.exception.what, "approvals/finalize.json changed while ara export ran")
        self.assertFalse(os.path.exists(self.path("export.json")))

    def test_paper_changed_during_manifest_build(self):
        self.no_pandoc()
        with self.change_during_manifest("paper-final.md", paper.path(SLUG)):
            with self.assertRaises(Problem) as cm:
                export.run(SLUG)
        self.assertEqual(cm.exception.what, "paper.md changed while ara export ran")
        self.assertFalse(os.path.exists(self.path("export.json")))

    @needs_pandoc
    def test_docx_content(self):
        code, out, err = self.cli("export", SLUG)
        self.assertEqual(code, 0, err)
        self.assertIn(self.path("paper.docx"), out)
        m = self.manifest()
        self.assertEqual((m["format"], m["pandoc"]), ("docx", pandoc.available()[1]))
        self.assertEqual(sorted(m["files"]), sorted(export.OUTPUTS))
        self.assertIn("Format: Word (DOCX) through Pandoc %s, with paper-final.md" % m["pandoc"],
                      self.read("process-record.md"))
        with open(self.path("paper.docx"), "rb") as f:
            data = f.read()
        ps = paragraphs(data)
        self.assertEqual((ps[0]["style"], ps[0]["text"]), ("Title", "Remote work and wellbeing"))
        self.assertEqual([(p["style"], p["text"]) for p in ps[1:6]],
                         [("TitlePage", "A. Student"), ("TitlePage", "[Department, University]"),
                          ("TitlePage", "PSY 101: Research Methods"), ("TitlePage", "[Instructor name]"),
                          ("TitlePage", "[Due date]")])
        texts = [p["text"] for p in ps]
        statement = run.load(SLUG)["disclosure"]["statement"]
        self.assertEqual(texts[texts.index(paper.DISCLOSURE) + 1], statement)
        bib = [p for p in ps if p["style"] == "Bibliography"]
        self.assertEqual([p["text"] for p in bib], export.reference_texts(SLUG))
        for p, (r, _) in zip(bib, paper.reference_records(SLUG)):
            self.assertIn(r["journal"], p["italic"])
        xml = part(data, "word/document.xml")
        for gone in ("&lt;!--", "q:Q", "ara:method", "MATERIAL GAP"):
            self.assertNotIn(gone, xml)
        heading1 = [p["text"] for p in ps if p["style"] == "Heading1"]
        self.assertIn("Satisfaction", heading1)
        self.assertNotIn("Introduction", heading1)
        self.assertEqual(refdoc.key_values(data), refdoc.EXPECTED)
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            headers = [n for n in z.namelist() if n.startswith("word/header") and n.endswith(".xml")]
        self.assertTrue(any("PAGE" in part(data, h) for h in headers), headers)

    @needs_pandoc
    def test_special_characters_survive(self):
        parts = [("Smith, A. (2020). A *star* [1] <b> @x_y -- 1. end. ", False), ("Work Journal", True),
                 (", ", False), ("1", True), ("(2), 1–10. https://doi.org/10.1234/aaa", False)]
        out = os.path.join(self.tmp.name, "special.docx")
        pandoc.to_docx('::: {custom-style="Bibliography"}\n%s\n:::\n' % export.references_markdown([parts]),
                      refdoc.PATH, out)
        with open(out, "rb") as f:
            bib = [p for p in paragraphs(f.read()) if p["style"] == "Bibliography"]
        self.assertEqual([p["text"] for p in bib], ["".join(t for t, _ in parts)])
        self.assertEqual(bib[0]["italic"], ["Work Journal", "1"])

    def test_gate_exported(self):
        self.no_pandoc()
        self.assertEqual(self.cli("export", SLUG)[0], 0)
        with open(self.path("paper.docx"), "wb") as f:
            f.write(b"not from export")
        code, out, err = self.gate_exported()
        self.assertEqual(code, 1, err)  # a paper.docx that a markdown export never wrote
        self.assertIn("paper.docx", err)
        os.remove(self.path("paper.docx"))
        code, out, err = self.gate_exported()
        self.assertEqual(code, 0, err)
        self.assertIn("gate finalize passed for my-paper", out)
        self.assertEqual(finalize.gate_exported(SLUG), [])
        for name in ("process-record.md", "paper-final.md"):
            with self.subTest("a byte appended to " + name):
                with open(self.path(name), "rb") as f:
                    before = f.read()
                with open(self.path(name), "ab") as f:
                    f.write(b" ")
                problems = finalize.gate_exported(SLUG)
                self.assertEqual(len(problems), 1, [p.what for p in problems])
                self.assertIn(name, problems[0].what)
                self.assertEqual(problems[0].fix, "run: python3 -m ara export my-paper")
                self.assertEqual(self.gate_exported()[0], 1)
                with open(self.path(name), "wb") as f:
                    f.write(before)
        with self.subTest("export.json removed"):
            with open(self.path("export.json"), "rb") as f:
                before = f.read()
            os.remove(self.path("export.json"))
            problems = finalize.gate_exported(SLUG)
            self.assertEqual(len(problems), 1)
            self.assertIn("export.json", problems[0].what)
            self.assertEqual(self.gate_exported()[0], 1)
            with open(self.path("export.json"), "wb") as f:
                f.write(before)
        for label, change in (("an extra key", lambda m: m.update(extra=1)),
                              ("a bad format", lambda m: m.update(format="pdf")),
                              ("docx without paper.docx", lambda m: m.update(format="docx"))):
            with self.subTest(label):
                m = self.manifest()
                change(m)
                with open(self.path("export.json"), "w", encoding="utf-8") as f:
                    json.dump(m, f)
                problems = finalize.gate_exported(SLUG)
                self.assertTrue(problems)
                self.assertIn("export.json", problems[0].what)
                with open(self.path("export.json"), "wb") as f:
                    f.write(before)
        for label, change in (("docx with paper.docx null and no file",
                               lambda m: (m.update(format="docx"), m["files"].update({"paper.docx": None}))),
                              ("a null approval sha", lambda m: m.update(approval_sha256=None)),
                              ("an uppercase paper sha", lambda m: m.update(paper_sha256=m["paper_sha256"].upper())),
                              ("a short file sha", lambda m: m["files"].update({"paper-final.md": "ab12"}))):
            with self.subTest(label):  # final review M2: every sha must be 64 lowercase hex digits
                m = self.manifest()
                change(m)
                with open(self.path("export.json"), "w", encoding="utf-8") as f:
                    json.dump(m, f)
                problems = finalize.gate_exported(SLUG)
                self.assertTrue(problems)
                self.assertIn("export.json of my-paper is not an export manifest", problems[0].what)
                self.assertIn("64", problems[0].why)
                self.assertEqual(self.gate_exported()[0], 1)
                with open(self.path("export.json"), "wb") as f:
                    f.write(before)
        self.assertEqual(finalize.gate_exported(SLUG), [])
        with self.subTest("a reapproval after a wording edit, with no re-export"):
            self.reword()
            self.assertEqual(self.cli("integrity", SLUG, "--final")[0], 0)
            approve(self.d, "finalize", ts="2026-01-02T00:00:00Z")
            whats = [p.what for p in finalize.gate_exported(SLUG)]
            self.assertIn("export.json was made under an earlier finalize approval", whats)
            self.assertTrue(any("paper.md" in w for w in whats), whats)
            self.assertEqual(self.gate_exported()[0], 1)
            self.assertEqual(self.cli("export", SLUG)[0], 0)
            self.assertEqual(finalize.gate_exported(SLUG), [])
        code, _, err = self.cli("gate", "review", SLUG, "--exported")
        self.assertEqual(code, 2)
        self.assertIn("--exported", err)

    @needs_pandoc
    def test_gate_exported_docx_byte(self):
        self.assertEqual(self.cli("export", SLUG)[0], 0)
        self.assertEqual(finalize.gate_exported(SLUG), [])
        with open(self.path("paper.docx"), "ab") as f:
            f.write(b" ")
        problems = finalize.gate_exported(SLUG)
        self.assertEqual(len(problems), 1, [p.what for p in problems])
        self.assertIn("paper.docx", problems[0].what)
