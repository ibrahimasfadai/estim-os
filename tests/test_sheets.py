"""Spreadsheets: intake draws each sheet as plain pages of its rows, every cell as its address and the text Excel shows,
so a cell's text reaches the model and a quote of it is checked and boxed like any other. Every file is invented.

A formula shows the value Excel saved with the file. A number shows as its format prints it: a date as YYYY-MM-DD, a
percentage times 100 with %, an amount with its thousands apart and its kr. A hidden sheet or row is read and says it
is hidden. An empty cell, such as one the bidder is to fill in, draws nothing. A CSV is one sheet without a name. A
workbook saved under the old .xls name is read; a file in the old binary format is not."""
import datetime as dt
import json
import re
import sys
import zipfile
from pathlib import Path

import openpyxl
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from reader import answering as answers  # noqa: E402
from reader import built, parts_of, pdf, read_whole, source  # noqa: E402

from ai_gateway.fake import ref, reply  # noqa: E402
from pipeline.check import _norm, resolve_quote  # noqa: E402
from pipeline.intake import MASK, intake  # noqa: E402
from pipeline.preview import final_sources  # noqa: E402

KR = '_-* #,##0\\ "kr"_-;\\-* #,##0\\ "kr"_-;_-* "-"??\\ "kr"_-;_-@_-'    # the accounting format a tender form uses
WIDE = [f"Område {n}: belysning och kraft" for n in range(1, 9)]
NUMBERS = [(0.125, "0%", "13%"), (2.5, "0", "3"), (1234.5, "#,##0", "1 235"), (2.675, "0.00", "2,68"),   # half up
           (-1500, KR, "-1 500 kr"), (2.5, "General", "2,5"), (7318690123456, "General", "7318690123456"),
           (0.00001, "General", "0,00001"), (True, "General", "SANT"), (False, "General", "FALSKT")]


def workbook(path: Path) -> None:
    """A list of quantities with a hidden row, a formula, three formatted numbers, an empty cell to fill in and a row
    wider than a page, and a hidden sheet."""
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Mängder"
    for row in (["Mängdförteckning el"], ["Pos", "Benämning", "Mängd", "Enhet", "À-pris"],
                ["1.1", "Vägguttag 2-vägs infällt", 48, "st"], ["1.2", "Kabelstege 300 mm", 120, "m"],
                ["1.3", "Golvvärme i entrén", 1, "st"], ["Summa uttag", None, "=C3*2"], ["Arvode", None, 0.125],
                ["Avtalssumma", None, 48500], ["Klart", None, dt.datetime(2027, 3, 1)], WIDE):
        ws.append(row)
    ws.row_dimensions[5].hidden = True
    ws["C7"].number_format, ws["C8"].number_format, ws["C9"].number_format = "0.0%", KR, "yyyy-mm-dd"
    hidden = wb.create_sheet("Internt")
    hidden["A1"] = "Reservkraft ingår inte i entreprenaden"
    hidden.sheet_state = "hidden"
    wb.save(path)
    saved(path, {"C3*2": 96})


def saved(path: Path, values: dict[str, int]) -> None:
    """The workbook as Excel saves it: each formula with the value it computed. openpyxl writes a formula without."""
    with zipfile.ZipFile(path) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    name = "xl/worksheets/sheet1.xml"
    for formula, value in values.items():
        empty, full = f"<f>{formula}</f><v></v>", f"<f>{formula}</f><v>{value}</v>"
        parts[name] = parts[name].replace(empty.encode(), full.encode())
    with zipfile.ZipFile(path, "w") as z:
        for n, raw in parts.items():
            z.writestr(n, raw)


def read(tmp_path: Path, files: dict[str, object]):
    """intake of a tender made of `files` (name -> a function that writes the file, or its bytes): the intake data,
    each doc's lines and the manifest."""
    tender = tmp_path / "tender"
    tender.mkdir()
    for name, make in files.items():
        make(tender / name) if callable(make) else (tender / name).write_bytes(make)  # type: ignore[arg-type]
    data = intake(tender, tmp_path / "run")
    b = tmp_path / "run" / "b"
    lines = {f["id"]: json.loads((b / "lines" / f"{f['id']}.json").read_text()) for f in data["files"]
             if (b / "lines" / f"{f['id']}.json").is_file()}
    return data, lines, json.loads((b / "manifest.json").read_text())["docs"]


