"""Private, synthetic submissions through the HTTP API, PostgreSQL, the worker and the gateway."""
import json
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import LiteralString, cast
from uuid import UUID, uuid5

import psycopg
import pytest
from client import Client, logged_in
from test_ai_gateway_reading import ASK, EMBED, GENERATE, gateway, lines
from test_login import RUN, started
from test_membership import assign, firm, member, replica, tender
from test_preview import ROW, source
from test_private_upload import PDF, base, grant, intent, seal, send, start

from ai_gateway import fake
from api import worker
from api.objects import Objects
from pipeline.preview import publish
from pipeline.run import reading
from tools import monitoring

pytest_plugins = ("test_private_upload",)


@pytest.fixture
def provider(bucket, monkeypatch):
    cloud = fake.Cloud()
    local = urllib.request.urlopen

    def intercept(req, *args, **kwargs):
        if getattr(req, "host", "") in {"metadata.google.internal", "firestore.googleapis.com",
                                        "aiplatform.eu.rep.googleapis.com", "api.github.com"}:
            return cloud.urlopen(req, **kwargs)
        return local(req, *args, **kwargs)

    monkeypatch.setattr(urllib.request, "urlopen", intercept)
    return cloud


@pytest.fixture
def submission(owner, site, google, bucket):
    company = firm(owner)
    pid, user = member(owner, google, site[0], company, "owner")
    grant(owner, company, pid)
    upload = start(user, company, intent(PDF, b"second"))
    assert send(user, upload) == 204 and send(user, upload, b"second", 1) == 204
    return company, pid, user, upload


def submit(user, upload):
    versions = [f["version"] for f in upload["files"]]
    status, _, reply = user("POST", base(upload) + "/upload/seal", {"versions": versions})
    assert status == 202
    job = json.loads(reply)
    assert job["tender"] == upload["tender"] and job["state"] == "pending_verification"
    return base(upload) + "/runs/" + job["run_id"]


def status(user, url):
    code, _, data = user("GET", url)
    assert code == 200
    return json.loads(data)


def expire(owner):
    owner.execute("UPDATE jobs SET lease_until = clock_timestamp() - interval '1 second'")


def claim(cluster, barrier=None):
    # Commit the ticket, then disconnect without reporting a result.
    with psycopg.connect(cluster, user="estim_worker", autocommit=True) as db:
        if barrier:
            barrier.wait(timeout=5)
        return db.execute("SELECT * FROM estim.claim_job(true)").fetchone()


def managed():
    return gateway(FILES_BUCKET="p-staging", MANAGED_LIMIT_USD="10")


def model(ask, body=None):
    return ask("extract", "generate", GENERATE.split("/")[-1], body or ASK[GENERATE])


def finish(run: Path, result: str = "ok"):
    (run / "bundle.json").write_text(json.dumps({"meta": {"id": run.parent.name}, "result": result}))
    (run / "report.json").write_text(json.dumps({"slug": run.parent.name, "run_id": run.name, "posts": 1}))
    (run / "events.jsonl").write_text('{"step":"run","event":"start"}\n{"step":"run","event":"end","outcome":"done"}\n')


def test_receipt_requires_verified_creator_and_exact_versions(submission, google, site, owner):
    company, _, user, upload = submission
    url = base(upload) + "/upload/seal"
    versions = [f["version"] for f in upload["files"]]
    for ids in (versions[::-1], versions[:1], versions + versions, [versions[0]] * 2, ["invalid"], []):
        assert user("POST", url, {"versions": ids})[0] == 409
    peer, other = member(owner, google, site[0], company, "peer")
    assign(owner, company, upload["tender"], peer)
    assert seal(other, upload) == 403
    google.set({"outage": True})
    assert seal(user, upload) == 503
    google.set({"outage": False})
    google.account("owner@example.test")["emailVerified"] = False
    assert seal(user, upload) == 403
    assert not owner.execute("SELECT FROM jobs").fetchall()


