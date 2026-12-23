"""The model reads [belopp maskerat] where the tender prints an amount in kronor, and quotes it so. The check step reads
each marker as the amount printed in its place, keeps the quote as printed, and drops a quote that differs in any other
way. Driven through build() on an invented page."""
import pytest
from reader import built

PAGE = ["Laddboxar levereras av entreprenören.",
        "Materialkostnad: 48 500 kr inkl moms",
        "Bidrag upp till 12 000 kr betalas ut efter",
        "slutbesiktning. Arbetet ska vara klart 2027.",
        "Ersättning för resor: 250 kr per dag."]
LINES = {"D1": [[[10, 10 + 3 * i, 70, 2, t] for i, t in enumerate(PAGE)]]}
INTAKE = {"files": [{"id": "D1", "name": "Kalkyl.docx", "sha256": "a", "kind": "docx",
                     "pages": [{"p": 1, "text": "\n".join(PAGE)}]}]}


def check(q, first, last):
    ref = {"d": "D1", "p": 1, "line": first, "endLine": last, "q": q}
    bundle, report, _ = built({"flags": [{"id": "F1", "kind": "notering", "title": "", "desc": "", "posts": [],
                                          "refs": [ref]}]}, INTAKE, LINES)
    return [r["q"] for r in bundle["flags"][0]["refs"]], [d["why"] for d in report["dropped"]]


@pytest.mark.parametrize("quote, first, last, printed", [
    ("Materialkostnad: [belopp maskerat] kr inkl moms", 2, 2, "Materialkostnad: 48 500 kr inkl moms"),
    ("Bidrag upp till [belopp maskerat] kr betalas ut efter slutbesiktning", 3, 4,
     "Bidrag upp till 12 000 kr betalas ut efter\nslutbesiktning"),
    ("[belopp maskerat] kr inkl moms Bidrag upp till [belopp maskerat] kr", 2, 3,
     "48 500 kr inkl moms\nBidrag upp till 12 000 kr"),
    ("Ersättning för resor: [belopp maskerat] kr per dag.", 5, 5, "Ersättning för resor: 250 kr per dag."),
])
def test_a_quote_of_masked_text_is_kept_as_printed(quote, first, last, printed):
    assert check(quote, first, last) == ([printed], [])


@pytest.mark.parametrize("quote, line", [
    pytest.param("Materialkostnad: [belopp maskerat] kr exkl moms", 2, id="another word"),
    pytest.param("Bidrag upp till [belopp maskerat] betalas", 3, id="the printed kr left out"),
    pytest.param("Arbetet ska vara klart [belopp maskerat].", 4, id="no amount printed there"),
])
def test_a_quote_of_masked_text_that_differs_otherwise_is_dropped(quote, line):
    assert check(quote, line, line) == ([], ["quote not found"])
