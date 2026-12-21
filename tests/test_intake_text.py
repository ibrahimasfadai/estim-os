"""Intake's line pieces hold the page's text, so a quote of the page text checks on them. Driven through intake() on an
invented PDF whose font maps two letters to mathematical italic letters, which lie outside the Basic Multilingual
Plane, as a formula in a geotechnical memo prints them.

A printed line is one piece, its commas and underscores too, whose ink sits lower than the letters', so a quote across
a comma is checked and kept on one line as printed, as an electrical description prints "MCB, MCCB".

A note typed over a page is in the page's text after the printed lines, each of its lines over the note's box on the
page as it is shown, so a quote of it checks there; the text of a mark of another kind, which the page does not show,
is not. On a page read from its picture the note is there once, though the reader sees it drawn. A file is read as a PDF
by its content whatever its name, as a sheet saved as `Plan 3. pdf`."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline.check import place, resolve_quote  # noqa: E402
from pipeline.intake import intake, workers  # noqa: E402

CMAP = ("/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /Test def "
        "1 begincodespacerange <00> <FF> endcodespacerange "
        "2 beginbfchar <77> <D835DC64> <4C> <D835DC3F> endbfchar endcmap "
        "CMapName currentdict /CMap defineresource pop end end")


def pdf(lines, annots=(), rotate=0) -> bytes:
    """A one-page A4 PDF in Helvetica whose ToUnicode map reads w as U+1D464 and L as U+1D43F, shown turned by
    `rotate` degrees, with the annotation dictionaries `annots`."""
    content = "BT /F1 11 Tf 72 770 Td 14 TL " + " ".join(f"({t}) '" for t in lines) + " ET"
    kids = " ".join(f"{7 + i} 0 R" for i in range(len(annots)))
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Rotate {rotate} /Annots [{kids}] "
            "/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /ToUnicode 6 0 R >>",
            f"<< /Length {len(content)} >>\nstream\n{content}\nendstream",
            f"<< /Length {len(CMAP)} >>\nstream\n{CMAP}\nendstream", *annots]
    out, at = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        at.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    xref = len(out)
    out += (f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
            + b"".join(f"{a:010d} 00000 n \n".encode() for a in at))
    return out + f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()


def annot(subtype: str, rect: str, contents: str, size: int = 10) -> str:
    """An annotation dictionary whose text is `contents`, written as UTF-16 as a PDF writes text outside Latin-1, a lone
    half of a character as a broken file holds it."""
    return (f"<< /Type /Annot /Subtype /{subtype} /Rect [{rect}] /DA (/Helv {size} Tf 0 g) "
            f"/Contents <FEFF{contents.encode('utf-16-be', 'surrogatepass').hex()}> >>")


def read(tmp_path: Path, name: str, raw: bytes):
    tender, run = tmp_path / "tender", tmp_path / "run"
    tender.mkdir()
    (tender / name).write_bytes(raw)
    data = intake(tender, run, False, workers())
    lines = run / "b" / "lines" / "D1.json"
    return data["files"][0], json.loads(lines.read_text(encoding="utf-8")) if lines.is_file() else None


def test_a_letter_outside_the_basic_plane_is_read_and_a_quote_of_it_checks(tmp_path):
    tender, run = tmp_path / "tender", tmp_path / "run"
    tender.mkdir()
    (tender / "PM Geoteknik.pdf").write_bytes(pdf(["Jordarten har torrskorpekaraktar (wL = 30 %)", "Grundlaggning"]))
    data = intake(tender, run, False, workers())
    page = data["files"][0]["pages"][0]["text"]
    assert "(\U0001d464\U0001d43f = 30 %)" in page
    lines = json.loads((run / "b" / "lines" / "D1.json").read_text(encoding="utf-8"))
    assert resolve_quote(lines, 1, "torrskorpekaraktar (\U0001d464\U0001d43f = 30 %)")


def test_a_printed_line_is_one_piece_with_its_commas_and_a_quote_across_a_comma_stays_on_one_line(tmp_path):
    rows = ["Dimensionering av kablar, sakringar,", "MCB, MCCB, spanningsfall samt utlosningsvillkor",
            "handlingar som ritningar, beskrivning,", "scheman, berakningar och myndighetskontakter",
            "KV01_GT41_FS och KV01_GT42_FS"]
    _, lines = read(tmp_path, "E-BSK.pdf", pdf(rows))
    assert lines and [box[4] for box in lines[0]] == rows
    ref = {"d": "D1", "p": 1, "line": 2, "endLine": 2, "q": "MCB, MCCB, spanningsfall"}
    assert place(ref, {"D1": lines}) == (1, "MCB, MCCB, spanningsfall")


@pytest.mark.parametrize("rotate, box", [
    (0, [67.227, 12.114, 26.891, 4.751]),     # x 400-560 of 595 points, y 700-740 of 842 from the foot
    (90, [83.135, 67.227, 4.751, 26.891]),    # turned a quarter clockwise: the page's foot is its left edge
])
def test_a_note_typed_over_the_page_is_in_its_text_where_it_stands_and_a_quote_of_it_checks(tmp_path, rotate, box):
    raw = pdf(["Plan 3, kraft och belysning i garaget", "Skala 1:100"], [
        annot("FreeText", "400 700 560 740", "Ändras: uttaget flyttas\r\r enligt mötet 4 maj"),
        annot("Square", "60 60 20 40", "QX17"),                     # a CAD program's copy of text it drew as lines
        annot("Highlight", "72 760 300 772", "Gäller det även plan 4?"),     # a comment in a pop-up
        annot("FreeText", "72 100 200 130", "Kabel\ud800 dras i tak")], rotate)
    f, lines = read(tmp_path, "Plan 3.pdf", raw)
    printed, note, rest = f["pages"][0]["text"].partition("\nÄndras: uttaget flyttas")
    assert sorted(printed.splitlines()) == ["Plan 3, kraft och belysning i garaget", "Skala 1:100"]
    assert note and rest == "\nenligt mötet 4 maj\nKabel dras i tak"
    assert resolve_quote(lines, 1, "Ändras: uttaget flyttas") == [box]
    assert resolve_quote(lines, 1, "enligt mötet 4 maj") == [box]
    assert resolve_quote(lines, 1, "QX17") is None and resolve_quote(lines, 1, "plan 4?") is None


def test_a_note_on_a_page_read_from_its_picture_is_in_its_text_once(tmp_path):
    note = annot("FreeText", "100 600 500 700", "Utgår helt\r enligt mötet 4 maj", 24)
    page = read(tmp_path, "Plan 3.pdf", pdf([], [note]))[0]["pages"][0]
    assert page["ocr"] and page["text"] == "Utgår helt\nenligt mötet 4 maj"


@pytest.mark.parametrize("name, junk, kind", [
    ("Plan 3. pdf", 0, "pdf"),
    ("Plan 3", 1024, "pdf"),            # pdfium finds the header when it starts within the first 1024 bytes
    ("Plan 3", 1025, "unread"),
])
def test_a_pdf_is_known_by_its_content_whatever_its_name(tmp_path, name, junk, kind):
    f, _ = read(tmp_path, name, b"\0" * junk + pdf(["Plan 3, uttag och belysning i garaget"]))
    assert (f["kind"], f.get("reason")) == (kind, None if kind == "pdf" else "type")
    assert [p["text"] for p in f["pages"]] == (["Plan 3, uttag och belysning i garaget"] if kind == "pdf" else [])
