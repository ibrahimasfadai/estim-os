"""One invented upload through the opt-in reader. The gateway is replaced at the HTTP boundary."""
import io
import json
import re
import sys
import urllib.request
from collections import Counter
from pathlib import Path

import openpyxl
import pytest
from openpyxl.styles import Protection

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from test_rerun import assert_rebuilt, http_error, pdf, rebuilt_report  # noqa: E402

from pipeline import intake, integrated, load, preview, read, run  # noqa: E402
from pipeline.integrated import groups  # noqa: E402

USAGE = {"prompt": 10, "cached": 0, "output": 0, "thoughts": 0}
BALANCE = {"spent_usd": 0, "held_usd": 0, "limit_usd": 10}


def ref(i: int) -> dict:
    return {"d": f"D{i}", "p": 1, "line": 1, "endLine": 1, "q": f"Installera {i} uttag"}


def outline(i: int) -> dict:
    return {"nr": f"{i}.1", "sec": str(i), "name": f"Uttag hus {i}", "krav": [f"K{i}"]}


def reply(step, request) -> dict:
    if step.startswith("list-"):
        text = request["contents"][0]["parts"][1]["text"]
        docs = [int(d) for d in re.findall(r"--- D(\d+) sida 1", text)]
        return {"docs": [{"id": f"D{i}", "name": f"Hus {i}", "short": f"H{i}", "group": "EL",
                          "type": "Beskrivning", "relevant": True, "pages": [{"p": 1, "summary": f"Hus {i}"}]}
                         for i in docs],
                "krav": [{"cat": "arbete", "text": f"Montera i hus {i}", "refs": [ref(i)]} for i in docs],
                "sidor": [{"d": f"D{i}", "p": 1, "summary": "Uttag", "bild": False, "form": i == 2} for i in docs],
                "tallies": []}
    if step.startswith("embed-"):
        return {"vector": [1.0, 0.1], "usage": USAGE}
    if step.startswith("decision-"):
        return {"probabilities": dict.fromkeys(request["questions"], 0.96), "usage": USAGE}
    if step == "form-1":
        return {"form": [{"section": "Pris", "label": "Uttag", "kind": "price", "unit": "kr", "refs": [ref(2)],
                          "answer": None, "cell": f"B{i}"} for i in (3, 4)]}
    if step == "frame":
        return {"meta": {"name": "Husen", "client": "", "kind": "", "deadline": "", "contract": "", "role": "",
                         "kpi": {"label": "hus", "count": 2}},
                "overview": {"scopeIn": [], "scopeOut": [], "lead": ""}, "crew": {"mont": 2, "hoursPerWeek": 40},
                "sections": [{"k": str(i), "name": f"Hus {i}"} for i in (1, 2)],
                "tables": [], "fill": [], "outline": [outline(1), outline(2)], "aside": [],
                "pages": {"all": [], "sections": [{"k": str(i), "pages": [{"d": f"D{i}", "p": [1]}]}
                                                  for i in (1, 2)]}}
    if step == "review":
        return {"flags": [], "checklist": [{"id": "C1", "label": "Uttag", "state": "med",
                                            "posts": ["1.1", "2.1"], "refs": [ref(1), ref(2)]}]}
    if step.startswith("posts-"):
        i = int(step[-1])
        return {"posts": [{**outline(i), "q": i, "unit": "st", "t": 2, "lvl": "B", "refs": [ref(i)]}],
                "products": [{"id": "P1", "code": "", "name": "Uttag", "q": i, "unit": "st",
                              "lvl": "B", "refs": [ref(i)], "posts": [f"{i}.1"]}],
                "tallies": [{"what": "Uttag", "n": i, "how": "Angivet", "src": ref(i), "refs": [ref(i)],
                             "guide": None, "posts": [f"{i}.1"]}]}
    raise AssertionError(step)


@pytest.fixture
def pilot(tmp_path, monkeypatch):
    monkeypatch.setattr(intake, "PAGE_PX", 350)  # test_workers checks full-size rendering
    folder, home = tmp_path / "tender", tmp_path / "data"
    folder.mkdir()
    for i in (1, 2):
        (folder / f"Hus {i}.pdf").write_bytes(pdf([f"Installera {i} uttag", "Angebud", "Pris kr"]))
    monkeypatch.setenv("ESTIM_DATA", str(home))
    monkeypatch.setenv("AI_GATEWAY_URL", "https://gateway.test")
    monkeypatch.setenv("AI_GATEWAY_TOKEN", "invented-token")
    args = [str(folder), "hus", "--integrated", "--form-limit", "65000", "--run-id", "r1"]
    sent, requests = [], {}
    settings = {"args": args, "folder": home / "runs/hus/r1", "sent": sent, "requests": requests,
                "service": b"ai-gateway-dev", "balance": BALANCE, "reply": reply, "finish": lambda s: "STOP"}

    def fetch(req, timeout):
        assert req.get_header("Authorization") == "Bearer invented-token"
        path = req.full_url.removeprefix("https://gateway.test/")
        if path == "name":
            return io.BytesIO(settings["service"])
        if path == "experiment/reading-200-v1":
            return io.BytesIO(json.dumps(settings["balance"]).encode())
        assert req.get_header("X-experiment") == "reading-200-v1" and req.get_header("X-run") == "hus/r1"
        step = req.get_header("X-step")
        model = ("decisions/gemini-decision-2" if step.startswith("decision-") else
                 "embed/gemini-embedding-2" if step.startswith("embed-") else "generate/gemini-4-hydrogen")
        assert path == model
        sent.append(step)
        requests[step] = json.loads(req.data)
        answer = settings["reply"](step, requests[step])
        if path.startswith("generate/"):
            answer = {"candidates": [{"content": {"parts": [{"text": json.dumps(answer)}]},
                                      "finishReason": settings["finish"](step)}],
                      "usageMetadata": {"promptTokenCount": 11, "candidatesTokenCount": 2}}
        return io.BytesIO(json.dumps(answer).encode())

    monkeypatch.setattr(urllib.request, "urlopen", fetch)
    return settings


