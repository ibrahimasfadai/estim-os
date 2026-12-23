"""What the drawings print of a post's things, as the estimator is shown it: a number, a ring for each thing, and
whether the button takes the number. On invented posts and small invented sheets."""
import json

import pytest
from test_managed_service import (  # noqa: F401
    answer,
    authorize,
    bucket,
    environment,
    grant,
    once,
    services,
    status,
    uploaded,
)
from test_membership import firm, member
from test_rerun import pdf
from test_workers import SHARED, a4_pdf

from api import reading
from pipeline import drawings
from pipeline.intake import LABEL

pytest_plugins = ("test_membership",)


def post(nr, name, q, unit="st", **more):
    return {"nr": nr, "sec": "4", "name": name, "q": q, "unit": unit, "lvl": "A", **more}


def row(code, q, *posts, unit="st", quote="", also=""):
    return {"code": code, "q": q, "unit": unit, "posts": list(posts),
            "refs": [{"d": "D1", "p": 1, "q": text} for text in (quote, also)]}


def plan(printed):
    """A sheet with each label printed so many times, each on a line of its own."""
    labels = [label for label, n in printed.items() for _ in range(n)]
    return [(label, 7 * i % 90, 2.4 * i) for i, label in enumerate(labels)]


def counted(posts, products, sheets, scope=(), overlap=None):
    """The table's rows. A sheet is texts at (x, y) in percent of 1000 points, 10 points high, or None for a picture."""
    lines = [[[x, y, 0.5 * len(text), 1, text] for text, x, y in texts or ()] for texts in sheets]
    index = {}
    for p, pieces in enumerate(lines, 1):
        found = index[str(p)] = {}
        for x, y, _, _, text in pieces:
            for word in filter(LABEL.match, text.split()):
                found.setdefault(word, []).append([x + 0.5 * text.index(word), y])
    pages = [{"p": p, "w": 1000, "h": 1000, "drawing": True, "ocr": texts is None} for p, texts in enumerate(sheets, 1)]
    table = drawings.table({"posts": posts, "products": products}, {"files": [{"id": "D9", "pages": pages}]},
                           {"D9": index}, overlap or {}, {"D9": lines}, {"4": [{"d": "D9", "p": list(scope)}]})
    return table["rows"] if table else []


def shown(rows, posts):
    """{post: (the number the drawings show, the number the button takes)}"""
    out = {}
    for p in posts:
        if own := [r for r in rows if r["posts"] == [p["nr"]] and r["cells"]]:
            n = sum(len(ref["r"]) for r in own for ref in r["refs"])
            assert n == sum(r["cells"]["n"] for r in own)
            out[p["nr"]] = n, n if own[0]["lvl"] == "R" else p["q"]
    return out


