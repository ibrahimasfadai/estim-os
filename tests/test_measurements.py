"""Printed context is a separately reviewed disposition, never an inferred exclusion or a new price."""
from pathlib import Path

import pytest
import test_fast_scheduler as scheduler
from test_fast_corrections import original
from test_integrated import assert_rebuilt, load, ref
from test_labels import A4, pdf
from test_quantity_routing import part
from test_whole_producer import measure, save, settled

from pipeline import measurements, routing

pilot = scheduler.pilot
fast = scheduler.fast
TITLE = "Yta (m2)"
PLAN = "Rummets storlek ligger utanför installationsmängden."
REVIEW = "Arbetet ersätts per uttag oberoende av golvytan."


def area() -> dict:
    src = dict(ref(3), line=2, endLine=2, q="23")
    return dict(what="Mått", n=23, how="Värde i tabell", src=src, refs=[], guide=None, posts=[])


def classification(why, title=TITLE):
    return dict(indices=[1], referenceOnly=title, use="background", why=why)


def is_background(*, title=TITLE, plan=None, review=None, **pricing):
    """Two votes on a printed area, alongside any evidence that could make it a priced quantity."""
    lines = [[10, 10, 8, 2, title], [22, 10, 2, 2, "23"]]
    intake = {"files": [dict(id="D3", kind="pdf", pages=[dict(w=595, h=842)])]}
    counts = measurements.fields([area()], intake, {"D3": [lines]})
    proposal = classification(PLAN, title) if plan is None else plan
    frame = dict(outline=[], tallyPlan=[dict(proposal, posts=[])])
    observations = routing.plan(frame, counts)["observations"]
    draft = dict(posts=[], products=[], krav=[], tallies=[], tables=[])
    draft.update(pricing)
    votes = [classification(REVIEW, title)] if review is None else review
    measurements.assess(observations, counts, draft, votes)
    return observations[0]["status"] == "reference"


@pytest.mark.parametrize("change", [
    dict(indices=[1, 7]), dict(use="price"), dict(use="option"), dict(use="other"),
    dict(why="!!!!!!!!!!!!!!"), dict(why=PLAN.upper() + "!"),
])
def test_one_independent_review_must_agree_on_the_exact_field_and_use(change):
    assert not is_background(review=[dict(classification(REVIEW), **change)])


def test_an_area_needs_two_explicit_reasoned_votes():
    assert is_background()
    assert not is_background(review=[])
    assert not is_background(plan=dict(indices=[1], referenceOnly=TITLE, why=PLAN))


@pytest.mark.parametrize("title", ["Yta (kontrakt)", "Uppgift (CO2)", "Uppgift (L2)"])
def test_agreement_cannot_turn_other_fields_into_areas(title):
    assert not is_background(title=title)


@pytest.mark.parametrize("unit", ["(m²)", "m²/rum", "100 m2", "cm²", "km^2"])
def test_area_can_be_priced_in_another_scale_or_compound_unit(unit):
    assert not is_background(posts=[dict(unit=unit, q=2, krav=[])])


@pytest.mark.parametrize("pricing", [
    dict(products=[dict(unit="m^2", q=2)]),
    dict(checklist=[dict(posts=["2.1"], refs=[area()["src"]])]),
])
def test_purchase_or_linked_work_keeps_the_measurement_open(pricing):
    assert not is_background(**pricing)


