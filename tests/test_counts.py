"""The marks of the counts the calculation rests on, of the posts that rest on them, of the products and of the rows of
the reading's own tables: stated by the line that states the count, counted when code's count of the drawing labels it
quotes gets its number, never surer for a post than for its number, and never surer for a product than its posts. A
post where code counts another number is a conflict that names both counts.
A count taken from a drawing that the tender calls a guide is a guide count, and so are the posts that rest on it.
Driven through build() on an invented tender: D1 is a description that says the drawings are a guide, D2 page 1 a
drawing with the labels LB three times and SK once, and D2 page 2 a duplicate of page 1."""
import json
import random
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline.check import (
    build,
    code_count,
    count_flags,
    count_table,
    drawing_counts,
    label_index,
    place_marks,
    post_marks,
)
from pipeline.run import result

APP = Path(__file__).resolve().parents[1] / "app"

DRAWING = ["Plan 1", "LB", "LB", "LB", "SK"]
TEXT = ["Laddboxar 3 st", "Uttag i garage", "En laddbox per parkeringsplats", "Ritningarna är vägledande"]
LINES = {"D1": [[[10, 10 + 3 * i, 70, 2, t] for i, t in enumerate(TEXT)]],
         "D2": [[[10, 10 + 3 * i, 20, 2, t] for i, t in enumerate(DRAWING)]] * 2}
INTAKE = {"files": [
    {"id": "D1", "name": "Beskrivning.pdf", "sha256": "a", "kind": "pdf", "pages": [{"p": 1, "text": "\n".join(TEXT)}]},
    {"id": "D2", "name": "Plan.pdf", "sha256": "b", "kind": "pdf",
     "pages": [{"p": 1, "text": "\n".join(DRAWING)}, {"p": 2, "text": "\n".join(DRAWING), "duplicate_of": "D2 p1"}]}]}
LABELS = {"D2": {"1": {"LB": [[10, 13], [10, 16], [10, 19]], "SK": [[10, 22]]}, "2": {}}}   # as b/labels.json


def ref(d, p, q):
    return {"d": d, "p": p, "q": q}


TALLIES = [
    {"what": "Laddboxar enligt planen", "n": 3, "refs": [ref("D2", 1, "LB")]},
    {"what": "Skyltar", "n": 2, "refs": [ref("D2", 1, "SK")], "posts": ["1.2"]},
    {"what": "Armaturer", "n": 4, "refs": [ref("D2", 1, "Plan 1")]},
    {"what": "Uttag", "n": 5, "refs": [ref("D1", 1, "Uttag i garage")], "posts": ["1.5", "1.6"]},
    {"what": "Laddboxar på kopian", "n": 3, "refs": [ref("D2", 2, "LB")]},
    {"what": "Laddboxar i texten", "n": 3, "src": ref("D1", 1, "Laddboxar 3 st"), "refs": [ref("D2", 1, "SK")]},
    {"what": "Laddboxar per plats", "n": 3, "src": ref("D1", 1, "En laddbox per parkeringsplats")},
    {"what": "Laddboxar angivna och räknade", "n": 3, "src": ref("D1", 1, "Laddboxar 3 st"),
     "refs": [ref("D2", 1, "LB")]},
    {"what": "Platser", "n": "3", "refs": [ref("D1", 1, "Uttag i garage")]},
    {"what": "Grupper", "n": None, "how": "Underlaget anger inte antalet grupper."},
]


def post(nr, q, lvl, qty=None):
    return {"nr": nr, "sec": "1", "name": f"Post {nr}", "q": q, "unit": "st", "t": 1, "lvl": lvl, "refs": [],
            **({"qtyRefs": [qty]} if qty else {})}


