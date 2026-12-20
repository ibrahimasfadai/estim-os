"""Invented deliveries and replies after source verification. No gateway or model needed."""
import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from test_integrated import assert_rebuilt, pdf, reply  # noqa: E402
from test_integrated import pilot as pilot  # noqa: E402

from eval import quantities  # noqa: E402
from pipeline import check, closing, evidence, integrated, load, run  # noqa: E402


def ref(i: int):
    return {"d": "D1", "p": 1, "line": i, "endLine": i, "q": f"Hus {i} får {i} uttag"}


def delivery(n=2):
    sections = [{"k": str(i), "name": f"Hus {i}"} for i in range(1, n + 1)]
    outline = [{"nr": f"{i}.1", "sec": s["k"], "name": f"Uttag hus {i}", "krav": [f"K{i}"]}
               for i, s in enumerate(sections, 1)]
    posts = [{**o, "q": i, "unit": "st", "t": 2, "lvl": "B", "refs": [ref(i)]} for i, o in enumerate(outline, 1)]
    rows = [{"id": f"K{i}", "text": p["name"], "cat": "arbete", "refs": [ref(i)]} for i, p in enumerate(posts, 1)]
    return {"outline": outline, "sections": sections, "krav": rows, "posts": posts, "aside": [], "tables": [],
            "products": [], "tallies": [], "flags": [], "checklist": []}


def response(issues):
    return {"flags": [{"id": issue["id"], "posts": issue["posts"], "refs": issue["refs"], "kind": "notering",
                       "title": "Kontrollera omfattning", "desc": "Räkna uttagen per hus före beställning."}
                      for issue in issues], "checklist": [], "products": [], "tallies": []}


def test_outline_cannot_stand_in_for_an_omitted_delivery():
    d = delivery()
    d["outline"][0]["krav"] = ["K1", "K2"]
    first = d["posts"][0]
    for keys in (["K1"], ["K1", "K1"], []):
        first["krav"] = keys
        with pytest.raises(ValueError):
            closing.validate_section({"posts": [first]}, d, "1")
    del first["krav"]
    with pytest.raises(ValueError):
        closing.validate_section({"posts": [first]}, d, "1")


PERCENT = {"pctOf": {"secs": ["1"], "label": "Hus 1"}, "q": None, "unit": "%", "lvl": "A", "t": 0.25}


@pytest.mark.parametrize("change", [
    {"lvl": "SP"}, {"pctOf": PERCENT["pctOf"]}, PERCENT | {"q": 2}, PERCENT | {"lvl": "SM"},
    PERCENT | {"estimate": {"lo": 1, "hi": 3, "q": 2, "basis": "Prov"}}, {"q": None, "unit": "%"},
])
def test_inconsistent_calculation_retries_the_section(change):
    d = delivery()
    d["posts"][1].update(change)
    with pytest.raises(ValueError):
        closing.validate_section({"posts": d["posts"][1:]}, d, "2")


def test_final_hours_match_the_app_with_assumptions_options_and_compound_percentages():
    d = delivery(7)
    a, assumed, missing, option, excluded, first, second = d["posts"]
    assumed.update(lvl="A", refs=[], estimate={"lo": 1, "q": 2, "hi": 4, "basis": "Två kök"})
    missing.update(lvl="SM", q=None)
    option.update(option="A", outside=True)
    excluded.update(lvl="EXT")
    first.update(PERCENT, pctOf={"secs": ["1", "2"], "label": "Hus 1–2"})
    second.update(PERCENT, pctOf={"secs": ["2"], "posts": ["6.1"], "label": "Med tillägg"}, t=0.2)
    for p in d["posts"]:
        answer = {"posts": [p], "products": [], "tallies": []}
        integrated.check_section(answer, d, p["sec"])
        closing.validate_section(answer, d, p["sec"])
        d["checklist"].append({"id": p["sec"], "posts": [p["nr"]], "label": p["name"], "state": "med",
                               "note": "Behåll.", "refs": p["refs"]})
    d["checklist"].append({"id": "mix", "posts": [a["nr"], missing["nr"]], "state": "med"})
    d["checklist"].append({"id": "manual", "posts": [a["nr"]], "state": "ingarej"})
    audit = closing.finalize(d, {}, [])
    lines = {"D1": [[[0, i, 80, 1, ref(i)["q"]] for i in range(1, 8)]]}
    intake = {"files": [{"id": "D1", "name": "Hus.pdf", "sha256": "a", "kind": "pdf",
                         "pages": [{"p": 1, "text": "Hus"}]}]}
    bundle, report, _ = check.build(d, intake, lines, "hus", "2026-01-01", {}, {})
    calc = json.loads(subprocess.check_output(
        ["bun", "-e", 'import {computeCalc} from "./app/src/lib/calc.ts";'
         'console.log(JSON.stringify(computeCalc(await Bun.stdin.json(), {})))'],
        input=json.dumps(bundle), text=True, cwd=ROOT))
    assert audit["hours"] == report["hours"] == calc["total"] == 8.6
    assert report["hours_by_lvl"]["A"] == calc["seg"]["A"] == 6.6
    assert calc["stated"] == 2 and calc["outside"] == 8 and calc["missing"] == ["3.1"]
    assert audit["checklist"] == {"3": "saknas", "4": "utanfor", "5": "utanfor", "mix": "saknas"}
    assert [c["state"] for c in bundle["checklist"]] == [
        "med", "med", "saknas", "utanfor", "utanfor", "med", "med", "saknas", "ingarej"]
    assert bundle["checklist"][2]["note"].startswith("Behåll.") and "3.1" in bundle["checklist"][2]["note"]
    assert report["quotes"]["dropped"] == 0


