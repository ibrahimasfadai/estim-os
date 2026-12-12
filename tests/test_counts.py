"""The mark of a count the calculation rests on, by the line that prints it."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline.check import count_table  # noqa: E402


def test_a_superscript_in_the_line_is_no_digit_and_fails_nothing():
    """A line that prints an area or a volume holds ² or ³, which Python calls a digit but int() refuses. The count is
    marked by the digits the line prints, and the run goes on."""
    table, marks = count_table([{"what": "Rum", "n": 25, "src": {"d": "D1", "p": 1, "q": "Yta 25 m²"}},
                                {"what": "Schakt", "n": 2, "src": {"d": "D1", "p": 1, "q": "12 st, 3 m³"}}], set())
    assert table is not None
    assert [r["lvl"] for r in table["rows"]] == ["B", "A"]
    assert marks == {"stated": 1, "worked_out": 1, "unknown": 0}
