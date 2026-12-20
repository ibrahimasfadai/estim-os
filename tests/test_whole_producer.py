"""The assembled writer must independently reproduce a real saved result from an invented upload."""
import hashlib
import io
import json
import time
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from zipfile import ZipFile

import pytest
from test_rerun import pdf, pdfium
from test_whole import DECIDE, EMBED, GENERATE, TEST_RATES, load, read_lines, refresh, save, whole, write_lines

# Evaluation also runs on the legacy branch before the integrated writer and its fixtures are present.
writer = pytest.importorskip("test_integrated")
pilot = writer.pilot
closing = pytest.importorskip("pipeline.closing")
operations = pytest.importorskip("pipeline.operations")
gateway = pytest.importorskip("ai_gateway.serve")


def settle_meter(ledger):
    # Fixed receipts from the HTTP fixtures, in billionths of a dollar. Each generation
    # uses 11 input and 2 output tokens, each decision or embedding uses 10 input tokens.
    receipt = {GENERATE: 34_650, "gemini-3.8-flash": 17_325, DECIDE: 1_100, EMBED: 2_000}
    paid = sum(receipt[r["model"]] for r in ledger if r["event"] == "end" and r.get("usage"))
    ledger[-1]["spent_usd"] = round(ledger[0]["spent_usd"] + paid / 1e9, 10)


def settled(pilot, monkeypatch):
    folder = writer.run.main(pilot["args"])
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: pytest.fail("unexpected request during evaluation"))
    monkeypatch.setattr(whole, "PRICES", [*TEST_RATES, {"model": "gemini-3.8-flash", "starts_on": "2026-12-01",
                                                       "input": 0.825, "cached_input": 0.0825, "output": 4.125}])
    ledger = read_lines(folder / "attempts.jsonl")
    settle_meter(ledger)
    write_lines(folder / "attempts.jsonl", ledger)
    report = load(folder / "report.json")
    report["integrated"]["attempts"]["experiment"] = [ledger[0], ledger[-1]]
    save(folder / "report.json", report)
    return folder


def calculation_rows(case):
    a = dict(index=1, role="add", unit="st", action="Installera", item="Uttag", spec="P1", location="Rum A")
    b = dict(a, index=2, location="Rum B")
    schedule = dict(a, role="check", index=3, location="Rum A Rum B")
    counts = [(7 if case == "supply" else 3, a), (5, b)]
    if case in ("schedule", "conflict", "wrong"):
        counts.append((9 if case == "conflict" else 8, schedule))
    rows = []
    for i, (n, part) in enumerate(counts, 2 if case == "spanning" else 1):
        text = f"{part['action']} {part['item']} {part['spec']} {part['location']} {n} {part['unit']}"
        src = dict(writer.ref(2), line=i, endLine=i, q=text)
        rows.append(dict(what=f"{part['item']} {part['location']}", n=n, src=src, refs=[], guide=None,
                         how="Angivet", part=part, posts=["2.1"]))
    if case in ("qualification", "guidance", "schedule"):
        for row in rows:
            row["refs"] = [row["src"]]
            extra = dict(writer.ref(2), line=3, endLine=3, q="Endast en uppskattning")
            if case == "qualification":
                row["refs"].append(extra)
            if case == "guidance":
                row["guide"] = extra
    if case == "repeated":
        rows.append(rows[0])
    return rows


def calculation_reply(step, reply, case):
    tallies = calculation_rows(case)
    refs = [t["src"] for t in tallies]
    name = "Installera Uttag P1"
    if step == "list-1-b":
        reply["tallies"] = [dict({k: v for k, v in t.items() if k != "part"}, posts=[]) for t in tallies]
        for r in reply["krav"]:
            r["refs"] = refs[:1]
    if step == "frame":
        reply["fill"] = []
        reply["outline"][1]["name"] = name
        reply["tallyPlan"] = [dict(indices=list(range(1, len(refs) + 1)), posts=["2.1"], why="")]
        if case == "spanning":
            reply["pages"]["all"] = [{"d": "D2", "p": [1]}]
    if step == "form-1":
        for f in reply["form"]:
            f["refs"] = refs[:1]
    if step == "posts-1":
        reply["products"][0]["materialIds"] = []
        if case == "spanning":
            src = dict(refs[0], line=1, q="Uppdrag\n" + refs[0]["q"])
            reply["posts"][0].update(q=3, qtyRefs=[], refs=[src])
    if step == "posts-2":
        q = {"wrong": 9, "supply": 12}.get(case, 8)
        post = reply["posts"][0]
        post.update(name=name, lvl="R", refs=refs[-1:], qtyRefs=refs, q=q)
        if case == "missing":
            post["qtyRefs"] = refs[:1]
        if case == "dropped":
            tallies[0]["refs"] = [dict(refs[0], q="Installera på villkor")]
        if case == "unchecked":
            for tally in tallies:
                del tally["part"]
        reply["tallies"] = tallies
        if case == "supply":
            src = dict(writer.ref(2), line=3, endLine=3, q="Bestallaren levererar 8 st")
            reply["products"][0].update(q=8, refs=[src], materialIds=[])
        else:
            reply["products"] = []
    if step == "review":
        reply["checklist"][0]["refs"] = [writer.ref(1), refs[0]]


def quality_reply(step, reply, case, cover):
    """Two separate material obligations share a post. The post has an unused percentage label."""
    if case.startswith("quality sum "):
        return calculation_reply(step, reply, case.removeprefix("quality sum "))
    if step in ("list-1-b", "posts-2"):
        if case == "quality quantity":
            reply["tallies"][0]["n"] = 1
        if case == "quality demoted":
            reply["tallies"][0]["n"] = 3
    if step == "list-1-b":
        if case == "quality conflict":
            reply["krav"][1]["cat"] = "arbete"
        reply["krav"].append({"cat": "material", "text": "Uttag", "refs": [writer.ref(2)]})
        if cover:
            reply["krav"].append({"cat": "material", "text": "Lock", "refs": [cover]})
    elif step == "frame":
        reply["outline"][1]["krav"].extend(["K4", "K5"] if cover else ["K4"])
        if case == "quality conflict":
            reply["outline"][1]["krav"].append("K3")
        reply["tallyPlan"] = [{"indices": [1], "posts": ["2.1"], "why": ""}]
        if case == "quality invalid":
            reply["tallyPlan"][0]["indices"].append(1)
        if case == "quality routed":
            reply["tallyPlan"][0]["posts"] = ["1.1"]
        if case == "quality aside":
            reply["tallyPlan"] = [{"indices": [1], "posts": [], "why": "Endast upplysning"}]
    elif step.startswith("posts-"):
        product = reply["products"][0]
        product["materialIds"] = []
        if step == "posts-2":
            reply["posts"][0]["krav"].extend(["K4", "K5"] if cover else ["K4"])
            if case == "quality demoted":
                reply["posts"][0]["q"] = 3
            if case == "quality additional":
                reply["tallies"].append(dict(reply["tallies"][0], what="Lock"))
            if case == "quality different source":
                reply["posts"][0]["qtyRefs"] = [dict(writer.ref(2), q="2 uttag")]
            if case != "quality aside":
                reply["posts"][0]["pctOf"] = {"label": "Rubrik"}
            else:
                reply["tallies"] = []
            product["materialIds"] = ["K4"]
            if case == "quality borrowed link":
                product["materialIds"].append("K5")
            elif cover and case != "quality partial":
                reply["products"].append(dict(product, id="P2", name="Lock", refs=[cover], materialIds=["K5"]))
            if case in ("quality duplicate", "quality repeated citation"):
                refs = product["refs"] * (2 if case == "quality repeated citation" else 1)
                reply["products"].append(dict(product, id="P3", refs=refs))
            if case == "quality unsupported":
                product["q"] = 500
            if case in ("quality purchase estimate", "quality shared estimate"):
                product["lvl"] = "A"
                target = product if case == "quality purchase estimate" else reply["posts"][0]
                target.update(lvl="A", estimate={"lo": 1, "q": 2, "hi": 3, "basis": "Ett uttag i varje rum"})


@pytest.fixture
def fast_run(pilot, monkeypatch, request):
    return fast_upload(pilot, monkeypatch, getattr(request, "param", ""))


