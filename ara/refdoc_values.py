"""What the APA 7 reference document must hold (EXPECTED) and how it is read back from a docx (key_values).

Split from ara.refdoc to keep each file small; ara.refdoc re-exports EXPECTED and key_values.
Compact (tight lists, table cells) is based on BodyText, so it gets an explicit first-line indent of 0.
"""
import io
import xml.etree.ElementTree as ET
import zipfile

EXPECTED = {
    "font": "Times New Roman",
    "size": "24",
    "spacing": {"line": "480", "lineRule": "auto", "before": "0", "after": "0"},
    "title": {"jc": "center", "b": True, "before": "1440", "after": "480"},
    "first_line": {"BodyText": "720", "FirstParagraph": "720", "Compact": "0"},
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
FONT_ATTRS = ("ascii", "hAnsi", "cs", "eastAsia")
SPACING = ("line", "lineRule", "before", "after")


def _w(name):
    return "{%s}%s" % (W, name)


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _on(el):
    return el is not None and el.get(_w("val")) not in ("0", "false", "off")


def _styles(root):
    return {s.get(_w("styleId")): s for s in root.findall(_w("style"))}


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
