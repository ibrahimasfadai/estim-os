"""Replacements, retries and provenance on invented tenders through the integrated HTTP fixture."""
import io
import json
import re
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from http.client import BadStatusLine, IncompleteRead
from pathlib import Path

import openpyxl
import pytest
import test_integrated as fixtures
from test_integrated import USAGE, http_error, load, pdf, read, ref, reply, run

from pipeline import check, evidence, integrated, operations, save

pilot = fixtures.pilot
workbook_form = fixtures.workbook_form


def calls(folder):
    return {read.step_of(name): load(folder / "calls" / name) for name in read.records(folder)}


def ledger(folder):
    return [json.loads(line) for line in (folder / "attempts.jsonl").read_text().splitlines()]


def test_call_duration_includes_time_spent_formatting_its_start(pilot, monkeypatch):
    class Delayed(datetime):
        def isoformat(self, *args, **kwargs):
            time.sleep(.015)
            return super().isoformat(*args, **kwargs)

    # A worker can lose its time slice between sampling the clock and writing the timestamp.
    monkeypatch.setattr(operations, "datetime", Delayed)
    monkeypatch.setattr(read, "datetime", Delayed)
    folder = run.main(pilot["args"])
    ends = {r["id"]: datetime.fromisoformat(r["at"]) for r in ledger(folder) if r["event"] == "end"}
    for call in calls(folder).values():
        elapsed = ends[call["attempt_ids"][-1]] - datetime.fromisoformat(call["started"])
        assert elapsed.total_seconds() <= call["seconds"] + .001, call["step"]


@pytest.mark.parametrize("error", [ConnectionResetError(), IncompleteRead(b"partial")])
def test_incomplete_response_body_is_not_a_completed_segment(pilot, monkeypatch, error):
    fetch = urllib.request.urlopen

    class Lost(io.BytesIO):
        def read(self, *args):
            raise error

    def interrupt(req, timeout):
        response = fetch(req, timeout)
        if req.get_header("X-step") == "list-1" and pilot["sent"].count("list-1") == 1:
            response.close()
            return Lost()
        return response

    monkeypatch.setattr(urllib.request, "urlopen", interrupt)
    monkeypatch.setattr(read.Vertex, "pause", lambda *_: None)
    folder = run.main(pilot["args"])
    ends = [r for r in ledger(folder) if r.get("step") == "list-1" and r["event"] == "end"]
    assert [(r["status"], r["segment"], r["post_try"]) for r in ends] == [(0, 1, 1), (200, 1, 2)]
    assert "usage" not in ends[0] and ends[0]["response_status"] == 200
    assert load(folder / "report.json")["integrated"]["attempts"]["without_usage"] == 1
    assert run.rebuild(folder)["bundle.json"] == (folder / "bundle.json").read_bytes()
    pilot["sent"].clear()
    run.main(pilot["args"])
    assert not pilot["sent"]


def test_elapsed_time_uses_the_same_boundaries_as_contended_writes(pilot, monkeypatch):
    folder = pilot["folder"]
    folder.mkdir(parents=True)
    gateway = read.Vertex("hus/r1", events=folder, pilot=True)
    waiting, respond, ending = threading.Event(), threading.Event(), threading.Event()
    real, log = urllib.request.urlopen, gateway.ledger

    def hold(request, timeout):
        waiting.set()
        assert respond.wait(3)
        return real(request, timeout=timeout)

    def signal(action, **fields):
        if action == "end":
            ending.set()
        log(action, **fields)

    monkeypatch.setattr(urllib.request, "urlopen", hold)
    monkeypatch.setattr(gateway, "ledger", signal)
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(gateway.post, {"text": "Prov"}, "embed-0001", "gemini-embedding-2")
        assert waiting.wait(3)
        with gateway.ledger_lock:
            respond.set()
            assert ending.wait(3)
            time.sleep(0.06)
        future.result()
    _, start, end = ledger(folder)
    interval = datetime.fromisoformat(end["at"]) - datetime.fromisoformat(start["at"])
    assert end["seconds"] >= .05
    assert end["seconds"] == pytest.approx(interval.total_seconds(), abs=.01)