def fast_upload(pilot, monkeypatch, case):
    """Split an invented mixed group into two schemas. The second page has two claims sharing one quote."""
    extract = pytest.importorskip("pipeline.fast_extract")
    pilot["args"].append("--fast")
    pilot["balance"] = {"spent_usd": 5.5001464975, "held_usd": 0, "limit_usd": 15.50}
    landscape = Path(pilot["args"][0]) / "Hus 2.pdf"
    cover = None
    if case.startswith("quality sum "):
        variant = case.removeprefix("quality sum ")
        lines = [t["src"]["q"] for t in calculation_rows(variant)]
        if variant in ("qualification", "guidance"):
            lines.append("Endast en uppskattning")
        if variant == "supply":
            lines.append("Bestallaren levererar 8 st")
        if variant == "spanning":
            lines.insert(0, "Uppdrag")
        landscape.write_bytes(pdf(lines))
    elif case.startswith("quality") and landscape.exists():
        cover = dict(writer.ref(2), line=2, endLine=2, q="Leverera 2 lock")
        landscape.write_bytes(pdf([writer.ref(2)["q"], cover["q"]]))
    if landscape.exists():
        landscape.write_bytes(landscape.read_bytes().replace(b"595 842", b"899 842"))
    auxiliary = urllib.request.urlopen
    quality = case.startswith("quality")
    if quality:
        pilot["args"].append("--quality")
    reject_first_frame = case in ("bad citation", "quality citation")

    def fetch(req, timeout):
        nonlocal reject_first_frame
        if not req.full_url.endswith("/generate/gemini-3.8-flash"):
            return auxiliary(req, timeout=timeout)
        step = req.get_header("X-step")
        request = json.loads(req.data)
        reply = pilot["reply"](step, request)
        if step == "list-1-b":
            reply["krav"].append(dict(reply["krav"][0], cat="villkor", text="Besiktning"))
            tally = writer.reply("posts-2", {})["tallies"][0]
            reply["tallies"] = [dict(tally, posts=[])]
        if step == "frame":
            reply["aside"] = [{"id": "K3", "why": "Villkor"}]
            src = 2 if quality else writer.ref(2)
            if reject_first_frame:
                src = 999 if quality else dict(writer.ref(2), q="Installera 999 uttag")
                reject_first_frame = False
            reply["fill"] = [{"k": "hus", "label": "Hus", "value": "2", "src": src}]
            row = {"id": "T", "lvl": "B", "cells": [{"k": "what", "text": "Hus 1"}],
                   "refs": [1 if quality else writer.ref(1)], "posts": ["1.1"]}
            reply["tables"] = [{"id": "table", "title": "Hus", "cols": [{"k": "what", "label": "Hus"}],
                                "rows": [row]}]
        if quality:
            quality_reply(step, reply, case, cover)
        if step.startswith("list-"):
            task = "drawing" if landscape.exists() and step != "list-1-a" else "extract_fast"
            reply = extract.compact(task, reply, quality=quality)
        finish = "MAX_TOKENS" if step == "list-1" else "STOP"
        body = {"candidates": [{"content": {"parts": [{"text": json.dumps(reply)}]}, "finishReason": finish}],
                "usageMetadata": {"promptTokenCount": 11, "candidatesTokenCount": 2}}
        return io.BytesIO(json.dumps(body).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fetch)
    return settled(pilot, monkeypatch)


@pytest.mark.parametrize("fast_run", ["quality"], indirect=True)
def test_compare_after_only_uses_the_planners_sources_and_the_lists_actual_scope(fast_run, monkeypatch, capsys):
    from eval import compare

    monkeypatch.setattr(compare, "EVAL", fast_run)
    (fast_run / "bundle.json").unlink()
    prior = fast_run / "calls-previous"
    prior.mkdir()
    for step in ("frame", "list-1-a"):
        path = next((fast_run / "calls").glob(f"*-{step}.json"))
        record = load(path)
        save(prior / path.name, record)
        if step == "list-1-a":
            raw = json.loads(record["answer"])
            marked = dict(writer.ref(1), endLine=2, q="Installera 1 uttag\n[2] Angebud")
            # Both D2 quotes exist, but only D1 was shown.
            raw["krav"][0]["refs"] = [marked, writer.ref(2), dict(writer.ref(2), q="2 uttag")]
            save(path, dict(record, answer=json.dumps(raw)))
        compare.main([str(fast_run), step])
        failed = 0 if step == "frame" else 2
        assert f"quotes that fail the check: old 0, new {failed}" in capsys.readouterr().out
        if step == "list-1-a":
            raw["sidor"][0]["d"] = "D2"
            save(path, dict(record, answer=json.dumps(raw)))
            with pytest.raises(ValueError, match="scope"):
                compare.main([str(fast_run), step])


@pytest.mark.parametrize("fast_run", ["quality"], indirect=True)
def test_quality_checks_provider_shape_and_rederives_the_correction(fast_run):
    report = load(fast_run / "report.json")
    assert report["integrated"]["corrections"] == {"posts-2": {"unused_pct": "2.1"}}
    out = measure(fast_run)
    assert not out["gaps"] and out["checks"]["local_corrections"] and whole.fresh_trial(fast_run)
    assert out["checks"]["quality_review"]
    assert out["checks"]["tally_routes"] and out["checks"]["extracted_tallies_resolved"]
    assert report["integrated"]["closing"]["unresolved_tallies"] == []
    assert out["sources"]["list"]["raw"] == 5 and not out["sources"]["failed"]
    list_call = load(next((fast_run / "calls").glob("*-list-1-b.json")))
    with pytest.raises(ValueError):
        whole.fast_generation(list_call, load(fast_run / "intake.json"))
    call = load(next((fast_run / "calls").glob("*-posts-2.json")))
    assert "pctOf" in json.loads(call["answer"])["posts"][0]
    assert "pctOf" not in load(fast_run / "bundle.json")["posts"][1]
    for bad in ({}, {"posts-2": {"unused_pct": "1.1"}}, {"frame": {"conflict": "K3"}}):
        report["integrated"]["corrections"] = bad
        save(fast_run / "report.json", report)
        damaged = measure(fast_run)
        assert not damaged["checks"]["local_corrections"] and not whole.fresh_trial(fast_run)


@pytest.mark.parametrize("fast_run", ["quality"], indirect=True)
def test_quality_requires_unchanged_raw_replies_and_verified_material_ids(fast_run):
    bundle = load(fast_run / "bundle.json")
    item = next(p for p in bundle["products"] if p["materialIds"] == ["K5"])
    item["materialIds"] = ["K4"]
    save(fast_run / "bundle.json", bundle)
    damaged = measure(fast_run)
    assert not any(damaged["checks"][k] for k in ("products_delivered", "quantities_resolved", "quality_review"))
    assert not whole.fresh_trial(fast_run)
    item["materialIds"] = ["K5"]
    save(fast_run / "bundle.json", bundle)
    path = next((fast_run / "calls").glob("*-posts-2.json"))
    record = load(path)
    raw = json.loads(record["answer"])
    del raw["posts"][0]["pctOf"]
    save(path, dict(record, answer=json.dumps(raw)))
    refresh(fast_run)
    checks = measure(fast_run)["checks"]
    assert not checks["attempt_links"] and not checks["local_corrections"] and not whole.fresh_trial(fast_run)


def test_quality_continuation_needs_the_exact_supplied_ending_and_checked_local_evidence():
    doc = {"id": "D1", "kind": "pdf", "pages": [{"p": 1}, {"p": 2}]}
    boxes = {"D1": [[[0, 0, 1, 1, "Innan provet"]], [[0, 0, 1, 1, "Lämna protokoll"]]]}
    prior, here = dict(writer.ref(1), q="Innan provet"), dict(writer.ref(1), p=2, q="Lämna protokoll")
    row = {"text": "Lämna protokoll innan provet", "cat": "arbete", "refs": [prior, here]}
    part = operations.part("SIDBYTE", {"refs": [prior]})
    calls = {"list-2": {"request": {"contents": [{"parts": [part]}]}}}
    answer = {"sidor": [{"d": "D1", "p": 2}], "krav": [row], "tallies": []}

    def verified():
        return whole.page_breaks(calls, {"list-2": answer}, {"files": [doc]}, boxes)

    extras = verified()
    assert extras == {"list-2": prior}
    out = {"checks": {}}
    audit = {"origins": {"K1": {"step": "list-2", "position": 1}}, "unsourced": []}
    whole.origins({"krav": [dict(row, id="K1")]}, {"list-2": answer}, {"integrated": audit, "dropped": []},
                  boxes, out, set(), fast=True, extras=extras)
    assert out["checks"]["row_origins"]
    for refs in ([prior], [prior, prior, here], [dict(prior, q="provet"), here], [prior, dict(here, q="fel")]):
        answer["krav"] = [dict(row, refs=refs)]
        with pytest.raises(ValueError):
            verified()
    answer["krav"] = [row]
    answer["tallies"] = [{"src": prior}]
    with pytest.raises(ValueError):
        verified()
    answer["tallies"] = []
    part["text"] = part["text"].replace("Innan ", "")
    with pytest.raises(ValueError):
        verified()


@pytest.mark.parametrize("fast_run", ["quality conflict"], indirect=True)
def test_quality_conflict_preserves_other_links_but_cannot_pass(fast_run):
    out = measure(fast_run)
    checks = out["checks"]
    assert not out["gaps"] and checks["producer_replay"] and checks["local_corrections"] and checks["quality_review"]
    assert checks["requirement_totals"] and checks["post_assignments"] and checks["post_quantities"]
    assert out["estimate"]["unmapped"] == out["estimate"]["unresolved"] == 1
    assert not checks["linked"] and not checks["dispositions"] and not whole.fresh_trial(fast_run)


@pytest.mark.parametrize("fast_run", ["quality partial", "quality borrowed link"], indirect=True)
def test_quality_purchase_for_one_material_cannot_cover_its_neighbour(fast_run):
    out = measure(fast_run)
    assert not out["gaps"] and out["checks"]["availability"] and out["checks"]["producer_replay"]
    assert out["checks"]["quality_review"]
    assert load(fast_run / "report.json")["integrated"]["closing"]["missing_materials"] == {"2.1": ["K5"]}
    assert out["estimate"]["unresolved"] == 3 and not out["checks"]["quantities_resolved"]
    assert not whole.fresh_trial(fast_run)