def test_interrupted_verifier_resumes_after_expiry_without_rechecking_finished_files(
        submission, deliver, bucket, owner):
    _, _, user, upload = submission
    url = submit(user, upload)
    reads = []

    def lost():
        reads.append(1)
        if len(reads) == 2:
            raise ConnectionResetError

    bucket.after = lost
    with pytest.raises(worker.reading.Refused, match="storage unavailable"):
        deliver()
    assert not deliver() and len(reads) == 2
    assert status(user, url)["verified_bytes"] == len(PDF)
    assert not owner.execute("SELECT FROM manifests").fetchall()
    assert submit(user, upload) == url
    expire(owner)
    assert deliver() and len(reads) == 3
    assert status(user, url)["state"] == "queued"
    assert not deliver()
    assert owner.execute("SELECT count(*) FROM manifests").fetchone() == (2,)


def test_failed_verification_names_only_the_affected_original_in_the_private_view(
        submission, deliver, bucket, owner, site, google):
    company, _, user, upload = submission
    url = submit(user, upload)
    peer, other = member(owner, google, site[0], company, "peer")
    assign(owner, company, upload["tender"], peer, "viewer")
    first, second = upload["files"]
    key = next(k for k in bucket.objects if second["version"] in k[1])
    bucket.objects[key] = (bucket.objects[key][0], b"broken")
    assert deliver() and not deliver()
    summary = status(user, url)
    assert summary["reason"] == "invalid_input" and "failure" not in summary
    assert summary["verified_files"] == 1 and summary["verified_bytes"] == first["size"]
    detail = status(user, url + "?preview=latest")
    assert detail["failure"] == {"reason": "input-unavailable", "file": second["path"]}
    assert detail["files"] is None and not detail["draft"]
    code, _, data = other("GET", url + "?preview=latest")
    assert code == 404 and second["path"].encode() not in data  # Assigned peers cannot see an unsealed job.
    assert not owner.execute("SELECT FROM manifests").fetchall()
    check_private_trace(owner, second)


def check_private_trace(owner, file):
    receiver = monitoring.MemoryReceiver()
    assert monitoring.rehearse(owner, receiver) == 1
    [payload] = receiver.payloads
    assert b"input-unavailable" in payload
    assert file["path"].encode() not in payload and file["version"].encode() not in payload


@pytest.mark.parametrize("phase", ["pending_verification", "reading"])
def test_last_claim_is_exclusive_and_exhaustion_advances_the_queue(submission, cluster, deliver, owner, phase):
    company, _, user, upload = submission
    url = submit(user, upload)
    if phase == "reading":
        assert deliver()
    for _ in range(2):
        ticket = claim(cluster)
        assert ticket and ticket[4] == phase
        expire(owner)
    assert status(user, url)["timeline"]["queue_seconds"] >= 1
    barrier = threading.Barrier(4)
    with ThreadPoolExecutor(4) as pool:
        [last] = [row for row in pool.map(lambda _: claim(cluster, barrier), range(4)) if row]
    assert last[4] == phase and not claim(cluster)
    if phase == "pending_verification":
        first = last[6][0]  # the first file has a single part
        with psycopg.connect(cluster, user="estim_worker", autocommit=True) as db:
            db.execute("SELECT estim.verify_file(%s,%s,%s,%s,%s)", (*last[:3], first["id"], first["digests"][0]))
    expire(owner)
    assert seal(user, upload) == (202 if phase == "pending_verification" else 200)
    waiting = start(user, company, intent(PDF))
    assert send(user, waiting) == 204
    newer = submit(user, waiting)
    next_job = claim(cluster)  # same claim stops the first job
    assert next_job and str(next_job[1]) == newer.split("/")[-1]
    stopped = status(user, url)
    assert (stopped["state"], stopped["reason"], stopped["running"]) == ("stopped", "attempts_exhausted", False)
    assert stopped["verified_files"] == (1 if phase == "pending_verification" else 2)
    assert seal(user, upload) == (403 if phase == "pending_verification" else 200)
    assert not claim(cluster)
    assert owner.execute("SELECT lease_until FROM jobs WHERE id = %s", (last[1],)).fetchone() == (None,)
    assert owner.execute("SELECT count(*) FROM job_attempts WHERE job = %s AND phase = %s",
                         (last[1], phase)).fetchone() == (3,)


