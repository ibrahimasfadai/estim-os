"""Private monitoring through the same tabs, grants, worker and gateway as a submission."""
import json
from decimal import Decimal
from uuid import UUID

import psycopg
import pytest
from test_jobs import claim, expire, finish, managed, model, status, submit
from test_managed_reader import answer, model_step, snapshot
from test_membership import assign, firm, member

from ai_gateway import fake
from tools import monitoring
from tools.managed_reader import SyntheticGateway, read

pytest_plugins = ("test_jobs", "test_managed_reader")


def spans(payload):
    envelope = json.loads(payload)
    rows = envelope["resourceSpans"][0]["scopeSpans"][0]["spans"]
    assert envelope == {"resourceSpans": [{"resource": {}, "scopeSpans": [{"scope": {}, "spans": rows}]}]}
    root = rows[0]
    assert root["name"] == "reading" and UUID(hex=root["traceId"]).version == 4
    ids = set()
    for row in rows:
        keys = {"traceId", "spanId", "name", "kind", "startTimeUnixNano", "endTimeUnixNano", "status", "attributes"}
        if row is not root:
            assert row["parentSpanId"] in ids
            keys.add("parentSpanId")
        assert row.keys() == keys and row["traceId"] == root["traceId"]
        assert len(row["spanId"]) == 16 and int(row["spanId"], 16) and row["spanId"] not in ids
        ids.add(row["spanId"])
        assert 0 < int(row["startTimeUnixNano"]) <= int(row["endTimeUnixNano"])
        assert row["status"] in [{"code": n} for n in range(3)]
    return rows


def trace(owner, job=None):
    receiver = monitoring.MemoryReceiver()
    assert monitoring.rehearse(owner, receiver, job=job) == 1
    payload, = receiver.payloads
    return spans(payload)


def metadata(span, key="outcome"):
    value, = [a["value"] for a in span["attributes"] if a["key"] == f"langfuse.observation.metadata.{key}"]
    return next(iter(value.values()))


def test_cold_wait_before_any_call_and_private_trace_per_submission(submission, cluster, owner):
    from test_private_upload import PDF, intent, send, start

    company, _, user, upload = submission
    url = submit(user, upload)
    job = UUID(url.split("/")[-1])
    owner.execute("UPDATE jobs SET submitted=clock_timestamp()-interval '10 minutes'")
    root, waiting = trace(owner)
    assert metadata(root) == "pending_verification" and root["status"] == {"code": 0}
    assert waiting["name"] == "queue" and metadata(waiting, "phase") == "verification"
    assert metadata(waiting) == "waiting" and waiting["parentSpanId"] == root["spanId"]
    assert int(waiting["endTimeUnixNano"]) - int(waiting["startTimeUnixNano"]) >= 600 * 10**9
    assert not monitoring.cost_breakdown(owner, job)["stages"]
    other = start(user, company, intent(PDF))
    assert send(user, other) == 204
    submit(user, other)
    assert user("POST", url + "/cancel")[0] == 202
    assert trace(owner, job)[0]["traceId"] == root["traceId"]
    receiver = monitoring.MemoryReceiver()
    assert monitoring.rehearse(owner, receiver) == len(receiver.payloads) == 2
    first, second = map(spans, receiver.payloads)
    assert first[0]["traceId"] == root["traceId"] != second[0]["traceId"]
    assert [s["name"] for s in first] == ["reading", "queue", "stop"]
    assert metadata(first[-1]) == "cancelled" and metadata(first[0]) == "stopped"
    assert [s["name"] for s in second] == ["reading", "queue"]
    for role in ("estim_app", "estim_worker"):
        with psycopg.connect(cluster, user=role, autocommit=True) as db, pytest.raises(
                psycopg.errors.InsufficientPrivilege):
            db.execute("SELECT trace_id FROM estim.jobs")


def test_wait_heartbeat_and_reclaim_are_not_progress(submission, cluster, owner, deliver):
    _, _, user, upload = submission
    url = submit(user, upload)
    owner.execute("UPDATE jobs SET submitted=clock_timestamp()-interval '10 minutes'")
    waiting = status(user, url)["timeline"]
    assert waiting["queue_seconds"] >= 600 and not waiting["attempts"] and not waiting["progress"]
    ticket = claim(cluster)
    assert ticket
    key = ticket[:3]
    with psycopg.connect(cluster, user="estim_worker", autocommit=True) as db:
        db.execute("SELECT estim.renew_job(%s,%s,%s,'pending_verification')", key)
    active = status(user, url)["timeline"]
    assert active["queue_seconds"] is None and not active["progress"] and not active["expired"]
    attempt, = active["attempts"]
    assert attempt["heartbeat"] and attempt["wait_seconds"] >= 600
    expire(owner)
    assert status(user, url)["timeline"]["expired"]
    assert deliver()
    queued = status(user, url)["timeline"]
    assert 0 <= queued["queue_seconds"] < 60 and queued["sealed"] and queued["progress"]
    assert [a["outcome"] for a in queued["attempts"]] == ["expired", "sealed"]
    assert claim(cluster)
    expire(owner)
    reclaimed = status(user, url)
    assert reclaimed["timeline"]["expired"] and reclaimed["timeline"]["progress"] == queued["progress"]
    assert reclaimed["state"] == "queued" and not reclaimed["running"]
    rows = trace(owner)
    assert [metadata(s) for s in rows if s["name"] == "verification"] == ["expired", "sealed"]
    assert [metadata(s) for s in rows if s["name"] == "attempt"] == ["expired"]
    queues = [s for s in rows if s["name"] == "queue"]
    assert [metadata(s, "phase") for s in queues] == ["verification", "verification", "reading", "reading"]
    assert metadata(queues[-1]) == "waiting" and metadata(rows[0]) == "queued"