@pytest.mark.parametrize("case", [
    "background", "price", "no plan", "source overlap", "wrong amount", "guide", "flag", "same amount",
    "priced area", "short reason", "duplicate vote", "priced work", "wrong title",
])
def test_only_separately_reviewed_nonpricing_fields_reconcile(fast, monkeypatch, case):
    Path(fast["args"][0], "Hus 3.pdf").write_bytes(pdf(A4, [
        (72, 700, 11, TITLE), (220, 700, 11, "23"), (72, 650, 11, "Uppgift om lokal 10")]))
    observation = area()
    src = observation["src"]
    heading = dict(ref(3), q=TITLE)
    if case == "guide":
        observation["guide"] = heading
    if case == "wrong amount":
        observation["n"] = 2

    def answer(step, body):
        result = original(step, body)
        if step == "list-1":
            category = "arbete" if case == "priced work" else "ritningsnot"
            result["krav"][-1].update(cat=category, refs=[heading])
            result["tallies"] = [observation]
            if case == "source overlap":
                result["tallies"].append(dict(observation, what="Kontroll", src=None, refs=[heading]))
        if step == "frame" and case != "no plan":
            why = "Yta är bara yta." if case == "short reason" else PLAN
            result["tallyPlan"] = [dict(classification(why), posts=[])]
        if step == "posts-2" and case == "priced area":
            result["posts"][0]["unit"] = "m²"
        if step == "posts-2" and case == "same amount":
            result["products"][0]["q"] = 23
        if step == "review":
            second = classification(REVIEW)
            if case == "price":
                second["use"] = "price"
            if case == "duplicate vote":
                second["indices"] = [1, 1]
            if case == "wrong title":
                second["referenceOnly"] = "Ytor (m2)"
            result["tallyReview"] = [second]
            if case == "flag":
                result["flags"] = [dict(id="f", kind="notering", title="Yta", desc="Underlag till golvvärme",
                                        posts=["2.1"], refs=[src])]
        return result

    fast["args"].append("--quality")
    fast["reply"] = answer
    folder = settled(fast, monkeypatch)
    reviewed = part(fast, "review", "KALKYL")
    sent = part(fast, "frame", "ANTAL")
    for citation in (r for t in sent for r in [*t["refs"], t.get("src"), t.get("guide")] if r):
        assert citation.pop("cite") > 0
    assert sent == reviewed["unassigned"]
    assert PLAN not in str(reviewed)
    assert not any(t.get("src") == src for k in ("1", "2") for t in part(fast, "posts-" + k, "RAM")["tallies"])
    bundle = load(folder / "bundle.json")
    audit = load(folder / "report.json")["integrated"]
    assert [p["q"] for p in bundle["posts"]] == [1, 2]
    first = audit["tally_plan"]["observations"][0]
    table, = [t for t in bundle["tables"] if t["id"] == "observations"]
    row = table["rows"][0]
    assert src in row["refs"] and not row.get("posts")
    supported = case == "background"
    assert (first["status"] == "reference") == supported
    assert (row["cells"]["use"] == "Bakgrundsmått") == supported
    assert (1 not in audit["closing"]["unresolved_tallies"]) == supported
    if supported:
        field = part(fast, "frame", "ANTAL")[0]["field"]
        full = dict(ref(3), endLine=2, q=field["q"])
        assert [x.strip() for x in field["q"].splitlines()] == [TITLE, "23"]
        assert row["refs"] == [full, src] and PLAN in row["cells"]["why"] and REVIEW in row["cells"]["why"]
        assert part(fast, "frame", "ANTAL")[0]["field"] == full
        assert bundle["qualityReview"]["unresolvedTallies"] == 0
    if case == "source overlap":
        assert [r["id"] for r in table["rows"]] == ["t1", "t2"]
        assert bundle["qualityReview"]["unresolvedTallies"] == 2
        assert len([f for f in bundle["flags"] if f["id"].startswith("tally-")]) == 1
    if supported:
        assert_rebuilt(folder)
    out = measure(folder)
    assert not out["gaps"]
    checks = ("producer_replay", "verified_sources", "tally_routes", "tally_reconciliation")
    assert all(out["checks"][k] for k in checks)
    assert out["checks"]["extracted_tallies_resolved"] == supported
    if supported:
        row["refs"].pop(0)
        save(folder / "bundle.json", bundle)
        checks = measure(folder)["checks"]
        assert not checks["tally_routes"] and not checks["extracted_tallies_resolved"]


@pytest.mark.parametrize(("symbol", "expected"), [
    ("m²", "m2"), ("cm^3", "m3"), ("μm²", "m2"), ("dam2", "m2"),
    ("M2", ""), ("xxm2", ""), ("L2", ""), ("CO2", ""), ("m", ""), ("m20", ""),
])
def test_only_square_and_cubic_metres_include_scaled_units(symbol, expected):
    assert measurements.field_unit(f"Uppgift ({symbol})") == expected


@pytest.mark.parametrize("case", ["ordinary", "ocr", "scan", "incomplete", "adjacent", "wrong", "guide", "dropped"])
def test_decimal_field_requires_a_complete_row_of_verified_native_cells(case):
    lines = [[10, 10, 8, 2, TITLE], [22, 10, 2, 2, "32"], [24, 11, 0.2, 1, ","], [25, 10, 2, 2, "65"]]
    src = dict(ref(1), line=2, endLine=4, q="32\n,\n65")
    count: dict = dict(src=src, n=32.65)
    if case == "incomplete":
        src.update(endLine=2, q="32")
        count["n"] = 32
    if case == "wrong":
        count["n"] = 32.6
    if case == "adjacent":
        lines.append([28, 10, 12, 2, "per rum"])
    if case == "guide":
        count["guide"] = src
    if case == "dropped":
        count["quantityReason"] = "Källa saknas"
    page = dict(w=595, h=842, ocr=case == "ocr")
    intake = {"files": [dict(id="D1", kind="image" if case == "scan" else "pdf", pages=[page])]}
    result, = measurements.fields([count], intake, {"D1": [lines]})
    assert ("field" in result) == (case == "ordinary")