@pytest.mark.parametrize("reason", ["expired", "cancelled", "revoked"])
def test_exhaustion_does_not_replace_an_input_or_access_stop(submission, cluster, owner, reason):
    _, person, user, upload = submission
    url = submit(user, upload)
    for _ in range(3):
        assert claim(cluster)
        expire(owner)
    if reason == "expired":
        owner.execute("UPDATE uploads SET expires = now()")
    elif reason == "cancelled":
        assert user("POST", url + "/cancel")[0] == 202
    else:
        owner.execute("DELETE FROM reading_grants WHERE person = %s", (person,))
    assert not claim(cluster)
    assert owner.execute("SELECT state, reason, lease_until FROM jobs").fetchone() == ("stopped", reason, None)


@pytest.mark.parametrize("refused", [False, True])
def test_final_claim_keeps_billing_priority_and_reconciliation_cannot_reset_it(
        submission, cluster, owner, deliver, refused):
    _, _, user, upload = submission
    url = submit(user, upload)
    assert deliver()
    for _ in range(2):
        assert claim(cluster)
        expire(owner)
    with psycopg.connect(cluster, user="estim_worker", autocommit=True) as db:
        last = db.execute("SELECT * FROM estim.claim_job(true)").fetchone()
        assert last
        key = uuid5(last[1], "extract")
        db.execute("SELECT * FROM estim.paid_step(%s,%s,%s,'extract',%s,%s,true)", (*last[:3], key, bytes(32)))
        expire(owner)
        if refused:
            db.execute("SELECT estim.receive_step(%s,%s,%s,%s,'fixture',503,0,NULL)", (*last[:3], key))
    assert not claim(cluster)
    assert status(user, url)["reason"] == ("provider_refused" if refused else "reconciliation")
    if not refused:
        owner.execute("SELECT reconcile_step(%s,'fixture',0,%s)", (key, b"saved"))
        assert not claim(cluster)
        assert status(user, url)["reason"] == "attempts_exhausted"
    assert owner.execute("SELECT receipt, answer FROM provider_steps").fetchall() == [
        ("fixture", None if refused else b"saved")]


@pytest.mark.parametrize("site", [2], indirect=True)
def test_two_workers_restart_replays_receipt_and_publishes_once(submission, owner, provider, deliver):
    _, _, user, upload = submission
    with ThreadPoolExecutor(2) as pool:
        first, second = pool.map(lambda _: submit(user, upload), range(2))
    assert first == second and deliver()
    assert status(user, first)["state"] == "queued"
    seen = []
    charged, release = threading.Event(), threading.Event()

    def read(tender, run, ask):
        assert run.name == first.split("/")[-1] and run.parent.name == upload["tender"]
        assert {file.read_bytes() for file in tender.rglob("*.pdf")} == {PDF, b"second"}
        assert tender.parent.stat().st_mode & 0o777 == 0o700
        answer = model(ask)
        assert answer == model(ask)
        seen.append((tender.parent, answer))
        if len(seen) == 1:
            charged.set()
            assert release.wait(10)
            finish(run, "stale")
        else:
            assert seen[0][0] != tender.parent and seen[0][0].exists()
            finish(run)

    with ThreadPoolExecutor(2) as pool:
        old = pool.submit(deliver, read, managed())
        try:
            if not charged.wait(5):
                old.result()
                pytest.fail("reader did not reach provider")
            assert status(user, first)["state"] == "reading"
            assert not pool.submit(deliver, read, managed()).result()
            expire(owner)
            assert pool.submit(deliver, read, managed()).result()
        finally:
            release.set()
        assert old.result()
    assert seen[0][1] == seen[1][1] and all(not path.exists() for path, _ in seen)
    assert len(provider.asked) == 1
    assert owner.execute("SELECT bundle->>'result' FROM reading_results").fetchall() == [("ok",)]
    key, bill, usd = owner.execute("SELECT request_key,receipt,usd FROM provider_steps").fetchone()
    assert key == uuid5(UUID(first.split("/")[-1]), "extract") and bill and usd > 0
    [charged_step] = lines(managed())
    assert charged_step["step"] == str(key) and charged_step["usd"] == float(usd)
    assert float(usd) == 0.0037411275  # Synthetic provider, fixed usage and price date.
    assert status(user, first)["state"] == "completed" and not deliver(read, managed())
    assert status(user, first)["steps"] == 1
    assert owner.execute("SELECT count(*) FROM job_attempts").fetchone() == (3,)
    assert user("POST", first + "/cancel")[0] == 409
    assert seal(user, upload) == 200 and user("DELETE", base(upload))[0] == 403


