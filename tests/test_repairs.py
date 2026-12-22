"""A small fault in an answer is repaired and the estimator is told, instead of the reading being stopped. One invented
tender is read whole through the reader's in-process transport. No gateway or model needed."""
import json
from types import SimpleNamespace

import pytest
from test_managed_service import outline, ref, reply
from test_rerun import pdf

from pipeline import closing, fast_extract, load, read, run


def faulty(step, body):
    """K1 is on both posts. K3 is material of post 1.1. K4 is on post 2.1 and set aside too."""
    a = reply(step, body)
    if step == "list-1":
        a["krav"] += [{"cat": cat, "text": text, "refs": [ref(1)]}
                      for cat, text in (("material", "Leverera uttag"), ("arbete", "Besiktiga"))]
        for page in a["sidor"]:
            page["form"] = False
        return fast_extract.compact("extract_fast", a, quality=True)
    if step == "frame":
        for rows, field in ((a["sections"], "k"), (a["pages"]["sections"], "k"), (a["outline"], "sec")):
            for row in rows:
                row[field] = "0" + row[field]
        a["outline"][0]["krav"] = ["K1", "K3"]
        a["outline"][1]["krav"] = ["K2", "K1", "K4"]
        a["aside"] = [{"id": "K4", "why": "Oklart ansvar"}]
    if step == "posts-1":
        a["posts"][0]["krav"] = ["K1", "K3"]
        a["products"][0]["materialIds"] = ["K3", "K1"]
        a["products"][0]["refs"].append(ref(1) | {"q": "Står inte där"})
    if step == "posts-2":
        a["posts"][0]["krav"] = ["K2", "K1"]
        a["products"][0]["materialIds"] = ["K3"]
    return a


@pytest.fixture(scope="module")
def reading(tmp_path_factory):
    tmp, asked = tmp_path_factory.mktemp("reading"), []
    (tmp / "tender").mkdir()
    for i in (1, 2):
        (tmp / f"tender/Hus {i}.pdf").write_bytes(pdf([ref(i)["q"]]))

    def prepare(step, retry, segment, route, model, body, files):
        asked.append(step)
        if route != "generate":
            return json.dumps({"probabilities": dict.fromkeys(body["questions"], 0.0), "usage": {
                "prompt": 1, "cached": 0, "output": 0, "thoughts": 0}}).encode()
        parts = [{"text": json.dumps(faulty(step, body))}]
        return json.dumps({"candidates": [{"content": {"parts": parts}, "finishReason": "STOP"}],
                           "usageMetadata": {"promptTokenCount": 1, "candidatesTokenCount": 1}}).encode()

    direct = read.Direct(lambda: pytest.fail("asked for money"), prepare, lambda *_: None, lambda: None)
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("ESTIM_DATA", str(tmp / "data"))
        folder = run.main([str(tmp / "tender"), "hus", "--integrated", "--fast", "--quality"], direct=direct)
        bundle = load(folder / "bundle.json")
        told = {f["id"]: f for f in bundle["flags"] if not f["internal"]}
        yield SimpleNamespace(folder=folder, asked=asked, bundle=bundle, told=told)


def test_sections_named_01_hold_the_posts_numbered_1(reading):
    assert [(s["k"], s["name"]) for s in reading.bundle["sections"]] == [("1", "Hus 1"), ("2", "Hus 2")]
    assert [(p["nr"], p["sec"]) for p in reading.bundle["posts"]] == [("1.1", "1"), ("2.1", "2")]


def test_a_requirement_on_two_posts_stays_on_both_and_a_note_names_them(reading):
    assert [k["posts"] for k in reading.bundle["krav"]] == [["1.1", "2.1"], ["2.1"], ["1.1"], []]
    note = reading.told["shared-K1"]
    assert note["posts"] == ["1.1", "2.1"] and "1.1, 2.1" in note["title"] and note["refs"] == [ref(1)]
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
    assert {k: f["posts"] for k, f in reading.told.items() if k.startswith("link-")} == {
        "link-1/P1": ["1.1"], "link-2/P1": ["2.1"]}


def test_a_repaired_reading_asks_each_step_once_and_is_rebuilt_from_its_answers(reading):
    assert len(reading.asked) == len(set(reading.asked))
    assert all((reading.folder / name).read_bytes() == data for name, data in run.rebuild(reading.folder).items())
