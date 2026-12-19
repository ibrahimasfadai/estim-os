"""Only invented workbooks. Cached values are inserted as a spreadsheet application would save them."""
import hashlib
import re
import urllib.request
from zipfile import ZipFile

import openpyxl
import pytest
import test_integrated as fixtures
from openpyxl.styles import Protection
from openpyxl.worksheet.formula import ArrayFormula, DataTableFormula

from eval import whole
from pipeline import check, integrated, load, preview, read, run, save
from pipeline.intake import MASK, intake, sheet_pages, whole_cells, workers

pilot = fixtures.pilot
workbook_form = fixtures.workbook_form


def test_complete_cell_proof_survives_page_breaks_and_requires_verified_legacy_input(tmp_path, monkeypatch):
    monkeypatch.setattr("pipeline.intake.PLAIN_LINES", 2)
    book = openpyxl.Workbook()
    sheet = book.worksheets[0]
    sheet["A17"] = fixtures.line_filler("A17") + " A18: Ändrad garanti"
    sheet["A18"] = "Elektronisk faktura"
    path = tmp_path / "input.xlsx"
    book.save(path)
    pages, boxes, _ = sheet_pages(path, "D1", tmp_path, typed=True)
    file = {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "pages": pages}
    expected = [[None, None], [None, None], [None, "A18"]]
    assert boxes[1][1][4] == "A18: Ändrad garanti"
    assert whole_cells(file, boxes) == expected
    pages[0].pop("whole_cells")
    with pytest.raises(ValueError, match="incomplete workbook cell index"):
        whole_cells(file, boxes)
    for page in pages[1:]:
        page.pop("whole_cells")
    assert whole_cells(file, boxes) == expected
    with pytest.raises(ValueError, match="boxes differ"):
        whole_cells(file, list(reversed(boxes)))
    path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="intake hash"):
        whole_cells(file, boxes)
    path.unlink()
    with pytest.raises(ValueError, match="cannot verify"):
        whole_cells(file, boxes)


def cached(path, values):
    with ZipFile(path) as archive:
        parts = {n: archive.read(n) for n in archive.namelist()}
    for sheet, column, value in values:
        name = f"xl/worksheets/sheet{sheet}.xml"
        start = parts[name].index(f'<c r="{column}"'.encode())
        end = parts[name].index(b"</c>", start)
        cell = parts[name][start:end]
        assert b"<v></v>" in cell
        parts[name] = parts[name][:start] + cell.replace(b"<v></v>", f"<v>{value}</v>".encode()) + parts[name][end:]
    with ZipFile(path, "w") as archive:
        for name, data in parts.items():
            archive.writestr(name, data)


def test_typed_values_stay_private_through_requests_preview_and_source_replay(pilot, workbook_form, monkeypatch):
    workbook_form = workbook_form.rename(workbook_form.with_name("Hus 2_81345_kr.xlsx"))
    book = openpyxl.load_workbook(workbook_form)
    sheet = book.worksheets[1]
    sheet["B6"] = "=Sheet!Z47+35867"
    sheet["C6"], sheet["C6"].number_format = 0.17329, "0.000%"
    sheet["C6"].protection = Protection(locked=False)
    sheet["D6"] = 81527
    sheet["E6"], sheet["E6"].number_format = 83657, '#,##0.00 [$€-407]'
    sheet["F6"], sheet["F6"].number_format = "=A4*9", '0 "kr"'
    sheet.column_dimensions["F"].hidden = True
    sheet["G8"] = "=SUM(A4:B4)"
    sheet.row_dimensions[8].hidden = True
    sheet["A9"] = 84531
    sheet.row_dimensions[9].number_format = '#,##0 "kr"'
    sheet["H10"] = 84532
    sheet.column_dimensions["H"].number_format = '"SEK "#,##0'
    sheet["I10"] = 84533
    sheet.column_dimensions["I"].number_format = '0 "sekunder"'
    book.save(workbook_form)
    cached(workbook_form, [(2, "B6", 81639), (2, "F6", 82431), (2, "G8", 82763)])
    expected = ["B6: 81639", "C6: 17,329%", "E6: 83 657,00 €", "F6: 82431 kr", "G8: 82763", "A9: 84531", "H10: 84532"]
    visible = [f"B6: {MASK}", f"C6: {MASK}%", f"E6: {MASK} €", f"F6: {MASK} kr", f"G8: {MASK}",
               f"A9: {MASK}", f"H10: {MASK}"]
    fields, publish = pilot["reply"], preview.publish
    refs, snapshots = [], []

    def echo(step, body):
        answer = fields(step, body)
        if step == "list-1":
            text = body["contents"][0]["parts"][1]["text"]
            for n, q in re.findall(r"(?m)^\[(\d+)\] ((?:B6|C6|E6|F6|G8|A9|H10): [^\n]*)", text):
                refs.append({**fixtures.ref(2), "line": int(n), "endLine": int(n), "q": q})
            assert [r["q"] for r in refs] == visible
            answer["krav"][1].update(text="Kontrollera " + " ".join(visible), refs=refs)
        if step == "form-1":
            answer["form"][1]["refs"] = refs[1:2]
        if step == "review":
            answer["checklist"][0]["refs"] = refs
        return answer

    def observe(folder, *args):
        publish(folder, *args)
        snapshots.append(load(folder / "preview.json"))

    pilot["reply"] = echo
    monkeypatch.setattr(preview, "publish", observe)
    folder = run.main(pilot["args"])
    for step, body in [*pilot["requests"].items(), ("preview", snapshots)]:
        compact = re.sub(r"[.,\s]+", "", str(body))
        for value in ("81639", "17329", "8365700", "82431", "82763", "35867", "Sheet!Z47", "SUM(A4:B4)",
                      "84531", "84532", "81345"):
            assert value not in compact, step
    for step in ("list-1", "form-1"):
        text = str(pilot["requests"][step])
        assert all(q in text for q in visible) and "D6: 81527" in text and "I10: 84533" in text
    for step in ("embed-0002", "decision-price-001", "decision-pair-001", "frame", "posts-2", "review"):
        assert MASK in str(pilot["requests"][step]), step
    raw = load(folder / "b/lines/D2.json")
    bundle = load(folder / "bundle.json")
    assert load(folder / "report.json")["quotes"]["dropped"] == 0
    for row in (bundle["krav"][1], bundle["checklist"][0]):
        assert [r["q"] for r in row["refs"]] == expected
    field = bundle["anbud"]["sections"][0]["fields"][1]
    assert field["cell"] == "2!C3" and field["src"]["q"] == expected[1]
    assert [r["q"] for r in snapshots[0]["rows"][1]["refs"]] == visible
    for ref, shown, value in zip(refs, snapshots[0]["rows"][1]["refs"], expected, strict=True):
        assert raw[0][ref["line"] - 1][4] == value
        assert shown["boxes"] == check.resolve_quote(raw, 1, value, ref["line"], ref["line"])
    boxes = whole.line_boxes(folder, bundle)
    restored = whole.checked_ref(refs[0], boxes, redacted={"D2"})
    assert restored and restored["q"] == expected[0]
    assert whole.checked_ref({**refs[0], "q": expected[0]}, boxes, redacted={"D2"}) is None
    workbook_form.unlink()
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: pytest.fail("unexpected request during replay"))
    for name, content in run.rebuild(folder).items():
        assert content == (folder / name).read_bytes()


