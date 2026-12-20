"""Physical evidence for a workbook form, alongside intake's unchanged pages of text.

Only the original worksheet order and cell addresses tie the two together. A writable
cell can be a spacer or a label. The reader decides which answers the form requests.
"""
import hashlib
from bisect import bisect_left, bisect_right
from collections import defaultdict
from contextlib import closing
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree as ET

import openpyxl
from openpyxl.cell.read_only import ReadOnlyCell
from openpyxl.packaging.relationship import get_dependents, get_rels_path
from openpyxl.styles import PatternFill
from openpyxl.styles.numbers import BUILTIN_FORMATS
from openpyxl.utils import coordinate_to_tuple, get_column_letter
from openpyxl.worksheet.cell_range import CellRange
from openpyxl.xml.constants import ARC_STYLE, REL_NS, SHEET_MAIN_NS

MAIN = f"{{{SHEET_MAIN_NS}}}"
WORKBOOK_VERSION = 4  # includes literal currencies in inherited row and column formats
MAX_VALIDATION_RANGES = 256    # review hints only, never expand a rectangle or replace stored cells
Point = tuple[int, int]    # row, column


class WorkbookLines(list):
    """Unchanged printed boxes, with a separate index of the digits to hide on each page."""

    def __init__(self, lines, pages):
        super().__init__(lines)
        self.private_numbers = []
        for p, (page, boxes) in enumerate(zip(pages, lines, strict=True)):
            for i, start, stop in page["private_numbers"]:
                if not (0 <= i < len(boxes) and 0 <= start < stop <= len(boxes[i][4])):
                    raise ValueError("invalid workbook number position")
                self.private_numbers.append((p, i, start, stop))


def indexed_lines(file, lines):
    """Attach the same positions on intake, preview, verification and replay. Older runs have no index."""
    if isinstance(lines, WorkbookLines):
        return lines
    if file.get("kind") == "xlsx" and any("private_numbers" in page for page in file["pages"]):
        return WorkbookLines(lines, file["pages"])
    return lines


def current_intake(data):
    return all(data.get("workbook_version") == WORKBOOK_VERSION
               and all(isinstance(p.get("private_numbers"), list) for p in f["pages"])
               for f in data["files"] if f.get("kind") == "xlsx")


def _address(row: int, column: int) -> str:
    if not (1 <= row <= 1048576 and 1 <= column <= 16384):
        raise ValueError("outside worksheet")
    return f"{get_column_letter(column)}{row}"


def _unlocked_styles(book) -> set[int]:
    """openpyxl drops applyProtection. Resolve each cell format against its named style before grouping cells."""
    archive = book._archive
    if ARC_STYLE not in archive.namelist():
        return set()
    root = ET.fromstring(archive.read(ARC_STYLE))

    def unlocked(xf: ET.Element) -> bool:
        protection = xf.find(MAIN + "protection")
        return protection is not None and protection.get("locked") in ("0", "false")

    parents = {i for i, xf in enumerate(root.iterfind(f"{MAIN}cellStyleXfs/{MAIN}xf"))
               if xf.get("applyProtection", "1") in ("1", "true") and unlocked(xf)}
    result = set()
    for i, xf in enumerate(root.iterfind(f"{MAIN}cellXfs/{MAIN}xf")):
        # An applied local protection replaces the parent, including a reset to the default (locked).
        apply = xf.get("applyProtection")
        inherited = int(xf.get("xfId", "-1")) in parents
        if apply in ("1", "true"):
            writable = unlocked(xf)
        elif apply is None and xf.find(MAIN + "protection") is not None:
            # With no application flag, do not infer permission from conflicting lock settings.
            writable = inherited and unlocked(xf)
        else:
            writable = inherited
        if writable:
            result.add(i)
    return result


def _validations(root: ET.Element) -> dict:
    """A validation can cover otherwise absent cells. Keep only canonical addresses for review."""
    ranges = []
    for validation in root.iterfind(".//{*}dataValidation"):
        refs = validation.get("sqref") or validation.findtext("{*}sqref") or ""
        for ref in refs.split(None, MAX_VALIDATION_RANGES):
            if len(ranges) == MAX_VALIDATION_RANGES:
                return {"validation_ranges": ranges, "validation_ranges_truncated": True}
            ranges.append(CellRange(ref).coord)
    return {"validation_ranges": ranges} if ranges else {}


