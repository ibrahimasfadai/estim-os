"""A page that is a picture, a scan, prints no text. Intake reads it with Tesseract, so its lines carry boxes on the
words and a quote from it is checked and boxed like any other. A quote that is not on the page is still dropped.
The page is drawn from invented text and saved as a PDF with no text layer."""
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline.check import _norm, build, resolve_quote  # noqa: E402
from pipeline.intake import FONT, intake  # noqa: E402

TEXT = ["Elcentralen placeras i förrådet på entréplan.", "Kabelstegar monteras ovan undertak i korridoren.",
        "Samtliga uttag i köket ska vara jordade, 16 A.", "Ljusarmaturer i trapphuset styrs av närvarogivare."]
W, H = 1654, 2339    # A4 at 200 dpi


def scan(path: Path) -> list[list[float]]:
    """TEXT drawn as a picture on an A4 page, saved as a PDF with no text layer. Returns each line's ink box in
    percent of the page."""
    page, font, boxes = Image.new("L", (W, H), 255), ImageFont.truetype(str(FONT), 36), []
    for i, t in enumerate(TEXT):
        ink = Image.new("L", (W, H), 0)
        ImageDraw.Draw(ink).text((160, 300 + 110 * i), t, fill=255, font=font)
        page.paste(0, mask=ink)
        x0, y0, x1, y1 = ink.getbbox() or (0, 0, 0, 0)
        boxes.append([100 * x0 / W, 100 * y0 / H, 100 * (x1 - x0) / W, 100 * (y1 - y0) / H])
    page.save(path, "PDF", resolution=200)
    return boxes


def test_a_scanned_page_gets_lines_on_its_words_and_its_quotes_are_checked(tmp_path):
    tender = tmp_path / "tender"
    tender.mkdir()
    drawn = scan(tender / "Inskannad beskrivning.pdf")
    data = intake(tender, tmp_path / "run", False)
    page = data["files"][0]["pages"][0]
    lines = json.loads((tmp_path / "run" / "b" / "lines" / "D1.json").read_text())
    assert [_norm(t) for t in TEXT] == [_norm(ln[4]) for ln in lines[0]]
    assert _norm(page["text"]) == _norm("".join(TEXT))
    assert page["ocr"] is True
    for (x, y, w, h, _), box in zip(lines[0], drawn, strict=True):    # each edge within 0.3 % of the page
        assert all(abs(a - b) < 0.3 for a, b in zip((x, y, x + w, y + h), (box[0], box[1], box[0] + box[2],
                                                                            box[1] + box[3]), strict=True))

    true, false = "monteras ovan undertak i korridoren", "monteras ovan undertak i trapphuset"
    draft = {"krav": [{"id": "K1", "kind": "arbete", "text": "", "refs": [{"d": "D1", "p": 1, "q": true},
                                                                      {"d": "D1", "p": 1, "q": false}]}]}
    bundle, report = build(draft, data, {"D1": lines}, "test", "2026-01-01T00:00:00+00:00")
    assert bundle["krav"][0]["refs"] == [{"d": "D1", "p": 1, "q": true}]
    assert [(d["ref"]["q"], d["why"]) for d in report["dropped"]] == [(false, "quote not found")]
    [rect] = resolve_quote(lines, 1, true) or [[]]
    x, y, w, h = rect
    line = drawn[1]
    assert line[0] < x and x + w <= line[0] + line[2] + 1 and abs(y - line[1]) < 0.3
