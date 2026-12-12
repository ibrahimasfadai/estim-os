"""The marks of the counts the calculation rests on and of the posts that rest on them: stated by the line that states
the count, counted when code's count of the drawing labels it quotes gets its number, and never surer for a post than
for its number. Driven through build() on an invented tender: D1 is a description, D2 page 1 a drawing with the labels
LB three times and SK once, and D2 page 2 a duplicate of page 1."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline.check import build, count_table

DRAWING = ["Plan 1", "LB", "LB", "LB", "SK"]
TEXT = ["Laddboxar 3 st", "Uttag i garage", "En laddbox per parkeringsplats"]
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
         post("1.5", 5, "B"), post("1.6", 2, "B"), post("1.7", 3, "B"), post("1.8", 4, "A", ref("D2", 1, "SK"))]


@pytest.fixture(scope="module")
def built():
    draft = {"posts": [dict(p) for p in POSTS], "tallies": TALLIES,
             "flags": [{"id": "F1", "kind": "saknas", "title": "Elritningar saknas", "desc": "", "refs": [],
                        "posts": []}]}
    return build(draft, INTAKE, LINES, "brf-test", "2026-01-01T00:00:00+00:00")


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
    bundle, _ = built
    r = row(bundle, what)
    assert (r["lvl"], r["cells"].get("drawn")) == (lvl, drawn)


def test_the_models_raw_counts_do_not_stay_in_the_bundle(built):
    bundle, _ = built
    assert "tallies" not in bundle
    assert bundle["tables"][0]["id"] == "counts"


def test_the_table_shows_codes_number_and_the_report_counts_each_mark(built):
    bundle, report = built
    assert [c["k"] for c in bundle["tables"][0]["cols"]] == ["what", "n", "drawn", "how"]
    assert report["counts"] == {"stated": 2, "counted": 2, "worked_out": 4, "unknown": 2}


def test_a_table_where_code_agrees_or_has_no_count_has_no_column_for_it():
    table, _ = count_table([{"what": "Laddboxar", "n": 3, "refs": [ref("D2", 1, "LB")]}], set(),
                           {("D2", 1): {"LB": [[0, 0]] * 3}}, {})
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
])
def test_a_post_never_shows_a_surer_mark_than_holds_for_its_number(built, nr, lvl):
    bundle, _ = built
    assert next(p for p in bundle["posts"] if p["nr"] == nr)["lvl"] == lvl


def test_each_count_to_confirm_gets_a_note_naming_its_posts_and_codes_number(built):
    bundle, _ = built
    mine = {f["id"]: f for f in bundle["flags"] if f["id"] != "F1"}
    assert sorted(mine) == ["F-1.3", "F-1.8", "F-n10", "F-n2", "F-n3", "F-n4", "F-n6", "F-n9"]
    assert {f["kind"] for f in mine.values()} == {"notering"}
    assert mine["F-n2"]["posts"] == ["1.2"]
    assert "Skyltar" in mine["F-n2"]["title"]
    assert "2" in mine["F-n2"]["desc"] and "koden räknar 1" in mine["F-n2"]["desc"]
    assert mine["F-n4"]["posts"] == ["1.5", "1.6"]
    assert "inget antal" in mine["F-n10"]["desc"] and "Underlaget anger inte antalet grupper." in mine["F-n10"]["desc"]


def test_a_post_where_code_counts_another_number_shows_codes_number_once(built):
    """1.2 says 2 skyltar where code counts 1, and the count Skyltar holds that number, so its note is the count's.
    1.3 and 1.8 say 3 and 4 where code counts 1, and no count holds them, so each gets a note of its own."""
    bundle, _ = built
    named = [f["id"] for f in bundle["flags"] if "1.2" in f["posts"]]
    assert named == ["F-n2"]
    own = next(f for f in bundle["flags"] if f["id"] == "F-1.3")
    assert own["posts"] == ["1.3"]
    assert own["desc"] == "Posten säger 3 st, koden räknar 1 på ritningen."
    assert own["refs"] == [ref("D2", 1, "SK")]


def test_the_hours_by_mark_follow_the_lowered_marks(built):
    _, report = built
    assert report["hours"] == 26.0
    assert report["hours_by_lvl"] == {"R": 3.0, "A": 18.0, "B": 5.0}
