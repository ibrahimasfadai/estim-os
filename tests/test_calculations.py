"""Invented quantities through the real intake, final checks and offline reconstruction."""
from pathlib import Path

import pytest
import test_fast_scheduler as scheduler
from test_fast_corrections import original
from test_integrated import load, pdf, run
from test_quantity_routing import target

from pipeline import calculations, check

pilot = scheduler.pilot
fast = scheduler.fast
NR = "1.1"
OVERLAPS = ("another charge", "fallback", "spanning", "spanning fallback")


def group(fast, case):
    printed = ["Rum A: Installera 3 st uttag P1.", "Rum B: Installera 5 st uttag P1."]
    amounts = [3, 5]
    proposed = 9 if case == "wrong" else 8
    if case in ("check", "conflict", "wrong"):
        total = 9 if case == "conflict" else 8
        printed.append(f"Rum A Rum B: Installera {total} st uttag P1.")
        amounts.append(total)
    specs: list[dict] = [dict(index=i, role="check" if i == 3 else "add", action="Installera", item="uttag",
                              spec="P1", unit="st", location=location)
                         for i, location in enumerate(("Rum A", "Rum B", "Rum A Rum B"), 1)]
    supply = []
    match case:
        case "spec" | "item" | "unit" | "action" | "location":
            value = {"spec": "P2", "item": "givare", "unit": "m", "action": "Leverera", "location": "Rum A"}[case]
            old, new = ("5 st", "5 m") if case == "unit" else (specs[1][case], value)
            printed[1] = printed[1].replace(old, new)
            specs[1][case] = value
        case "repeat":
            printed[1], amounts[1], specs[1]["location"] = printed[0], 3, "Rum A"
        case "leading zero" | "prefixed zero":
            prefix = "A" if case == "prefixed zero" else ""
            for i, suffix in enumerate(("01", "1")):
                place = f"Rum {prefix}{suffix}"
                printed[i] = printed[i].replace(specs[i]["location"], place)
                specs[i]["location"] = place
        case "extra source":
            supply = ["Arbetet utfors av annan entreprenor."]
        case "separate guide" | "partial guide":
            supply = ["Angivna antal ska verifieras."]
        case "changed":
            printed[1] = printed[1].replace("5 st", "15 st")
        case "qualifier":
            printed[1] += " Av annan."
        case "other" | "open":
            specs[1]["role"] = case
        case "swapped":
            specs[0]["index"], specs[1]["index"] = 2, 1
        case "sm":
            proposed = None
        case "stated purchase" | "borrowed purchase" | "customer purchase":
            proposed, amounts = 12, [8, 4]
            printed = ["Rum A: Installera 8 st uttag P1.", "Rum B: Installera 4 st uttag P1."]
            if case == "stated purchase":
                supply = ["EE levererar 8 st uttag P1. Kunden levererar 4 st uttag P1."]
            if case == "customer purchase":
                supply = ["Kunden levererar 8 st uttag P1."]
    (Path(fast["args"][0]) / "Hus 1.pdf").write_bytes(pdf(["Installera 1 uttag", *printed, *supply]))
    refs: list[dict] = [dict(d="D1", p=1, line=i, endLine=i, q=text) for i, text in enumerate(printed, 2)]
    if case == "qualifier":
        refs[1]["q"] = refs[1]["q"].removesuffix(" Av annan.")
    if case == "duplicate":
        refs[1], amounts[1] = refs[0], 3
    observations: list[dict] = [
        dict(what=specs[i]["item"] + " " + specs[i]["location"], n=n, src=r, refs=[r],
             how="Angivet per plats" if i < 2 else "Kontrollsumma", posts=[], guide=None)
        for i, (n, r) in enumerate(zip(amounts, refs, strict=True))]
    if case == "guide":
        observations[1]["guide"] = refs[1]
    if case in ("separate guide", "partial guide"):
        observations[1]["guide"] = dict(d="D1", p=1, line=4, endLine=4, q=supply[0])
    if case == "extra source":
        for observation in observations:
            observation["refs"].append(dict(d="D1", p=1, line=4, endLine=4, q=supply[0]))
    if case == "duplicate":
        observations[1] = observations[0]

    def answer(step, body):
        result = original(step, body)
        invalid = dict(refs[1], q="Saknas i underlaget")
        if step == "list-1":
            result["tallies"] = observations
            if case == "lost guide":
                result["tallies"] = [observations[0], dict(observations[1], guide=invalid)]
            result["krav"][0].update(text="Installera uttag P1", refs=refs)
        if step == "frame":
            result["outline"][0]["name"] = "Installera uttag P1"
            result["tallyPlan"] = [target(*range(1, len(observations) + 1), posts=[NR])]
            if case in OVERLAPS:
                result["outline"].append(dict(name="Installera", nr="1.2", sec="1", krav=[]))
        if step == "review":
            result["checklist"][0]["refs"][0] = refs[0]
        if step == "posts-1":
            post = result["posts"][0]
            post.update(name="Installera uttag P1", q=proposed, lvl="R", refs=refs, qtyRefs=refs)
            result["products"] = []
            entries: list[dict] = [dict(t, posts=[NR], part=specs[i]) for i, t in enumerate(observations)]
            result["tallies"] = entries
            match case:
                case "lost reference":
                    entries[1]["refs"] = [refs[1], invalid]
                case "partial":
                    del entries[0]["part"]
                case "partial guide":
                    del entries[1]["part"]
                case "untyped":
                    for t in entries:
                        del t["part"]
                case "omitted":
                    entries.pop()
                case "assumed":
                    post.update(lvl="A", estimate={"q": 8, "basis": "Enligt skiss", "lo": 6, "hi": 10})
                case "outside":
                    post.update(outside=True)
                case "other source":
                    post.update(qtyRefs=refs[:1])
                case "sm":
                    post.update(lvl="SM")
                case "purchase":
                    result["products"] = [dict(id="P1", code="", name="Uttag P1", q=proposed, unit="st",
                                               lvl="R", refs=refs, posts=[NR], materialIds=[])]
                case "stated purchase" | "borrowed purchase" | "customer purchase":
                    source = [dict(d="D1", p=1, line=4, endLine=4, q=supply[0])] if supply else refs
                    result["products"] = [dict(id="P1", code="", name="Uttag P1", q=8, unit="st",
                                               lvl="B", refs=source, posts=[NR], materialIds=[])]
                case _ if case in OVERLAPS:
                    shared = refs[:1]
                    if case.startswith("spanning"):
                        shared = [dict(refs[0], line=1, q="Installera 1 uttag\n" + refs[0]["q"])]
                    result["posts"].append(dict(post, name="Installera", nr="1.2", lvl="B", q=3,
                                                refs=shared, qtyRefs=[] if case.endswith("fallback") else shared,
                                                krav=[]))
        return result

    fast["args"].append("--quality")
    fast["reply"] = answer
    folder = run.main(fast["args"])
    bundle = load(folder / "bundle.json")
    audit = load(folder / "report.json")["integrated"]["closing"]
    assert bundle["qualityReview"]["calculations"] == audit["calculations"]
    assert bundle["posts"][0]["q"] == proposed
    assert all((folder / k).read_bytes() == v for k, v in run.rebuild(folder).items())
    return bundle, audit, audit["calculations"][NR]


