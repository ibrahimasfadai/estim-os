"""Invented workbooks. A quote identifies what to supply, its cell identifies where to put it."""
import hashlib
import json
import sys
from pathlib import Path
from xml.etree import ElementTree as ET
from zipfile import ZipFile

import openpyxl
import pytest
from openpyxl.styles import Border, PatternFill, Protection, Side
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.formula import ArrayFormula, DataTableFormula
from openpyxl.worksheet.worksheet import Worksheet

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline.workbook import check_fields, form_layout, recover_text, split_fields

UNLOCKED = Protection(locked=False)
HIGHLIGHT = PatternFill("solid", fgColor="FFAABBCC")
SHEET = "xl/worksheets/sheet1.xml"


def saved(tmp_path, book, *headings, edit=None):
    """Edit the saved XML for features openpyxl itself does not write."""
    path = tmp_path / "private.xls"    # intake recognises an xlsx saved under an older extension
    book.save(path)
    if edit:
        with ZipFile(path) as archive:
            parts = {k: archive.read(k) for k in archive.namelist()}
        edit(parts)
        with ZipFile(path, "w") as archive:
            for name, raw in parts.items():
                archive.writestr(name, raw)
    return {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "kind": "xlsx", "id": "D4",
            "pages": [{"p": i, "text": f"Blad: {title}\nA1: [belopp maskerat]"} for i, title in enumerate(headings, 1)]}


def cells(sheet, key):
    return {address: group for group in sheet[key] for address in group["cells"].split()}


def test_retry_cannot_promote_an_offer_hidden_cell_or_another_occurrence_of_the_same_label(tmp_path):
    book = openpyxl.Workbook()
    ws = book.worksheets[0]
    ws.protection.sheet = True
    for cell in ("A2", "A3", "B2", "B3", "C2"):
        ws[cell].protection = UNLOCKED
        ws[cell] = "Egen roll"
    ws.column_dimensions["C"].hidden = True
    file = saved(tmp_path, book, ws.title)
    layout = form_layout(file)
    addresses = file["pages"][0]["whole_cells"] = ["A2", "A3", "C2"]
    lines = [[[0, 0, 1, 1, f"{a}: Egen roll"] for a in addresses]]
    row, other, hidden = [dict(d="D4", p=1, line=i, endLine=i, q=b[4]) for i, b in enumerate(lines[0], 1)]
    field = dict(cell="1!A2", section="Roll", kind="text", label="Egen roll", refs=[row], unit="", answer=None)
    price = dict(field, cell="1!B2", kind="price", refs=[row, other])

    def retry(proposed, retained=price):
        return recover_text(layout, [retained], [*proposed, retained], file, lines)[1]

    assert retry([field]) == ["1!A2"]
    assert not retry([field, field])
    assert not retry([field], dict(price, cell="1!B3"))
    assert not retry([field], dict(price, refs=[other, row]))
    assert not retry([dict(field, cell="1!C2", refs=[hidden])], dict(price, refs=[hidden, other]))
    for change in (dict(kind="price"), dict(answer={"value": "A", "refs": [row]}), dict(label="Annan roll"),
                   dict(cell="1!A3"), dict(refs=[other]), dict(refs=[dict(row, d="D3")])):
        assert not retry([field | change])
    file["pages"][0]["whole_cells"][0] = None  # a wrapped continuation that resembles an address
    assert not retry([field])