def test_advice_needs_corroboration_and_never_joins_a_chain():
    d = delivery(3)
    advice = {"possibleDuplicates": [["K1", "K2", 0.96], ["K2", "K3", 1.0]]}
    assert closing.conflicts(d, advice) == []
    d["krav"][1]["refs"] = [ref(1), ref(3)]
    assert closing.conflicts(d, {}) == []
    issues = closing.conflicts(d, advice)
    assert [list(i["krav"]) for i in issues] == [["K1", "K2"], ["K2", "K3"]]
    assert [i["refs"] for i in issues] == [[ref(1)], [ref(3)]]
    assert [i["posts"] for i in issues] == [["1.1", "2.1"], ["2.1", "3.1"]]
    d["posts"][1].update(option="A", outside=True)
    assert closing.conflicts(d, advice) == []


def test_general_post_without_a_requirement_can_also_be_priced_twice():
    d = delivery()
    for p in d["posts"]:
        p.update(krav=[], name="Etablering", lvl="A", q=1, unit="h", basis="En etablering")
    [issue] = closing.conflicts(d, {})
    assert "Etablering" in issue["reason"] and issue["posts"] == ["1.1", "2.1"]
    d["posts"][0]["q"] = 2
    assert closing.conflicts(d, {}) == []


def articles(d, units=("st", "st")):
    enr = ref(3) | {"q": "Uttag E 12 345 67"}
    d["products"] = [{"id": f"P{i}", "name": "Uttag", "enr": "12 345 67" if i == 1 else "1234567",
                      "posts": [f"{i}.1"], "unit": unit, "q": i, "lvl": "B", "refs": [ref(i), enr]}
                     for i, unit in enumerate(units, 1)]
    return enr


def test_repeated_purchase_on_one_post_needs_review_without_removing_either_item():
    d = delivery()
    printed = articles(d)
    d["products"][1] = {**d["products"][0], "id": "P2"}
    [issue] = closing.conflicts(d, {})
    assert issue["products"] == ["P1", "P2"] and issue["posts"] == ["1.1"]
    assert issue["refs"] == [printed]
    answer = response([issue])
    closing.validate_resolutions([issue], answer)
    d["flags"].extend(answer["flags"])
    closing.finalize(d, {}, [issue])
    assert d["flags"][0]["internal"] and len(d["products"]) == 2


@pytest.mark.parametrize("level", ["A", "B"])
def test_quantity_downgraded_by_final_checks_also_needs_an_assumption_basis(pilot, level):
    def unsupported(step, body):
        answer = reply(step, body)
        if step == "posts-2":
            answer["posts"][0].update(q=120, lvl=level)
        return answer

    pilot["reply"] = unsupported
    folder = run.main(pilot["args"])
    bundle, report = load(folder / "bundle.json"), load(folder / "report.json")
    post = bundle["posts"][1]
    assert post["lvl"] == "A" and report["hours_by_lvl"]["A"] == 240
    assert report["integrated"]["closing"]["assumptions"] == ["2.1"]
    [flag] = [f for f in bundle["flags"] if f["id"].startswith("basis-")]
    assert flag["internal"] and flag["posts"] == ["2.1"] and flag["refs"] == post["refs"]
    assert report["flags"] == len(bundle["flags"])
    assert_rebuilt(folder)


def test_repeated_obligation_and_article_remain_separate_pending_review():
    d = delivery()
    d["krav"][1].update(text=d["krav"][0]["text"], refs=[ref(1)])
    d["posts"][1].update(q=1, name=d["posts"][0]["name"], refs=[ref(1)])
    enr = articles(d)
    d["products"][1]["q"] = 1
    original = deepcopy(d)
    issues = closing.conflicts(d, {"possibleDuplicates": [["K1", "K2", 0.96]]})
    assert len(issues) == 2 and issues[0]["products"] == ["P1", "P2"]
    assert issues[1]["krav"] == {r["id"]: r["text"] for r in d["krav"]}
    assert [i["refs"] for i in issues] == [[enr], [ref(1)]]
    assert issues == closing.conflicts(d, {})
    answer = response(issues)
    closing.validate_resolutions(issues, answer)
    assert all("internal" not in flag for flag in answer["flags"])
    d["flags"].extend(answer["flags"])
    audit = closing.finalize(d, {}, issues)
    assert len(audit["review"]) == 2 and audit["hours"] == 4
    for issue, flag in zip(issues, d["flags"], strict=True):
        assert flag["internal"] is True
        assert flag["title"].startswith(issue["reason"]) and flag["posts"] == ["1.1", "2.1"]
    assert all(d[k] == original[k] for k in original if k != "flags")


