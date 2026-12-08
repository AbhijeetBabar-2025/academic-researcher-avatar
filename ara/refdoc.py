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
from ara.util import Problem, report

PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "templates", "apa-reference.docx")

EXPECTED = {
    "font": "Times New Roman",
    "size": "24",
    "spacing": {"line": "480", "lineRule": "auto", "before": "0", "after": "0"},
    "title": {"jc": "center", "b": True, "before": "1440", "after": "480"},
    "first_line": {"BodyText": "720", "FirstParagraph": "720"},
    "bibliography": {"left": "720", "hanging": "720"},
    "headings": {
        "Heading1": {"jc": "center", "b": True, "i": False},
        "Heading2": {"jc": "left", "b": True, "i": False},
        "Heading3": {"jc": "left", "b": True, "i": True},
    },
    "new_styles": {
        "TitlePage": {"name": "Title Page", "jc": "center", "first_line": "0"},
        "PaperTitle": {"name": "Paper Title", "jc": "center", "b": True, "first_line": "0"},
    },
    "page": {"w": "12240", "h": "15840", "top": "1440", "right": "1440", "bottom": "1440", "left": "1440",
             "header": "720", "footer": "720"},
    "header": {"jc": "right", "field": "PAGE"},
}

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PR = "http://schemas.openxmlformats.org/package/2006/relationships"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"
HEADER = "word/header1.xml"
HEADER_TYPE = R + "/header"
HEADER_CT = "application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"
DATE = (1980, 1, 1, 0, 0, 0)
FONT_ATTRS = ("ascii", "hAnsi", "cs", "eastAsia")
SPACING = ("line", "lineRule", "before", "after")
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


def _w(name):
    return "{%s}%s" % (W, name)


def _local(tag):
    return tag.rsplit("}", 1)[-1]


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


def _on(el):
    return el is not None and el.get(_w("val")) not in ("0", "false", "off")


def _turn(rpr, name, on):
    for el in rpr.findall(_w(name)):
        rpr.remove(el)
    if on:
        _child(rpr, name)