def test_only_physical_destinations_survive_and_the_quote_can_point_elsewhere(tmp_path):
    book = openpyxl.Workbook()
    ws = book.worksheets[0]
    ws.title = "private title"
    ws.protection.sheet = True
    ws["A1"] = "private label"
    ws["C3"], ws["C5"], ws["C7"], ws["C9"] = 0, "private placeholder", "=SUM(C3,879456)", 879456
    for pos in ("C1", "C3", "C5", "C7", "C9", "D1", "E1", "F1"):
        ws[pos].fill = HIGHLIGHT
        ws[pos].protection = UNLOCKED
    ws["C1"].number_format = "0.00%"
    ws["C9"].number_format = '0.00 "private format"'
    ws["B3"].fill = HIGHLIGHT    # same fill on a locked blank
    ws["C11"].protection = UNLOCKED    # no fill
    ws["C11"].border = Border(bottom=Side(style="thin"))
    ws.merge_cells("C11:G11")
    ws.row_dimensions[5].hidden = True
    ws.row_dimensions[5].height = 6.5
    ws.column_dimensions.group("D", "E", hidden=True)
    ws.column_dimensions["F"].width = 16
    file = saved(tmp_path, book, ws.title)
    original = json.dumps(file)
    layout = form_layout(file)
    assert json.dumps(file) == original
    assert "private" not in json.dumps(layout) and "879456" not in json.dumps(layout)
    assert "SUM" not in json.dumps(layout) and "maskerat" not in json.dumps(layout)
    [sheet] = layout["sheets"]
    assert sheet["index"] == 1 and sheet["pages"] == [1] and sheet["state"] == "visible" and sheet["protected"]
    assert sheet["hidden_rows"] == [5] and sheet["hidden_columns"] == ["D:E"]
    assert sheet["row_heights"]["5"] == 6.5 and sheet["column_widths"]["F"] == 16
    assert sheet["merged"] == ["C11:G11"]
    editable = cells(sheet, "editable")
    assert set(editable) == {"C1", "C3", "C9", "C11", "F1"}
    assert editable["C1"]["content"] == "blank" and editable["C1"]["format"] == "0.00%"
    assert editable["C3"]["content"] == editable["C9"]["content"] == "number"
    assert editable["C3"]["style"] != editable["C9"]["style"]
    assert ws["C11"].border.bottom and editable["C11"]["border"] != 0
    assert editable["C11"]["fill"] != editable["C1"]["fill"] and editable["C1"]["fill_color"] == "rgb FFAABBCC"
    assert not any(group["locked"] for group in sheet["editable"])
    assert set(cells(sheet, "hidden")) == {"D1", "E1", "C5"}
    assert cells(sheet, "hidden")["C5"]["content"] == "text"
    assert set(cells(sheet, "fixed")) == {"A1", "B3"}
    assert cells(sheet, "fixed")["B3"]["locked"] and cells(sheet, "fixed")["B3"]["content"] == "blank"
    assert cells(sheet, "fixed")["B3"]["fill"] == editable["C1"]["fill"]
    [formula] = sheet["formulas"]
    assert formula["cells"] == "C7" and not formula["locked"] and formula["style"] == editable["C3"]["style"]
    Path(file["path"]).unlink()     # replay uses only the saved request
    replay = json.loads(json.dumps(layout))
    fields = [{"cell": f"1!{c}", "refs": [{"d": "D4", "p": 1, "q": "A1: private label"}]} for c in editable]
    check_fields(replay, fields)
    for address in ("A1", "B3", "D1", "E1", "C5", "C7", "D11", "G11", "XFD1048576"):
        with pytest.raises(ValueError):
            check_fields(replay, [{"cell": "1!" + address}])


def test_empty_and_hidden_sheets_count_even_when_paper_pages_do_not_match_sheet_numbers(tmp_path):
    book = openpyxl.Workbook()
    for state in ("hidden", "veryHidden", "visible", "visible"):
        ws = book.create_sheet()
        ws.sheet_state = state
        ws["B2"] = True
        ws["C2"] = "=1+2"
    layout = form_layout(saved(tmp_path, book, "Sheet1 (dolt)", "Sheet2 (dolt)", "Sheet3", "Sheet3", "Sheet4"))
    empty, hidden, more, visible, last = layout["sheets"]
    assert not empty["pages"] and not empty["editable"]
    assert hidden["pages"] == [1] and more["pages"] == [2] and visible["pages"] == [3, 4] and last["pages"] == [5]
    assert more["state"] == "veryHidden"
    assert not hidden["editable"] and not more["editable"]
    assert cells(more, "hidden")["C2"]["content"] == "formula"
    assert not visible["protected"] and cells(visible, "editable")["B2"]["locked"]
    assert cells(visible, "editable")["B2"]["content"] == "boolean"
    check_fields(layout, [{"cell": "4!B2"}, {"cell": "5!B2"}])
    for cell in ("1!B2", "2!B2", "3!B2", "6!B2", "4!C2"):
        with pytest.raises(ValueError):
            check_fields(layout, [{"cell": cell}])
    with pytest.raises(ValueError, match="duplicates 4!B2"):
        check_fields(layout, [{"cell": "4!B2", "section": "I"}, {"cell": "4!B2", "section": "II"}])