def _controls(archive, path: str, root: ET.Element) -> list[dict]:
    """Excel form controls live outside the cells. Report the geometry, never a caption or link formula."""
    def linked(prop: ET.Element) -> bool:
        return bool(prop.get("linkedCell", "").strip() or prop.get("fmlaLink", "").strip())

    objects = root.findall(".//{*}control")
    if not objects:
        return []
    rels = get_rels_path(path)
    members = set(archive.namelist())
    links = get_dependents(archive, rels) if rels in members else []
    targets = {r.Id: r.Target for r in links if r.TargetMode != "External"}
    controls = {}
    for obj in objects:
        # A compatibility choice and its fallback may use different relationships for the same shape.
        rid = obj.get(f"{{{REL_NS}}}id")
        key = obj.get("shapeId") or rid or obj
        control = controls.setdefault(key, {"kind": "control", "anchor": "", "linked": None})
        anchor = []
        for point in (obj.find(".//{*}from"), obj.find(".//{*}to")):
            if point is not None and (row := point.findtext("{*}row")) and (col := point.findtext("{*}col")):
                anchor.append(_address(int(row) + 1, int(col) + 1))
        control["anchor"] = control["anchor"] or ":".join(anchor)
        if any(linked(prop) for prop in obj.iterfind(".//{*}controlPr")):
            control["linked"] = True
        target = targets.get(rid)
        if target in members:
            prop = ET.fromstring(archive.read(target))
            if prop.tag.rpartition("}")[2] == "formControlPr":
                if prop.get("objectType") == "CheckBox":
                    control["kind"] = "checkbox"
                control["linked"] = control["linked"] or linked(prop)
    return list(controls.values())


def _covered(points: list[Point], areas: list[CellRange]):
    """Only stored cells within the ranges. A merge or array can span millions of empty rows."""
    for area in areas:
        start = bisect_left(points, (area.min_row, area.min_col))
        stop = bisect_right(points, (area.max_row, area.max_col))
        for i in range(start, stop):
            row, col = points[i]
            if area.min_col <= col <= area.max_col:
                yield row, col


def _content(cell: ET.Element, calculated: list[CellRange]) -> str:
    formula = cell.find(MAIN + "f")
    if formula is not None:
        # A shared formula has an f element on each participant and can span unrelated blanks.
        if formula.get("t") in ("array", "dataTable") and (ref := formula.get("ref")):
            calculated.append(CellRange(ref))
        return "formula"
    if not cell.findtext(MAIN + "v") and cell.find(MAIN + "is") is None:
        return "blank"
    return {"n": "number", "b": "boolean", "d": "date", "e": "error"}.get(cell.get("t", "n"), "text")


def _grid(archive, path: str, *, numeric_only: bool = False):
    """Stream only actual rows under sheetData. Drawing anchors also have row and col tags."""
    cells: dict[Point, tuple[int | None, str]] = {}
    calculated: list[CellRange] = []
    r = 0
    in_grid = False
    with archive.open(path) as source:
        tree = ET.iterparse(source, events=("start", "end"))
        _, root = next(tree)
        for event, row in tree:
            if row.tag == MAIN + "sheetData":
                in_grid = event == "start"
            if not in_grid or event != "end" or row.tag != MAIN + "row":
                continue
            r = int(row.get("r", r + 1))
            row.set("r", str(r))
            c = 0
            for cell in row.findall(MAIN + "c"):
                point = coordinate_to_tuple(cell.attrib["r"]) if "r" in cell.attrib else (r, c + 1)
                c = point[1]
                content = _content(cell, calculated)  # also collect array ranges with uncached anchors
                if numeric_only and (cell.get("t", "n") != "n" or not cell.findtext(MAIN + "v")):
                    continue
                style = int(cell.attrib["s"]) if "s" in cell.attrib else None
                cells[point] = style, content
            del row[:]    # keep the dimension attributes, release all cell values
    return root, cells, calculated


def _default_styles(root: ET.Element) -> tuple[dict[int, int], dict[int, int]]:
    rows = {int(row.attrib["r"]): int(row.get("s", "0")) for row in root.iterfind(f"{MAIN}sheetData/{MAIN}row")
            if row.get("customFormat") in ("1", "true")}
    columns = {}
    for col in root.iterfind(f"{MAIN}cols/{MAIN}col"):
        if "style" in col.attrib:
            span = range(int(col.attrib["min"]), int(col.attrib["max"]) + 1)
            columns.update(dict.fromkeys(span, int(col.attrib["style"])))
    return rows, columns