def rebuilt_after_replacements(folder, *, billed):
    """Each generation receipt adds 11 input and 2 output tokens even when the estimate stays pinned."""
    expected = load(folder / "report.json")["integrated"]["attempts"]["known_tokens"]
    expected["prompt"] += billed * 11
    expected["output"] += billed * 2
    report = json.loads(rebuilt_report(folder))
    assert report["integrated"]["attempts"]["known_tokens"] == expected
    return report


def test_packed_groups_keep_every_page_exactly_once():
    sizes = [1] * 91 + [31] * 5 + [24] * 4 + [30] * 2
    data = {"files": [{"id": str(i), "pages": [{"p": p + 1} for p in range(n)]} for i, n in enumerate(sizes)]}
    packed = groups(data)
    assert len(packed) == 64 and max(map(len, packed)) == 7
    pages = [p for group in packed for p in group]
    assert len(pages) == len(set(pages)) == 402
    assert sum(len({d for d, _ in group}) > 1 for group in packed) == 13


def check_dispatches(folder):
    rows = [json.loads(line) for line in (folder / "attempts.jsonl").read_text().splitlines()]
    assert all(r["run"] == "hus/r1" and r["run_id"] == "r1" for r in rows)
    assert [r["at"] for r in rows] == sorted(r["at"] for r in rows)
    starts = {r["id"]: r for r in rows if r["event"] == "start"}
    ends = {r["id"]: r for r in rows if r["event"] == "end"}
    assert starts.keys() == ends.keys()
    assert len(starts) == sum(r["event"] == "start" for r in rows) == sum(r["event"] == "end" for r in rows)
    for row in rows:
        if row["event"] in ("end", "wait"):
            start = starts[row["id"]]
            assert all(row[k] == start[k] for k in ("step", "model", "kind", "invocation", "retry", "segment",
                                                   "post_try"))
    seen = []
    for path in (folder / "calls").glob("*.json"):
        call = load(path)
        seen.extend(call["attempt_ids"])
        requests = [ends[a] for a in call["attempt_ids"]]
        assert all(r[k] == call[k] for r in requests for k in ("step", "model", "kind", "invocation", "retry"))
        charged = [r for r in requests if r["status"] == 200]
        assert [r["segment"] for r in charged] == list(range(1, call.get("segments", 1) + 1))
        assert all(sum(r["usage"][k] for r in charged) == v for k, v in call["usage"].items())
    assert Counter(seen) == Counter(starts.keys())
    return rows


def test_full_reading_sources_scope_cost_and_free_replay(pilot, monkeypatch, capsys):
    snapshots = []
    publish = preview.publish

    def observe(folder, *args):
        publish(folder, *args)
        snapshots.append(load(folder / "preview.json"))
        assert not (folder / "bundle.json").exists()

    monkeypatch.setattr(preview, "publish", observe)
    args = pilot["args"]
    folder = run.main(args)
    assert len(snapshots) == 1 and snapshots[0]["processed"] == snapshots[0]["total"] == 2
    assert len(snapshots[0]["rows"]) == 2 and not (folder / "preview.json").exists()
    requests = pilot["requests"]
    assert set(requests) == {"list-1", "embed-0001", "embed-0002", "decision-price-001", "decision-pair-001",
                             "form-1", "frame", "posts-1", "posts-2", "review"}
    for step, req in requests.items():
        if "contents" not in req:
            continue
        gen = req["generationConfig"]
        assert gen["responseSchema"]["type"] == "OBJECT"
        assert gen["thinkingConfig"]["thinkingLevel"] == ("low" if step == "list-1" else "medium")
        shown = req["contents"][0]["parts"]
        assert sum("inline_data" in p for p in shown) == (
            0 if step == "review" else 2 if step in ("list-1", "frame") else 1)
        if step.startswith("posts-"):
            assert f"[1] Installera {step[-1]} uttag" in shown[1]["text"]
            assert f"=== D{3-int(step[-1])} |" not in shown[1]["text"]
    assert requests["form-1"]["generationConfig"]["maxOutputTokens"] == 65000
    instruction = requests["form-1"]["contents"][0]["parts"][-1]["text"]
    assert "d, p, line, endLine och q" in instruction and "två separata citat" in instruction
    assert "också |" not in instruction and "raden närmast före" not in instruction
    ledger = [json.loads(line) for line in (folder / "attempts.jsonl").read_text().splitlines()]
    assert ledger[0]["phase"] == "before" and ledger[-1]["phase"] == "after"
    assert Counter(e["id"] for e in ledger if e["event"] == "start") == Counter(
        e["id"] for e in ledger if e["event"] == "end")
    bundle, report = load(folder / "bundle.json"), load(folder / "report.json")
    assert report["hours"] == 6 and report["requests"] == 10
    assert [r["refs"] for r in bundle["krav"]] == [[ref(1)], [ref(2)]]
    assert [r["posts"] for r in bundle["krav"]] == [["1.1"], ["2.1"]]
    assert len({p["id"] for p in bundle["products"]}) == 2
    assert report["integrated"]["forms"][0]["cells"] == ["B3", "B4"]
    assert report["form"] == {"fields": 2, "filled": 0, "dropped": 0}
    assert "invented-token" not in str([load(p) for p in (folder / "calls").glob("*.json")])
    before = {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: pytest.fail("unexpected request"))
    monkeypatch.setattr(preview, "publish", lambda *a: None)
    run.main([*args, "--plan"])
    assert "nothing is asked" in capsys.readouterr().out
    run.main([*args, "--stored"])
    assert_rebuilt(folder)
    assert {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()} == before
    run.main(args)
    assert (folder / "bundle.json").read_bytes() == before[folder / "bundle.json"]


