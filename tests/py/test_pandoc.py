import json
import os
import stat
import tempfile
import unittest
from unittest import mock

from ara import refdoc
from ara.adapters import pandoc
from ara.util import Problem
from tests.fixtures.docx import needs_pandoc, paragraphs, part


class PandocAdapterTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.bin = os.path.join(self.tmp.name, "bin")
        os.mkdir(self.bin)
        self.fixture({})

    def fixture(self, canned):
        path = os.path.join(self.tmp.name, "fixtures.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(canned, f)
        self.env({"ARA_FIXTURES": path})

    def env(self, values):
        p = mock.patch.dict(os.environ, values)
        p.start()
        self.addCleanup(p.stop)

    def fake(self, body):
        """A fake pandoc on a PATH that holds nothing else."""
        exe = os.path.join(self.bin, "pandoc")
        with open(exe, "w", encoding="utf-8") as f:
            f.write("#!/bin/sh\n" + body)
        os.chmod(exe, os.stat(exe).st_mode | stat.S_IXUSR)
        self.env({"PATH": self.bin})
        return exe

    def test_fixture_null_means_missing(self):
        self.fixture({"pandoc:path": None})
        self.assertIsNone(pandoc.find())
        self.assertIsNone(pandoc.available())

    def test_fixture_path_is_used(self):
        self.fixture({"pandoc:path": "/x/pandoc"})
        self.assertEqual(pandoc.find(), "/x/pandoc")

    def test_no_fixture_key_uses_path(self):
        exe = self.fake('echo "pandoc 3.1.3"\n')
        self.assertEqual(pandoc.find(), exe)
        self.assertEqual(pandoc.available(), (exe, "3.1.3"))

    def test_too_old_is_missing(self):
        self.fake('echo "pandoc 2.5"\n')
        self.assertEqual(pandoc.version(pandoc.find()), (2, 5))
        self.assertIsNone(pandoc.available())
        p = pandoc.missing_problem("s")
        self.assertIn("2.9", p.why)
        self.assertIn("upgrade", p.fix)

    def test_missing_problem_names_install_and_rerun(self):
        self.fixture({"pandoc:path": None})
        p = pandoc.missing_problem("s")
        self.assertEqual(p.what, "Pandoc is not installed (or older than 2.9), so no Word file was made")
        for want in ("brew install pandoc", "apt-get install pandoc", "python3 -m ara export s"):
            self.assertIn(want, p.fix)

    def test_to_docx_failure_is_a_problem(self):
        self.fake('echo boom >&2\nexit 1\n')
        out = os.path.join(self.tmp.name, "paper.docx")
        with self.assertRaises(Problem) as cm:
            pandoc.to_docx("# T\n", "ref.docx", out)
        self.assertIn("boom", cm.exception.why)
        self.assertFalse(os.path.exists(out))
        self.assertEqual(sorted(os.listdir(self.tmp.name)), ["bin", "fixtures.json"])  # no temp files left

    def test_to_docx_without_pandoc_removes_a_stale_output(self):
        self.fixture({"pandoc:path": None})
        out = os.path.join(self.tmp.name, "paper.docx")
        with open(out, "w") as f:
            f.write("stale")
        with self.assertRaises(Problem):
            pandoc.to_docx("# T\n", "ref.docx", out)
        self.assertFalse(os.path.exists(out))
        self.assertEqual(sorted(os.listdir(self.tmp.name)), ["bin", "fixtures.json"])

    def test_to_docx_args(self):
        record = os.path.join(self.tmp.name, "argv.txt")
        self.fake('printf "%%s\\n" "$@" > %s\n'
                  'while [ $# -gt 0 ]; do [ "$1" = -o ] && echo docx > "$2"; shift; done\n' % record)
        out = os.path.join(self.tmp.name, "paper.docx")
        pandoc.to_docx("# T\n", "/r/apa-reference.docx", out)
        with open(record, encoding="utf-8") as f:
            argv = " ".join(f.read().split("\n"))
        for want in ("-f markdown-smart-yaml_metadata_block-raw_html-raw_tex ", "-t docx", "--reference-doc /r/apa-reference.docx", "-o "):
            self.assertIn(want, argv)
        self.assertTrue(os.path.exists(out))
        self.assertEqual(sorted(os.listdir(self.tmp.name)), ["argv.txt", "bin", "fixtures.json", "paper.docx"])

    @needs_pandoc
    def test_to_docx_with_real_pandoc_uses_the_reference_doc(self):
        out = os.path.join(self.tmp.name, "paper.docx")
        pandoc.to_docx("# Method\n\nSome *quoted* text.\n", refdoc.PATH, out)
        with open(out, "rb") as f:
            data = f.read()
        paras = paragraphs(data)
        self.assertEqual(paras[0]["style"], "Heading1")
        self.assertEqual(paras[0]["text"], "Method")
        self.assertEqual(paras[1]["italic"], ["quoted"])
        self.assertIn("Times New Roman", part(data, "word/styles.xml"))

    @needs_pandoc
    def test_to_docx_prints_yaml_and_raw_blocks_as_text(self):
        """Approved paper text is data (final review I2): a body YAML block, raw HTML and raw TeX print as text, not
        as metadata or dropped raw blocks; the export's own fenced divs and {=openxml} page break still work."""
        body = ("# Method\n\nBefore.\n\n---\ntitle: Injected title\nabstract: Injected abstract\n---\n\n"
                "<pre>pre claim</pre>\n\n\\begin{quote}tex claim\\end{quote}\n\n"
                '```{=openxml}\n<w:p><w:r><w:br w:type="page"/></w:r></w:p>\n```\n\n'
                '::: {custom-style="Bibliography"}\nRef.\n:::\n')
        out = os.path.join(self.tmp.name, "paper.docx")
        pandoc.to_docx(body, refdoc.PATH, out)
        with open(out, "rb") as f:
            data = f.read()
        paras = paragraphs(data)
        text = "\n".join(p["text"] for p in paras)
        for visible in ("Injected title", "Injected abstract", "<pre>pre claim</pre>", "tex claim"):
            self.assertIn(visible, text)
        self.assertEqual(paras[0]["style"], "Heading1")  # no Title or Abstract paragraph from metadata before it
        self.assertNotIn("Abstract", [p["style"] for p in paras])
        self.assertIn('w:type="page"', part(data, "word/document.xml"))
        self.assertIn(("Bibliography", "Ref."), [(p["style"], p["text"]) for p in paras])