POSTS = [post("1.1", 3, "R", ref("D2", 1, "LB")), post("1.2", 2, "R", ref("D2", 1, "SK")),
         post("1.3", 3, "B", ref("D2", 1, "SK")), post("1.4", 4, "R", ref("D2", 1, "Plan 1")),
         post("1.5", 5, "B"), post("1.6", 2, "B"), post("1.7", 3, "B"), post("1.8", 4, "A", ref("D2", 1, "SK")),
         post("1.9", 3, "A", ref("D2", 1, "LB"))]


def product(pid, q, lvl, posts=None, *refs):
    return {"id": pid, "code": pid, "name": f"Artikel {pid}", "q": q, "unit": "st", "lvl": lvl, "refs": list(refs),
            **({"posts": posts} if posts is not None else {})}


SCHEDULE = ref("D1", 1, "Laddboxar 3 st")      # a product quotes the description, not the drawing
PRODUCTS = [product("P1", 3, "R", ["1.1"], SCHEDULE), product("P2", 2, "R", ["1.2"], SCHEDULE),
            product("P3", 3, "R", None, SCHEDULE), product("P4", 3, "R", None, ref("D2", 1, "LB")),
            product("P5", 1, "R", None, ref("D2", 1, "LB")), product("P6", 2, "B", ["1.2"], SCHEDULE),
            product("P7", 5, "R", ["1.1", "1.7"], SCHEDULE)]


def table_row(rid, cells, lvl, *refs):
    return {"id": rid, "cells": cells, "lvl": lvl, "refs": list(refs)}


PLAN = {"id": "plan", "title": "Räknat på planen", "cols": [{"k": "what", "label": "Vad"}],
        "rows": [table_row("t1", {"what": "LB", "s1": 3, "sum": 6}, "R", ref("D2", 1, "LB")),
                 table_row("t2", {"what": "SK", "n": 2}, "R", ref("D2", 1, "SK")),
                 table_row("t3", {"what": "Armaturer", "n": 4}, "R", ref("D2", 1, "Plan 1")),
                 table_row("t4", {"what": "Register", "not": "en rad per lägenhet"}, "R", ref("D2", 1, "Plan 1")),
                 table_row("t5", {"what": "SK angivna", "n": 2}, "B", ref("D2", 1, "SK"))]}


@pytest.fixture(scope="module")
def built():
    draft = {"posts": [dict(p) for p in POSTS], "tallies": TALLIES,
             "products": [dict(p) for p in PRODUCTS], "tables": [dict(PLAN, rows=[dict(r) for r in PLAN["rows"]])],
             "flags": [{"id": "F1", "kind": "saknas", "title": "Elritningar saknas", "desc": "", "refs": [],
                        "posts": []}]}
    return build(draft, INTAKE, LINES, "brf-test", "2026-01-01T00:00:00+00:00", LABELS, {})


def row(bundle, what):
    return next(r for r in bundle["tables"][0]["rows"] if r["cells"]["what"] == what)


@pytest.mark.parametrize(("what", "lvl", "drawn"), [
    pytest.param("Laddboxar enligt planen", "R", None, id="code counts the label and gets its number"),
    pytest.param("Skyltar", "A", 1, id="code counts the label and gets another number"),
    pytest.param("Armaturer", "A", None, id="a drawing quote that names no label has no code count"),
    pytest.param("Uttag", "A", None, id="a quote of a page that is no drawing has no code count"),
    pytest.param("Laddboxar på kopian", "R", None, id="a duplicate page counts as its original"),
    pytest.param("Laddboxar i texten", "A", 1, id="code's other number outweighs the line that states the count"),
    pytest.param("Laddboxar per plats", "B", None, id="a line that states the count in words states it"),
    pytest.param("Laddboxar angivna och räknade", "B", None, id="stated wins when code also gets the number"),
    pytest.param("Platser", "SM", None, id="a number that comes as text is unknown"),
    pytest.param("Grupper", "SM", None, id="a count without a number is unknown"),
])
def test_a_count_is_stated_by_its_line_and_counted_by_codes_count_of_its_labels(built, what, lvl, drawn):
    bundle, *_ = built
    r = row(bundle, what)
    assert (r["lvl"], r["cells"].get("drawn")) == (lvl, drawn)


