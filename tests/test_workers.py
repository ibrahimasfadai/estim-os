"""Intake reads the pages of a PDF side by side in worker processes, and writes what intake wrote when it read one page
after another, with any number of workers. With one, as in the other tests, it reads them in its own process. Driven
through intake() on an invented tender: a PDF of six pages, more than one worker's share, whose first and fifth page
print the same text, and a picture file."""
import hashlib
import json
import os
import sys
from concurrent.futures import Executor, Future
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline import intake as intake_module  # noqa: E402
from pipeline.intake import FONT, intake  # noqa: E402

SHARED = ["Elinstallationen omfattar komplett installation av belysning, kraft och tele i hela byggnaden.",
          "Entreprenoren ska samordna sina arbeten med ovriga entreprenorer och folja gallande regler.",
          "Alla material ska vara nya och av god kvalitet samt CE-markta enligt gallande direktiv."]
PAGES = [SHARED, ["Belysning", "Armaturer enligt bilaga A"], ["Kraft", "Uttag 2-vagsuttag i alla rum"],
         ["Tele", "Datauttag i kontor"], SHARED, ["Brand", "Brandlarm enligt SBF 110"]]


def a4_pdf(pages: list[list[str]], box: str = "0 0 595 842") -> bytes:
    """A PDF of these pages of lines, each the size box gives in points: A4 unless told."""
    n = len(pages)
    objs = ["<< /Type /Catalog /Pages 2 0 R >>",
            "<< /Type /Pages /Kids [" + " ".join(f"{4 + 2 * i} 0 R" for i in range(n)) + f"] /Count {n} >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for i, lines in enumerate(pages):
        content = "BT /F1 11 Tf 72 770 Td 14 TL " + " ".join(f"({t}) '" for t in lines) + " ET"
        objs += [f"<< /Type /Page /Parent 2 0 R /MediaBox [{box}] /Resources << /Font << /F1 3 0 R >> >> "
                 f"/Contents {5 + 2 * i} 0 R >>",
                 f"<< /Length {len(content)} >>\nstream\n{content}\nendstream"]
    out, at = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        at.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    xref = len(out)
    out += (f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
            + b"".join(f"{a:010d} 00000 n \n".encode() for a in at))
    return out + f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()


def tender(at: Path) -> Path:
    at.mkdir()
    (at / "Beskrivning.pdf").write_bytes(a4_pdf(PAGES))
    picture = Image.new("L", (900, 300), 255)
    ImageDraw.Draw(picture).text((40, 110), "Elcentral", fill=0, font=ImageFont.truetype(str(FONT), 64))
    picture.save(at / "Skiss.png")
    return at


def made(run: Path) -> dict[str, str]:
    """The sha256 of each file intake wrote, by its path in the run."""
    return {str(p.relative_to(run)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(run.rglob("*"))
            if p.is_file()}


def test_intake_writes_the_same_files_in_its_own_process_as_in_workers(tmp_path, monkeypatch, workers):
    """Every file intake writes, its pictures too, is the same whether it reads the pages in its own process, as with
    one worker, or in worker processes."""
    at = tender(tmp_path / "tender")
    runs = []
    for count in ("1", str(workers)):
        monkeypatch.setenv("ESTIM_INTAKE_WORKERS", count)
        intake(at, tmp_path / count / "brf-test" / "run", False)
        runs.append(made(tmp_path / count / "brf-test" / "run"))
    assert runs[0] == runs[1]
    assert {f"b/{kind}/D1-{n}.webp" for kind in ("pages", "thumbs") for n in range(1, 7)} <= runs[0].keys()


def test_intake_json_holds_each_page_in_order_and_the_fifth_as_a_copy_of_the_first(tmp_path):
    """intake.json as the one-page-after-another intake wrote it, byte for byte: the pages of the PDF in order, the
    fifth page marked as a copy of the first, whose picture it was compared with before the other pages were drawn,
    and the picture file read by Tesseract. The lines of each page are in the same order."""
    at = tender(tmp_path / "tender")
    run = tmp_path / "brf-test" / "run"
    intake(at, run, False)

    def file(name: str, doc: str, kind: str, pages: list[dict]) -> dict:
        raw = (at / name).read_bytes()
        return {"name": name, "path": str(at / name), "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw),
                "id": doc, "kind": kind, "pages": pages}
    pdf = [{"p": n, "w": 595, "h": 842, "text": "\r\n".join(lines), **({"duplicate_of": "D1 p1"} if n == 5 else {})}
           for n, lines in enumerate(PAGES, 1)]
    picture = [{"p": 1, "w": 900, "h": 300, "text": "Elcentral", "ocr": True}]
    expected = {"root": str(at), "masked": False,
                "files": [file("Beskrivning.pdf", "D1", "pdf", pdf), file("Skiss.png", "D2", "image", picture)]}
    assert (run / "intake.json").read_text() == json.dumps(expected, ensure_ascii=False, indent=1)
    lines = {doc: json.loads((run / "b" / "lines" / f"{doc}.json").read_text()) for doc in ("D1", "D2")}
    assert [[ln[4] for ln in page] for page in lines["D1"]] == PAGES
    assert [[ln[4] for ln in page] for page in lines["D2"]] == [["Elcentral"]]


@pytest.mark.parametrize("cut_at", [1, 2], ids=["before-any-picture", "after-the-compared-pictures"])
def test_a_cut_intake_continued_reads_no_pdf_again_and_draws_only_the_missing_pictures(tmp_path, monkeypatch, workers,
                                                                                         cut_at):
    """Intake is cut once the text of the PDF is read: before any of its pictures is drawn, or once the two pages the
    duplicate check compares are drawn. Continued, it does not read the PDF again, draws no picture that is there, and
    writes the same files as an intake that was not cut."""
    at = tender(tmp_path / "tender")
    whole = tmp_path / "whole" / "brf-test" / "run"
    intake(at, whole, False)
    run = tmp_path / "cut" / "brf-test" / "run"
    draw, calls = intake_module._draw_missing, []

    def cut(*args):
        calls.append(args)
        if len(calls) == cut_at:
            raise KeyboardInterrupt
        draw(*args)
    monkeypatch.setattr(intake_module, "_draw_missing", cut)
    with pytest.raises(KeyboardInterrupt):
        intake(at, run, False)
    monkeypatch.setattr(intake_module, "_draw_missing", draw)

    def written(folder: Path) -> dict[Path, tuple[int, int]]:
        return {p: (p.stat().st_ino, p.stat().st_mtime_ns) for p in folder.rglob("*.*") if p.is_file()}
    lines, pictures = written(run / "b" / "lines"), written(run / "b" / "pages") | written(run / "b" / "thumbs")
    assert sorted(p.name for p in run.glob("b/pages/D1-*")) == (["D1-1.webp", "D1-5.webp"] if cut_at == 2 else [])
    intake(at, run, False)
    assert written(run / "b" / "lines")[run / "b" / "lines" / "D1.json"] == lines[run / "b" / "lines" / "D1.json"]
    assert {p: written(p.parent)[p] for p in pictures} == pictures
    assert made(run) == made(whole)


def with_a_page_missing(pdf: bytes) -> bytes:
    """A PDF of a4_pdf's two pages whose second is a reference to no object: it opens, and that page does not load."""
    assert pdf.count(b"/Kids [4 0 R 6 0 R]") == 1
    return pdf.replace(b"/Kids [4 0 R 6 0 R]", b"/Kids [4 0 R 9 0 R]")


def test_a_file_that_does_not_open_is_kept_unread_and_a_continued_intake_reads_none_again(tmp_path, monkeypatch,
                                                                                            workers):
    """A PDF whose second page does not load, found so in a worker, and a DOCX and a PDF that do not open, found so in
    this process, are listed unread with why, and the PDF after the first is read. Cut before any picture is drawn,
    a continued intake reads none of the four again and writes the same files as one that was not cut."""
    at = tmp_path / "tender"
    at.mkdir()
    (at / "Avbruten.pdf").write_bytes(with_a_page_missing(a4_pdf(PAGES[1:3])))
    (at / "Beskrivning.pdf").write_bytes(a4_pdf(PAGES[:1]))
    (at / "Trasig.docx").write_bytes(b"not a docx")
    (at / "Trasig.pdf").write_bytes(b"not a pdf")
    whole = tmp_path / "whole" / "brf-test" / "run"
    intake(at, whole, False)
    assert [(f["name"], f["kind"], f.get("why")) for f in json.loads((whole / "intake.json").read_text())["files"]] == [
        ("Avbruten.pdf", "unread", "the file cannot be opened: Failed to load page."),
        ("Beskrivning.pdf", "pdf", None),
        ("Trasig.docx", "unread", "the file cannot be opened: File is not a zip file"),
        ("Trasig.pdf", "unread", "the file cannot be opened: Failed to load document (PDFium: Data format error).")]
    run = tmp_path / "cut" / "brf-test" / "run"
    draw, pdf_pages, read_whole, read = intake_module._draw_missing, intake_module.pdf_pages, intake_module._read, []

    def cut(*_):
        raise KeyboardInterrupt
    monkeypatch.setattr(intake_module, "_draw_missing", cut)
    with pytest.raises(KeyboardInterrupt):
        intake(at, run, False)
    monkeypatch.setattr(intake_module, "_draw_missing", draw)
    monkeypatch.setattr(intake_module, "pdf_pages", lambda path, pool: read.append(path.name) or pdf_pages(path, pool))
    monkeypatch.setattr(intake_module, "_read",
                        lambda reader, path, *more: read.append(path.name) or read_whole(reader, path, *more))
    intake(at, run, False)
    assert read == []
    assert made(run) == made(whole)


class Handed(Executor):
    """A pool that runs nothing and keeps each call it is handed."""

    def __init__(self):
        self.calls = []

    def submit(self, fn, /, *args, **kwargs):
        self.calls.append((fn, *args))
        done = Future()
        done.set_result(None)
        return done


def test_the_workers_are_handed_each_page_whose_picture_or_thumb_is_missing_once_four_at_a_time(tmp_path):
    """A page is drawn when the run lacks its picture or its thumb, and not when it holds both. Each is handed to the
    workers once, in tasks of 4 pages of one PDF."""
    b = tmp_path / "b"
    for there in ("pages/D1-2.webp", "thumbs/D1-2.webp", "pages/D1-3.webp", "thumbs/D1-5.webp"):
        (b / there).parent.mkdir(parents=True, exist_ok=True)
        (b / there).write_bytes(b"")
    pool = Handed()
    intake_module._draw_missing(pool, b, {"D1": (Path("A.pdf"), list(range(1, 11))), "D2": (Path("B.pdf"), [1])})
    draw = intake_module._pdf_pictures
    assert pool.calls == [(draw, Path("A.pdf"), "D1", [1, 3, 4, 5], b), (draw, Path("A.pdf"), "D1", [6, 7, 8, 9], b),
                          (draw, Path("A.pdf"), "D1", [10], b), (draw, Path("B.pdf"), "D2", [1], b)]


@pytest.mark.parametrize(("set_to", "count"), [(None, os.cpu_count()), ("3", 3)])
def test_intake_starts_a_fresh_worker_per_processor_thread_or_as_many_as_it_is_told(monkeypatch, set_to, count):
    """One worker per processor thread, or as many as ESTIM_INTAKE_WORKERS says for a measurement. Each starts fresh
    (spawn) on Linux as on macOS: Linux's default copies intake's process, threads' locks and all."""
    if set_to:
        monkeypatch.setenv("ESTIM_INTAKE_WORKERS", set_to)
    else:
        monkeypatch.delenv("ESTIM_INTAKE_WORKERS", raising=False)
    pool = intake_module._workers()
    pool.shutdown()
    held = vars(pool)    # what the pool was made with, which it keeps under names of its own
    assert (held["_max_workers"], held["_mp_context"].get_start_method()) == (count, "spawn")


def test_a_page_past_a3_is_drawn_4000_pixels_on_its_long_side_and_another_page_1400_wide(tmp_path):
    """A page longer than A3 is a drawing, and its picture is drawn large enough to read its labels."""
    at = tmp_path / "tender"
    at.mkdir()
    (at / "Beskrivning.pdf").write_bytes(a4_pdf(PAGES[1:2]))
    (at / "Plan.pdf").write_bytes(a4_pdf(PAGES[3:4], box="0 0 1684 1191"))
    intake(at, tmp_path / "run", False)
    assert [Image.open(tmp_path / "run" / "b" / "pages" / f"D{n}-1.webp").size for n in (1, 2)] == [
        (1400, 1982), (4000, 2829)]