def test_preview_shows_completed_groups_in_group_order_before_the_frame(pilot, monkeypatch):
    snapshots = []
    publish = preview.publish

    def observe(folder, *args):
        publish(folder, *args)
        snapshots.append(load(folder / "preview.json"))
        assert "frame" not in pilot["sent"] and not (folder / "bundle.json").exists()

    def counted(step, request):
        answer = reply(step, request)
        if step.startswith("list-"):
            i = int(step[-1])
            answer["tallies"] = [{"what": "Uttag", "n": i, "how": "Angivet", "src": ref(i), "refs": [ref(i)],
                                  "guide": None, "posts": []}]
        return answer

    pilot["reply"] = counted
    monkeypatch.setattr(integrated, "LIST_PAGES", 1)
    monkeypatch.setattr(integrated, "as_completed", reversed)
    monkeypatch.setattr(preview, "publish", observe)
    folder = run.main(pilot["args"])
    assert [[t["n"] for t in s["tallies"]] for s in snapshots] == [[2], [1, 2]]
    assert [[r["refs"][0]["d"] for r in s["rows"]] for s in snapshots] == [["D2"], ["D1", "D2"]]
    assert_rebuilt(folder)


@pytest.mark.parametrize("change", [{"service": b"ai-gateway"}, {"balance": {}},
                                    {"balance": {**BALANCE, "limit_usd": 11}},
                                    {"balance": {**BALANCE, "spent_usd": 10}}])
def test_experiment_capability_required_before_first_post(pilot, change):
    pilot.update(change)
    with pytest.raises(SystemExit, match="stopped"):
        run.main(pilot["args"])
    assert pilot["sent"] == []
    assert not (pilot["folder"] / "bundle.json").exists()


@pytest.mark.parametrize(("target", "field"), [("list-1", "docs"), ("list-1", "sidor"), ("frame", "outline"),
                                               ("posts-1", "posts"), ("review", "checklist"),
                                               ("decision-price-001", "probabilities")])
def test_missing_or_duplicate_ids_fail_after_one_retry_and_resume_only_unfinished_steps(pilot, target, field):
    def invalid(step, request):
        result = reply(step, request)
        if step == target:
            values = result[field]
            if field == "probabilities":
                del values["K1"]
            elif field == "posts":
                result[field] = []
            else:
                values.append(values[0])
        return result

    pilot["reply"] = invalid
    with pytest.raises(SystemExit, match="stopped"):
        run.main(pilot["args"])
    folder = pilot["folder"]
    assert pilot["sent"].count(target) == 2
    assert len(list((folder / "calls").glob(f"*-{target}*.incomplete.json"))) == 2
    assert not any((folder / f).exists() for f in ("bundle.json", "report.json", "preview.json"))
    done = {read.step_of(name) for name in read.records(folder)}
    pilot["reply"] = reply
    pilot["sent"].clear()
    run.main(pilot["args"])
    assert not done.intersection(pilot["sent"]) and pilot["sent"].count(target) == 1
    assert (folder / "bundle.json").is_file()
    assert len(load(folder / "report.json")["asked_again"]) == 2


def test_overflow_splits_once_and_replays_both_children(pilot, monkeypatch):
    pilot["finish"] = lambda step: "MAX_TOKENS" if step == "list-1" else "STOP"
    folder = run.main(pilot["args"])
    assert pilot["sent"][:3] == ["list-1", "list-1-a", "list-1-b"]
    assert [p["step"] for p in load(folder / "report.json")["integrated"]["pages"]] == ["list-1-a", "list-1-b"]
    assert len(load(folder / "report.json")["asked_again"]) == 1
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: pytest.fail("unexpected request"))
    run.main(pilot["args"])
    assert_rebuilt(folder)


def test_refusal_precedes_retry_after_and_does_not_publish(pilot, monkeypatch):
    def refused(step, request):
        raise http_error(429, "experiment is closed", **{"X-AI-Gateway": "refused", "Retry-After": "9"})

    pilot["reply"] = refused
    monkeypatch.setattr(read.Vertex, "pause", lambda *a: pytest.fail("waited after refusal"))
    with pytest.raises(SystemExit, match="experiment is closed"):
        run.main(pilot["args"])
    assert pilot["sent"] == ["list-1"]
    folder = pilot["folder"]
    ledger = [json.loads(line) for line in (folder / "attempts.jsonl").read_text().splitlines()]
    assert ledger[-2]["gateway"] == "refused" and ledger[-1]["phase"] == "after"
    assert not (folder / "bundle.json").exists()
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: pytest.fail("unexpected request"))
    run.main([*pilot["args"], "--plan"])


def test_temporary_holds_are_finite_and_recorded_separately(pilot, monkeypatch):
    waits = []
    pause = read.Vertex.pause

    def record_wait(gateway, seconds):
        monkeypatch.setattr(gateway.stopped, "wait", waits.append)
        pause(gateway, seconds)

    def held(step, request):
        raise http_error(429, "busy", **{"Retry-After": "60"})

    pilot["reply"] = held
    monkeypatch.setattr(read.Vertex, "pause", record_wait)
    with pytest.raises(SystemExit, match="kept this request waiting"):
        run.main(pilot["args"])
    assert waits == [60] * 3 and pilot["sent"] == ["list-1"] * 4
    folder = pilot["folder"]
    assert not (folder / "bundle.json").exists()
    ledger = [json.loads(line) for line in (folder / "attempts.jsonl").read_text().splitlines()]
    assert [e["seconds"] for e in ledger if e["event"] == "wait" and e["reason"] == "held"] == waits
    assert all(e["held"] for e in ledger if e["event"] == "end")
    assert [e["id"] for e in ledger if e["event"] == "wait"] == [e["id"] for e in ledger if e["event"] == "end"][:-1]


