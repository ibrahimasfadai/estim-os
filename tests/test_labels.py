"""Code's label index (intake.labels, b/labels.json) holds the labels printed on each plan: not the labels a legend
prints beside their explanation, a label printed over other text too, and on every sheet of A3 or larger but on no page
of text. The request carries a legend's labels too, and a label printed over other text as the index has it. Driven
through intake() on invented PDFs: an A1 sheet with a legend beside its plan, an A1 sheet with text printed over text,
an A3 plan and an A4 page of text."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from reader import parts_of  # noqa: E402

from pipeline.intake import intake, labels  # noqa: E402
from pipeline.read import tender_lines  # noqa: E402

A1, A3, A4 = (2384, 1684), (1190.55, 841.89), (595.28, 841.89)
LEGEND = [(2000, 1500, 14, "RV1"), (2030, 1500, 14, "Narvarogivare, takmonterad"),
          (2000, 1470, 14, "RV2"), (2030, 1470, 14, "Narvarogivare med galler")]
PLAN = [(400, 800, 8, "RV1"), (700, 900, 8, "RV1"), (1000, 700, 8, "RV2"),
        (1900, 1500, 8, "RV1"), (1914, 1500, 8, "tak"),                      # beside the legend, with a short note
        (300, 300, 8, "T7"), (311, 303, 5, "3/4"), (318, 300, 8, "-X2-Y5-Z9"),     # two flat tags one above the other
        (300, 400, 8, "T7"), (311, 403, 5, "3/4"), (318, 400, 8, "-X2-Y5-Z9"),
        (600, 300, 8, "VS14", "up"), (606, 305, 8, "niva +12,500 ok"),            # written up the page beside a note
        (600, 400, 8, "VS14", "up"), (606, 405, 8, "niva +12,500 ok"),
        (1300, 1000, 8, "RV2"), (1318, 1000, 8, "placeras vid dorren"),           # one label with a long note
        (1000, 1300, 8, "RV5"), (1050, 1300, 8, "kabelstege under taket"),        # a column of two labels, each with
        (1000, 1250, 8, "RV5"), (1050, 1250, 8, "kabelstege under taket")]        # a long text far along its line
WALLS = [(250, 250, 1500, 900), (250, 650, 700, 500), (950, 250, 800, 400)]
TEXT = ["Bilaga 4 avser ljusstyrningen", "Kablar dras i kanal KK7 och schakt S12", "Armatur Q5A placeras i vagg"]
OVER = [(500, 500, 14, "KONTORSRUM"), (540, 498, 6, "RV4"),                    # a label printed over a room name
        (800, 500, 8, "Matas fran C3 via K12"), (800, 495, 8, "se not 4B nedan"),    # a two-line note, set tight
        (1100, 505, 8, "Q1"), ("white", 1098, 497, 16, 18), (1100, 500, 8, "Q2"),    # a label covered by another
        (1300, 500, 8, "REI"), (1313.336, 500, 8, "60-M"), (1318, 504, 8, "+")]    # a tag in two parts, touched


def draw(item) -> str:
    """A text at (x, y, size) in Helvetica, written up the page when it has a fifth item, or ("white", x, y, w, h): a
    white box over what is drawn before it."""
    if item[0] == "white":
        _, x, y, w, h = item
        return f"1 1 1 rg {x} {y} {w} {h} re f 0 0 0 rg"
    x, y, size, text, *up = item
    return f"BT /F1 {size} Tf {'0 1 -1 0' if up else '1 0 0 1'} {x} {y} Tm ({text}) Tj ET"


def pdf(size, texts, walls=()) -> bytes:
    """A one-page PDF: each text drawn in order, and each wall a rectangle drawn as lines."""
    w, h = size
    content = " ".join([draw(item) for item in texts] + [f"{x} {y} {a} {b} re S" for x, y, a, b in walls])
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {w} {h}] /Resources << /Font << /F1 4 0 R >> >> "
            "/Contents 5 0 R >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            f"<< /Length {len(content)} >>\nstream\n{content}\nendstream"]
    out, at = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        at.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    xref = len(out)
    out += (f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
            + b"".join(f"{a:010d} 00000 n \n".encode() for a in at))
    return out + f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()


def read(tmp_path: Path, files: dict[str, bytes]) -> dict:
    tender = tmp_path / "tender"
    tender.mkdir()
    for name, data in files.items():
        (tender / name).write_bytes(data)
    return intake(tender, tmp_path / "run")


def index_of(tmp_path: Path, data: dict) -> dict:
    return labels(data, tender_lines(tmp_path / "run", data))


def sheet(tmp_path) -> tuple[dict, dict]:
    data = read(tmp_path, {"Plan.pdf": pdf(A1, LEGEND + PLAN, WALLS)})
    return data, index_of(tmp_path, data)["D1"]["1"]


def test_a_legends_labels_are_not_counted(tmp_path):
    _, index = sheet(tmp_path)
    assert (len(index["RV1"]), len(index["RV2"])) == (3, 2)
    assert all(x < 80 for x, _ in index["RV1"] + index["RV2"])      # the legend stands at 84 % of the width


def test_a_label_on_the_plan_beside_a_legend_or_a_note_is_counted(tmp_path):
    _, index = sheet(tmp_path)
    assert {k: len(v) for k, v in index.items()} == {"RV1": 3, "RV2": 2, "T7": 2, "VS14": 2, "RV5": 2}
    assert round(100 * 1900 / A1[0], 1) in [x for x, _ in index["RV1"]]


def test_labels_in_a_column_whose_texts_stand_far_along_their_lines_are_counted(tmp_path):
    """A legend's text starts within LEGEND_GAP label heights of its label; two labels on the plan, one above the other,
    each with a long text about six label heights along its line, are no legend."""
    _, index = sheet(tmp_path)
    assert len(index["RV5"]) == 2


def test_a_plan_on_an_a3_sheet_has_an_index(tmp_path):
    data = read(tmp_path, {"Plan.pdf": pdf(A3, [(200, 400, 8, "Q5A"), (500, 400, 8, "Q5A"), (300, 600, 8, "P33")],
                                           WALLS[:1])})
    assert {d: {p: {k: len(v) for k, v in found.items()} for p, found in pages.items()}
            for d, pages in index_of(tmp_path, data).items()} == {"D1": {"1": {"Q5A": 2, "P33": 1}}}


def test_a_page_of_text_on_a_small_sheet_has_none(tmp_path):
    data = read(tmp_path, {"Beskrivning.pdf": pdf(A4, [(72, 770 - 14 * i, 11, t) for i, t in enumerate(TEXT)])})
    assert index_of(tmp_path, data) == {}


def test_the_request_is_made_as_before(tmp_path):
    """The request reads what intake stored: every label of a sheet larger than A3, its legend's too, and no A3 page as
    a drawing."""
    data = read(tmp_path, {"A.pdf": pdf(A1, LEGEND + PLAN, WALLS), "B.pdf": pdf(A3, [(200, 400, 8, "Q5A")], WALLS)})
    text = parts_of(data, tmp_path / "run")[0][0]["text"]
    assert "--- D1 sida 1 (ritning) ---" in text and "RV1: 4 st @ " in text and "RV2: 3 st @ " in text
    assert "--- D2 sida 1 ---" in text and "etikettlista D2" not in text


def overprint(tmp_path) -> dict:
    return index_of(tmp_path, read(tmp_path, {"Plan.pdf": pdf(A1, OVER, WALLS)}))["D1"]["1"]


def test_a_label_printed_over_other_text_is_counted_where_it_stands(tmp_path):
    index = overprint(tmp_path)
    assert len(index["RV4"]) == 1
    assert abs(index["RV4"][0][0] - 100 * 540 / A1[0]) < 0.2


def test_a_label_printed_over_other_text_is_in_the_request_once_where_it_stands(tmp_path):
    data = read(tmp_path, {"Plan.pdf": pdf(A1, OVER, WALLS)})
    (x, y), = index_of(tmp_path, data)["D1"]["1"]["RV4"]
    text = parts_of(data, tmp_path / "run")[0][0]["text"]
    assert [row for row in text.splitlines() if row.startswith("RV4:")] == [f"RV4: 1 st @ {x},{y}"]
    assert abs(x - 100 * 540 / A1[0]) < 0.2


def test_the_lines_of_a_two_line_note_are_no_labels(tmp_path):
    assert not {"C3", "K12", "4B"} & set(overprint(tmp_path))


def test_a_label_another_covers_is_not_counted(tmp_path):
    index = overprint(tmp_path)
    assert "Q1" not in index and len(index["Q2"]) == 1


def test_a_piece_of_a_longer_tag_is_not_counted(tmp_path):
    assert "60-M" not in overprint(tmp_path)
