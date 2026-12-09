"""The APA 7 reference document (templates/apa-reference.docx) that Pandoc styles paper.docx with.

python3 -m ara.refdoc templates/apa-reference.docx  (make refdoc) takes Pandoc's default reference.docx and edits
only what EXPECTED names: Times New Roman 12 pt, double spacing, first-line and hanging indents, APA headings, two
title page styles, US Letter with 1-inch margins, and a right-aligned page number in the header.
The bytes depend on the Pandoc version, so tests compare key_values(), not bytes. build() is byte-deterministic.
"""
import io
import os
import sys
import xml.etree.ElementTree as ET
import zipfile

from ara.adapters import pandoc
from ara.refdoc_values import EXPECTED, FONT_ATTRS, R, W, _local, _styles, _w, key_values  # key_values: re-exported
from ara.util import Problem, report

PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "templates", "apa-reference.docx")

PR = "http://schemas.openxmlformats.org/package/2006/relationships"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"
HEADER = "word/header1.xml"
HEADER_TYPE = R + "/header"
HEADER_CT = "application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"
DATE = (1980, 1, 1, 0, 0, 0)
PAGE_FIELD_XML = ('<?xml version="1.0" encoding="UTF-8"?>\n<w:hdr xmlns:w="%s"><w:p><w:pPr><w:jc w:val="right" />'
                  '</w:pPr><w:r><w:fldChar w:fldCharType="begin" /></w:r><w:r><w:instrText xml:space="preserve"> PAGE '
                  '</w:instrText></w:r><w:r><w:fldChar w:fldCharType="separate" /></w:r><w:r><w:t>1</w:t></w:r><w:r>'
                  '<w:fldChar w:fldCharType="end" /></w:r></w:p></w:hdr>' % W).encode("utf-8")

# Schema order of the children edited here (ECMA-376 CT_Style, CT_PPr, CT_RPr, CT_SectPr), so inserts stay valid
_ORDER = {
    "style": "name aliases basedOn next link autoRedefine hidden uiPriority semiHidden unhideWhenUsed qFormat locked "
             "personal personalCompose personalReply rsid pPr rPr tblPr trPr tcPr tblStylePr",
    "pPr": "pStyle keepNext keepLines pageBreakBefore framePr widowControl numPr suppressLineNumbers pBdr shd tabs "
           "suppressAutoHyphens kinsoku wordWrap overflowPunct topLinePunct autoSpaceDE autoSpaceDN bidi "
           "adjustRightInd snapToGrid spacing ind contextualSpacing mirrorIndents suppressOverlap jc textDirection "
           "textAlignment textboxTightWrap outlineLvl divId cnfStyle rPr sectPr pPrChange",
    "rPr": "rStyle rFonts b bCs i iCs caps smallCaps strike dstrike outline shadow emboss imprint noProof snapToGrid "
           "vanish webHidden color spacing w kern position sz szCs highlight u effect bdr shd fitText vertAlign rtl "
           "cs em lang eastAsianLayout specVanish oMath",
    "sectPr": "headerReference footerReference footnotePr endnotePr type pgSz pgMar paperSrc pgBorders lnNumType "
              "pgNumType cols formProt vAlign noEndnote titlePg textDirection bidi rtlGutter docGrid printerSettings "
              "sectPrChange",
    "docDefaults": "rPrDefault pPrDefault",
}
_ORDER = {k: v.split() for k, v in _ORDER.items()}


def _parse(data):
    """Parse XML after registering its prefixes, so they survive serialisation."""
    for _, (prefix, uri) in ET.iterparse(io.BytesIO(data), events=("start-ns",)):
        try:
            ET.register_namespace(prefix, uri)
        except ValueError:  # a reserved ns<N> prefix: ElementTree picks its own
            pass
    return ET.fromstring(data)


def _dump(root):
    return ET.tostring(root, encoding="UTF-8", xml_declaration=True)


def _child(parent, name):
    """The w:<name> child of parent, created in schema order when missing."""
    el = parent.find(_w(name))
    if el is not None:
        return el
    order = _ORDER[_local(parent.tag)]
    rank = order.index(name)
    at = 0
    for i, c in enumerate(list(parent)):
        if _local(c.tag) in order and order.index(_local(c.tag)) < rank:
            at = i + 1
    el = ET.Element(_w(name))
    parent.insert(at, el)
    return el