def test_identical_printed_headings_leave_the_page_mapping_open(tmp_path):
    book = openpyxl.Workbook()
    hidden = book.worksheets[0]
    hidden.title = "Summary"
    hidden.sheet_state = "hidden"
    visible = book.create_sheet("Summary (dolt)")
    for ws in (hidden, visible, book.create_sheet("Another")):
        ws["A1"] = "label"
    layout = form_layout(saved(tmp_path, book, visible.title, visible.title, visible.title, "Another"))
    first, second, third = layout["sheets"]
    assert first["pages"] == second["pages"] == []
    assert first["ambiguous_pages"] == second["ambiguous_pages"] == [1, 2, 3]
    assert third["pages"] == [4] and "ambiguous_pages" not in third
    assert "Summary" not in json.dumps(layout)
    check_fields(layout, [{"cell": "2!A1"}])
    with pytest.raises(ValueError):
        check_fields(layout, [{"cell": "1!A1"}])


def test_only_exact_uppercase_single_addresses_are_valid(tmp_path):
    book = openpyxl.Workbook()
    book.worksheets[0]["AB90"] = 0
    layout = form_layout(saved(tmp_path, book))
    check_fields(layout, [{"cell": "1!AB90"}])
    for cell in ("1!ab90", "AB90", "$AB$90", "1!$AB$90", "1!AB90:AB90", "1!AB90 ", "1!AB090", "01!AB90",
                 "1!AB90\n", "Sheet!AB90", "0!AB90", "1!AB91", "1!A0", "", 0, None, []):
        with pytest.raises(ValueError, match="field 1"):
            check_fields(layout, [{"cell": cell}])
    with pytest.raises(ValueError, match="field 2"):
        check_fields(layout, [{"cell": "1!AB90"}, {}])
    with pytest.raises(ValueError):
        check_fields(layout, {})  # type: ignore[arg-type]


def test_only_workbooks_need_a_file_matching_the_intake_hash(tmp_path):
    for kind in ("csv", "pdf", "docx"):
        assert form_layout({"kind": kind}) == {}
        check_fields({}, [{"label": "Name"}])
    book = openpyxl.Workbook()
    file = saved(tmp_path, book)
    book.worksheets[0]["A1"] = "Ny rubrik"
    changed = saved(tmp_path, book)
    assert form_layout(changed)["sheets"]
    with pytest.raises(ValueError):
        form_layout(file)


def test_array_and_data_table_outputs_are_calculated_but_shared_formula_gaps_are_not(tmp_path):
    book = openpyxl.Workbook()
    ws = book.worksheets[0]
    ws["A1"] = ArrayFormula("A1:A2", "=ROW(A1:A2)")
    ws["B1"] = DataTableFormula("B1:B2")
    ws["A2"], ws["B2"] = 3, 7     # saved results, no formula tag
    ws["C1"], ws["C3"] = "=10", "=12"
    ws["C2"].fill = HIGHLIGHT

    def shared(parts):
        parts[SHEET] = parts[SHEET].replace(b"<f>10</f>", b'<f t="shared" si="2" ref="C1:C3">10</f>').replace(
            b"<f>12</f>", b'<f t="shared" si="2"/>')

    layout = form_layout(saved(tmp_path, book, edit=shared))
    [sheet] = layout["sheets"]
    assert sheet["formula_ranges"] == ["A1:A2", "B1:B2"]
    assert set(cells(sheet, "formulas")) == {"A1", "A2", "B1", "B2", "C1", "C3"}
    assert set(cells(sheet, "editable")) == {"C2"}
    check_fields(layout, [{"cell": "1!C2"}])
    with pytest.raises(ValueError):
        check_fields(layout, [{"cell": "1!B2"}])


def test_inherited_styles_hidden_dimensions_and_explicit_overrides(tmp_path):
    book = openpyxl.Workbook()
    ws = book.worksheets[0]
    ws.protection.sheet = True
    ws.column_dimensions["C"].protection = UNLOCKED
    ws.row_dimensions[4].protection = UNLOCKED
    ws["C1"], ws["B4"], ws["C7"] = "prompt", 4, 9
    ws["C2"] = 1
    ws["C2"].fill = HIGHLIGHT
    ws.merge_cells("C9:E10")    # an empty merge with no stored top-left cell

    def zero_height(parts):
        parts[SHEET] = parts[SHEET].replace(b'<row r="7"', b'<row r="7" ht="0"')

    [sheet] = form_layout(saved(tmp_path, book, edit=zero_height))["sheets"]
    assert set(cells(sheet, "editable")) == {"C1", "B4", "C9"}
    assert set(cells(sheet, "fixed")) == {"C2"}
    assert set(cells(sheet, "hidden")) == {"C7"}