def _private_sheet(ws, private_format, styles) -> set[Point]:
    root, cells, calculated = _grid(ws.parent._archive, ws._worksheet_path, numeric_only=True)
    rows, columns = _default_styles(root)
    private = set(_covered(sorted(cells), calculated))
    for (r, c), (style, content) in cells.items():
        if content == "formula":
            private.add((r, c))
        elif content == "number":
            if style is None:
                style = rows.get(r, columns.get(c, 0))
            if style not in styles:
                styles[style] = private_format(ReadOnlyCell(ws, r, c, None, style_id=style).number_format)
            if styles[style]:
                private.add((r, c))
    return private


def private_cells(raw: bytes, private_format) -> list[set[Point]]:
    """The data-only reader loses formula identity. Use the same bytes and worksheet order to recover it.
    A shared formula has its own f tag. Array and data table followers can have only a cached value.
    """
    styles = {}
    with closing(openpyxl.load_workbook(BytesIO(raw), read_only=True, keep_links=False)) as book:
        return [_private_sheet(ws, private_format, styles) for ws in book.worksheets]


def _group(ws, style: int, locked: bool, content: str, addresses: list[str]) -> dict:
    """Resolve the style once for all these cells. Custom number formats can contain private text."""
    cell = ReadOnlyCell(ws, 1, 1, None, style_id=style)
    fmt, fill = cell.style_array, cell.fill
    group = {"style": style, "locked": locked, "fill": fmt.fillId, "border": fmt.borderId,
             "format": BUILTIN_FORMATS.get(fmt.numFmtId, fmt.numFmtId),
             "content": content, "cells": " ".join(addresses)}
    if isinstance(fill, PatternFill) and fill.patternType == "solid":
        color = fill.fgColor
        group["fill_color"] = f"{color.type} {color.value}"
    return group


def _sheet(ws, index: int, unlocked: set[int]) -> dict:
    # openpyxl's read-only reader resolves sheet relationships and styles without
    # constructing merged tails. Its public row iterator still fills every gap.
    archive, path = ws.parent._archive, ws._worksheet_path
    root, cells, calculated = _grid(archive, path)
    merged = [CellRange(m.attrib["ref"]) for m in root.findall(f"{MAIN}mergeCells/{MAIN}mergeCell")]
    anchors = {(m.min_row, m.min_col) for m in merged}
    for point in anchors:
        cells.setdefault(point, (None, "blank"))
    points = sorted(cells)
    tails = set(_covered(points, merged)) - anchors
    formulas = set(_covered(points, calculated))

    heights, widths = {}, {}
    row_styles, col_styles = _default_styles(root)
    fmt = root.find(MAIN + "sheetFormatPr")
    default_hidden = fmt is not None and fmt.get("zeroHeight") in ("1", "true")
    hidden_rows = {r for r, _ in points} if default_hidden else set()
    for row in root.iterfind(f"{MAIN}sheetData/{MAIN}row"):
        r = int(row.attrib["r"])
        if "ht" in row.attrib:
            heights[str(r)] = float(row.attrib["ht"])
        if row.get("hidden", "1" if default_hidden else "0") in ("1", "true") or heights.get(str(r)) == 0:
            hidden_rows.add(r)
        else:
            hidden_rows.discard(r)
    hidden_columns, hidden_cols = [], set()
    for col in root.iterfind(f"{MAIN}cols/{MAIN}col"):
        first, last = int(col.attrib["min"]), int(col.attrib["max"])
        name = get_column_letter(first) + (":" + get_column_letter(last) if last != first else "")
        columns = range(first, last + 1)
        if "width" in col.attrib:
            widths[name] = float(col.attrib["width"])
        if col.get("hidden") in ("1", "true") or widths.get(name) == 0:
            hidden_columns.append(name)
            hidden_cols.update(columns)
    protection = root.find(MAIN + "sheetProtection")
    protected = protection is not None and protection.get("sheet") in ("1", "true")
    sheet = {"index": index, "pages": [],
             "state": ws.sheet_state, "protected": protected, "row_heights": heights, "column_widths": widths,
             "hidden_rows": sorted(hidden_rows), "hidden_columns": hidden_columns,
             "merged": [a.coord for a in merged], "formula_ranges": [a.coord for a in calculated],
             "controls": _controls(archive, path, root), **_validations(root),
             "editable": [], "fixed": [], "hidden": [], "formulas": []}

    groups = defaultdict(list)
    for row, col in points:
        if (row, col) in tails:
            continue
        style, content = cells[row, col]
        if style is None:    # even an explicit style 0 overrides both row and column defaults
            style = row_styles.get(row, col_styles.get(col, 0))
        if (row, col) in formulas:
            content = "formula"
        hidden = ws.sheet_state != "visible" or row in hidden_rows or col in hidden_cols
        groups[hidden, style, content].append(_address(row, col))
    for (hidden, style, content), addresses in groups.items():
        group = _group(ws, style, style not in unlocked, content, addresses)
        if hidden:
            sheet["hidden"].append(group)
        elif content == "formula":
            sheet["formulas"].append(group)
        elif protected and group["locked"]:
            sheet["fixed"].append(group)
        else:
            sheet["editable"].append(group)
    return sheet