@pytest.mark.parametrize(("posts", "products", "sheets", "right"), [
    pytest.param([post("4.1", "Belysning", 8)], [row("A1p", 7, "4.1"), row("A2p/v", 3, "4.1")],
                 [{"A1p": 7, "A2p": 2}, {"A2v": 1}], {"4.1": (10, 10)}, id="its own list bears the drawings out"),
    pytest.param([post("4.1", "Belysning", 3)], [row("A2", 3, "4.1")], [{"A2p": 2, "A2v": 1}], {"4.1": (3, 3)},
                 id="the list has one label for two kinds"),
    pytest.param([post("4.1", "Armaturer hus A", 4), post("4.2", "Armaturer hus B", 6)],
                 [row("A1p", 4, "4.1"), row("A1p", 6, "4.2")], [{"A1p": 10}], {}, id="two posts have the same lamp"),
    pytest.param([post("4.1", "Belysning i alla lägenheter", 40)], [row("A1p", 40, "4.1")], [{"A1p": 5}], {},
                 id="the drawing shows one flat of many"),
    pytest.param([post("4.1", "Badrum, komplett", 4)], [row("A3p", 12, "4.1")], [{"A3p": 12}], {"4.1": (12, 4)},
                 id="counted in bathrooms, with three lamps in each"),
    pytest.param([post("4.1", "Belysning", 5)], [row("A1p", 5, "4.1")], [{"A1p": 5}, {"A1p": 5}], {"4.1": (10, 5)},
                 id="a sheet and its revision"),
    pytest.param([post("4.1", "Belysning (ej A9p)", 6)], [row("A1p", 6, "4.1")], [{"A1p": 6, "A9p": 2}],
                 {"4.1": (8, 6)}, id="a lamp the text leaves out"),
    pytest.param([post("4.1", "Belysning", 5, basis="A1p 5 st, A9p monteras")], [row("A1p", 6, "4.1")],
                 [{"A1p": 6, "A9p": 2}], {"4.1": (8, 8)}, id="a lamp that is mounted and not bought"),
    pytest.param([post("3.1", "Central C7", 1), post("4.1", "Armatur A7t", 2)],
                 [row("C7", 1, "3.1"), row("A7t", 2, "4.1")], [{"C7": 1, "A7t": 1}, {"C7": 1, "A7t": 1}],
                 {"3.1": (1, 1), "4.1": (2, 2)},
                 id="a board on its plan and its diagram is one, a lamp on each of two plans is two"),
    pytest.param([post("4.1", "Belysning", 4)],
                 [row("X-1", 3, "4.1", quote="A1p\nKontor"), row("X-2", 2, "4.1", quote="A2p\nHall")],
                 [{"A1p": 3, "A2p": 2}], {"4.1": (5, 5)}, id="the rows have product codes and quote the lamp list"),
    pytest.param([post("4.1", "Vakt A1p", 3), post("4.2", "Vakt A2p", 2)],
                 [row("X-1", 3, "4.1", quote="A1p, A2p"), row("X-2", 2, "4.2", quote="A1p, A2p")],
                 [{"A1p": 3, "A2p": 2}], {"4.1": (3, 3), "4.2": (2, 2)}, id="one quote names the lamps of two posts"),
    pytest.param([post("4.1", "Armatur A1p/v", 20)], [row("X-1", 20, "4.1", quote="Fabrikat")], [{"A1p": 21}],
                 {"4.1": (21, 20)}, id="only the post's name has the label, with a kind that is not drawn"),
    pytest.param([post("4.1", "Belysning", 6), post("4.2", "Ramar till A1p", 2)],
                 [row("A1p", 6, "4.1"), row("X-1", 2, "4.2", quote="A1p\nMed ram")], [{"A1p": 6}], {"4.1": (6, 6)},
                 id="a frame quotes and names the lamp that another post buys"),
    pytest.param([post("4.1", "Belysning", 40)], [row("X-1", 40, "4.1", quote="A1p", also="lika A2p")],
                 [{"A1p": 40, "A2p": 1}], {"4.1": (41, 40)}, id="a second quote names one more lamp than the row buys"),
    pytest.param([post("4.1", "Belysning (ej A2p)", 40)], [row("X-1", 40, "4.1", quote="A1p, ersätter A2p")],
                 [{"A1p": 40, "A2p": 41}], {"4.1": (41, 40)}, id="the quote and the post name a lamp that is left out"),
    pytest.param([post("3.1", "Central C7/C8", 1)], [row("X-1", 1, "3.1")], [{"C7": 1}], {},
                 id="one of two boards is not printed"),
    pytest.param([post("4.1", "Armatur 600x600", 2), post("4.2", "Skena S4", 2, unit="m")],
                 [row("600x600", 2, "4.1"), row("S4", 2, "4.2")], [{"600x600": 5, "S4": 5}], {},
                 id="a size is no label, and metres are not things"),
])
def test_what_a_post_is_shown_and_what_its_button_takes(posts, products, sheets, right):
    assert shown(counted(posts, products, [plan(s) for s in sheets]), posts) == right


@pytest.mark.parametrize("told", [
    [("A1p", 60, 10), ("4", 64, 10), ("A2p", 60, 12), ("12", 64, 12), ("A3p", 60, 14), ("13", 64, 14)],
    [("A1p", 60, 10), ("Infälld armatur, rund", 64, 10), ("A2p", 60, 13), ("Pendel över bänk", 64, 13)],
])
def test_a_row_of_a_list_on_the_sheet_gets_no_ring_and_a_lamp_beside_a_text_does(told):
    lamps = [("A1p", 5, 40), ("A: 5,5 m2 kontor", 8, 40), ("A1p", 20, 60), ("A1p", 30, 80), ("101A", 33, 80)]
    posts = [post("4.1", "Belysning", 3)]
    assert shown(counted(posts, [row("A1p", 3, "4.1")], [lamps + told]), posts) == {"4.1": (3, 3)}


def test_each_ring_stands_around_its_label_and_a_place_on_two_sheets_has_one():
    sheets = [[("A1p", 10, 10), ("A1p monteras", 50, 50)], [("KK7 A1p", 80, 10), ("A1p", 20, 20)]]
    shared = {"D9": {"2": {"d": "D9", "p": 1, "at": {"A1p": [[20, 20]]}}}}
    only, = counted([post("4.1", "Belysning", 2)], [row("A1p", 3, "4.1")], sheets, overlap=shared)
    # a text of 15 by 10 points in the middle of a ring of 22.5
    assert only["refs"] == [{"d": "D9", "p": 1, "r": [[9.625, 9.375, 2.25, 2.25], [49.625, 49.375, 2.25, 2.25]]},
                            {"d": "D9", "p": 2, "r": [[81.625, 9.375, 2.25, 2.25]]}]