@pytest.mark.parametrize("target", ["list-1", "embed-0001", "decision-price-001"])
def test_invalid_gateway_success_is_one_billed_structured_retry(pilot, monkeypatch, target):
    def invalid(step, request):
        if step == target:
            raise http_error(502, json.dumps({"error": "invalid", "usage": USAGE}), **{"X-AI-Gateway": "invalid"})
        return reply(step, request)

    monkeypatch.setattr(read.Vertex, "pause", lambda *_: pytest.fail("invalid answer triggered transport retry"))
    pilot["reply"] = invalid
    with pytest.raises(SystemExit, match="invalid model reply"):
        run.main(pilot["args"])
    folder = pilot["folder"]
    rows = [r for r in ledger(folder) if r.get("step") == target]
    ends = [r for r in rows if r["event"] == "end"]
    assert [(r["status"], r["gateway"], r["retry"], r["post_try"]) for r in ends] == [
        (502, "invalid", 0, 1), (502, "invalid", 1, 1)]
    assert [(r["id"], r["reason"], r["seconds"]) for r in rows if r["event"] == "wait"] == [
        (ends[0]["id"], "invalid", 0)]
    bad = [load(p) for p in (folder / "calls").glob(f"*-{target}*.incomplete.json")]
    assert len(bad) == len(ends) == pilot["sent"].count(target)
    for record in bad:
        end = ends[record["retry"]]
        assert record["segments"] == 1 and record["finish"] == "INVALID" and record["invalid"] == "gateway"
        assert record["usage"] == end["usage"] == USAGE and record["attempt_ids"] == [end["id"]]
    pilot["reply"] = reply
    run.main(pilot["args"])
    report = load(folder / "report.json")
    assert report["integrated"]["attempts"]["known_tokens"]["prompt"] == report["tokens"]["prompt"] + 20
    assert run.rebuild(folder)["bundle.json"] == (folder / "bundle.json").read_bytes()


@pytest.mark.parametrize("usage", [None, USAGE, {**USAGE, "cached": 11}, {**USAGE, "prompt": True}])
def test_invalid_continuation_keeps_known_segments_without_raw_text(pilot, monkeypatch, usage):
    real = urllib.request.urlopen
    dispatches = []

    def interrupted(req, timeout):
        if req.get_header("X-step") != "list-1" or len(dispatches) >= 2:
            return real(req, timeout=timeout)
        dispatches.append(json.loads(req.data))
        if "continuationToken" not in dispatches[-1]:
            return io.BytesIO(json.dumps({
                "candidates": [{"finishReason": "CONTINUATION", "continuationToken": "token",
                                "content": {"parts": [{"text": "secret provider fragment"}]}}],
                "usageMetadata": {"promptTokenCount": 13, "candidatesTokenCount": 3}}).encode())
        receipt = {"error": "invalid", **({"usage": usage} if usage else {})}
        raise http_error(502, json.dumps(receipt), **{"X-AI-Gateway": "invalid"})

    monkeypatch.setattr(urllib.request, "urlopen", interrupted)
    monkeypatch.setattr(read.Vertex, "pause", lambda *_: pytest.fail("unexpected backoff"))
    folder = pilot["folder"]
    if usage == USAGE:
        run.main(pilot["args"])
    else:
        with pytest.raises(SystemExit, match="invalid model reply"):
            run.main(pilot["args"])
        assert not pilot["sent"]
        assert not any(r["event"] == "wait" for r in ledger(folder))
        run.main(pilot["args"])
    [bad] = (folder / "calls").glob("*-list-1.incomplete.json")
    failed = load(bad)
    assert failed["finish"] == "INVALID" and failed["segments"] == len(failed["attempt_ids"]) == 2
    assert "secret provider" not in bad.read_text()
    report = load(folder / "report.json")
    if usage == USAGE:
        assert failed["usage"] == {**USAGE, "prompt": 23, "output": 3}
        assert calls(folder)["list-1"]["retry"] == 1
    else:
        assert "usage" not in failed and "usage" not in report["asked_again"][0]
        assert report["integrated"]["attempts"]["without_usage"] == 1
    assert run.rebuild(folder)["report.json"] == (folder / "report.json").read_bytes()


def test_truncated_invalid_receipt_stops_once_then_resumes(pilot, monkeypatch):
    target = "decision-price-001"

    def broken(n: int = -1):
        raise IncompleteRead(b'{"usage":')

    def respond(step, body):
        if step == target and pilot["sent"].count(step) == 1:
            error = http_error(502, "", **{"X-AI-Gateway": "invalid"})
            error.read = broken
            raise error
        return reply(step, body)

    pilot["reply"] = respond
    monkeypatch.setattr(read.Vertex, "pause", lambda *_: pytest.fail("unexpected backoff"))
    with pytest.raises(SystemExit, match="invalid model reply"):
        run.main(pilot["args"])
    folder = pilot["folder"]
    [bad] = (folder / "calls").glob(f"*-{target}.incomplete.json")
    [end] = [r for r in ledger(folder) if r.get("step") == target and r["event"] == "end"]
    assert end["gateway"] == "invalid" and "usage" not in end
    assert load(bad)["attempt_ids"] == [end["id"]] and "usage" not in load(bad)
    assert pilot["sent"].count(target) == 1 and not (folder / "bundle.json").exists()
    run.main(pilot["args"])
    assert pilot["sent"].count(target) == 2 and pilot["sent"].count("list-1") == 1
    assert run.rebuild(folder)["report.json"] == (folder / "report.json").read_bytes()