def rows(page: dict) -> list[str]:
    return page["text"].split("\n")


def test_each_cell_of_a_workbook_reaches_the_model_with_its_sheet_row_and_column(tmp_path):
    data, lines, manifest = read(tmp_path, {"Mängdförteckning el.xlsx": workbook})
    [f] = data["files"]
    assert f["kind"] == "xlsx" and manifest["D1"]["pages"] == len(f["pages"]) == 2
    first, second = f["pages"]
    assert rows(first)[:6] == ["Blad: Mängder", "A1: Mängdförteckning el",
                               "A2: Pos\tB2: Benämning\tC2: Mängd\tD2: Enhet\tE2: À-pris",
                               "A3: 1.1\tB3: Vägguttag 2-vägs infällt\tC3: 48\tD3: st",
                               "A4: 1.2\tB4: Kabelstege 300 mm\tC4: 120\tD4: m",
                               "(dold rad)\tA5: 1.3\tB5: Golvvärme i entrén\tC5: 1\tD5: st"]
    assert "E3" not in first["text"]                                          # the empty cell to fill in
    assert rows(first)[6:10] == ["A6: Summa uttag\tC6: 96",                    # the saved value, not the formula
                                 "A7: Arvode\tC7: 12,5%", "A8: Avtalssumma\tC8: 48 500 kr", "A9: Klart\tC9: 2027-03-01"]
    assert "C3*2" not in first["text"]
    assert rows(second) == ["Blad: Internt (dolt)", "A1: Reservkraft ingår inte i entreprenaden"]

    cells = [f"{c}10: {t}" for c, t in zip("ABCDEFGH", WIDE, strict=True)]    # a row wider than the page goes on below
    assert len(rows(first)) > 11 and "\t".join(rows(first)[10:]) == "\t".join(cells)
    assert all(x + w <= 92 for x, _, w, _, _ in lines["D1"][0])
    for page, pl in zip(f["pages"], lines["D1"], strict=True):                # the page text is what is drawn
        assert [_norm(t) for t in page["text"].split()] and _norm(page["text"]) == _norm("".join(ln[4] for ln in pl))

    parts, files = parts_of(data, tmp_path / "run")
    assert "=== D1 | Mängdförteckning el.xlsx | xlsx | 2 sidor ===" in parts[0]["text"]
    assert first["text"] in parts[0]["text"] and second["text"] in parts[0]["text"] and len(parts) == 1 and files == {}


def test_a_true_quote_from_a_cell_is_kept_and_boxed_on_its_row_and_a_false_one_is_dropped(tmp_path):
    data, lines, _ = read(tmp_path, {"Mängdförteckning el.xlsx": workbook})
    true, false, hidden = "Vägguttag 2-vägs infällt", "Vägguttag 3-vägs infällt", "Reservkraft ingår inte"
    draft = {"krav": [{"id": "K1", "kind": "arbete", "text": "", "refs": [
        source(lines, "D1", p, q) for p, q in ((1, true), (1, false), (2, hidden))]}]}
    bundle, report, _ = built(draft, data, lines)
    assert bundle["krav"][0]["refs"] == [source(lines, "D1", p, q) for p, q in ((1, true), (2, hidden))]
    assert [(d["ref"]["q"], d["why"]) for d in report["dropped"]] == [(false, "quote not found")]
    [(x, y, w, _)] = resolve_quote(lines["D1"], 1, true) or [[]]
    [cell] = [ln for ln in lines["D1"][0] if ln[4] == f"B3: {true}"]
    assert y == cell[1] and cell[0] < x and x + w <= cell[0] + cell[2] + 1     # on the cell, in the row of B3
    page = Image.open(tmp_path / "run" / "b" / "pages" / "D1-1.webp").convert("L")
    x0, y0, x1, y1 = cell[0], cell[1], cell[0] + cell[2], cell[1] + cell[3]
    pct = (page.width / 100, page.height / 100) * 2
    near = [v * s for v, s in zip((x0 - 1, y0 - 0.2, x1 + 1, y0 + 1.8), pct, strict=True)]   # this cell alone
    a, b, c, d = (round(v) for v in near)
    ink = page.crop((a, b, c, d)).point([255 * (v < 128) for v in range(256)]).getbbox()
    assert ink, "no text in the cell's box"
    left, top, right, bottom = (((a, b)[i % 2] + v) / pct[i] for i, v in enumerate(ink))
    assert abs(left - x0) < 0.3 and abs(right - x1) < 0.3 and y0 <= top and bottom <= y1   # its text fills its box

    [doc] = bundle["docs"]
    assert (doc["kind"], doc["view"], len(doc["pages"])) == ("xlsx", "page", 2)
    assert bundle["files"] == [{"name": "Mängdförteckning el.xlsx", "pages": 2, "doc": "D1"}]
    assert "unrendered" not in bundle


