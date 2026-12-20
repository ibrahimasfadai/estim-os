"""Private submissions through the real fast quality reader. Only the provider's answers are scripted."""
import base64
import json
import time

import psycopg
import pytest
from client import Client
from test_fast_corrections import original
from test_integrated import pdf, ref
from test_jobs import expire, managed, status, submit
from test_membership import assign, firm, member
from test_private_upload import grant, intent, send, start
from test_workers import a4_pdf

from ai_gateway import fake, serve
from pipeline import fast_extract, run
from tools.managed_reader import SyntheticGateway, read

pytest_plugins = ("test_private_upload",)


def documents():
    return [pdf([f"Installera {i} uttag", "Angebud", "Pris kr"]) for i in (1, 2)]


def model_step(body):
    fields = body["generationConfig"]["responseSchema"]["properties"]
    if "sidor" in fields:
        return "list-1"
    if "form" in fields:
        return "form-1"
    if "outline" in fields:
        return "frame"
    if "posts" in fields:
        ram = json.loads(body["contents"][0]["parts"][-2]["text"].partition("\n")[2])
        return "posts-" + ram["krav"][0]["id"][-1]
    assert "checklist" in fields, fields.keys()
    return "review"


def answer(body):
    step = model_step(body)
    result = original(step, body)
    if step == "list-1":
        text = body["contents"][0]["parts"][1]["text"]
        if "--- D1 sida 2" in text:
            doc = next(d for d in result["docs"] if d["id"] == "D1")
            doc["pages"].append(dict(p=2, summary="Villkor"))
            result["sidor"].append(dict(d="D1", p=2, summary="Villkor", bild=False, form=False))
        if "--- D1 sida 1" in text:
            result["tallies"].append(dict(what="Uttag hus 1", n=1, how="Angivet", src=ref(1), refs=[], posts=[],
                                          guide=None))
        result = fast_extract.compact("extract_fast", result, quality=True)
    return 200, {"candidates": [{"content": {"parts": [{"text": json.dumps(result)}]}, "finishReason": "STOP"}],
                 "usageMetadata": {"promptTokenCount": 11, "candidatesTokenCount": 2, "totalTokenCount": 13}}


@pytest.fixture
def submitted(owner, site, google, bucket, request):
    company = firm(owner)
    pid, user = member(owner, google, site[0], company, "reader")
    grant(owner, company, pid)
    docs = documents()
    if getattr(request, "param", None) == "cut":
        docs[0] = a4_pdf([["Installera 1 uttag", "Angebud", "Pris kr"], ["Villkor för arbetet i hus ett"]])
    upload = start(user, company, intent(*docs))
    for i, data in enumerate(docs):
        assert send(user, upload, data, i) == 204
    return company, pid, user, submit(user, upload), docs


def snapshot(user, url, pages=2):
    s = status(user, url + "?preview=latest")
    preview = s["preview"]
    assert s["processed"] == preview["processed"] == s["total"] == preview["total"] == pages
    assert s["requirements"] == len(preview["rows"]) == 2
    assert s["tallies"] == len(preview["tallies"]) == 1
    assert s["verified_files"] == s["total_files"] == len(s["files"]) == 2
    assert s["verified_bytes"] == s["total_bytes"] == sum(f["bytes"] for f in s["files"])
    assert "hours" not in s and "bundle" not in s and "report" not in s
    assert "preview" not in status(user, url)
    assert status(user, url + "?preview=" + preview["version"])["preview"] == preview["version"]
    page = url + "/preview/page?attempt=" + preview["attempt"] + "&d=D1&p=1"
    code, headers, image = user("GET", page)
    assert code == 200 and image[8:12] == b"WEBP"
    assert headers["Cache-Control"] == "no-store"
    assert user("GET", page[:-1] + "2")[0] == 403
    return s, page


def test_private_reader(submitted, deliver, monkeypatch):
    monkeypatch.setattr("pipeline.read.setting", lambda key: pytest.fail(f"unexpected gateway setting {key}"))
    _, _, user, url, docs = submitted
    times = []

    def observe(body):
        if model_step(body) == "frame":
            early, _ = snapshot(user, url)
            times.append(time.monotonic() - started)
            assert early["state"] == "reading" and not early["draft"]
        return answer(body)

    cloud = fake.Cloud(observe)
    started = time.monotonic()
    assert deliver()
    assert deliver(read, SyntheticGateway(cloud))
    elapsed = time.monotonic() - started
    assert 0 < times[0] < elapsed
    print(f"SYNTHETIC after submission, first checked source {times[0]:.3f}s, completed {elapsed:.3f}s")
    final, _ = snapshot(user, url)
    assert final["state"] == "completed" and len(final["draft"]) == 2
    parts = cloud.asked[0]["contents"][0]["parts"]
    assert [base64.b64decode(p["inlineData"]["data"]) for p in parts if "inlineData" in p] == docs


