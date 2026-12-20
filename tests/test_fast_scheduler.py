"""Invented uploads and concurrent gateway traffic for the opt-in Flash reader."""
import hashlib
import io
import json
import os
import threading
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
import test_integrated as fixtures
from test_integrated import assert_rebuilt, check_dispatches, http_error, load, read, ref, reply, run
from test_integrated_recovery import calls

from pipeline import evidence

pilot = fixtures.pilot


@pytest.fixture
def fast(pilot, monkeypatch):
    pilot["args"].append("--fast")
    pilot["balance"] = {"spent_usd": 5.5001464975, "held_usd": 0, "limit_usd": 15.50}
    fetch = urllib.request.urlopen

    def model(req, timeout):
        if "/generate/" not in req.full_url:
            return fetch(req, timeout)
        assert req.full_url == "https://gateway.test/generate/gemini-3.8-flash"
        assert req.get_header("X-experiment") == "reading-200-v1" and req.get_header("X-run") == "hus/r1"
        step = req.get_header("X-step")
        pilot["sent"].append(step)
        body = pilot["requests"][step] = json.loads(req.data)
        config = body["generationConfig"]
        assert config["thinkingConfig"] == {"thinkingLevel": "low"}
        assert 0 < config["maxOutputTokens"] <= 65536
        answer = pilot["reply"](step, body)
        if step.startswith("list-"):
            from pipeline import fast_extract
            schema = config["responseSchema"]
            quality = "--quality" in pilot["args"] or os.environ.get("ESTIM_QUALITY_READING") == "1"
            task = "drawing" if schema == evidence.schema("drawing", quality=quality) else "extract_fast"
            assert schema == evidence.schema(task, quality=quality)
            answer = fast_extract.compact(task, answer, quality=quality)
        candidate = {"content": {"parts": [{"text": json.dumps(answer)}]}, "finishReason": pilot["finish"](step)}
        return io.BytesIO(json.dumps({"candidates": [candidate], "usageMetadata": {
            "promptTokenCount": 11, "candidatesTokenCount": 2}}).encode())

    monkeypatch.setattr(urllib.request, "urlopen", model)
    return pilot


def parts(fast, step):
    return fast["requests"][step]["contents"][0]["parts"]


def test_checked_frame_scoped_images_full_sources_and_free_replay(fast, monkeypatch, capsys):
    def answer(step, body):
        result = reply(step, body)
        if step == "frame":
            cells = [{"k": "value", "number": 1}, {"k": "unit", "text": "st"}]
            row = {"id": "h1", "cells": cells, "lvl": "B", "refs": [ref(1), ref(2)], "posts": ["1.1"]}
            result["tables"] = [{"id": "shared", "title": "Hus", "rows": [row],
                                 "cols": [{"k": "value", "label": "Antal"}, {"k": "unit", "label": "Enhet"}]}]
        if step == "posts-1":
            result["posts"][0]["basis"] = "h1"
        return result

    fast["reply"] = answer
    folder = run.main(fast["args"])
    settings = load(folder / "run.json")["settings"]
    assert settings["integrated"]["fast"] is True
    assert settings["model"] == "gemini-3.8-flash" and settings["thinking"] == "low"
    saved = calls(folder)
    assert Counter(fast["sent"]) == Counter(dict.fromkeys(
        ["list-1", "decision-price-001", "decision-pair-001", "form-1", "frame", "posts-1", "posts-2", "review"], 1))
    for step in ("decision-pair-001", "decision-price-001", "form-1"):
        assert saved[step]["takes"] == ["list-1"]
    assert saved["frame"]["takes"] == ["list-1", "decision-pair-001", "decision-price-001"]
    assert saved["form-1"]["request"]["generationConfig"]["maxOutputTokens"] == 65000
    for step, count in (("list-1", 2), ("frame", 0), ("form-1", 1), ("posts-1", 2), ("posts-2", 1)):
        assert sum("inline_data" in p for p in parts(fast, step)) == count
    assert "=== D1 |" not in parts(fast, "posts-2")[1]["text"]
    ram = json.loads(parts(fast, "posts-2")[-2]["text"].split("\n", 1)[1])
    assert ram["tables"][0]["rows"][0]["refs"] == [ref(1), ref(2)]
    frame = parts(fast, "frame")
    assert len(frame) == 6 and "FÖRFRÅGNINGSUNDERLAG" not in str(frame)
    inputs = {k: json.loads(v) for part in frame[1:-1] for k, v in [part["text"].split("\n", 1)]}
    audit = load(folder / "report.json")["integrated"]
    assert set(inputs) == {"KRAV", "RÅD", "ANTAL", "SIDOR"} and inputs["RÅD"] == audit["advice"]
    assert [r["refs"] for r in inputs["KRAV"]] == [[ref(1)], [ref(2)]]
    assert [r["id"] for r in inputs["KRAV"]] == ["K1", "K2"]
    assert inputs["SIDOR"] == [{k: v for k, v in p.items() if k != "step"} for p in audit["pages"]]
    check_dispatches(folder)
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: pytest.fail("unexpected request"))
    monkeypatch.setenv("ESTIM_FAST_READING", "1")
    args = fast["args"][:-1]
    run.main([*args, "--plan"])
    assert "nothing is asked" in capsys.readouterr().out
    run.main(args)
    for path in Path(args[0]).glob("*.pdf"):
        path.unlink()
    assert_rebuilt(folder)


