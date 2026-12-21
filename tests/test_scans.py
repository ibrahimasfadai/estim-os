"""Which PDF pages intake reads from their picture, and what it keeps. Every page is drawn from invented text.

A scan prints no text, or a few characters such as a page number: Tesseract reads it, so its lines carry boxes on the
words and a quote from it is checked and boxed like any other. A quote that is not on the page is still dropped.
A page that draws its text as vector outlines and prints only a short title is read the same way, and its title stays
as printed: it holds a §, which the Swedish model cannot write, and the reading of it is not added again.
A page that prints its text keeps its printed lines and text even when it draws many paths, as a plan does.
A label printed at a slant over a page read from its picture, as a staging plan prints one, leaves the picture's words
beside it in the page's lines.
An image file (PNG, JPEG, TIFF) is one such page: read by Tesseract, and sent to the model as the picture it is, its
see-through parts laid on white. A file of several pictures gives its first, and the rest are listed as not read. A
picture that PIL refuses, too large or broken, makes its file unread, and the rest of the tender is read.
A picture on which Tesseract finds nothing, such as the blank back of a scanned sheet, gives its page no text, the file
check counts that page, and the rest of the tender is read. A Tesseract without its language model still ends the
reading."""
import ctypes
import hashlib
import io
import json
import math
import sys
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
import pytest
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline import intake as intake_module  # noqa: E402
from pipeline.check import _norm, build, resolve_quote  # noqa: E402
from pipeline.intake import FONT, file_check, intake, workers  # noqa: E402
from pipeline.read import tender_parts  # noqa: E402

TEXT = ["Elcentralen placeras i förrådet på entréplan.", "Kabelstegar monteras ovan undertak i korridoren.",
        "Samtliga uttag i köket ska vara jordade, 16 A.", "Ljusarmaturer i trapphuset styrs av närvarogivare."]
W, H, PT = 1654, 2339, 72 / 200    # A4 at 200 dpi, and the size of a pixel in points


def drawn() -> tuple[Image.Image, list[list[float]]]:
    """TEXT drawn on an A4 page, and each line's ink box in percent of the page."""
    page, font, boxes = Image.new("L", (W, H), 255), ImageFont.truetype(str(FONT), 36), []
    for i, t in enumerate(TEXT):
        ink = Image.new("L", (W, H), 0)
        ImageDraw.Draw(ink).text((160, 300 + 110 * i), t, fill=255, font=font)
        page.paste(0, mask=ink)
        x0, y0, x1, y1 = ink.getbbox() or (0, 0, 0, 0)
        boxes.append([100 * x0 / W, 100 * y0 / H, 100 * (x1 - x0) / W, 100 * (y1 - y0) / H])
    return page, boxes


def printed(pdf, page, text: str, x: float, y: float, size: float = 14, turn: float = 0) -> None:
    """`text` printed on the page in Helvetica `size`, its baseline from (x, y) points from the bottom left, turned
    `turn` degrees counterclockwise."""
    obj = pdfium_c.FPDFPageObj_NewTextObj(pdf.raw, b"Helvetica", size)
    buf = ctypes.create_string_buffer((text + "\0").encode("utf-16-le"))
    pdfium_c.FPDFText_SetText(obj, ctypes.cast(buf, ctypes.POINTER(pdfium_c.FPDF_WCHAR)))
    cos, sin = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    pdfium_c.FPDFPageObj_Transform(obj, cos, sin, -sin, cos, x, y)
    pdfium_c.FPDFPage_InsertObject(page.raw, obj)


def scan(path: Path, stamp: str = "") -> list[list[float]]:
    """The drawn page saved as a PDF with no text layer, or with only `stamp` printed at its foot."""
    img, boxes = drawn()
    raw = io.BytesIO()
    img.save(raw, "PDF", resolution=200)
    pdf = pdfium.PdfDocument(raw.getvalue())
    page = pdf[0]
    if stamp:
        printed(pdf, page, stamp, 280, 40)
        page.gen_content()
    pdf.save(str(path))
    return boxes