def test_the_models_raw_counts_do_not_stay_in_the_bundle(built):
    bundle, *_ = built
    assert "tallies" not in bundle
    assert [t["id"] for t in bundle["tables"]] == ["counts", "plan"]


def test_the_table_shows_codes_number_and_the_report_counts_each_mark(built):
    bundle, report, _ = built
    assert [c["k"] for c in bundle["tables"][0]["cols"]] == ["what", "n", "drawn", "how"]
    assert report["counts"] == {"stated": 2, "counted": 2, "worked_out": 4, "unknown": 2}


def test_a_table_where_code_agrees_or_has_no_count_has_no_column_for_it():
    table, *_ = count_table([{"what": "Laddboxar", "n": 3, "refs": [ref("D2", 1, "LB")]}], set(),
                           {("D2", 1): {"LB": [[0, 0]] * 3}}, {}, {})
    assert table is not None
    assert [c["k"] for c in table["cols"]] == ["what", "n", "how"]


@pytest.mark.parametrize(("nr", "lvl"), [
    pytest.param("1.1", "R", id="counted when code counts its labels and gets its number"),
    pytest.param("1.2", "A", id="counted is lowered where code counts another number"),
    pytest.param("1.3", "A", id="stated is lowered where code counts another number"),
    pytest.param("1.4", "A", id="counted is lowered where code has no count"),
    pytest.param("1.5", "A", id="stated is lowered where the table holds its number as assumed"),
    pytest.param("1.6", "B", id="a count of the table with another number leaves the post"),
    pytest.param("1.7", "B", id="a stated post no count holds stays stated"),
    pytest.param("1.8", "A", id="an assumed post stays assumed"),
    pytest.param("1.9", "A", id="an assumed post stays assumed where code gets its number"),
])
def test_a_post_never_shows_a_surer_mark_than_holds_for_its_number(built, nr, lvl):
    bundle, *_ = built
    assert next(p for p in bundle["posts"] if p["nr"] == nr)["lvl"] == lvl


@pytest.mark.parametrize(("pid", "lvl"), [
    pytest.param("P1", "R", id="a product whose posts code confirms stays counted"),
    pytest.param("P2", "A", id="a product that names a post at assumed drops"),
    pytest.param("P3", "A", id="a product that names no post and that code cannot confirm drops"),
    pytest.param("P4", "R", id="a product that names no post and that code confirms by its refs stays counted"),
    pytest.param("P5", "A", id="a product that names no post and that code contradicts drops"),
    pytest.param("P6", "B", id="a stated product is not touched"),
    pytest.param("P7", "R", id="a product is judged by its posts' marks, never by a number that happens to be equal"),
])
def test_a_product_is_no_surer_than_the_posts_it_names(built, pid, lvl):
    bundle, *_ = built
    assert next(p for p in bundle["products"] if p["id"] == pid)["lvl"] == lvl


@pytest.mark.parametrize(("rid", "lvl"), [
    pytest.param("t1", "R", id="a row stays counted where code's count is one of its numbers"),
    pytest.param("t2", "A", id="a row drops where code counts another number"),
    pytest.param("t3", "A", id="a row drops where code has no count"),
    pytest.param("t4", "R", id="a row that prints no number is left alone"),
    pytest.param("t5", "B", id="a stated row is not touched"),
])
def test_a_row_of_the_readings_own_table_is_counted_only_where_code_confirms_it(built, rid, lvl):
    bundle, *_ = built
    table = next(t for t in bundle["tables"] if t["id"] == "plan")
    assert next(r for r in table["rows"] if r["id"] == rid)["lvl"] == lvl


def test_a_stated_count_that_holds_a_posts_number_leaves_the_post():
    p = post("2.1", 3, "B")
    post_marks([p], [{"id": "n1", "cells": {"what": "Laddboxar", "n": 3}, "lvl": "B", "posts": ["2.1"]}], {}, {}, {})
    assert p["lvl"] == "B"


