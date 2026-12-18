"""Intake marks a page as a copy of an earlier page only when it is the same page. On a drawing the text is often only
the legend, so two sheets of one set share all their text. Driven through intake() on invented A1 sheets: a legend in
Helvetica and a plan drawn as lines."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline.intake import intake, workers  # noqa: E402

LEGEND = ["FORKLARING", "Brandslackare, handbrandslackare 6 kg pulver", "Utrymningsplan, monteras vid entre",
          "Brandlarmsknapp, monteras 1,5 m over golv", "Efterlysande skylt, nodutgang", "Brandcellsgrans EI 30",
          "Dorrar med dorrstangare", "Dorrar med dorrhallarmagnet"]
Plan = list[tuple[int, int, int, int]]
PLAN_1: Plan = [(300, 500, 900, 700), (300, 500, 300, 350), (600, 500, 300, 350), (900, 850, 300, 350)]
PLAN_3: Plan = [(500, 300, 700, 1000), (700, 1300, 300, 200)]


def a1_pdf(sheets: list[Plan]) -> bytes:
    n = len(sheets)
    objs = ["<< /Type /Catalog /Pages 2 0 R >>",
            "<< /Type /Pages /Kids [" + " ".join(f"{4 + 2 * i} 0 R" for i in range(n)) + f"] /Count {n} >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for i, plan in enumerate(sheets):
        content = ("BT /F1 14 Tf 1900 1600 Td 18 TL " + " ".join(f"({t}) '" for t in LEGEND) + " ET 8 w "
                   + " ".join(f"{x} {y} {w} {h} re S" for x, y, w, h in plan))
        objs += [f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 2384 1684] /Resources << /Font << /F1 3 0 R >> >> "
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


def copies(tmp_path: Path, files: dict[str, list[Plan]]) -> dict[str, str | None]:
    tender = tmp_path / "tender"
    tender.mkdir()
    for name, sheets in files.items():
        (tender / name).write_bytes(a1_pdf(sheets))
    data = intake(tender, tmp_path / "run", False, workers())
    return {f"{f['id']} p{pg['p']}": pg.get("duplicate_of") for f in data["files"] for pg in f["pages"]}


def test_two_plans_with_the_same_legend_are_two_pages(tmp_path):
    assert copies(tmp_path, {"Brandskydd.pdf": [PLAN_1, PLAN_3]}) == {"D1 p1": None, "D1 p2": None}


def test_a_single_sheet_that_is_a_bundled_sheet_is_a_copy_of_that_sheet(tmp_path):
    found = copies(tmp_path, {"A Ritningar.pdf": [PLAN_1, PLAN_3], "B Plan 3.pdf": [PLAN_3]})
    assert found == {"D1 p1": None, "D1 p2": None, "D2 p1": "D1 p2"}


def test_a_file_after_a_byte_for_byte_copy_of_another_is_still_read(tmp_path):
    """The copy itself has no pages of its own; the file after it is read as any other."""
    found = copies(tmp_path, {"A Ritningar.pdf": [PLAN_1, PLAN_3], "B Ritningar kopia.pdf": [PLAN_1, PLAN_3],
                              "C Plan 3.pdf": [PLAN_3]})
    assert found == {"D1 p1": None, "D1 p2": None, "D2 p1": "D1 p2"}
