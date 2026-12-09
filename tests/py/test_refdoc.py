import contextlib
import io
import os
import tempfile
import unittest
import zipfile

from ara import refdoc
from ara.adapters import pandoc
from tests.fixtures.docx import minimal_reference_docx, needs_pandoc, pandoc31_reference_docx, paragraphs, part


def committed():
    with open(refdoc.PATH, "rb") as f:
        return f.read()


def rezip(data, name, text):
    """data with one entry's text replaced."""
    buf = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            dst.writestr(info, text if info.filename == name else src.read(info))
    return buf.getvalue()


class RefdocTest(unittest.TestCase):
    def test_committed_reference_doc_key_values(self):
        self.assertEqual(refdoc.key_values(committed()), refdoc.EXPECTED)

    def test_build_on_minimal_docx(self):
        src = minimal_reference_docx()
        self.assertNotEqual(refdoc.key_values(src), refdoc.EXPECTED)
        self.assertEqual(refdoc.key_values(refdoc.build(src)), refdoc.EXPECTED)

    def test_build_on_pandoc31_shape_drops_the_title_colour(self):
        # Pandoc 3.1's default Title is coloured 345A8A (accent1); APA titles are black
        src = pandoc31_reference_docx()
        self.assertEqual(refdoc.key_values(src)["title"].get("color"), "345A8A")
        self.assertEqual(refdoc.key_values(refdoc.build(src)), refdoc.EXPECTED)

    def test_build_keeps_parts_and_prefixes(self):
        out = refdoc.build(minimal_reference_docx())
        with zipfile.ZipFile(io.BytesIO(out)) as z:
            names = z.namelist()
        self.assertEqual(names, ["[Content_Types].xml", "_rels/.rels", "word/document.xml",
                                 "word/_rels/document.xml.rels", "word/styles.xml", "word/header1.xml"])
        self.assertIn("<w:styles", part(out, "word/styles.xml"))
        self.assertIn('Target="header1.xml"', part(out, "word/_rels/document.xml.rels"))
        self.assertIn('PartName="/word/header1.xml"', part(out, "[Content_Types].xml"))
        self.assertEqual(paragraphs(out)[0], {"style": "Title", "text": "Title", "italic": []})

    def test_touched_parts_keep_their_prefixes(self):
        for data in (refdoc.build(minimal_reference_docx()), committed()):
            for name, start in (("[Content_Types].xml", "<Types xmlns="),
                                ("word/_rels/document.xml.rels", "<Relationships xmlns="),
                                ("word/document.xml", "<w:document "), ("word/styles.xml", "<w:styles "),
                                ("word/header1.xml", "<w:hdr ")):
                text = part(data, name)
                self.assertIn(start, text, name)
                self.assertNotIn("ns0:", text, name)

    def test_compact_has_no_first_line_indent(self):
        # Compact (tight lists, table cells) is based on BodyText and would inherit its 720 first-line indent
        self.assertEqual(refdoc.EXPECTED["first_line"]["Compact"], "0")
        self.assertEqual(refdoc.key_values(committed())["first_line"]["Compact"], "0")
        self.assertEqual(refdoc.key_values(refdoc.build(minimal_reference_docx()))["first_line"]["Compact"], "0")

    def test_build_is_deterministic(self):
        a, b = refdoc.build(minimal_reference_docx()), refdoc.build(minimal_reference_docx())
        self.assertEqual(a, b)
        with zipfile.ZipFile(io.BytesIO(a)) as z:
            for info in z.infolist():
                self.assertEqual(info.date_time, (1980, 1, 1, 0, 0, 0), info.filename)
                self.assertEqual(info.compress_type, zipfile.ZIP_DEFLATED, info.filename)

    def test_key_values_detects_a_wrong_size(self):
        data = committed()
        styles = part(data, "word/styles.xml")
        self.assertIn('w:sz w:val="24"', styles)
        bad = rezip(data, "word/styles.xml", styles.replace('w:sz w:val="24"', 'w:sz w:val="22"', 1))
        self.assertNotEqual(refdoc.key_values(bad)["size"], refdoc.EXPECTED["size"])

    def test_key_values_detects_a_heading_colour_and_title_page_header(self):
        data = committed()
        styles = part(data, "word/styles.xml")
        bad = rezip(data, "word/styles.xml",
                    styles.replace('w:styleId="Heading2">', 'w:styleId="Heading2"><w:rPr><w:color w:val="0F4761" />'
                                   '</w:rPr>', 1))
        self.assertNotEqual(refdoc.key_values(bad)["headings"], refdoc.EXPECTED["headings"])
        doc = part(data, "word/document.xml")
        bad = rezip(data, "word/document.xml", doc.replace("</w:sectPr>", "<w:titlePg /></w:sectPr>"))
        self.assertNotEqual(refdoc.key_values(bad)["header"], refdoc.EXPECTED["header"])

    def test_main_usage_error(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertEqual(refdoc.main([]), 2)
        self.assertIn("usage:", err.getvalue())

    @needs_pandoc
    def test_fresh_build_matches_committed(self):
        self.assertEqual(refdoc.key_values(refdoc.build(pandoc.default_reference_docx())),
                         refdoc.key_values(committed()))

    @needs_pandoc
    def test_main_writes_the_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "apa-reference.docx")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(refdoc.main([out]), 0)
            with open(out, "rb") as f:
                self.assertEqual(refdoc.key_values(f.read()), refdoc.EXPECTED)
            self.assertEqual(os.listdir(tmp), ["apa-reference.docx"])