@pytest.mark.parametrize("loss", ["transport", "worker", "settlement"])
def test_loss_after_dispatch_blocks_all_redelivery_until_reconciled(submission, owner, provider, deliver, loss):
    _, _, user, upload = submission
    url = submit(user, upload)
    assert deliver()

    def lost(_):
        if loss == "worker":
            raise RuntimeError("worker died")
        if loss == "settlement":
            provider.commit = lambda writes: (503, {})
            return 500, {}
        raise ConnectionResetError

    provider.model = lost

    def read(tender, run, ask):
        assert model(ask) == b"recovered"
        finish(run)

    if loss == "worker":
        with pytest.raises(RuntimeError, match="worker died"):
            deliver(read, managed())
        expire(owner)
    else:
        assert deliver(read, managed())
    assert not deliver(read, managed()) and not deliver(read, managed())
    assert status(user, url)["reason"] == "reconciliation"
    assert len(provider.asked) == 1 and not owner.execute("SELECT FROM reading_results").fetchall()
    key, answer = owner.execute("SELECT request_key,answer FROM provider_steps").fetchone()
    assert answer is None
    owner.execute("SELECT reconcile_step(%s,'fake-receipt',0.001,%s)", (key, b"recovered"))
    assert deliver(read, managed()) and len(provider.asked) == 1
    assert status(user, url)["state"] == "completed"


@pytest.mark.parametrize("submitted", [False, True])
def test_managed_session_never_reads_a_local_preview(submission, owner, tmp_path, submitted):
    company, pid, user, upload = submission
    if submitted:
        url = submit(user, upload)
        slug, run_id = upload["tender"], url.rsplit("/", 1)[1]
    else:
        slug, run_id = tender(owner, tmp_path, company, finished=False), RUN
        assign(owner, company, slug, pid)
        url = f"/api/projects/{slug}/runs/{run_id}"
    run = tmp_path / "runs" / slug / run_id
    source(run)
    local = started(tmp_path)
    try:
        client, _ = logged_in(local)
        with reading(run):
            publish(run, [ROW], 1, 3)
            query = url + "?preview=latest"
            snapshot = status(client, query)["preview"]
            page = url + "/preview/page?attempt=" + snapshot["attempt"] + "&d=D1&p=2"
            assert client("GET", page)[::2] == (200, b"cited")
            progress = status(user, query)
            assert "preview" not in progress
            if submitted:
                assert progress["state"] == "pending_verification" and "events" not in progress
            assert user("GET", page)[0] == 403
    finally:
        local.shutdown()
        local.server_close()


def test_access_and_cancellation_are_bound_to_one_run(site, submission, owner, google, deliver, cluster):
    company, _, user, upload = submission
    url = submit(user, upload)
    peer, other = member(owner, google, site[0], company, "peer")
    _, stranger = member(owner, google, site[0], firm(owner), "stranger")
    assign(owner, company, upload["tender"], peer)
    assert other("GET", url)[0] == 404
    assert Client(site[0], user.cookie)("GET", url)[0] == 403
    assert user("GET", url, headers={"X-Estim-Session": "old"})[0] == 401
    assert deliver()
    assert status(other, url)["state"] == "queued"
    assert other("POST", url + "/cancel")[0] == 403
    assert stranger("GET", url)[0] == stranger("POST", url + "/cancel")[0] == 403
    assert user("POST", base(upload) + "/runs/wrong/cancel")[0] == 409
    assert user("POST", url + "/cancel")[0] == user("POST", url + "/cancel")[0] == 202
    assert status(user, url)["reason"] == "cancelled"
    assert user("POST", url + "/retry")[0] == user("DELETE", base(upload))[0] == 403
    assert not deliver(lambda *_: pytest.fail("cancelled"), managed())
    assert seal(user, upload) == 200 and status(user, url)["state"] == "stopped"
    for role, query in (("estim_worker", "SELECT * FROM estim.file_versions"),
                        ("estim_worker", "SELECT * FROM estim.reading_results"),
                        ("estim_app", "SELECT * FROM estim.provider_steps"),
                        ("estim_app", "SELECT * FROM estim.claim_job(true)"),
                        ("estim_app", "SELECT * FROM estim.seal_job(NULL,NULL,NULL)")):
        with psycopg.connect(cluster, user=role, autocommit=True) as db, pytest.raises(
                psycopg.errors.InsufficientPrivilege):
            db.execute(cast(LiteralString, query))
    for role in ("estim_app", "postgres"):
        with pytest.raises(ValueError, match="isolated"):
            worker.work(cluster + " user=" + role, Objects(google.google()).fetch, Path())


