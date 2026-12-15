"""With --mask-amounts the model reads [belopp maskerat] where an amount in kronor is printed, and quotes it so. The
check step reads each marker as the amount printed in its place, keeps the quote as printed, and drops a quote that
differs in any other way. Driven through build() on an invented page."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline.check import build, resolve_quote  # noqa: E402

PAGE = ["Laddboxar levereras av entreprenören.",
        "Materialkostnad: 48 500 kr inkl moms",
        "Bidrag upp till 12 000 kr betalas ut efter",
        "slutbesiktning. Arbetet ska vara klart 2027.",
        "Ersättning för resor: 250 kr per dag."]
LINES = {"D1": [[[10, 10 + 3 * i, 70, 2, t] for i, t in enumerate(PAGE)]]}
INTAKE = {"files": [{"id": "D1", "name": "Kalkyl.docx", "sha256": "a", "kind": "docx",
                     "pages": [{"p": 1, "text": "\n".join(PAGE)}]}]}


def check(q):
    draft = {"flags": [{"id": "F1", "kind": "notering", "title": "", "desc": "", "posts": [],
                        "refs": [{"d": "D1", "p": 1, "q": q}]}]}
    bundle, report, _ = build(draft, INTAKE, LINES, "brf-test", "2026-01-01T00:00:00+00:00", {}, {})
    return bundle["flags"][0]["refs"], report


@pytest.mark.parametrize("quote, printed, on", [
    ("Materialkostnad: [belopp maskerat] kr inkl moms", "Materialkostnad: 48 500 kr inkl moms", [1]),
    ("Bidrag upp till [belopp maskerat] kr betalas ut efter slutbesiktning",
     "Bidrag upp till 12 000 kr betalas ut efter slutbesiktning", [2, 3]),
    ("[belopp maskerat] kr inkl moms Bidrag upp till [belopp maskerat] kr",
     "48 500 kr inkl moms Bidrag upp till 12 000 kr", [1, 2]),
])
def test_a_quote_of_masked_text_is_kept_as_printed_and_boxes_its_lines(quote, printed, on):
    refs, report = check(quote)
    assert report["dropped"] == []
    assert refs == [{"d": "D1", "p": 1, "q": printed}]
    assert [r[1] for r in resolve_quote(LINES["D1"], 1, refs[0]["q"]) or []] == [10 + 3 * i for i in on]


@pytest.mark.parametrize("quote", [
    "Materialkostnad: [belopp maskerat] kr exkl moms",              # another word
    "Bidrag upp till [belopp maskerat] betalas",                    # the printed kr left out
    "Ersättning för resor: [belopp maskerat] kr per dag.",          # an amount the mask leaves as printed
    "Arbetet ska vara klart [belopp maskerat].",                    # no amount printed there
])
def test_a_quote_of_masked_text_that_differs_otherwise_is_dropped(quote):
    refs, report = check(quote)
    assert refs == []
    assert [d["why"] for d in report["dropped"]] == ["quote not found"]