@pytest.mark.parametrize("fast_run", ["quality citation"], indirect=True)
def test_quality_does_not_hide_a_rejected_citation(fast_run):
    out = measure(fast_run)
    assert not out["gaps"] and out["checks"]["local_corrections"] and out["checks"]["producer_replay"]
    assert out["sources"]["failed_answers"]["dropped"] == out["sources"]["failed"] == 1
    assert not out["checks"]["sources_within_1_in_200"] and not whole.fresh_trial(fast_run)
    record = load(next((fast_run / "calls").glob("*-frame.json")))
    part = record["request"]["contents"][0]["parts"][1]
    rows = json.loads(part["text"].partition("\n")[2])
    rows[1]["refs"][0]["cite"] = rows[0]["refs"][0]["cite"]
    part.update(operations.part("KRAV", rows))
    with pytest.raises(ValueError, match="ambiguous"):
        whole.fast_generation(record, load(fast_run / "intake.json"), quality=True)


@pytest.mark.parametrize(("fast_run", "status"), [
    ("quality invalid", "invalid"), ("quality routed", "conflict"), ("quality aside", "aside"),
], indirect=["fast_run"])
def test_quality_requires_actual_quantity_delivery_to_the_intended_post(fast_run, status):
    out = measure(fast_run)
    assert not out["gaps"] and out["checks"]["producer_replay"] and out["checks"]["tally_routes"]
    assert out["checks"]["quality_review"] and out["estimate"]["unresolved_tallies"] == 1
    assert not out["checks"]["extracted_tallies_resolved"] and not whole.fresh_trial(fast_run)
    report = load(fast_run / "report.json")
    route, = report["integrated"]["tally_plan"]["observations"]
    assert route["status"] == status and route["context"] == ["2"]
    if status == "conflict":
        assert route["posts"] == ["1.1"] and route["delivered"] == ["2.1"]
    if status == "aside":
        assert report["integrated"]["corrections"] == {}
    route["status"] = "matched"
    report["integrated"]["closing"]["unresolved_tallies"] = []
    save(fast_run / "report.json", report)
    checks = measure(fast_run)["checks"]
    assert not checks["tally_routes"] and not checks["extracted_tallies_resolved"]


@pytest.mark.parametrize("fast_run", [
    "quality quantity", "quality demoted", "quality additional", "quality different source",
], indirect=True)
def test_quality_matched_route_still_needs_one_supported_quantity(fast_run):
    out = measure(fast_run)
    assert not out["gaps"] and out["checks"]["producer_replay"] and out["checks"]["tally_routes"]
    report, bundle = load(fast_run / "report.json"), load(fast_run / "bundle.json")
    route, = report["integrated"]["tally_plan"]["observations"]
    assert route["status"] == "matched" and route["delivered"] == ["2.1"]
    assert report["integrated"]["closing"]["unresolved_tallies"] == [1]
    assert out["checks"]["tally_reconciliation"]
    assert bundle["qualityReview"]["unresolvedTallies"] == 1
    assert any(f["id"].startswith("tally-") and f["posts"] == ["2.1"] and f["refs"] for f in bundle["flags"])
    assert not out["checks"]["extracted_tallies_resolved"] and not whole.fresh_trial(fast_run)
    # Even a consistent-looking report and UI must not substitute for the actual line and its checked sources.
    bundle["qualityReview"]["unresolvedTallies"] = 0
    report["integrated"]["closing"]["unresolved_tallies"] = []
    save(fast_run / "bundle.json", bundle)
    save(fast_run / "report.json", report)
    checks = measure(fast_run)["checks"]
    assert checks["tally_routes"] and not checks["tally_reconciliation"] and not checks["quality_review"]
    assert not checks["extracted_tallies_resolved"]


def check_calculation(fast_run, code, total=None, delta=None):
    out = measure(fast_run)
    checks = out["checks"]
    assert not out["gaps"] and checks["producer_replay"] and checks["tally_routes"]
    assert checks["tally_reconciliation"] and checks["quality_review"]
    bundle = load(fast_run / "bundle.json")
    c = bundle["qualityReview"]["calculations"]["2.1"]
    assert (c["code"], c["total"], c["delta"]) == (code, total, delta)
    supported = code == "supported"
    assert out["estimate"]["unresolved_tallies"] == (0 if supported else len(c["parts"]))
    assert checks["extracted_tallies_resolved"] is supported
    assert checks["tallies_delivered"]
    return bundle


@pytest.mark.parametrize("fast_run", ["quality sum missing", "quality sum dropped", "quality sum qualification",
                                      "quality sum guidance"], indirect=True)
def test_rejected_sum_retains_every_citation_for_review(fast_run):
    bundle = check_calculation(fast_run, "source")
    counts = next(t for t in bundle["tables"] if t["id"] == "counts")
    rows = [r for r in counts["rows"] if r["posts"] == ["2.1"]]
    assert len(rows) == 2
    flagged = [r for flag in bundle["flags"] if flag["id"].startswith("tally-") for r in flag["refs"]]
    for row in rows:
        assert row["refs"] and all(ref in flagged for ref in row["refs"])


@pytest.mark.parametrize("fast_run", ["quality sum repeated", "quality sum unchecked"], indirect=True)
def test_repeated_or_unclassified_terms_remain_unresolved(fast_run):
    check_calculation(fast_run, "partial")


@pytest.mark.parametrize("fast_run", ["quality sum spanning"], indirect=True)
def test_a_second_post_using_a_longer_quote_blocks_the_sum(fast_run):
    bundle = check_calculation(fast_run, "overlap")
    assert [p["lvl"] for p in bundle["posts"]] == ["B", "A"]


@pytest.mark.parametrize("fast_run", ["quality sum conflict"], indirect=True)
def test_conflicting_comparison_blocks_a_fresh_trial_even_when_the_proposal_adds_up(fast_run):
    check_calculation(fast_run, "conflict", 8, 0)
    assert not whole.fresh_trial(fast_run)


@pytest.mark.parametrize("fast_run", ["quality sum schedule"], indirect=True)
def test_quality_forged_sum_or_final_evidence_cannot_agree_by_rewriting_report_and_bundle(fast_run):
    check_calculation(fast_run, "supported", 8, 0)
    assert whole.fresh_trial(fast_run)
    original = (fast_run / "bundle.json").read_bytes(), (fast_run / "report.json").read_bytes()
    for edit in (lambda c: c.update(total=16), lambda c: c["parts"].pop(),
                 lambda c: c["parts"][0].update(row="n3"), lambda c: c["parts"][2].update(role="add")):
        bundle, report = map(json.loads, original)
        for inventory in (bundle["qualityReview"], report["integrated"]["closing"]):
            edit(inventory["calculations"]["2.1"])
        save(fast_run / "bundle.json", bundle)
        save(fast_run / "report.json", report)
        checks = measure(fast_run)["checks"]
        assert checks["tally_routes"] and not checks["tally_reconciliation"]
        assert not checks["quality_review"] and not checks["extracted_tallies_resolved"]
    bundle, report = map(json.loads, original)
    save(fast_run / "report.json", report)
    for target in (bundle["posts"][1], bundle["tables"][0]["rows"][1]):
        old = target["lvl"]
        target["lvl"] = "A"
        save(fast_run / "bundle.json", bundle)
        out = measure(fast_run)
        assert not out["checks"]["tally_reconciliation"] and not out["checks"]["extracted_tallies_resolved"]
        assert out["estimate"]["unresolved_tallies"] == 3
        target["lvl"] = old


@pytest.mark.parametrize("fast_run", ["quality sum wrong"], indirect=True)
def test_quality_cannot_fix_the_answer_only_in_the_final_post(fast_run):
    bundle = check_calculation(fast_run, "delta", 8, 1)
    report = load(fast_run / "report.json")
    post = bundle["posts"][1]
    post.update(q=8, lvl="R")
    post.pop("quantityReason")
    closing, review = report["integrated"]["closing"], bundle["qualityReview"]
    for data in (closing, review):
        data["calculations"]["2.1"].update(status="supported", code="supported", reason="", proposed=8, delta=0.0)
    closing["unresolved_tallies"], review["unresolvedTallies"] = [], 0
    save(fast_run / "bundle.json", bundle)
    save(fast_run / "report.json", report)
    out = measure(fast_run)
    assert out["estimate"]["unresolved_tallies"] == 3
    assert not out["checks"]["tally_reconciliation"] and not out["checks"]["extracted_tallies_resolved"]


@pytest.mark.parametrize("fast_run", ["quality"], indirect=True)
def test_ungrouped_installation_requires_a_supply_review_even_without_material_ids(fast_run):
    bundle = load(fast_run / "bundle.json")
    assert bundle["products"][0]["materialIds"] == []
    assert measure(fast_run)["checks"]["supply_review"]
    flag, = [f for f in bundle["flags"] if f["id"] == "supply-1/P1"]
    bundle["flags"].remove(flag)
    save(fast_run / "bundle.json", bundle)
    checks = measure(fast_run)["checks"]
    assert checks["purchase_evidence"] and not checks["supply_review"] and not checks["availability"]