@pytest.mark.parametrize(("when", "remove"), [
    *[("dispatch", r) for r in ("membership", "assignment", "processing", "firm", "lease", "cancel")],
    ("claim", "membership"), ("claim", "firm"), ("claim", "lease"),
    ("publish", "membership"), ("publish", "cancel")])
def test_worker_checks_current_rights_at_every_boundary(
        submission, deliver, owner, provider, when, remove, monkeypatch):
    company, pid, user, upload = submission
    url = submit(user, upload)
    assert deliver()
    sent = False

    def change():
        nonlocal sent
        sent = True
        if remove == "membership":
            owner.execute("DELETE FROM memberships WHERE person = %s", (pid,))
        elif remove == "assignment":
            owner.execute("DELETE FROM assignments WHERE person = %s", (pid,))
        elif remove == "processing":
            owner.execute("DELETE FROM reading_grants WHERE person = %s", (pid,))
            owner.execute("INSERT INTO reading_grants VALUES (%s,%s)", (company, pid))
        elif remove == "firm":
            owner.execute("DELETE FROM worker_firms")
        elif remove == "cancel":
            assert user("POST", url + "/cancel")[0] == 202
        else:
            expire(owner)

    def read(tender, run, ask):
        model(ask)
        finish(run)
        if when == "publish":
            change()

    g = managed()
    if when == "claim":
        if remove == "lease":
            owner.execute("UPDATE jobs SET lease_until = now() + interval '1 minute'")
            sent = True
        else:
            change()
        assert not deliver(read, g)
    else:
        if when == "dispatch":
            commit = g.store.commit

            def revoke_after_hold(writes):
                result = commit(writes)
                if not sent:
                    change()
                return result

            monkeypatch.setattr(g.store, "commit", revoke_after_hold)
        assert deliver(read, g)
    assert sent and len(provider.asked) == (1 if when == "publish" else 0)
    assert not owner.execute("SELECT FROM reading_results").fetchall()
    if remove in ("processing", "cancel", "assignment", "membership"):
        assert owner.execute("SELECT state FROM jobs").fetchone() == ("stopped",)


@pytest.mark.parametrize("when", ["before_claim", "working", "after_seal"])
def test_changed_generation_or_version_cannot_be_substituted(submission, deliver, owner, bucket, when):
    _, _, user, upload = submission
    url = submit(user, upload)
    if when == "after_seal":
        assert deliver()

    def change():
        owner.execute("UPDATE file_versions SET generations = ARRAY[999]::bigint[]")

    if when == "working":
        bucket.after = change
    else:
        change()
    deliver(lambda *_: pytest.fail("changed inputs"), managed())
    assert not deliver(lambda *_: pytest.fail("changed inputs"), managed())
    assert status(user, url)["state"] == "stopped"
    assert not owner.execute("SELECT FROM reading_results").fetchall()


def test_expired_verifier_cannot_seal_or_read_another_part(submission, bucket, deliver, owner):
    _, _, user, upload = submission
    url = submit(user, upload)
    reads = []

    def steal():
        reads.append(1)
        if len(reads) == 1:
            expire(owner)
            assert deliver()

    bucket.after = steal
    assert deliver() and len(reads) == 3
    assert status(user, url)["state"] == "queued"
    assert owner.execute("SELECT count(*) FROM jobs").fetchone() == (1,)