def test_failed_verification_never_implies_a_read_or_a_charge(submission, cluster, owner):
    _, _, user, upload = submission
    job = UUID(submit(user, upload).split("/")[-1])
    ticket = claim(cluster)
    assert ticket
    with psycopg.connect(cluster, user="estim_worker", autocommit=True) as db:
        db.execute("SELECT estim.fail_job(%s,%s,%s,'pending_verification')", ticket[:3])
    rows = trace(owner)
    assert [s["name"] for s in rows] == ["reading", "queue", "verification", "failure", "stop"]
    assert metadata(rows[-1]) == "invalid_input" and rows[-2]["parentSpanId"] == rows[2]["spanId"]
    costs = monitoring.cost_breakdown(owner, job)
    assert costs["total"]["known"] == 0 and not costs["stages"]
    assert costs["attempts"] == {"verification-1": costs["total"]}


@pytest.mark.parametrize("sealed", [False, True])
def test_missing_original_is_distinct_from_bad_format_without_naming_the_file(
        submission, owner, deliver, bucket, sealed):
    _, _, user, upload = submission
    url = submit(user, upload)
    if sealed:
        assert deliver()
    target = upload["files"][0]
    del bucket.objects[next(k for k in bucket.objects if target["version"] in k[1])]
    assert deliver(lambda *_: pytest.fail("read without original"), managed())
    assert status(user, url + "?preview=latest")["failure"]["file"] == target["path"]
    rows = trace(owner)
    assert rows[-2]["name"] == "failure" and metadata(rows[-2]) == "input-unavailable"
    assert target["path"] not in str(rows) and target["version"] not in str(rows)
    assert not monitoring.cost_breakdown(owner, UUID(url.split("/")[-1]))["stages"]


def test_offline_snapshot_refuses_an_open_transaction(submission, owner):
    _, _, user, upload = submission
    job = UUID(submit(user, upload).split("/")[-1])
    receiver = monitoring.MemoryReceiver()
    with owner.transaction():
        with pytest.raises(ValueError, match="socket-only"):
            monitoring.rehearse(owner, receiver)
        with pytest.raises(ValueError, match="socket-only"):
            monitoring.cost_breakdown(owner, job)
    assert not receiver.payloads


def test_stop_exposes_only_fixed_failure_codes_and_stages(submission, cluster, deliver, owner):
    from psycopg.types.json import Jsonb

    _, _, user, upload = submission
    submit(user, upload)
    assert deliver()
    ticket = claim(cluster)
    assert ticket
    secret = "PRIVATE-CANARY /path/to/section"
    with psycopg.connect(cluster, user="estim_worker", autocommit=True) as db:
        detail = Jsonb({"reason": "record", "step": "posts-2", "section": secret, "message": secret})
        db.execute("SELECT estim.fail_job(%s,%s,%s,'reading',%s)", (*ticket[:3], detail))
    rows = trace(owner)
    failure, stop = rows[-2:]
    assert failure["name"] == "failure" and metadata(failure) == "record"
    assert metadata(failure, "phase") == "posts" and metadata(stop) == "reader_failed"
    assert "PRIVATE" not in str(rows)
    owner.execute("UPDATE jobs SET reason=%s, failure=%s", (secret, Jsonb({"reason": secret, "step": secret})))
    owner.execute("UPDATE job_attempts SET outcome=%s", (secret,))
    rows = trace(owner)
    assert metadata(rows[-1]) == "stopped" and "PRIVATE" not in str(rows)


