"""The assembled writer must independently reproduce a real saved result from an invented upload."""
import io
import json
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path
from zipfile import ZipFile

import pytest
import test_integrated as writer
from test_rerun import pdf
from test_whole import DECIDE, EMBED, GENERATE, TEST_RATES, load, read_lines, refresh, save, whole, write_lines

from ai_gateway import serve as gateway
from pipeline import fast_extract, operations

pilot = writer.pilot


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


def quality_reply(step, reply, case, cover):
    """Two separate material obligations share a post. The post has an unused percentage label."""
    if step == "list-1-a" and case == "quality extra quote":
        reply["krav"][0]["refs"].append(writer.ref(2))
    if step in ("list-1-b", "posts-2") and case == "quality quantity":
        reply["tallies"][0]["n"] = 1
    if step == "list-1-b":
        reply["krav"].append({"cat": "material", "text": "Uttag", "refs": [writer.ref(2)]})
        if cover:
            reply["krav"].append({"cat": "material", "text": "Lock", "refs": [cover]})
    elif step == "frame":
        reply["outline"][1]["krav"].extend(["K4", "K5"] if cover else ["K4"])
        reply["tallyPlan"] = [{"indices": [1], "posts": ["2.1"], "why": ""}]
    elif step.startswith("posts-"):
        product = reply["products"][0]
        product["materialIds"] = []
        if step == "posts-2":
            reply["posts"][0]["krav"].extend(["K4", "K5"] if cover else ["K4"])
            reply["posts"][0]["pctOf"] = {"label": "Rubrik"}
            product["materialIds"] = ["K4"]
            if cover:
                reply["products"].append(dict(product, id="P2", name="Lock", refs=[cover], materialIds=["K5"]))


@pytest.fixture
def fast_run(pilot, monkeypatch, request):
    return fast_upload(pilot, monkeypatch, getattr(request, "param", ""))


def fast_upload(pilot, monkeypatch, case):
    """Split an invented mixed group into two schemas. The second page has two claims sharing one quote."""
    pilot["args"].append("--fast")
    pilot["balance"] = {"spent_usd": 5.5001464975, "held_usd": 0, "limit_usd": 15.50}
    landscape = Path(pilot["args"][0]) / "Hus 2.pdf"
    cover = None
    if case.startswith("quality") and landscape.exists():
        cover = dict(writer.ref(2), line=2, endLine=2, q="Leverera 2 lock")
        landscape.write_bytes(pdf([writer.ref(2)["q"], cover["q"]]))
    if landscape.exists():
        landscape.write_bytes(landscape.read_bytes().replace(b"595 842", b"899 842"))
    auxiliary = urllib.request.urlopen
    quality = case.startswith("quality")
    if quality:
        pilot["args"].append("--quality")
    reject_first_frame = case == "bad citation"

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
            reply = fast_extract.compact(task, reply, quality=quality)
        finish = "MAX_TOKENS" if step == "list-1" else "STOP"
        body = {"candidates": [{"content": {"parts": [{"text": json.dumps(reply)}]}, "finishReason": finish}],
                "usageMetadata": {"promptTokenCount": 11, "candidatesTokenCount": 2}}
        return io.BytesIO(json.dumps(body).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fetch)
    return settled(pilot, monkeypatch)


@pytest.mark.parametrize("fast_run", ["quality"], indirect=True)
def test_quality_drops_an_unused_percentage_label_and_still_passes(fast_run):
    report = load(fast_run / "report.json")
    assert report["integrated"]["corrections"] == {"posts-2": {"unused_pct": "2.1"}}
    out = measure(fast_run)
    assert not out["gaps"] and out["checks"]["local_corrections"] and whole.fresh_trial(fast_run)
    assert out["checks"]["quality_review"] and out["checks"]["extracted_tallies_resolved"]
    assert out["sources"]["list"]["raw"] == 5 and not out["sources"]["failed"]
    call = load(next((fast_run / "calls").glob("*-posts-2.json")))
    assert "pctOf" in json.loads(call["answer"])["posts"][0]
    assert "pctOf" not in load(fast_run / "bundle.json")["posts"][1]