def test_applied_cell_protection_overrides_the_parent_and_disabled_protection_inherits_it(tmp_path):
    book = openpyxl.Workbook()
    ws = book.worksheets[0]
    ws.protection.sheet = True
    # Each entry is (parent style, applyProtection, local locked). None omits the corresponding XML.
    formats = [(0, None, None), (0, "0", "0"), (1, "false", "1"), (1, "true", "1"), (0, "1", "0"),
               (1, None, None), (1, "1", None), (2, "0", "0"), (0, "1", None), (1, None, "1"),
               (0, None, "0"), (1, None, "false"), (3, "0", "1")]
    ws.append(list(range(len(formats))))

    def styles(parts):
        root = ET.fromstring(parts["xl/styles.xml"])
        parents, local = root.find("{*}cellStyleXfs"), root.find("{*}cellXfs")
        assert parents is not None and local is not None
        ns = root.tag.partition("}")[0] + "}"
        parents.clear()
        for apply, locked in (("1", "1"), ("1", "0"), ("0", "0"), (None, "0")):
            xf = ET.SubElement(parents, ns + "xf")
            if apply is not None:
                xf.set("applyProtection", apply)
            ET.SubElement(xf, ns + "protection", locked=locked)
        parents.set("count", str(len(parents)))
        local.clear()
        for parent, apply, locked in formats:
            xf = ET.SubElement(local, ns + "xf", xfId=str(parent))
            if apply is not None:
                xf.set("applyProtection", apply)
            if locked is not None:
                ET.SubElement(xf, ns + "protection", locked=locked)
        local.set("count", str(len(local)))
        parts["xl/styles.xml"] = ET.tostring(root)
        grid = ET.fromstring(parts[SHEET])
        for index, cell in enumerate(grid.findall(".//{*}c")):
            cell.set("s", str(index))
        parts[SHEET] = ET.tostring(grid)

    layout = form_layout(saved(tmp_path, book, edit=styles))
    [sheet] = layout["sheets"]
    assert set(cells(sheet, "editable")) == {"C1", "E1", "F1", "L1", "M1"}
    assert set(cells(sheet, "fixed")) == {"A1", "B1", "D1", "G1", "H1", "I1", "J1", "K1"}
    check_fields(layout, [{"cell": "1!C1"}, {"cell": "1!E1"}, {"cell": "1!F1"}])
    with pytest.raises(ValueError):
        check_fields(layout, [{"cell": "1!B1"}])


def test_missing_style_table_blocks_writes_only_on_protected_sheets(tmp_path):
    book = openpyxl.Workbook()
    book.create_sheet()
    for ws in book.worksheets:
        ws["A1"] = "untouched"
    book.worksheets[0].protection.sheet = True

    def no_styles(parts):
        del parts["xl/styles.xml"]

    layout = form_layout(saved(tmp_path, book, edit=no_styles))
    protected, plain = layout["sheets"]
    assert cells(protected, "fixed")["A1"]["locked"]
    assert cells(plain, "editable")["A1"]["locked"]
    check_fields(layout, [{"cell": "2!A1"}])
    with pytest.raises(ValueError):
        check_fields(layout, [{"cell": "1!A1"}])


def test_only_active_row_styles_override_column_defaults_and_explicit_cell_styles_always_win(tmp_path):
    book = openpyxl.Workbook()
    ws = book.worksheets[0]
    ws.protection.sheet = True
    ws.column_dimensions["B"].protection = UNLOCKED
    for row in range(1, 6):
        ws.append([1, 2])
        ws.row_dimensions[row].protection = UNLOCKED
    ws.row_dimensions[2].protection = Protection(locked=True)
    ws.row_dimensions[2].fill = HIGHLIGHT
    ws["A2"].protection = UNLOCKED

    def flags(parts):
        grid = ET.fromstring(parts[SHEET])
        one, two, three, four, five = grid.findall(".//{*}row")
        one[1].set("s", "0")
        two.set("customFormat", "true")
        three.set("customFormat", "0")
        four.set("customFormat", "false")
        del five.attrib["customFormat"]
        parts[SHEET] = ET.tostring(grid)

    layout = form_layout(saved(tmp_path, book, edit=flags))
    [sheet] = layout["sheets"]
    assert set(cells(sheet, "editable")) == {"A1", "A2", "B3", "B4", "B5"}
    assert set(cells(sheet, "fixed")) == {"B1", "B2", "A3", "A4", "A5"}
    with pytest.raises(ValueError):
        check_fields(layout, [{"cell": "1!A3"}])


