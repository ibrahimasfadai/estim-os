"""Spreadsheets: intake draws each sheet as plain pages of its rows, every cell as its address and the text Excel shows,
so a cell's text reaches the model and a quote of it is checked and boxed like any other. Every file is invented.

A formula shows the value Excel saved with the file. A number shows as its format prints it: a date as YYYY-MM-DD, a
percentage times 100 with %, an amount with its thousands apart and its kr. A hidden sheet or row is read and says it
is hidden. An empty cell, such as one the bidder is to fill in, draws nothing. A CSV is one sheet without a name. A
workbook saved under the old .xls name is read; a file in the old binary format is not."""
import datetime as dt
import hashlib
import io
import json
import sys
import urllib.request
import zipfile
from pathlib import Path

import openpyxl
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline.check import _norm, build, resolve_quote  # noqa: E402
from pipeline.intake import MASK, Unreadable, _fit, intake, workers  # noqa: E402
from pipeline.read import tender_parts  # noqa: E402
from pipeline.run import main as run  # noqa: E402

KR = '_-* #,##0\\ "kr"_-;\\-* #,##0\\ "kr"_-;_-* "-"??\\ "kr"_-;_-@_-'    # the accounting format a tender form uses
WIDE = [f"Område {n}: belysning och kraft" for n in range(1, 9)]
NUMBERS = [(0.125, "0%", "13%"), (2.5, "0", "3"), (1234.5, "#,##0", "1 235"), (2.675, "0.00", "2,68"),   # half up
           (-1500, KR, "-1 500 kr"), (2.5, "General", "2,5"), (7318690123456, "General", "7318690123456"),
           (72431, "0 [$kr-41D]", "72431 kr"), (72432, "#,##0.00 [$SEK-41D]", "72 432,00 SEK"),
           (72433, "[$SEK-41D] #,##0", "SEK 72 433"), (72434, '"SEK "0', "SEK 72434"),
           (72435, "[$kr]0", "kr72435"), (17, "[Red][$-409]0", "17"),
           (72436.5, "General [$kr-41D]", "72436,5 kr"), (72437, "[$SEK-41D] General", "SEK 72437"),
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


def read(tmp_path: Path, files: dict[str, object], mask: bool = False):
    """intake of a tender made of `files` (name -> a function that writes the file, or its bytes): the intake data,
    each doc's lines and the manifest."""
    tender = tmp_path / "tender"
    tender.mkdir()
    for name, make in files.items():
        make(tender / name) if callable(make) else (tender / name).write_bytes(make)  # type: ignore[arg-type]
    data = intake(tender, tmp_path / "run", mask, workers())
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

    parts, files = tender_parts(data, tmp_path / "run")
    assert "=== D1 | Mängdförteckning el.xlsx | xlsx | 2 sidor ===" in parts[0]["text"]
    assert first["text"] in parts[0]["text"] and second["text"] in parts[0]["text"] and len(parts) == 1 and files == {}


def test_a_true_quote_from_a_cell_is_kept_and_boxed_on_its_row_and_a_false_one_is_dropped(tmp_path):
    data, lines, _ = read(tmp_path, {"Mängdförteckning el.xlsx": workbook})
    true, false, hidden = "Vägguttag 2-vägs infällt", "Vägguttag 3-vägs infällt", "Reservkraft ingår inte"
    draft = {"krav": [{"id": "K1", "kind": "arbete", "text": "", "refs": [
        {"d": "D1", "p": 1, "q": true}, {"d": "D1", "p": 1, "q": false}, {"d": "D1", "p": 1, "q": hidden}]}]}
    bundle, report, _ = build(draft, data, lines, "test", "2026-01-01T00:00:00+00:00", {}, {})
    assert bundle["krav"][0]["refs"] == [{"d": "D1", "p": 1, "q": true}, {"d": "D1", "p": 2, "q": hidden}]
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


def test_with_mask_amounts_an_amount_in_a_cell_is_masked_and_its_quote_kept_as_printed(tmp_path):
    data, lines, _ = read(tmp_path, {"Mängdförteckning el.xlsx": workbook}, mask=True)
    assert "A8: Avtalssumma\tC8: [belopp maskerat] kr" in rows(data["files"][0]["pages"][0])
    draft = {"krav": [{"id": "K1", "kind": "villkor", "text": "", "refs": [
        {"d": "D1", "p": 1, "q": f"Avtalssumma C8: {MASK} kr"}]}]}
    bundle, report, _ = build(draft, data, lines, "test", "2026-01-01T00:00:00+00:00", {}, {})
    assert bundle["krav"][0]["refs"] == [{"d": "D1", "p": 1, "q": "Avtalssumma C8: 48 500 kr"}]
    assert report["dropped"] == []


def test_a_csv_is_one_sheet_whose_cells_are_addressed_as_in_excel(tmp_path):
    raw = "﻿Dokument;Beskrivning;Datum\nE-10-1.pdf;Plan 1, kraft och belysning;2027-01-15\nE-10-2.pdf;;\n"
    data, lines, _ = read(tmp_path, {"Dokumentförteckning.csv": raw.encode()})
    [f] = data["files"]
    assert f["kind"] == "csv" and [p["text"] for p in f["pages"]] == [
        "A1: Dokument\tB1: Beskrivning\tC1: Datum\nA2: E-10-1.pdf\tB2: Plan 1, kraft och belysning\tC2: 2027-01-15\n"
        "A3: E-10-2.pdf"]
    draft = {"flags": [{"id": "F1", "kind": "notering", "title": "", "desc": "", "posts": [], "refs": [
        {"d": "D1", "p": 1, "q": "Plan 1, kraft och belysning"}, {"d": "D1", "p": 1, "q": "Plan 2, kraft"}]}]}
    bundle, report, _ = build(draft, data, lines, "test", "2026-01-01T00:00:00+00:00", {}, {})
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


def test_hidden_amounts_and_saved_formula_values_keep_their_units_on_resuming_an_old_intake(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    assert ws is not None
    ws.row_dimensions[6].hidden = True
    ws["C6"], ws["C6"].number_format = "=2*36216", "#,##0.00 [$SEK-41D]"
    ws.column_dimensions["H"].hidden = True
    ws["H8"], ws["H8"].number_format = 72431, "[$kr-41D] 0"
    hidden = wb.create_sheet("Bilaga")
    hidden.sheet_state = "hidden"
    hidden["A1"], hidden["A1"].number_format = 58311, "0 [$kr-41D]"
    path = tmp_path / "source.xlsx"
    wb.save(path)
    saved(path, {"2*36216": 72432})
    raw = path.read_bytes()
    record = tmp_path / "run" / "intake" / "D1.json"
    record.parent.mkdir(parents=True)
    record.write_text(json.dumps({"sha256": hashlib.sha256(raw).hexdigest(), "approx": False,
                                  "pages": [{"p": 1, "w": 595, "h": 842, "text": "H8: 72431"}]}))
    data, lines, _ = read(tmp_path, {"Form.xls": raw})
    first, second = data["files"][0]["pages"]
    assert rows(first)[1:] == ["(dold rad)\tC6: 72 432,00 SEK", "H8: kr 72431"]
    assert rows(second) == ["Blad: Bilaga (dolt)", "A1: 58311 kr"]
    assert [b[4] for b in lines["D1"][0][1:]] == ["(dold rad)", "C6: 72 432,00 SEK", "H8: kr 72431"]


class FixedWidth:
    getlength = staticmethod(len)


@pytest.mark.parametrize("price", ["56789 kr", "48 501,50 SEK", "SEK 48 501,50", "kr - 48 501", "SEK48 501,25",
                                   "48 501,50 \u00a0kr", "12 345kr", "876 544 (kr)", "SEK (876 545)",
                                   "(SEK): 876 546", "SEK –876548", "(876549) kr"])
def test_a_cell_wraps_outside_the_price_at_every_possible_word_break(price):
    before = "A8: Kabel med skärm"
    for left in range(1, len(price) + 1):
        pieces = _fit(f"{before} {price} per meter.", FixedWidth(), len(before) + left)
        assert price in pieces[1]
        assert " ".join(pieces) == f"{before} {price} per meter."


@pytest.mark.parametrize("form", ["{} kr", "SEK {}", "SEK{}", "{}kr"])
def test_repeated_prices_in_one_cell_can_wrap_between_complete_prices(form):
    prices = [form.format(f"{n} 456,50") for n in range(1, 8)]
    assert _fit("A1: " + " ".join(prices), FixedWidth(), 13) == ["A1:", *prices]


def test_an_impossibly_wide_price_cannot_be_cut_into_bare_digits():
    for price in ("SEK 123 456 789", "123456789012kr", "1234567890 kr"):
        with pytest.raises(Unreadable, match="wider"):
            _fit(f"A1: {price}", FixedWidth(), 12)
    assert _fit("A1: abcdefghijklmnop", FixedWidth(), 12) == ["A1:", "abcdefghijkl", "mnop"]


def test_a_price_stays_in_one_quotable_original_box_even_across_a_page_break(tmp_path, monkeypatch):
    monkeypatch.setattr("pipeline.intake.PLAIN_LINES", 2)
    before = ("Vid arbete utanför ordinarie arbetstid betalas ett särskilt tillägg. "
              "Detta tillägg beräknas per påbörjad dag")
    after = "83726 kr per lag."

    def wrapped(path: Path):
        wb = openpyxl.Workbook()
        assert wb.active is not None
        wb.active["A14"] = f"{before} {after}"
        wb.save(path)

    data, lines, _ = read(tmp_path, {"Form.xlsx": wrapped})
    first, second = data["files"][0]["pages"]
    assert rows(first)[1:] == [f"A14: {before}"]
    assert rows(second)[1:] == [after]
    [_, box] = lines["D1"][1]
    assert box[4] == after and box[0] + box[2] <= 92
    assert resolve_quote(lines["D1"], 2, after) == [box[:4]]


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


def test_a_whole_reading_checks_a_quote_from_a_sheet_against_its_cells(tmp_path, monkeypatch):
    """run.py from intake to bundle, each request answered by a stand-in for the AI gateway, so no model is asked."""
    tender, runs = tmp_path / "tender", tmp_path / "runs"
    tender.mkdir()
    workbook(tender / "Mängdförteckning el.xlsx")
    true, false = "Vägguttag 2-vägs infällt", "Vägguttag 3-vägs infällt"
    answers = {"list-1": {"krav": [{"kind": "arbete", "text": "", "refs": [{"d": "D1", "p": 1, "q": true},
                                                                          {"d": "D1", "p": 1, "q": false}]}]},
               "frame": {"sections": []}, "review-a": {"flags": []},
               "review-b": {"checklist": [], "products": []}, "docs-1": {"docs": [], "form": []},
               "antal": {"tallies": []}}
    monkeypatch.setenv("AI_GATEWAY_URL", "https://ai-gateway.test")
    monkeypatch.setenv("AI_GATEWAY_TOKEN", "token")
    monkeypatch.setattr(urllib.request, "urlopen", lambda req, timeout: io.BytesIO(json.dumps({"candidates": [
        {"content": {"parts": [{"text": json.dumps(answers[req.get_header("X-step")])}]}, "finishReason": "STOP"}]}
    ).encode()))
    run([str(tender), "test", "--runs", str(runs), "--run-id", "r1", "--keys", str(tmp_path / "no-keys.json")])
    bundle = json.loads((runs / "test" / "r1" / "bundle.json").read_text())
    events = [json.loads(line) for line in (runs / "test" / "r1" / "events.jsonl").read_text().splitlines()]
    assert bundle["krav"][0]["refs"] == [{"d": "D1", "p": 1, "q": true}]
    assert [e["found"]["dropped"] for e in events if (e["step"], e["event"]) == ("list-1", "end")] == [1]