def test_a_post_in_percent_keeps_its_mark():
    p = dict(post("2.2", 10, "R"), unit="%")
    post_marks([p], [], {}, {}, {})
    assert p["lvl"] == "R"


def test_a_post_outside_the_hours_or_proposed_keeps_its_mark_where_code_counts_another_number():
    """Only a post at B or R can show a surer mark than holds: EXT is outside the hours, SP is not yet taken."""
    lb = ref("D2", 1, "LB")
    posts = [post("2.7", 2, "EXT", lb), post("2.8", 2, "SP", lb)]
    post_marks(posts, [], {("D2", 1): {"LB": [[0, 0]] * 3}}, {}, {})
    assert [p["lvl"] for p in posts] == ["EXT", "SP"]


def test_a_product_drops_where_a_post_it_names_is_unknown():
    pr = product("P9", 2, "R", ["2.3"], SCHEDULE)
    place_marks([pr], [], [post("2.3", 2, "SM")], {}, {}, {})
    assert pr["lvl"] == "A"


def test_a_post_where_code_counts_another_number_gets_a_conflict_with_both_counts(built):
    """Besides the reading's own flags, one conflict per post where code counts another number, and none where code
    gets its number or has no count. A count to confirm gets none: the post's mark and the counts table say it."""
    bundle, report, _ = built
    assert [f["id"] for f in bundle["flags"]] == ["F1", "count-1.2", "count-1.3", "count-1.8"]
    assert bundle["flags"][1] == {
        "id": "count-1.2", "kind": "motstrid", "title": "1.2 Post 1.2: koden räknar 1, läsningen har 2 st",
        "desc": "Koden räknar etiketterna som mängden citerar, på varje ritningsblad den citerar, och får 1. Läsningen "
                "har 2 st.",
        "refs": [ref("D2", 1, "SK")], "posts": ["1.2"]}
    assert report["flags"] == 4


def test_each_post_where_code_counts_another_number_names_both_counts_and_one_without_a_quantity_says_so():
    """Called on its own, so a planted fault meets the test: the fixture above builds once per module."""
    lb = ref("D2", 1, "LB")
    posts = ["not a post", post("2.1", 1, "R", lb), dict(post("2.2", 2.5, "R", lb), unit="m"),
             dict(post("2.4", None, "SM", lb), unit=""), post("2.5", 2, "R"),
             dict(post("2.6", 3, "R", lb), name="", unit="")]
    assert count_flags(posts, {("D2", 1): {"LB": [[0, 0]]}}, {}, {}) == [
        {"id": "count-2.2", "kind": "motstrid", "title": "2.2 Post 2.2: koden räknar 1, läsningen har 2.5 m",
         "desc": "Koden räknar etiketterna som mängden citerar, på varje ritningsblad den citerar, och får 1. "
                 "Läsningen har 2.5 m.", "refs": [lb], "posts": ["2.2"]},
        {"id": "count-2.4", "kind": "motstrid", "title": "2.4 Post 2.4: koden räknar 1, läsningen har ingen mängd",
         "desc": "Koden räknar etiketterna som mängden citerar, på varje ritningsblad den citerar, och får 1. "
                 "Läsningen har ingen mängd.", "refs": [lb], "posts": ["2.4"]},
        {"id": "count-2.6", "kind": "motstrid", "title": "2.6: koden räknar 1, läsningen har 3",
         "desc": "Koden räknar etiketterna som mängden citerar, på varje ritningsblad den citerar, och får 1. "
                 "Läsningen har 3.", "refs": [lb], "posts": ["2.6"]}]


def test_the_hours_by_mark_follow_the_lowered_marks(built):
    _, report, _ = built
    assert report["hours"] == 29.0
    assert report["hours_by_lvl"] == {"R": 3.0, "A": 21.0, "B": 5.0}


