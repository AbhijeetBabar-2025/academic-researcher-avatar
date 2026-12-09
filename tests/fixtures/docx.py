"""DOCX helpers for tests: read paragraphs and parts, gate tests on Pandoc, and a synthetic reference document."""
import functools
import io
import os
import unittest
import xml.etree.ElementTree as ET
import zipfile

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_W = "{%s}" % W


def part(data, name):
    """The text of one zip entry, e.g. part(docx, "word/styles.xml")."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        return z.read(name).decode("utf-8")


def _on(el):
    return el is not None and el.get(_W + "val") not in ("0", "false")


def paragraphs(data):
    """Every w:p of word/document.xml: {"style": style id or None, "text": joined w:t, "italic": [italic run texts]}."""
    out = []
    for p in ET.fromstring(part(data, "word/document.xml")).iter(_W + "p"):
        ps = p.find("%spPr/%spStyle" % (_W, _W))
        italic = []
        for r in p.iter(_W + "r"):
            if _on(r.find("%srPr/%si" % (_W, _W))):
                italic.append("".join(t.text or "" for t in r.iter(_W + "t")))
        out.append({"style": None if ps is None else ps.get(_W + "val"),
                    "text": "".join(t.text or "" for t in p.iter(_W + "t")), "italic": italic})
    return out


def needs_pandoc(test):
    """Run the test only with Pandoc 2.9+; without it, skip, or fail when ARA_REQUIRE_PANDOC=1 (CI)."""
    @functools.wraps(test)
    def wrapper(*args, **kwargs):
        from ara.adapters import pandoc
        if pandoc.available():
            return test(*args, **kwargs)
        if os.environ.get("ARA_REQUIRE_PANDOC") == "1":
            raise AssertionError("ARA_REQUIRE_PANDOC=1 but Pandoc %s+ is missing; %s"
                                 % (".".join(map(str, pandoc.MIN_VERSION)), pandoc.INSTALL))
        raise unittest.SkipTest("Pandoc is not installed: " + pandoc.INSTALL)
    return wrapper


_CT = ('<?xml version="1.0" encoding="UTF-8"?>'
       '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
       '<Default Extension="xml" ContentType="application/xml" />'
       '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml" />'
       '<Override PartName="/word/styles.xml" '
       'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml" />'
       '<Override PartName="/word/document.xml" '
       'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml" />'
       '</Types>')
_RELS = ('<?xml version="1.0" encoding="UTF-8"?>'
         '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
         '<Relationship Id="rId1" '
         'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
         'Target="word/document.xml" /></Relationships>')
_DOC_RELS = ('<?xml version="1.0" encoding="UTF-8"?>'
             '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
             '<Relationship Id="rId1" '
             'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
             'Target="styles.xml" /></Relationships>')
_DOC = ('<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="%s" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<w:body><w:p><w:pPr><w:pStyle w:val="Title" /></w:pPr><w:r><w:t>Title</w:t></w:r></w:p>'
        '<w:sectPr><w:footnotePr><w:numRestart w:val="eachSect" /></w:footnotePr></w:sectPr>'
        '</w:body></w:document>' % W)
_THEME = ('<w:rFonts w:asciiTheme="majorHAnsi" w:eastAsiaTheme="majorEastAsia" w:hAnsiTheme="majorHAnsi" '
          'w:cstheme="majorBidi" />')


def _style(sid, name, ppr="", rpr="", extra=""):
    return ('<w:style w:type="paragraph" w:styleId="%s"><w:name w:val="%s" />%s<w:pPr>%s</w:pPr><w:rPr>%s</w:rPr>'
            '</w:style>' % (sid, name, extra, ppr, rpr))


def minimal_reference_docx(title_rpr=_THEME + '<w:sz w:val="56" /><w:szCs w:val="56" />', heading_color="0F4761"):
    """A small docx shaped like Pandoc's default reference.docx: its style ids, theme fonts, colours and sizes."""
    heading = ('<w:spacing w:before="360" w:after="80" />', _THEME + '<w:color w:val="%s" /><w:sz w:val="32" />'
               '<w:szCs w:val="32" />' % heading_color)
    styles = ('<?xml version="1.0" encoding="UTF-8"?><w:styles xmlns:w="%s">'
              '<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:asciiTheme="minorHAnsi" w:hAnsiTheme="minorHAnsi" />'
              '<w:sz w:val="22" /><w:szCs w:val="22" /></w:rPr></w:rPrDefault>'
              '<w:pPrDefault><w:pPr><w:spacing w:after="200" /></w:pPr></w:pPrDefault></w:docDefaults>' % W
              + _style("Normal", "Normal")
              + _style("BodyText", "Body Text", '<w:spacing w:before="180" w:after="180" />')
              + _style("FirstParagraph", "First Paragraph", extra='<w:basedOn w:val="BodyText" />')
              + _style("Compact", "Compact", '<w:spacing w:before="36" w:after="36" />')
              + _style("Title", "Title", '<w:spacing w:after="80" w:line="240" w:lineRule="auto" />', title_rpr)
              + _style("Heading1", "heading 1", *heading)
              + _style("Heading2", "heading 2", *heading)
              + _style("Heading3", "heading 3", *heading)
              + _style("Bibliography", "Bibliography")
              + '<w:style w:type="character" w:styleId="VerbatimChar"><w:name w:val="Verbatim Char" />'
                '<w:rPr><w:rFonts w:ascii="Consolas" w:hAnsi="Consolas" /><w:sz w:val="22" /></w:rPr></w:style>'
              + '</w:styles>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in (("[Content_Types].xml", _CT), ("_rels/.rels", _RELS), ("word/document.xml", _DOC),
                           ("word/_rels/document.xml.rels", _DOC_RELS), ("word/styles.xml", styles)):
            z.writestr(name, text)
    return buf.getvalue()


def pandoc31_reference_docx():
    """minimal_reference_docx with the styles of Pandoc 3.1's default reference.docx: a bold, theme-coloured Title."""
    return minimal_reference_docx(_THEME + '<w:b /><w:bCs /><w:color w:val="345A8A" w:themeColor="accent1" '
                                  'w:themeShade="B5" /><w:sz w:val="36" /><w:szCs w:val="36" />',
                                  heading_color='4F81BD" w:themeColor="accent1')