def test_changed_reader_receipt_prevents_publication(submitted, deliver, owner, monkeypatch):
    _, _, user, url, _ = submitted
    rebuild = run.rebuild

    def corrupt(folder):
        path = folder / "attempts.jsonl"
        events = [json.loads(line) for line in path.read_bytes().splitlines()]
        next(e for e in events if e["event"] == "end")["answer_sha256"] = "0" * 64
        path.write_text("".join(json.dumps(e) + "\n" for e in events))
        return rebuild(folder)

    monkeypatch.setattr(run, "rebuild", corrupt)
    assert deliver() and deliver(read, SyntheticGateway(fake.Cloud(answer)))
    stopped, _ = snapshot(user, url)
    assert stopped["state"] == "stopped" and stopped["failure"]["reason"] == "record"
    assert not stopped["draft"] and not owner.execute("SELECT FROM reading_results").fetchall()


@pytest.mark.parametrize("submitted", ["cut"], indirect=True)
def test_restart_reuses_both_segments_and_semantic_retry(submitted, deliver, owner):
    _, _, user, url, _ = submitted
    frames = 0

    def segmented(body):
        nonlocal frames
        code, result = answer(body)
        if model_step(body) == "frame":
            frames += 1
            candidate = result["candidates"][0]
            text = candidate["content"]["parts"][0]
            if frames == 1:  # Valid provider JSON, rejected by the reader.
                text["text"] = "{}"
            elif "continuationToken" not in body:
                candidate.update(finishReason="CONTINUATION", continuationToken="next")
                text["text"] = text["text"][:40]
            else:
                text["text"] = text["text"][40:]
        return code, result

    cloud = fake.Cloud(segmented)
    gateway = SyntheticGateway(cloud)

    def interrupted(tender, run, calls):
        read(tender, run, calls)
        expire(owner)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            calls.checkpoint()

    assert deliver() and deliver(interrupted, gateway)
    before, old = snapshot(user, url, 3)
    assert owner.execute("SELECT FROM reading_cuts").fetchall()
    assert before["state"] == "queued" and not before["draft"]
    assert frames == 3 and len(cloud.asked) == 11
    assert deliver(read, gateway) and not deliver(read, gateway)
    after, page = snapshot(user, url, 3)
    assert after["state"] == "completed" and old != page and user("GET", old)[0] == 403
    assert len(cloud.asked) == after["steps"] == 11
    rows = owner.execute("SELECT step,receipt,usd FROM provider_steps").fetchall()
    assert len({receipt for _, receipt, usd in rows if usd > 0}) == 11
    assert {step for step, _, _ in rows if step.startswith("frame")} == {"frame:0:1", "frame:1:1", "frame:1:2"}
    [(ledger,)] = owner.execute("SELECT ledger FROM reading_results").fetchall()
    ends = [e for e in ledger if e["event"] == "end"]
    assert len(ends) == 11 and all(e["answer_sha256"] and e["status"] == 200 for e in ends)
    assert {f"{e['step']}:{e['retry']}:{e['segment']}" for e in ends} == {step for step, _, _ in rows}