def test_only_verified_product_numbers_identify_an_article():
    d = delivery()
    enr = articles(d, ("st", "m"))
    [issue] = closing.conflicts(d, {})
    assert "enheter" in issue["reason"] and issue["refs"] == [enr]
    d["products"][0]["refs"] = [enr | {"q": "Antal 12 st, längd 345 m, grupp 67"}]
    assert closing.conflicts(d, {}) == []
    assert d["products"][0]["enr"] == "12 345 67"


def test_clipped_product_label_cannot_start_a_conflict_or_supply_its_evidence():
    d = delivery()
    printed = articles(d)
    cropped = ref(1) | {"q": "1234567"}
    lines = {"D1": [[[0, 0, 1, 1, text] for text in ("Typ L1234567", ref(2)["q"], printed["q"])]]}
    d["products"][0]["refs"] = [cropped]
    assert closing.conflicts(d, {}, lines) == []
    d["products"][0]["refs"].append(printed)
    [issue] = closing.conflicts(d, {}, lines)
    assert issue["refs"] == [printed]


def test_same_line_different_tallies_needs_a_keyed_disposition_for_every_reason():
    d = delivery()
    d["flags"] = [{"id": "closing-1"}]
    d["tallies"] = [{"what": what, "n": i, "posts": [f"{i}.1"], "src": ref(1)}
                    for what in ("Vägguttag", "Takuttag") for i in (1, 2)]
    d["tallies"].append({"what": "Takuttag", "n": 3, "posts": ["2.1"], "src": None})
    issues = closing.conflicts(d, {})
    assert [i["id"] for i in issues] == ["closing-2", "closing-3"]
    assert all(i["posts"] == ["1.1", "2.1"] and i["refs"] == [ref(1)] for i in issues)
    answer = response(issues)
    answer["flags"].reverse()
    closing.validate_resolutions(issues, answer)
    for bad in ({"id": "closing-2"}, {"id": "F"}, {"desc": " "}, {"title": ""}, {"posts": []}, {"posts": ["1.1"]},
                {"refs": []}, {"refs": [ref(2)]}, {"kind": "motstrid"}):
        wrong = deepcopy(answer)
        wrong["flags"][0].update(bad)
        with pytest.raises(ValueError):
            closing.validate_resolutions(issues, wrong)
    answer["flags"].pop()
    with pytest.raises(ValueError):
        closing.validate_resolutions(issues, answer)
    answer.update(flags=[], checklist=[{"id": "C2", "posts": [], "label": "Övrigt", "refs": [ref(2)]}])
    with pytest.raises(ValueError):
        closing.validate_resolutions(issues, answer)


@pytest.mark.parametrize("change", [{"q": 30}, {"unit": "m"}, {"lvl": "B"}, {"lvl": "R"},
                                    {"estimate": {"q": 10, "lo": 0, "hi": 20, "basis": "S1"}}])
def test_shared_assumption_disagreement_is_reviewed_without_replacing_either_quantity(change):
    d = delivery()
    for p in d["posts"]:
        p.update(lvl="A", q=10, basis="S1")
    row = {"id": "S1", "posts": ["1.1", "2.1"], "refs": [], "lvl": "A",
           "cells": {"what": "Uttag", "value": 10, "unit": "st", "basis": "Uppskattat", "lo": 8, "hi": 12}}
    d["tables"] = [{"id": "shared", "rows": [row]}]
    assert closing.conflicts(d, {}) == []
    d["posts"][1].update(change)
    before = deepcopy(d)
    [issue] = closing.conflicts(d, {})
    assert issue["shared"] == "S1" and issue["posts"] == row["posts"] and issue["refs"] == [ref(1), ref(2)]
    assert before == d


def test_stated_shared_quantity_needs_no_estimate_but_incomplete_assumptions_get_review():
    d = delivery()
    d["posts"][0]["basis"] = "S1"
    row = {"id": "S1", "posts": ["1.1"], "refs": [ref(1)], "lvl": "B", "cells": {"value": 1, "unit": "st"}}
    d["tables"] = [{"id": "schedule", "rows": [{"id": "S1"}]}, {"id": "shared", "rows": [row]}]
    assert closing.conflicts(d, {}) == []
    row["refs"] = []
    assert closing.conflicts(d, {})[0]["shared"] == "S1"
    row["lvl"] = "A"
    d["posts"][0]["lvl"] = "A"
    assert closing.conflicts(d, {})[0]["refs"] == [ref(1)]
    row["cells"] = {"unit": "st", "basis": "Prov", "lo": 1, "hi": 2}
    assert closing.conflicts(d, {})[0]["shared"] == "S1"