def test_provider_retry_and_gateway_hold_are_linked_to_different_http_attempts(pilot, monkeypatch):
    def throttled(step, request):
        if step == "list-1":
            if len(pilot["sent"]) == 1:
                raise http_error(429, "provider busy")
            if len(pilot["sent"]) == 2:
                raise http_error(429, "held", **{"Retry-After": "30"})
        return reply(step, request)

    pilot["reply"] = throttled
    monkeypatch.setattr(read.Vertex, "pause", lambda self, after: None)
    folder = run.main(pilot["args"])
    rows = check_dispatches(folder)
    ends = [r for r in rows if r["event"] == "end" and r["step"] == "list-1"]
    assert [e["post_try"] for e in ends] == [1, 2, 2]
    assert not ends[0]["held"] and ends[1]["held"]
    waits = [r for r in rows if r["event"] == "wait"]
    assert [(r["id"], r["reason"]) for r in waits] == [(ends[0]["id"], "retry"), (ends[1]["id"], "held")]
    events = [json.loads(line) for line in (folder / "events.jsonl").read_text().splitlines()]
    assert [e["attempt_id"] for e in events if e["event"] == "wait"] == [r["id"] for r in waits]


def test_refused_continuation_keeps_the_paid_first_segment_without_splitting(pilot, monkeypatch):
    original = urllib.request.urlopen

    def interrupted(req, timeout):
        if req.get_header("X-step") != "list-1":
            return original(req, timeout=timeout)
        if "continuationToken" in json.loads(req.data):
            raise http_error(429, "pilot exhausted", **{"X-AI-Gateway": "refused"})
        out = json.loads(original(req, timeout=timeout).read())
        out["candidates"][0].update(finishReason="CONTINUATION", continuationToken="next")
        return io.BytesIO(json.dumps(out).encode())

    monkeypatch.setattr(urllib.request, "urlopen", interrupted)
    with pytest.raises(SystemExit, match="pilot exhausted"):
        run.main(pilot["args"])
    folder = pilot["folder"]
    assert not read.records(folder)
    [bad] = (folder / "calls").glob("*.incomplete.json")
    record = load(bad)
    assert record["segments"] == 1 and record["interrupted"] == "gateway" and not record["split"]
    ends = [r for r in check_dispatches(folder) if r["event"] == "end"]
    assert [(e["segment"], e["status"]) for e in ends] == [(1, 200), (2, 429)]
    assert ends[1]["gateway"] == "refused" and not ends[1]["held"]


def test_invalid_digit_never_reaches_preview_decisions_or_plan_and_cannot_be_rescued(pilot, monkeypatch):
    altered = {**ref(1), "q": "Installera 9 uttag"}

    def altered_reply(step, request):
        answer = reply(step, request)
        if step == "list-1":
            answer["krav"][0]["refs"] = [altered]
        return answer

    previews = []
    monkeypatch.setattr(preview, "publish", lambda folder, rows, *_: previews.extend(rows))
    pilot["reply"] = altered_reply
    monkeypatch.setenv("ESTIM_INTEGRATED", "1")
    folder = run.main([arg for arg in pilot["args"] if arg != "--integrated"])
    assert [p["refs"] for p in previews] == [[ref(2)]]
    assert all(altered["q"] not in str(body) for body in pilot["requests"].values())
    assert load(folder / "bundle.json")["krav"][0]["refs"] == []
    report = load(folder / "report.json")
    # Review has no pages. Even a real quote from D1 is unavailable to it after the only D1 ref failed.
    assert report["quotes"]["dropped"] == 2 and report["integrated"]["unsourced"] == ["K1"]
    assert report["dropped"][1]["item"] == "review" and report["dropped"][1]["ref"] == ref(1)
    assert report["dropped"][0]["ref"] == altered


def test_unchanged_record_is_not_charged_twice_after_cancellation(pilot):
    def interrupted(step, request):
        if step == "frame":
            raise KeyboardInterrupt
        return reply(step, request)

    pilot["reply"] = interrupted
    with pytest.raises(KeyboardInterrupt):
        run.main(pilot["args"])
    folder = pilot["folder"]
    assert json.loads((folder / "events.jsonl").read_text().splitlines()[-1])["outcome"] == "cancelled"
    assert not any((folder / f).exists() for f in ("bundle.json", "preview.json"))
    pilot["reply"] = reply
    run.main(pilot["args"])
    assert pilot["sent"].count("list-1") == 1 and pilot["sent"].count("frame") == 2
    assert (folder / "bundle.json").is_file()


@pytest.mark.parametrize(("line", "q"), [(1, "Installera"), (1, "Installera  1 uttag"), (2, "Installera 1 uttag")])
def test_review_only_reuses_the_exact_citations_it_received(pilot, line, q):
    (Path(pilot["args"][0]) / "Hus 1.pdf").write_bytes(pdf(["Installera 1 uttag"] * 2 + ["Pris kr"]))

    def incorrect(step, request):
        answer = reply(step, request)
        if step == "review":
            # Verifiable text on a real page, but the review only saw a different quote from that page.
            answer["checklist"][0]["refs"] = [{**ref(1), "line": line, "endLine": line, "q": q}]
        return answer

    pilot["reply"] = incorrect
    with pytest.raises(SystemExit, match="citation differs"):
        run.main(pilot["args"])
    assert pilot["sent"].count("review") == 2
    assert not (pilot["folder"] / "bundle.json").exists()


def test_invalid_table_cells_retry_before_saving_any_success(pilot):
    def incorrect(step, request):
        answer = reply(step, request)
        if step == "frame":
            row = {"id": "T", "lvl": "B", "refs": [ref(1)], "posts": ["1.1"],
                   "cells": [{"k": "p", "number": 1, "text": "en"}]}
            answer["tables"] = [{"id": "shared", "title": "Antal", "cols": [{"k": "p", "label": "Antal"}],
                                 "rows": [row]}]
        return answer

    pilot["reply"] = incorrect
    with pytest.raises(SystemExit, match="stopped"):
        run.main(pilot["args"])
    folder = pilot["folder"]
    assert pilot["sent"].count("frame") == 2 and "posts-1" not in pilot["sent"]
    assert not list((folder / "calls").glob("*-frame.json"))
    assert len(list((folder / "calls").glob("*-frame*.incomplete.json"))) == 2