def verified_bytes(file: dict) -> bytes:
    raw = Path(file["path"]).read_bytes()
    if hashlib.sha256(raw).hexdigest() != file.get("sha256"):
        raise ValueError("workbook does not match the intake hash")
    return raw


def form_layout(file: dict) -> dict:
    """Extract the workbook's stored cells, including styled blanks, and merge anchors. Never copy values."""
    if file.get("kind") != "xlsx":
        return {}
    raw = verified_bytes(file)
    with closing(openpyxl.load_workbook(BytesIO(raw), read_only=True, keep_links=False)) as book:
        unlocked = _unlocked_styles(book)
        sheets, headings = [], defaultdict(list)
        for i, ws in enumerate(book.worksheets, 1):
            sheet = _sheet(ws, i, unlocked)
            sheets.append(sheet)
            heading = f"Blad: {ws.title}" + (" (dolt)" if ws.sheet_state != "visible" else "")
            headings[heading].append(sheet)
        # A visible title can end in intake's hidden-sheet suffix. Never claim these pages for either sheet.
        for page in file["pages"]:
            matches = headings[page["text"].partition("\n")[0]]
            for sheet in matches:
                key = "pages" if len(matches) == 1 else "ambiguous_pages"
                sheet.setdefault(key, []).append(page["p"])
        return {"sheets": sheets}


def check_fields(layout: dict, fields: list[dict]) -> None:
    """Check one whole form, using only the layout recorded with the request. Sources are checked separately."""
    if not layout:
        return
    if not isinstance(fields, list):
        raise ValueError("workbook fields must be a list")
    editable = {f"{sheet['index']}!{address}" for sheet in layout["sheets"]
                for group in sheet["editable"] for address in group["cells"].split()}
    seen = set()
    for i, field in enumerate(fields, 1):
        cell = field.get("cell") if isinstance(field, dict) else None
        if not isinstance(cell, str) or cell not in editable:
            raise ValueError(f"workbook field {i} needs an editable cell in worksheet!A1 format")
        if cell in seen:
            raise ValueError(f"workbook field {i} duplicates {cell}")
        seen.add(cell)


def recover_text(layout, fields, previous, file, lines):
    """Keep an omitted text input only when the retry still cites that entire cell as its row label.
    Never combine two different field orders or inherit a value, a price, or an unverified source.
    """
    from pipeline.check import workbook_boxes
    from pipeline.intake import MASK, whole_cells

    kept = {f["cell"]: f for f in fields}
    if not kept or len(previous) <= len(kept):
        return fields, []
    try:
        check_fields(layout, previous)
    except ValueError:
        return fields, []
    if [f["cell"] for f in previous if f["cell"] in kept] != list(kept):
        return fields, []

    targets = {f"{s['index']}!{a}": s for s in layout["sheets"] if s["state"] == "visible" and s["protected"]
               for g in s["editable"] if not g["locked"] and g["content"] == "text" for a in g["cells"].split()}
    origins, visible = whole_cells(file, lines), workbook_boxes(lines)
    recovered = {}
    for field in previous:
        cell = field["cell"]
        if (cell in kept or cell not in targets or field["kind"] != "text" or field["unit"]
                or field["answer"] is not None or len(field["refs"]) != 1):
            continue
        ref, = field["refs"]
        page, line = ref["p"], ref["line"]
        sheet, address = cell.split("!")
        if (ref["d"] != file["id"] or page not in targets[cell]["pages"] or line != ref["endLine"]
                or not 1 <= line <= len(origins[page - 1]) or origins[page - 1][line - 1] != address
                or ref["q"] != visible[page - 1][line - 1][4] or MASK in ref["q"]
                or ref["q"] != f"{address}: {field['label']}" or not field["label"].strip()):
            continue
        row, _ = coordinate_to_tuple(address)
        if any(f["section"] == field["section"] and len(f["refs"]) == 2 and f["refs"][0] == ref
               and key.startswith(sheet + "!") and coordinate_to_tuple(key.split("!")[1])[0] == row
               for key, f in kept.items()):
            recovered[cell] = field
    merged = kept | recovered
    return [merged[f["cell"]] for f in previous if f["cell"] in merged], list(recovered)