@pytest.mark.parametrize("replay", [False, True])
def test_first_viewable_source_survives_replay(submitted, deliver, owner, replay):
    _, _, user, url, _ = submitted
    times = []

    def observe(body):
        if model_step(body) == "frame":
            early, _ = snapshot(user, url)
            times.append(early["timeline"]["first_source_ms"])
        return answer(body)

    def interrupted(tender, folder, calls):
        read(tender, folder, calls)
        raise RuntimeError("interrupted")

    cloud = fake.Cloud(observe)
    owner.execute("UPDATE jobs SET submitted=clock_timestamp()-interval '2 seconds'")
    assert deliver()
    if replay:
        with pytest.raises(RuntimeError, match="interrupted"):
            deliver(interrupted, SyntheticGateway(cloud))
        expire(owner)
        original = len(cloud.asked)
    assert deliver(read, SyntheticGateway(cloud))
    final, _ = snapshot(user, url)
    assert 2000 <= times[0] == final["timeline"]["first_source_ms"] < 120000
    count = len(cloud.asked)
    assert count == final["steps"]
    if replay:
        assert count == original
    outcomes = ["expired", "completed"] if replay else ["completed"]
    assert [a["outcome"] for a in final["timeline"]["attempts"]] == ["sealed", *outcomes]
    rows = trace(owner)
    root = rows[0]
    assert metadata(root) == "completed" and root["status"] == {"code": 1}
    assert int(rows[1]["endTimeUnixNano"]) - int(root["startTimeUnixNano"]) >= 2 * 10**9
    assert [s["name"] for s in rows if s["kind"] == 1] == [
        "reading", "queue", "verification", *(["queue", "attempt"] * len(outcomes)),
        "first_checked_source", "publication"]
    attempts = [s for s in rows if s["name"] == "attempt"]
    assert [metadata(s) for s in attempts] == outcomes
    assert [metadata(s, "attempt") for s in attempts] == (["1", "2"] if replay else ["1"])
    calls = [s for s in rows if s["kind"] == 3]
    assert len(calls) == count and {s["parentSpanId"] for s in calls} == {attempts[0]["spanId"]}
    source, publication = rows[-2:]
    assert source["startTimeUnixNano"] == root["startTimeUnixNano"]
    elapsed = int(source["endTimeUnixNano"]) - int(source["startTimeUnixNano"])
    assert (elapsed + 500000) // 1000000 == times[0]
    assert publication["startTimeUnixNano"] == publication["endTimeUnixNano"] == root["endTimeUnixNano"]
    job, usd = owner.execute("SELECT job,sum(usd) FROM provider_steps GROUP BY job").fetchone()
    costs = monitoring.cost_breakdown(owner, job)
    assert costs["total"]["usd"] == sum(t["usd"] for t in costs["stages"].values()) == usd
    assert set(costs["stages"]) == {s["name"] for s in calls} >= {"list", "frame", "posts", "review"}
    assert costs["total"] == costs["attempts"]["reading-1"]
    assert costs["total"]["known"] == count
    if replay:
        assert costs["attempts"]["reading-2"]["known"] == 0
    assert costs["attempts"]["verification-1"]["usd"] == 0


@pytest.mark.parametrize("reason", ["paused", "day", "month", "experiment"])
def test_fixed_refusals_never_reserve(submission, deliver, provider, owner, reason):
    _, _, user, upload = submission
    url = submit(user, upload)
    gateway = managed()
    if reason == "paused":
        gateway.store.put("gateway/control", {"paused": True})
    elif reason == "experiment":
        gateway.store.limit = 0
    else:
        setattr(gateway, reason, 0)
    assert deliver() and deliver(lambda t, r, ask: model(ask), gateway)
    stopped = status(user, url)
    assert stopped["timeline"]["refusal"] == reason
    assert stopped["state"] == "stopped" and not provider.asked
    rows = trace(owner)
    assert [s["name"] for s in rows] == ["reading", "queue", "verification", "queue", "attempt", "refusal", "stop"]
    assert metadata(rows[-2]) == reason and metadata(rows[-1]) == "reader_failed"
    assert rows[-2]["parentSpanId"] == rows[4]["spanId"]
    assert all(s["status"] == {"code": 2} for s in [rows[0], *rows[-3:]])


def approval(owner, company, user, tender, admin):
    owner.execute("""INSERT INTO operator_grants (firm,tender,session,approved_by,reason,expires)
        VALUES (%s,%s,%s,%s,'billing',clock_timestamp()+interval '20 minutes')""",
                  (company, tender, user.headers["X-Estim-Session"], admin))


def test_operator_requires_live_scoped_approval(submission, deliver, provider, owner, site, google, cluster):
    company, _, user, upload = submission
    url = submit(user, upload)
    audit = url + "?operations=1"
    assert deliver()

    def reader(tender, run, ask):
        assert model(ask) == model(ask)
        finish(run)

    assert deliver(reader, managed())
    admin, other = member(owner, google, site[0], company, "boss", "admin")
    peer, colleague = member(owner, google, site[0], company, "peer")
    _, stranger = member(owner, google, site[0], firm(owner), "stranger", "admin")
    assert stranger("GET", audit)[0] == other("GET", audit)[0] == 403
    approval(owner, company, colleague, upload["tender"], admin)
    assert colleague("GET", audit)[0] == 403
    assign(owner, company, upload["tender"], peer, "viewer")
    assert not status(user, audit).get("operations")
    assert not status(colleague, url).get("operations")
    ops = status(colleague, audit)["operations"]
    assert Decimal(ops["job"]["usd"]) == Decimal(ops["firm"]["usd"]) == Decimal("0.0037411275")
    assert ops["job"]["known"] == len(provider.asked) == 1
    assert not ops["job"]["unknown"] and not ops["job"]["held"]
    assert colleague("POST", url + "/cancel")[0] == colleague("POST", url + "/retry")[0] == 403
    owner.execute("UPDATE operator_grants SET expires=clock_timestamp()")
    assert not status(colleague, audit).get("operations")
    assert owner.execute("SELECT person,reason,action,allowed FROM operator_audit ORDER BY at").fetchall() == [
        (submission[1], None, "inspect", False), (peer, "billing", "inspect", True),
        (peer, "billing", "inspect", False)]
    owner.execute("DELETE FROM assignments WHERE person=%s", (peer,))
    assert colleague("GET", audit)[0] in (401, 403)
    assert not owner.execute("SELECT FROM operator_grants").fetchall()
    with psycopg.connect(cluster, user="estim_app", autocommit=True) as db:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            db.execute("SELECT * FROM estim.operator_audit")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            db.execute("SELECT * FROM estim.operator_grants")