ROW = {("D5", 1): {"LA4": [[10, 20]] * 3}, ("D5", 2): {"LA4": [[40, 20]] * 4, "LC7": [[60, 20]]}}


@pytest.mark.parametrize(("quotes", "code"), [
    pytest.param([(1, "LA4"), (2, "LA4 LA4 LA4 LA4 LC7")], 7, id="a quote of labels names the one quoted alone"),
    pytest.param([(2, "LA4 LC7"), (1, "LA4")], 7, id="also when the quote alone comes after it"),
    pytest.param([(1, "LA4"), (2, "LA4 LC7"), (2, "LC7")], 8, id="and each of them that is quoted alone"),
    pytest.param([(1, "LA4"), (2, "LC7")], 8, id="a label quoted alone on one sheet counts on each sheet of labels"),
    pytest.param([(2, "LA4 LA4 LA4 LA4 LC7")], None, id="a line whose every quote holds two labels has no count"),
    pytest.param([(1, "LA4"), (2, "LA4 rum")], None, id="a quote with a word that is no label names nothing"),
    pytest.param([(1, "Plan 1"), (1, "LA4")], 3, id="and leaves the next quote of the line counted"),
])
def test_each_label_a_line_quotes_alone_counts_on_every_sheet_where_it_quotes_labels(quotes, code):
    refs = [{"d": "D5", "p": p, "q": q} for p, q in quotes]
    assert code_count(drawing_counts(refs, ROW, {}, {})) == code


SHEETS = {"D1": {"1": {"A1": [[10, 10], [20, 10]], "A2": [[30, 10]], "B1": [[40, 10]] * 3},
                 "2": {"A1": [[80, 50], [60, 10]], "B1": [[81, 50]]},
                 "3": {"A1": [[10, 50], [50, 50]], "A2": [[11, 50]], "B1": [[12, 50]]}}}
SHARE = {"D1": {"3": {"d": "D1", "p": 2, "at": {"A1": [[10, 50]], "B1": [[12, 50]]}}}}


def test_the_app_counts_each_line_as_check_does():
    """drawingCount in app/src/lib/marks.ts, compiled with the app's tsc and run by node, counts 400 random lines as
    drawing_counts here, label by label on each sheet: the app marks what check counts and flags. D1 pages 1 to 3 are
    sheets, page 3 shows one part of a floor with page 2, D2 page 1 is a copy of D1 page 1 and D3 page 1 is text."""
    rnd, pages = random.Random(9), [("D1", 1), ("D1", 2), ("D1", 3), ("D2", 1), ("D3", 1)]
    words = ["A1", "A2", "B1", "Plan", "rum"]
    lines = [[{"d": d, "p": p, "q": " ".join(rnd.choices(words, k=rnd.choice((1, 1, 1, 2, 3))))}
              for d, p in rnd.choices(pages, k=rnd.randrange(1, 5))] for _ in range(400)]
    docs = [{"id": "D1", "pages": [{}] * 3}, {"id": "D2", "pages": [{"duplicateOf": {"d": "D1", "p": 1}}]},
            {"id": "D3", "pages": [{}]}]
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run([str(APP / "node_modules/.bin/tsc"), "--outDir", tmp, "--target", "es2022", "--module",
                        "commonjs", "--skipLibCheck", str(APP / "src/lib/marks.ts")], check=True)
        marks = next(Path(tmp).rglob("marks.js"))
        script = (f"const {{drawingCount}} = require({json.dumps(str(marks))});"
                  "const c = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
                  "console.log(JSON.stringify(c.lines.map((refs) => drawingCount({qtyRefs: refs}, c.index, c.docs, "
                  "c.share)?.sheets.map((s) => [s.d, s.p, Object.fromEntries(s.labels.map((l) => [l.label, "
                  "l.at.length]))]) ?? [])));")
        out = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True,
                             input=json.dumps({"lines": lines, "index": SHEETS, "docs": docs, "share": SHARE}))
    app = [{(d, p): found for d, p, found in sheets} for sheets in json.loads(out.stdout)]
    check = [drawing_counts(refs, label_index(SHEETS), {("D2", 1): ("D1", 1)}, SHARE) for refs in lines]
    assert app == check
    assert sum(code_count(c) is not None for c in check) > 100      # 121 get a count, so the comparison has teeth


