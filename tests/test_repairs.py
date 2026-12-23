"""A small fault in an answer is repaired and the estimator is told, instead of the reading being stopped. One invented
tender is read whole through the reader's in-process transport. No gateway or model needed."""
import io
import json
from types import SimpleNamespace

import pytest
from openpyxl import load_workbook
from test_managed_service import outline, ref, reply
from test_rerun import pdf

from api.review import excel, replay, takes
from pipeline import closing, fast_extract, integrated, load, read, run


def faulty(step, body):
    """K1 is on both posts. K3 is material of post 1.1. K4 is on post 2.1 and set aside too, K5 only set aside. Post 2.2
    is an option with a quantity, a time and a percentage field that names nothing. D3 cannot be read. Post 1.1 has the
    range of its hours and leaves out K3, which post 2.1 names. The percentage 2.3 has the range of its rate."""
    a = reply(step, body)
    if step == "list-1":
        a["docs"].append({**a["docs"][0], "id": "D3", "name": "Plan", "pages": []})
        a["krav"] += [{"cat": cat, "text": text, "refs": [ref(1)]}
                      for cat, text in (("material", "Leverera uttag"), ("arbete", "Besiktiga"), ("arbete", "Skylta"))]
        for page in a["sidor"]:
            page["form"] = False
    if step == "frame":
        for rows, field in ((a["sections"], "k"), (a["pages"]["sections"], "k"), (a["outline"], "sec")):
            for row in rows:
                row[field] = "0" + row[field]
        a["outline"][0]["krav"] = ["K1", "K3"]
        a["outline"][1]["krav"] = ["K2", "K1", "K4"]
        a["outline"].append({"nr": "2.2", "sec": "02", "name": "Dimmer", "krav": []})
        a["outline"].append({"nr": "2.3", "sec": "02", "name": "Provning", "krav": []})
        a["aside"] = [{"id": k, "why": "Beställaren skyltar"} for k in ("K4", "K5")]
    if step == "posts-1":
        a["posts"][0].update(lvl="A", estimate={"q": 1, "lo": 1.5, "hi": 3, "basis": "Två till tre timmar"})
        a["products"][0]["materialIds"] = ["K3", "K1"]
        a["products"][0]["refs"].append(ref(1) | {"q": "Står inte där"})
    if step == "posts-2":
        a["posts"][0]["krav"] = ["K2", "K1", "K4", "K3"]
        a["posts"].append({**a["posts"][0], "nr": "2.2", "name": "Dimmer", "krav": [], "outside": True, "lvl": "A",
                           "option": "Dimmer", "pctOf": {"label": "Option"},
                           "estimate": {"q": 2, "lo": 0, "hi": 3, "basis": "En per rum"}})
        a["posts"].append(percentage("2.3", {"posts": ["2.1"]},
                                     estimate={"q": 0.1, "lo": 0.05, "hi": 0.2, "basis": "Som i Hus 1"}))
        del a["posts"][2]["basis"]
        a["products"][0]["materialIds"] = ["K3"]
    return a


def whole(tmp, answer):
    """The tender's finished reading. answer gives each step its reply."""
    asked = []
    (tmp / "tender").mkdir()
    for i in (1, 2):
        (tmp / f"tender/Hus {i}.pdf").write_bytes(pdf([ref(i)["q"]]))
    (tmp / "tender/Plan.dwg").write_bytes(b"AC1032")

    def prepare(step, retry, segment, route, model, body, files):
        asked.append(step)
        if route != "generate":
            return json.dumps({"probabilities": dict.fromkeys(body["questions"], 0.0), "usage": {
                "prompt": 1, "cached": 0, "output": 0, "thoughts": 0}}).encode()
        a = answer(step, body)
        parts = [{"text": json.dumps(fast_extract.compact("extract_fast", a, quality=True) if step == "list-1" else a)}]
        return json.dumps({"candidates": [{"content": {"parts": parts}, "finishReason": "STOP"}],
                           "usageMetadata": {"promptTokenCount": 1, "candidatesTokenCount": 1}}).encode()

    direct = read.Direct(lambda: pytest.fail("asked for money"), prepare, lambda *_: None, lambda: None)
    folder = tmp / "runs/hus/one"
    run.read_tender(tmp / "tender", folder, direct)
    return SimpleNamespace(folder=folder, asked=asked, bundle=load(folder / "bundle.json"))


@pytest.fixture(scope="module")
def reading(tmp_path_factory):
    got = whole(tmp_path_factory.mktemp("reading"), faulty)
    got.told = {f["id"]: f for f in got.bundle["flags"] if not f["internal"]}
    return got


def rebuilt(folder):
    return all((folder / name).read_bytes() == data for name, data in run.rebuild(folder).items())


def test_the_second_build_names_the_file_that_differs_or_the_place_it_failed_and_no_tender_text(reading, monkeypatch):
    assert not run.second_build(reading.folder)
    monkeypatch.setattr(run, "file_check", lambda data: [])
    assert run.second_build(reading.folder) == "differs: b/files.json"

    def fail(*args):
        raise KeyError("Beställaren skyltar")

    monkeypatch.setattr(run, "file_check", fail)
    kind, place = run.second_build(reading.folder).split(" at ")
    assert kind == "failed: KeyError" and place.startswith("run.py:")


