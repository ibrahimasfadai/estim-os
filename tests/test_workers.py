"""Intake reads the pages of a PDF side by side in worker processes, and writes what intake wrote when it read one page
after another, with any number of workers. With one, as in the other tests, it reads them in its own process. Intake
ends once the text is read; the workers draw the other pictures while the model reads, and the result is built once
every one is drawn. Driven through intake() and pictures() on an invented tender: a PDF of six pages, more than one
worker's share, whose first and fifth page print the same text, and a picture file; and through run.py on the
invented tender of tests/test_rerun.py with that PDF beside it."""
import hashlib
import json
import multiprocessing
import os
import sys
from concurrent.futures import Executor, Future
from pathlib import Path

import pytest
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import test_rerun  # noqa: E402

import pipeline  # noqa: E402
from pipeline import intake as intake_module  # noqa: E402
from pipeline import run  # noqa: E402
from pipeline.intake import FONT, intake, pictures  # noqa: E402

world = test_rerun.world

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


def read_in(at: Path, run: Path) -> None:
    """Intake, and then the pictures it leaves, as run.py drives the two."""
    with intake_module.workers() as pool:
        data = intake(at, run, False, pool)
        for part in pictures(pool, run, data):
            part.result()


def lacking(run: Path) -> list[str]:
    """Each picture and thumb of a PDF page in the run's intake.json that its b/ lacks."""
    files = json.loads((run / "intake.json").read_text())["files"]
    return [f"{folder}/{f['id']}-{pg['p']}.webp" for f in files if f["kind"] == "pdf" for pg in f["pages"]
            for folder in ("pages", "thumbs") if not (run / "b" / folder / f"{f['id']}-{pg['p']}.webp").is_file()]


def written(folder: Path) -> dict[Path, tuple[int, int]]:
    return {p: (p.stat().st_ino, p.stat().st_mtime_ns) for p in folder.rglob("*.*") if p.is_file()}


def test_intake_writes_the_same_files_in_its_own_process_as_in_workers(tmp_path, monkeypatch, workers):
    """Every file intake writes, and every picture drawn after it, is the same whether the pages are read in the
    process that asks, as with one worker, or in worker processes."""
    at = tender(tmp_path / "tender")
    runs = []
    for count in ("1", str(workers)):
        monkeypatch.setenv("ESTIM_INTAKE_WORKERS", count)
        read_in(at, tmp_path / count / "brf-test" / "run")
        runs.append(made(tmp_path / count / "brf-test" / "run"))
    assert runs[0] == runs[1]
    assert {f"b/{kind}/D1-{n}.webp" for kind in ("pages", "thumbs") for n in range(1, 7)} <= runs[0].keys()


def test_intake_json_holds_each_page_in_order_and_the_fifth_as_a_copy_of_the_first(tmp_path):
    """intake.json as the one-page-after-another intake wrote it, byte for byte: the pages of the PDF in order, the
    fifth page marked as a copy of the first, whose picture it was compared with before the other pages were drawn,
    and the picture file read by Tesseract. The lines of each page are in the same order."""
    at = tender(tmp_path / "tender")
    run = tmp_path / "brf-test" / "run"
    intake(at, run, False, intake_module.workers())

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


def test_a_cut_intake_continued_reads_no_pdf_again(tmp_path, monkeypatch, workers):
    """Intake is cut once the text of the PDF is read, before the two pages the duplicate check compares are drawn.
    Continued, it does not read the PDF again, and the run ends with the same files as one that was not cut."""
    at = tender(tmp_path / "tender")
    whole = tmp_path / "whole" / "brf-test" / "run"
    read_in(at, whole)
    run = tmp_path / "cut" / "brf-test" / "run"
    draw = intake_module._draw_missing

    def cut(*_):
        raise KeyboardInterrupt
    monkeypatch.setattr(intake_module, "_draw_missing", cut)
    with pytest.raises(KeyboardInterrupt):
        read_in(at, run)
    monkeypatch.setattr(intake_module, "_draw_missing", draw)
    lines = written(run / "b" / "lines")
    assert not list(run.glob("b/pages/D1-*")) and not (run / "intake.json").exists()
    read_in(at, run)
    assert written(run / "b" / "lines")[run / "b" / "lines" / "D1.json"] == lines[run / "b" / "lines" / "D1.json"]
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
    read_in(at, whole)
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
        read_in(at, run)
    monkeypatch.setattr(intake_module, "_draw_missing", draw)
    monkeypatch.setattr(intake_module, "pdf_pages", lambda path, pool: read.append(path.name) or pdf_pages(path, pool))
    monkeypatch.setattr(intake_module, "_read",
                        lambda reader, path, *more: read.append(path.name) or read_whole(reader, path, *more))
    read_in(at, run)
    assert read == []
    assert made(run) == made(whole)


