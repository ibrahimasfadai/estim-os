"""resolve_quote is a port of resolveQuote in app/src/lib/refs.ts. Both run on the same cases, the TypeScript
one compiled with the app's tsc and run by node, and must return the same boxes.

A PDF's page text, which the model reads, writes the hyphen of a word broken over two lines as U+FFFE and joins the
word; the printed lines split it and leave the hyphen out. A quote that copies the U+FFFE is kept with the word joined
and boxed on both lines."""
import json
import random
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline.check import build, resolve_quote  # noqa: E402

APP = ROOT / "app"
PAGE = [[10, 10, 80, 2, "Arbetet omfattar komplett installation av"],
        [10, 13, 60, 2, "14 st Hager Witty Pro laddboxar (11 kW,"],
        [10, 16, 70, 2, "3-fas) på befintliga stol-"],
        [10, 19, 40, 2, "par. Kablage “återanvänds” där"],
        [10, 22, 50, 2, "det är möjligt – SS 436 40 00"],
        [10, 25, 30, 2, "Elinstallations­reglerna"],
        [10, 28, 20, 2, "   "],
        [10, 31, 45, 2, "L4T/V  L11T L20V"]]
LINES = [PAGE, [[5, 5, 90, 3, "Sida två: ÅÄÖ åäö 1 234,50 kr"]]]
FIXED = [(1, "komplett installation"), (1, "KOMPLETT  installation"), (1, "stolpar"), (1, "stol-par"),
         (1, '"återanvänds"'), (1, "möjligt - SS 436 40 00"), (1, "möjligt — SS"), (1, "Elinstallationsreglerna"),
         (1, "av 14 st Hager"), (1, "L11T"), (1, "L11T L20V"), (1, "finns inte"), (1, ""), (1, "   "),
         (0, "Arbetet"), (3, "Arbetet"), (2, "åäö 1 234,50"), (2, "Sida")]


def cases():
    rnd = random.Random(7)
    joined = "\n".join(line[4] for line in PAGE)
    out = list(FIXED)
    for _ in range(400):
        a = rnd.randrange(len(joined))
        q = joined[a:a + rnd.randrange(1, 70)]
        if rnd.random() < 0.3:
            q = q.upper()
        if rnd.random() < 0.3:
            q = q.replace("\n", " ")
        out.append((1, q))
    return out


def numbered_cases():
    rnd = random.Random(211)
    for _ in range(100):
        first = rnd.choice([1, 2, 3, 4, 5])
        last = rnd.choice([n for n in range(first, 9) if n != 7])
        text = " ".join(line[4] for line in PAGE[first - 1:last])
        yield 1, text.upper(), first, last
        yield 1, text + "9", first, last
        yield 1, text, first, last + 1
    yield 1, "stolpar", 3, 4
    yield 1, "stol-par", 3, 4
    yield 1, "4 st", 2, 2
    yield 2, "234,50 kr", 1, 1
    yield 2, "åäö", 1, 1