def test_duplicated_response_key_is_preserved_in_an_incomplete_record(pilot, monkeypatch):
    original = urllib.request.urlopen

    def repeated(req, timeout):
        response = original(req, timeout=timeout)
        if req.get_header("X-step") != "list-1" or pilot["sent"].count("list-1") != 1:
            return response
        out = json.loads(response.read())
        part = out["candidates"][0]["content"]["parts"][0]
        part["text"] = '{"krav":[],' + part["text"][1:]
        return io.BytesIO(json.dumps(out).encode())

    monkeypatch.setattr(urllib.request, "urlopen", repeated)
    folder = run.main(pilot["args"])
    [bad] = (folder / "calls").glob("*-list-1.incomplete.json")
    assert load(bad)["answer"].count('"krav"') == 2
    assert pilot["sent"].count("list-1") == 2
    check_dispatches(folder)


def test_stored_rebuild_uses_the_recorded_schema(pilot, monkeypatch):
    from pipeline import evidence

    folder = run.main(pilot["args"])
    monkeypatch.setattr(evidence, "schema", lambda task: pytest.fail("used a new schema"))
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: pytest.fail("unexpected request"))
    assert_rebuilt(folder)


def test_masked_pilot_fails_before_any_request(pilot):
    with pytest.raises(SystemExit) as exc:
        run.main([*pilot["args"], "--mask-amounts"])
    assert exc.value.code == 2 and pilot["sent"] == []
    assert not pilot["folder"].exists()


def test_masked_intake_is_refused_even_on_resume(pilot, monkeypatch):
    folder = run.main(pilot["args"])
    intake = folder / "intake.json"
    intake.write_text(json.dumps({**load(intake), "masked": True}))
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: pytest.fail("unexpected request"))
    with pytest.raises(SystemExit, match="mask-amounts"):
        run.main(pilot["args"])


def test_missing_quantity_is_open_even_when_linked_and_form_has_default_section(pilot):
    def unquantified(step, request):
        answer = reply(step, request)
        if step == "posts-2":
            answer["posts"][0].update(q=None, lvl="SM")
        if step == "form-1":
            for f in answer["form"]:
                f["section"] = " "
        return answer

    pilot["reply"] = unquantified
    folder = run.main(pilot["args"])
    report, bundle = load(folder / "report.json"), load(folder / "bundle.json")
    audit = report["integrated"]
    assert audit["missing_quantities"] == ["2.1"] and audit["unresolved"] == ["K2"]
    assert audit["quantified"] == ["K1"] and audit["unmapped"] == audit["set_aside"] == []
    assert bundle["krav"][1]["posts"] == ["2.1"] and report["hours"] == 2
    [section] = bundle["anbud"]["sections"]
    assert section["title"] == "Anbudsformulär" and section["id"] == "s1"
    assert [f["id"] for f in section["fields"]] == ["A1", "A2"]


def test_missing_primary_form_ref_never_promotes_a_checked_column(pilot):
    def incorrect(step, request):
        answer = reply(step, request)
        if step == "form-1":
            answer["form"][0]["refs"] = [{**ref(2), "q": "Installera 9 uttag"}, ref(2)]
        return answer

    pilot["reply"] = incorrect
    with pytest.raises(SystemExit, match="stopped"):
        run.main(pilot["args"])
    folder = pilot["folder"]
    assert pilot["sent"].count("form-1") == 2
    assert not list((folder / "calls").glob("*-form-1.json"))
    assert len(list((folder / "calls").glob("*-form-1*.incomplete.json"))) == 2
    assert not (folder / "bundle.json").exists()


def line_filler(address):
    """One word that fills a printed cell line after its address, leaving no room for another word."""
    from PIL import ImageFont

    from pipeline.intake import FONT, PLAIN

    font = ImageFont.truetype(str(FONT), 18)
    word = ""
    while font.getlength(f"{address}: {word}x") <= 0.84 * PLAIN[0]:
        word += "x"
    return word


@pytest.fixture
def checkbox_form(pilot, tmp_path, request):
    from test_workbook import SHEET, UNLOCKED, saved

    tender = Path(pilot["args"][0])
    (tender / "Hus 2.pdf").unlink()
    book = openpyxl.Workbook()
    sheet = book.worksheets[0]
    sheet.title = "Installera 2 uttag"
    sheet.protection.sheet = True
    fields = []

    def source(line, text):
        return {**ref(2), "line": line, "endLine": line, "q": text}

    for row in range(3, 23):
        sheet[f"A{row}"] = f"Del {row}"
        for line, col in enumerate("BCDEF", 2):
            sheet[col + "2"] = f"Område {col}"
            sheet[f"{col}{row}"].protection = UNLOCKED
            fields.append({"section": "Pris", "label": f"Del {row} – Område {col}", "kind": "price", "unit": "kr",
                           "answer": None, "cell": f"1!{col}{row}",
                           "refs": [source(row + 4, f"Del {row}"), source(line, f"Område {col}")]})
    for line, row in enumerate((26, 48, 49), 27):
        sheet[f"A{row}"] = f"Val {row}"
        fields.insert(row, {"section": "Val", "label": f"Val {row}", "kind": "text", "unit": "", "answer": None,
                            "refs": [source(line, f"Val {row}")]})

    if variant := getattr(request, "param", None):
        if variant == "continuation":
            sheet["A25"] = line_filler("A25") + " A26: Ändrad garanti"
            sheet["A25"].protection = UNLOCKED
            fields[26].update(label="Ändrad garanti", refs=[source(28, "Ändrad garanti")])
        else:
            sheet["A26"] = "Val 26 " + line_filler("A26")
        for line, row in enumerate((48, 49), 30 if variant == "continuation" else 29):
            fields[row]["refs"] = [source(line, f"Val {row}")]

    def controls(parts):
        shapes, links = [], []
        for first, last in ((26, 27), (48, 50), (47, 49)):
            shapes.append(f'<control r:id="r{first}"><controlPr>'
                          '<anchor xmlns="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing">'
                          f'<from><col>2</col><row>{first - 1}</row></from>'
                          f'<to><col>2</col><row>{last - 1}</row></to></anchor></controlPr></control>')
            links.append(f'<Relationship Id="r{first}" Type="ctrlProp" Target="../ctrlProps/c{first}.xml"/>')
            parts[f"xl/ctrlProps/c{first}.xml"] = b'<formControlPr objectType="CheckBox"/>'
        xml = '<controls xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        parts[SHEET] = parts[SHEET].replace(b"</worksheet>", (xml + "".join(shapes) +
                                                              "</controls></worksheet>").encode())
        rels = '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        parts["xl/worksheets/_rels/sheet1.xml.rels"] = (rels + "".join(links) + "</Relationships>").encode()

    path = Path(saved(tmp_path, book, edit=controls)["path"]).rename(tender / "Hus 2.xlsx")
    pilot["reply"] = lambda step, request: {"form": fields} if step == "form-1" else reply(step, request)
    return path, fields