@pytest.mark.parametrize("fast_run", ["quality extra quote"], indirect=True)
def test_compare_rejects_a_real_quote_from_a_page_outside_the_list_request(fast_run):
    from eval.compare import quotes

    call = next((fast_run / "calls").glob("*-list-1-a.json"))
    boxes = whole.line_boxes(fast_run, load(fast_run / "bundle.json"))
    cited, failed = quotes(call, boxes, {}, load(fast_run / "intake.json"))
    assert set(cited) == {("D1", 1)} and failed == 1


@pytest.mark.parametrize("fast_run", ["quality quantity"], indirect=True)
def test_quality_routed_count_that_disagrees_with_the_post_stays_open(fast_run):
    out = measure(fast_run)
    assert not out["gaps"] and out["checks"]["producer_replay"]
    bundle = load(fast_run / "bundle.json")
    assert bundle["qualityReview"]["unresolvedTallies"] == 1
    assert any(f["id"].startswith("tally-") and f["posts"] == ["2.1"] and f["refs"] for f in bundle["flags"])
    assert not out["checks"]["extracted_tallies_resolved"] and not whole.fresh_trial(fast_run)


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

    # Both children replay, but the paid overflow no longer matches its receipt.
    ledger = read_lines(fast_run / "attempts.jsonl")
    next(r for r in ledger if r.get("step") == "list-1" and r["event"] == "end")["answer_sha256"] = "0" * 64
    write_lines(fast_run / "attempts.jsonl", ledger)
    assert not whole.fresh_trial(fast_run)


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


def test_removed_required_operation_still_fails_with_updated_hashes_and_meter(pilot, monkeypatch):
    folder = settled(pilot, monkeypatch)
    assert whole.fresh_trial(folder)
    next((folder / "calls").glob("*-review.json")).unlink()
    for name in ("attempts.jsonl", "events.jsonl"):
        rows = [r for r in read_lines(folder / name) if r.get("step") != "review"]
        if name == "attempts.jsonl":
            settle_meter(rows)
        write_lines(folder / name, rows)
    refresh(folder)
    result = whole.measure(folder, {}, False, False)[0]
    assert result["cost"]["reconciled"] and not result["checks"]["stage_coverage"]
    assert not whole.fresh_trial(folder)


def test_changed_page_text_in_a_request_fails_replay(pilot, monkeypatch):
    folder = settled(pilot, monkeypatch)
    path = next((folder / "calls").glob("*-list-1.json"))
    call = load(path)
    parts = call["request"]["contents"][0]["parts"]
    parts[1]["text"] += "\n[3] hidden"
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


def test_quality_recovers_only_missing_checked_controls(pilot, checkbox_form, monkeypatch):
    path, fields = checkbox_form
    known = [f for f in fields if "cell" not in f][:1]
    fields[:] = [f for f in fields if "cell" in f or f in known]
    folder = fast_upload(pilot, monkeypatch, "quality")
    path.unlink()
    out = measure(folder)
    assert not out["gaps"] and whole.fresh_trial(folder)
    assert out["form"]["questions"] == 3 and out["form"]["unverified_reviews"] == 0
    assert out["form"]["fields"] == out["form"]["cells"] == 100
    [inventory] = load(folder / "report.json")["integrated"]["forms"]
    questions, reviews = inventory["questions"], inventory["review"]
    assert len(questions) == 1 and len(reviews) == 2
    assert sorted(q["label"] for q in [*questions, *reviews]) == ["Val 26", "Val 48", "Val 49"]
    bundle = load(folder / "bundle.json")
    flag, = [f for f in bundle["flags"] if f["id"] == reviews[0]["flag"]]
    assert flag["internal"] and flag["refs"] == reviews[0]["refs"] and not flag["posts"]


