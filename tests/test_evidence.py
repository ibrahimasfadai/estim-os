"""A quote that is not printed on the cited lines never becomes a source. No gateway needed."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline.evidence import resolve


def page(*texts):
    return [[5, 5 + i * 4, 80, 2, t] for i, t in enumerate(texts)]


PAGES = [page("L1", "Ändring – 12 st “L1”", "L1", "Skyddet ska vara", "kvar i 14 dagar.", "L1 och L1"),
         page("13 st", "Reserv", "L1")]
LINES = {"D1": PAGES, "D2": [PAGES[0]]}
ALLOWED = frozenset({("D1", 1)})
REF = {"d": "D1", "p": 1, "line": 3, "endLine": 3, "q": "L1"}


@pytest.mark.parametrize("change", [{"q": "L2"}, {"line": 4, "endLine": 4}])
def test_bad_unavailable_inexact_ambiguous_or_overwide_reference_is_reported_in_place(change):
    ref = REF | change
    result, dropped = resolve({"krav": [{"refs": [ref]}]}, LINES, ALLOWED, "list-7")
    assert result == {"krav": [{"refs": []}]}
    assert len(dropped) == 1 and dropped[0]["ref"] == ref and dropped[0]["item"] == "list-7"