@pytest.mark.parametrize("checkbox_form", ["continuation", "truncated"], indirect=True)
def test_checkbox_requires_one_complete_cell_even_when_a_fragment_looks_addressed(pilot, checkbox_form):
    _, raw = checkbox_form
    with pytest.raises(SystemExit, match="complete printed checkbox label"):
        run.main(pilot["args"])
    folder = pilot["folder"]
    lines = load(folder / "b/lines/D2.json")[0]
    [ref] = raw[26]["refs"]
    assert lines[ref["line"] - 1][4] == "A26: " + ref["q"]
    assert pilot["sent"].count("form-1") == 2
    assert not (folder / "bundle.json").exists()


def test_unlinked_checkboxes_keep_the_whole_draft_and_replay_without_the_workbook(pilot, checkbox_form, monkeypatch):
    path, raw = checkbox_form
    folder = run.main(pilot["args"])
    assert pilot["sent"].count("form-1") == 1
    [record] = (folder / "calls").glob("*-form-1*.json")
    assert json.loads(load(record)["answer"]) == {"form": raw}
    report, bundle = load(folder / "report.json"), load(folder / "bundle.json")
    assert report["form"] == {"fields": 100, "dropped": 0, "filled": 0}
    [inventory] = report["integrated"]["forms"]
    [section] = bundle["anbud"]["sections"]
    fields = section["fields"]
    addressed = [r for r in raw if "cell" in r]
    assert len(fields) == inventory["fields"] == 100
    assert [f["cell"] for f in fields] == inventory["cells"] == [r["cell"] for r in addressed]
    assert [[f["src"], f["columnSrc"]] for f in fields] == inventory["sources"] == [r["refs"] for r in addressed]
    assert all(f["kind"] == "price" and "value" not in f for f in fields)
    questions = inventory["questions"]
    assert [(q["position"], q["sheet"], q["anchor"]) for q in questions] == [
        (27, 1, "C26:C27"), (49, 1, "C47:C49"), (50, 1, "C48:C50")]
    for q, flag in zip(questions, bundle["flags"], strict=True):
        item = raw[q["position"] - 1]
        assert q["label"] == item["label"] and q["section"] == item["section"]
        assert q["flag"] == flag["id"] and item["label"] in flag["title"]
        assert flag["internal"] is True and flag["kind"] == "notering" and flag["posts"] == []
        assert flag["refs"] == q["refs"] == item["refs"] and "cell" not in q
    assert not report["dropped"] and not report["without_source"]
    path.unlink()
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: pytest.fail("unexpected request"))
    assert_rebuilt(folder)


@pytest.mark.parametrize("change", [{"cell": ""}, {"cell": "1!C26"}, {"cell": "1!B3"}, {"kind": "number"},
                                    {"label": "Val 48"}, {"label": "Garantitid 10 år"},
                                    {"unit": "st"}, {"answer": {"value": "Val 26", "refs": [
                                        {**ref(2), "line": 27, "endLine": 27, "q": "Val 26"}]}},
                                    {"refs": [ref(1)]}, {"refs": [ref(2)]},
                                    {"refs": [{**ref(2), "line": 27, "endLine": 27, "q": "Val 49"}]}])
def test_unsupported_checkbox_row_retries_without_changing_the_answer(pilot, checkbox_form, change):
    _, raw = checkbox_form
    wrong = [*raw[:26], {**raw[26], **change}, *raw[27:]]
    original = pilot["reply"]

    def retry(step, request):
        if step == "form-1" and pilot["sent"].count(step) == 1:
            return {"form": wrong}
        return original(step, request)

    pilot["reply"] = retry
    folder = run.main(pilot["args"])
    assert pilot["sent"].count("form-1") == 2
    [invalid] = (folder / "calls").glob("*-form-1.incomplete.json")
    assert json.loads(load(invalid)["answer"]) == {"form": wrong}
    assert load(folder / "report.json")["form"]["fields"] == 100


@pytest.fixture
def workbook_form(pilot):
    from test_sheets import KR

    tender = Path(pilot["args"][0])
    (tender / "Hus 2.pdf").unlink()
    path = tender / "Hus 2.xlsx"
    book = openpyxl.Workbook()
    book.worksheets[0].sheet_state = "hidden"  # Empty sheet. The first printed page is the second sheet.
    sheet = book.create_sheet("Installera 2 uttag")
    sheet.protection.sheet = True
    sheet["B2"], sheet["C2"] = "Öst", "Väst"
    sheet["A3"] = "Uttag"
    sheet["B3"] = "Förifyllt"
    sheet["D3"] = "=SUM(B3:C3)"
    sheet["A4"], sheet["A4"].number_format = 48500, KR
    sheet["B4"], sheet["B4"].number_format = 48501, '0 "kr"'
    sheet["C4"] = "Tillägg över 48502,25 SEK"
    sheet["D4"] = "2 krav i 3 sektioner"
    for cell in ("B3", "C3", "B5"):
        sheet[cell].protection = Protection(locked=False)
    sheet.row_dimensions[5].hidden = True
    book.save(path)

    def fields(step, request):
        answer = reply(step, request)
        if step == "form-1":
            for f, target, column, n in zip(answer["form"], ["2!B3", "2!C3"], ["Öst", "Väst"], [2, 3], strict=True):
                f.update(cell=target, refs=[{**ref(2), "line": 4, "endLine": 4, "q": "Uttag"},
                                            {**ref(2), "line": n, "endLine": n, "q": column}])
        return answer

    pilot["reply"] = fields
    return path