def test_full_otlp_envelope_is_minimal_and_never_uses_network(submission, provider, owner, deliver, monkeypatch):
    import socket

    from test_ai_gateway_reading import CONFIG, GENERATE

    secret = "PRIVATE-CANARY /path/tender@example.test Bearer sensitive"
    monkeypatch.setenv("OTEL_RESOURCE_ATTRIBUTES", "hidden=" + secret)
    monkeypatch.setenv("OTEL_EXPORTER_OTLP_ENDPOINT", "https://example.invalid")
    _, _, user, upload = submission
    submit(user, upload)

    def respond(body):
        code, data = fake.answer(body)
        data["candidates"][0]["content"]["parts"][0]["text"] = json.dumps({"rows": [{"text": secret, "page": 1}]})
        return code, data

    provider.model = respond

    def reader(tender, run, ask):
        raw = ask(secret, "generate", GENERATE.split("/")[-1], {
            "contents": [{"role": "user", "parts": [{"text": secret}]}], "generationConfig": CONFIG})
        assert secret.encode() in raw
        finish(run)

    assert deliver() and deliver(reader, managed())
    owner.execute("UPDATE provider_steps SET section=%s,receipt=%s", (secret, secret))
    owner.execute("UPDATE jobs SET failure=jsonb_build_object('reason',%s::text,'step',%s::text)", (secret, secret))
    private, start, end, prompt, output, *identifiers = owner.execute("""
        SELECT j.trace_id,(extract(epoch FROM dispatched)*1e9)::bigint,(extract(epoch FROM settled)*1e9)::bigint,
               input_tokens,output_tokens,j.id,j.tender,j.firm,j.person,p.attempt,p.request_key,p.trace_id
        FROM provider_steps p JOIN jobs j ON p.job=j.id
    """).fetchone()
    assert private.version == 4 and 0 < start < end and prompt > 0 and output == 440
    receiver = monitoring.MemoryReceiver()
    with monkeypatch.context() as offline:
        offline.setattr(socket.socket, "connect", lambda *_: pytest.fail("outbound connection"))
        offline.setattr(socket, "getaddrinfo", lambda *_: pytest.fail("DNS"))
        assert monitoring.rehearse(owner, receiver) == 1
        payload, = receiver.payloads
        assert b"PRIVATE" not in payload and b"usd" not in payload and b"0.003741" not in payload
        for value in identifiers:
            assert str(value).encode() not in payload and value.hex.encode() not in payload
        root, cold, verification, queue, attempt, call, publication = spans(payload)
        assert root["traceId"] == private.hex
        assert [s["name"] for s in (cold, verification, queue, attempt, publication)] == [
            "queue", "verification", "queue", "attempt", "publication"]
        for span in (root, cold, verification, queue, attempt, publication):
            assert span["kind"] == 1 and span["status"] == {"code": 1}
            assert all(a["key"] in {"langfuse.observation.type", "langfuse.observation.metadata.outcome",
                                    "langfuse.observation.metadata.phase", "langfuse.observation.metadata.attempt"}
                       for a in span["attributes"])
        assert call == {
            "traceId": private.hex, "spanId": call["spanId"], "parentSpanId": attempt["spanId"],
            "name": "call", "kind": 3,
            "startTimeUnixNano": str(start), "endTimeUnixNano": str(end), "status": {"code": 1},
            "attributes": [
                {"key": "langfuse.observation.type", "value": {"stringValue": "generation"}},
                {"key": "gen_ai.request.model", "value": {"stringValue": "gemini-4-hydrogen"}},
                {"key": "langfuse.observation.metadata.outcome", "value": {"stringValue": "ok"}},
                {"key": "gen_ai.usage.input_tokens", "value": {"intValue": str(prompt)}},
                {"key": "gen_ai.usage.output_tokens", "value": {"intValue": "440"}},
            ]}
        assert monitoring.rehearse(owner, receiver) == 1 and receiver.payloads == [payload, payload]
        owner.execute("UPDATE provider_steps SET model=%s", (secret,))
        assert monitoring.rehearse(owner, receiver) == 1
        assert b"PRIVATE" not in receiver.payloads[-1] and b"gen_ai.request.model" not in receiver.payloads[-1]
        assert len(spans(receiver.payloads[-1])) == 7