@pytest.mark.parametrize("fast_run", ["quality sum supply"], indirect=True)
def test_quality_separate_purchase_quote_does_not_settle_supply_responsibility(fast_run):
    out = measure(fast_run)
    assert not out["gaps"] and out["checks"]["supply_review"] and out["checks"]["extracted_tallies_resolved"]
    bundle = load(fast_run / "bundle.json")
    post, product = bundle["posts"][1], bundle["products"][1]
    assert post["q"] == 12 and product["q"] == 8 and product["lvl"] == "B"
    [flag] = [f for f in bundle["flags"] if f["id"] == "supply-" + product["id"]]
    assert flag["internal"] and flag["refs"] == product["refs"] + post["qtyRefs"]
    flag["refs"].pop(0)
    save(fast_run / "bundle.json", bundle)
    checks = measure(fast_run)["checks"]
    assert checks["purchase_evidence"] and not checks["supply_review"] and not checks["availability"]


@pytest.mark.parametrize("fast_run", ["quality duplicate", "quality repeated citation"], indirect=True)
def test_quality_duplicate_products_are_visible_and_cannot_cover_a_material(fast_run):
    out = measure(fast_run)
    assert not out["gaps"] and out["checks"]["producer_replay"] and out["checks"]["purchase_evidence"]
    assert out["estimate"]["duplicate_purchases"] == 2 and not out["checks"]["quantities_resolved"]
    assert not whole.fresh_trial(fast_run)
    bundle = load(fast_run / "bundle.json")
    assert bundle["qualityReview"]["missingMaterials"] == {"2.1": ["K4"]}
    assert sum(f["id"].startswith("duplicate-purchase-") for f in bundle["flags"]) == 1
    report = load(fast_run / "report.json")
    report["integrated"]["closing"]["duplicate_purchases"] = []
    save(fast_run / "report.json", report)
    assert not measure(fast_run)["checks"]["purchase_evidence"]


@pytest.mark.parametrize(("fast_run", "documented"), [
    ("quality unsupported", False), ("quality purchase estimate", True), ("quality shared estimate", True),
], indirect=["fast_run"])
def test_quality_counts_assumptions_after_product_demotion(fast_run, documented):
    out = measure(fast_run)
    checks = out["checks"]
    assert not out["gaps"] and all(checks[k] for k in ("producer_replay", "quality_review", "purchase_evidence"))
    assert checks["assumptions_documented"] is documented and checks["quantities_resolved"]
    assert out["estimate"]["undocumented_purchases"] == int(not documented)
    bundle = load(fast_run / "bundle.json")
    assert bundle["qualityReview"]["assumedPurchases"] == out["estimate"]["assumed_purchases"] == 1
    assert sum(f["id"].startswith("assumed-purchase-") for f in bundle["flags"]) == 1
    assert whole.fresh_trial(fast_run) == (documented and checks["extracted_tallies_resolved"])
    bundle["qualityReview"]["assumedPurchases"] = 0
    bundle["flags"] = [f for f in bundle["flags"] if not f["id"].startswith("assumed-purchase-")]
    save(fast_run / "bundle.json", bundle)
    damaged = measure(fast_run)["checks"]
    assert not damaged["quality_review"] and not damaged["flags_delivered"]
    if not documented:
        # A fabricated promotion can make the report, bundle, flags and counts agree with the unverified raw claim.
        product, = [p for p in bundle["products"] if p["lvl"] == "A"]
        product["lvl"] = "B"
        product.pop("quantityReason", None)
        report = load(fast_run / "report.json")
        report["integrated"]["closing"].update(assumed_purchases=[], undocumented_purchases=[])
        save(fast_run / "bundle.json", bundle)
        save(fast_run / "report.json", report)
        checks = measure(fast_run)["checks"]
        assert not checks["purchase_evidence"] and not checks["assumptions_documented"]


def test_fast_replay_checks_expanded_occurrences_and_mixed_schemas(fast_run):
    out, data = whole.measure(fast_run, {}, False, False)
    assert not out["gaps"] and out["checks"]["integrated_calls"] and whole.fresh_trial(fast_run)
    assert {"drawing", "extract_fast"} <= data["configs"].keys()
    assert out["records"]["questions"] == 6 and not out["records"]["by_stage"]["embed"]
    assert out["sources"]["list"]["raw"] == 3 and not out["sources"]["failed"]
    # Eight Flash receipts (including the overflow) and two decision receipts.
    assert out["cost"]["gateway_usd"] == 0.0001408
    assert out["cost"]["known_usage_usd"] == pytest.approx(0.0001408)
    assert load(fast_run / "report.json")["integrated"]["origins"]["K3"] == {"step": "list-1-b", "position": 2}
    section = load(next((fast_run / "calls").glob("*-posts-2.json")))
    parts = section["request"]["contents"][0]["parts"]
    assert sum("inline_data" in p for p in parts) == 1 and "--- D1 sida" not in parts[1]["text"]
    ram = json.loads(parts[-2]["text"].removeprefix("RAM\n"))
    assert ram["tables"][0]["rows"][0]["refs"] == [writer.ref(1)]


@pytest.mark.parametrize("fast_run", ["bad citation"], indirect=True)
def test_fast_freshness_counts_rejected_citations_even_after_correction(fast_run):
    out = measure(fast_run)
    assert not out["gaps"] and all(out["checks"][k] for k in whole.EVIDENCE)
    assert out["sources"]["failed"] == 1
    assert out["checks"]["sources_within_1_in_200"] is False and not whole.fresh_trial(fast_run)


def test_fast_freshness_rejects_server_alone_exceeding_time_limit(fast_run):
    events = read_lines(fast_run / "events.jsonl")
    events[-1]["at"] = (datetime.fromisoformat(events[0]["at"]) + timedelta(seconds=605)).isoformat()
    write_lines(fast_run / "events.jsonl", events)
    meta = load(fast_run / "run.json")
    meta["invocations"][0]["seconds"] = 605
    save(fast_run / "run.json", meta)
    save(fast_run / "report.json", dict(load(fast_run / "report.json"), wall_seconds=605))
    out = measure(fast_run)
    assert not out["gaps"] and all(out["checks"][k] for k in whole.EVIDENCE)
    assert out["checks"]["upload_to_open"] is False and not whole.fresh_trial(fast_run)


@pytest.mark.parametrize(("output_rate", "bill", "allowed"), [(8_750, 5, True), (8_750.125, 5.000002, False)])
def test_fast_freshness_includes_exactly_five_dollars(fast_run, monkeypatch, output_rate, bill, allowed):
    # At these invented rates 108 input tokens cost $4.86 and 16 output tokens cost $0.14 or $0.140002.
    monkeypatch.setattr(whole, "PRICES", [dict(p, input=45_000, output=output_rate) for p in whole.PRICES])
    rows = read_lines(fast_run / "attempts.jsonl")
    rows[-1]["spent_usd"] = round(rows[0]["spent_usd"] + bill, 10)
    write_lines(fast_run / "attempts.jsonl", rows)
    refresh(fast_run)
    out = measure(fast_run)
    assert not out["gaps"] and all(out["checks"][k] for k in whole.EVIDENCE)
    assert out["cost"]["reconciled"] and out["cost"]["gateway_usd"] == bill
    assert out["cost"]["uncached_within_5_usd"] is allowed
    assert out["checks"]["gateway_within_5_usd"] is allowed
    assert whole.fresh_trial(fast_run) is allowed