GUIDE = ref("D1", 1, "Ritningarna är vägledande")
GUIDED = [
    {"what": "Laddboxar enligt planen", "n": 3, "refs": [ref("D2", 1, "LB")], "posts": ["1.1", "1.9"], "guide": GUIDE},
    {"what": "Laddboxar på kopian", "n": 3, "refs": [ref("D2", 2, "LB")], "posts": ["1.1"], "guide": GUIDE},
    {"what": "Skyltar", "n": 2, "refs": [ref("D2", 1, "SK")], "posts": ["1.2"],
     "guide": ref("D1", 1, "Ritningarna är skisser")},
    {"what": "Armaturer", "n": 4, "refs": [ref("D2", 1, "Plan 1")], "posts": ["1.4"], "guide": None},
    {"what": "Uttag", "n": 5, "refs": [ref("D1", 1, "Uttag i garage")], "posts": ["1.5"], "guide": GUIDE},
    {"what": "Laddboxar per plats", "n": 3, "src": ref("D1", 1, "En laddbox per parkeringsplats"), "posts": ["1.6"],
     "guide": GUIDE},
    {"what": "Laddboxar angivna och räknade", "n": 3, "src": ref("D1", 1, "Laddboxar 3 st"),
     "refs": [ref("D2", 1, "LB")], "posts": ["1.7"], "guide": GUIDE},
    {"what": "Skyltar på bladet", "n": 1, "refs": [ref("D2", 1, "SK")], "posts": ["1.8"],
     "guide": ref("D2", 1, "Plan 1")},
    {"what": "Rum enligt planen", "n": None, "refs": [ref("D2", 1, "LB")], "posts": ["1.3"], "guide": GUIDE},
]


def build_counts(tallies):
    return build({"posts": [dict(p) for p in POSTS], "tallies": tallies}, INTAKE, LINES, "brf-test",
                 "2026-01-01T00:00:00+00:00", LABELS, {})


@pytest.fixture(scope="module")
def guided():
    return build_counts([{**r, "refs": list(r.get("refs") or [])} for r in GUIDED])


@pytest.mark.parametrize(("what", "guide"), [
    pytest.param("Laddboxar enligt planen", GUIDE, id="a count from a drawing whose guide quote checks"),
    pytest.param("Laddboxar på kopian", GUIDE, id="a count from a copy of a drawing page"),
    pytest.param("Skyltar på bladet", ref("D2", 1, "Plan 1"), id="a guide printed on the drawing itself"),
    pytest.param("Skyltar", None, id="a guide quote that does not stand on the page"),
    pytest.param("Armaturer", None, id="a guide of null"),
    pytest.param("Uttag", None, id="a count that quotes no drawing page"),
    pytest.param("Laddboxar per plats", None, id="a count a line states, with no drawing"),
    pytest.param("Laddboxar angivna och räknade", None, id="a count a line states, also counted on a drawing"),
    pytest.param("Rum enligt planen", None, id="a count without a number"),
])
def test_a_count_from_a_drawing_the_tender_calls_a_guide_is_a_guide_count(guided, what, guide):
    bundle, _, guides = guided
    assert guides["counts"].get(row(bundle, what)["id"]) == guide


def test_each_post_that_rests_on_a_guide_count_has_each_guide_once(guided):
    _, _, guides = guided
    assert guides["posts"] == {"1.1": [GUIDE], "1.9": [GUIDE], "1.8": [ref("D2", 1, "Plan 1")]}