@pytest.mark.parametrize("label", ["Förlängning", "Val 48987 kr"])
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
    tamper("bundle.json", lambda b: b["anbud"]["sections"][0]["fields"].pop())


def measure(folder):
    return whole.measure(folder, {}, False, False)[0]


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


@pytest.mark.parametrize("case", ["purchase", "base"])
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


def test_one_count_cannot_cover_two_extracted_occurrences(pilot, monkeypatch):
    def answer(step, request):
        result = writer.reply(step, request)
        if step == "list-1":
            tally = writer.reply("posts-1", request)["tallies"][0]
            result["tallies"] = [dict(tally, posts=[])] * 2
        return result

    pilot["reply"] = answer
    folder = settled(pilot, monkeypatch)
    result = measure(folder)
    assert result["checks"]["producer_replay"] and result["checks"]["verified_sources"] and not result["gaps"]
    assert result["estimate"]["unresolved_tallies"] == result["closing"]["internal_flags"] == 1
    assert not result["checks"]["extracted_tallies_resolved"] and not whole.fresh_trial(folder)


def test_all_rejected_forwarded_citations_count_once_and_cannot_disappear_on_retry(pilot, monkeypatch):
    def answer(step, request):
        result = writer.reply(step, request)
        if step == "review" and pilot["sent"].count("review") == 1:
            result["checklist"][0]["refs"][0]["q"] = "Installera 999 uttag"
        return result

    pilot["reply"] = answer
    folder = settled(pilot, monkeypatch)
    out = measure(folder)
    assert pilot["sent"].count("review") == 2 and out["checks"]["checklist_delivered"]
    assert out["checks"]["producer_replay"] and out["checks"]["attempt_links"]
    assert not out["checks"]["sources_within_1_in_200"]
    assert not out["gaps"] and out["checks"]["failed_source_inventory"]
    assert out["sources"]["failed_answers"] == {"attempts": 1, "dropped": 1, "missing": 0}
    assert (out["sources"]["failed"], out["sources"]["total"]) == (1, 15)
    bad = next((folder / "calls").glob("*-review.incomplete.json"))
    record = load(bad)
    record.pop("dropped")
    save(bad, record)
    refresh(folder)
    out = measure(folder)
    assert out["sources"]["failed"] == 1 and not out["checks"]["failed_source_inventory"]
    assert not whole.fresh_trial(folder)
    save(bad, dict(record, finish="STOP, but the answer is not JSON"))
    refresh(folder)
    out = measure(folder)
    assert out["checks"]["sources_within_1_in_200"] is None and out["sources"]["failed"] is None
    assert not whole.fresh_trial(folder)


@pytest.mark.parametrize(("model", "day", "expected"), [
    (GENERATE, "2026-12-18", 0.157575), (GENERATE, "2027-01-12", 0.1947),
    ("gemini-3.8-flash", "2026-12-18", 0.0792), ("gemini-3.8-flash", "2027-01-12", 0.1584),
])
def test_receipt_repricing_matches_dated_gateway_cost(model, day, expected):
    rate = gateway.price(whole.PRICES, model, day)
    assert rate is not None
    _, paid = gateway.cost(rate, dict(promptTokenCount=100000, cachedContentTokenCount=10000,
                                      candidatesTokenCount=900, thoughtsTokenCount=100))
    start = dict(at=day + "T12:00:00+00:00", model=model)
    usage = dict(prompt=100000, cached=10000, output=1000, thoughts=100)
    for status in (dict(status=200), dict(status=502, gateway="invalid")):
        billed, uncached = whole.reprice(start, dict(status, usage=usage, kind="generate"))
        assert billed == pytest.approx(paid) and paid == pytest.approx(expected)
        all_input = 100000 * rate.get("cache_write", rate["input"])
        assert uncached == pytest.approx((all_input + 1000 * rate["output"]) / 1e6)