def test_a_file_that_cannot_be_read_is_named_as_not_read_when_the_model_lists_it_too(reading):
    """Another file is still refused in a group's answer when it is listed with pages."""
    assert [(f["name"], f["kind"]) for f in load(reading.folder / "b/files.json")] == [
        ("Hus 1.pdf", "pdf"), ("Hus 2.pdf", "pdf"), ("Plan.dwg", "unread")]
    assert [d["name"] for d in reading.bundle["docs"]] == ["Hus 1", "Hus 2"]
    page = {"p": 1, "summary": "Plan"}
    with pytest.raises(ValueError, match="mismatched documents"):
        integrated.check_group({"docs": [{"id": d, "pages": [page]} for d in ("D1", "D3")], "krav": [], "tallies": [],
                                "sidor": [{"d": "D1", **page}]}, (("D1", 1),))


def test_sections_named_01_hold_the_posts_numbered_1(reading):
    assert [(s["k"], s["name"]) for s in reading.bundle["sections"]] == [("1", "Hus 1"), ("2", "Hus 2")]
    assert [(p["nr"], p["sec"]) for p in reading.bundle["posts"]] == [
        ("1.1", "1"), ("2.1", "2"), ("2.2", "2"), ("2.3", "2")]


def test_a_requirement_on_two_posts_stays_on_both_and_a_note_names_them(reading):
    assert [k["posts"] for k in reading.bundle["krav"]] == [["1.1", "2.1"], ["2.1"], ["1.1"], ["2.1"], []]
    # K3 is bought for post 1.1. Post 2.1 names it too, and does not lack it.
    assert not reading.bundle["qualityReview"]["missingMaterials"] and reading.bundle["checklist"][0]["state"] == "med"
    note = reading.told["shared-K1"]
    assert note["posts"] == ["1.1", "2.1"] and "1.1, 2.1" in note["title"] and note["refs"] == [ref(1)]
    assert not note["desc"]
    assert "reconcile" not in reading.asked


def test_a_possible_double_count_names_every_post_of_a_requirement():
    posts = [{**reply(f"posts-{i}", {})["posts"][0], "krav": krav} for i, krav in ((1, ["K1"]), (2, ["K1", "K2"]))]
    krav = [{"id": k, "text": "Montera uttag", "cat": "arbete", "refs": [ref(1)]} for k in ("K1", "K2")]
    draft = {"posts": posts, "krav": krav, "outline": [outline(1), outline(2)],
             "flags": [], "products": [], "tallies": [], "tables": []}
    issue, = closing.conflicts(draft, {})
    assert issue["posts"] == ["1.1", "2.1"]


def test_a_purchase_loses_its_wrong_link_alone_and_a_note_names_it(reading):
    assert [p["materialIds"] for p in reading.bundle["products"]] == [["K3"], []]
    assert {k: (f["posts"], f["desc"]) for k, f in reading.told.items() if k.startswith("link-")} == {
        "link-1/P1": (["1.1"], ""), "link-2/P1": (["2.1"], "")}


def test_a_range_of_something_else_than_the_quantity_goes_and_its_explanation_stays(reading):
    lump, _, option, rate = reading.bundle["posts"]
    assert (lump["q"], lump["t"]) == (1, 2)
    assert lump["estimate"] == {"q": 1, "lo": 1, "hi": 1, "basis": "Två till tre timmar"}
    assert option["estimate"] == {"q": 2, "lo": 0, "hi": 3, "basis": "En per rum"}
    assert "estimate" not in rate and rate["basis"] == "Som i Hus 1"


def test_a_repaired_reading_asks_each_step_once_and_is_rebuilt_from_its_answers(reading):
    assert len(reading.asked) == len(set(reading.asked))
    assert rebuilt(reading.folder)


def percentage(nr, base, **more):
    return {"nr": nr, "sec": nr[0], "name": "Provning", "krav": [], "q": None, "unit": "%", "t": 0.1, "lvl": "A",
            "basis": "Praxis", "refs": [], "pctOf": {**base, "label": "Hus"}, **more}