@pytest.mark.parametrize("refusal", [True, False])
def test_parallel_failures_report_the_trigger_even_when_another_worker_exits_first(pilot, monkeypatch, refusal):
    ready, stopped = threading.Event(), threading.Event()
    second_ready, later = threading.Event(), threading.Event()
    original = operations.Operations.stop

    def observe(self, error):
        original(self, error)
        if isinstance(error, read.InvalidReply) or "has stopped" in str(error):
            stopped.set()
        if "later failure" in str(error):
            later.set()

    def delayed(n: int = -1):
        assert stopped.wait(5) and later.wait(5)
        message = b"experiment is closed"
        return message if n < 0 else message[:n]

    def answer(step, body):
        if step == "posts-2" and refusal:
            second_ready.set()
            assert stopped.wait(5)
            raise http_error(422, "later failure")
        if step == "posts-1":
            ready.set()
            if refusal:
                raise http_error(503, "busy")
            assert stopped.wait(5)
            raise http_error(422, "later failure")
        if step == "review":
            assert ready.wait(5)
            if refusal:
                assert second_ready.wait(5)
                error = http_error(429, "", **{"X-AI-Gateway": "refused"})
                error.read = delayed
                raise error
            raise http_error(502, '{"error":"invalid"}', **{"X-AI-Gateway": "invalid"})
        return reply(step, body)

    monkeypatch.setattr(operations.Operations, "stop", observe)
    pilot["reply"] = answer
    with pytest.raises(SystemExit, match="experiment is closed" if refusal else "invalid model reply"):
        run.main(pilot["args"])
    assert not (pilot["folder"] / "bundle.json").exists()


@pytest.mark.parametrize("error", [IncompleteRead(b'{"limit'), BadStatusLine("HTTP/1.1 2")])
def test_unreadable_final_balance_does_not_replace_the_terminal_refusal(pilot, monkeypatch, error):
    real = urllib.request.urlopen

    def interrupt(req, timeout):
        if "/experiment/" in req.full_url and pilot["sent"]:
            raise error
        return real(req, timeout)

    def refuse(step, body):
        raise http_error(429, "experiment is closed", **{"X-AI-Gateway": "refused"})

    pilot["reply"] = refuse
    monkeypatch.setattr(urllib.request, "urlopen", interrupt)
    with pytest.raises(SystemExit, match="experiment is closed"):
        run.main(pilot["args"])
    assert ledger(pilot["folder"])[-1]["unavailable"]


@pytest.mark.parametrize("code", [422, 502])
def test_plain_gateway_errors_keep_their_own_retry_policy(pilot, monkeypatch, code):
    delays = []
    monkeypatch.setattr(read.Vertex, "pause", lambda _, n: delays.append(n))

    def fail(step, request):
        if step == "list-1" and pilot["sent"].count(step) == 1:
            raise http_error(code, "blocked or unavailable")
        return reply(step, request)

    pilot["reply"] = fail
    if code == 422:
        with pytest.raises(SystemExit, match="HTTP 422"):
            run.main(pilot["args"])
        assert not delays and pilot["sent"] == ["list-1"]
    else:
        folder = run.main(pilot["args"])
        assert delays == [15] and len(calls(folder)["list-1"]["attempt_ids"]) == 2


def test_new_split_reuses_identical_requests_and_tracks_current_inputs(pilot, monkeypatch):
    folder = run.main(pilot["args"])
    original = calls(folder)
    pilot["sent"].clear()
    monkeypatch.setattr(integrated, "EXTRACT", integrated.EXTRACT + "!")
    pilot["finish"] = lambda step: "MAX_TOKENS" if step == "list-1" else "STOP"
    run.main(pilot["args"])
    saved = calls(folder)
    assert pilot["sent"] == ["list-1", "list-1-a", "list-1-b"]
    for step in original.keys() - {"list-1"}:
        assert saved[step] == original[step]
    report = load(folder / "report.json")
    graph = report["integrated"]["dependencies"]
    assert graph.keys() == saved.keys() and all(set(takes) <= saved.keys() for takes in graph.values())
    assert graph["frame"][:2] == ["list-1-a", "list-1-b"]
    assert graph["embed-0002"] == ["list-1-b"]
    assert run.rebuild(folder)["report.json"] == (folder / "report.json").read_bytes()
    graph["frame"] = ["list-1"]
    save(folder / "report.json", report)
    with pytest.raises(read.Stop, match="dependency"):
        run.rebuild(folder)