def test_validation_ranges_supply_review_evidence_without_creating_answer_cells(tmp_path):
    book = openpyxl.Workbook()
    ws = book.worksheets[0]
    ws["A1"] = "label"
    ws.add_data_validation(DataValidation(type="list", sqref="B1 C3:XFD1048576", formula1='"private,secret"',
                                          prompt="private", error="secret"))
    layout = form_layout(saved(tmp_path, book))
    [sheet] = layout["sheets"]
    assert sheet["validation_ranges"] == ["B1", "C3:XFD1048576"]
    assert "validation_ranges_truncated" not in sheet
    assert "private" not in json.dumps(layout) and "secret" not in json.dumps(layout)
    assert len(json.dumps(layout)) < 1000
    assert set(cells(sheet, "editable")) == {"A1"}
    for address in ("1!B1", "1!C3", "1!XFD1048576"):
        with pytest.raises(ValueError):
            check_fields(layout, [{"cell": address}])


def test_extended_validation_scopes_are_bounded_and_report_truncation(tmp_path):
    def many_ranges(parts):
        addresses = " ".join(f"$B${i}" for i in range(1, 2001))
        xml = f"""<extLst><ext uri="private">
            <dataValidations xmlns="http://schemas.microsoft.com/office/spreadsheetml/2009/9/main">
              <dataValidation type="list"><formula1>private</formula1>
                <sqref xmlns="http://schemas.microsoft.com/office/excel/2006/main">{addresses}</sqref>
              </dataValidation>
            </dataValidations></ext></extLst></worksheet>"""
        parts[SHEET] = parts[SHEET].replace(b"</worksheet>", xml.encode())

    layout = form_layout(saved(tmp_path, openpyxl.Workbook(), edit=many_ranges))
    [sheet] = layout["sheets"]
    assert sheet["validation_ranges_truncated"]
    assert sheet["validation_ranges"] == [f"B{i}" for i in range(1, 257)]
    assert not sheet["editable"] and "private" not in json.dumps(layout)


def test_sparse_sheet_does_not_expand_even_an_enormous_merge(tmp_path, monkeypatch):
    book = openpyxl.Workbook()
    ws = book.worksheets[0]
    ws["A1"] = "top"
    ws["B3"].fill = HIGHLIGHT
    ws["XFD1048576"].fill = HIGHLIGHT

    def merge(parts):
        parts[SHEET] = parts[SHEET].replace(b"</sheetData>", b'</sheetData><mergeCells>'
                                            b'<mergeCell ref="A2:XFD1048575"/></mergeCells>')

    file = saved(tmp_path, book, edit=merge)

    def refuse(*_args, **_kwargs):
        pytest.fail("walked the whole rectangle")

    monkeypatch.setattr(Worksheet, "_clean_merge_range", refuse)
    monkeypatch.setattr(Worksheet, "iter_rows", refuse)
    layout = form_layout(file)
    assert len(json.dumps(layout)) < 1000
    assert set(cells(layout["sheets"][0], "editable")) == {"A1", "A2", "XFD1048576"}
    check_fields(layout, [{"cell": "1!A2"}, {"cell": "1!XFD1048576"}])
    with pytest.raises(ValueError):
        check_fields(layout, [{"cell": "1!B3"}])


def test_hidden_by_default_and_column_range_without_a_width(tmp_path):
    book = openpyxl.Workbook()
    ws = book.worksheets[0]
    ws.append(["first", "second", "third"])
    ws.append(["fourth"])
    ws.merge_cells("D4:F4")

    def dimensions(parts):
        parts[SHEET] = parts[SHEET].replace(b"<sheetFormatPr ", b'<sheetFormatPr zeroHeight="1" ').replace(
            b"<sheetData>", b'<cols><col min="2" max="3" hidden="true"/></cols><sheetData>'
        ).replace(b'<row r="1">', b'<row r="1" hidden="0">').replace(b'<c r="A1"', b"<c")

    [sheet] = form_layout(saved(tmp_path, book, edit=dimensions))["sheets"]
    assert sheet["hidden_rows"] == [2, 4] and sheet["hidden_columns"] == ["B:C"]
    assert set(cells(sheet, "editable")) == {"A1"}
    assert set(cells(sheet, "hidden")) == {"B1", "C1", "A2", "D4"}


