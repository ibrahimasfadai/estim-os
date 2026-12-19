"""Drawing hints show places to read. They do not claim a type, charge, length or count."""
import sys
from copy import deepcopy
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pipeline import fast_extract as fast

PAGE = [[25, 30, 2, .5, "ZZ 250"], [25, 30.7, 4, .5, "Z=1200 mm"],
        [25, 61, 4, .5, "LODRÄT ZZ 250"], [25, 61.7, 6, .5, "Z=1200 till 2400 mm"],
        [60, 54, 2, .5, "XX 50"], [60, 54.7, 4, .5, "Z=800 mm"],
        [92, 3, 5, .5, "ZZ = Lång förklaring"], [92, 7, 5, .5, "YY=Annan förklaring"]]


def hint(page, kind="pdf", **kwargs):
    meta = {"p": 1, "w": 1600, "h": 800, "drawing": True, **kwargs}
    data = {"files": [{"id": "A", "kind": kind, "pages": [meta]}]}
    return fast.drawing_hint((("A", 1),), data, {"A": [page]})


def test_same_sheet_pairs_preserve_positions_and_whole_rows_without_interpreting_symbols():
    result = hint(PAGE)
    assert "A s1" in result
    assert "[7] → [1–2] (25.0,30.0), [3–4] (25.0,61.0)" in result
    assert "? → [5–6] (60.0,54.0)" in result and "[8] → ?" in result
    assert "ZZ" not in result and "1200" not in result and "Lång" not in result
    assert len(result.encode()) <= 2048


def test_a_stray_number_distant_equation_and_legend_text_leave_the_later_pair():
    page = [[25, 10, 2, .5, "250"], [25, 10.7, 4, .5, "Z=900 mm"],
            [25, 15, 2, .5, "ZZ 200"], [25, 17, 4, .5, "Z=800 mm"],
            [91, 20, 2, .5, "ZZ 100"], [91, 20.7, 4, .5, "Z=600 mm"], *PAGE[:2], *PAGE[-2:]]
    result = hint(page)
    assert "[9] → [7–8]" in result
    assert all(pair not in result for pair in ("[1–2]", "[3–4]", "[5–6]"))


@pytest.mark.parametrize("kwargs", [
    {"drawing": False}, {"ocr": True}, {"kind": "image"}, {"original": ("B", 2)}, {"duplicate_of": "C p1"},
])
def test_plot_hints_only_on_original_native_drawing_pages(kwargs):
    assert not hint(PAGE, **kwargs)


@pytest.mark.parametrize("case", ["offset", "prefix", "unit", "conflict", "nearby", "same_position", "other_column"])
def test_ignore_unlinked_or_ambiguous_pairs(case):
    page = deepcopy(PAGE[:2] + PAGE[-2:])
    if case == "offset":
        page[1][0] += 3
    elif case == "prefix":
        page[0][4] = "ZZZ 250"
    elif case == "unit":
        page[0][4] = "ZZ 250 st"
    elif case == "conflict":
        page.append([92, 9, 3, .5, "ZZ = Annat"])
    elif case == "nearby":
        page[0][0] = page[1][0] = 92
    elif case == "same_position":
        page.append(page[0])
    else:
        page[-1][0] -= 50
    assert not hint(page)


@pytest.mark.parametrize("quality", [True, False])
def test_drawing_hints_change_only_the_quality_instructions(tmp_path, quality):
    from pipeline import integrated

    lines = {"A": [PAGE]}
    meta = {"p": 1, "w": 1600, "h": 800, "drawing": True}
    data = {"files": [{"id": "A", "name": "Plan.pdf", "kind": "pdf", "pages": [meta]}]}
    settings = {"fast": True, "quality": quality, "extract_thinking": "low"}
    reader = integrated.Reader(tmp_path, integrated.numbered_intake(data, lines, False), "test", "low",
                               stored=True, integrated=settings)
    reply = {"docs": [{"id": "A", "name": "Plan", "short": "A", "group": "EL", "type": "Ritning", "relevant": True}],
             "sidor": [{"d": "A", "p": 1, "summary": "Plan", "bild": True, "form": False}],
             "krav": [], "tallies": []}

    class Local(integrated.Operations):
        def operation(self, index, step, model, request, takes, check, *args, **kwargs):
            parts = request["contents"][0]["parts"]
            assert len(parts) == 2 and (hint(PAGE) in parts[-1]["text"]) == quality
            return check(reply)

    ops = Local(reader, lines)
    answer = integrated.extract(ops, 1, (("A", 1),), settings)[0][1]
    assert not answer["krav"] and not answer["tallies"] and not ops.dropped["list-1"]


def test_over_budget_does_not_send_a_partial_index():
    page = [[92, 3, 5, .5, "ZZ = Lång förklaring"], [92, 7, 5, .5, "YY=Annan förklaring"]]
    for x in range(5, 65, 5):
        for y in range(10, 90, 5):
            page.extend([[x, y, 2, .5, "ZZ 250"], [x, y + .7, 4, .5, "Z=1200 mm"]])
    assert not hint(page)
