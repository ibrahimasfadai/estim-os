"""Private submissions through the real fast quality reader. Only the provider's answers are scripted."""
import base64
import hashlib
import json
import time

import psycopg
import pytest
from client import Client
from test_fast_corrections import original
from test_integrated import pdf, ref
from test_jobs import claim, expire, managed, status, submit
from test_membership import assign, firm, member, sign_in
from test_private_upload import CHUNK, grant, intent, send, start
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


def answer(body, single=False):
    step = model_step(body)
    result = original(step, body)
    if single and step == "frame":
        for key in ("sections", "outline"):
            result[key].pop()
        result["pages"]["sections"].pop()
    if single and step == "review":
        for key in ("posts", "refs"):
            result["checklist"][0][key].pop()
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


def sized_pdf(data, size):
    # Pad the gap before the cross-reference table with inert PDF comments.
    head, tail = data.split(b"xref\n", 1)
    table, previous = tail.split(b"startxref\n")
    padding = size - len(data) - len(str(size)) + len(previous.splitlines()[0])
    head += (b"%" + b"x" * 98 + b"\n") * (padding // 100) + b" " * (padding % 100)
    result = head + b"xref\n" + table + b"startxref\n" + str(len(head)).encode() + b"\n%%EOF\n"
    assert len(result) == size
    return result


@pytest.fixture
def submitted(owner, site, google, bucket, request):
    company = firm(owner)
    pid, user = member(owner, google, site[0], company, "reader")
    grant(owner, company, pid)
    docs = documents()
    variant = getattr(request, "param", None)
    if isinstance(variant, tuple):
        docs = [sized_pdf(docs[i], size) for i, size in enumerate(variant)]
    if variant == "cut":
        docs[0] = a4_pdf([["Installera 1 uttag", "Angebud", "Pris kr"], ["Villkor för arbetet i hus ett"]])
    if variant == "broken":
        docs.append(b"corrupt")
    upload = start(user, company, intent(*docs))
    for i, data in enumerate(docs):
        for part, offset in enumerate(range(0, len(data), CHUNK)):
            assert send(user, upload, data[offset:offset + CHUNK], i, part) == 204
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
        if model_step(body) == "list-1":
            parts = body["contents"][0]["parts"]
            assert [p["inlineData"]["data"] for p in parts if "inlineData" in p] == docs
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
    assert [p["attachment"] for p in parts if "attachment" in p] == [0, 1] and not cloud.objects


@pytest.mark.parametrize("submitted", ["broken"], indirect=True)
def test_direct_managed_adapter_also_refuses_a_partial_submission(submitted, deliver, owner):
    _, _, user, url, _ = submitted
    cloud = fake.Cloud(answer)
    assert deliver() and deliver(read, SyntheticGateway(cloud))
    job = status(user, url + "?preview=latest")
    assert job["state"] == "stopped" and job["failure"] == {"reason": "unsupported", "step": "intake"}
    assert job["verified_files"] == 3 and job["files"][2]["reason"] == "broken"
    assert not cloud.asked and not job["draft"] and not owner.execute("SELECT FROM reading_results").fetchall()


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


def test_last_verification_allows_three_readings_and_preserves_checked_work(submitted, cluster, deliver, owner):
    _, _, user, url, _ = submitted
    for _ in range(2):
        ticket = claim(cluster)
        assert ticket and ticket[4] == "pending_verification"
        expire(owner)
    assert deliver()
    cloud = fake.Cloud(answer)
    gateway = SyntheticGateway(cloud)

    def interrupt(tender, folder, calls):
        read(tender, folder, calls)
        expire(owner)  # lose the ticket after the checked answers but before publication

    assert deliver(interrupt, gateway)
    receipts = owner.execute("SELECT request_key, receipt FROM provider_steps ORDER BY request_key").fetchall()
    assert receipts and deliver(interrupt, gateway) and deliver(interrupt, gateway)
    before, page = snapshot(user, url)
    assert not deliver(read, gateway)
    after, retained = snapshot(user, url)
    assert after["reason"] == "attempts_exhausted" and after["state"] == "stopped"
    assert retained == page and after["preview"] == before["preview"]
    assert len(cloud.asked) == len(receipts) == after["steps"]
    assert owner.execute("SELECT request_key, receipt FROM provider_steps ORDER BY request_key").fetchall() == receipts
    assert not owner.execute("SELECT FROM reading_results").fetchall()


def test_unavailable_sealed_file_preserves_checked_evidence_without_redispatch(submitted, deliver, owner, bucket):
    _, _, user, url, _ = submitted
    cloud = fake.Cloud(answer)
    gateway = SyntheticGateway(cloud)

    def interrupt(tender, folder, calls):
        read(tender, folder, calls)
        expire(owner)

    assert deliver() and deliver(interrupt, gateway)
    before, page = snapshot(user, url)
    version = owner.execute("SELECT version::text FROM manifests WHERE path = 'folder/1.pdf'").fetchone()
    assert version
    del bucket.objects[next(k for k in bucket.objects if version[0] in k[1])]
    assert deliver(read, gateway) and not deliver(read, gateway)
    after, current = snapshot(user, url)
    assert after["state"] == "stopped" and after["reason"] == "reader_failed"
    assert after["failure"] == {"reason": "input-unavailable", "file": "folder/1.pdf"}
    assert after["files"] == before["files"] and after["preview"]["rows"] == before["preview"]["rows"]
    assert after["steps"] == before["steps"] == len(cloud.asked)
    assert current != page and user("GET", page)[0] == 403
    assert not after["draft"] and user("GET", url + "/review")[0] == 404
    assert user("POST", url + "/review/export", {"revision": "partial"})[0] == 404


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


def test_large_json_stops_before_dispatch(submitted, deliver, owner, monkeypatch):
    _, _, user, url, _ = submitted
    monkeypatch.setattr(serve, "ASKED", 2000)
    cloud = fake.Cloud(answer)
    assert deliver() and deliver(read, SyntheticGateway(cloud))
    stopped = status(user, url + "?preview=latest")
    assert stopped["state"] == "stopped" and stopped["failure"]["reason"] == "too-large"
    assert not cloud.asked and not owner.execute("SELECT FROM provider_steps").fetchall()


@pytest.mark.parametrize("submitted", [(4200000,), (1572864, 1572864)], indirect=True)
def test_binary_attachments_stay_on_the_verified_job(submitted, deliver, owner, site, google):
    _, _, user, url, docs = submitted
    _, stranger = member(owner, google, site[0], firm(owner), "unassigned")
    assert serve.ASKED == 4 * 1024**2
    received = []

    def provider(body):
        if model_step(body) == "list-1":
            parts = body["contents"][0]["parts"]
            received.extend(p["inlineData"]["data"] for p in parts if "inlineData" in p)
            assert fake.prompt_tokens(body) > 0
        return answer(body, single=len(docs) == 1)

    cloud = fake.Cloud(provider)
    gateway = SyntheticGateway(cloud)

    def interrupted(tender, folder, calls):
        read(tender, folder, calls)
        # Even identical bytes at a different location do not identify a verified input.
        sha = hashlib.sha256(docs[0]).hexdigest()
        body = {"contents": [{"parts": [{"inline_data": {"sha256": sha, "mime_type": "application/pdf"}}]}]}
        for path in (tender / "extra.pdf", folder / "cuts/extra.pdf"):
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(docs[0])
            with pytest.raises(ValueError, match="unscoped"):
                calls.prepare("extra", "generate", "gemini-3.8-flash", body, {sha: path})
        expire(owner)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            calls.prepare("expired", "generate", "gemini-3.8-flash", body, {sha: tender / "folder/0.pdf"})

    assert deliver() and deliver(interrupted, gateway)
    assert received == docs and not cloud.objects
    before = len(cloud.asked)
    largest = max(len(json.dumps(request).encode()) for request in cloud.asked)
    assert largest < serve.ASKED
    assert deliver(read, gateway)
    final = status(user, url + "?preview=latest")
    assert final["state"] == "completed" and len(final["draft"]) == len(docs)
    assert final["verified_bytes"] == sum(map(len, docs))
    assert final["steps"] == len(cloud.asked) == before
    page = url + "/preview/page?attempt=" + final["preview"]["attempt"] + "&d=D1&p=1"
    assert user("GET", page)[0] == 200 and stranger("GET", page)[0] == 403
    assert stranger("GET", url + "?preview=latest")[0] == 403
    print("BINARY", list(map(len, docs)), "largest JSON", largest, "dispatches before and after replay", before)


def test_another_firms_identical_file_is_not_an_attachment(submitted, deliver, site, google, owner):
    _, _, _, _, docs = submitted
    second = firm(owner)
    pid, user = member(owner, google, site[0], second, "another")
    grant(owner, second, pid)
    upload = start(user, second, intent(*docs))
    for i, doc in enumerate(docs):
        assert send(user, upload, doc, i) == 204
    url = submit(user, upload)
    cloud = fake.Cloud(answer)
    gateway = SyntheticGateway(cloud)

    def first(tender, folder, calls):
        read(tender, folder, calls)

        def other(root, run, next_calls):
            assert calls.attempt.firm != next_calls.attempt.firm
            read(root, run, next_calls)
            sha = hashlib.sha256(docs[0]).hexdigest()
            part = {"inline_data": {"sha256": sha, "mime_type": "application/pdf"}}
            body = {"contents": [{"parts": [part]}]}
            with pytest.raises(ValueError, match="unscoped"):
                next_calls.prepare("foreign", "generate", "gemini-3.8-flash", body, {sha: tender / "folder/0.pdf"})

        assert deliver(other, gateway)

    assert deliver() and deliver() and deliver(first, gateway)
    assert status(user, url)["state"] == "completed" and not cloud.objects
    assert len(cloud.asked) == 16


@pytest.mark.parametrize("submitted", ["cut"], indirect=True)
def test_cancel_mid_replay_preserves_all_checked_groups(submitted, owner, deliver, google, site):
    _, _, user, url, _ = submitted
    gateway = SyntheticGateway(fake.Cloud(answer))

    def interrupted(tender, folder, calls):
        read(tender, folder, calls)
        expire(owner)

    assert deliver() and deliver(interrupted, gateway)
    before, old = snapshot(user, url, 3)

    def replace(tender, folder, calls):
        checkpoint = calls.checkpoint

        def stop_after_one_group():
            checkpoint()
            current, _ = snapshot(user, url, 3)
            assert current["preview"]["attempt"] != before["preview"]["attempt"] and user("GET", old)[0] == 403
            if (folder / "preview.json").exists():
                assert json.loads((folder / "preview.json").read_bytes())["processed"] < 3
                assert user("POST", url + "/cancel")[0] == 202

        calls.checkpoint = stop_after_one_group
        read(tender, folder, calls)

    assert deliver(replace, gateway)
    email = "reader@example.test"
    _, fresh = sign_in(site[0], {"email": email, "password": google.account(email)["password"]})
    after, page = snapshot(fresh, url, 3)
    assert after["reason"] == "cancelled" and not after["draft"]
    for key in ("rows", "tallies", "docs"):
        assert after["preview"][key] == before["preview"][key]
    assert fresh("GET", page.replace("D1", "D2"))[0] == 200 and fresh("GET", old)[0] == 403


@pytest.mark.parametrize("case", ["503", "safety", "lost"])
def test_failed_dispatch_names_its_section_and_preserves_charge(submitted, deliver, owner, case):
    _, _, user, url, _ = submitted

    def stop(body):
        code, result = answer(body)
        if model_step(body) == "posts-2":
            if case == "503":
                return 503, {"error": {"status": "UNAVAILABLE"}}
            if case == "lost":
                raise ConnectionResetError
            result["candidates"][0]["finishReason"] = "SAFETY"
        return code, result

    gateway = SyntheticGateway(fake.Cloud(stop))
    assert deliver() and deliver(read, gateway) and not deliver(read, gateway)
    stopped, _ = snapshot(user, url)
    reason = {"503": "provider_refused", "safety": "provider_blocked", "lost": "reconciliation"}[case]
    assert stopped["reason"] == reason and stopped["state"] == "stopped"
    assert stopped["failure"] == {"section": "Hus 2", "step": "posts-2", "reason": reason}
    [(status_code, cost)] = owner.execute(
        "SELECT status,usd FROM provider_steps WHERE step LIKE 'posts-2:%'").fetchall()
    assert status_code == {"503": 503, "safety": 422, "lost": 502}[case]
    if case == "lost":
        assert cost is None
    else:
        assert cost == 0 if case == "503" else cost > 0
    assert not owner.execute("SELECT FROM reading_results").fetchall()


@pytest.mark.parametrize("when", ["review", "usage", "publish", "reconciled"])
def test_settlement_digest_checked_on_replay_and_commit(submitted, deliver, owner, when):
    _, _, user, url, _ = submitted
    recovered = []

    def respond(body):
        code, result = answer(body)
        if when == "reconciled" and model_step(body) == "review":
            recovered.append(json.dumps(result).encode())
            raise ConnectionResetError
        return code, result

    cloud = fake.Cloud(respond)
    gateway = SyntheticGateway(cloud)

    def corrupt():
        [(key, raw)] = owner.execute(
            "SELECT request_key,answer FROM provider_steps WHERE step = 'review:0:1'").fetchall()
        if when == "reconciled":
            assert raw is None and status(user, url)["reason"] == "reconciliation"
            [raw] = recovered
            owner.execute("SELECT reconcile_step(%s,'fixture',0.001,%s)", (key, raw))
        data = json.loads(raw)
        if when == "usage":
            data["usageMetadata"].update(promptTokenCount=99, totalTokenCount=101)
        else:
            text = data["candidates"][0]["content"]["parts"][0]
            checklist = json.loads(text["text"])
            checklist["checklist"][0]["label"] = "Felaktig"
            text["text"] = json.dumps(checklist)
        owner.execute("UPDATE provider_steps SET answer = %s WHERE request_key = %s", (json.dumps(data).encode(), key))

    def interrupt(tender, folder, calls):
        read(tender, folder, calls)
        if when == "publish":
            corrupt()
        else:
            expire(owner)

    assert deliver() and deliver(interrupt, gateway)
    count = len(cloud.asked)
    if when != "publish":
        corrupt()
        assert deliver(read, gateway)
    final, _ = snapshot(user, url)
    assert final["state"] == "stopped" and final["failure"]["reason"] == "record"
    assert not final["draft"] and len(cloud.asked) == count
    assert not owner.execute("SELECT FROM reading_results").fetchall()


@pytest.mark.parametrize("partial", [False, True])
def test_exhausted_budget_allows_only_settled_replay(submitted, deliver, owner, partial):
    _, _, user, url, _ = submitted
    cloud = fake.Cloud(answer)
    gateway = SyntheticGateway(cloud)

    def interrupt(tender, folder, calls):
        checkpoint = calls.checkpoint

        def early():
            checkpoint()
            if (folder / "preview.json").exists():
                expire(owner)
                raise psycopg.errors.InsufficientPrivilege

        if partial:
            calls.checkpoint = early
        read(tender, folder, calls)
        expire(owner)

    assert deliver() and deliver(interrupt, gateway)
    count = len(cloud.asked)
    gateway.experiment = lambda: serve.json_reply({"spent_usd": 10, "held_usd": 0, "limit_usd": 10})
    assert deliver(read, gateway)
    s, _ = snapshot(user, url)
    assert len(cloud.asked) == s["steps"] == count
    assert s["state"] == ("stopped" if partial else "completed")
    assert bool(s["draft"]) is not partial


@pytest.mark.parametrize("case", ["once", "always", "after_reserve"])
def test_busy_can_retry_once_only_before_dispatch(submitted, deliver, owner, case):
    _, _, user, url, _ = submitted
    cloud = fake.Cloud(answer)
    gateway = SyntheticGateway(cloud)
    ask = gateway.ask
    attempts = []

    def busy(*args, scope=None, **kwargs):
        assert scope is not None
        attempts.append(scope.key)
        if case == "after_reserve":
            scope.reserve()
        if len(attempts) == 1 or case == "always":
            return serve.text(429, serve.BUSY, **{"Retry-After": "0"})
        return ask(*args, scope=scope, **kwargs)

    gateway.ask = busy
    assert deliver() and deliver(read, gateway)
    result = status(user, url)
    if case == "after_reserve":
        assert len(attempts) == 1 and not cloud.asked and result["reason"] == "reconciliation"
    elif case == "always":
        assert len(attempts) == 2 and not cloud.asked and result["state"] == "stopped"
    else:
        assert attempts[0] == attempts[1] and result["state"] == "completed"
        assert len(attempts) == 1 + len(cloud.asked) == 1 + result["steps"]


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
