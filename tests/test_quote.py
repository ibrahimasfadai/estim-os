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


def js(cs):
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([str(APP / "node_modules/.bin/tsc"), "--outDir", tmp, "--target", "es2022", "--module",
                        "commonjs", "--skipLibCheck", str(APP / "src/lib/refs.ts")], check=True)
        refs = next(Path(tmp).rglob("refs.js"))
        script = (f"const {{resolveQuote}} = require({json.dumps(str(refs))});"
                  "const c = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
                  "console.log(JSON.stringify(c.cases.map(([p, q]) => resolveQuote(c.lines, p, q))));")
        out = subprocess.run(["node", "-e", script], input=json.dumps({"lines": LINES, "cases": cs}),
                             capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def test_port_matches_refs_ts():
    cs = cases()
    expected = js(cs)
    got = [resolve_quote(LINES, p, q) for p, q in cs]
    for (p, q), want, mine in zip(cs, expected, got, strict=True):
        assert (want is None) == (mine is None), (p, q, want, mine)
        if mine is not None:
            assert len(want) == len(mine), (p, q, want, mine)
            for a, b in zip(want, mine, strict=True):
                assert all(abs(x - y) < 1e-9 for x, y in zip(a, b, strict=True)), (p, q, want, mine)
    assert sum(r is not None for r in expected) > 300      # most cases resolve, so the comparison has teeth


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