def test_free_rejection_and_retry_leave_two_spans_but_one_paid_answer(submission, provider, deliver, owner):
    _, _, user, upload = submission
    url = submit(user, upload)
    provider.model = lambda body: (429, {}) if len(provider.asked) == 1 else fake.answer(body)

    def read(tender, run, ask):
        assert model(ask) == model(ask)
        finish(run)

    assert deliver() and deliver(read, managed())
    result = status(user, url)
    assert (result["state"], result["steps"]) == ("completed", 1)
    assert len(provider.asked) == 2 and provider.asked[0] == provider.asked[1]
    failed, paid = [s for s in trace(owner) if s["kind"] == 3]
    assert metadata(failed) == "failed" and metadata(paid) == "ok" and metadata(paid, "retry") is True
    bill = monitoring.cost_breakdown(owner, UUID(url.split("/")[-1]))["total"]
    assert bill["known"] == 2 and bill["failed"] == 1 and bill["failed_usd"] == 0 < bill["usd"]


def test_whole_reading_over_1000_calls_and_costs_by_original_ticket(submission, cluster, deliver, owner):
    _, _, user, upload = submission
    job = UUID(submit(user, upload).split("/")[-1])
    assert deliver() and claim(cluster)
    owner.execute("""
        INSERT INTO provider_steps
            (firm,job,attempt,step,request_key,fingerprint,model,dispatched,receipt,status,usd,answer,settled)
        SELECT firm,id,attempt,'posts-' || n || ':0:1',gen_random_uuid(),'x','gemini-4-hydrogen',now(),
               'PRIVATE',200,0.0000000009,'x',clock_timestamp()
        FROM jobs CROSS JOIN generate_series(1,1001) n
    """)
    expire(owner)
    assert claim(cluster)
    owner.execute("""
        INSERT INTO provider_steps
            (firm,job,attempt,step,request_key,fingerprint,model,dispatched,receipt,status,usd,settled,late,answer)
        SELECT firm,id,attempt,label,gen_random_uuid(),'x','gemini-4-hydrogen',now(),'PRIVATE',
               code,0.25,clock_timestamp(),late,CASE WHEN code=200 THEN 'x'::bytea END
        FROM jobs CROSS JOIN (VALUES ('frame:1:1',200,false),('frame:1:2',422,true)) c(label,code,late)
    """)
    rows = trace(owner)
    first, second = [s for s in rows if s["name"] == "attempt"]
    posts = [s for s in rows if s["name"] == "posts"]
    assert len(posts) == 1001 and all(s["parentSpanId"] == first["spanId"] for s in posts)
    frames = [s for s in rows if s["name"] == "frame"]
    assert len(frames) == 2 and all(s["parentSpanId"] == second["spanId"] for s in frames)
    assert all(metadata(s, "retry") is True for s in frames)
    continuation, = [s for s in frames if metadata(s) == "blocked"]
    assert metadata(continuation, "continuation") is True and metadata(continuation, "late") is True
    costs = monitoring.cost_breakdown(owner, job)
    assert costs["stages"]["posts"] == costs["attempts"]["reading-1"]
    assert costs["stages"]["frame"] == costs["attempts"]["reading-2"]
    assert costs["total"]["usd"] == Decimal("0.5000009009") and costs["total"]["known"] == 1003
    assert costs["total"]["late_usd"] == costs["total"]["failed_usd"] == Decimal("0.25")


@pytest.mark.parametrize("stalled", [False, True])
def test_broken_receiver_cannot_hold_transaction_or_affect_recovery(
        submission, provider, owner, deliver, stalled, monkeypatch, capsys):
    import threading
    from concurrent.futures import ThreadPoolExecutor

    _, _, user, upload = submission
    url = submit(user, upload)
    entered, release = threading.Event(), threading.Event()

    def interrupted(tender, run, ask):
        model(ask)
        raise RuntimeError("interrupted")

    def resume(tender, run, ask):
        model(ask)
        finish(run)

    def broken(payload):
        entered.set()
        if stalled:
            assert release.wait(10)
        raise OSError("receiver-private-canary")

    assert deliver()
    with pytest.raises(RuntimeError, match="interrupted"):
        deliver(interrupted, managed())
    receiver = monitoring.MemoryReceiver()
    monkeypatch.setattr(receiver, "accept", broken)
    with ThreadPoolExecutor(1) as pool:
        result = pool.submit(monitoring.rehearse, owner, receiver)
        try:
            assert entered.wait(5)
            assert owner.info.transaction_status == psycopg.pq.TransactionStatus.IDLE
            expire(owner)
            assert deliver(resume, managed())
            assert status(user, url)["state"] == "completed" and not deliver(resume, managed())
            assert len(provider.asked) == 1
            assert owner.execute("SELECT count(*),sum(usd) FROM provider_steps").fetchone() == (
                1, Decimal("0.0037411275"))
            assert owner.execute("SELECT count(*) FROM reading_results").fetchone() == (1,)
            assert owner.execute("SELECT count(*) FROM job_attempts").fetchone() == (3,)
            if stalled:
                assert not result.done()
        finally:
            release.set()
        assert result.result(timeout=5) == 0 and not receiver.payloads
    assert "receiver-private-canary" not in str(capsys.readouterr())