def test_failed_only_never_replaces_the_committed_split(pilot, monkeypatch):
    pilot["finish"] = lambda step: "MAX_TOKENS" if step == "list-1" else "STOP"
    folder = run.main(pilot["args"])
    marker = load(folder / "splits/list-1.json")
    original = read.records(folder)
    only = [*pilot["args"], "--only", "list-1"]
    pilot["sent"].clear()
    run.main(only)
    assert not pilot["sent"]
    monkeypatch.setattr(integrated, "EXTRACT", integrated.EXTRACT + "!")
    with pytest.raises(SystemExit, match="incomplete response"):
        run.main(only)
    assert pilot["sent"] == ["list-1"]
    pilot["finish"] = lambda step: "STOP"
    pilot["reply"] = lambda step, body: {}
    with pytest.raises(SystemExit, match="wrong object fields"):
        run.main(only)
    assert pilot["sent"] == ["list-1"] * 3 and original == read.records(folder)
    assert load(folder / "splits/list-1.json") == marker
    assert run.rebuild(folder)["bundle.json"] == (folder / "bundle.json").read_bytes()
    (folder / "calls" / marker["file"]).write_bytes(b"{}")
    with pytest.raises(read.Stop):
        run.rebuild(folder)


def test_only_can_finish_one_missing_leaf_before_its_sibling(pilot):
    def stop(step, request):
        if step == "list-1-a":
            raise KeyboardInterrupt
        return reply(step, request)

    pilot["finish"] = lambda step: "MAX_TOKENS" if step == "list-1" else "STOP"
    pilot["reply"] = stop
    with pytest.raises(KeyboardInterrupt):
        run.main(pilot["args"])
    pilot["reply"] = reply
    run.main([*pilot["args"], "--only", "list-1-b"])
    assert pilot["sent"] == ["list-1", "list-1-a", "list-1-b"]
    folder = run.main(pilot["args"])
    assert pilot["sent"][3] == "list-1-a" and pilot["sent"].count("list-1-b") == 1
    assert run.rebuild(folder)["bundle.json"] == (folder / "bundle.json").read_bytes()


def test_nested_overflows_resume_in_page_order(pilot):
    tender = Path(pilot["args"][0])
    for n in range(3, 10):
        (tender / f"Hus {n}.pdf").write_bytes(pdf([f"Installera {n} uttag"]))

    def interrupt(step, body):
        if step == "list-1-b-a":
            raise KeyboardInterrupt
        return reply(step, body)

    branches = {"list-1", "list-1-a", "list-1-b", "list-1-b-b"}
    pilot["finish"] = lambda step: "MAX_TOKENS" if step in branches else "STOP"
    pilot["reply"] = interrupt
    with pytest.raises(KeyboardInterrupt):
        run.main(pilot["args"])
    saved = calls(pilot["folder"])
    pilot["sent"].clear()
    pilot["reply"] = reply
    folder = run.main(pilot["args"])
    assert not (saved.keys() | (branches - {"list-1-b-b"})).intersection(pilot["sent"])
    report = load(folder / "report.json")["integrated"]
    assert set(report["splits"]) == branches
    assert [s["d"] for s in report["pages"]] == [f"D{i}" for i in range(1, 10)]
    assert run.rebuild(folder)["report.json"] == (folder / "report.json").read_bytes()


def test_cancel_before_fresh_publication_revokes_old_completion(pilot, monkeypatch):
    folder = run.main(pilot["args"])

    def change(step, body):
        result = reply(step, body)
        if step == "posts-1":
            result["posts"][0].update(t=12)
        return result

    def interrupt(path, data):
        if path == folder / "bundle.json":
            raise KeyboardInterrupt
        save(path, data)

    pilot["reply"] = change
    with monkeypatch.context() as m:
        m.setattr(run, "save", interrupt)
        with pytest.raises(KeyboardInterrupt):
            run.main([*pilot["args"], "--fresh"])
    assert not (folder / "bundle.json").exists()
    assert load(folder / "report.json")["hours"] == 16
    assert json.loads((folder / "events.jsonl").read_text().splitlines()[-1])["outcome"] == "cancelled"
    with pytest.raises(SystemExit, match="no completed bundle"):
        run.main([*pilot["args"], "--stored"])
    pilot["sent"].clear()
    run.main(pilot["args"])
    assert not pilot["sent"] and run.rebuild(folder)["bundle.json"] == (folder / "bundle.json").read_bytes()


def test_refused_first_request_does_not_count_again_on_fresh(pilot):
    def refused(step, request):
        raise http_error(429, "paused", **{"X-AI-Gateway": "refused"})

    pilot["reply"] = refused
    with pytest.raises(SystemExit, match="paused"):
        run.main(pilot["args"])
    assert not (pilot["folder"] / "calls").exists()
    pilot["reply"] = reply
    folder = run.main([*pilot["args"], "--fresh"])
    attempts = load(folder / "report.json")["integrated"]["attempts"]
    assert attempts["started"] == 10 and len(attempts["experiment"]) == 2
    assert len(list(folder.glob("calls-*/attempts.jsonl"))) == 1


