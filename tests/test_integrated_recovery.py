"""Replacements, retries and provenance on invented tenders through the integrated HTTP fixture."""
import io
import json
import re
import threading
import urllib.request
from http.client import IncompleteRead
from pathlib import Path

import openpyxl
import pytest
import test_integrated as fixtures
from test_integrated import USAGE, assert_rebuilt, http_error, load, pdf, read, ref, reply, run

from pipeline import check, evidence, integrated, save

pilot = fixtures.pilot
workbook_form = fixtures.workbook_form


def calls(folder):
    return {read.step_of(name): load(folder / "calls" / name) for name in read.records(folder)}


def ledger(folder):
    return [json.loads(line) for line in (folder / "attempts.jsonl").read_text().splitlines()]


def test_incomplete_response_body_is_not_a_completed_segment(pilot, monkeypatch):
    fetch = urllib.request.urlopen

    class Lost(io.BytesIO):
        def read(self, *args):
            raise IncompleteRead(b"partial")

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
    assert_rebuilt(folder)
    pilot["sent"].clear()
    run.main(pilot["args"])
    assert not pilot["sent"]


def test_invalid_gateway_success_is_one_billed_structured_retry(pilot, monkeypatch):
    target = "list-1"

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
    assert_rebuilt(folder)


@pytest.mark.parametrize("usage", [None, USAGE])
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
    assert_rebuilt(folder)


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
    assert_rebuilt(folder)
    graph["frame"] = ["list-1"]
    save(folder / "report.json", report)
    with pytest.raises(read.Stop) as exc:
        run.rebuild(folder)
    assert exc.value.reason == "record"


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
    assert not pilot["sent"]
    assert_rebuilt(folder)


@pytest.mark.parametrize("defect", ["crosswire", "segment", "usage", "request"])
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
    assert_rebuilt(folder)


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
    assert_rebuilt(folder)


@pytest.mark.parametrize("old", ["v3", "missing_positions"])
def test_obsolete_workbook_intake_needs_fresh_for_live_use(pilot, workbook_form, old):
    folder = run.main(pilot["args"])
    data = load(folder / "intake.json")
    assert data["workbook_version"] == 4
    if old == "v3":
        data["workbook_version"] = 3
    else:
        data["files"][1]["pages"][0].pop("private_numbers")
    save(folder / "intake.json", data)
    pilot["sent"].clear()
    assert_rebuilt(folder)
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


def test_successful_only_revokes_completion_until_remaining_steps_replay(pilot, monkeypatch):
    folder = run.main(pilot["args"])
    monkeypatch.setattr(integrated, "EXTRACT", integrated.EXTRACT + "!")
    pilot["sent"].clear()
    run.main([*pilot["args"], "--only", "list-1"])
    assert pilot["sent"] == ["list-1"] and not (folder / "bundle.json").exists()
    with pytest.raises(read.Stop) as exc:
        run.rebuild(folder)
    assert exc.value.reason == "record"
    run.main(pilot["args"])
    assert pilot["sent"] == ["list-1"]
    assert_rebuilt(folder)