@pytest.mark.parametrize("change", ["wrong_step_input", "hash", "missing_model", "incomplete", "link", "wrong_run"])
def test_no_fallback_to_pilot_local_files_or_changed_step(submission, deliver, owner, provider, change):
    _, _, user, upload = submission
    url = submit(user, upload)
    assert deliver()
    with pytest.raises(ValueError, match="managed"):
        deliver(lambda *_: None, gateway())

    def read(tender, run, ask):
        if change == "wrong_step_input":
            model(ask)
            model(ask, ASK[GENERATE] | {"continuationToken": "different"})
        elif change == "hash":
            ref = {"inline_data": {"mime_type": "application/pdf", "sha256": "0" * 64}}
            model(ask, ASK[GENERATE] | {"contents": [{"role": "user", "parts": [ref]}]})
        elif change == "missing_model":
            ask("embed", "embed", EMBED.split("/")[-1], ASK[EMBED])
        elif change == "link":
            (run / "bundle.json").symlink_to(tender / "folder/0.pdf")
        elif change == "wrong_run":
            finish(run)
            (run / "report.json").write_text('{"run_id":"other"}')

    g = managed()
    if change == "missing_model":
        provider.embed = lambda body: (404, {})
    assert deliver(read, g)
    assert len(provider.asked) == (1 if change in ("wrong_step_input", "missing_model") else 0)
    assert status(user, url)["state"] == "stopped"
    assert not owner.execute("SELECT FROM reading_results").fetchall()


def crash_after_receipt(cluster, root, stored):
    """Separate process, no inherited Python network guards. Lose the run folder after a committed charge."""
    import os
    import sys

    from replica import loopback

    sys.addaudithook(loopback)
    cloud = fake.Cloud()
    urllib.request.urlopen = cloud.urlopen

    def read_part(part, generation):
        saved, raw = stored[part.name]
        assert saved == generation
        return raw

    def crash(tender, run, ask):
        model(ask)
        assert len(cloud.asked) == 1
        os._exit(42)

    worker.work(cluster + " user=estim_worker", read_part, root, crash, managed())


def test_new_process_recovers_answer_after_worker_death(
        cluster, submission, owner, provider, bucket, deliver, tmp_path):
    import multiprocessing

    _, _, user, upload = submission
    url = submit(user, upload)
    assert deliver()
    isolated = tmp_path / "first"
    isolated.mkdir(mode=0o700)
    stored = {path: value for (_, path), value in bucket.objects.items()}
    child = multiprocessing.get_context("spawn").Process(target=crash_after_receipt, args=(cluster, isolated, stored))
    child.start()
    try:
        child.join(15)
        assert child.exitcode == 42
    finally:
        if child.is_alive():
            child.kill()
            child.join()
    (tmp_path / "runs").mkdir()
    with replica(cluster, tmp_path) as port:
        fresh = Client(port, user.cookie, headers=user.headers)
        assert status(fresh, url)["steps"] == 1
        assert status(fresh, base(upload) + "/upload")["run_id"] == url.split("/")[-1]
    assert not owner.execute("SELECT FROM reading_results").fetchall()
    expire(owner)

    def restart(tender, run, ask):
        assert not run.is_relative_to(isolated)
        assert json.loads(model(ask))["modelVersion"] == "fake"
        finish(run)

    assert deliver(restart, managed()) and not provider.asked
    assert status(user, url)["state"] == "completed"


@pytest.mark.parametrize("reason", ["cancelled", "revoked"])
@pytest.mark.parametrize("code", [200, 422])
def test_withdrawal_during_call_keeps_bill_private_and_cannot_restart(
        submission, provider, deliver, owner, reason, code):
    _, pid, user, upload = submission
    url = submit(user, upload)
    assert deliver()

    def withdraw_after_charge(body):
        http, reply = fake.answer(body)
        if code == 422:
            expire(owner)
            assert not deliver(read, managed()) and status(user, url)["reason"] == "reconciliation"
            reply["candidates"][0]["finishReason"] = "SAFETY"
        if reason == "cancelled":
            assert user("POST", url + "/cancel")[0] == 202
        else:
            owner.execute("DELETE FROM reading_grants WHERE person = %s", (pid,))
        return http, reply

    def read(tender, run, ask):
        model(ask)
        pytest.fail("the cancelled reader got the answer")

    provider.model = withdraw_after_charge
    assert deliver(read, managed())
    assert status(user, url)["reason"] == reason
    key, bill, actual, usd, answer = owner.execute(
        "SELECT request_key,receipt,status,usd,answer FROM provider_steps").fetchone()
    assert bill and actual == code and usd > 0 and answer is None
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        owner.execute("SELECT reconcile_step(%s,%s,%s,%s)", (key, bill, usd, b"reply"))
    assert not deliver(read, managed()) and len(provider.asked) == 1
    assert not owner.execute("SELECT FROM reading_results").fetchall()