def test_a_guide_quote_that_does_not_stand_on_the_page_is_dropped_and_listed(guided):
    _, report, _ = guided
    assert [d["ref"]["q"] for d in report["dropped"]] == ["Ritningarna är skisser"]


def test_a_guide_count_leaves_each_mark_and_number_as_a_result_built_before_shows_them(guided):
    """An answer without guide, as every stored one, gives no guide count; with guide the table and the posts are the
    same, though the guide's line counts as cited on its page."""
    bundle, report, _ = guided
    before, was, none = build_counts([{k: v for k, v in r.items() if k != "guide"} | {"refs": list(r.get("refs") or [])}
                                      for r in GUIDED])
    assert (bundle["tables"], bundle["posts"], report["counts"]) == (before["tables"], before["posts"], was["counts"])
    assert none == {"counts": {}, "posts": {}}


def test_a_stated_quantity_that_nothing_is_added_to_is_judged_by_its_own_quote(tmp_path):
    """Each post quotes a line that prints its quantity. The sum check decides only where counts are added, one of them
    is another number or belongs to someone else, or one planned for the post is left out."""
    text = ["Installera 14 st laddboxar", "Laddbox 14 st", "9 st takarmaturer i hus A", "9 st takarmaturer i hus B",
            "196 st armaturer", "127 st lampor", "15 st lampor i pentry", "6 st stolpar",
            "Montera 3 st uttag Vit Plan 1"]
    quotes = [{"d": "D1", "p": 1, "line": i, "endLine": i, "q": q} for i, q in enumerate(text, 1)]

    def count(nr, line, n, role="add", **part):
        given = {"action": "", "item": "", "spec": "", "unit": "st", "location": "", **part}
        return {"what": text[line - 1], "n": n, "how": "", "src": quotes[line - 1], "refs": [], "guide": None,
                "posts": [nr], "part": {"index": line, "role": role, **given}, "_origin": line}

    tallies = [count("1.1", 1, 14), count("1.1", 2, 14, "check"), count("1.2", 3, 9), count("1.2", 4, 9),
               count("1.3", 5, 196), count("1.4", 7, 15), count("1.5", 8, 6, "other"),
               count("1.6", 9, 3, action="Montera", item="uttag", spec="Vit", location="Plan 1")]
    posts = [post("1.1", 14, "B", quotes[0]), post("1.2", 9, "B", quotes[2]), post("1.3", 196, "B", quotes[4]),
             post("1.4", 127, "B", quotes[5]), post("1.5", 6, "B", quotes[7]),
             dict(post("1.6", 3, "R", quotes[8]), name="Montera uttag Vit")]
    planned = [(t["_origin"], t["posts"]) for t in tallies] + [(10, ["1.3"])]
    plan = [{"index": i, "posts": nrs, "status": "matched", "delivered": nrs} for i, nrs in planned]
    data = {"files": [{"id": "D1", "name": "Beskrivning.pdf", "sha256": "a", "bytes": 1, "kind": "pdf",
                       "pages": [{"p": 1, "w": 595, "h": 842, "text": "\n".join(text)}]}]}
    lines = tmp_path / "b" / "lines" / "D1.json"
    lines.parent.mkdir(parents=True)
    lines.write_text(json.dumps([[[10, 10 + 3 * i, 70, 2, t] for i, t in enumerate(text)]]))
    closing = {"missing_materials": {}, "assumptions": [], "unresolved_tallies": []}
    files, _ = result(tmp_path, data, {"posts": posts, "tallies": tallies, "krav": [], "products": [],
                                       "_audit": {"closing": closing, "tally_plan": {"observations": plan}}},
                      "2026-01-01T00:00:00+00:00")
    assert {p["nr"]: p["lvl"] for p in files["bundle.json"]["posts"]} == {
        "1.1": "B", "1.2": "A", "1.3": "A", "1.4": "A", "1.5": "A", "1.6": "R"}
