"""Invented quantities through the real intake, final checks and offline reconstruction."""
from pathlib import Path

import pytest
import test_fast_scheduler as scheduler
from test_fast_corrections import original
from test_integrated import assert_rebuilt, load, pdf, run
from test_quantity_routing import target

from eval import whole
from pipeline import calculations, check, closing, routing

pilot = scheduler.pilot
fast = scheduler.fast
NR = "1.1"
HEADER = "Installera 1 uttag"


def count(i, place, n, **changes) -> dict:
    part = dict(index=i, role="add", action="Installera", item="uttag", spec="P1", unit="st", location=place)
    part.update(changes)
    number = str(n).replace(".", ",")
    text = f"{place}: {part['action']} {number} {part['unit']} {part['item']} {part['spec']}."
    src = dict(d="D1", p=1, line=i + 1, endLine=i + 1, q=text)
    return dict(what=f"{part['item']} {place}", n=n, src=src, refs=[src], posts=[NR], guide=None, part=part,
                how="Kontrollsumma" if part["role"] == "check" else "Angivet per plats")


def review(entries, posts, *, omitted=(), excluded=False):
    inputs = [*entries, *omitted]
    lines = [HEADER, *(t["src"]["q"] for t in inputs)]
    boxes = {"D1": [[[0, i * 5, 80, 2, text] for i, text in enumerate(lines)]]}
    tallies = [dict(t, _origin=i) for i, t in enumerate(entries, 1)]
    plan = [target(i, posts=t["posts"]) for i, t in enumerate(inputs, 1)]
    if excluded:
        plan = [target(*range(1, len(inputs) + 1), posts=[], why="Ingår ej")]
    routes = routing.plan(dict(outline=posts, tallyPlan=plan), inputs)
    routes = routing.audit(routes, inputs, tallies)["observations"]
    table, _, _ = check.count_table(tallies, {p["nr"] for p in posts}, {}, {}, {}, boxes)
    assert table is not None
    result = calculations.review(posts, tallies, table["rows"], boxes, {}, {}, routes)
    # The evaluator must arrive at the same decision from the evidence alone, without the reader's result.
    bundle = dict(posts=posts, tables=[table])
    intake = dict(files=[dict(id="D1", pages=[dict(p=1, w=595, h=842)])])
    assert whole.calculation_evidence(inputs, routes, entries, {p["nr"]: p for p in posts}, bundle, boxes,
                                      intake, closing.tally_key) == result
    return result


def assess(entries, *, omitted=(), excluded=False, extra=None, **changes):
    """Check the proposed sum against stated counts, without reading files or simulating model replies."""
    refs = [t["src"] for t in entries]
    post = dict(nr=NR, name="Installera uttag P1", lvl="R", q=8, t=1, unit="st", refs=refs, qtyRefs=refs)
    post.update(changes)
    return review(entries, [post, extra] if extra else [post], omitted=omitted, excluded=excluded)[NR]


def rooms():
    return [count(1, "Rum A", 3), count(2, "Rum B", 5)]


def assert_open(calc, code):
    assert calc["status"] == "open" and calc["code"] == code and calc["reason"]
    assert calc["total"] is calc["delta"] is None


@pytest.mark.parametrize("change", [dict(item="givare"), dict(unit="m"), dict(action="Leverera"), dict(spec="P2")])
def test_each_printed_term_must_match_the_work_being_priced(change):
    assert_open(assess([count(1, "Rum A", 3), count(2, "Rum B", 5, **change)]), "scope")


@pytest.mark.parametrize(("a", "b", "n"), [
    ("Rum A", "Rum A", 5), ("Rum A", "Rum A", 3), ("Rum 01", "Rum 1", 5), ("Rum A01", "Rum A1", 5),
])
def test_repeated_locations_cannot_be_added_even_if_the_amounts_agree(a, b, n):
    assert_open(assess([count(1, a, 3), count(2, b, n)], q=3 + n), "scope")


def test_zero_padding_cannot_split_a_location_across_posts():
    entries = [count(1, "Rum A01", 3), count(2, "Rum A1", 3)]
    posts = []
    for i, entry in enumerate(entries, 1):
        nr = f"1.{i}"
        entry["posts"] = [nr]
        posts.append(dict(nr=nr, name="Installera uttag P1", lvl="R", q=3, t=1, unit="st", qtyRefs=[entry["src"]]))
    assert [r["code"] for r in review(entries, posts).values()] == ["overlap", "overlap"]


def test_each_planned_part_needs_its_own_original_observation():
    a, b = rooms()
    assert_open(assess([a], omitted=[b]), "partial")
    assert_open(assess([a, b], excluded=True), "partial")
    a["part"]["index"], b["part"]["index"] = 2, 1
    assert_open(assess([a, b]), "partial")