def test_health_thresholds_and_missing_backup(submission, cluster, owner):
    _, _, user, upload = submission
    submit(user, upload)
    owner.execute("UPDATE jobs SET submitted=clock_timestamp()-interval '121 seconds'")

    def warnings():
        return {r["metric"] for r in monitoring.job_health(owner) if r["severity"] != "INFO"}

    assert warnings() == {"queue_seconds", "source_wait_seconds"}
    ticket = claim(cluster)
    assert ticket
    key = ticket[:3]
    owner.execute("UPDATE job_attempts SET started=clock_timestamp()-interval '121 seconds'")
    with psycopg.connect(cluster, user="estim_worker", autocommit=True) as db:
        db.execute("SELECT estim.renew_job(%s,%s,%s,'pending_verification')", key)
    assert warnings() == {"idle_seconds", "source_wait_seconds"}
    expire(owner)
    assert "expired_leases" in warnings()
    samples = monitoring.system_health(workers=0, cpu=0.5, memory=0.8, scratch=0.9, api_failures=2,
                                       sql_ok=False, backup_age=86400, checked_ago=None, intact=False)
    assert {s["metric"] for s in samples if s["severity"] == "ERROR"} == {
        "workers", "sql_available", "backup_age_seconds", "backup_check_missing", "backup_corrupt"}
    assert {s["metric"] for s in samples} >= {"cpu", "memory", "scratch", "api_failures"}
    assert all(set(s["labels"]) == {"environment", "service", "phase", "outcome"} for s in samples)


def test_pages_without_evidence_and_duplicate_group_do_not_set_source(submitted, cluster, deliver, owner):
    from psycopg.types.json import Jsonb

    _, _, user, url, _ = submitted
    assert deliver()
    ticket = claim(cluster)
    assert ticket
    owner.execute("UPDATE jobs SET submitted=clock_timestamp()-interval '121 seconds'")
    with psycopg.connect(cluster, user="estim_worker", autocommit=True) as db:
        data = {"group": 1, "attempt": str(ticket[2]), "slug": str(ticket[3]), "run_id": str(ticket[1]),
                "processed": 1, "total": 2, "rows": [], "tallies": [], "docs": [], "version": "initial"}
        times = []
        for _ in range(2):
            db.execute("SELECT estim.checkpoint_job(%s,%s,%s,NULL,%s,'{}','{}')", (*ticket[:3], Jsonb(data)))
            item = status(user, url)
            assert item["processed"] == 1 and item["timeline"]["first_source_ms"] is None
            times.append(item["timeline"]["progress"])
        assert times[0] and times[1] == times[0]
    assert [r["metric"] for r in monitoring.job_health(owner) if r["severity"] != "INFO"] == ["source_wait_seconds"]


@pytest.mark.parametrize("event", ["lost", "late", "failed", "denied"])
def test_reservations_are_never_actual_or_double_counted(submission, provider, owner, deliver, site, google, event):
    company, _, user, upload = submission
    url = submit(user, upload)
    admin, _ = member(owner, google, site[0], company, "admin", "admin")
    approval(owner, company, user, upload["tender"], admin)
    assert deliver()

    def charges():
        report = status(user, url + "?operations=1")["operations"]
        assert report["job"] == report["firm"]
        return report["job"]

    def respond(body):
        held = charges()
        assert held["held"] == 1 and Decimal(held["reserved_usd"]) > 0
        assert not held["known"] and not held["unknown"] and Decimal(held["usd"]) == 0
        report = monitoring.cost_breakdown(owner, UUID(url.split("/")[-1]))
        assert report["total"] == report["stages"]["call"] == report["attempts"]["reading-1"]
        assert report["total"]["held"] == 1 and report["total"]["reserved_usd"] == Decimal(held["reserved_usd"])
        assert report["total"]["usd"] == 0 and not report["total"]["unknown"]
        call, = [s for s in trace(owner) if s["kind"] == 3]
        assert metadata(call) == "held" and call["status"] == {"code": 0}
        if event == "lost":
            raise ConnectionResetError("PRIVATE")
        if event == "denied":
            return 403, {"error": "PRIVATE"}
        if event == "late":
            assert user("POST", url + "/cancel")[0] == 202
            assert charges()["unknown"] == 1 and not charges()["held"]
        code, reply = fake.answer(body)
        if event == "failed":
            reply["candidates"][0]["finishReason"] = "SAFETY"
        return code, reply

    provider.model = respond
    assert deliver(lambda t, r, ask: model(ask), managed())
    assert not deliver(lambda *_: pytest.fail("replay"), managed())
    end = charges()
    assert len(provider.asked) == 1 and not end["held"]
    assert end["known"] == (event != "lost") and end["unknown"] == (event == "lost")
    assert end["late"] == (event == "late")
    assert end["missing"] == (event in ("late", "lost"))
    assert end["failed"] == (event in ("failed", "denied"))
    assert Decimal(end["usd"]) == (Decimal("0.0037411275") if event in ("late", "failed") else 0)
    alerts = [r["metric"] for r in monitoring.job_health(owner) if r["severity"] == "ERROR"]
    assert alerts == {"lost": ["ambiguous_bills"], "late": ["ambiguous_bills"],
                      "denied": ["provider_denials"], "failed": []}[event]
    receiver = monitoring.MemoryReceiver()
    assert monitoring.rehearse(owner, receiver) == 1
    assert b"PRIVATE" not in receiver.payloads[0]
    outcome = {"lost": b"unknown", "late": b"late", "failed": b"blocked", "denied": b"denied"}
    assert outcome[event] in receiver.payloads[0]
    bill = monitoring.cost_breakdown(owner, UUID(url.split("/")[-1]))["total"]
    for field in ("known", "late", "failed", "unknown", "missing", "held", "denied"):
        assert bill[field] == end[field]
    assert bill["usd"] == Decimal(end["usd"]) and bill["reserved_usd"] == 0
    assert bill["failed_usd"] == (bill["usd"] if event == "failed" else 0)
    assert bill["late_usd"] == (bill["usd"] if event == "late" else 0)
    rows = spans(receiver.payloads[0])
    call, = [s for s in rows if s["kind"] == 3]
    assert metadata(call) == outcome[event].decode() and call["status"] == {"code": 2}
    assert rows[-1]["name"] == "stop" and rows[-1]["status"] == {"code": 2}
    if event == "late":
        assert int(call["endTimeUnixNano"]) > int(rows[-1]["endTimeUnixNano"])
        assert metadata(rows[-1]) == "cancelled"
    else:
        assert rows[-2]["name"] == "failure"