def test_an_out_of_bounds_address_is_never_offered(tmp_path):
    book = openpyxl.Workbook()
    book.worksheets[0]["XFE1"] = "beyond the last column"
    with pytest.raises(ValueError):
        form_layout(saved(tmp_path, book))


def test_floating_controls_are_separate_and_only_link_presence_is_reported(tmp_path):
    book = openpyxl.Workbook()
    book.worksheets[0]["A4"] = "label"

    def controls(parts):
        parts[SHEET] = parts[SHEET].replace(b"</worksheet>", b"""
          <controls xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
            <control r:id="shape1" name="private caption"><controlPr><anchor>
              <from><col>2</col><row>2</row></from><to><col>3</col><row>4</row></to>
            </anchor></controlPr></control>
            <control r:id="shape2"/><control r:id="unknown"/><control r:id="other"/>
          </controls></worksheet>""")
        parts["xl/worksheets/_rels/sheet1.xml.rels"] = b"""
          <Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
            <Relationship Id="shape1" Type="ctrlProp" Target="../ctrlProps/ctrl1.xml"/>
            <Relationship Id="shape2" Type="ctrlProp" Target="/xl/ctrlProps/ctrl2.xml"/>
            <Relationship Id="other" Type="control" Target="../activeX/activeX1.xml"/>
          </Relationships>"""
        parts["xl/ctrlProps/ctrl1.xml"] = b'<formControlPr objectType="CheckBox"/>'
        parts["xl/ctrlProps/ctrl2.xml"] = b'<formControlPr objectType="CheckBox" fmlaLink="private!$A$2"/>'
        parts["xl/activeX/activeX1.xml"] = b'<ocx/>'

    layout = form_layout(saved(tmp_path, book, edit=controls))
    [sheet] = layout["sheets"]
    assert sheet["controls"] == [{"kind": "checkbox", "anchor": "C3:D5", "linked": False},
                                 {"kind": "checkbox", "anchor": "", "linked": True},
                                 {"kind": "control", "anchor": "", "linked": None},
                                 {"kind": "control", "anchor": "", "linked": None}]
    assert "private" not in json.dumps(layout)
    with pytest.raises(ValueError):
        check_fields(layout, [{"cell": "1!C3"}])