@pytest.mark.parametrize(("case", "code", "delta"), [
    ("sum", "supported", 0), ("check", "supported", 0), ("wrong", "delta", 1), ("conflict", "conflict", 0),
])
def test_add_each_location_once_and_retain_the_comparison(fast, case, code, delta):
    bundle, audit, calc = group(fast, case)
    assert (calc["total"], calc["delta"], calc["code"]) == (8, delta, code)
    assert calc["proposed"] == 8 + delta and calc["unit"] == "st"
    rows = [r for r in bundle["tables"][0]["rows"] if r["posts"] == [NR]]
    assert all(r["lvl"] == "B" for r in rows)
    assert [r["refs"][0] for r in rows] == bundle["posts"][0]["qtyRefs"]
    assert [r["id"] for r in rows] == [p["row"] for p in calc["parts"]]
    assert [p["role"] for p in calc["parts"]] == ["add", "add"] + (["check"] if case != "sum" else [])
    if code == "supported":
        assert calc["status"] == "supported" and not calc["reason"]
        assert bundle["posts"][0]["lvl"] == "R"
        assert not audit["unresolved_tallies"]
    else:
        assert calc["status"] == "open" and calc["reason"]
        assert bundle["posts"][0]["lvl"] == "A" and bundle["posts"][0]["quantityReason"] == calc["reason"]
        assert audit["unresolved_tallies"] == [1, 2, 3]