def test_a_group_needs_explicit_roles_for_both_parts():
    a, b = rooms()
    del a["part"]
    assert_open(assess([a, b]), "partial")


@pytest.mark.parametrize("role", ["other", "open"])
def test_unallocated_work_cannot_be_added(role):
    assert_open(assess([count(1, "Rum A", 3), count(2, "Rum B", 5, role=role)]), "role")


def test_a_proposed_sum_needs_every_quantity_source():
    a, b = rooms()
    assert_open(assess([a, b], qtyRefs=[a["src"]]), "source")
    assert_open(assess([a, dict(b, guide=b["src"])]), "source")
    b["src"]["q"] = b["src"]["q"].replace("5 st", "15 st")
    assert_open(assess([a, b]), "source")


def test_outside_work_cannot_support_a_quantity_in_the_estimate():
    assert_open(assess(rooms(), outside=True), "post")


@pytest.mark.parametrize("fallback", [False, True])
@pytest.mark.parametrize("spanning", [False, True])
def test_a_second_charge_cannot_use_any_line_of_a_quantity_source(fallback, spanning):
    entries = rooms()
    src = entries[0]["src"]
    if spanning:
        src = dict(src, line=1, q=HEADER + "\n" + src["q"])
    heading = dict(src, line=1, endLine=1, q=HEADER)
    other = dict(nr="1.2", refs=[src] if fallback else [heading], qtyRefs=[] if fallback else [src])
    assert_open(assess(entries, extra=other), "overlap")


@pytest.mark.parametrize(("first", "second", "proposed", "total", "delta"), [
    (0.1, 0.2, 0.3, 0.3, 0), (0.125, 0.204, 0.33, 0.329, 0.001), (0.125, 0.204, 0.326, 0.329, -0.003),
])
def test_sum_and_signed_difference_keep_printed_precision(first, second, proposed, total, delta):
    entries = [count(1, "Rum A", first, item="kabel", unit="m"), count(2, "Rum B", second, item="kabel", unit="m")]
    calc = assess(entries, q=proposed, name="Installera kabel P1", unit="m")
    assert (calc["total"], calc["delta"], calc["proposed"]) == (total, delta, proposed)
    assert (calc["status"], calc["code"]) == (("open", "delta") if delta else ("supported", "supported"))


def test_a_matching_comparison_does_not_authorize_double_the_installed_amount():
    entries = [*rooms(), count(3, "Rum A Rum B", 8, role="check")]
    calc = assess(entries, q=16)
    assert (calc["code"], calc["total"], calc["delta"]) == ("delta", 8, 8)