def test_planner_cannot_quote_a_valid_substring_that_was_not_forwarded(fast):
    def answer(step, body):
        result = reply(step, body)
        if step == "frame":
            quote = {**ref(1), "q": "Installera"} if fast["sent"].count(step) == 1 else ref(1)
            result["fill"] = [{"k": "uttag", "label": "Hus", "value": "1", "src": quote}]
        return result

    fast["reply"] = answer
    folder = run.main(fast["args"])
    assert fast["sent"].count("frame") == 2
    [bad] = (folder / "calls").glob("*-frame.incomplete.json")
    assert load(bad)["dropped"][0]["ref"]["q"] == "Installera"
    assert_rebuilt(folder)


@pytest.mark.parametrize("limit", [15.49, 15.51])
def test_fast_budget_requires_exact_shared_limit_before_dispatch(fast, limit):
    fast["balance"]["limit_usd"] = limit
    with pytest.raises(SystemExit, match="could not verify"):
        run.main(fast["args"])
    assert not fast["sent"]


@pytest.mark.parametrize("option", [["--model", "gemini-4-hydrogen"], []])
def test_incompatible_flags_stop_before_intake(fast, option):
    args = fast["args"].copy()
    if not option:
        args.remove("--integrated")
    with pytest.raises(SystemExit) as exc:
        run.main([*args, *option])
    assert exc.value.code == 2
    assert not fast["folder"].exists()


@pytest.mark.parametrize("error", [ConnectionResetError(), http_error(502, "lost upstream response")])
def test_ambiguous_dispatch_is_not_repeated(fast, error):
    def lost(step, body):
        raise error

    fast["reply"] = lost
    with pytest.raises(SystemExit, match="stopped"):
        run.main(fast["args"])
    assert fast["sent"] == ["list-1"]


def test_local_holds_adjust_to_prior_spend_and_real_receipts(monkeypatch):
    # Initially two $1.05 windows fit. After the first spends $0.20, a third must wait for the other.
    holds = read.FastHolds({"spent_usd": 13.2, "held_usd": 0.1, "limit_usd": 15.5})
    holds.prices = [{"model": read.FAST_MODEL, "starts_on": "2000-01-01", "input": 1, "cached_input": 0, "output": 1}]
    stopped, waiting, release, sent = (threading.Event() for _ in range(4))
    both = threading.Barrier(2)
    original_wait = holds.changed.wait

    def blocked(timeout=None):
        waiting.set()
        return original_wait(timeout)

    monkeypatch.setattr(holds.changed, "wait", blocked)

    def send(i):
        if i < 2:
            both.wait(5)
        if i == 1:
            assert release.wait(5)
        if i == 2:
            sent.set()
        return {"usageMetadata": {"promptTokenCount": 200_000}}

    def dispatch(i):
        body = {"generationConfig": {"maxOutputTokens": 1}}
        return holds.dispatch(read.FAST_MODEL, body, stopped, lambda: send(i))

    with ThreadPoolExecutor(3) as pool:
        first, other = pool.submit(dispatch, 0), pool.submit(dispatch, 1)
        first.result(timeout=5)
        last = pool.submit(dispatch, 2)
        assert waiting.wait(5) and not sent.is_set()
        release.set()
        other.result(timeout=5)
        last.result(timeout=5)
    assert sent.is_set() and not holds.active
    assert holds.room == 16_000_000_000


def test_parallel_transfers_are_bounded_and_each_piece_is_sent_once(fast, tmp_path, monkeypatch):
    files, payloads = {}, [b"abcd" + bytes([i]) for i in range(8)]
    for raw in payloads:
        sha = hashlib.sha256(raw).hexdigest()
        files[sha] = tmp_path / sha
        files[sha].write_bytes(raw)
    gateway = read.Vertex("hus/r1", files, pilot=True, fast=True)
    monkeypatch.setattr(read, "PIECE", 4)
    transfer_lock = threading.Lock()
    full = threading.Barrier(read.FAST_TRANSFERS)
    gets, puts, joins = Counter(), Counter(), Counter()
    active = peak = 0

    class Response(io.BytesIO):
        status = 200

    def transfer(req, timeout):
        nonlocal active, peak
        sha = req.full_url.split("/")[-1]
        with transfer_lock:
            active += 1
            peak = max(active, peak)
        try:
            if req.method == "GET":
                with transfer_lock:
                    gets[sha] += 1
                    first = sum(gets.values()) <= read.FAST_TRANSFERS
                if first:
                    full.wait(5)
                raise http_error(404, "absent")
            if req.method == "PUT":
                assert hashlib.sha256(req.data).hexdigest() == sha
                with transfer_lock:
                    puts[sha] += 1
            else:
                assert req.method == "POST" and len(json.loads(req.data)["pieces"]) == 2
                with transfer_lock:
                    joins[sha] += 1
            return Response()
        finally:
            with transfer_lock:
                active -= 1

    monkeypatch.setattr(urllib.request, "urlopen", transfer)
    with ThreadPoolExecutor(16) as pool:
        list(pool.map(lambda key: gateway.hand_over("token", [key]), [*files, *files]))
    assert peak == read.FAST_TRANSFERS
    assert gets == joins == Counter(files.keys())
    assert len(puts) == len(files) + 1 and set(puts.values()) == {1}
    uploaded, missing = next(iter(files)), "a" * 64
    files[missing] = files[uploaded]
    with pytest.raises(read.Stop) as exc:
        gateway.hand_over("token", [uploaded, missing])
    assert exc.value.reason == "handover"
    gateway.stopped.set()
    with pytest.raises(read.SiblingStopped):
        gateway.hand_over("token", [missing])
    assert gets[missing] == 1