@pytest.mark.parametrize(("case", "code"), [
    ("spec", "scope"), ("unit", "scope"), ("item", "scope"), ("action", "scope"), ("location", "scope"),
    ("repeat", "scope"), ("changed", "source"), ("qualifier", "source"), ("guide", "source"),
    ("other source", "source"), ("swapped", "partial"), ("partial", "partial"), ("duplicate", "partial"),
    ("omitted", "partial"), ("untyped", "partial"), ("other", "role"), ("open", "role"),
    ("outside", "post"), ("assumed", "post"), ("sm", "post"),
    *((key, "overlap") for key in OVERLAPS),
    ("lost guide", "partial"), ("lost reference", "source"),
    ("leading zero", "scope"), ("prefixed zero", "scope"),
    ("extra source", "source"), ("separate guide", "source"),
    ("partial guide", "partial"),
])
def test_no_guessing_from_coincidence(fast, case, code):
    bundle, audit, calc = group(fast, case)
    assert calc["status"] == "open" and calc["code"] == code and calc["reason"]
    assert calc["total"] is calc["delta"] is None
    assert audit["unresolved_tallies"] == [1, 2]
    assert bundle["qualityReview"]["unresolvedTallies"] == 2
    assert bundle["posts"][0]["lvl"] == ("SM" if case == "sm" else "A")
    if case == "spec":
        assert [p["spec"] for p in calc["parts"]] == ["P1", "P2"]
    if case == "assumed":
        assert not audit["assumptions"]
        assert bundle["posts"][0]["estimate"] == {"q": 8, "basis": "Enligt skiss", "lo": 6, "hi": 10}
    if case == "untyped":
        assert [p["index"] for p in calc["parts"]] == [1, 2]
    if case in OVERLAPS:
        assert bundle["posts"][1]["lvl"] == "B"
    if case in ("separate guide", "extra source"):
        citation = next(r for r in bundle["tables"][0]["rows"][1]["refs"] if r["line"] == 4)
        flag = next(f for f in bundle["flags"] if f["id"] == "tally-2")
        assert citation in flag["refs"]
    if case == "partial guide":
        flag = next(f for f in bundle["flags"] if f["id"] == "tally-2")
        assert [r["line"] for r in flag["refs"]] == [3, 4]


def test_installation_sum_cannot_establish_a_purchase(fast):
    bundle, audit, calc = group(fast, "purchase")
    assert calc["status"] == "supported"
    assert bundle["products"][0]["lvl"] == "A"
    assert audit["undocumented_purchases"] == ["1/P1"]


def test_zero_padding_cannot_split_a_location_across_posts():
    posts, tallies, lines, routes = [], [], [], []
    for i, place in enumerate(("Rum A01", "Rum A1"), 1):
        nr = f"1.{i}"
        text = f"{place}: Installera 3 st uttag P1."
        lines.append([0, i * 5, 80, 2, text])
        src = dict(d="D1", p=1, line=i, endLine=i, q=text)
        part = dict(index=i, role="add", action="Installera", item="uttag", spec="P1", unit="st", location=place)
        tallies.append(dict(what=place, n=3, src=src, refs=[], posts=[nr], part=part, _origin=i))
        posts.append(dict(nr=nr, name="Installera uttag P1", lvl="R", q=3, t=1, unit="st", qtyRefs=[src]))
        routes.append(dict(index=i, posts=[nr]))
    boxes = {"D1": [lines]}
    table, _, _ = check.count_table(tallies, {"1.1", "1.2"}, {}, {}, {}, boxes)
    assert table is not None
    result = calculations.review(posts, tallies, table["rows"], boxes, {}, {}, routes)
    assert [r["code"] for r in result.values()] == ["overlap", "overlap"]


@pytest.mark.parametrize(("case", "level"), [
    ("stated purchase", "B"), ("borrowed purchase", "A"), ("customer purchase", "B"),
])
def test_install_twelve_buy_eight_needs_separate_evidence_even_when_one_room_has_eight(fast, case, level):
    bundle, audit, calc = group(fast, case)
    assert calc["total"] == 12 and calc["status"] == "supported"
    purchase = bundle["products"][0]
    assert purchase["q"] == 8 and purchase["lvl"] == level
    assert audit["undocumented_purchases"] == (["1/P1"] if level == "A" else [])
    flag, = [f for f in bundle["flags"] if f["id"].startswith("supply-")]
    assert flag["internal"] and flag["posts"] == [NR] and "leveransansvaret" in flag["title"]
    assert flag["refs"][0] == purchase["refs"][0] and flag["refs"][-2:] == bundle["posts"][0]["qtyRefs"]
