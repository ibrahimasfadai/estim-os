"""The mark of a count the calculation rests on: stated by the line that prints it, counted when code's count of the
drawing labels it quotes gets its number. Driven through build() on an invented tender: D1 is a description, D2 page 1
a drawing with the labels LB three times and SK once, and D2 page 2 a duplicate of page 1."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline.check import build, count_table

DRAWING = ["Plan 1", "LB", "LB", "LB", "SK"]
TEXT = ["Laddboxar 3 st", "Uttag i garage"]
LINES = {"D1": [[[10, 10 + 3 * i, 70, 2, t] for i, t in enumerate(TEXT)]],
         "D2": [[[10, 10 + 3 * i, 20, 2, t] for i, t in enumerate(DRAWING)]] * 2}
INTAKE = {"files": [
    {"id": "D1", "name": "Beskrivning.pdf", "sha256": "a", "kind": "pdf", "pages": [{"p": 1, "text": "\n".join(TEXT)}]},
    {"id": "D2", "name": "Plan.pdf", "sha256": "b", "kind": "pdf",
     "pages": [{"p": 1, "text": "\n".join(DRAWING), "drawing": True,
                "labels": {"LB": [[10, 13], [10, 16], [10, 19]], "SK": [[10, 22]]}},
               {"p": 2, "text": "\n".join(DRAWING), "duplicate_of": "D2 p1"}]}]}


def ref(d, p, q):
    return {"d": d, "p": p, "q": q}


TALLIES = [
    {"what": "Laddboxar enligt planen", "n": 3, "refs": [ref("D2", 1, "LB")]},
    {"what": "Skyltar", "n": 2, "refs": [ref("D2", 1, "SK")]},
    {"what": "Armaturer", "n": 4, "refs": [ref("D2", 1, "Plan 1")]},
    {"what": "Uttag", "n": 5, "refs": [ref("D1", 1, "Uttag i garage")]},
    {"what": "Laddboxar på kopian", "n": 3, "refs": [ref("D2", 2, "LB")]},
    {"what": "Laddboxar i texten", "n": 3, "src": ref("D1", 1, "Laddboxar 3 st"), "refs": [ref("D2", 1, "SK")]},
]


@pytest.fixture(scope="module")
def built():
    draft = {"posts": [{"nr": "1.1", "sec": "1", "name": "Laddbox", "q": 3, "unit": "st", "t": 1, "lvl": "R",
                        "refs": []}], "tallies": TALLIES}
    return build(draft, INTAKE, LINES, "brf-test", "2026-01-01T00:00:00+00:00")


@pytest.mark.parametrize(("what", "lvl", "drawn"), [
    pytest.param("Laddboxar enligt planen", "R", None, id="code counts the label and gets its number"),
    pytest.param("Skyltar", "A", 1, id="code counts the label and gets another number"),
    pytest.param("Armaturer", "A", None, id="a drawing quote that names no label has no code count"),
    pytest.param("Uttag", "A", None, id="a quote of a page that is no drawing has no code count"),
    pytest.param("Laddboxar på kopian", "R", None, id="a duplicate page counts as its original"),
    pytest.param("Laddboxar i texten", "B", 1, id="a count its line prints stays stated"),
])
def test_a_count_is_counted_only_when_code_counts_its_labels_and_gets_its_number(built, what, lvl, drawn):
    bundle, _ = built
    row = next(r for r in bundle["tables"][0]["rows"] if r["cells"]["what"] == what)
    assert (row["lvl"], row["cells"].get("drawn")) == (lvl, drawn)


def test_the_table_shows_codes_number_and_the_report_counts_each_mark(built):
    bundle, report = built
    assert [c["k"] for c in bundle["tables"][0]["cols"]] == ["what", "n", "drawn", "how"]
    assert report["counts"] == {"stated": 1, "counted": 2, "worked_out": 3, "unknown": 0}


def test_a_table_where_code_agrees_or_has_no_count_has_no_column_for_it():
    table, _ = count_table([{"what": "Laddboxar", "n": 3, "refs": [ref("D2", 1, "LB")]}], set(),
                           {("D2", 1): {"LB": [[0, 0]] * 3}}, {})
    assert table is not None
    assert [c["k"] for c in table["cols"]] == ["what", "n", "how"]


def test_a_superscript_in_the_line_is_no_digit_and_fails_nothing():
    """A line that prints an area or a volume holds ² or ³, which Python calls a digit but int() refuses. The count is
    marked by the digits the line prints, and the run goes on."""
    table, marks = count_table([{"what": "Rum", "n": 25, "src": {"d": "D1", "p": 1, "q": "Yta 25 m²"}},
                                {"what": "Schakt", "n": 2, "src": {"d": "D1", "p": 1, "q": "12 st, 3 m³"}}], set(),
                               {}, {})
    assert table is not None
    assert [r["lvl"] for r in table["rows"]] == ["B", "A"]
    assert marks == {"stated": 1, "counted": 0, "worked_out": 1, "unknown": 0}