def test_reading_checks_lease_and_grant_before_each_object(submission, bucket, deliver, owner):
    _, pid, user, upload = submission
    url = submit(user, upload)
    assert deliver()
    reads = []

    def withdraw():
        reads.append(1)
        owner.execute("DELETE FROM reading_grants WHERE person = %s", (pid,))

    bucket.after = withdraw
    assert deliver(lambda *_: pytest.fail("revoked"), managed()) and len(reads) == 1
    assert status(user, url)["reason"] == "revoked"


def test_api_cannot_seal_and_worker_cannot_skip_verification(cluster, submission, owner, site):
    company, _, user, upload = submission
    url = submit(user, upload)
    with site[1].request(user.cookie) as api:
        assert api.db.execute("SELECT record_upload(%s,'sealed',NULL,NULL,NULL)", (upload["tender"],)).fetchone() == (
            False,)
    with psycopg.connect(cluster, user="estim_worker", autocommit=True) as db:
        row = db.execute("SELECT * FROM estim.claim_job(false)").fetchone()
        assert row and row[0] == company
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            db.execute("SELECT estim.seal_job(%s,%s,%s)", row[:3])
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            db.execute("SELECT estim.renew_job(%s,%s,%s,'pending_verification')", (firm(owner), *row[1:3]))
    assert status(user, url)["state"] == "pending_verification"
    assert not owner.execute("SELECT FROM manifests").fetchall()


def test_waiting_renewal_cannot_block_grant_withdrawal(cluster, submission, owner):
    _, pid, user, upload = submission
    url = submit(user, upload)
    with psycopg.connect(cluster, user="estim_worker", autocommit=True) as db, ThreadPoolExecutor(1) as pool:
        row = db.execute("SELECT * FROM estim.claim_job(false)").fetchone()
        assert row
        worker_pid = db.info.backend_pid
        with owner.transaction():
            owner.execute("SELECT FROM reading_grants WHERE person = %s FOR UPDATE", (pid,))
            renewal = pool.submit(db.execute, "SELECT estim.renew_job(%s,%s,%s,'pending_verification')", row[:3])
            deadline = time.monotonic() + 5
            while not owner.execute("SELECT pg_backend_pid() = ANY(pg_blocking_pids(%s))", (worker_pid,)).fetchone()[0]:
                assert time.monotonic() < deadline
                time.sleep(0.005)
            # The worker must be waiting without holding the job or upload.
            owner.execute("SET LOCAL lock_timeout = '500ms'")
            owner.execute("DELETE FROM reading_grants WHERE person = %s", (pid,))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            renewal.result(timeout=5)
    assert status(user, url)["reason"] == "revoked"