def test_firm_total_intersects_active_approvals_and_assignments(submission, provider, owner, deliver, site, google):
    from test_private_upload import PDF, intent, send, start

    company, _, user, upload = submission
    admin, _ = member(owner, google, site[0], company, "admin", "admin")
    peer, operator = member(owner, google, site[0], company, "operator")
    projects = [upload]
    for _ in range(2):
        other = start(user, company, intent(PDF))
        assert send(user, other) == 204
        projects.append(other)

    def reader(tender, run, ask):
        model(ask)
        finish(run)

    urls = []
    for i, project in enumerate(projects):
        urls.append(submit(user, project))
        assert deliver() and deliver(reader, managed())
        if i < 2:
            assign(owner, company, project["tender"], peer, "viewer")
        if i != 1:
            approval(owner, company, operator, project["tender"], admin)

    def report():
        return status(operator, urls[0] + "?operations=1")["operations"]

    assert len(provider.asked) == 3
    for url in urls:
        job = UUID(url.split("/")[-1])
        assert monitoring.cost_breakdown(owner, job)["total"]["known"] == 1
        assert len([s for s in trace(owner, job) if s["kind"] == 3]) == 1
    assert report()["job"] == report()["firm"]
    assert not status(operator, urls[1] + "?operations=1").get("operations")
    assert operator("GET", urls[2] + "?operations=1")[0] == 403
    approval(owner, company, operator, projects[1]["tender"], admin)
    result = report()
    assert result["firm"]["jobs"] == result["firm"]["known"] == 2
    assert Decimal(result["firm"]["usd"]) == Decimal(result["job"]["usd"]) * 2
    owner.execute("UPDATE memberships SET role='member' WHERE person=%s", (admin,))
    assert not status(operator, urls[0] + "?operations=1").get("operations")
    owner.execute("UPDATE memberships SET role='admin' WHERE person=%s", (admin,))
    assert not status(operator, urls[0] + "?operations=1").get("operations")


def test_workers_can_power_off_only_with_known_zero_demand():
    def workers(**inputs):
        samples = monitoring.system_health(workers=0, cpu=0, memory=0, scratch=0, api_failures=0, sql_ok=True,
                                           backup_age=10, checked_ago=1, intact=True, **inputs)
        return next(s for s in samples if s["metric"] == "workers")

    idle = workers(demand=0)
    assert idle["value"] == 0 and idle["severity"] == "INFO"
    assert workers(demand=1)["severity"] == workers(demand=None)["severity"] == workers()["severity"] == "ERROR"
    for bad in (False, -1, "0"):
        with pytest.raises(ValueError):
            workers(demand=bad)


def test_backup_probe_requires_check_after_capture_and_hourly():
    for age, checked, error in [(3599, 3599, False), (3600, 3600, True), (2, 3, True), (86399, 0, False)]:
        rows = monitoring.system_health(workers=1, cpu=0, memory=0, scratch=0, api_failures=0, sql_ok=True,
                                        backup_age=age, checked_ago=checked, intact=True)
        assert any(row["severity"] != "INFO" for row in rows) == error