def _set(el, **attrs):
    for k, v in attrs.items():
        el.set(_w(k), v)
    return el


def _turn(rpr, name, on):
    for el in rpr.findall(_w(name)):
        rpr.remove(el)
    if on:
        _child(rpr, name)


def _new_style(root, sid, name, bold):
    s = _styles(root).get(sid)
    if s is None:
        s = ET.SubElement(root, _w("style"))
    _set(s, type="paragraph", customStyle="1", styleId=sid)
    _set(_child(s, "name"), val=name)
    _set(_child(s, "basedOn"), val="Normal")
    _child(s, "qFormat")
    ppr = _child(s, "pPr")
    _set(_child(ppr, "ind"), firstLine="0")
    _set(_child(ppr, "jc"), val="center")
    _turn(_child(s, "rPr"), "b", bold)


def _edit_styles(root):
    dd = root.find(_w("docDefaults"))
    if dd is None:
        dd = ET.Element(_w("docDefaults"))
        root.insert(0, dd)
    rpr_default = _child(dd, "rPrDefault")
    drpr = rpr_default.find(_w("rPr"))
    if drpr is None:
        drpr = ET.SubElement(rpr_default, _w("rPr"))
    for name in ("rFonts", "sz", "szCs"):
        _child(drpr, name)
    ppr_default = _child(dd, "pPrDefault")
    dppr = ppr_default.find(_w("pPr"))
    if dppr is None:  # not "or": an Element with no children is falsy
        dppr = ET.SubElement(ppr_default, _w("pPr"))

    _new_style(root, "TitlePage", "Title Page", False)
    _new_style(root, "PaperTitle", "Paper Title", True)
    if "SourceCode" not in _styles(root):  # else Pandoc adds its own to every docx, with no APA spacing
        code = _set(ET.SubElement(root, _w("style")), type="paragraph", customStyle="1", styleId="SourceCode")
        _set(_child(code, "name"), val="Source Code")
        _set(_child(code, "basedOn"), val="Normal")
    styles = _styles(root)

    for f in root.iter(_w("rFonts")):
        for k in [k for k in f.attrib if _local(k).lower().endswith("theme")]:
            del f.attrib[k]
        _set(f, **{a: EXPECTED["font"] for a in FONT_ATTRS})
    for name in ("sz", "szCs"):
        for el in root.iter(_w(name)):
            _set(el, val=EXPECTED["size"])

    paragraph = [s for s in root.findall(_w("style")) if s.get(_w("type")) == "paragraph"]
    for ppr in [dppr] + [_child(s, "pPr") for s in paragraph]:
        _set(_child(ppr, "spacing"), **EXPECTED["spacing"])

    title = styles["Title"]
    _set(_child(_child(title, "pPr"), "spacing"), before=EXPECTED["title"]["before"],
         after=EXPECTED["title"]["after"])
    _set(_child(_child(title, "pPr"), "jc"), val=EXPECTED["title"]["jc"])
    _turn(_child(title, "rPr"), "b", EXPECTED["title"]["b"])
    _turn(_child(title, "rPr"), "color", False)  # Pandoc 3.1 colours the Title 345A8A; APA titles are black

    for sid, first in EXPECTED["first_line"].items():
        _set(_child(_child(styles[sid], "pPr"), "ind"), firstLine=first)
    _set(_child(_child(styles["Bibliography"], "pPr"), "ind"), **EXPECTED["bibliography"])

    for sid, want in EXPECTED["headings"].items():
        s = styles[sid]
        _set(_child(_child(s, "pPr"), "jc"), val=want["jc"])
        rpr = _child(s, "rPr")
        _turn(rpr, "b", want["b"])
        _turn(rpr, "i", want["i"])
        for el in rpr.findall(_w("color")):
            rpr.remove(el)


def _fresh_rid(rels):
    ids = [r.get("Id", "") for r in rels]
    n = max([int(i[3:]) for i in ids if i.startswith("rId") and i[3:].isdigit()] + [0]) + 1
    return "rId%d" % n