@pytest.mark.parametrize("overflow", [True, False])
def test_fast_ledger_binds_overflow_and_decision_answers(fast_run, overflow):
    if overflow:
        path = next((fast_run / "calls").glob("*.incomplete.json"))
        call = load(path)
        save(path, dict(call, answer=""))
        marker = {"file": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
        save(fast_run / "splits" / "list-1.json", marker)
        report = load(fast_run / "report.json")
        report["integrated"]["splits"]["list-1"] = marker
        save(fast_run / "report.json", report)
    else:
        path = next((fast_run / "calls").glob("*-decision-price-001.json"))
        call = load(path)
        reply = json.loads(call["answer"])
        reply["probabilities"]["K1"] = 0.95
        save(path, dict(call, answer=json.dumps(reply)))
    refresh(fast_run)
    checks = measure(fast_run)["checks"]
    assert checks["committed_splits"] and not checks["attempt_links"]
    assert not whole.fresh_trial(fast_run)


@pytest.mark.parametrize(("step", "fault"), [
    ("list-1-b", "extra raw field"), ("list-1-b", "wrong schema"), ("frame", "KRAV"), ("frame", "SIDOR"),
    ("frame", "ANTAL"), ("frame", "RÅD"), ("frame", "raw page"), ("frame", "citation"),
    ("decision-pair-001", "reversed pair"), ("decision-price-001", "question"), ("posts-2", "picture"),
    ("posts-2", "RAM"),
])
def test_fast_tampering_fails_even_with_refreshed_digests(fast_run, step, fault):
    path = next((fast_run / "calls").glob(f"*-{step}.json"))
    call = load(path)
    request, reply = call["request"], json.loads(call["answer"])
    if fault == "extra raw field":
        reply["krav"][0]["also"][0]["refs"] = [writer.ref(2)]
    elif fault == "wrong schema":
        request["generationConfig"]["responseSchema"] = operations.evidence.schema("extract_fast")
    elif fault == "citation":
        reply["fill"][0]["src"]["q"] = "2 uttag"
    elif fault == "question":
        request["questions"]["K2"] = request["questions"]["K1"]
    elif fault == "reversed pair":
        request["questions"]["K2_K1"] = request["questions"].pop("K1_K2")
        reply["probabilities"]["K2_K1"] = reply["probabilities"].pop("K1_K2")
    else:
        parts = request["contents"][0]["parts"]
        if fault == "raw page":
            parts.insert(1, {"text": "FÖRFRÅGNINGSUNDERLAG"})
        elif fault == "picture":
            parts.remove(next(p for p in parts if "inline_data" in p))
        else:
            part = next(p for p in parts if p.get("text", "").startswith(fault + "\n"))
            part["text"] = fault + "\n[]"
    save(path, dict(call, answer=json.dumps(reply)))
    rows = read_lines(fast_run / "attempts.jsonl")
    for row in rows:
        if row.get("step") == step:
            row["inputs_sha256"] = operations.input_digest(request, call["takes"])
            if row["event"] == "end" and row["status"] == 200:
                row["answer_sha256"] = hashlib.sha256(json.dumps(reply).encode()).hexdigest()
    write_lines(fast_run / "attempts.jsonl", rows)
    refresh(fast_run)
    checks = measure(fast_run)["checks"]
    if step.startswith("list-"):
        assert not checks["stage_coverage"]
    else:
        assert checks["attempt_links"] and not checks["request_inputs"]
    assert not whole.fresh_trial(fast_run)


def test_replay_needs_all_four_sidecars_even_when_the_bundle_and_report_match(fast_run, monkeypatch):
    files = writer.run.rebuild(fast_run)
    monkeypatch.setattr(writer.run, "rebuild", lambda _: files.copy())
    assert whole.fresh_trial(fast_run)
    overlap = files.pop("b/overlaps.json")
    assert not whole.fresh_trial(fast_run)
    files["b/overlaps.json"] = overlap + b" "
    assert not whole.fresh_trial(fast_run)
    files["b/overlaps.json"] = overlap
    files["run.json"] = (fast_run / "run.json").read_bytes()
    assert not whole.fresh_trial(fast_run)


def test_rebuild_detects_partial_delivery_and_missing_sidecar(pilot, monkeypatch):
    tender = Path(pilot["args"][0])
    (tender / "Hus 3.pdf").write_bytes((tender / "Hus 2.pdf").read_bytes())
    folder = settled(pilot, monkeypatch)
    assert whole.fresh_trial(folder)
    path = folder / "bundle.json"
    original = path.read_bytes()
    for key in ("products", "tallies", "posts"):
        bundle = load(path)
        if key == "tallies":
            next(t for t in bundle["tables"] if t["id"] == "counts")["rows"].pop()
        elif key == "posts":
            bundle["posts"][0]["refs"] = bundle["posts"][1]["refs"]
        else:
            bundle["products"].pop()
        save(path, bundle)
        checks = whole.measure(folder, {}, False, False)[0]["checks"]
        assert not checks[key + "_delivered"] and not checks["producer_replay"]
        assert not whole.fresh_trial(folder)
        path.write_bytes(original)
    (folder / "b/guides.json").unlink()
    assert not whole.fresh_trial(folder)


@pytest.mark.parametrize("given", [True, False])
def test_actual_table_source_slots_ignore_arbitrary_cell_keys(pilot, monkeypatch, given):
    def answer(step, request):
        result = writer.reply(step, request)
        if step == "frame":
            row = {"id": "T", "lvl": "B", "cells": [{"k": "refs", "number": 10}],
                   "refs": [writer.ref(1)] if given else [], "posts": ["1.1"]}
            result["tables"] = [{"id": "table", "title": "Common", "cols": [{"k": "refs", "label": "q"}],
                                 "rows": [row]}]
        return result

    pilot["reply"] = answer
    folder = settled(pilot, monkeypatch)
    result = whole.measure(folder, {}, False, False)[0]
    assert result["checks"]["producer_replay"] and result["checks"]["final_locations"]
    assert result["checks"]["sources_within_1_in_200"] is given
    assert result["sources"]["failed"] == int(not given) and result["sources"]["total"] == 15


@pytest.mark.parametrize("step", ["list-1", "review", "posts-2"])
def test_removed_required_operation_still_fails_with_updated_hashes_and_meter(pilot, monkeypatch, step):
    folder = settled(pilot, monkeypatch)
    assert whole.fresh_trial(folder)
    next((folder / "calls").glob(f"*-{step}.json")).unlink()
    for name in ("attempts.jsonl", "events.jsonl"):
        rows = [r for r in read_lines(folder / name) if r.get("step") != step]
        if name == "attempts.jsonl":
            settle_meter(rows)
        write_lines(folder / name, rows)
    refresh(folder)
    result = whole.measure(folder, {}, False, False)[0]
    assert result["cost"]["reconciled"] and not result["checks"]["stage_coverage"]
    assert not whole.fresh_trial(folder)


@pytest.mark.parametrize("change", ["text", "attachment"])
def test_tampering_with_page_inputs_fails_replay_even_without_optional_digest(pilot, monkeypatch, change):
    folder = settled(pilot, monkeypatch)
    path = next((folder / "calls").glob("*-list-1.json"))
    call = load(path)
    parts = call["request"]["contents"][0]["parts"]
    if change == "text":
        parts[1]["text"] += "\n[3] hidden"
    else:
        next(p for p in parts if "inline_data" in p)["inline_data"]["sha256"] = "0" * 64
    save(path, call)
    refresh(folder)
    rows = read_lines(folder / "attempts.jsonl")
    for row in rows:
        row.pop("inputs_sha256", None)
    write_lines(folder / "attempts.jsonl", rows)
    result = whole.measure(folder, {}, False, False)[0]
    assert result["checks"]["attempt_links"] and not result["checks"]["request_inputs"]
    assert not result["checks"]["producer_replay"] and not whole.fresh_trial(folder)


def test_no_form_stage_is_required_when_no_page_is_a_form_candidate(pilot, monkeypatch):
    def answer(step, request):
        result = writer.reply(step, request)
        for page in result.get("sidor", []):
            page["form"] = False
        return result

    pilot["reply"] = answer
    folder = settled(pilot, monkeypatch)
    assert not any(step.startswith("form-") for step in pilot["sent"])
    assert whole.fresh_trial(folder)


workbook_form = writer.workbook_form
checkbox_form = writer.checkbox_form


def test_quality_form_retry_keeps_confirmed_text_but_uses_only_the_retried_prices(pilot, workbook_form, monkeypatch):
    import openpyxl
    from test_workbook import UNLOCKED

    book = openpyxl.load_workbook(workbook_form)
    book.worksheets[1]["A3"].protection = UNLOCKED
    book.save(workbook_form)
    reply, raw = pilot["reply"], []

    def omit_label(step, request):
        answer = reply(step, request)
        if step == "form-1":
            fields = answer["form"]
            for f in fields:
                f["refs"][0]["q"] = "A3: Uttag"
            if not raw:
                fields[1]["refs"][1]["d"] = "D1"
                fields.insert(0, dict(fields[0], cell="2!A3", kind="text", unit="", refs=fields[0]["refs"][:1]))
            raw.append(answer)
        return answer

    pilot["reply"] = omit_label
    folder = fast_upload(pilot, monkeypatch, "quality")
    workbook_form.unlink()
    failed, accepted = sorted((load(p) for p in (folder / "calls").glob("*-form-1*.json")), key=lambda c: c["retry"])
    assert [json.loads(c["answer"]) for c in (failed, accepted)] == raw
    assert accepted["prior_form"] == failed["attempt_ids"]
    out = measure(folder)
    assert not out["gaps"] and out["checks"]["producer_replay"] and out["checks"]["form_delivered"]
    assert out["checks"]["verified_sources"] and out["sources"]["failed_answers"]["dropped"] == 1
    assert out["form"]["recovered"] == 1
    a, b, c = load(folder / "bundle.json")["anbud"]["sections"][0]["fields"]
    assert [f["cell"] for f in (a, b, c)] == ["2!A3", "2!B3", "2!C3"]
    assert a["kind"] == "text" and a["src"] == b["src"] == c["src"]
    assert [f["columnSrc"] for f in (b, c)] == [f["refs"][1] for f in raw[1]["form"]]
    with pytest.raises(ValueError):
        operations.prior_form(accepted, [dict(failed, invocation="another")])


@pytest.mark.parametrize("retained", [0, 1, 3])
def test_quality_recovers_only_missing_checked_controls(pilot, checkbox_form, monkeypatch, retained):
    path, fields = checkbox_form
    known = [f for f in fields if "cell" not in f][:retained]
    fields[:] = [f for f in fields if "cell" in f or f in known]
    folder = fast_upload(pilot, monkeypatch, "quality")
    path.unlink()
    out = measure(folder)
    assert not out["gaps"] and whole.fresh_trial(folder)
    assert out["form"]["questions"] == 3 and out["form"]["unverified_reviews"] == 0
    assert out["form"]["fields"] == out["form"]["cells"] == 100
    [inventory] = load(folder / "report.json")["integrated"]["forms"]
    assert len(inventory.get("questions", [])) == retained
    reviews = inventory.get("review", [])
    assert len(reviews) == 3 - retained
    assert sorted(q["label"] for q in [*inventory.get("questions", []), *reviews]) == ["Val 26", "Val 48", "Val 49"]
    if reviews:
        bundle = load(folder / "bundle.json")
        flag, = [f for f in bundle["flags"] if f["id"] == reviews[0]["flag"]]
        assert flag["internal"] and flag["refs"] == reviews[0]["refs"] and not flag["posts"]
        flag["internal"] = False
        save(folder / "bundle.json", bundle)
        assert not measure(folder)["checks"]["form_delivered"] and not whole.fresh_trial(folder)


@pytest.mark.parametrize("label", ["Förlängning", "Val 48987 kr", ""])
def test_quality_hidden_style_is_review_only_with_no_prefill_or_guessed_source(pilot, workbook_form,
                                                                              monkeypatch, label):
    import openpyxl
    from test_workbook import HIGHLIGHT, UNLOCKED

    book = openpyxl.load_workbook(workbook_form)
    ws = book.worksheets[1]
    ws["B3"].fill = HIGHLIGHT
    ws["A5"], ws["B5"], ws["B5"].fill = label, "Privat värde", HIGHLIGHT
    ws["B6"], ws["B6"].fill, ws["B6"].protection = "=1+2", HIGHLIGHT, UNLOCKED
    ws["B7"].fill = HIGHLIGHT
    ws["B8"].protection = UNLOCKED
    for r in (6, 7, 8):
        ws.row_dimensions[r].hidden = True
    book.save(workbook_form)
    folder = fast_upload(pilot, monkeypatch, "quality")
    workbook_form.unlink()
    out = measure(folder)
    assert not out["gaps"] and out["checks"]["producer_replay"] and out["checks"]["verified_sources"]
    report, bundle = load(folder / "report.json"), load(folder / "bundle.json")
    [inventory] = report["integrated"]["forms"]
    [review] = inventory["review"]
    assert review["kind"] == "hidden" and review["sheet"] == 2 and review["anchor"] == "B5"
    [flag] = [f for f in bundle["flags"] if f["id"] == review["flag"]]
    assert flag["internal"] and "Privat värde" not in str(flag) and "48987" not in str(flag)
    assert inventory["cells"] == ["2!B3", "2!C3"]
    [section] = bundle["anbud"]["sections"]
    assert [f["cell"] for f in section["fields"]] == inventory["cells"]
    if label == "Förlängning":
        assert flag["refs"][0]["q"] == "A5: Förlängning"
        assert whole.fresh_trial(folder) and out["form"]["unverified_reviews"] == 0
        review["sheet"] = 1
        save(folder / "report.json", report)
        assert not measure(folder)["checks"]["form_delivered"]
    else:
        assert flag["refs"] == [] and out["form"]["unverified_reviews"] == 1
        assert not out["checks"]["form_retained"] and not whole.fresh_trial(folder)


@pytest.mark.parametrize("checkbox_form", ["truncated"], indirect=True)
def test_quality_does_not_assign_a_control_to_a_wrapped_fragment(pilot, checkbox_form, monkeypatch):
    path, raw = checkbox_form
    raw[:] = [f for f in raw if "cell" in f]
    folder = fast_upload(pilot, monkeypatch, "quality")
    path.unlink()
    out = measure(folder)
    assert out["form"]["questions"] == 3 and out["form"]["unverified_reviews"] == 1
    assert out["checks"]["producer_replay"] and not out["checks"]["form_retained"]
    [inventory] = load(folder / "report.json")["integrated"]["forms"]
    [ambiguous] = [r for r in inventory["review"] if not r["refs"]]
    assert "label" not in ambiguous and ambiguous["kind"] == "checkbox"
    [flag] = [f for f in load(folder / "bundle.json")["flags"] if f["id"] == ambiguous["flag"]]
    assert flag["internal"] and "Val 26" not in flag["title"] and not whole.fresh_trial(folder)


def test_checkbox_delivery_checks_the_same_printed_label_as_the_reader(pilot, checkbox_form, monkeypatch):
    _, raw = checkbox_form
    raw[26]["refs"][0]["q"] = "Val  26"
    folder = settled(pilot, monkeypatch)
    assert pilot["sent"].count("form-1") == 1
    assert load(folder / "bundle.json")["flags"][0]["refs"][0]["q"] == "Val 26"
    assert measure(folder)["checks"]["form_delivered"]


@pytest.mark.parametrize("checkbox_form", ["continuation", "truncated"], indirect=True)
def test_prior_acceptance_of_a_wrapped_fragment_cannot_certify_freshness(pilot, checkbox_form, monkeypatch):
    def prefix_only(file, boxes):
        return [[box[4].partition(": ")[0] for box in page] for page in boxes]

    with monkeypatch.context() as legacy:
        legacy.setattr("pipeline.integrated.whole_cells", prefix_only)
        folder = settled(pilot, legacy)
    monkeypatch.setattr(whole, "PRICES", TEST_RATES)
    assert pilot["sent"].count("form-1") == 1
    assert "invalid or missing form inventory" in measure(folder)["gaps"]
    assert not whole.fresh_trial(folder)


def test_checkbox_label_uses_the_masked_line_until_local_source_restoration(pilot, checkbox_form, monkeypatch):
    path, raw = checkbox_form
    with ZipFile(path) as book:
        files = {name: book.read(name) for name in book.namelist()}
    with ZipFile(path, "w") as book:
        for name, data in files.items():
            book.writestr(name, data.replace(b"Val 26", b"Val 48501 kr"))
    label = "Val [belopp maskerat] kr"
    raw[26]["label"] = raw[26]["refs"][0]["q"] = label
    folder = settled(pilot, monkeypatch)
    assert pilot["sent"].count("form-1") == 1
    for call in (folder / "calls").glob("*.json"):
        assert "Val 48501" not in json.dumps(load(call)["request"])
    flag = load(folder / "bundle.json")["flags"][0]
    assert label in flag["title"] and flag["refs"][0]["q"] == "Val 48501 kr"
    assert whole.fresh_trial(folder)


def test_form_delivery_requires_each_destination_and_each_internal_checkbox_question(pilot, checkbox_form, monkeypatch):
    folder = settled(pilot, monkeypatch)
    checkbox_form[0].unlink()
    result = measure(folder)
    assert not result["gaps"] and whole.fresh_trial(folder)
    assert all(result["checks"][k] for k in ("producer_replay", "form_retained", "cell_addresses",
                                             "verified_sources", "flags_delivered"))
    assert result["form"]["fields"] == result["form"]["cells"] == 100
    assert result["form"]["questions"] == result["closing"]["internal_flags"] == 3
    assert result["form"]["unmatched_raw"] == result["sources"]["failed"] == 0

    def tamper(name, change):
        path = folder / name
        before = path.read_bytes()
        data = load(path)
        change(data)
        save(path, data)
        checks = measure(folder)["checks"]
        assert not checks["producer_replay"] and not checks["form_retained"]
        path.write_bytes(before)

    tamper("bundle.json", lambda b: b["flags"].pop())
    tamper("bundle.json", lambda b: b["flags"][0].update(internal=False))
    tamper("bundle.json", lambda b: b["flags"][0].update(refs=b["flags"][1]["refs"]))
    tamper("bundle.json", lambda b: b["anbud"]["sections"][0]["fields"].pop())
    tamper("report.json", lambda r: r["integrated"]["forms"][0]["questions"].pop())
    tamper("report.json", lambda r: r["integrated"]["forms"][0]["questions"][1].update(anchor="C48:C50"))


def test_legacy_rejected_checkboxes_remain_a_rejected_attempt_on_replay(pilot, checkbox_form, monkeypatch):
    _, raw = checkbox_form
    original = pilot["reply"]

    def retry(step, request):
        if step == "form-1" and pilot["sent"].count(step) == 2:
            return {"form": [f for f in raw if "cell" in f]}
        return original(step, request)

    def strict(layout, fields, *_):
        whole.workbook.check_fields(layout, fields)
        return fields, []

    pilot["reply"] = retry
    with monkeypatch.context() as legacy:
        legacy.setattr(whole.workbook, "split_fields", strict)
        folder = settled(pilot, monkeypatch)
    assert pilot["sent"].count("form-1") == 2
    out = measure(folder)
    assert not out["gaps"] and out["checks"]["failed_source_inventory"] and out["checks"]["producer_replay"]
    assert out["form"]["fields"] == 100 and not out["form"]["questions"]


@pytest.mark.skipif(not hasattr(whole.check, "workbook_boxes"), reason="requires the revised workbook reader")
def test_masked_workbook_text_and_checked_original_source_survive_replay(pilot, workbook_form, monkeypatch):
    original = pilot["reply"]

    def answer(step, request):
        result = original(step, request)
        ref = dict(writer.ref(2), line=6, endLine=6, q="A4: [belopp maskerat] kr")
        if step == "list-1":
            result["krav"][1].update(text="Kontrollera 48 500 kr", refs=[ref])
        elif step == "review":
            result["checklist"][0]["refs"] = [ref]
        return result

    pilot["reply"] = answer
    folder = settled(pilot, monkeypatch)
    workbook_form.unlink()
    assert whole.fresh_trial(folder)


def measure(folder):
    return whole.measure(folder, {}, False, False)[0]


@pytest.mark.parametrize("support", [None, 3, 4])
def test_form_repeats_compare_the_checked_value_and_its_actual_source(pilot, monkeypatch, support):
    Path(pilot["args"][0], "Hus 2.pdf").write_bytes(pdf([
        "Installera 2 uttag", "Reserv 14 %", "Antal 14 st", "Antal 14 st"]))
    refs = [dict(writer.ref(2), line=2, endLine=2, q="14")]
    if support:
        refs.append(dict(writer.ref(2), line=support, endLine=support, q="Antal 14 st"))

    def answer(step, request):
        result = writer.reply(step, request)
        if step == "form-1":
            result["form"][0].update(label="Antal", unit="st", kind="number", answer={"value": "14", "refs": refs})
        return result

    pilot["reply"] = answer
    folder = settled(pilot, monkeypatch)
    out, private = whole.measure(folder, {}, False, False)
    assert out["checks"]["form_delivered"] and whole.fresh_trial(folder)
    field = load(folder / "bundle.json")["anbud"]["sections"][0]["fields"][0]
    [cell] = [item for item in private["cells"] if item[-3] == "B3"]
    if support:
        assert field["valueSrc"] == refs[1]
        assert cell[-1] == ("14", json.dumps(refs[1], sort_keys=True))
    else:
        assert field["kind"] == "number" and "valueSrc" not in field and cell[-1] is None


@pytest.mark.parametrize("case", ["printed", "documented", "downgraded"])
def test_shared_id_alone_cannot_document_a_quantity_after_source_checks(pilot, monkeypatch, case):
    quantity = 2 if case == "printed" else 20
    level = "A" if case == "documented" else "B"

    def answer(step, request):
        result = writer.reply(step, request)
        if step == "frame":
            values = dict(what="Uttag", value=quantity, unit="st")
            if level == "A":
                values.update(lo=15, hi=25, basis="Tio per del")
            cells = [{"k": k, "number" if isinstance(v, int) else "text": v} for k, v in values.items()]
            row = dict(id="S1", lvl=level, cells=cells, posts=["2.1"], refs=[writer.ref(2)])
            result["tables"] = [dict(id="shared", title="Antal", cols=[dict(k=k, label=k) for k in values],
                                     rows=[row])]
        if step == "posts-2":
            result["posts"][0].update(basis="S1", q=quantity, lvl=level)
        return result

    pilot["reply"] = answer
    folder = settled(pilot, monkeypatch)
    result = measure(folder)
    missing = case == "downgraded"
    assert result["checks"]["producer_replay"] and result["checks"]["flags_delivered"]
    assert result["checks"]["assumptions_documented"] is not missing
    assert whole.fresh_trial(folder) is not missing
    assert result["estimate"]["unsupported_assumptions"] == result["closing"]["internal_flags"] == int(missing)
    assert result["estimate"]["assumed_hours"] == (0 if case == "printed" else 40)


def test_partial_drawing_label_keeps_the_source_but_cannot_supply_a_count(pilot, monkeypatch):
    drawing = pdfium.PdfDocument(pdf(["Installera 1 uttag", "XL1", "L1", "L1", "Installera enligt ritning."]))
    drawing[0].set_mediabox(0, 0, 842, 1190)
    drawing.save(Path(pilot["args"][0]) / "Hus 1.pdf")
    drawing.close()
    ref = dict(writer.ref(1), line=2, endLine=2, q="L1")

    def answer(step, request):
        result = writer.reply(step, request)
        if step == "posts-1":
            result["posts"][0].update(refs=[ref], lvl="R", q=2)
        return result

    pilot["reply"] = answer
    folder = settled(pilot, monkeypatch)
    post = load(folder / "bundle.json")["posts"][0]
    assert post["refs"] == [dict(ref, partialLabel=True)] and post["lvl"] == "A"
    checks = measure(folder)["checks"]
    assert checks["producer_replay"] and checks["posts_delivered"] and not checks["assumptions_documented"]


@pytest.mark.parametrize(("quantity", "explicit", "basis"), [
    (2, False, False), (1, False, False), (1, True, False), (1, True, True),
])
def test_drawing_quantity_sources_and_discrepancies_are_generated_only_by_the_checker(
        pilot, monkeypatch, quantity, explicit, basis):
    drawing = pdfium.PdfDocument(pdf(["Installera 1 uttag", "L1", "L1", "Installera uttagen enligt ritning."]))
    drawing[0].set_mediabox(0, 0, 842, 1190)
    drawing.save(Path(pilot["args"][0]) / "Hus 1.pdf")
    drawing.close()
    ref = dict(writer.ref(1), line=2, endLine=2, q="L1")

    def answer(step, request):
        result = writer.reply(step, request)
        if step == "posts-1":
            post = result["posts"][0]
            post.update(refs=[ref], lvl="R", q=quantity)
            if explicit:
                post["qtyRefs"] = [ref]
            if basis:
                post["estimate"] = dict(lo=1, q=quantity, hi=2, basis="Räkna bara den första symbolen")
        return result

    pilot["reply"] = answer
    folder = settled(pilot, monkeypatch)
    path = folder / "bundle.json"
    bundle = load(path)
    assert bundle["posts"][0]["qtyRefs"] == [ref]
    needs_basis = quantity != 2 and not basis and hasattr(closing, "review_assumptions")
    assert len(bundle["flags"]) == int(quantity != 2) + int(needs_basis)
    out = measure(folder)
    assert not out["gaps"] and out["checks"]["producer_replay"] and out["checks"]["verified_sources"]
    assert out["checks"]["posts_delivered"] and out["checks"]["flags_delivered"]
    assert out["estimate"]["unsupported_assumptions"] == int(needs_basis)
    assert whole.fresh_trial(folder) is not needs_basis
    if quantity == 2:
        bundle["posts"][0].pop("qtyRefs")
    else:
        bundle["flags"].pop(0)
    save(path, bundle)
    checks = measure(folder)["checks"]
    assert not checks["posts_delivered" if quantity == 2 else "flags_delivered"]
    assert not checks["producer_replay"]


@pytest.mark.parametrize("documented", [True, False])
def test_general_assumption_without_a_source_is_distinct_from_a_missing_citation(pilot, monkeypatch, documented):
    header = dict(nr="1.2", sec="1", name="Förberedelser", krav=[])

    def answer(step, request):
        result = writer.reply(step, request)
        if step == "frame":
            result["outline"].append(header)
        if step == "posts-1":
            extra: dict = dict(header, q=2, t=1, unit="st", lvl="A", refs=[])
            if documented:
                extra.update(basis="Två liknande hus", note="Bekräfta på plats.",
                             estimate=dict(lo=1, q=2, hi=3, basis="Två liknande hus"))
            result["posts"].append(extra)
        return result

    pilot["reply"] = answer
    folder = settled(pilot, monkeypatch)
    result = measure(folder)
    assert not result["gaps"] and result["checks"]["producer_replay"] and result["checks"]["verified_sources"]
    assert result["sources"]["failed"] == 0 and result["sources"]["final_without_source"] >= 1
    assert result["estimate"]["unsupported_assumptions"] == result["closing"]["internal_flags"] == int(not documented)
    assert result["checks"]["assumptions_documented"] is documented and whole.fresh_trial(folder) is documented


@pytest.mark.skipif(not hasattr(closing, "review_assumptions"), reason="requires final support review")
@pytest.mark.parametrize("level", ["A", "B"])
def test_missing_basis_before_or_after_the_final_support_check_counts_once(pilot, monkeypatch, level):
    def answer(step, request):
        result = writer.reply(step, request)
        if step == "posts-2":
            result["posts"][0].update(q=120, lvl=level)
        return result

    pilot["reply"] = answer
    folder = settled(pilot, monkeypatch)
    result = measure(folder)
    checks = result["checks"]
    assert not result["gaps"] and checks["verified_sources"] and checks["producer_replay"]
    assert checks["flags_delivered"] and checks["support_levels"] and checks["posts_delivered"]
    assert result["closing"]["internal_flags"] == result["estimate"]["unsupported_assumptions"] == 1
    assert not checks["assumptions_documented"] and not whole.fresh_trial(folder)
    report = load(folder / "report.json")
    assert report["integrated"]["closing"].pop("assumptions") == ["2.1"]
    save(folder / "report.json", report)
    result = measure(folder)
    assert result["estimate"]["unsupported_assumptions"] == 1 and not result["checks"]["producer_replay"]


@pytest.mark.parametrize("case", ["zero", "purchase", "base"])
def test_unavailable_posts_and_dependent_percentages_get_no_pricing_credit(pilot, monkeypatch, case):
    def answer(step, request):
        result = writer.reply(step, request)
        if case == "purchase" and step == "list-1":
            result["krav"][0]["cat"] = "material"
        if step == "posts-1":
            if case == "purchase":
                result["products"] = []
            else:
                result["posts"][0]["t"] = 0
        if step == "posts-2" and case == "base":
            result["posts"][0].update(q=None, unit="%", t=0.1, pctOf={"posts": ["1.1"], "label": "Tillägg"})
        return result

    pilot["reply"] = answer
    folder = settled(pilot, monkeypatch)
    result = measure(folder)
    assert result["checks"]["producer_replay"] and result["checks"]["flags_delivered"] and not result["gaps"]
    assert result["checks"]["availability"] and not result["checks"]["quantities_resolved"]
    assert result["estimate"]["unavailable"] == ({"zero": 1, "base": 1} if case == "base" else {case: 1})
    assert result["estimate"]["actually_priced"] == (0 if case == "base" else 1)
    assert not whole.fresh_trial(folder)


@pytest.mark.parametrize("copies", [1, 2])
def test_one_count_cannot_cover_two_extracted_occurrences(pilot, monkeypatch, copies):
    def answer(step, request):
        result = writer.reply(step, request)
        if step == "list-1":
            tally = writer.reply("posts-1", request)["tallies"][0]
            result["tallies"] = [dict(tally, posts=[])] * copies
        return result

    pilot["reply"] = answer
    folder = settled(pilot, monkeypatch)
    result = measure(folder)
    assert result["checks"]["producer_replay"] and result["checks"]["verified_sources"] and not result["gaps"]
    assert result["estimate"]["unresolved_tallies"] == result["closing"]["internal_flags"] == copies - 1
    assert result["checks"]["extracted_tallies_resolved"] is (copies == 1)
    assert whole.fresh_trial(folder) is (copies == 1)


def test_split_children_follow_the_overflow_and_replay_in_order(pilot, monkeypatch):
    pilot["finish"] = lambda step: "MAX_TOKENS" if step == "list-1" else "STOP"
    folder = settled(pilot, monkeypatch)
    assert pilot["sent"][:3] == ["list-1", "list-1-a", "list-1-b"]
    out = measure(folder)
    assert not out["gaps"] and out["checks"]["causal_order"] and out["checks"]["request_inputs"]
    assert out["checks"]["failed_source_inventory"] and whole.fresh_trial(folder)


@pytest.mark.parametrize("changed", [1, 2])
def test_all_rejected_forwarded_citations_count_once_and_cannot_disappear_on_retry(pilot, monkeypatch, changed):
    def answer(step, request):
        result = writer.reply(step, request)
        if step == "review" and pilot["sent"].count("review") == 1:
            for ref in result["checklist"][0]["refs"][:changed]:
                ref["q"] = "Installera 999 uttag"
        return result

    pilot["reply"] = answer
    folder = settled(pilot, monkeypatch)
    out = measure(folder)
    assert pilot["sent"].count("review") == 2 and out["checks"]["checklist_delivered"]
    assert out["checks"]["producer_replay"] and out["checks"]["attempt_links"]
    assert not out["checks"]["sources_within_1_in_200"]
    if not hasattr(operations.evidence, "ChangedCitation"):
        assert out["checks"]["failed_source_inventory"] is None and not whole.fresh_trial(folder)
        assert out["sources"]["failed"] is None and out["sources"]["total"] is None
        return
    assert not out["gaps"] and out["checks"]["failed_source_inventory"]
    assert out["sources"]["failed_answers"] == {"attempts": 1, "dropped": changed, "missing": 0}
    assert (out["sources"]["failed"], out["sources"]["total"]) == (changed, 14 + changed)
    bad = next((folder / "calls").glob("*-review.incomplete.json"))
    record = load(bad)
    record.pop("dropped")
    save(bad, record)
    refresh(folder)
    out = measure(folder)
    assert out["sources"]["failed"] == changed and not out["checks"]["failed_source_inventory"]
    assert not whole.fresh_trial(folder)
    save(bad, dict(record, finish="STOP, but the answer is not JSON"))
    refresh(folder)
    out = measure(folder)
    assert out["checks"]["sources_within_1_in_200"] is None and out["sources"]["failed"] is None
    assert not whole.fresh_trial(folder)


@pytest.mark.parametrize(("step", "tag"), [
    ("frame", "KRAV"), ("frame", "RÅD"), ("frame", "ANTAL"), ("posts-1", "RAM"), ("review", "KALKYL"),
    ("reconcile", "KONFLIKTER"), ("reconcile", "KALKYL"),
])
def test_actual_scope_must_survive_refreshed_digests(pilot, monkeypatch, step, tag):
    def answer(name, request):
        if name == "reconcile":
            flag = dict(id="closing-1", kind="notering", title="Olika antal", desc="Två antal för samma källa",
                        posts=["1.1", "2.1"], refs=[writer.ref(1)])
            return {"flags": [flag], "products": [], "tallies": [], "checklist": []}
        result = writer.reply(name, request)
        if name == "frame":
            result["pages"]["all"] = [{"d": "D1", "p": [1]}]
        if name == "posts-2":
            result["tallies"][0]["src"] = writer.ref(1)
            # The conflict demotes this quantity at the final check. Keep its basis independently complete.
            result["posts"][0]["estimate"] = dict(lo=1, q=2, hi=3, basis="Två enligt hus två")
        return result

    pilot["reply"] = answer
    folder = settled(pilot, monkeypatch)
    assert whole.fresh_trial(folder)
    path = next((folder / "calls").glob(f"*-{step}.json"))
    call = load(path)
    parts = call["request"]["contents"][0]["parts"]
    part = next(p for p in parts if p.get("text", "").startswith(tag + "\n"))
    parts.remove(part)
    replace_request(folder, path, call)
    out = measure(folder)
    assert out["checks"]["attempt_links"] and out["checks"]["dependencies"]
    assert not out["checks"]["request_inputs"] and not out["checks"]["producer_replay"]
    assert not whole.fresh_trial(folder)


def replace_request(folder, path, call):
    save(path, call)
    rows = read_lines(folder / "attempts.jsonl")
    for row in rows:
        if row.get("step") == call["step"]:
            row["inputs_sha256"] = operations.input_digest(call["request"], call["takes"])
    write_lines(folder / "attempts.jsonl", rows)
    refresh(folder)


@pytest.mark.parametrize("fast_run", ["quality borrowed link"], indirect=True)
def test_historical_purchase_request_replays_exactly_without_grandfathering_coverage(fast_run):
    path = next((fast_run / "calls").glob("*-posts-2.json"))
    call = load(path)
    parts = call["request"]["contents"][0]["parts"]
    scoped, current = parts[-2:]
    ram = json.loads(scoped["text"].partition("\n")[2])
    assert ram.pop("eligibleMaterialIds") == {"2.1": ["K4", "K5"]}
    old_ram = operations.part("RAM", ram)
    text = current["text"]
    historical = {"text": text[:text.index("Bedöm eget montage")] + (
        "Ange i materialIds på varje inköpsrad exakt vilka materialkrav i radens poster som den täcker, annars [].\n"
        "Håll isär eget inköp, montage och det som någon annan levererar. Dela upp på typ när mängder eller ansvar "
        "skiljer sig.\n") + text[text.index("Ange grund och ett motiverat"):]}
    parts[-2:] = [old_ram, historical]
    replace_request(fast_run, path, call)
    checks = measure(fast_run)["checks"]
    assert checks["attempt_links"] and checks["dependencies"]
    assert checks["request_inputs"] and checks["producer_replay"] and checks["availability"]
    assert not checks["quantities_resolved"] and not whole.fresh_trial(fast_run)
    for changed in ([old_ram, current], [scoped, historical], [old_ram, {"text": historical["text"] + " "}],
                    [operations.part("RAM", dict(ram, krav=[])), historical]):
        parts[-2:] = changed
        replace_request(fast_run, path, call)
        checks = measure(fast_run)["checks"]
        assert checks["attempt_links"] and checks["dependencies"]
        assert not checks["request_inputs"] and not checks["producer_replay"]


@pytest.mark.parametrize("step", ["posts-1", "review"])
def test_a_dependent_call_cannot_use_an_unfinished_frame(pilot, monkeypatch, step):
    def answer(name, request):
        if name == "frame":
            time.sleep(0.03)
        return writer.reply(name, request)

    pilot["reply"] = answer
    folder = settled(pilot, monkeypatch)
    path = next((folder / "calls").glob(f"*-{step}.json"))
    call = load(path)
    rows = read_lines(folder / "attempts.jsonl")
    frame = next(row for row in rows if row.get("step") == "frame" and row["event"] == "start")
    new_start = datetime.fromisoformat(frame["at"])
    delta = datetime.fromisoformat(call["started"]) - new_start
    for row in rows:
        if row.get("step") == step:
            row["at"] = (datetime.fromisoformat(row["at"]) - delta).isoformat()
    write_lines(folder / "attempts.jsonl", sorted(rows, key=lambda r: datetime.fromisoformat(r["at"])))
    save(path, dict(call, started=new_start.isoformat()))
    events = read_lines(folder / "events.jsonl")
    for row in events:
        if row.get("step") == step:
            row["at"] = new_start.replace(microsecond=0).isoformat()
    write_lines(folder / "events.jsonl", sorted(events, key=lambda r: r["at"]))
    refresh(folder)
    out = measure(folder)
    assert out["checks"]["server_timing"] and out["checks"]["attempt_links"] and out["checks"]["producer_replay"]
    assert out["checks"]["causal_order"] is False and not whole.fresh_trial(folder)


@pytest.mark.parametrize(("model", "day", "expected"), [
    (GENERATE, "2026-12-18", 0.157575), (GENERATE, "2027-01-12", 0.1947),
    ("gemini-3.8-flash", "2026-12-18", 0.0792), ("gemini-3.8-flash", "2027-01-12", 0.1584),
])
def test_receipt_repricing_matches_dated_gateway_cost(model, day, expected):
    rate = gateway.price(whole.PRICES, model, day)
    _, paid = gateway.cost(rate, dict(promptTokenCount=100000, cachedContentTokenCount=10000,
                                      candidatesTokenCount=900, thoughtsTokenCount=100))
    start = dict(at=day + "T12:00:00+00:00", model=model)
    usage = dict(prompt=100000, cached=10000, output=1000, thoughts=100)
    for status in (dict(status=200), dict(status=502, gateway="invalid")):
        billed, uncached = whole.reprice(start, dict(status, usage=usage, kind="generate"))
        assert billed == pytest.approx(paid) and paid == pytest.approx(expected)
        all_input = 100000 * rate.get("cache_write", rate["input"])
        assert uncached == pytest.approx((all_input + 1000 * rate["output"]) / 1e6)
