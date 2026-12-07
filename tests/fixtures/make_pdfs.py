"""Writes the PDF fixtures in tests/fixtures/pdf/ (committed; run again only to regenerate them).

  python3 tests/fixtures/make_pdfs.py

Text PDFs come from a minimal stdlib writer (Helvetica, one BT/Tj/ET stream per page, correct xref).
Only the two encrypted fixtures need pypdf; it is skipped, with a message, when pypdf is not installed.
Tests import build_pdf() to make throwaway PDFs, for example 301 tiny pages for the page limit.
"""
import os


def _esc(s):
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def build_pdf(pages):
    """pages: list of strings; a string is a page of text lines (split on newline), "" an empty page."""
    n = len(pages)
    objs = {1: b"<< /Type /Catalog /Pages 2 0 R >>",
            2: ("<< /Type /Pages /Count %d /Kids [%s] >>" % (
                n, " ".join("%d 0 R" % (4 + 2 * i) for i in range(n)))).encode("ascii"),
            3: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"}
    for i, text in enumerate(pages):
        page_id, stream_id = 4 + 2 * i, 5 + 2 * i
        lines = [l for l in text.split("\n") if l]
        body = ""
        if lines:
            body = "BT /F1 12 Tf 14 TL 72 720 Td " + " T* ".join("(%s) Tj" % _esc(l) for l in lines) + " ET"
        data = body.encode("latin-1")
        objs[page_id] = ("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                         "/Resources << /Font << /F1 3 0 R >> >> /Contents %d 0 R >>" % stream_id).encode("ascii")
        objs[stream_id] = b"<< /Length %d >>\nstream\n" % len(data) + data + b"\nendstream"
    out = bytearray(b"%PDF-1.4\n")
    offsets = {}
    for oid in sorted(objs):
        offsets[oid] = len(out)
        out += b"%d 0 obj\n" % oid + objs[oid] + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    for oid in sorted(objs):
        out += b"%010d 00000 n \n" % offsets[oid]
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return bytes(out)


TEXT_PAGES = ["Corpus Paper One\ndoi: 10.5555/corpus-1\nFamily firms keep control across generations.",
              "Second page: Succession planning reduces conflict in owner-managed firms."]


def main(outdir=None):
    outdir = outdir or os.path.join(os.path.dirname(os.path.abspath(__file__)), "pdf")
    os.makedirs(outdir, exist_ok=True)
    files = {"text.pdf": build_pdf(TEXT_PAGES),
             "scan.pdf": build_pdf([""]),
             "nodoi.pdf": build_pdf(["Untitled working paper\nNo identifier appears in this text."])}
    for name, data in files.items():
        with open(os.path.join(outdir, name), "wb") as f:
            f.write(data)
    try:
        from pypdf import PdfReader, PdfWriter
    except ImportError:
        print("pypdf is not installed: encrypted.pdf and owner-only.pdf not written (python3 -m venv .venv && "
              ".venv/bin/pip install --require-hashes -r requirements.txt)")
        return
    w = PdfWriter()
    for page in PdfReader(os.path.join(outdir, "text.pdf")).pages:
        w.add_page(page)
    w.encrypt("secret")
    with open(os.path.join(outdir, "encrypted.pdf"), "wb") as f:
        w.write(f)
    w = PdfWriter()  # owner password only: anyone can open it, so it must extract normally
    for page in PdfReader(os.path.join(outdir, "text.pdf")).pages:
        w.add_page(page)
    w.encrypt(user_password="", owner_password="owner")
    with open(os.path.join(outdir, "owner-only.pdf"), "wb") as f:
        w.write(f)


if __name__ == "__main__":
    main()