def test_sensitive_cells_keep_their_own_box_positions_on_wrapping_and_across_sheets(tmp_path, monkeypatch):
    monkeypatch.setattr("pipeline.intake.PLAIN_LINES", 2)
    root, folder = tmp_path / "input", tmp_path / "run"
    root.mkdir()
    path = root / "Forms.xls"
    book = openpyxl.Workbook()
    first = book.worksheets[0]
    first["A1"] = 83591
    first["B1"] = "17,329%"
    first["C1"] = True
    first["D1"] = "=1+1"
    first["E1"], first["E1"].number_format = 31, '0"%"'
    first["F1"], first["F1"].number_format = 79, "[$-409]0"
    first["G1"], first["G1"].number_format = 0, "0%"
    first["H1"] = 0
    hidden = book.create_sheet("Other")
    hidden.sheet_state = "veryHidden"
    hidden["A1"] = "=Sheet!A1"
    hidden["A1"].number_format = '"'+ "Förklaring " * 22 + '"0'
    hidden["A2"], hidden["A2"].number_format = .17329, "0.000%"
    hidden["A3"] = 35297
    hidden.row_dimensions[3].number_format = "0.00%"
    hidden["B4"] = 74126
    hidden.column_dimensions["B"].number_format = "0%"
    hidden["A5"] = ArrayFormula("A5:A6", "=ROW(A5:A6)")
    hidden["A6"] = 83714
    hidden["A7"] = DataTableFormula("A7:A8")
    hidden["A8"] = 82817
    book.save(path)
    cached(path, [(2, "A1", 83591), (2, "A5", 82436)])
    stale = {"sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "xlsx_currency": True, "approx": False,
             "pages": [{"p": 1, "w": 595, "h": 842, "text": "A1: 83591"}]}
    save(folder / "intake/D1.json", stale)
    with workers() as pool:
        data = intake(root, folder, False, pool, integrated=True)
        legacy = intake(root, tmp_path / "legacy", False, pool)
    assert data["workbook_version"] == 4 and "workbook_version" not in legacy
    lines = read.tender_lines(folder, data)
    assert lines == read.tender_lines(tmp_path / "legacy", legacy)
    assert (folder / "b/lines/D1.json").read_bytes() == (tmp_path / "legacy/b/lines/D1.json").read_bytes()
    view = integrated.numbered_intake(data, lines, False)["files"][0]["pages"]
    original = load(folder / "b/lines/D1.json")
    assert integrated.numbered_intake(data, {"D1": original}, False)["files"][0]["pages"] == view
    assert all("private_numbers" not in p and "whole_cells" not in p for p in view)
    assert all(t in view[0]["text"] for t in ("A1: 83591", "B1: 17,329%", "C1: SANT", f"E1: {MASK}%",
                                             "F1: 79", f"G1: {MASK}%", "H1: 0"))
    assert "D1:" not in view[0]["text"]
    assert len(view) > 8 and "Förklaring" in view[1]["text"]
    hidden_text = "\n".join(p["text"] for p in view[1:])
    assert hidden_text.count(MASK) == 7
    assert all(t not in hidden_text for t in ("83591", "17,329", "35297", "74126", "83714", "82817", "82436"))
    continued = 0
    for i, page in enumerate(lines["D1"], 1):
        assert (folder / f"b/pages/D1-{i}.webp").read_bytes() == (tmp_path / f"legacy/b/pages/D1-{i}.webp").read_bytes()
        for j, box in enumerate(page, 1):
            if i > 1 and "83591" in box[4]:
                assert "A1:" not in box[4]  # continuation of the formatted numeric cell
                ref = {"d": "D1", "p": i, "line": j, "endLine": j, "q": MASK}
                assert check.place(ref, lines) == (i, "83591")
                continued += 1
    assert continued == 1