def _checkboxes(sheet: dict, labels: dict | None = None) -> dict:
    """Match label-only rows to distinct controls. Without field positions, key matches by label address."""
    # Only a single fixed text cell can be a label. Even a prefilled editable cell may need an answer.
    rows: dict[int, str | None] = {}
    for kind in ("editable", "fixed", "formulas", "hidden"):
        for group in sheet[kind]:
            if kind == "fixed" and group["content"] == "blank":
                continue
            for cell in group["cells"].split():
                row, _ = coordinate_to_tuple(cell)
                fixed_label = kind == "fixed" and group["content"] == "text"
                rows[row] = cell if fixed_label and row not in rows else None

    controls = {}
    for control in sheet["controls"]:
        anchor = control["anchor"]
        if control["kind"] != "checkbox" or control["linked"] is not False or anchor in controls:
            raise ValueError("unverified or repeated workbook control")
        first, _, last = anchor.partition(":")
        if not first or not last:
            raise ValueError("incomplete checkbox anchor")
        top, left = coordinate_to_tuple(first)
        bottom, right = coordinate_to_tuple(last)
        if top >= bottom or left > right or first != _address(top, left) or last != _address(bottom, right):
            raise ValueError("invalid checkbox anchor")
        controls[anchor] = top, bottom, left

    def nearby(row, col):
        return {a for a, (top, bottom, left) in controls.items() if top <= row < bottom and col < left}

    if labels is None:
        labels = {cell: cell for row, cell in rows.items() if cell and nearby(row, coordinate_to_tuple(cell)[1])}
    choices = {}
    for position, address in labels.items():
        row, col = coordinate_to_tuple(address)
        if rows.pop(row, None) != address:
            raise ValueError(f"workbook field {position} needs a distinct label-only row")
        # The lower drawing boundary starts the next row. Overlapping spans can still force one assignment.
        choices[position] = nearby(row, col)

    matched = {}
    while choices:
        # With no forced row, every remaining row has an alternative (a cycle or an unused control),
        # or there is no complete assignment. Either way a unique assignment is impossible.
        forced = next((p for p, options in choices.items() if len(options) == 1), None)
        if forced is None:
            raise ValueError("missing or ambiguous workbook checkbox")
        anchor = choices.pop(forced).pop()
        matched[forced] = anchor
        for options in choices.values():
            options.discard(anchor)
    # A model can omit a competing label. Any unused eligible row under a matched anchor
    # would let that control move to a different label even when the supplied rows force a match.
    remaining = sorted(r for r, cell in rows.items() if cell)
    for anchor in matched.values():
        top, bottom, left = controls[anchor]
        for r in remaining[bisect_left(remaining, top):bisect_left(remaining, bottom)]:
            if (cell := rows[r]) and coordinate_to_tuple(cell)[1] < left:
                raise ValueError("ambiguous workbook checkbox label")
    return matched