def test_unassigned_pricing_disagreement_is_visible_with_its_source():
    d = delivery()
    d["flags"] = [{"id": "price-K3"}]
    d["krav"].append({"id": "K3", "text": "Uttag i källare", "cat": "ritningsnot", "refs": [ref(3)]})
    d["krav"].append({"id": "K4", "text": "Belysning", "cat": "annans", "refs": [ref(4)]})
    d["aside"] = [{"id": "K4", "why": "Levereras av annan"}]
    advice = {"priceReview": ["K1", "K3", "K4"]}
    assert closing.conflicts(d, advice) == []
    audit = closing.finalize(d, advice, [])
    assert audit["price_review"] == ["K3"]
    original, flag = d["flags"]
    assert original["id"] == "price-K3" and flag["id"] != original["id"]
    assert "internal" not in original and flag["internal"] is True
    assert "K3" in flag["title"] and "Uttag i källare" in flag["desc"]
    assert flag["posts"] == [] and flag["refs"] == [ref(3)]


def test_omitted_work_and_material_are_open_even_when_advice_did_not_dispute_them():
    d = delivery()
    for i, cat in enumerate(("arbete", "material", "annans", "material"), 3):
        d["krav"].append(dict(id=f"K{i}", text=f"Krav {i}", cat=cat, refs=[ref(i)]))
    d["aside"] = [dict(id="K6", why="Annans leverans")]
    audit = closing.finalize(d, {"priceReview": ["K4"]}, [], quality=True)
    assert audit["price_review"] == ["K3", "K4"]
    assert [(f["posts"], f["refs"]) for f in d["flags"]] == [([], [ref(3)]), ([], [ref(4)])]


def test_unrelated_note_retries_only_reconciliation_and_preserves_both_sources(pilot):
    def replies(step, request):
        if step == "reconcile":
            parts = request["contents"][0]["parts"]
            issues = json.loads(next(p["text"].split("\n", 1)[1] for p in parts
                                     if p.get("text", "").startswith("KONFLIKTER\n")))
            answer = response(issues)
            if pilot["sent"].count(step) == 1:
                answer["flags"][0].update(posts=[], refs=issues[0]["refs"][-1:], desc="Annat hus")
            return answer
        answer = reply(step, request)
        if step == "list-1":
            answer["krav"][1]["text"] = answer["krav"][0]["text"]
        return answer

    pilot["reply"] = replies
    folder = run.main(pilot["args"])
    assert pilot["sent"].count("reconcile") == 2 and pilot["sent"].count("posts-2") == 1
    [rejected] = (folder / "calls").glob("*-reconcile.incomplete.json")
    assert json.loads(load(rejected)["answer"])["flags"][0]["posts"] == []
    [issue] = load(folder / "report.json")["integrated"]["closing"]["review"]
    bundle = load(folder / "bundle.json")
    [flag] = bundle["flags"]
    assert flag["id"] == issue["id"] and flag["posts"] == ["1.1", "2.1"]
    assert flag["refs"] == [k["refs"][0] for k in bundle["krav"]]
    assert_rebuilt(folder)


def test_distinct_posts_in_one_section_need_the_same_checks():
    d = delivery()
    d["posts"][1].update(nr="1.2", sec="1", q=1)
    d["krav"][1].update(text=d["krav"][0]["text"], refs=[ref(1)])
    articles(d)
    d["products"][1]["posts"] = ["1.2"]
    d["tallies"] = [{"what": "Uttag", "n": i, "src": ref(1), "posts": [f"1.{i}"]} for i in (1, 2)]
    before = deepcopy(d)
    count, product, duplicate = closing.conflicts(d, {})
    assert "antal" in count["reason"] and "products" in product and "krav" in duplicate
    assert all(i["posts"] == ["1.1", "1.2"] for i in (count, product, duplicate))
    assert d == before


def test_shared_assumptions_check_both_links_and_keep_the_range_in_one_place():
    d = delivery()
    row = {"id": "S1", "posts": ["1.1"], "refs": [], "lvl": "A",
           "cells": {"what": "Uttag", "value": 10, "unit": "st", "basis": "Två per rum", "lo": 8, "hi": 12}}
    d["tables"] = [{"id": "shared", "rows": [row]}]
    for p in d["posts"]:
        p.update(lvl="A", q=10, basis="S1")
    [issue] = closing.conflicts(d, {})
    assert issue["posts"] == ["1.1", "2.1"]
    row["posts"].append("2.1")
    assert closing.conflicts(d, {}) == []
    assert closing.finalize(deepcopy(d), {}, [])["assumptions"] == []
    d["posts"][1].update(basis="S2")
    assert closing.conflicts(d, {})[0]["shared"] == "S1"
    d["posts"][1].update(basis="S1")
    row["lvl"] = "SP"
    assert closing.conflicts(d, {})[0]["shared"] == "S1"