def group(fast, case):
    proposed = 8
    entries = rooms()
    supply = []
    match case:
        case "fraction":
            proposed = 8.001
            entries = [count(1, "Rum A", 3, item="kabel", unit="m"), count(2, "Rum B", 5, item="kabel", unit="m")]
        case "check" | "conflict":
            entries.append(count(3, "Rum A Rum B", 9 if case == "conflict" else 8, role="check"))
        case "spec":
            entries[1] = count(2, "Rum B", 5, spec="P2")
        case "extra source":
            supply = ["Arbetet utfors av annan entreprenor."]
        case "separate guide" | "partial guide":
            supply = ["Angivna antal ska verifieras."]
        case "sm":
            proposed = None
        case "stated purchase" | "borrowed purchase" | "customer purchase":
            proposed = 12
            entries = [count(1, "Rum A", 8), count(2, "Rum B", 4)]
            if case == "stated purchase":
                supply = ["EE levererar 8 st uttag P1. Kunden levererar 4 st uttag P1."]
            if case == "customer purchase":
                supply = ["Kunden levererar 8 st uttag P1."]
    name = "Installera kabel P1" if case == "fraction" else "Installera uttag P1"
    printed = [t["src"]["q"] for t in entries]
    if case == "qualifier":
        printed[1] += " Av annan."
    (Path(fast["args"][0]) / "Hus 1.pdf").write_bytes(pdf([HEADER, *printed, *supply]))
    if case == "duplicate":
        entries[1] = dict(entries[0], part=entries[1]["part"])
    if case in ("separate guide", "partial guide"):
        entries[1]["guide"] = dict(d="D1", p=1, line=4, endLine=4, q=supply[0])
    if case == "extra source":
        for entry in entries:
            entry["refs"].append(dict(d="D1", p=1, line=4, endLine=4, q=supply[0]))
    refs = [t["src"] for t in entries]
    observations = [dict({k: v for k, v in t.items() if k != "part"}, posts=[]) for t in entries]

    def answer(step, body):
        result = original(step, body)
        invalid = dict(refs[1], q="Saknas i underlaget")
        if step == "list-1":
            result["tallies"] = observations
            if case == "lost guide":
                result["tallies"] = [observations[0], dict(observations[1], guide=invalid)]
            result["krav"][0].update(text=name, refs=refs)
        if step == "frame":
            result["outline"][0]["name"] = name
            result["tallyPlan"] = [target(*range(1, len(observations) + 1), posts=[NR])]
        if step == "review":
            result["checklist"][0]["refs"][0] = refs[0]
        if step == "posts-1":
            post = result["posts"][0]
            post.update(name=name, unit="m" if case == "fraction" else "st", q=proposed, lvl="R", refs=refs,
                        qtyRefs=refs)
            result["products"] = []
            delivered = [dict(t) for t in entries]
            result["tallies"] = delivered
            match case:
                case "lost reference":
                    delivered[1]["refs"] = [refs[1], invalid]
                case "partial guide":
                    del delivered[1]["part"]
                case "untyped":
                    for t in delivered:
                        del t["part"]
                case "assumed":
                    post.update(lvl="A", estimate={"q": 8, "basis": "Enligt skiss", "lo": 6, "hi": 10})
                case "sm":
                    post.update(lvl="SM")
                case "purchase":
                    result["products"] = [dict(id="P1", code="", name="Uttag P1", q=proposed, unit="st",
                                               lvl="R", refs=refs, posts=[NR], materialIds=[])]
                case "stated purchase" | "borrowed purchase" | "customer purchase":
                    source = [dict(d="D1", p=1, line=4, endLine=4, q=supply[0])] if supply else refs
                    result["products"] = [dict(id="P1", code="", name="Uttag P1", q=8, unit="st",
                                               lvl="B", refs=source, posts=[NR], materialIds=[])]
        return result

    fast["args"].append("--quality")
    fast["reply"] = answer
    folder = run.main(fast["args"])
    bundle = load(folder / "bundle.json")
    audit = load(folder / "report.json")["integrated"]["closing"]
    assert bundle["qualityReview"]["calculations"] == audit["calculations"]
    assert bundle["posts"][0]["q"] == proposed
    if case in ("check", "fraction", "lost reference", "stated purchase"):
        assert_rebuilt(folder)
    return bundle, audit, audit["calculations"][NR]


def test_reader_retains_a_one_millimetre_difference_in_the_estimate(fast):
    bundle, audit, calc = group(fast, "fraction")
    assert (calc["total"], calc["delta"], calc["proposed"], calc["unit"]) == (8, 0.001, 8.001, "m")
    assert calc["status"] == "open" and calc["code"] == "delta"
    assert bundle["posts"][0]["lvl"] == "A" and bundle["posts"][0]["quantityReason"] == calc["reason"]
    assert audit["unresolved_tallies"] == [1, 2]


@pytest.mark.parametrize(("case", "code"), [("sum", "supported"), ("check", "supported"), ("conflict", "conflict")])
def test_add_each_location_once_and_retain_the_comparison(fast, case, code):
    bundle, audit, calc = group(fast, case)
    assert (calc["total"], calc["delta"], calc["code"]) == (8, 0, code)
    assert calc["proposed"] == 8 and calc["unit"] == "st"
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
    ("spec", "scope"), ("qualifier", "source"), ("duplicate", "partial"), ("untyped", "partial"),
    ("assumed", "post"), ("sm", "post"), ("lost guide", "partial"), ("lost reference", "source"),
    ("extra source", "source"), ("separate guide", "source"), ("partial guide", "partial"),
])
def test_rejected_groups_leave_the_original_evidence_for_the_estimator(fast, case, code):
    bundle, audit, calc = group(fast, case)
    assert_open(calc, code)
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


@pytest.mark.parametrize(("case", "level"), [
    ("stated purchase", "B"), ("borrowed purchase", "A"), ("customer purchase", "B"),
])
def test_install_twelve_buy_eight_needs_separate_evidence_even_when_one_room_has_eight(fast, case, level):
    bundle, audit, calc = group(fast, case)
    assert calc["total"] == 12 and calc["status"] == "supported"
    purchase = bundle["products"][0]
    assert purchase["q"] == 8 and purchase["lvl"] == level
    assert audit["undocumented_purchases"] == (["1/P1"] if level == "A" else [])
    flag, = [f for f in bundle["flags"] if f["id"] == "supply-" + purchase["id"]]
    assert flag["internal"] and flag["posts"] == [NR] and "leveransansvaret" in flag["title"]
    assert flag["refs"][0] == purchase["refs"][0] and flag["refs"][-2:] == bundle["posts"][0]["qtyRefs"]