def test_an_intake_that_fails_leaves_no_page_waiting_for_a_worker(tmp_path, monkeypatch, workers):
    """Intake hands the workers the text of twelve PDFs of eight pages, 24 tasks, and then fails on the picture file it
    reads itself, as Tesseract has no language model. When the error leaves intake, each text task no worker had
    started is cancelled, so no page is read after it and the run ends at once. The PDFs print their text, so the
    workers need no Tesseract."""
    at = tmp_path / "tender"
    at.mkdir()
    for n in range(12):
        (at / f"Del {n:02d}.pdf").write_bytes(a4_pdf([[f"Del {n} sida {p}", *PAGES[p % 6]] for p in range(8)]))
    picture = Image.new("L", (900, 300), 255)
    ImageDraw.Draw(picture).text((40, 110), "Elcentral", fill=0, font=ImageFont.truetype(str(FONT), 64))
    picture.save(at / "Skiss.png")
    monkeypatch.setattr(intake_module, "TESSDATA", tmp_path / "tessdata")
    pdf_pages, handed = intake_module.pdf_pages, []

    def hand(path: Path, pool: Executor) -> list[Future]:
        handed.extend(parts := pdf_pages(path, pool))
        return parts
    monkeypatch.setattr(intake_module, "pdf_pages", hand)
    with intake_module.workers() as pool:
        with pytest.raises(RuntimeError):
            intake(at, tmp_path / "run", False, pool)
        waiting = [part for part in handed if not (part.running() or part.done())]
    assert len(handed) == 24 and waiting == []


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
    pool = intake_module.workers()
    pool.shutdown()
    held = vars(pool)    # what the pool was made with, which it keeps under names of its own
    assert (held["_max_workers"], held["_mp_context"].get_start_method()) == (count, "spawn")


def test_a_page_past_a3_is_drawn_4000_pixels_on_its_long_side_and_another_page_1400_wide(tmp_path):
    """A page longer than A3 is a drawing, and its picture is drawn large enough to read its labels."""
    at = tmp_path / "tender"
    at.mkdir()
    (at / "Beskrivning.pdf").write_bytes(a4_pdf(PAGES[1:2]))
    (at / "Plan.pdf").write_bytes(a4_pdf(PAGES[3:4], box="0 0 1684 1191"))
    read_in(at, tmp_path / "run")
    assert [Image.open(tmp_path / "run" / "b" / "pages" / f"D{n}-1.webp").size for n in (1, 2)] == [
        (1400, 1982), (4000, 2829)]


def with_drawings(w: dict) -> Path:
    """The invented tender of tests/test_rerun.py with the PDF of six pages beside its product sheet, as D2 between the
    description D1 and the product sheet D3."""
    (Path(w["args"][0]) / "Ritningar.pdf").write_bytes(a4_pdf(PAGES))
    return w["data"] / "runs" / "brf-test"


def test_the_result_is_built_once_every_picture_is_drawn(world, monkeypatch):
    """The model reads before the pictures of PDF pages are drawn, and the check waits for them: when the result is
    built, every page of every PDF has its picture and its thumb. With one worker, as here, a picture is drawn when it
    is waited for, so a result built without that wait would lack them."""
    runs = with_drawings(world)
    built, at_build = run.result, []

    def result(folder: Path, *more):
        at_build.extend(lacking(folder))
        return built(folder, *more)
    monkeypatch.setattr(run, "result", result)
    done = run.main(world["args"])
    assert done.parent == runs and (done / "bundle.json").is_file()
    assert at_build == [] and len(json.loads((done / "intake.json").read_text())["files"][1]["pages"]) == 6