def test_incomplete_assumptions_retain_hours_and_get_internal_flags():
    d = delivery(4)
    for p in d["posts"]:
        p.update(lvl="A", refs=[])
    d["posts"][0].update(q=120)
    d["posts"][1].update(basis="Två per rum")
    d["posts"][2].update(estimate={"q": 3, "lo": 1, "hi": 4, "basis": " "})
    d["posts"][3].update(estimate={"q": 4, "lo": 2, "hi": 6, "basis": "Två per rum"})
    audit = closing.finalize(d, {}, [])
    assert audit["hours"] == 258 and audit["assumptions"] == ["1.1", "2.1", "3.1"]
    assert [f["posts"] for f in d["flags"] if f.get("internal")] == [["1.1"], ["2.1"], ["3.1"]]
    assert d["flags"][0]["refs"] == d["krav"][0]["refs"]


def test_point_value_repeated_as_both_limits_needs_review_but_an_explained_rate_needs_no_quantity():
    d = delivery()
    d["posts"][0].update(lvl="A", estimate={"q": 1, "lo": 1, "hi": 1, "basis": "Ett besök"})
    d["posts"][1].update(PERCENT, basis="Samordning med hyresgästerna")
    assert closing.finalize(d, {}, [])["assumptions"] == ["1.1"]


@pytest.mark.parametrize(("change", "reason"), [
    ({"q": None, "lvl": "SM"}, "missing"), ({"lvl": "EXT"}, "outside"),
    ({"option": "A", "outside": True}, "outside"), ({"t": 0}, "zero"), ({"q": 0}, "zero"),
])
def test_unavailable_bases_propagate_to_chained_percentages_and_dispositions(change, reason):
    d = delivery(3)
    d["posts"][0].update(change)
    d["posts"][1].update(PERCENT, basis="Tillägg")
    d["posts"][2].update(PERCENT, basis="Tillägg", pctOf={"posts": ["2.1"], "label": "Nästa"})
    d["checklist"] = [{"id": p["sec"], "posts": [p["nr"]], "state": "med"} for p in d["posts"]]
    audit = closing.finalize(d, {}, [])
    assert audit["unavailable"] == {"1.1": reason, "2.1": "base", "3.1": "base"}
    assert [c["state"] for c in d["checklist"]] == ["utanfor" if reason == "outside" else "saknas", "saknas", "saknas"]
    check.take(d["krav"], d["posts"], d["outline"], d["aside"])
    assert integrated.dispositions(d)["unresolved"] == ["K1", "K2", "K3"]
    assert integrated.dispositions(d)["quantified"] == []


def test_partial_section_keeps_calculated_hours_but_options_are_not_required():
    d = delivery(3)
    d["posts"][1].update(nr="1.2", sec="1", outside=True)
    d["posts"][2].update(PERCENT)
    assert closing.unavailable(d) == {"1.2": "outside"}
    d["posts"][1].update(outside=False, q=None, lvl="SM")
    audit = closing.finalize(d, {}, [])
    assert audit["hours"] == 2.5 and audit["unavailable"] == {"1.2": "missing", "3.1": "base"}


def test_missing_purchase_and_extraction_count_reach_review_without_new_requests(pilot):
    def replies(step, request):
        answer = reply(step, request)
        if step == "list-1":
            answer["krav"][0]["cat"] = "material"
            answer["tallies"] = [reply("posts-1", request)["tallies"][0] | {"posts": []}]
        if step.startswith("posts-"):
            answer.update(products=[], tallies=[])
        return answer

    pilot["reply"] = replies
    folder = run.main(pilot["args"])
    audit = load(folder / "report.json")["integrated"]
    bundle = load(folder / "bundle.json")
    assert "reconcile" not in pilot["sent"]
    assert audit["unresolved"] == ["K1"] and audit["quantified"] == ["K2"]
    assert audit["closing"]["unavailable"] == {"1.1": "purchase"}
    assert audit["closing"]["unresolved_tallies"] == [1]
    assert bundle["checklist"][0]["state"] == "saknas"
    assert len(bundle["flags"]) == 2
    assert all(f["internal"] and f["refs"] == bundle["krav"][0]["refs"] for f in bundle["flags"])
    assert_rebuilt(folder)


def test_combined_purchase_and_repeated_tally_evidence():
    d = delivery()
    for row in d["krav"]:
        row["cat"] = "material"
    d["products"] = [{"q": 3, "posts": ["1.1", "2.1"]}]
    t = {"what": "Uttag", "n": 1, "src": ref(1), "refs": [ref(1)], "posts": [], "how": "Läst"}
    d["tallies"] = [t | {"posts": ["1.1"]}]
    audit = closing.finalize(d, {}, [], [t, t, t | {"n": 2}])
    assert audit["unresolved_tallies"] == [2, 3] and audit["unavailable"] == {}
    check.take(d["krav"], d["posts"], d["outline"], d["aside"])
    assert integrated.dispositions(d)["quantified"] == ["K1", "K2"]
    d["products"][0]["q"] = None
    assert integrated.dispositions(d)["unresolved"] == ["K1", "K2"]