@pytest.mark.parametrize("tries", [0, 1, 2])
def test_a_section_refused_twice_stands_outside_the_total_and_the_rest_is_delivered(tmp_path, tries):
    """The plan gives posts 1.1 and 2.1 one shared quantity, S1. Only a post 2.1 that rests on something else is a
    conflict to settle. It has one source, so an answer that calls it a contradiction is refused, and the estimate is
    the same without an answer. A percentage of the missing section 1 or of such a percentage stands outside the total
    too, and so does an option, which gives no hours to post 2.5. Of the posts the plan gives K1, only 2.5 takes it. K3
    is on post 1.1 and set aside too, so it is open."""
    rates = {"2.2": {"secs": ["1"]}, "2.3": {"posts": ["2.2"]}, "2.4": {"secs": ["1"]}, "2.5": {"posts": ["2.4"]}}

    def answer(step, body):
        if step == "reconcile":
            issue, = json.loads(body["contents"][0]["parts"][2]["text"].partition("\n")[2])
            flag = {"id": issue["id"], "kind": "motstrid" if tries == 2 else "notering", "title": "Mängd",
                    "desc": "Kontrollera mängden."}
            return {"flags": [flag | {k: issue[k] for k in ("posts", "refs")}], "checklist": [], "products": [],
                    "tallies": []}
        a = reply(step, body)
        if step == "list-1":
            a["krav"].append({"cat": "arbete", "text": "Besiktiga", "refs": [ref(1)]})
            for page in a["sidor"]:
                page["form"] = False
        if step == "frame":
            a["outline"][0]["krav"].append("K3")
            a["aside"] = [{"id": "K3", "why": "Ingår i post 1.1"}]
            a["outline"] += [{"nr": nr, "sec": "2", "name": "Provning", "krav": ["K1"]} for nr in rates]
            cells = [{"k": "value", "number": 2}, {"k": "unit", "text": "st"}]
            a["tables"] = [{"id": "shared", "title": "Gemensamt", "cols": [{"k": c["k"], "label": ""} for c in cells],
                            "rows": [{"id": "S1", "cells": cells, "lvl": "B", "refs": [2], "posts": ["1.1", "2.1"]}]}]
        if step == "posts-1":
            a["posts"] = []
        if step == "review":
            a["checklist"][0]["posts"] = ["1.1"]
        if step == "posts-2":
            a["posts"][0]["basis"] = "Beskrivningen" if tries else "S1"
            a["posts"] += [percentage(nr, base, krav=["K1"], outside=nr == "2.4") for nr, base in rates.items()]
        return a

    got = whole(tmp_path, answer)
    b = got.bundle
    assert got.asked.count("posts-1") == 2 and got.asked.count("reconcile") == tries and rebuilt(got.folder)
    assert ("closing-1" in {f["id"] for f in b["flags"]}) == (tries == 1) and all(f["internal"] for f in b["flags"])
    assert list(load(got.folder / "report.json")["integrated"]["missing"]) == ["posts-1", "reconcile"][:max(tries, 1)]
    assert [p["nr"] for p in b["posts"] if not p["unit"]] == ["1.1", "2.2", "2.3", "2.4"]
    assert [k["posts"] for k in b["krav"]] == [["2.5"], ["2.1"], []] and b["checklist"][0]["state"] == "saknas"
    assert b["krav"][2]["status"] == "fraga"
    result = replay("run", "Husen", "1", b, {"refs": []}, b"", [])
    assert not result["blocked"] and not takes(result["posts"][0], 5)
    total = list(load_workbook(io.BytesIO(excel(result, b["docs"])))["Kalkyl"].values)[-1]
    assert total == ("Totalt", "Husen", None, None, None, 4, "4 poster utanför kalkylen", None)


@pytest.mark.parametrize("missing", [False, True])
def test_a_percentage_above_the_posts_it_rests_on_has_their_hours(tmp_path, missing):
    """Post 1.1 stands last in its section, below 10 % of itself, 10 % of its section, 10 % of the later section 2 and
    of 1.3, and 10 % of 1.4. Without section 2 the last two stand outside the total with post 2.1."""
    rates = {"1.2": {"posts": ["1.1"]}, "1.3": {"secs": ["1"]}, "1.4": {"secs": ["2"], "posts": ["1.3"]},
             "1.5": {"posts": ["1.4"]}}

    def answer(step, body):
        a = reply(step, body)
        if step == "list-1":
            for page in a["sidor"]:
                page["form"] = False
        if step == "frame":
            a["outline"][:0] = [{"nr": nr, "sec": "1", "name": nr, "krav": []} for nr in rates]
        if step == "posts-1":
            a["posts"] += [percentage(nr, base, name=nr) for nr, base in rates.items()]
        if step == "posts-2" and missing:
            a["posts"] = []
        return a

    got = whole(tmp_path, answer)
    closed = load(got.folder / "report.json")["integrated"]["closing"]
    result = replay("run", "Husen", "1", got.bundle, {"refs": []}, b"", [])
    hours = {"1.2": 0.2, "1.3": 0.22, "1.4": 0.422, "1.5": 0.0422, "1.1": 2, "2.1": 4}
    outside = ["1.4", "1.5", "2.1"] if missing else []
    assert got.asked.count("posts-1") == 1 and list(closed["unavailable"]) == outside
    assert [(p["nr"], p["h"]) for p in result["posts"]] == [
        (nr, 0 if nr in outside else pytest.approx(h)) for nr, h in hours.items()]
    assert result["hours"] == pytest.approx(closed["hours"]) == pytest.approx(2.42 if missing else 6.8842)
    total = list(load_workbook(io.BytesIO(excel(result, got.bundle["docs"])))["Kalkyl"].values)[-1]
    assert total[6] == ("3 poster utanför kalkylen" if missing else None)