def test_a_picture_that_cannot_be_drawn_fails_the_run_and_builds_no_result(world, monkeypatch):
    """A picture of the product sheet cannot be drawn. The run fails with the error at the check, once the model has
    read, and writes no result."""
    def broken(*_):
        raise RuntimeError("the picture cannot be drawn")
    monkeypatch.setattr(intake_module, "_pdf_pictures", broken)
    with pytest.raises(RuntimeError, match="the picture cannot be drawn"):
        run.main(world["args"])
    [failed] = (world["data"] / "runs" / "brf-test").iterdir()
    told = [json.loads(line) for line in (failed / "events.jsonl").read_text().splitlines()]
    assert [(e["step"], e["event"], e.get("outcome")) for e in told[-2:]] == [("check", "fail", None),
                                                                            ("run", "end", "failed")]
    assert not (failed / "bundle.json").exists() and lacking(failed) == ["pages/D2-1.webp", "thumbs/D2-1.webp"]


def test_a_run_cut_while_its_pictures_are_drawn_continues_with_every_picture_and_asks_the_model_nothing(world,
                                                                                                       monkeypatch):
    """The run is cut while it draws the product sheet's picture, once the model has answered every step and the PDF of
    six pages is drawn. Its intake.json is there, so the continued run takes it as it is: it draws the pictures that
    are missing and no other, asks the model nothing, and builds the result."""
    runs = with_drawings(world)
    draw, drawn = intake_module._pdf_pictures, []

    def cut(path: Path, doc: str, pages: list[int], b: Path):
        if doc == "D3":
            raise KeyboardInterrupt
        draw(path, doc, pages, b)
    monkeypatch.setattr(intake_module, "_pdf_pictures", cut)
    with pytest.raises(KeyboardInterrupt):
        run.main(world["args"])
    [made] = runs.iterdir()
    assert lacking(made) == ["pages/D3-1.webp", "thumbs/D3-1.webp"] and not (made / "bundle.json").exists()
    there, sent = written(made / "b"), len(world["sent"])
    monkeypatch.setattr(intake_module, "_pdf_pictures", lambda *args: drawn.append(args[1:3]) or draw(*args))
    run.main([*world["args"], "--run-id", made.name])
    assert drawn == [("D3", [1])] and lacking(made) == [] and (made / "bundle.json").is_file()
    assert {p: w for p, w in written(made / "b").items() if p in there} == there and len(world["sent"]) == sent == 9


def test_intake_ends_before_the_last_picture_and_a_run_that_stops_ends_with_every_picture_and_no_worker(world, workers,
                                                                                                         monkeypatch):
    """With worker processes, the step intake ends with the text read and only the two pictures the duplicate check
    compares drawn. The AI gateway then refuses the list's requests, which are asked side by side; one not yet sent
    when the first refusal arrives is never sent, so how many go out depends on timing. The run stops before any other
    step, and it ends once its workers have drawn every picture they were handed, and none of them is left."""
    runs = with_drawings(world)
    world["fail"] = lambda n: test_rerun.http_error(429, test_rerun.REFUSED, **{"X-AI-Gateway": "refused"})
    told, at_intake_end, started = pipeline.event, [], []
    before = {p.pid for p in multiprocessing.active_children()}

    def event(folder: Path, step: str, kind: str, **more):
        told(folder, step, kind, **more)
        if (step, kind) == ("intake", "end"):
            at_intake_end.extend(lacking(folder))
            started.extend(p.pid for p in multiprocessing.active_children() if p.pid not in before)
    monkeypatch.setattr(pipeline, "event", event)
    with pytest.raises(SystemExit, match="stopped"):
        run.main(world["args"])
    [stopped] = runs.iterdir()
    assert at_intake_end == [f"{folder}/D{d}-{p}.webp" for d, p in [(2, 2), (2, 3), (2, 4), (2, 6), (3, 1)]
                             for folder in ("pages", "thumbs")]
    assert lacking(stopped) == [] and {step for step, _, _ in world["sent"]} == {"list"}
    assert len(started) >= workers and not [pid for pid in started if alive(pid)]


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True