def js(cs, lines=LINES):
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([str(APP / "node_modules/.bin/tsc"), "--outDir", tmp, "--target", "es2022", "--module",
                        "commonjs", "--skipLibCheck", str(APP / "src/lib/refs.ts")], check=True)
        refs = next(Path(tmp).rglob("refs.js"))
        script = (f"const {{resolveQuote}} = require({json.dumps(str(refs))});"
                  "const c = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
                  "console.log(JSON.stringify(c.cases.map(args => resolveQuote(c.lines, ...args))));")
        out = subprocess.run(["node", "-e", script], input=json.dumps({"lines": lines, "cases": cs}),
                             capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def test_port_matches_refs_ts():
    legacy = cases()
    cs = [*legacy, *numbered_cases()]
    expected = js(cs)
    got = [resolve_quote(LINES, *args) for args in cs]
    for args, want, mine in zip(cs, expected, got, strict=True):
        assert (want is None) == (mine is None), (args, want, mine)
        if mine is not None:
            assert len(want) == len(mine), (args, want, mine)
            for a, b in zip(want, mine, strict=True):
                assert all(abs(x - y) < 1e-9 for x, y in zip(a, b, strict=True)), (args, want, mine)
    assert sum(r is not None for r in expected[:len(legacy)]) > 300
    assert sum(r is not None for r in expected[len(legacy):]) == 102


def test_numbered_highlights_have_the_same_printed_boundaries_and_code_point_positions_in_the_app():
    cases = [
        ("𝟙4 st och 4 st", "4 st", True), ("𝟙4 st", "4 st", False), ("𝟙4 st", "𝟙", False),
        ("𝑤𝐿 = 30 % av allt", "30 %", True), ("⏚ 𝟙𝟜,𝟝 A", "𝟙𝟜,𝟝 A", True),
        ("L1 14 st", "L1", True), ("L1 14 st", "14 st", True), ("L1 14 st och L1", "L1", False),
        ("L1 14 st", "L114 st", False), ("L114 st", "L1 14 st", False), ("L1 140 st", "140 st", True),
        ("L1\u00a014 st", "L1", True), ("L1\t14 st", "14 st", True), ("L1 14 st", "4 st", False),
        ("1 234,50 kr", "234,50 kr", False), ("1\u202f234,50 kr", "1234,50 kr", True),
        ("1 234,50 kr", "1 234", False), ("12.50 m", "50 m", False), ("12,5 m", "12", False),
        ("14 st och 4 st", "4 st", True), ("14 st och 14 st", "14 st", False),
        ("1\u00ad4 st", "4 st", False), ("1\u00ad4 st", "14 st", True),
        ("1\u00ad4,5 st", "4,5", False), ("1\u00ad4,5 st", "14,5", True),
    ]
    for space in "\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u202f\u205f\u3000\ufeff":
        cases.extend([(f"1{space}234 st", "234 st", False), (f"1{space}234 st", "1234 st", True)])
    for first in (0x10D40, 0x116D0, 0x116DA, 0x11BF0, 0x11DE0, 0x16130, 0x16D70, 0x1CCF0, 0x1E5F1):
        symbol = chr(first + 1)
        cases.extend([(symbol + "4 st", "4 st", False), (symbol + "4 st", symbol + "4 st", True),
                      (symbol + "4 st", "14 st", False)])
    lines = [[[0, 3, 100, 4, raw]] for raw, _, _ in cases]
    queries = [(i, quote, 1, 1) for i, (_, quote, _) in enumerate(cases, 1)]
    boxes = js(queries, lines)
    for query, (_, _, matches), viewer in zip(queries, cases, boxes, strict=True):
        found = resolve_quote(lines, *query)
        assert bool(found) == matches, query
        assert viewer == found, query
    assert boxes[0][0][0] > 50  # the second 4, never the end of 𝟙4
    assert boxes[3][0][0] == pytest.approx((3 - 1.2) / len("𝑤𝐿=30%avallt") * 100)


def test_separate_printed_numbers_across_boxes_are_not_a_longer_number_in_either_checker():
    cases = [
        (["Rum 1", "4 st"], "14 st", False), (["Rum 1", "4 st"], "1 4 st", True),
        (["A1", "4 st"], "A14 st", False), (["A1", "4 st"], "A1 4 st", True),
        (["A", "B", "1", "4", "-X"], "AB14-X", True), (["Totalt 4", ",", "5 m"], "4,5 m", True),
    ]
    lines = [[[0, i, 100, 2, t] for i, t in enumerate(page)] for page, _, _ in cases]
    queries = [(i, q, 1, len(page)) for i, (page, q, _) in enumerate(cases, 1)]
    for query, (_, _, matches), viewer in zip(queries, cases, js(queries, lines), strict=True):
        found = resolve_quote(lines, *query)
        assert bool(found) == matches, query
        assert viewer == found, query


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
