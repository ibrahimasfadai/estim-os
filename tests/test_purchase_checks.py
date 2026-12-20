"""Use the final, source-checked products to flag provisional and duplicate purchasing decisions."""
import json
from pathlib import Path

import pytest
import test_fast_scheduler as scheduler
from test_fast_corrections import original
from test_integrated import assert_rebuilt, load, pdf, ref, run

pilot = scheduler.pilot
fast = scheduler.fast


@pytest.mark.parametrize("invalid", [None, "K2", "K3", "K4", "K5"],
                         ids=["shared", "work", "duplicate", "unsourced", "wrong post"])
def test_each_post_offers_only_its_sourced_materials_and_keeps_installation_separate(fast, invalid):
    outlet = dict(ref(2), line=2, endLine=2, q="Leverera 2 uttag")
    frame = dict(ref(2), line=3, endLine=3, q="Leverera 2 ramar")
    (Path(fast["args"][0]) / "Hus 2.pdf").write_bytes(pdf([ref(2)["q"], outlet["q"], frame["q"]]))

    def answer(step, body):
        response = original(step, body)
        if step == "list-1":
            response["krav"].extend([
                {"cat": "material", "text": "Leverera uttag", "refs": [outlet]},
                {"cat": "material", "text": "Lock", "refs": [dict(ref(2), q="99 lock")]},
                {"cat": "material", "text": "Ram", "refs": [frame]},
            ])
        elif step == "frame":
            response["outline"][1]["krav"].extend(["K3", "K4"])
            response["outline"].append(dict(nr="2.2", sec="2", name="Ram", krav=["K5"]))
        elif step == "posts-2":
            post = response["posts"][0]
            post["krav"].extend(["K3", "K4"])
            response["posts"].append(dict(post, nr="2.2", name="Ram", krav=["K5"], refs=[frame]))
            product = response["products"][0]
            product.update(name="Uttag med ram", refs=[outlet, frame], materialIds=["K3", invalid or "K5"])
            if not invalid:
                product["posts"].append("2.2")
        return response

    fast["args"].append("--quality")
    fast["reply"] = answer
    if invalid:
        with pytest.raises(SystemExit, match="stopped"):
            run.main(fast["args"])
        folder = fast["folder"]
        rejected = list((folder / "calls").glob("*-posts-2*.incomplete.json"))
        assert len(rejected) == fast["sent"].count("posts-2") == 2
        assert all(json.loads(load(path)["answer"])["products"][0]["materialIds"] == ["K3", invalid]
                   for path in rejected)
        assert not (folder / "bundle.json").exists()
        return
    folder = run.main(fast["args"])
    for step, expected in [("posts-1", {"1.1": []}), ("posts-2", {"2.1": ["K3"], "2.2": ["K5"]})]:
        assert fast["sent"].count(step) == 1
        ram = json.loads(scheduler.parts(fast, step)[-2]["text"].partition("\n")[2])
        assert ram["eligibleMaterialIds"] == expected
    bundle = load(folder / "bundle.json")
    assert bundle["products"][1]["materialIds"] == ["K3", "K5"]
    assert bundle["qualityReview"]["missingMaterials"] == {"2.1": ["K4"]}
    assert bundle["posts"][0]["q"] == 1
    flag, = [f for f in bundle["flags"] if f["id"] == "supply-1/P1"]
    assert flag["internal"] and flag["posts"] == ["1.1"] and flag["refs"] == [ref(1)]
    assert_rebuilt(folder)


def purchase(fast, change):
    def answer(step, body):
        response = original(step, body)
        if step == "list-1":
            response["krav"][1]["cat"] = "material"
        elif step == "posts-2":
            response["products"][0]["materialIds"] = ["K2"]
            change(response["products"], response["posts"][0])
        return response

    fast["args"].append("--quality")
    fast["reply"] = answer
    folder = run.main(fast["args"])
    assert_rebuilt(folder)
    return load(folder / "bundle.json"), load(folder / "report.json")["integrated"]


@pytest.mark.parametrize("variation", ["same", "other name", "other quantity", "other unit", "other source"])
def test_duplicate_ids_are_kept_and_require_review_even_without_supplier_number(fast, variation):
    def duplicate(products, post):
        copy: dict = dict(products[0], id="P2")
        match variation:
            case "other name":
                copy["name"] = "Annan"
            case "other quantity":
                copy["q"] = 3
            case "other unit":
                copy["unit"] = "m"
            case "other source":
                copy["refs"] = [dict(ref(2), q="2 uttag")]
        products.append(copy)

    bundle, audit = purchase(fast, duplicate)
    assert len(bundle["products"]) == 3
    flags = [f for f in bundle["flags"] if f["id"].startswith("duplicate-purchase-")]
    if variation == "same":
        assert audit["closing"]["duplicate_purchases"] == ["2/P1", "2/P2"]
        assert audit["unresolved"] == ["K2"] and audit["closing"]["missing_materials"] == {"2.1": ["K2"]}
        flag, = flags
        assert flag["internal"] and flag["posts"] == ["2.1"] and flag["refs"] == [ref(2)]
        assert all(i in flag["desc"] for i in ("2/P1", "2/P2"))
    else:
        assert not flags and not audit["closing"]["duplicate_purchases"] and not audit["unresolved"]


@pytest.mark.parametrize("variation", [
    "plain", "late", "own", "same post", "no material", "q differs", "unit differs", "source differs",
    "wrong q", "empty range", "outside range", "blank basis", "missing refs",
])
def test_only_a_supported_purchase_estimate_or_the_identical_post_estimate_documents_an_assumption(fast, variation):
    def assumed(products, post):
        item = products[0]
        item["lvl"] = "A"
        estimate = {"basis": "Två hus", "q": 2, "lo": 1, "hi": 3}
        if variation in ("same post", "no material", "q differs", "unit differs", "source differs"):
            post.update(lvl="A", estimate=estimate)
        elif variation not in ("plain", "late"):
            item["estimate"] = estimate
        match variation:
            case "late":
                item.update(lvl="B", q=6)
            case "no material":
                item["materialIds"] = []
            case "q differs":
                item["q"] = 3
            case "unit differs":
                item["unit"] = "m"
            case "source differs":
                post["qtyRefs"] = [dict(ref(2), q="2 uttag")]
            case "wrong q":
                estimate["q"] = 3
            case "empty range":
                estimate.update(lo=2, hi=2)
            case "outside range":
                estimate["lo"] = 3
            case "blank basis":
                estimate["basis"] = " "
            case "missing refs":
                item["refs"] = []

    bundle, audit = purchase(fast, assumed)
    product = bundle["products"][1]
    assert product["lvl"] == "A" and product["id"] == "2/P1"
    assert audit["closing"]["assumed_purchases"] == ["2/P1"]
    documented = variation in ("own", "same post")
    assert audit["closing"]["undocumented_purchases"] == ([] if documented else ["2/P1"])
    assert bundle["qualityReview"]["assumedPurchases"] == 1
    assert audit["unresolved"] == (["K2"] if variation in ("no material", "missing refs") else [])
    flag, = [f for f in bundle["flags"] if f["id"].startswith("assumed-purchase-")]
    assert flag["internal"] and flag["posts"] == ["2.1"] and flag["refs"] == product["refs"]
    assert "2/P1" in flag["desc"] and ("intervall" in flag["desc"]) == (not documented)