def test_from_keeps_inherited_ledgers_separate_and_checkable(pilot):
    original = run.main(pilot["args"])
    pilot["sent"].clear()
    folder = run.main([*pilot["args"][:-1], "r2", "--from", str(original)])
    assert not pilot["sent"] and calls(folder) == calls(original)
    assert not load(folder / "report.json")["integrated"]["attempts"]["started"]
    assert run.rebuild(folder)["report.json"] == (folder / "report.json").read_bytes()
    [inherited] = (folder / "inherited").glob("*.jsonl")
    assert inherited.read_bytes() == (original / "attempts.jsonl").read_bytes()
    inherited.unlink()
    with pytest.raises(read.Stop, match="dispatch history"):
        run.rebuild(folder)


@pytest.mark.parametrize("defect", ["crosswire", "segment", "usage", "invocation", "duplicate", "takes", "request"])
def test_corrupt_attempts_stop_before_spending_again(pilot, defect):
    def interrupt(step, body):
        if step == "frame":
            raise KeyboardInterrupt
        return reply(step, body)

    pilot["reply"] = interrupt
    with pytest.raises(KeyboardInterrupt):
        run.main(pilot["args"])
    folder = pilot["folder"]
    path = next((folder / "calls").glob("*-embed-0001.json"))
    record = load(path)
    if defect == "crosswire":
        record["attempt_ids"] = calls(folder)["embed-0002"]["attempt_ids"]
    if defect == "segment":
        record["segments"] = 2
    if defect == "usage":
        record["usage"]["prompt"] += 1
    if defect == "invocation":
        record["invocation"] = "different"
    if defect == "duplicate":
        record["attempt_ids"] *= 2
    if defect == "takes":
        record["takes"] = ["list-99"]
    if defect == "request":
        record["request"]["text"] = "Fel krav"
    save(path, record)
    pilot["reply"] = reply
    pilot["sent"].clear()
    with pytest.raises(SystemExit, match="dispatch history"):
        run.main(pilot["args"])
    assert not pilot["sent"] and not (folder / "bundle.json").exists()


def test_changed_pdf_cannot_mix_old_lines_and_new_images(pilot):
    run.main(pilot["args"])
    pilot["sent"].clear()
    (Path(pilot["args"][0]) / "Hus 1.pdf").write_bytes(pdf(["Installera 929 uttag"]))
    with pytest.raises(SystemExit, match="PDF differs"):
        run.main(pilot["args"])
    assert not pilot["sent"]


@pytest.mark.parametrize("text", ["S" * 8193, "Ö" * 4097, "8 kr " * 800], ids=["long", "utf8", "after-redaction"])
def test_oversized_extraction_is_retried_before_becoming_a_cache_hit(pilot, text):
    def oversized(step, body):
        result = reply(step, body)
        if step == "list-1":
            result["krav"][0]["text"] = text
        return result

    pilot["reply"] = oversized
    with pytest.raises(SystemExit, match="embedding input limit"):
        run.main(pilot["args"])
    assert pilot["sent"] == ["list-1", "list-1"]
    assert not read.records(pilot["folder"])
    pilot["reply"] = reply
    folder = run.main(pilot["args"])
    assert pilot["sent"][2] == "list-1"
    assert len(load(folder / "report.json")["asked_again"]) == 2


def test_cumulative_continuation_limit_applies_to_terminal_segment(pilot, monkeypatch):
    fetch = urllib.request.urlopen
    attempt = read.Vertex.attempt
    waiting = threading.Event()
    pilot["args"][4] = "65537"

    def concurrent_frame(self, request, step):
        if step == "frame":
            waiting.set()
            assert self.stopped.wait(5)
        return attempt(self, request, step)

    def longer(request, timeout):
        if request.get_header("X-step") != "form-1":
            return fetch(request, timeout=timeout)
        body = json.loads(request.data)
        first = "continuationToken" not in body
        valid = json.dumps(reply("form-1", body))
        candidate = {"content": {"parts": [{"text": valid[:20] if first else valid[20:]}]},
                     "finishReason": "CONTINUATION" if first else "STOP"}
        if first:
            candidate["continuationToken"] = "next"
        else:
            assert waiting.wait(5)
        tokens = {"promptTokenCount": 100, "candidatesTokenCount": 65536 if first else 110}
        return io.BytesIO(json.dumps({"candidates": [candidate], "usageMetadata": tokens}).encode())

    monkeypatch.setattr(read.Vertex, "attempt", concurrent_frame)
    monkeypatch.setattr(urllib.request, "urlopen", longer)
    with pytest.raises(SystemExit, match="incomplete response"):
        run.main(pilot["args"])
    folder = pilot["folder"]
    [bad] = (folder / "calls").glob("*-form-1.incomplete.json")
    assert load(bad)["usage"]["output"] == 65646
    assert "form-1" not in calls(folder) and not (folder / "bundle.json").exists()


@pytest.mark.parametrize(("step", "rows", "key"), [
    ("frame", "outline", "nr"), ("posts-1", "products", "id"), ("review", "checklist", "id")])