def material_delivery():
    d = delivery()
    d["posts"][1].update(PERCENT, basis="Samordning")
    d["checklist"] = [{"id": "delivery", "state": "med", "posts": ["1.1"]}]
    for i in range(3, 8):
        key = f"K{i}"
        d["krav"].append({"id": key, "text": f"Uttag {i}", "cat": "material", "refs": [ref(i)]})
        d["posts"][0]["krav"].append(key)
        d["products"].append({"id": str(i), "name": f"Uttag {i}", "code": str(i), "unit": "st", "q": i,
                              "lvl": "B", "posts": ["1.1"], "materialIds": [key], "refs": [ref(i)]})
    return d


def test_quality_requires_individual_material_links_and_keeps_hours_and_percentage_dependencies():
    d = material_delivery()
    audit = closing.finalize(deepcopy(d), {}, [], quality=True)
    assert audit["missing_materials"] == audit["unavailable"] == {}
    del d["products"][2]
    legacy = closing.finalize(deepcopy(d), {}, [])
    assert legacy["unavailable"] == {} and "missing_materials" not in legacy
    result = closing.finalize(d, {}, [], quality=True)
    assert result["hours"] == audit["hours"] == legacy["hours"] == 2.5
    assert result["unavailable"] == {"1.1": "purchase", "2.1": "base"}
    assert result["missing_materials"] == {"1.1": ["K5"]}
    assert d["checklist"][0]["state"] == "saknas"
    [purchase] = [f for f in d["flags"] if f["posts"] == ["1.1"]]
    assert "K5" in purchase["desc"] and purchase["refs"] == [ref(5)]
    check.take(d["krav"], d["posts"], d["outline"], d["aside"])
    audit = {**integrated.dispositions(d, quality=True), "closing": result, "tally_plan": {"observations": []}}
    closing.review_quality(d, audit)
    assert audit["unresolved"] == [r["id"] for r in d["krav"]]
    review = run.quality_review(d, audit)
    assert review == {"unresolved": {k: "base" if k == "K2" else "purchase" for k in audit["unresolved"]},
                      "missingMaterials": {"1.1": ["K5"]}, "unresolvedTallies": 0, "undocumentedAssumptions": 0,
                      "assumedPurchases": 0}


@pytest.mark.parametrize("change", [{"q": None, "lvl": "SM"}, {"q": 0}, {"refs": []}, {"materialIds": []}])
def test_quality_unknown_unlinked_or_unsupported_purchase_does_not_confirm_material(change):
    d = material_delivery()
    d["products"][0].update(change)
    d["krav"][3]["refs"] = []
    assert closing.finalize(d, {}, [], quality=True)["missing_materials"] == {"1.1": ["K3", "K4"]}


def test_unverified_material_never_inherits_a_neighbouring_installation_quote():
    d = material_delivery()
    d["krav"][2]["refs"] = []
    assert closing.finalize(d, {}, [], quality=True)["missing_materials"] == {"1.1": ["K3"]}
    [purchase] = [f for f in d["flags"] if f["posts"] == ["1.1"]]
    assert purchase["refs"] == [] and purchase["internal"] and "K3" in purchase["desc"]


def test_a_longer_purchase_quote_must_include_the_material_clause_at_its_checked_position():
    d = material_delivery()
    d["products"][0]["materialIds"].append("K4")
    del d["products"][1]
    source = dict(ref(3), endLine=4, q=ref(3)["q"] + "\n" + ref(4)["q"])
    d["products"][0]["refs"] = [source]
    assert closing.unavailable(d, quality=True) == {}
    source["q"] = ref(3)["q"] + "\n" + ref(3)["q"]
    assert closing.finalize(deepcopy(d), {}, [], quality=True)["missing_materials"] == {"1.1": ["K4"]}
    source.update(line=2, endLine=3, q=ref(3)["q"] + "\n" + ref(4)["q"])
    assert closing.finalize(deepcopy(d), {}, [], quality=True)["missing_materials"] == {"1.1": ["K3", "K4"]}


def review_material_delivery(d):
    result = closing.finalize(d, {}, [], quality=True)
    check.take(d["krav"], d["posts"], d["outline"], d["aside"])
    closing.review_quality(d, {"closing": result, "tally_plan": {"observations": []}})
    assert result["missing_materials"] == quantities.missing_materials(d)
    assert quantities.supply_reviews(d, {})
    return result


