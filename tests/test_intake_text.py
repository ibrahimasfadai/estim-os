"""Intake's line pieces hold the page's text, so a quote of the page text checks on them. Driven through intake() on an
invented PDF whose font maps two letters to mathematical italic letters, which lie outside the Basic Multilingual
Plane, as a formula in a geotechnical memo prints them."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline.check import resolve_quote  # noqa: E402
from pipeline.intake import intake  # noqa: E402

CMAP = ("/CIDInit /ProcSet findresource begin 12 dict begin begincmap /CMapName /Test def "
        "1 begincodespacerange <00> <FF> endcodespacerange "
        "2 beginbfchar <77> <D835DC64> <4C> <D835DC3F> endbfchar endcmap "
        "CMapName currentdict /CMap defineresource pop end end")


def pdf(lines) -> bytes:
    """A one-page PDF in Helvetica whose ToUnicode map reads w as U+1D464 and L as U+1D43F."""
    content = "BT /F1 11 Tf 72 770 Td 14 TL " + " ".join(f"({t}) '" for t in lines) + " ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> "
            "/Contents 5 0 R >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /ToUnicode 6 0 R >>",
            f"<< /Length {len(content)} >>\nstream\n{content}\nendstream",
            f"<< /Length {len(CMAP)} >>\nstream\n{CMAP}\nendstream"]
    out, at = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        at.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    xref = len(out)
    out += (f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
            + b"".join(f"{a:010d} 00000 n \n".encode() for a in at))
    return out + f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()


def test_a_letter_outside_the_basic_plane_is_read_and_a_quote_of_it_checks(tmp_path):
    tender, run = tmp_path / "tender", tmp_path / "run"
    tender.mkdir()
    (tender / "PM Geoteknik.pdf").write_bytes(pdf(["Jordarten har torrskorpekaraktar (wL = 30 %)", "Grundlaggning"]))
    data = intake(tender, run, False)
    page = data["files"][0]["pages"][0]["text"]
    assert "(\U0001d464\U0001d43f = 30 %)" in page
    lines = json.loads((run / "b" / "lines" / "D1.json").read_text(encoding="utf-8"))
    assert resolve_quote(lines, 1, "torrskorpekaraktar (\U0001d464\U0001d43f = 30 %)")