@pytest.mark.parametrize("defect", [
    None, "linked", "unknown link", "unknown kind", "duplicate anchor", "duplicate row", "ambiguous", "shared",
    "end boundary", "unrelated blank", "second label", "other sheet", "ambiguous page", "hidden",
    "no address prefix", "two lines", "two refs", "address only", "malformed anchor", "unlocked label",
    "unprotected", "omitted upper label", "omitted lower label", "swapped labels", "invented label", "partial quote",
])
def test_missing_cells_need_distinct_verified_labels_and_one_possible_assignment(tmp_path, defect):
    book = openpyxl.Workbook()
    book.worksheets[0].sheet_state = "hidden"
    ws = book.create_sheet("Val")
    ws.protection.sheet = defect != "unprotected"
    ws["A48"], ws["A49"] = "Ett", "Två"
    ws["D9"].protection = UNLOCKED
    if defect == "unlocked label":
        ws["A48"].protection = UNLOCKED
    if defect == "unrelated blank":
        ws["B48"].protection = UNLOCKED
    if defect == "second label":
        ws["B48"] = "Tre"
    if defect == "hidden":
        ws.row_dimensions[48].hidden = True
    layout = form_layout(saved(tmp_path, book, ws.title))
    other, sheet = layout["sheets"]
    a = {"kind": "checkbox", "linked": False, "anchor": "C47:C49"}
    b = {**a, "anchor": "C48:C50"}
    sheet["controls"] = [a, b]
    pages = [[[0, 0, 1, 1, text] for text in ("A48: Ett", "A49: Två")]]
    origins = [["A48", "A49"]]
    fields = [{"section": "S", "label": box[4].partition(": ")[2], "kind": "text", "unit": "", "answer": None,
               "refs": [{"d": "D4", "p": 1, "line": i, "endLine": i, "q": box[4]}]}
              for i, box in enumerate(pages[0], 1)]
    ref = fields[0]["refs"][0]
    match defect:
        case None:
            addressed, questions = split_fields(layout, fields, "D4", pages, origins)
            assert not addressed
            assert questions == [{**fields[0], "position": 1, "sheet": 2, "anchor": "C47:C49"},
                                 {**fields[1], "position": 2, "sheet": 2, "anchor": "C48:C50"}]
            return
        case "linked":
            a["linked"] = True
        case "unknown link":
            a["linked"] = None
        case "unknown kind":
            a["kind"] = "control"
        case "duplicate anchor":
            sheet["controls"].append(dict(a))
        case "duplicate row":
            fields[1]["refs"] = [ref]
        case "ambiguous":
            a["anchor"] = "C47:C50"
        case "shared":
            sheet["controls"] = [b]
        case "omitted upper label" | "omitted lower label":
            sheet["controls"] = [b]
            fields.pop(0 if defect == "omitted upper label" else 1)
        case "swapped labels":
            fields[0]["label"], fields[1]["label"] = fields[1]["label"], fields[0]["label"]
        case "invented label":
            fields[0]["label"] = "Garantitid 10 år"
        case "partial quote":
            ref["q"] = "Et"
        case "end boundary":
            b["anchor"] = "C48:C49"
        case "other sheet":
            other["controls"] = [sheet["controls"].pop()]
        case "ambiguous page":
            other["pages"] = [1]
        case "no address prefix":
            pages[0][0][4] = ref["q"] = "Ett"
        case "two lines":
            ref.update(endLine=2, q="A48: Ett A49: Två")
        case "two refs":
            fields[0]["refs"].append(fields[1]["refs"][0])
        case "address only":
            ref["q"] = "A48"
        case "malformed anchor":
            a["anchor"] = ":C49"
    # Ordinary fields never inherit these checks, even on a sheet with unsupported controls.
    actual = [{"cell": "2!D9"}]
    assert split_fields(layout, actual, "D4", pages, []) == (actual, [])
    with pytest.raises(ValueError):
        split_fields(layout, fields, "D4", pages, origins)


def test_compatibility_alternatives_describe_one_shape_and_links_can_be_inline(tmp_path):
    book = openpyxl.Workbook()
    book.worksheets[0]["A1"] = "label"

    def controls(parts):
        parts[SHEET] = parts[SHEET].replace(b"</worksheet>", b"""
          <controls xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
                    xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">
            <mc:AlternateContent>
              <mc:Choice Requires="x14">
                <control r:id="shape1" shapeId="9"><controlPr linkedCell="private!$A$4"><anchor>
                  <from><col>1</col><row>1</row></from><to><col>2</col><row>2</row></to>
                </anchor></controlPr></control>
              </mc:Choice>
              <mc:Fallback><control r:id="legacy" shapeId="9"/></mc:Fallback>
            </mc:AlternateContent>
            <control shapeId="10"><controlPr linkedCell="secret!$B$7"/></control>
            <control r:id="shape2" shapeId="11"/>
          </controls></worksheet>""")
        parts["xl/worksheets/_rels/sheet1.xml.rels"] = b"""
          <Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
            <Relationship Id="shape1" Type="ctrlProp" Target="../ctrlProps/ctrl1.xml"/>
            <Relationship Id="shape2" Type="ctrlProp" Target="../ctrlProps/ctrl2.xml"/>
          </Relationships>"""
        parts["xl/ctrlProps/ctrl1.xml"] = b'<formControlPr objectType="CheckBox"/>'
        parts["xl/ctrlProps/ctrl2.xml"] = b'<formControlPr objectType="Drop" linkedCell="private!$C$5"/>'

    layout = form_layout(saved(tmp_path, book, edit=controls))
    [sheet] = layout["sheets"]
    assert sheet["controls"] == [{"kind": "checkbox", "anchor": "B2:C3", "linked": True},
                                 {"kind": "control", "anchor": "", "linked": True},
                                 {"kind": "control", "anchor": "", "linked": True}]
    assert "private" not in json.dumps(layout) and "secret" not in json.dumps(layout)
