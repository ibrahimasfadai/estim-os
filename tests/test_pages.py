"""Intake reads a PDF's text and draws only the pages its duplicate check compares; pictures() draws the rest. On an
invented tender: a PDF of six pages whose first and fifth print the same text, a picture file, and files that do not
open."""
import hashlib
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont
from reader import pdf

from pipeline import intake as intake_module
from pipeline import load
from pipeline.intake import FONT, intake, pictures

SHARED = ["Elinstallationen omfattar komplett installation av belysning, kraft och tele i hela byggnaden.",
          "Entreprenoren ska samordna sina arbeten med ovriga entreprenorer och folja gallande regler.",
          "Alla material ska vara nya och av god kvalitet samt CE-markta enligt gallande direktiv."]
PAGES = [SHARED, ["Belysning", "Armaturer enligt bilaga A"], ["Kraft", "Uttag 2-vagsuttag i alla rum"],
         ["Tele", "Datauttag i kontor"], SHARED, ["Brand", "Brandlarm enligt SBF 110"]]


def tender(at: Path) -> Path:
    at.mkdir()
    (at / "Beskrivning.pdf").write_bytes(pdf(*PAGES))
    picture = Image.new("L", (900, 300), 255)
    ImageDraw.Draw(picture).text((40, 110), "Elcentral", fill=0, font=ImageFont.truetype(str(FONT), 64))
    picture.save(at / "Skiss.png")
    return at


def made(run: Path) -> dict[str, str]:
    """The sha256 of each file intake wrote, by its path in the run."""
    return {str(p.relative_to(run)): hashlib.sha256(p.read_bytes()).hexdigest() for p in run.rglob("*") if p.is_file()}


def test_intake_holds_each_page_in_order_and_the_fifth_as_a_copy_of_the_first(tmp_path):
    at, run = tender(tmp_path / "tender"), tmp_path / "brf-test/run"
    data = intake(at, run)

    def file(name: str, doc: str, kind: str, pages: list[dict]) -> dict:
        raw = (at / name).read_bytes()
        return {"name": name, "path": str(at / name), "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw),
                "id": doc, "kind": kind, "pages": pages}
    text = [{"p": n, "w": 595, "h": 842, "text": "\r\n".join(lines), **({"duplicate_of": "D1 p1"} if n == 5 else {})}
            for n, lines in enumerate(PAGES, 1)]
    picture = [{"p": 1, "w": 900, "h": 300, "text": "Elcentral", "ocr": True}]
    assert load(run / "intake.json") == data == {
        "root": str(at), "files": [file("Beskrivning.pdf", "D1", "pdf", text),
                                    file("Skiss.png", "D2", "image", picture)]}
    assert [[[ln[4] for ln in page] for page in load(run / f"b/lines/D{d}.json")] for d in (1, 2)] == [
        PAGES, [["Elcentral"]]]
    assert {p.name for p in (run / "b/pages").iterdir()} == {"D1-1.webp", "D1-5.webp", "D2-1.webp"}


def test_a_cut_intake_continued_reads_no_file_again_and_ends_with_the_same_files(tmp_path, monkeypatch):
    """A PDF whose second page does not load, and a DOCX and a PDF that do not open, are listed unread with why, and
    are not tried again either."""
    at = tender(tmp_path / "tender")
    (at / "Avbruten.pdf").write_bytes(pdf(*PAGES[1:3]).replace(b"/Kids [4 0 R 6 0 R]", b"/Kids [4 0 R 9 0 R]"))
    (at / "Trasig.docx").write_bytes(b"not a docx")
    (at / "Trasig.pdf").write_bytes(b"not a pdf")
    whole, cut = tmp_path / "whole/brf-test/run", tmp_path / "cut/brf-test/run"
    assert [(f["name"], f["kind"], f.get("why")) for f in intake(at, whole)["files"]] == [
        ("Avbruten.pdf", "unread", "the file cannot be opened: Failed to load page."),
        ("Beskrivning.pdf", "pdf", None), ("Skiss.png", "image", None),
        ("Trasig.docx", "unread", "the file cannot be opened: File is not a zip file"),
        ("Trasig.pdf", "unread", "the file cannot be opened: Failed to load document (PDFium: Data format error).")]
    with monkeypatch.context() as stop, pytest.raises(KeyboardInterrupt):
        stop.setattr(intake_module, "pictures", lambda *_: (_ for _ in ()).throw(KeyboardInterrupt))
        intake(at, cut)
    assert not (cut / "intake.json").exists()
    monkeypatch.setattr(intake_module, "_read", lambda *_: pytest.fail("read again"))
    intake(at, cut)
    assert made(cut) == made(whole)


def test_a_page_whose_picture_or_thumb_is_missing_is_drawn_once(tmp_path, monkeypatch):
    b, drawn = tmp_path / "b", []
    for there in ("pages/D1-2.webp", "thumbs/D1-2.webp", "pages/D1-3.webp", "thumbs/D1-5.webp"):
        (b / there).parent.mkdir(parents=True, exist_ok=True)
        (b / there).write_bytes(b"")
    monkeypatch.setattr(intake_module, "_pdf_pictures", lambda path, doc, pages, b: drawn.append((path.name, pages)))
    files = [{"id": f"D{d}", "kind": "pdf", "path": f"{d}.pdf", "pages": [{"p": p} for p in range(1, n + 1)]}
             for d, n in ((1, 6), (2, 1))]
    pictures(b, files)
    pictures(b, files, {("D1", 2), ("D1", 6)})
    assert drawn == [("1.pdf", [1, 3, 4, 5]), ("1.pdf", [6]), ("2.pdf", [1]), ("1.pdf", [6])]


def test_a_page_past_a3_is_drawn_4000_pixels_on_its_long_side_and_another_page_1400_wide(tmp_path):
    """A page longer than A3 is a drawing, and its picture is drawn large enough to read its labels."""
    at, b = tmp_path / "tender", tmp_path / "run/b"
    at.mkdir()
    (at / "Beskrivning.pdf").write_bytes(pdf(PAGES[1]))
    (at / "Plan.pdf").write_bytes(pdf(PAGES[3], box="0 0 1684 1191"))
    pictures(b, intake(at, tmp_path / "run")["files"])
    assert [Image.open(b / f"pages/D{n}-1.webp").size for n in (1, 2)] == [(1400, 1982), (4000, 2829)]