@pytest.mark.parametrize("stop", ["cancel", "section", "uncertain", "revoke"])
def test_stop_preserves_only_checked_evidence_for_current_members(
        submitted, deliver, owner, google, site, stop):
    company, pid, user, url, _ = submitted
    slug = url.split("/")[3]
    _, other = member(owner, google, site[0], firm(owner), "stranger")
    colleague, viewer = member(owner, google, site[0], company, "colleague")

    def stopping(body):
        step = model_step(body)
        if step == "frame":
            if stop == "cancel":
                assert user("POST", url + "/cancel")[0] == 202
            if stop == "uncertain":
                raise ConnectionResetError
            if stop == "revoke":
                owner.execute("DELETE FROM assignments WHERE person=%s", (pid,))
        code, result = answer(body)
        if step == "posts-2" and stop == "section":
            result["candidates"][0]["content"]["parts"][0]["text"] = "{}"
        return code, result

    gateway = SyntheticGateway(fake.Cloud(stopping))
    assert deliver()
    assign(owner, company, slug, colleague, "viewer")
    assert deliver(read, gateway) and not deliver(read, gateway)
    s, page = snapshot(viewer, url)
    assert not s["own"] and s["state"] == "stopped" and not s["draft"]
    assert not owner.execute("SELECT FROM reading_results").fetchall()
    [project] = status(viewer, "/api/projects")
    assert project["run_id"] == s["run_id"] and project["reading"]["reason"] == s["reason"]
    assert viewer("POST", url + "/cancel")[0] == 403
    assert viewer("GET", "/api/projects/" + slug)[0] == 404
    assert other("GET", page)[0] == other("GET", url + "?preview=latest")[0] == 403
    assert not status(other, "/api/projects")
    assert Client(site[0], viewer.cookie)("GET", page)[0] == 403
    assert viewer("GET", page, headers={"X-Estim-Session": "old"})[0] == 401
    if stop == "revoke":
        assert user("GET", page)[0] == user("GET", url + "?preview=latest")[0] == 401
    elif stop == "section":
        assert s["failure"]["section"] == "Hus 2" and "why" not in s["failure"]
    elif stop == "uncertain":
        assert s["reason"] == "reconciliation"
    else:
        assert s["reason"] == "cancelled"
    owner.execute("DELETE FROM memberships WHERE person=%s", (colleague,))
    assert viewer("GET", page)[0] == viewer("GET", url + "?preview=latest")[0] == 401


@pytest.mark.parametrize("wrong", [False, True])
def test_direct_transport_refuses_live_gateway_and_respects_admission(submitted, deliver, owner, wrong):
    _, _, user, url, _ = submitted
    cloud = fake.Cloud(answer)
    gateway = managed() if wrong else SyntheticGateway(cloud)
    if not wrong:
        gateway.day = 0
    assert deliver() and deliver(read, gateway)
    assert status(user, url)["state"] == "stopped"
    assert not cloud.asked and not owner.execute("SELECT FROM provider_steps").fetchall()


@pytest.mark.parametrize("limit", [100, 2000])
def test_large_attachment_or_request_stops_before_dispatch(submitted, deliver, owner, monkeypatch, limit):
    _, _, user, url, _ = submitted
    monkeypatch.setattr(serve, "ASKED", limit)
    cloud = fake.Cloud(answer)
    assert deliver() and deliver(read, SyntheticGateway(cloud))
    stopped = status(user, url + "?preview=latest")
    assert stopped["state"] == "stopped" and stopped["failure"]["reason"] == "too-large"
    assert not cloud.asked and not owner.execute("SELECT FROM provider_steps").fetchall()


def test_reading_browser(owner, site, google, bucket, deliver, tmp_path):
    import os
    import select
    import subprocess
    from pathlib import Path

    if not os.getenv("ESTIM_TEST_BROWSER"):
        pytest.skip("set ESTIM_TEST_BROWSER=1 to run Chromium on the local fixtures")
    accounts = []
    for name in ("norr", "soder"):
        company = firm(owner)
        pid, user = member(owner, google, site[0], company, name)
        grant(owner, company, pid)
        email = name + "@example.test"
        accounts.append({"email": email, "password": google.account(email)["password"]})
    app = Path(__file__).resolve().parents[1] / "app"
    subprocess.run(["node_modules/.bin/vite", "build", "--outDir", tmp_path / "app"],
                   env={**os.environ, "VITE_ESTIM_API": "/"}, cwd=app, check=True, stdout=subprocess.DEVNULL)
    config = {"baseURL": user.origin, "accounts": accounts, "proof": os.getenv("ESTIM_READING_PROOF"),
              "documents": [base64.b64encode(doc).decode() for doc in documents()]}

    def signal(name):
        assert process.stdout and select.select([process.stdout], [], [], 35)[0], name
        assert process.stdout.readline().strip() == name

    def inspect(body):
        if model_step(body) == "frame":
            signal("inspected")
        return answer(body)

    with subprocess.Popen(["node", "e2e-live/managed-reading.mjs"], cwd=app, text=True,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
        try:
            assert process.stdin
            process.stdin.write(json.dumps(config))
            process.stdin.close()
            for state in ("stopped", "completed") * 2:
                signal("submitted")
                assert deliver()
                assert deliver(read, SyntheticGateway(fake.Cloud(inspect)))
                assert owner.execute("SELECT state FROM jobs ORDER BY submitted DESC LIMIT 1").fetchone() == (state,)
            assert process.wait(timeout=30) == 0
        finally:
            if process.poll() is None:
                process.kill()
    assert owner.execute("SELECT count(*) FROM reading_results").fetchone() == (2,)