def test_source_selection_separator_is_rejected_before_publication(pilot, step, rows, key):
    def malformed(name, request):
        answer = reply(name, request)
        if name == step and pilot["sent"].count(step) == 1:
            answer[rows][0][key] += ":EL"
        return answer

    pilot["reply"] = malformed
    folder = run.main(pilot["args"])
    assert pilot["sent"].count(step) == 2
    assert ":EL" not in (folder / "bundle.json").read_text()


def test_reserved_section_key_is_retried_in_frame(pilot):
    def reserved(step, body):
        result = reply(step, body)
        if step == "frame" and pilot["sent"].count(step) == 1:
            result["sections"][1]["k"] = "2.incomplete"
            result["pages"]["sections"][1]["k"] = "2.incomplete"
            result["outline"][1].update(nr="2.incomplete.1", sec="2.incomplete")
        return result

    pilot["reply"] = reserved
    folder = run.main(pilot["args"])
    assert pilot["sent"].count("frame") == 2 and "posts-2.incomplete" not in pilot["sent"]
    assert run.rebuild(folder)["bundle.json"] == (folder / "bundle.json").read_bytes()


def test_every_conflict_needs_its_own_disposition(pilot):
    def conflicting(step, body):
        if step == "reconcile":
            return {"flags": [{"id": "F1", "kind": "notering", "title": "Annat", "desc": "Annat",
                               "posts": [], "refs": [ref(2)]}],
                    "checklist": [], "products": [], "tallies": []}
        result = reply(step, body)
        if step == "frame":
            result["pages"]["all"] = [{"d": "D1", "p": [1]}]
        if step == "posts-2":
            result["tallies"][0]["src"] = ref(1)
        return result

    pilot["reply"] = conflicting
    with pytest.raises(SystemExit, match="reconcile"):
        run.main(pilot["args"])
    assert pilot["sent"].count("reconcile") == 2 and not (pilot["folder"] / "bundle.json").exists()


def test_planned_obligations_require_explicit_delivery(pilot):
    def lost(step, body):
        result = reply(step, body)
        if step == "frame":
            result["outline"][0]["krav"] = ["K1", "K2"]
            result["outline"][1]["krav"] = []
        if step == "posts-1":
            result["posts"][0].pop("krav")
        if step == "posts-2":
            result["posts"][0]["krav"] = []
        return result

    pilot["reply"] = lost
    with pytest.raises(SystemExit, match="posts-1"):
        run.main(pilot["args"])
    assert pilot["sent"].count("posts-1") == 2 and not (pilot["folder"] / "bundle.json").exists()


def test_arbitrary_cells_are_not_checked_citations(pilot):
    shortened = {**ref(1), "q": "Installera"}

    def altered(step, body):
        result = reply(step, body)
        if step == "frame":
            cells = [{"k": k, "text" if isinstance(v, str) else "number": v} for k, v in shortened.items()]
            result["tables"] = [{"id": "T", "title": "Antal", "cols": [{"k": k, "label": k} for k in shortened],
                                 "rows": [{"id": "R", "lvl": "A", "cells": cells, "refs": [], "posts": ["1.1"]}]}]
        if step == "review":
            result["checklist"][0]["refs"] = [shortened]
        return result

    pilot["reply"] = altered
    with pytest.raises(SystemExit, match="review"):
        run.main(pilot["args"])
    assert pilot["sent"].count("review") == 2 and not (pilot["folder"] / "bundle.json").exists()


def test_retried_review_retains_all_altered_sources_without_tainting_the_correction(pilot):
    altered = [{**ref(1), "q": f"Installera {n} uttag"} for n in (999, 998)]

    def changed(step, body):
        result = reply(step, body)
        if step == "review" and pilot["sent"].count(step) == 1:
            result["checklist"][0]["refs"] = altered
        return result

    pilot["reply"] = changed
    folder = run.main(pilot["args"])
    [bad] = (folder / "calls").glob("*-review.incomplete.json")
    failed = load(bad)
    assert pilot["sent"].count("review") == 2
    assert [entry["ref"] for entry in failed["dropped"]] == altered
    report = load(folder / "report.json")
    assert report["quotes"]["dropped"] == 0
    assert report["integrated"]["failed_dropped"] == [
        {k: failed[k] for k in ("step", "attempt_ids", "dropped")}]
    assert run.rebuild(folder)["report.json"] == (folder / "report.json").read_bytes()