def outlines(path: Path, title: str) -> None:
    """The drawn page as vector paths, one filled rectangle per run of ink in a row of pixels, under `title` printed
    as text."""
    img, _ = drawn()
    pdf = pdfium.PdfDocument.new()
    page, ink = pdf.new_page(W * PT, H * PT), img.point([1] * 128 + [0] * 128).tobytes()
    for y in range(H):
        row, x = ink[y * W:(y + 1) * W], 0
        while (x := row.find(1, x)) >= 0:
            end = row.find(0, x)
            end = W if end < 0 else end
            rect = pdfium_c.FPDFPageObj_CreateNewRect(x * PT, (H - y - 1) * PT, (end - x) * PT, PT)
            pdfium_c.FPDFPageObj_SetFillColor(rect, 0, 0, 0, 255)
            pdfium_c.FPDFPath_SetDrawMode(rect, pdfium_c.FPDF_FILLMODE_WINDING, False)
            pdfium_c.FPDFPage_InsertObject(page.raw, rect)
            x = end
    printed(pdf, page, title, 58, H * PT - 60)
    page.gen_content()
    pdf.save(str(path))


def plan(path: Path, legend: list[str], walls: int) -> None:
    """A plan: `walls` short strokes drawn as paths, and `legend` printed as text in its corner."""
    pdf = pdfium.PdfDocument.new()
    page = pdf.new_page(W * PT, H * PT)
    for i in range(walls):
        x, y = 40 + (i % 60) * 8, 300 + (i // 60) * 8
        wall = pdfium_c.FPDFPageObj_CreateNewPath(x, y)
        pdfium_c.FPDFPath_LineTo(wall, x + 6, y + (i % 2) * 6)
        pdfium_c.FPDFPageObj_SetStrokeColor(wall, 0, 0, 0, 255)
        pdfium_c.FPDFPath_SetDrawMode(wall, 0, True)
        pdfium_c.FPDFPage_InsertObject(page.raw, wall)
    for i, t in enumerate(legend):
        printed(pdf, page, t, 400, 220 - 20 * i)
    page.gen_content()
    pdf.save(str(path))


def slanted(path: Path) -> None:
    """A picture of a plan with the room name Verkstad, and "Omrade klart" printed at a slant beside it, so that the
    box of the whole label would cover the name and the box of each word does not."""
    img, font = Image.new("L", (W, H), 255), ImageFont.truetype(str(FONT), 36)
    ink = Image.new("L", (W, H), 0)
    ImageDraw.Draw(ink).text((1000, 1300), "Verkstad", fill=255, font=font)
    img.paste(0, mask=ink)
    x0, _, _, y1 = ink.getbbox() or (0, 0, 0, 0)
    raw = io.BytesIO()
    img.save(raw, "PDF", resolution=200)
    pdf = pdfium.PdfDocument(raw.getvalue())
    page = pdf[0]
    printed(pdf, page, "Omrade klart", x0 * PT - 80, (H - y1) * PT - 5, size=24, turn=30)
    page.gen_content()
    pdf.save(str(path))


def read(tmp_path: Path, make) -> tuple[dict, list, dict]:
    """The intake of a tender of one file made by `make(path)`: its first page, that page's lines and the manifest."""
    tender = tmp_path / "tender"
    tender.mkdir()
    make(tender / "Sida.pdf")
    data = intake(tender, tmp_path / "run", False, workers())
    b = tmp_path / "run" / "b"
    lines = json.loads((b / "lines" / "D1.json").read_text())
    return data["files"][0]["pages"][0], lines[0], json.loads((b / "manifest.json").read_text())["docs"]["D1"]


def test_a_scanned_page_gets_lines_on_its_words_and_its_quotes_are_checked(tmp_path):
    tender = tmp_path / "tender"
    tender.mkdir()
    boxes = scan(tender / "Inskannad beskrivning.pdf")
    data = intake(tender, tmp_path / "run", False, workers())
    page = data["files"][0]["pages"][0]
    lines = json.loads((tmp_path / "run" / "b" / "lines" / "D1.json").read_text())
    assert [_norm(t) for t in TEXT] == [_norm(ln[4]) for ln in lines[0]]
    assert _norm(page["text"]) == _norm("".join(TEXT))
    assert page["ocr"] is True
    for (x, y, w, h, _), box in zip(lines[0], boxes, strict=True):    # each edge within 0.3 % of the page
        assert all(abs(a - b) < 0.3 for a, b in zip((x, y, x + w, y + h), (box[0], box[1], box[0] + box[2],
                                                                            box[1] + box[3]), strict=True))

    true, false = "monteras ovan undertak i korridoren", "monteras ovan undertak i trapphuset"
    draft = {"krav": [{"id": "K1", "kind": "arbete", "text": "", "refs": [{"d": "D1", "p": 1, "q": true},
                                                                      {"d": "D1", "p": 1, "q": false}]}]}
    bundle, report, _ = build(draft, data, {"D1": lines}, "test", "2026-01-01T00:00:00+00:00", {}, {})
    assert bundle["krav"][0]["refs"] == [{"d": "D1", "p": 1, "q": true}]
    assert [(d["ref"]["q"], d["why"]) for d in report["dropped"]] == [(false, "quote not found")]
    [rect] = resolve_quote(lines, 1, true) or [[]]
    x, y, w, h = rect
    line = boxes[1]
    assert line[0] < x and x + w <= line[0] + line[2] + 1 and abs(y - line[1]) < 0.3


def test_a_scan_that_prints_only_a_page_number_is_read_from_its_picture(tmp_path):
    page, lines, manifest = read(tmp_path, lambda path: scan(path, stamp="Sida 1 av 3"))
    texts = [ln[4] for ln in lines]
    assert page["ocr"] is True and manifest["ocr"] == [1]
    assert _norm("".join(texts)) == _norm(page["text"]) == _norm("Sida 1 av 3" + "".join(TEXT))
    assert [_norm(t) for t in texts[-len(TEXT):]] == [_norm(t) for t in TEXT]


def test_a_page_of_text_drawn_as_outlines_under_a_printed_title_is_read_from_its_picture(tmp_path):
    title = "Dörrkort 2, se § 4.3 i beskrivningen"
    page, lines, manifest = read(tmp_path, lambda path: outlines(path, title))
    texts = [ln[4] for ln in lines]
    assert page["ocr"] is True and manifest["ocr"] == [1]
    assert _norm("".join(texts)) == _norm(page["text"]) == _norm(title + "".join(TEXT))
    assert [_norm(t) for t in texts[-len(TEXT):]] == [_norm(t) for t in TEXT]


def test_a_label_printed_at_a_slant_over_a_picture_leaves_the_words_of_the_picture_beside_it(tmp_path):
    page, lines, _ = read(tmp_path, slanted)
    assert page["ocr"] and "Verkstad" in [ln[4] for ln in lines]


def test_a_plan_that_prints_its_legend_keeps_its_printed_lines_and_is_not_read_from_its_picture(tmp_path):
    legend = ["Teckenförklaring", "E1 Eluttag 2-vägs 16 A", "E2 Eluttag 3-vägs 16 A", "B1 Belysningsarmatur LED",
              "B2 Nödbelysning", "S1 Strömställare"]
    page, lines, manifest = read(tmp_path, lambda path: plan(path, legend, walls=3000))
    assert "ocr" not in page and "ocr" not in manifest
    assert [_norm(ln[4]) for ln in lines] == [_norm(t) for t in legend]
    assert _norm(page["text"]) == _norm("".join(legend))


@pytest.mark.parametrize("name, mode", [("Skiss.png", "L"), ("Foto.jpeg", "RGB"), ("Ritning.tif", "1")])
def test_an_image_file_is_one_page_read_from_its_picture_and_sent_to_the_model_as_that_picture(tmp_path, name, mode):
    tender = tmp_path / "tender"
    tender.mkdir()
    img, boxes = drawn()
    img = img.resize((W * 3 // 2, H * 3 // 2), Image.Resampling.LANCZOS)     # scanned at 300 dpi
    img.convert(mode).save(tender / name, dpi=(300, 300))
    data = intake(tender, tmp_path / "run", False, workers())
    [f] = data["files"]
    b = tmp_path / "run" / "b"
    lines = json.loads((b / "lines" / "D1.json").read_text())
    assert f["kind"] == "image" and len(f["pages"]) == len(lines) == 1
    page = f["pages"][0]
    assert (page["w"], page["h"], page["ocr"]) == (595, 842, True) and "drawing" not in page   # A4 at 300 dpi
    assert [_norm(ln[4]) for ln in lines[0]] == [_norm(t) for t in TEXT] and _norm(page["text"]) == _norm("".join(TEXT))
    assert json.loads((b / "manifest.json").read_text())["docs"]["D1"]["ocr"] == [1]

    true, false = "Samtliga uttag i köket ska vara jordade", "Samtliga uttag i hallen ska vara jordade"
    draft = {"flags": [{"id": "F1", "kind": "notering", "title": "", "desc": "", "posts": [],
                        "refs": [{"d": "D1", "p": 1, "q": true}, {"d": "D1", "p": 1, "q": false}]}]}
    bundle, report, _ = build(draft, data, {"D1": lines}, "test", "2026-01-01T00:00:00+00:00", {}, {})
    assert bundle["flags"][0]["refs"] == [{"d": "D1", "p": 1, "q": true}]
    assert [d["ref"]["q"] for d in report["dropped"]] == [false]
    [(x, y, _, _)] = resolve_quote(lines, 1, true) or [[]]
    assert abs(y - boxes[2][1]) < 0.3 and abs(x - boxes[2][0]) < 0.3                          # on the drawn words
    assert (bundle["docs"][0]["kind"], bundle["files"][0].get("doc")) == ("pdf", "D1") and "unrendered" not in bundle

    parts, files = tender_parts(data, b.parent)
    picture = hashlib.sha256((b / "pages" / "D1-1.webp").read_bytes()).hexdigest()
    assert parts[1:] == [{"text": f"[bifogad bild: D1 | {name}]"},
                         {"inline_data": {"mime_type": "image/webp", "sha256": picture}}]
    assert files == {picture: b / "pages" / "D1-1.webp"}
    assert Image.open(b / "pages" / "D1-1.webp").size == (1400, round(1400 * img.height / img.width))


def note(text: str, size: tuple[int, int] = (900, 300)) -> Image.Image:
    """One line of text drawn large on a small white picture."""
    img = Image.new("L", size, 255)
    ImageDraw.Draw(img).text((40, 110), text, fill=0, font=ImageFont.truetype(str(FONT), 48))
    return img


def test_each_image_file_sends_its_own_picture(tmp_path):
    tender = tmp_path / "tender"
    tender.mkdir()
    note("Elcentral A1").save(tender / "Plan 1.png")
    note("Kabelstege K2").save(tender / "Plan 2.png")
    data = intake(tender, tmp_path / "run", False, workers())
    parts, files = tender_parts(data, tmp_path / "run")
    pictures = {f["id"]: (tmp_path / "run" / "b" / "pages" / f"{f['id']}-1.webp").read_bytes() for f in data["files"]}
    assert len(set(pictures.values())) == 2
    for f in data["files"]:
        at = parts.index({"text": f"[bifogad bild: {f['id']} | {f['name']}]"})
        picture = hashlib.sha256(pictures[f["id"]]).hexdigest()
        assert parts[at + 1] == {"inline_data": {"mime_type": "image/webp", "sha256": picture}}
        assert files[picture].read_bytes() == pictures[f["id"]]


def test_a_see_through_picture_is_laid_on_white(tmp_path):
    tender = tmp_path / "tender"
    tender.mkdir()
    ink = note("Elcentral A1")
    clear = Image.new("RGBA", ink.size, (0, 0, 0, 0))                          # see-through black, text opaque
    clear.putalpha(ink.point([255 - v for v in range(256)]))
    clear.save(tender / "Skiss.png")
    data = intake(tender, tmp_path / "run", False, workers())
    page = Image.open(tmp_path / "run" / "b" / "pages" / "D1-1.webp").convert("L")
    assert page.getpixel((5, 5)) == 255 and "Elcentral" in data["files"][0]["pages"][0]["text"]


@pytest.mark.parametrize("why", ["too large", "broken"])
def test_a_picture_pil_refuses_makes_its_file_unread_and_the_rest_is_read(tmp_path, monkeypatch, why):
    tender = tmp_path / "tender"
    tender.mkdir()
    note("Elcentral A1").save(tender / "Plan 1.png")
    raw = io.BytesIO()
    note("Kabelstege K2", (1200, 900)).save(raw, "PNG")
    if why == "too large":
        monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 300_000)              # 1,080,000 pixels is past twice that
        (tender / "Plan 2.png").write_bytes(raw.getvalue())
    else:
        (tender / "Plan 2.png").write_bytes(raw.getvalue()[:len(raw.getvalue()) // 2])
    data = intake(tender, tmp_path / "run", False, workers())
    assert [(f["name"], f["kind"], len(f["pages"])) for f in data["files"]] == [("Plan 1.png", "image", 1),
                                                                              ("Plan 2.png", "unread", 0)]
    assert [(f["name"], f.get("reason")) for f in file_check(data)] == [("Plan 1.png", None), ("Plan 2.png", "broken")]
    bundle, *_ = build({}, data, {"D1": json.loads((tmp_path / "run" / "b" / "lines" / "D1.json").read_text())},
                      "test", "2026-01-01T00:00:00+00:00", {}, {})
    assert "unrendered" not in bundle      # the file check names it, and the result says nothing of its own


def test_a_file_of_two_pictures_reads_the_first_and_lists_the_second_as_not_read(tmp_path):
    tender = tmp_path / "tender"
    tender.mkdir()
    note("Elcentral A1").save(tender / "Ritning.tif", save_all=True, append_images=[note("Kabelstege K2")])
    data = intake(tender, tmp_path / "run", False, workers())
    [f] = data["files"]
    assert f["kind"] == "image" and len(f["pages"]) == 1 and f["pages"][0]["pictures"] == 2
    assert "Elcentral" in f["pages"][0]["text"] and "Kabelstege" not in f["pages"][0]["text"]
    bundle, *_ = build({}, data, {"D1": json.loads((tmp_path / "run" / "b" / "lines" / "D1.json").read_text())},
                      "test", "2026-01-01T00:00:00+00:00", {}, {})
    assert [(u["label"], u["files"]) for u in bundle["unrendered"]] == [("TIF, bild 2 och följande", 1)]


@pytest.mark.parametrize("shade", [255, 0])
def test_a_scanned_page_with_nothing_on_it_has_no_text_and_the_rest_is_read(tmp_path, shade):
    tender = tmp_path / "tender"
    tender.mkdir()
    Image.new("L", (W, H), shade).save(tender / "Baksida.pdf", resolution=200)
    scan(tender / "Beskrivning.pdf")
    data = intake(tender, tmp_path / "run", False, workers())
    b = tmp_path / "run" / "b"
    back, text = data["files"]
    assert back["pages"] == [{"p": 1, "w": 595, "h": 842, "text": "", "ocr": True}]
    assert json.loads((b / "lines" / "D1.json").read_text()) == [[]]
    assert json.loads((b / "manifest.json").read_text())["docs"]["D1"]["ocr"] == [1]
    assert _norm(text["pages"][0]["text"]) == _norm("".join(TEXT))
    assert [f.get("ocr_empty") for f in file_check(data)] == [1, None]


def test_an_image_file_with_nothing_on_it_has_no_text_and_the_rest_is_read(tmp_path):
    tender = tmp_path / "tender"
    tender.mkdir()
    note("Elcentral A1").save(tender / "Plan.png")
    Image.new("L", (900, 300), 255).save(tender / "Tom.png")
    data = intake(tender, tmp_path / "run", False, workers())
    plan, empty = data["files"]
    assert "Elcentral" in plan["pages"][0]["text"]
    assert (empty["kind"], empty["pages"][0]["text"], empty["pages"][0]["ocr"]) == ("image", "", True)
    assert json.loads((tmp_path / "run" / "b" / "lines" / "D2.json").read_text()) == [[]]
    assert [f.get("ocr_empty") for f in file_check(data)] == [None, 1]


def test_a_tesseract_without_its_language_model_ends_the_reading(tmp_path, monkeypatch):
    monkeypatch.setattr(intake_module, "TESSDATA", tmp_path / "tessdata")
    tender = tmp_path / "tender"
    tender.mkdir()
    scan(tender / "Beskrivning.pdf")
    with pytest.raises(RuntimeError):
        intake(tender, tmp_path / "run", False, workers())


def test_the_file_check_counts_the_drawing_pages_and_the_empty_pages_of_a_file_read_from_the_picture():
    """Code counts no label on such a drawing page, so the estimator asks the client for the drawing as a PDF with its
    text. A page of text read from its picture is no drawing, and a drawing that prints its text is not counted, nor
    one read from the picture that still prints labels in its text layer. A page read from its picture that has no text
    is counted apart; an empty page of a Word file is no picture."""
    data = {"files": [
        {"id": "D1", "name": "Plan.pdf", "bytes": 9, "kind": "pdf", "pages": [
            {"p": 1, "text": "E-20", "drawing": True, "ocr": True}, {"p": 2, "text": "E-21", "drawing": True},
            {"p": 3, "text": "Belysning", "ocr": True},
            {"p": 4, "text": "E-22", "drawing": True, "ocr": True, "labels": {}},
            {"p": 5, "text": "A1", "drawing": True, "ocr": True, "labels": {"A1": [[10, 20]]}}]},
        {"id": "D2", "name": "Beskrivning.pdf", "bytes": 9, "kind": "pdf",
         "pages": [{"p": 1, "text": "Belysning", "ocr": True}, {"p": 2, "text": "", "ocr": True}]},
        {"id": "D3", "name": "Skiss.png", "bytes": 9, "kind": "image",
         "pages": [{"p": 1, "text": "", "drawing": True, "ocr": True}]},
        {"name": "Ritning.dwg", "bytes": 9, "kind": "unread", "reason": "dwg", "why": "en CAD-fil", "pages": []},
        {"id": "D4", "name": "Bilaga.docx", "bytes": 9, "kind": "docx", "pages": [{"p": 1, "text": ""}]}]}
    check = file_check(data)
    assert [f.get("ocr_drawings") for f in check] == [2, None, 1, None, None]
    assert [f.get("ocr_empty") for f in check] == [None, 1, 1, None, None]
    assert check[3] == {"name": "Ritning.dwg", "bytes": 9, "kind": "unread", "pages": 0, "why": "en CAD-fil",
                        "reason": "dwg"}


def test_a_label_alone_among_the_lines_of_a_drawing_is_read():
    """Tesseract reads a picture as text scattered over it, as a drawing holds its labels: read as blocks of text, the
    grid of this plan loses the label Brytare."""
    picture = Image.new("L", (3000, 2000), 255)
    draw, font = ImageDraw.Draw(picture), ImageFont.truetype(str(FONT), 40)
    for x in range(0, 3000, 150):
        draw.line([(x, 0), (x, 2000)], fill=0, width=3)
    for y in range(0, 2000, 200):
        draw.line([(0, y), (3000, y)], fill=0, width=3)
    labels = [(170, 260, "Uttag"), (1210, 460, "Brytare"), (2420, 860, "Elcentral"), (620, 1460, "Kabelstege"),
              (1830, 1660, "Armatur")]
    for x, y, label in labels:
        draw.rectangle([x - 5, y - 5, x + 260, y + 50], fill=255)
        draw.text((x, y), label, fill=0, font=font)
    read = [line[4] for line in intake_module._ocr_lines(picture, intake_module.TESSDATA)]
    assert [label for _, _, label in labels if label not in read] == []