@pytest.mark.parametrize(("case", "missing"), [
    ("heading and outlet", ["K4"]), ("indistinguishable", ["K3", "K4"]),
    ("both clauses", []), ("longer across lines", []),
])
def test_shared_heading_cannot_prove_two_materials(case, missing):
    d = material_delivery()
    heading = dict(ref(8), q="Rum 8")
    outlet, cover = dict(ref(3), q="Leverera uttag"), dict(ref(4), q="Leverera lock")
    d["krav"][2]["refs"] = [heading, outlet]
    d["krav"][3]["refs"] = [heading, cover] if case != "indistinguishable" else [heading, outlet]
    refs = [heading, outlet]
    if case == "both clauses":
        refs.append(cover)
    if case == "longer across lines":
        refs = [dict(outlet, endLine=4, q=outlet["q"] + "\n" + cover["q"])]
    d["products"][0].update(materialIds=["K3", "K4"], refs=refs)
    del d["products"][1]
    assert review_material_delivery(d)["missing_materials"] == ({"1.1": missing} if missing else {})
    assert any(f["id"] == "supply-3" for f in d["flags"]) == bool(missing)


def test_a_longer_same_line_quote_can_change_who_supplies_the_material():
    d = material_delivery()
    clause = dict(ref(3), q="Leverera uttag")
    article = dict(clause, q="Beställarens ansvar – Leverera uttag")
    pages = [[[0, 0, 1, 1, text] for text in ("Hus", "Rum", article["q"])]]
    for source in (clause, article):
        assert check.anchored(source, pages, keep_mask=True)
    d["krav"][2]["refs"] = [clause]
    d["products"][0]["refs"] = [article]
    assert review_material_delivery(d)["missing_materials"] == {"1.1": ["K3"]}


def test_an_indistinguishable_material_stays_open_even_if_the_purchase_claims_only_one_id():
    d = material_delivery()
    d["krav"][3]["refs"] = [ref(3)]
    del d["products"][1]
    assert review_material_delivery(d)["missing_materials"] == {"1.1": ["K3", "K4"]}


def test_duplicate_purchases_cannot_verify_one_another_or_skip_supply_review():
    d = material_delivery()
    d["products"].append(dict(d["products"][0], id="copy"))
    assert review_material_delivery(d)["missing_materials"] == {"1.1": ["K3"]}
    d["flags"] = [f for f in d["flags"] if f["id"] != "supply-copy"]
    assert not quantities.supply_reviews(d, {})


@pytest.mark.parametrize(("line", "duplicates"), [(3, ["3", "copy"]), (8, [])])
def test_repeating_the_same_citation_cannot_hide_a_duplicate_purchase(line, duplicates):
    d = material_delivery()
    extra = dict(ref(3), line=line, endLine=line)
    d["products"].append(dict(d["products"][0], id="copy", refs=[ref(3), extra]))
    result = review_material_delivery(d)
    assert result["duplicate_purchases"] == quantities.purchase_evidence(d)["duplicate_purchases"] == duplicates
    assert result["missing_materials"] == ({"1.1": ["K3"]} if duplicates else {})
    assert any(f["id"] == "duplicate-purchase-3" for f in d["flags"]) == bool(duplicates)
    assert d["products"][-1]["refs"] == [ref(3), extra]


@pytest.mark.parametrize("second_purchase", [False, True])
def test_installation_only_cannot_document_a_purchase_even_if_another_product_covers_it(second_purchase):
    d = material_delivery()
    d["posts"][0].update(lvl="A", estimate={"lo": 0, "q": 1, "hi": 2, "basis": "Ett montage per rum"})
    product = d["products"][0]
    if second_purchase:
        d["products"].append(dict(product, id="other"))
    product.update(lvl="A", q=1, refs=[ref(1)])
    result = review_material_delivery(d)
    assert result["missing_materials"] == ({} if second_purchase else {"1.1": ["K3"]})
    assessed = quantities.purchase_evidence(d)
    assert result["undocumented_purchases"] == assessed["undocumented_purchases"] == ["3"]
    flag, = [f for f in d["flags"] if f["id"] == "supply-3"]
    d["flags"].remove(flag)
    assert not quantities.supply_reviews(d, {})


def test_quality_material_links_allow_multiple_articles_and_shared_purchases_but_no_foreign_ids():
    d = material_delivery()
    items = d["products"]
    items[0]["materialIds"].append("K4")
    answer = {"products": items, "posts": d["posts"][:1], "tallies": []}
    material = {r["id"] for r in d["krav"] if r["cat"] == "material"}
    closing.validate_section(answer, d, "1", material_ids=material)
    assert closing.unavailable(d, quality=True) == {}
    del items[1]
    # A second ID on the same purchase cannot stand in for the second article's evidence.
    assert closing.finalize(deepcopy(d), {}, [], quality=True)["missing_materials"] == {"1.1": ["K4"]}
    items[0]["refs"].append(ref(4))
    assert closing.unavailable(d, quality=True) == {}
    for invalid in ("K1", "K2", "K3", "K9"):
        items[0]["materialIds"].append(invalid)
        with pytest.raises(ValueError):
            closing.validate_section(answer, d, "1", material_ids=material | {"K9"})
        items[0]["materialIds"].pop()
    d["posts"][0].update(outside=True)
    items.clear()
    assert closing.finalize(d, {}, [], quality=True)["missing_materials"] == {}
    assert closing.unavailable(d, quality=True) == {"1.1": "outside", "2.1": "base"}