def test_workbook_addresses_can_differ_from_quotes_and_replay_without_the_original(pilot, workbook_form, monkeypatch):
    from pipeline import workbook

    folder = run.main(pilot["args"])
    for step, body in pilot["requests"].items():
        shown = body["contents"][0]["parts"] if "contents" in body else []
        assert any(p.get("text", "").startswith("ARBETSBOK\n") for p in shown) == (step == "form-1")
        assert all(t not in str(body) for t in ("48 500", "48500", "48501", "48502", "SUM(B3:C3)"))
    parts = pilot["requests"]["form-1"]["contents"][0]["parts"]
    assert not any("inline_data" in p for p in parts)
    assert "mellanslag" in parts[-1]["text"] and "egen rad" in parts[-1]["text"]
    assert "|" not in parts[-1]["text"]
    assert "[4] A3: Uttag" in parts[1]["text"] and "[belopp maskerat]" in parts[1]["text"]
    assert "[5] B3: Förifyllt" in parts[1]["text"]
    assert "[7] B4: [belopp maskerat] kr" in parts[1]["text"]
    assert "2 krav i 3 sektioner" in parts[1]["text"]
    label, _, payload = parts[-2]["text"].partition("\n")
    [inventory] = load(folder / "report.json")["integrated"]["forms"]
    assert label == "ARBETSBOK" and json.loads(payload) == inventory["layout"]
    assert inventory["layout"]["sheets"][1]["pages"] == [1]
    assert inventory["layout"]["sheets"][1]["hidden"]
    assert [[src["line"] for src in pair] for pair in inventory["sources"]] == [[4, 2], [4, 3]]
    assert inventory["cells"] == ["2!B3", "2!C3"]
    [section] = load(folder / "bundle.json")["anbud"]["sections"]
    assert [field["src"]["q"] for field in section["fields"]] == ["Uttag", "Uttag"]
    assert [field["columnSrc"]["q"] for field in section["fields"]] == ["Öst", "Väst"]
    assert [field["cell"] for field in section["fields"]] == ["2!B3", "2!C3"]
    workbook_form.unlink()
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: pytest.fail("unexpected request"))
    monkeypatch.setattr(workbook, "form_layout", lambda *a: pytest.fail("reopened the workbook"))
    run.main([*pilot["args"], "--plan"])
    assert_rebuilt(folder)


def test_workbook_amounts_stay_masked_through_advice_and_exact_source_reuse(pilot, workbook_form):
    fields = pilot["reply"]
    masked = [{**ref(2), "line": n, "endLine": n, "q": q} for n, q in enumerate(
        ["A4: [belopp maskerat] kr", "B4: [belopp maskerat]", "Tillägg över [belopp maskerat] SEK"], 6)]

    def quoted(step, request):
        answer = fields(step, request)
        if step == "list-1":
            # Exercise outgoing text as well as the checked references even if the answer adds its own amounts.
            answer["krav"][1].update(text="Kontrollera 48 500 kr, 48501 kr och 48502,25 SEK", refs=masked)
        if step == "form-1":
            answer["form"][1]["refs"] = masked[2:]
        if step == "review":
            answer["checklist"][0]["refs"] = masked
        return answer

    pilot["reply"] = quoted
    folder = run.main(pilot["args"])
    for step, body in pilot["requests"].items():
        assert all(t not in str(body) for t in ("48 500", "48500", "48501", "48502")), step
    for step in ("list-1", "form-1", "embed-0002", "decision-price-001", "decision-pair-001", "frame",
                 "posts-2", "review"):
        assert "[belopp maskerat]" in str(pilot["requests"][step]), step
    bundle = load(folder / "bundle.json")
    printed = ["A4: 48 500 kr", "B4: 48501", "Tillägg över 48502,25 SEK"]
    for row in (bundle["krav"][1], bundle["checklist"][0]):
        assert [(r["line"], r["q"]) for r in row["refs"]] == list(enumerate(printed, 6))
    assert bundle["anbud"]["sections"][0]["fields"][1]["src"]["q"] == printed[-1]
    assert load(folder / "report.json")["quotes"]["dropped"] == 0
    assert_rebuilt(folder)


def test_guessed_unshown_workbook_amount_cannot_be_a_source(pilot, workbook_form):
    fields = pilot["reply"]

    def guessed(step, request):
        answer = fields(step, request)
        if step == "list-1":
            answer["krav"][1]["refs"] = [{**ref(2), "line": 7, "endLine": 7, "q": "48501"}]
        return answer

    pilot["reply"] = guessed
    folder = run.main(pilot["args"])
    assert load(folder / "bundle.json")["krav"][1]["refs"] == []
    assert all("48501" not in str(body) for body in pilot["requests"].values())


@pytest.mark.parametrize("target", ["2!A3", "2!D3", "2!B5", "2!B3", "B3"])
def test_invalid_workbook_destinations_retry_once_before_publication(pilot, workbook_form, target):
    fields = pilot["reply"]

    def incorrect(step, request):
        answer = fields(step, request)
        if step == "form-1" and pilot["sent"].count(step) == 1:
            answer["form"][1]["cell"] = target
        return answer

    pilot["reply"] = incorrect
    folder = run.main(pilot["args"])
    assert pilot["sent"].count("form-1") == 2
    [invalid] = (folder / "calls").glob("*-form-1.incomplete.json")
    assert json.loads(load(invalid)["answer"])["form"][1]["cell"] == target
    assert load(folder / "report.json")["integrated"]["forms"][0]["cells"] == ["2!B3", "2!C3"]