def test_a_quote_of_a_masked_amount_in_a_cell_is_kept_as_the_sheet_prints_it(tmp_path):
    data, lines, _ = read(tmp_path, {"Mängdförteckning el.xlsx": workbook})
    row = {**source(lines, "D1", 1, "Avtalssumma C8: 48 500 kr"), "q": f"Avtalssumma C8: {MASK} kr"}
    draft = {"krav": [{"id": "K1", "kind": "villkor", "text": "", "refs": [row]}]}
    bundle, report, _ = built(draft, data, lines)
    assert [r["q"] for r in bundle["krav"][0]["refs"]] == ["Avtalssumma\nC8: 48 500 kr"]
    assert report["dropped"] == []


def test_a_csv_is_one_sheet_whose_cells_are_addressed_as_in_excel(tmp_path):
    raw = "﻿Dokument;Beskrivning;Datum\nE-10-1.pdf;Plan 1, kraft och belysning;2027-01-15\nE-10-2.pdf;;\n"
    data, lines, _ = read(tmp_path, {"Dokumentförteckning.csv": raw.encode()})
    [f] = data["files"]
    assert f["kind"] == "csv" and [p["text"] for p in f["pages"]] == [
        "A1: Dokument\tB1: Beskrivning\tC1: Datum\nA2: E-10-1.pdf\tB2: Plan 1, kraft och belysning\tC2: 2027-01-15\n"
        "A3: E-10-2.pdf"]
    draft = {"flags": [{"id": "F1", "kind": "notering", "title": "", "desc": "", "posts": [], "refs": [
        source(lines, "D1", 1, q) for q in ("Plan 1, kraft och belysning", "Plan 2, kraft")]}]}
    bundle, report, _ = built(draft, data, lines)
    assert [r["q"] for r in bundle["flags"][0]["refs"]] == ["Plan 1, kraft och belysning"]
    assert len(report["dropped"]) == 1 and bundle["docs"][0]["kind"] == "xlsx"


def test_a_csv_from_swedish_excel_is_read_by_its_semicolons_and_a_list_of_one_column_keeps_each_row_whole(tmp_path):
    """Swedish Excel writes Windows-1252, semicolons and decimal commas: the file is read, its rows split at the
    semicolons and its numbers keep their commas. A list of one column has no delimiter and keeps each row whole."""
    sheet = "Pos;Benämning;Mängd;Tid h\n1.1;Kabel EKK 3G1,5;120;0,05\n1.2;Uttag 2-pol;48;0,35\n"
    data, _, _ = read(tmp_path, {"Mängdförteckning.csv": sheet.encode("cp1252"),
                                 "Ritningsförteckning.csv": b"Plan 1 kraft\nPlan 2 belysning\nPlan 3 tele\n"})
    priced, listed = [p["text"].splitlines() for f in data["files"] for p in f["pages"]]
    assert [len(row.split("\t")) for row in priced] == [4, 4, 4]
    assert priced[1:] == ["A2: 1.1\tB2: Kabel EKK 3G1,5\tC2: 120\tD2: 0,05",
                          "A3: 1.2\tB3: Uttag 2-pol\tC3: 48\tD3: 0,35"]
    assert listed == ["A1: Plan 1 kraft", "A2: Plan 2 belysning", "A3: Plan 3 tele"]


@pytest.mark.parametrize("make, kind", [
    (workbook, "xlsx"),                                                        # a workbook under the old name
    (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + bytes(504), "unread"),               # the old binary format
])
def test_an_xls_is_read_when_it_holds_a_workbook_of_todays_format(tmp_path, make, kind):
    data, _, manifest = read(tmp_path, {"Rapport.xls": make})
    assert data["files"][0]["kind"] == kind and ("D1" in manifest) == (kind == "xlsx")