def test_operations_browser(submission, provider, owner, deliver, site, google, tmp_path):
    import os
    import select
    import subprocess
    from pathlib import Path

    if not os.getenv("ESTIM_TEST_BROWSER"):
        pytest.skip("set ESTIM_TEST_BROWSER=1 to run Chromium on the local fixtures")
    company, _, user, upload = submission
    url = submit(user, upload)
    assert deliver()
    owner.execute("""UPDATE jobs SET submitted=now()-interval '130 seconds', sealed=now()-interval '121 seconds',
                    progress=now()-interval '121 seconds'""")
    owner.execute("""UPDATE job_attempts SET queued=now()-interval '130 seconds', started=now()-interval '128 seconds',
                  heartbeat=now()-interval '125 seconds', ended=now()-interval '121 seconds'""")
    admin, _ = member(owner, google, site[0], company, "admin", "admin")
    peer, operator = member(owner, google, site[0], company, "support")
    assign(owner, company, upload["tender"], peer, "viewer")
    approval(owner, company, operator, upload["tender"], admin)
    app = Path(__file__).resolve().parents[1] / "app"
    subprocess.run(["node_modules/.bin/vite", "build", "--outDir", tmp_path / "app"],
                   env={**os.environ, "VITE_ESTIM_API": "/"}, cwd=app, check=True, stdout=subprocess.DEVNULL)
    config = {"baseURL": user.origin, "slug": upload["tender"], "cookie": operator.cookie,
              "proof": os.getenv("ESTIM_READING_PROOF")}

    def signal(name):
        assert process.stdout and select.select([process.stdout], [], [], 35)[0], name
        assert process.stdout.readline().strip() == name

    def lost(body):
        signal("held")
        raise ConnectionResetError

    with subprocess.Popen(["node", "e2e-live/operations.mjs"], cwd=app, text=True,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
        try:
            assert process.stdin
            process.stdin.write(json.dumps(config))
            process.stdin.close()
            signal("waiting")
            provider.model = lost
            assert deliver(lambda t, r, ask: model(ask), managed())
            assert status(user, url)["reason"] == "reconciliation"
            signal("unknown")
            owner.execute("DELETE FROM assignments WHERE person=%s", (peer,))
            assert process.wait(timeout=25) == 0
        finally:
            if process.poll() is None:
                process.kill()


def crash_at_barrier(cluster, reserve):
    """Terminate a real delivery with the SQL connection open on either side of the dispatch commit."""
    import os
    from uuid import uuid5

    with psycopg.connect(cluster, user="estim_worker", autocommit=True) as db:
        ticket = db.execute("SELECT * FROM estim.claim_job(true)").fetchone()
        assert ticket
        db.execute("SELECT * FROM estim.paid_step(%s,%s,%s,'extract',%s,%s,%s)",
                   (*ticket[:3], uuid5(ticket[1], "extract"), bytes(32), reserve))
        os._exit(42)


@pytest.mark.parametrize("reserve", [False, True])
def test_worker_death_at_barrier(cluster, submission, owner, provider, deliver, reserve):
    import multiprocessing

    _, _, user, upload = submission
    url = submit(user, upload)
    assert deliver()
    child = multiprocessing.get_context("spawn").Process(target=crash_at_barrier, args=(cluster, reserve))
    child.start()
    try:
        child.join(15)
        assert child.exitcode == 42
    finally:
        if child.is_alive():
            child.kill()
            child.join()
    if reserve:
        held = monitoring.cost_breakdown(owner, UUID(url.split("/")[-1]))["total"]
        assert held["held"] == 1 and held["reserved_usd"] is None
    expire(owner)
    assert status(user, url)["timeline"]["expired"]

    def reader(tender, run, ask):
        model(ask)
        finish(run)

    assert deliver(reader, managed()) is not reserve
    assert not deliver(reader, managed())
    assert len(provider.asked) == int(not reserve)
    assert owner.execute("SELECT count(*) FROM provider_steps").fetchone() == (1,)
    assert owner.execute("SELECT count(*) FROM reading_results").fetchone() == (int(not reserve),)
    result = status(user, url)
    assert result["reason"] == ("reconciliation" if reserve else None)
    if reserve:
        rows = trace(owner)
        call, = [s for s in rows if s["kind"] == 3]
        assert metadata(call) == "unknown" and metadata(rows[-1]) == "reconciliation"
        bill = monitoring.cost_breakdown(owner, UUID(url.split("/")[-1]))["total"]
        assert bill["unknown"] == bill["missing"] == 1 and not bill["held"] and not bill["known"]
        owner.execute("SELECT reconcile_step(request_key,'fixture',0.001,'saved') FROM provider_steps")
        queued = trace(owner)
        assert metadata(queued[0]) == "queued" and metadata(queued[-1]) == "waiting"
        recovered, = [s for s in queued if s["kind"] == 3]
        assert recovered["spanId"] == call["spanId"] and metadata(recovered) == "ok"
        assert recovered["startTimeUnixNano"] == recovered["endTimeUnixNano"] == call["startTimeUnixNano"]
        bill = monitoring.cost_breakdown(owner, UUID(url.split("/")[-1]))["total"]
        assert bill["usd"] == Decimal("0.001") and bill["known"] == 1 and not bill["unknown"]