def _edit_rels(rels):
    for r in rels.findall("{%s}Relationship" % PR):
        if r.get("Type") == HEADER_TYPE and r.get("Target") == "header1.xml":
            return r.get("Id")
    rid = _fresh_rid(rels.findall("{%s}Relationship" % PR))
    ET.SubElement(rels, "{%s}Relationship" % PR, {"Type": HEADER_TYPE, "Id": rid, "Target": "header1.xml"})
    return rid


def _edit_content_types(types):
    for o in types.findall("{%s}Override" % CT):
        if o.get("PartName") == "/" + HEADER:
            return
    ET.SubElement(types, "{%s}Override" % CT, {"PartName": "/" + HEADER, "ContentType": HEADER_CT})


def _edit_document(doc, rid):
    body = doc.find(_w("body"))
    sect = body.find(_w("sectPr"))
    if sect is None:
        sect = ET.SubElement(body, _w("sectPr"))
    for el in sect.findall(_w("titlePg")):
        sect.remove(el)
    for el in sect.findall(_w("headerReference")):
        if el.get(_w("type")) == "default":
            sect.remove(el)
    ref = ET.Element(_w("headerReference"))
    _set(ref, type="default")
    ref.set("{%s}id" % R, rid)
    sect.insert(0, ref)
    p = EXPECTED["page"]
    _set(_child(sect, "pgSz"), w=p["w"], h=p["h"])
    _set(_child(sect, "pgMar"), top=p["top"], right=p["right"], bottom=p["bottom"], left=p["left"],
         header=p["header"], footer=p["footer"], gutter="0")


def build(default_docx):
    """Pandoc's default reference.docx edited to APA 7. The same input always gives the same bytes."""
    with zipfile.ZipFile(io.BytesIO(default_docx)) as src:
        names = [i.filename for i in src.infolist() if i.filename != HEADER]
        parts = {n: src.read(n) for n in names}
    # Each part is dumped before the next is parsed: _parse registers prefixes globally, and the rels and content
    # types parts both use the default prefix for different namespaces, so a later parse would rename the earlier
    styles = _parse(parts["word/styles.xml"])
    _edit_styles(styles)
    parts["word/styles.xml"] = _dump(styles)
    rels = _parse(parts["word/_rels/document.xml.rels"])
    rid = _edit_rels(rels)
    parts["word/_rels/document.xml.rels"] = _dump(rels)
    doc = _parse(parts["word/document.xml"])
    _edit_document(doc, rid)
    parts["word/document.xml"] = _dump(doc)
    types = _parse(parts["[Content_Types].xml"])
    _edit_content_types(types)
    parts["[Content_Types].xml"] = _dump(types)
    parts[HEADER] = PAGE_FIELD_XML
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as out:
        for name in names + [HEADER]:
            info = zipfile.ZipInfo(name, date_time=DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            out.writestr(info, parts[name])
    return buf.getvalue()


def main(argv):
    """python3 -m ara.refdoc <out.docx>: build the reference document from the installed Pandoc."""
    if len(argv) != 1:
        print("usage: python3 -m ara.refdoc templates/apa-reference.docx", file=sys.stderr)
        return 2
    out = argv[0]
    tmp = "%s.tmp.%d" % (out, os.getpid())
    try:
        found = pandoc.available()
        if not found:
            raise Problem("Pandoc 2.9 or newer is needed to build the reference document",
                          "the reference document is Pandoc's default reference.docx with the APA 7 styles applied",
                          "install Pandoc (%s), then run: make refdoc" % pandoc.INSTALL)
        data = build(pandoc.default_reference_docx())
        if key_values(data) != EXPECTED:
            raise Problem("the reference document built from Pandoc %s does not match refdoc.EXPECTED" % found[1],
                          "this Pandoc's reference.docx has a shape ara.refdoc does not edit",
                          "compare key_values() with EXPECTED and extend build(); %s was left as it was" % out)
        try:
            with open(tmp, "wb") as f:
                f.write(data)
            os.replace(tmp, out)
        except OSError as e:
            raise Problem("could not write %s: %s" % (out, e), "it is written to a temporary file that then "
                          "replaces it, so %s was left as it was" % out,
                          "check that the folder is writable and the disk has space, then run: make refdoc")
    except Problem as p:
        report(p)
        return 1
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    print("wrote %s (from Pandoc %s)" % (out, found[1]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