@pytest.mark.parametrize("mode", ["missing", "empty", "wrong", "answer", "multiple"])
def test_retried_form_keeps_missing_evidence_separate_from_success(pilot, mode):
    def missing(step, body):
        result = reply(step, body)
        if step == "form-1" and pilot["sent"].count(step) == 1:
            field = result["form"][0]
            if mode in ("missing", "multiple"):
                del field["refs"]
                if mode == "multiple":
                    result["form"][1]["refs"] = [ref(1)]
            elif mode == "answer":
                field["answer"] = {"value": "Ja", "refs": []}
            else:
                field["refs"] = [] if mode == "empty" else [ref(1)]
        return result

    pilot["reply"] = missing
    folder = run.main(pilot["args"])
    [bad] = (folder / "calls").glob("*-form-1.incomplete.json")
    failed = load(bad)
    report = load(folder / "report.json")
    assert report["quotes"]["dropped"] == 0
    assert len(failed["dropped"]) == (2 if mode == "multiple" else 1)
    assert report["integrated"]["failed_dropped"] == [
        {k: failed[k] for k in ("step", "attempt_ids", "dropped")}]
    assert run.rebuild(folder)["report.json"] == (folder / "report.json").read_bytes()


def test_identified_form_needs_an_explicit_false_positive_disposition(pilot):
    def empty(step, body):
        if step == "form-1":
            assert body["generationConfig"]["responseSchema"] == evidence.schema("form")
            if pilot["sent"].count(step) == 1:
                return {"form": []}
            return {"form": [], "noForm": "Sidan visar bara ett exempel."}
        return reply(step, body)

    pilot["reply"] = empty
    folder = run.main(pilot["args"])
    assert pilot["sent"].count("form-1") == 2
    [form] = load(folder / "report.json")["integrated"]["forms"]
    assert form["fields"] == 0 and form["noForm"] == "Sidan visar bara ett exempel."
    assert run.rebuild(folder)["report.json"] == (folder / "report.json").read_bytes()


def test_wrapped_prices_headings_and_metadata_are_masked_before_forwarding(pilot, workbook_form):
    path = workbook_form.rename(workbook_form.with_name("Hus 2 tillägg 64519 kr.xlsx"))
    book = openpyxl.load_workbook(path)
    sheet = book.worksheets[1]
    sheet["A6"] = "i " * 85 + "56789 kr"
    sheet["C6"], sheet["C6"].number_format = 29384, "0 [$kr-41D]"
    sheet["H8"], sheet["H8"].number_format = 92573, "0 [$SEK-41D]"
    sheet.column_dimensions["H"].hidden = True
    sheet["C7"], sheet["C7"].number_format = 72434, '"SEK "0'
    sheet["B9"] = "Pris kr"
    book.save(path)
    fields = pilot["reply"]
    quotes = []

    def echo(step, body):
        result = fields(step, body)
        if step == "list-1":
            text = body["contents"][0]["parts"][1]["text"]
            assert "B9: Pris kr" in text
            for line, q in re.findall(r"(?m)^\[(\d+)\] ((?:C6|H8|C7): [^\n]*)", text):
                quotes.append({**ref(2), "line": int(line), "endLine": int(line), "q": q})
            assert len(quotes) == 3 and all("[belopp maskerat]" in r["q"] for r in quotes)
            result["krav"][1].update(text="Kontrollera " + " ".join(r["q"] for r in quotes), refs=quotes)
        if step == "frame":
            result["sections"][0]["name"] = "Installera 64518 kr och SEK 12345"
            result["meta"]["client"] = "Arbete 33567\nkr"
        if step == "review":
            result["checklist"][0]["refs"] = quotes
        return result

    pilot["reply"] = echo
    folder = run.main(pilot["args"])
    for step, request in pilot["requests"].items():
        content = request.get("contents")
        text = " ".join(p["text"] for p in content[0]["parts"] if "text" in p) if content else request["text"]
        sent = text.translate(str.maketrans("", "", " \u00a0\u202f"))
        for digits in ("64519", "56789", "29384", "92573", "72434", "64518", "12345", "33567"):
            assert digits not in sent, step
    assert "Installera [belopp maskerat] kr och SEK [belopp maskerat]" in str(pilot["requests"]["posts-1"])
    assert load(folder / "report.json")["quotes"]["dropped"] == 0
    restored = load(folder / "bundle.json")["krav"][1]["refs"]
    assert [r["line"] for r in restored] == [r["line"] for r in quotes]
    assert all(str(n) in str(restored) for n in (29384, 72434, 92573))
    assert run.rebuild(folder)["bundle.json"] == (folder / "bundle.json").read_bytes()


@pytest.mark.parametrize("old", ["unversioned", "v2", "v3", "missing_positions"])
def test_obsolete_workbook_intake_needs_fresh_for_live_use(pilot, workbook_form, old):
    folder = run.main(pilot["args"])
    data = load(folder / "intake.json")
    assert data["workbook_version"] == 4
    if old == "unversioned":
        data.pop("workbook_version")
    elif old in ("v2", "v3"):
        data["workbook_version"] = int(old[1:])
    else:
        data["files"][1]["pages"][0].pop("private_numbers")
    save(folder / "intake.json", data)
    pilot["sent"].clear()
    assert run.rebuild(folder)["bundle.json"] == (folder / "bundle.json").read_bytes()
    with pytest.raises(SystemExit, match="older workbook intake needs --fresh"):
        run.main(pilot["args"])
    assert not pilot["sent"]
    run.main([*pilot["args"], "--fresh"])
    assert load(folder / "intake.json")["workbook_version"] == 4


