"""Use the final, source-checked products to flag provisional and duplicate purchasing decisions."""
import pytest
import test_fast_scheduler as scheduler
from test_fast_corrections import original
from test_integrated import load, ref, run

pilot = scheduler.pilot
fast = scheduler.fast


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
    assert all((folder / k).read_bytes() == v for k, v in run.rebuild(folder).items())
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
    "plain", "late", "own", "same post", "q differs", "unit differs", "source differs",
    "wrong q", "empty range", "outside range", "blank basis", "missing refs",
])
def test_only_a_supported_purchase_estimate_or_the_identical_post_estimate_documents_an_assumption(fast, variation):
    def assumed(products, post):
        item = products[0]
        item["lvl"] = "A"
        estimate = {"basis": "Två hus", "q": 2, "lo": 1, "hi": 3}
        if variation in ("same post", "q differs", "unit differs", "source differs"):
            post.update(lvl="A", estimate=estimate)
        elif variation not in ("plain", "late"):
            item["estimate"] = estimate
        match variation:
            case "late":
                item.update(lvl="B", q=6)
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
    assert audit["unresolved"] == (["K2"] if variation == "missing refs" else [])
    flag, = [f for f in bundle["flags"] if f["id"].startswith("assumed-purchase-")]
    assert flag["internal"] and flag["posts"] == ["2.1"] and flag["refs"] == product["refs"]
    assert "2/P1" in flag["desc"] and ("intervall" in flag["desc"]) == (not documented)
