"""resolve_quote finds a quote on a page's printed lines, whatever its case, spaces, quote marks and dashes and also
where it runs over two lines, and boxes the part of each line it takes.

A PDF's page text, which the model reads, writes the hyphen of a word broken over two lines as U+FFFE and joins the
word; the printed lines split it and leave the hyphen out. A quote that copies the U+FFFE is kept with the word joined
and boxed on both lines."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline.check import build, resolve_quote

PAGE = [[10, 10, 80, 2, "Arbetet omfattar komplett installation av"],
        [10, 13, 60, 2, "14 st Hager Witty Pro laddboxar (11 kW,"],
        [10, 16, 70, 2, "3-fas) på befintliga stol-"],
        [10, 19, 40, 2, "par. Kablage “återanvänds” där"],
        [10, 22, 50, 2, "det är möjligt – SS 436 40 00"],
        [10, 25, 30, 2, "Elinstallations­reglerna"],
        [10, 28, 20, 2, "   "],
        [10, 31, 45, 2, "L4T/V  L11T L20V"]]
LINES = [PAGE, [[5, 5, 90, 3, "Sida två: ÅÄÖ åäö 1 234,50 kr"]]]


@pytest.mark.parametrize(("page", "quote", "boxes"), [
    (1, "komplett installation", [[39.838, 10, 48.432, 2]]),
    (1, "KOMPLETT  installation", [[39.838, 10, 48.432, 2]]),
    (1, "stolpar", [[61.13, 16, 18.87, 2], [10, 19, 6.72, 2]]),
    (1, "stol-par", [[61.13, 16, 18.87, 2], [10, 19, 6.72, 2]]),
    (1, '"återanvänds"', [[25.68, 19, 21.44, 2]]),
    (1, "möjligt - SS 436 40 00", [[18.636, 22, 41.364, 2]]),
    (1, "möjligt — SS", [[18.636, 22, 28.182, 2]]),
    (1, "Elinstallationsreglerna", [[10, 25, 30, 2]]),
    (1, "av 14 st Hager", [[83.081, 10, 6.919, 2], [10, 13, 19.125, 2]]),
    (1, "L11T", [[23.154, 31, 22.154, 2]]),
    (1, "L11T L20V", [[23.154, 31, 31.846, 2]]),
    (2, "åäö 1 234,50", [[43.348, 5, 48.522, 3]]),
    (2, "Sida", [[5, 5, 20.348, 3]]),
])
def test_a_quote_is_boxed_where_its_page_prints_it(page, quote, boxes):
    got = resolve_quote(LINES, page, quote)
    assert [pytest.approx(box, abs=1e-3) for box in boxes] == got


@pytest.mark.parametrize(("page", "quote"), [(1, "finns inte"), (1, ""), (1, "   "), (0, "Arbetet"), (3, "Arbetet")])
def test_a_quote_the_page_does_not_print_has_no_box(page, quote):
    assert resolve_quote(LINES, page, quote) is None


BROKEN = [[10, 34, 60, 2, "Kabelstegen monteras under bjälk"], [10, 37, 55, 2, "laget i hela korridoren."]]


def check(q):
    intake = {"files": [{"id": "D1", "name": "Beskrivning.pdf", "sha256": "a", "kind": "pdf",
                         "pages": [{"p": 1, "text": "\ufffe".join(line[4] for line in BROKEN)}]}]}
    draft = {"krav": [{"id": "K1", "kind": "arbete", "text": "", "refs": [{"d": "D1", "p": 1, "q": q}]}]}
    bundle, report, _ = build(draft, intake, {"D1": [BROKEN]}, "test", "2026-01-01T00:00:00+00:00", {}, {})
    return bundle["krav"][0]["refs"], report


@pytest.mark.parametrize("quote, kept", [
    ("monteras under bjälk\ufffe laget i hela", "monteras under bjälklaget i hela"),
    ("bjälk\ufffelaget", "bjälklaget"),
])
def test_a_quote_across_a_line_break_hyphen_is_kept_joined_and_boxed_on_both_lines(quote, kept):
    refs, report = check(quote)
    assert report["dropped"] == []
    assert refs == [{"d": "D1", "p": 1, "q": kept}]
    assert [r[1] for r in resolve_quote([BROKEN], 1, kept) or []] == [34, 37]


def test_a_quote_across_a_line_break_hyphen_that_differs_in_a_letter_is_dropped():
    refs, report = check("monteras under bjälk\ufffe saget i hela")
    assert refs == []
    assert [d["why"] for d in report["dropped"]] == ["quote not found"]