def test_numbered_legacy_wrap_preserves_each_box_and_hides_split_digits():
    boxes = [[8, 8, 20, 2, "A6: Tillägg 56789"], [8, 10, 4, 2, "kr"], [13, 10, 6, 2, "B6: 2 st"]]
    data = {"files": [{"id": "D1", "kind": "xlsx", "name": "Pris 59278 kr.xlsx", "pages": [{"p": 1}]}]}
    view = integrated.numbered_intake(data, {"D1": [boxes]}, False)
    [doc] = view["files"]
    assert "59278" not in doc["name"]
    assert doc["pages"][0]["text"] == "[1] A6: Tillägg [belopp maskerat]\n[2] kr\n[3] B6: 2 st"
    assert boxes[0] == [8, 8, 20, 2, "A6: Tillägg 56789"]
    source = {"d": "D1", "p": 1, "line": 1, "endLine": 2, "q": "Tillägg [belopp maskerat] kr"}
    assert check.anchored(source, [boxes], keep_mask=True, redact=True) == (1, "Tillägg [belopp maskerat]\nkr")
    assert check.anchored(source, [boxes], keep_mask=False) == (1, "Tillägg 56789\nkr")
    assert check.anchored({**source, "q": "56789 kr"}, [boxes], keep_mask=True, redact=True) is None


def test_unassigned_informational_disagreement_visible_in_bundle(pilot):
    def informational(step, body):
        result = reply(step, body)
        if step == "list-1":
            result["krav"][1]["cat"] = "ritningsnot"
        if step == "frame":
            result["outline"][1]["krav"] = []
        if step == "posts-2":
            result["posts"][0]["krav"] = []
        return result

    pilot["reply"] = informational
    folder = run.main(pilot["args"])
    assert load(folder / "report.json")["integrated"]["closing"]["price_review"] == ["K2"]
    assert any(f["refs"] == [ref(2)] and "K2" in f["title"] for f in load(folder / "bundle.json")["flags"])


def test_real_gateway_bounds_and_charges_a_malformed_decision(pilot, monkeypatch):
    from datetime import UTC

    from test_ai_gateway import Clock, reader, settings

    from ai_gateway import fake, serve

    def model(body):
        keys = body["generationConfig"]["responseSchema"]["properties"]
        step = "list-1" if "sidor" in keys else "form-1"
        status, response = fake.answer(body)
        response["candidates"][0]["content"]["parts"][0]["text"] = json.dumps(reply(step, body))
        return status, response

    def decide(body):
        status, response = fake.decide(body)
        if "K1" in body["questions"]:
            del response["answers"]["K1"]
        return status, response

    cloud = fake.Cloud(model)
    monkeypatch.setattr(cloud, "decide", decide)
    config = settings() | {"DAY_LIMIT_USD": "45", "MONTH_LIMIT_USD": "450", "K_SERVICE": "ai-gateway-dev"}
    gateway = serve.Gateway(config, Clock(datetime(2026, 12, 18, 12, tzinfo=UTC)))
    reader(cloud, gateway, monkeypatch, lambda _: None)
    monkeypatch.setattr(read.Vertex, "pause", lambda *_: pytest.fail("unexpected backoff"))
    with pytest.raises(SystemExit, match="invalid model reply"):
        run.main(pilot["args"])
    folder = pilot["folder"]
    assert sum("K1" in body.get("questions", {}) for body in cloud.asked) == 2
    ends = [r for r in ledger(folder) if r.get("step") == "decision-price-001" and r["event"] == "end"]
    assert [(r["status"], r["gateway"], r["retry"]) for r in ends] == [(502, "invalid", 0), (502, "invalid", 1)]
    assert all(r["usage"]["prompt"] > 0 for r in ends)
    assert len(list((folder / "calls").glob("*-decision-price-001*.incomplete.json"))) == 2
    assert not (folder / "bundle.json").exists()


def test_successful_only_revokes_completion_until_remaining_steps_replay(pilot, monkeypatch):
    folder = run.main(pilot["args"])
    monkeypatch.setattr(integrated, "EXTRACT", integrated.EXTRACT + "!")
    pilot["sent"].clear()
    run.main([*pilot["args"], "--only", "list-1"])
    assert pilot["sent"] == ["list-1"] and not (folder / "bundle.json").exists()
    with pytest.raises(read.Stop, match="completed bundle"):
        run.rebuild(folder)
    run.main(pilot["args"])
    assert pilot["sent"] == ["list-1"]
    assert run.rebuild(folder)["bundle.json"] == (folder / "bundle.json").read_bytes()