def test_quality_schema_declares_material_ids_per_product_without_changing_legacy_or_review_answers():
    from pipeline.operations import shape

    answer = {"products": material_delivery()["products"], "posts": [], "tallies": []}
    spec = evidence.schema("posts", quality=True)
    shape(answer, spec)
    for p in answer["products"]:
        del p["materialIds"]
    with pytest.raises(ValueError):
        shape(answer, spec)
    shape(answer, evidence.schema("posts"))
    assert evidence.schema("reconcile", quality=True) == evidence.schema("reconcile")


def test_two_occurrences_can_share_a_line_but_not_the_same_characters():
    lines = {"D1": [[[0, 0, 1, 1, "Hus 1 får 1 uttag. Hus 2 får 2 uttag."]]]}
    flag = {"kind": "motstrid", "refs": [ref(1), ref(1) | {"q": "1 uttag"}]}
    with pytest.raises(ValueError):
        closing.validate_contradictions([flag], lines)
    flag["refs"][1] = ref(1) | {"q": ref(2)["q"]}
    closing.validate_contradictions([flag], lines)
    closing.validate_contradictions([{"kind": "motstrid", "refs": [ref(1), other]}
                                    for other in (ref(2), ref(1) | {"p": 2}, ref(1) | {"d": "D2"})], None)
    for task in ("review", "reconcile"):
        assert "internal" not in evidence.schema(task)["properties"]["flags"]["items"]["properties"]


def test_masked_quotes_compare_offsets_in_the_same_view():
    lines = {"D1": [[[0, 0, 1, 1, "Kabel 125 kr. Montage 150 kr."]]]}
    cable = ref(1) | {"q": "Kabel [belopp maskerat] kr"}
    flag = {"kind": "motstrid", "refs": [cable, ref(1) | {"q": "Kabel [belopp maskerat]"}]}
    with pytest.raises(ValueError):
        closing.validate_contradictions([flag], lines)
    flag["refs"][1]["q"] = "Montage [belopp maskerat] kr"
    closing.validate_contradictions([flag, flag | {"refs": flag["refs"][::-1]}], lines)


@pytest.mark.parametrize("step", ["review", "reconcile"])
def test_overlapping_sources_are_refused_in_both_reviews(pilot, step):
    def replies(name, request):
        if name == "reconcile":
            return {"flags": [flag], "products": [], "tallies": [], "checklist": []}
        answer = reply(name, request)
        if name == "list-1":
            source = answer["krav"][0]["refs"][0]
            other = source | {"q": "1 uttag"}
            flag["refs"] = [source, other]
            answer["krav"][1].update(refs=[other])
            if step == "reconcile":
                answer["krav"][1].update(text=answer["krav"][0]["text"])
        if name == "review" and step == "review":
            answer["flags"] = [flag]
        return answer

    flag = {"id": "closing-1", "title": "Olika antal", "desc": "Jämför", "kind": "motstrid", "posts": ["1.1", "2.1"]}
    pilot["reply"] = replies
    with pytest.raises(SystemExit):
        run.main(pilot["args"])
    records = list((pilot["folder"] / "calls").glob(f"*-{step}*.incomplete.json"))
    assert len(records) == 2
    for record in records:
        failed = load(record)
        assert failed["invalid"] and json.loads(failed["answer"])["flags"] == [flag]
    assert not (pilot["folder"] / "bundle.json").exists()


def test_reconcile_requires_exact_masked_issue_and_restores_only_in_bundle(pilot):
    text = "Uttag kabel 125 kr"
    (Path(pilot["args"][0]) / "Hus 1.pdf").write_bytes(pdf(["Installera 1 uttag", text]))

    def replies(step, request):
        if step == "reconcile":
            part = next(p["text"] for p in request["contents"][0]["parts"]
                        if p.get("text", "").startswith("KONFLIKTER\n"))
            answer = response(json.loads(part.partition("\n")[2]))
            source = answer["flags"][0]["refs"][0]
            assert source["q"] == "Uttag kabel [belopp maskerat] kr"
            if pilot["sent"].count(step) == 1:
                source["q"] = text
            return answer
        answer = reply(step, request)
        if step == "list-1":
            refs = answer["krav"][0]["refs"]
            refs.insert(0, refs[0] | {"q": text, "line": 2, "endLine": 2})
            answer["krav"][1]["text"] = answer["krav"][0]["text"]
        return answer

    pilot["reply"] = replies
    folder = run.main(pilot["args"])
    assert pilot["sent"].count("reconcile") == 2
    [flag] = load(folder / "bundle.json")["flags"]
    assert flag["internal"] and flag["refs"][0]["q"] == text
    assert_rebuilt(folder)