def test_changed_workbook_stops_before_a_form_request(pilot, workbook_form):
    fields = pilot["reply"]

    def replace(step, request):
        if step == "list-1":
            workbook_form.write_bytes(b"changed after intake")
        return fields(step, request)

    pilot["reply"] = replace
    with pytest.raises(SystemExit, match="stopped"):
        run.main(pilot["args"])
    assert "form-1" not in pilot["sent"]
    assert not (pilot["folder"] / "bundle.json").exists()


def test_csv_form_keeps_the_numbered_text_without_a_workbook_layout(pilot):
    tender = Path(pilot["args"][0])
    (tender / "Hus 2.pdf").unlink()
    (tender / "Hus 2.csv").write_text("Installera 2 uttag\nUttag;Pris\n")
    folder = run.main(pilot["args"])
    [inventory] = load(folder / "report.json")["integrated"]["forms"]
    assert "layout" not in inventory and inventory["cells"] == ["B3", "B4"]
    assert "ARBETSBOK" not in str(pilot["requests"]["form-1"])
    assert load(folder / "report.json")["form"]["fields"] == 2


def test_mismatched_quantity_on_one_cited_line_triggers_a_focused_review(pilot):
    def conflicting(step, request):
        if step == "reconcile":
            return {"flags": [{"id": "closing-1", "kind": "notering", "title": "Olika antal",
                               "desc": "Samma uppgift har använts med två antal. Kontrollera båda husen.",
                               "posts": ["1.1", "2.1"], "refs": [ref(1)]}],
                    "checklist": [], "products": [], "tallies": []}
        answer = reply(step, request)
        if step == "frame":
            answer["pages"]["all"] = [{"d": "D1", "p": [1]}]
        if step == "posts-2":
            answer["tallies"][0]["src"] = ref(1)
        return answer

    pilot["reply"] = conflicting
    folder = run.main(pilot["args"])
    assert pilot["sent"][-1] == "reconcile"
    assert load(folder / "report.json")["integrated"]["conflicts"] == 1
    assert load(folder / "bundle.json")["flags"][0]["posts"] == ["1.1", "2.1"]
    assert_rebuilt(folder)


def test_retry_bill_includes_invalid_answer_and_missing_link_never_publishes(pilot):
    def retry(step, request):
        answer = reply(step, request)
        if step == "posts-1" and pilot["sent"].count(step) == 1:
            answer["products"][0]["posts"] = ["2.1"]
        return answer

    pilot["reply"] = retry
    folder = run.main(pilot["args"])
    report = load(folder / "report.json")
    assert report["requests"] == 10 and report["integrated"]["attempts"]["started"] == 11
    assert report["integrated"]["attempts"]["known_tokens"]["prompt"] == report["tokens"]["prompt"] + 11
    rows = check_dispatches(folder)
    [bad_wait] = [r for r in rows if r["event"] == "wait"]
    assert bad_wait["reason"] == "invalid" and bad_wait["retry"] == 0
    assert [r["retry"] for r in rows if r["event"] == "end" and r["step"] == "posts-1"] == [0, 1]
    assert load(folder / "bundle.json")["products"][0]["posts"] == ["1.1"]
    with pytest.raises(SystemExit, match="same flags"):
        run.main([*pilot["args"][:-2], "--run-id", "r1", "--form-limit", "65536"])
    assert len(pilot["sent"]) == 11


def test_real_gateway_contract_with_local_cloud_and_continuation(pilot, monkeypatch):
    """The actual gateway, bucket handover, schema whitelist, billing and continuation against local providers."""
    from datetime import UTC, datetime

    from test_ai_gateway import Clock, reader, settings

    from ai_gateway import fake, serve

    def model(body):
        keys = body["generationConfig"]["responseSchema"]["properties"]
        if "sidor" in keys:
            step = "list-1"
        elif "form" in keys:
            step = "form-1"
        elif "outline" in keys:
            step = "frame"
        elif "posts" in keys:
            ram = body["contents"][0]["parts"][-2]["text"].partition("\n")[2]
            step = "posts-" + json.loads(ram)["krav"][0]["id"][1:]
        else:
            step = "review"
        status, response = fake.answer(body)
        response["candidates"][0]["content"]["parts"][0]["text"] = json.dumps(reply(step, body))
        return status, response

    cloud = fake.Cloud(fake.in_two(model))
    config = settings() | {"DAY_LIMIT_USD": "45", "MONTH_LIMIT_USD": "450", "K_SERVICE": "ai-gateway-dev"}
    gateway = serve.Gateway(config, Clock(datetime(2026, 12, 18, 12, tzinfo=UTC)))
    _, sent = reader(cloud, gateway, monkeypatch, lambda _: None)
    # Only the long form exceeds a full Hydrogen segment.
    pilot["args"][pilot["args"].index("--form-limit") + 1] = "131072"
    folder = run.main(pilot["args"])
    assert sent[0:2] == ["GET /name", "GET /experiment/reading-200-v1"]
    assert sent[-1] == "GET /experiment/reading-200-v1"
    assert sum(s.startswith("PUT /files/") for s in sent) == 2
    records = [load(folder / "calls" / name) for name in read.records(folder)]
    assert next(c["segments"] for c in records if c["step"] == "form-1") == 2
    assert len(cloud.asked) == sum(c.get("segments", 1) for c in records)
    report = load(folder / "report.json")
    attempts = report["integrated"]["attempts"]
    assert attempts["experiment"][0]["spent_usd"] == 0 < attempts["experiment"][1]["spent_usd"] < 10
    assert attempts["experiment"][1]["held_usd"] == 0
    assert attempts["known_tokens"] == report["tokens"]
    check_dispatches(folder)
    before = len(sent)
    run.main(pilot["args"])
    assert len(sent) == before