def test_a_sheet_of_the_post_that_is_a_picture_is_named_without_a_number():
    lamps, other = plan({"A1p": 2}), plan({"KK7": 1})
    rows = counted([post("4.1", "Belysning", 2)], [row("A1p", 2, "4.1")], [lamps, None, other, None], scope=(1, 2, 3))
    assert [(r["cells"], [(x["p"], len(x.get("r", ()))) for x in r["refs"]]) for r in rows] == [
        ({"what": "A1p", "n": 2}, [(1, 2)]), ({}, [(2, 0)])]


def lamps(body):
    """The answers of the other tests, with a third document that is a drawing and a text, and lamps for the outlets of
    post 2.1."""
    code, out = answer(body)
    text = out["candidates"][0]["content"]["parts"][0]
    result = json.loads(text["text"])
    if "sidor" in result and "--- D3 sida 1" in body["contents"][0]["parts"][1]["text"]:
        result["docs"].append({"id": "D3", "name": "Plan", "short": "Plan", "group": "EL", "type": "Ritning",
                               "relevant": True, "sheet": {"code": "E1", "title": "Plan"}})
        result["sidor"] += [{"d": "D3", "p": p, "summary": "Plan", "bild": p == 1, "form": False} for p in (1, 2, 3)]
        for tally in result["tallies"]:     # a list with a drawing asks for the guide of every count
            tally.setdefault("guide", None)
    for product in result.get("products", ()):
        product["code"] = "A1p" if product["posts"] == ["2.1"] else ""
    text["text"] = json.dumps(result)
    return code, out


def test_a_finished_reading_has_the_count_beside_its_posts_and_opens_the_sheet(owner, site, google, environment):  # noqa: F811
    """No quote names the sheet, and the posts keep their own numbers. A page that nothing names stays closed, also when
    a later page repeats it."""
    company = firm(owner)
    pid, user = member(owner, google, site[0], company, "reader")
    grant(owner, company, pid)
    authorize(owner, company)
    tender = {f"{i}.pdf": pdf([f"Installera {i} uttag", "Angebud", "Pris kr"]) for i in (1, 2)}
    sheet = a4_pdf([["A1p", "Hall", "A1p", "A1p monteras i tak", "A1p"], SHARED, SHARED], "0 0 1684 1191")
    url = uploaded(user, company, {**tender, "3.pdf": sheet})
    cloud, env = environment
    cloud.model = lamps
    for _ in range(2):     # the files, then the reading
        once(env)
    assert status(user, url)["state"] == "completed", owner.execute("SELECT reason, failure FROM jobs").fetchone()
    result = owner.execute("SELECT bundle FROM reading_results").fetchone()[0]
    count, = next(t for t in result["tables"] if t["id"] == drawings.TABLE)["rows"]
    assert (count["cells"], count["posts"], len(count["refs"][0]["r"])) == ({"what": "A1p", "n": 3}, ["2.1"], 3)
    assert [p["q"] for p in result["posts"]] == [1, 2]
    assert result["docs"][2]["pages"][2]["duplicateOf"] == {"d": "D3", "p": 2}
    assert [user("GET", f"/b/{url.split('/')[3]}/pages/D3-{p}.webp")[0] for p in (1, 2)] == [200, 404]


def test_a_page_without_a_quote_does_not_go_out_while_the_tender_is_being_read(tmp_path):
    """Only a finished reading has counted sheets. The list shown during the reading opens quoted pages alone."""
    run = tmp_path / "slug" / "run"
    (run / "b/pages").mkdir(parents=True)
    (run / "b/pages/D1-1.webp").write_bytes(b"page")
    (run / "lock").touch()
    ref = {"d": "D1", "name": "1.pdf", "p": 1, "line": 1, "endLine": 1, "q": "14 uttag", "boxes": [[0, 0, 100, 100]],
           "ar": 1.4, "ocr": False}
    shown = {"slug": "slug", "run_id": "run", "attempt": reading.attempt(run), "version": "1", "processed": 1,
             "total": 1, "docs": [{"id": "D1", "name": "1.pdf", "printed": True}], "group": 1}

    def pages(ref):
        (run / "preview.json").write_text(json.dumps(shown | {"rows": [{"text": "Montera", "refs": [ref]}]}))
        return reading.checkpoint(run, set())[2]

    assert pages(ref) == {"D1-1.webp": b"page"}
    with pytest.raises(ValueError, match="invalid preview"):
        pages(ref | {"q": "", "line": 0, "endLine": 0})