def _styles(root):
    return {s.get(_w("styleId")): s for s in root.findall(_w("style"))}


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
    styles = _parse(parts["word/styles.xml"])
    _edit_styles(styles)
    rels = _parse(parts["word/_rels/document.xml.rels"])
    rid = _edit_rels(rels)
    doc = _parse(parts["word/document.xml"])
    _edit_document(doc, rid)
    types = _parse(parts["[Content_Types].xml"])
    _edit_content_types(types)
    parts.update({"word/styles.xml": _dump(styles), "word/_rels/document.xml.rels": _dump(rels),
                  "word/document.xml": _dump(doc), "[Content_Types].xml": _dump(types), HEADER: PAGE_FIELD_XML})
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as out:
        for name in names + [HEADER]:
            info = zipfile.ZipInfo(name, date_time=DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            out.writestr(info, parts[name])
    return buf.getvalue()


def _uniform(values):
    """The one value when all agree, else every distinct value (sorted), which never equals an EXPECTED value."""
    distinct = sorted(set(values), key=repr)
    return distinct[0] if len(distinct) == 1 else distinct


def _attrs(el, names):
    return {n: (None if el is None else el.get(_w(n))) for n in names}


def _ppr(style, name):
    return style.find("%s/%s" % (_w("pPr"), _w(name)))


def _rpr_on(style, name):
    return _on(style.find("%s/%s" % (_w("rPr"), _w(name))))


def key_values(docx):
    """The values EXPECTED names, read from a docx. Equal to EXPECTED exactly when the document follows it."""
    with zipfile.ZipFile(io.BytesIO(docx)) as z:
        read = z.read
        names = set(z.namelist())
        root = ET.fromstring(read("word/styles.xml"))
        doc = ET.fromstring(read("word/document.xml"))
        rels = ET.fromstring(read("word/_rels/document.xml.rels"))
        styles = _styles(root)
        dd = root.find(_w("docDefaults"))
        drpr = None if dd is None else dd.find("%s/%s" % (_w("rPrDefault"), _w("rPr")))
        dppr = None if dd is None else dd.find("%s/%s" % (_w("pPrDefault"), _w("pPr")))

        fonts = ["no default font"] if drpr is None or drpr.find(_w("rFonts")) is None else []
        for f in root.iter(_w("rFonts")):
            got = sorted(set(f.get(_w(a)) or "" for a in FONT_ATTRS))
            themed = [k for k in f.attrib if _local(k).lower().endswith("theme")]
            fonts.append(got[0] if len(got) == 1 and not themed else repr((got, themed)))
        sizes = ["no default size"] if drpr is None or None in (drpr.find(_w("sz")), drpr.find(_w("szCs"))) else []
        sizes += [el.get(_w("val")) for name in ("sz", "szCs") for el in root.iter(_w(name))]

        spacing = [("docDefaults", _attrs(None if dppr is None else dppr.find(_w("spacing")), SPACING))]
        spacing += [(sid, _attrs(_ppr(s, "spacing"), SPACING)) for sid, s in styles.items()
                    if s.get(_w("type")) == "paragraph" and sid != "Title"]
        # one dict when every paragraph style agrees, else the value of each style
        spacing = spacing[0][1] if all(d == spacing[0][1] for _, d in spacing) else dict(spacing)

        def style_props(sid):
            s = styles.get(sid)
            if s is None:
                return {"missing": True}
            name = s.find(_w("name"))
            color = s.find("%s/%s" % (_w("rPr"), _w("color")))
            props = {"name": None if name is None else name.get(_w("val")),
                     "jc": _attrs(_ppr(s, "jc"), ["val"])["val"], "b": _rpr_on(s, "b"), "i": _rpr_on(s, "i"),
                     "first_line": _attrs(_ppr(s, "ind"), ["firstLine"])["firstLine"]}
            return props if color is None else dict(props, color=color.get(_w("val")))

        def pick(props, keys):
            return {k: v for k, v in props.items() if k in keys or k in ("missing", "color")}

        title = styles.get("Title")
        sect = doc.find("%s/%s" % (_w("body"), _w("sectPr")))
        header = {"jc": None, "field": None}
        if sect is not None:
            if _on(sect.find(_w("titlePg"))):
                header["titlePg"] = True
            targets = {r.get("Id"): r.get("Target") for r in rels}
            for ref in sect.findall(_w("headerReference")):
                target = "word/" + (targets.get(ref.get("{%s}id" % R)) or "")
                if ref.get(_w("type")) == "default" and target in names:
                    hdr = ET.fromstring(read(target))
                    p = hdr.find(_w("p"))
                    header["jc"] = None if p is None else _attrs(p.find("%s/%s" % (_w("pPr"), _w("jc"))),
                                                                 ["val"])["val"]
                    instr = [s.get(_w("instr")) or "" for s in hdr.iter(_w("fldSimple"))]
                    instr += [t.text or "" for t in hdr.iter(_w("instrText"))]
                    words = "".join(instr).split()
                    header["field"] = words[0] if words else None

    return {
        "font": _uniform(fonts),
        "size": _uniform(sizes),
        "spacing": spacing,
        "title": ({"missing": True} if title is None else
                  dict(pick(style_props("Title"), ("jc", "b")), **_attrs(_ppr(title, "spacing"), ["before", "after"]))),
        "first_line": {sid: style_props(sid).get("first_line") for sid in EXPECTED["first_line"]},
        "bibliography": _attrs(_ppr(styles["Bibliography"], "ind") if "Bibliography" in styles else None,
                               ["left", "hanging"]),
        "headings": {sid: pick(style_props(sid), ("jc", "b", "i")) for sid in EXPECTED["headings"]},
        "new_styles": {sid: pick(style_props(sid), want) for sid, want in EXPECTED["new_styles"].items()},
        "page": dict(_attrs(None if sect is None else sect.find(_w("pgSz")), ["w", "h"]),
                     **_attrs(None if sect is None else sect.find(_w("pgMar")),
                              ["top", "right", "bottom", "left", "header", "footer"])),
        "header": header,
    }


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