@pytest.mark.parametrize(("code", "reason", "late"), [
    (503, "provider_refused", False), (502, "provider_refused", False),
    (422, "provider_blocked", True), (502, "invalid_provider_answer", False),
])
def test_settled_failures_keep_the_bill_without_an_answer(submission, provider, deliver, owner, code, reason, late):
    _, _, user, upload = submission
    url = submit(user, upload)
    assert deliver()

    def unusable(body):
        if late:
            expire(owner)
            assert not deliver(read, managed())
            assert status(user, url)["reason"] == "reconciliation"
        if reason == "provider_refused":
            return code, {}
        _, reply = fake.answer(body)
        if code == 422:
            reply["candidates"][0]["finishReason"] = "SAFETY"
        else:
            del reply["candidates"]
        return 200, reply

    def read(tender, run, ask):
        model(ask)
        pytest.fail("unusable answer reached the reader")

    provider.model = unusable
    assert deliver(read, managed())
    job = status(user, url)
    assert (job["state"], job["reason"], job["steps"]) == ("stopped", reason, 0)
    bills = {line["step"]: line for line in lines(managed())}
    rows = owner.execute("SELECT request_key,receipt,status,usd,answer FROM provider_steps").fetchall()
    assert not deliver(read, managed())
    assert len(provider.asked) == len(bills) == len(rows) == (2 if code == 503 and not late else 1)
    for key, bill, actual, usd, answer in rows:
        line = bills[str(key)]
        assert bill and actual == line["status"] == code and float(usd) == line["usd"]
        assert (usd == 0) == (reason == "provider_refused") and answer is None
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            owner.execute("SELECT reconcile_step(%s,%s,%s,%s)", (key, bill, usd, b"wrong"))
    assert not owner.execute("SELECT FROM reading_results").fetchall()


@pytest.mark.parametrize("second", ["price", "extract", "lost"])
def test_overlapping_calls_share_only_the_same_logical_answer(submission, provider, deliver, owner, second):
    _, _, user, upload = submission
    url = submit(user, upload)
    assert deliver()
    entered, release = threading.Event(), threading.Event()

    def respond(body):
        if body == ASK[GENERATE]:
            entered.set()
            assert release.wait(5)
            if second == "lost":
                raise ConnectionResetError
        return fake.answer(body)

    def read(tender, run, ask):
        with ThreadPoolExecutor(2) as pool:
            first = pool.submit(model, ask)
            try:
                assert entered.wait(5)
                if second == "extract":
                    started = threading.Event()

                    def duplicate():
                        started.set()
                        return model(ask)

                    other = pool.submit(duplicate)
                    assert started.wait(5)
                else:
                    # An independent step completes while the first provider call is outstanding.
                    body = ASK[GENERATE] | {"contents": [{"role": "user", "parts": [{"text": "price"}]}]}
                    other = pool.submit(ask, "price", "generate", GENERATE.split("/")[-1], body)
                    assert other.result(timeout=5)
                    assert status(user, url)["steps"] == 1
            finally:
                release.set()
            reply = first.result()
            if second == "extract":
                assert other.result() == reply
        finish(run)

    provider.model = respond
    assert deliver(read, managed())
    job = status(user, url)
    if second == "lost":
        assert (job["state"], job["reason"], job["steps"]) == ("stopped", "reconciliation", 1)
        assert not owner.execute("SELECT FROM reading_results").fetchall()
    else:
        assert job["state"] == "completed" and job["steps"] == (1 if second == "extract" else 2)
    assert not deliver(read, managed())
    assert len(provider.asked) == (1 if second == "extract" else 2)


def test_late_refusal_cannot_clear_a_different_unresolved_charge(submission, provider, deliver, owner):
    _, _, user, upload = submission
    url = submit(user, upload)
    assert deliver()
    entered, release = threading.Event(), threading.Event()

    def respond(body):
        if not entered.is_set():
            entered.set()
            assert release.wait(5)
            raise ConnectionResetError
        expire(owner)
        assert not deliver(read, managed())
        return 503, {"error": {"status": "UNAVAILABLE"}}

    def read(tender, run, ask):
        with ThreadPoolExecutor(1) as pool:
            first = pool.submit(model, ask)
            try:
                assert entered.wait(5)
                with pytest.raises(worker.reading.Refused):
                    ask("price", "generate", GENERATE.split("/")[-1], ASK[GENERATE])
                assert status(user, url)["reason"] == "reconciliation"
            finally:
                release.set()
            first.result()

    provider.model = respond
    assert deliver(read, managed()) and not deliver(read, managed())
    assert status(user, url)["reason"] == "reconciliation"
    key, bill, code, usd = owner.execute(
        "SELECT request_key,receipt,status,usd FROM provider_steps WHERE step = 'extract'").fetchone()
    assert bill and code == 502 and usd is None
    owner.execute("SELECT reconcile_step(%s,%s,0.001,%s)", (key, bill, b"recovered"))
    assert status(user, url)["reason"] == "provider_refused"
    assert not deliver(read, managed()) and len(provider.asked) == 2
