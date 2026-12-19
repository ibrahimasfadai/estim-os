"""Printed context is a separately reviewed disposition, never an inferred exclusion or a new price."""
from pathlib import Path

import pytest
import test_fast_scheduler as scheduler
from test_fast_corrections import original
from test_integrated import load, ref, run
from test_labels import A4, pdf
from test_quantity_routing import part
from test_whole_producer import measure, save, settled

from pipeline import measurements

pilot = scheduler.pilot
fast = scheduler.fast
TITLE = "Yta (m2)"
PLAN = "Rummets storlek ligger utanför installationsmängden."
REVIEW = "Arbetet ersätts per uttag oberoende av golvytan."


@pytest.mark.parametrize("case", ["background", "abstain", "repeat", "price", "option", "other", "terse", "punctuation",
                                  "copied", "wrong title", "no type", "no plan", "out of range", "work", "unit",
                                  "purchase", "same amount", "source overlap", "wrong amount", "plain word", "guide",
                                  "CO2", "L2", "checklist", "flag", "(m²)", "m²/rum", "100 m2", "cm²", "km^2"])
def test_only_separately_reviewed_nonpricing_fields_reconcile(fast, monkeypatch, case):
    title = TITLE if case != "plain word" else "Yta (kontrakt)"
    if case in ("CO2", "L2"):
        title = f"Uppgift ({case})"
    Path(fast["args"][0], "Hus 3.pdf").write_bytes(pdf(A4, [
        (72, 700, 11, title), (220, 700, 11, "23"), (72, 650, 11, "Uppgift om lokal 10")]))
    src = dict(ref(3), line=2, endLine=2, q="23")
    observation = dict(what="Mått", n=23, how="Värde i tabell", src=src, refs=[], guide=None, posts=[])
    proposal = dict(indices=[1], referenceOnly=title, use="background", why=PLAN)
    second = dict(proposal, why=REVIEW)
    match case:
        case "repeat":
            second["indices"] = [1, 1]
        case "price" | "other" | "option":
            second["use"] = case
        case "punctuation":
            second["why"] = "!!!!!!!!!!!!!!"
        case "terse":
            proposal["why"] = "Övrigt"
        case "copied":
            second["why"] = PLAN.upper() + "!"
        case "wrong title":
            second["referenceOnly"] = "Ytor (m2)"
        case "no type":
            del proposal["use"]
        case "out of range":
            second["indices"] = [1, 7]
        case "guide":
            observation["guide"] = dict(ref(3), q=title)
        case "wrong amount":
            observation["n"] = 2

    def answer(step, body):
        result = original(step, body)
        if step == "list-1":
            result["krav"][-1].update(cat="arbete" if case == "work" else "ritningsnot", refs=[dict(ref(3), q=title)])
            result["tallies"] = [observation]
            if case == "source overlap":
                result["tallies"].append(dict(observation, what="Kontroll", src=None, refs=[dict(ref(3), q=title)]))
        if step == "frame" and case != "no plan":
            result["tallyPlan"] = [dict(proposal, posts=[])]
        if step == "review" and case != "abstain":
            result["tallyReview"] = [second]
            if case == "checklist":
                result["checklist"][0]["refs"] = [src]
            if case == "flag":
                result["flags"] = [dict(id="f", kind="notering", title="Yta", desc="Underlag till golvvärme",
                                        posts=["2.1"], refs=[src])]
        if step == "posts-2":
            if case in ("(m²)", "m²/rum", "100 m2", "cm²", "km^2"):
                result["posts"][0]["unit"] = case
            if case == "unit":
                result["posts"][0]["unit"] = "m²"
            if case == "purchase":
                result["products"][0]["unit"] = "m^2"
            if case == "same amount":
                result["products"][0]["q"] = 23
        return result

    fast["args"].append("--quality")
    fast["reply"] = answer
    folder = settled(fast, monkeypatch)
    reviewed = part(fast, "review", "KALKYL")
    assert part(fast, "frame", "ANTAL") == reviewed["unassigned"]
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
        assert [x.strip() for x in field["q"].splitlines()] == [title, "23"]
        assert row["refs"] == [full, src] and PLAN in row["cells"]["why"] and REVIEW in row["cells"]["why"]
        assert part(fast, "frame", "ANTAL")[0]["field"] == full
        assert bundle["qualityReview"]["unresolvedTallies"] == 0
    if case == "source overlap":
        assert [r["id"] for r in table["rows"]] == ["t1", "t2"]
        assert bundle["qualityReview"]["unresolvedTallies"] == 2
        assert len([f for f in bundle["flags"] if f["id"].startswith("tally-")]) == 1
    assert all((folder / k).read_bytes() == v for k, v in run.rebuild(folder).items())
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