def test_a_number_shows_as_swedish_excel_shows_it(tmp_path):
    def numbers(path: Path) -> None:
        wb = openpyxl.Workbook()
        ws = wb.active
        assert ws is not None
        ws.title = "Tal"
        for i, (v, fmt, _) in enumerate(NUMBERS, 1):
            ws.cell(i, 1, v).number_format = fmt
        wb.save(path)

    data, _, _ = read(tmp_path, {"Tal.xlsx": numbers})
    assert rows(data["files"][0]["pages"][0])[1:] == [f"A{i}: {shown}" for i, (_, _, shown) in enumerate(NUMBERS, 1)]


def test_a_sheet_longer_than_a_page_goes_on_over_pages_that_each_start_with_its_name(tmp_path):
    tall = " ".join(f"Kabelstege {n} monteras ovan undertak i korridoren." for n in range(1, 121))  # 50 drawn lines
    cells = [[f"1.{n}", f"Vägguttag {n} infällt"] for n in range(1, 121)]
    cells.insert(60, ["Beskrivning", tall])

    def long(path: Path) -> None:
        wb = openpyxl.Workbook()
        ws = wb.active
        assert ws is not None
        ws.title = "Mängder"
        for row in cells:
            ws.append(row)
        wb.save(path)

    data, lines, manifest = read(tmp_path, {"Mängdförteckning.xlsx": long})
    pages = [rows(p) for p in data["files"][0]["pages"]]
    assert len(pages) == len(lines["D1"]) == manifest["D1"]["pages"] > 3
    assert all(page[0] == "Blad: Mängder" for page in pages)
    every = "".join(f"A{n}: {a}B{n}: {b}" for n, (a, b) in enumerate(cells, 1))
    assert _norm("".join(r for page in pages for r in page[1:])) == _norm(every)   # every row, once, in order
    assert all(0 <= x < x + w <= 100 and 0 <= y < y + h <= 100 for page in lines["D1"] for x, y, w, h, _ in page)


def test_a_whole_reading_checks_a_quote_from_a_sheet_against_its_cells(tmp_path):
    """Both houses' descriptions and a workbook, D3. The answer quotes a row it prints and the same row misquoted."""
    workbook(tmp_path / "Mängder.xlsx")
    files = {f"Hus {i}.pdf": pdf([ref(i)["q"]]) for i in (1, 2)}
    files["Mängder.xlsx"] = (tmp_path / "Mängder.xlsx").read_bytes()
    true, false = ({"d": "D3", "p": 1, "line": 9, "endLine": 9, "q": f"B3: Vägguttag {n}-vägs infällt"} for n in (2, 3))

    def answer(step, body):
        listed = step.startswith("list-")
        a = reply("list-1" if listed else step, body)
        shown = re.findall(r"--- D3 sida (\d+)", body["contents"][0]["parts"][1]["text"]) if listed else []
        if shown:
            pages = [{"p": int(p), "summary": "Mängder"} for p in shown]
            a["docs"].append({"id": "D3", "name": "Mängder", "short": "M", "group": "EL", "type": "Mängdförteckning",
                              "relevant": True, "pages": pages})
            a["sidor"] += [{"d": "D3", **page, "bild": False, "form": False} for page in pages]
            a["krav"].append({"cat": "arbete", "text": "Montera vägguttag", "refs": [true, false]})
        return a

    folder = read_whole(tmp_path / "tender", tmp_path / "hus/one", files, answers(answer))
    bundle, report, sources = (json.loads((folder / f"{name}.json").read_text())
                               for name in ("bundle", "report", "sources"))
    assert bundle["krav"][0]["refs"] == [true]
    assert [d["ref"] for d in report["dropped"]] == [false]
    # The quote is boxed on its own cell, the ninth line. A result with a quote its page lacks is never delivered.
    cell = json.loads((folder / "b/lines/D3.json").read_text())[0][8]
    assert [s["boxes"] for s in sources["refs"] if s["q"] == true["q"]] == [[pytest.approx(cell[:4], abs=0.5)]]
    with pytest.raises(ValueError, match="unlocated"):
        final_sources(folder, bundle | {"krav": [{"refs": [false]}]})