def _review_targets(sheet, offered, known):
    """Only physical hints. Neither a drawing anchor nor a hidden cell is a new answer destination."""
    controls = [c["anchor"] for c in sheet["controls"] if c["kind"] == "checkbox" and c["linked"] is False
                and c["anchor"] not in known]
    if controls:
        try:
            labels = {anchor: address for address, anchor in _checkboxes(sheet).items()}
        except ValueError:
            labels = {}  # keep every unlinked control in review without assigning a label
        for anchor in controls:
            yield "checkbox", anchor, labels.get(anchor)

    styles = {g["style"] for g in sheet["editable"] if g["fill"] and not g["locked"]
              and not offered.isdisjoint(g["cells"].split())}
    fixed = defaultdict(list)
    for group in sheet["fixed"] + sheet["hidden"]:
        if group["locked"] and group["content"] == "text":
            for address in group["cells"].split():
                row, col = coordinate_to_tuple(address)
                fixed[row].append((col, address))
    for group in sheet["hidden"]:
        if group["locked"] or group["content"] == "formula" or group["style"] not in styles or not group["fill"]:
            continue
        for address in group["cells"].split():
            row, col = coordinate_to_tuple(address)
            left = [a for c, a in fixed[row] if c < col]
            yield "hidden", address, left[0] if len(left) == 1 else None


def form_reviews(layout: dict, fields: list, questions: list, file: dict, lines: list) -> list:
    """Find omitted controls and hidden possibilities, quoting only an unambiguous full fixed label."""
    from pipeline.check import anchored, workbook_boxes
    from pipeline.intake import MASK, whole_cells

    visible = workbook_boxes(lines)
    origins = whole_cells(file, lines)
    reviews = []
    for index, sheet in enumerate(layout["sheets"], 1):
        if sheet["state"] != "visible" or not sheet["protected"] or sheet["index"] != index:
            continue
        offered = {f["cell"].partition("!")[2] for f in fields if f["cell"].startswith(f"{index}!")}
        known = {q["anchor"] for q in questions if q["sheet"] == index}
        locations = defaultdict(list)
        for p in sheet["pages"]:
            for i, address in enumerate(origins[p - 1], 1):
                if address:
                    locations[address].append((p, i))
        for kind, anchor, address in _review_targets(sheet, offered, known):
            entry = {"sheet": index, "kind": kind, "anchor": anchor, "refs": []}
            reviews.append(entry)
            if not address or len(locations[address]) != 1:
                continue
            [(p, i)] = locations[address]
            text = visible[p - 1][i - 1][4].strip()
            prefix, _, label = text.partition(": ")
            ref = {"d": file["id"], "p": p, "line": i, "endLine": i, "q": text}
            if (prefix == address and label.strip() and MASK not in text
                    and anchored(ref, lines, keep_mask=False) == (p, text)):
                entry.update(label=label.strip(), refs=[ref])
    return reviews


def split_fields(layout: dict, fields: list[dict], doc: str, pages: list, origins: list) -> tuple[list, list]:
    """Check floating labels against the masked lines the model saw. Preserve the original field positions."""
    addressed = [f for f in fields if "cell" in f]
    check_fields(layout, addressed)
    if len(addressed) == len(fields):
        return addressed, []

    labels = defaultdict(dict)
    for i, field in enumerate(fields, 1):
        if "cell" in field:
            continue
        if (field["kind"] != "text" or field["answer"] is not None or field["unit"] != ""
                or len(field["refs"]) != 1):
            raise ValueError(f"workbook field {i} needs an editable cell")
        [ref] = field["refs"]
        page, line = ref["p"], ref["line"]
        if (ref["d"] != doc or line != ref["endLine"] or not 1 <= page <= len(pages)
                or not 1 <= line <= len(pages[page - 1])):
            raise ValueError(f"workbook field {i} needs a single label line")
        [(index, sheet)] = [(n, s) for n, s in enumerate(layout["sheets"], 1) if page in s["pages"]]
        # A continuation can itself start with "A18: ". Only intake knows the original cell boundaries.
        address = origins[page - 1][line - 1]
        printed = pages[page - 1][line - 1][4].strip()
        prefix, _, text = printed.partition(": ")
        if (sheet["index"] != index or sheet["state"] != "visible" or not address or prefix != address
                or not text.strip() or field["label"].strip() != text.strip()
                or ref["q"].strip() not in (printed, text.strip())):
            raise ValueError(f"workbook field {i} needs the complete printed checkbox label")
        labels[index][i] = address

    questions = []
    for index, group in labels.items():
        for i, anchor in _checkboxes(layout["sheets"][index - 1], group).items():
            questions.append({**fields[i - 1], "position": i, "sheet": index, "anchor": anchor})
    return addressed, sorted(questions, key=lambda q: q["position"])
