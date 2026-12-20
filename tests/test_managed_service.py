"""Private service roles, authenticated loopback requests and disposable PostgreSQL."""
import errno
import hashlib
import io
import json
import os
import select
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from typing import LiteralString, cast

import openpyxl
import psycopg
import pytest
from client import Client
from standin_identity import PROJECT
from test_ai_gateway_reading import ASK, GENERATE
from test_integrated import pdf
from test_jobs import expire, finish, status, submit
from test_managed_reader import answer, documents, model_step, sized_pdf, snapshot
from test_membership import assign, firm, member, replica
from test_private_upload import CHUNK, grant, intent, seal, send, start
from test_private_upload import read as original

from ai_gateway import fake, serve
from api import private, worker
from api.reading import Refused
from api.worker import MAX_ATTACHMENT, fingerprint
from pipeline import intake, read
from tools import managed_reader, managed_service

pytest_plugins = ("test_managed_reader",)
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def roles(cluster):
    with psycopg.connect(cluster, user="postgres") as db:
        db.execute("CREATE ROLE estim_consumer LOGIN")
        db.execute("CREATE ROLE estim_parts LOGIN")
        db.execute("CREATE ROLE estim_gateway LOGIN")


@pytest.fixture
def services(owner, roles, cluster):
    owner.execute(cast(LiteralString, (ROOT / "deploy/managed/services.sql").read_text()))
    return {name: cluster + " user=estim_" + name for name in ("parts", "gateway", "consumer")}


def test_only_the_broker_can_redeem_a_current_grant(services, submitted, owner):
    company, _, _, _, _ = submitted
    owner.execute("INSERT INTO worker_firms VALUES ('estim_consumer',%s)", (company,))
    with (psycopg.connect(services["consumer"], autocommit=True) as db,
          psycopg.connect(services["parts"], autocommit=True) as parts,
          psycopg.connect(services["gateway"], autocommit=True) as gateway):
        row = db.execute("SELECT * FROM estim.claim_job(true)").fetchone()
        assert row
        key = (*row[:3], row[4], row[6][0]["id"])
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            db.execute("SELECT estim.issue_part(%s,%s,%s,%s,%s,1,100)", key)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            db.execute("SELECT estim.issue_part(%s,%s,%s,%s,%s,0,101)", key)
        token = db.execute("SELECT estim.issue_part(%s,%s,%s,%s,%s,0,100)", key).fetchone()
        for other in (db, gateway):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                other.execute("SELECT * FROM estim.resolve_part(%s,true)", token)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            db.execute("SELECT estim.receive_step(NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL)")
        for other in (parts, gateway):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                other.execute("SELECT * FROM estim.claim_job(true)")
        assert parts.execute("SELECT generation FROM estim.resolve_part(%s,false)", token).fetchone() == (100,)
        expire(owner)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            parts.execute("SELECT * FROM estim.resolve_part(%s,true)", token)

ENTRY = ROOT / "tools/managed_service.py"


class Cloud(fake.Cloud):
    def __init__(self, bucket):
        super().__init__(answer)
        self.bucket = bucket
        self.reads = []
        self.identities = []
        self.before_provider = lambda: None
        self.staged = {}
        self.uploaded = []
        self.seen = []
        self.generation = 1

    def storage(self, method, path, query, body):
        with self.lock:
            if method == "POST":
                assert query["ifGenerationMatch"] == ["0"]
                if path.endswith("/compose"):
                    key = path.split("/")[-2]
                    pieces = json.loads(body)["sourceObjects"]
                    assert 2 <= len(pieces) <= 32
                    for part in pieces:
                        generation = str(self.staged[part["name"]][0])
                        assert part["generation"] == part["objectPreconditions"]["ifGenerationMatch"] == generation
                    body = b"".join(self.staged[p["name"]][1] for p in pieces)
                else:
                    key = query["name"][0]
                    assert 0 < len(body) <= CHUNK
                    self.uploaded.append(len(body))
                assert key.startswith("managed-") and key not in self.staged
                self.generation += 1
                self.staged[key] = self.generation, body
            else:
                key = path.split("/")[-1]
                if key not in self.staged:
                    return 404, b""
                generation, body = self.staged[key]
                if query["ifGenerationMatch"] != [str(generation)]:
                    return 412, b""
                if method == "DELETE":
                    assert query["generation"] == [str(generation)]
                    del self.staged[key]
                    return 204, b""
                if query.get("alt") == ["media"]:
                    assert query["generation"] == [str(generation)]
                    return 200, body
                return 200, {"generation": str(generation)}
            return 200, {"bucket": f"{PROJECT}-staging", "name": key, "size": str(len(body)),
                         "generation": str(self.generation)}

    def read_files(self, req):
        files = []
        assert len(json.dumps(req, separators=(",", ":")).encode()) <= serve.ASKED
        for part in req["contents"][0]["parts"]:
            assert not {"inlineData", "inline_data", "attachment"} & part.keys()
            if "fileData" in part:
                uri = part["fileData"]["fileUri"]
                assert uri.startswith(f"gs://{PROJECT}-staging/managed-")
                generation, data = self.staged[uri.rsplit("/", 1)[1]]
                files.append((generation, len(data), hashlib.sha256(data).hexdigest()))
        self.seen.append(files)
        return ""

    def handle(self, method, url, body, *, attachments=()):
        location = urllib.parse.urlsplit(url)
        query = urllib.parse.parse_qs(location.query)
        if location.path.endswith("/identity"):
            self.identities.extend(query["audience"])
            return 200, b"loopback-id"
        if f"/storage/v1/b/{PROJECT}-staging/" in location.path:
            return self.storage(method, location.path, query, body)
        if "/storage/v1/b/" in location.path:
            assert method == "GET" and query["alt"] == ["media"]
            name, key = location.path.split("/storage/v1/b/")[1].split("/o/")
            part = self.bucket.objects.get((name, urllib.parse.unquote(key)))
            if part is None:
                return 404, b""
            expected, raw = part
            self.reads.append((name, key, expected))
            if query["ifGenerationMatch"] != [str(expected)]:
                return 412, b""
            return 200, raw
        if location.path.endswith(":commit"):
            result = super().handle(method, url, body)
            if result[0] == 200 and body and b"/holds/" in body and b"/lines/" not in body:
                self.before_provider()
            return result
        return super().handle(method, url, body)


@contextmanager
def process(role, env, *args):
    with subprocess.Popen([sys.executable, "-I", ENTRY, role, *args], env=env, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True) as child:
        try:
            yield child
        finally:
            if child.poll() is None:
                child.terminate()
            child.wait(timeout=10)


def ready(child):
    assert child.stdout and select.select([child.stdout], [], [], 10)[0]
    line = child.stdout.readline()
    assert line.startswith("ready "), child.communicate()
    return f"http://127.0.0.1:{int(line.split()[1])}"


@pytest.fixture
def environment(services, owner, bucket, tmp_path, request):
    cloud = Cloud(bucket)
    server = fake.server(cloud, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        cap = getattr(request, "param", "12")
        local = f"http://127.0.0.1:{server.server_port}"
        env = dict(PATH=os.defpath, TMPDIR=str(tmp_path), ESTIM_SERVICES="loopback", PORT="0",
                   GOOGLE_CLOUD_PROJECT=PROJECT, LOCAL_CLOUD=local)
        gate = dict(env, ESTIM_PROVIDER="standin", AI_GATEWAY_TOKEN="models", PAGE_KEY="unused",
                    K_SERVICE="ai-gateway-dev", FIRESTORE_DATABASE="ai-gateway-dev", FILES_BUCKET=f"{PROJECT}-staging",
                    VERTEX_LOCATION="eu", DAY_LIMIT_USD="12", MONTH_LIMIT_USD="12", DAY_STEP_USD="0",
                    GITHUB_TOKEN="unused", GITHUB_REPO="fixture/fixture", MANAGED_LIMIT_USD=cap,
                    DATABASE_URL=services["gateway"])
        broker = dict(env, PARTS_TOKEN="storage", LOCAL_STORAGE=local, DATABASE_URL=services["parts"])
        with process("gateway", gate) as g, process("parts", broker) as b:
            worker = dict(env, PARTS_TOKEN="storage", PARTS_URL=ready(b), AI_GATEWAY_TOKEN="models",
                          AI_GATEWAY_URL=ready(g), MANAGED_LIMIT_USD=cap, DATABASE_URL=services["consumer"])
            yield cloud, worker, gate
    finally:
        server.shutdown()
        server.server_close()


def once(env):
    with process("consumer", env, "--once") as child:
        out, err = child.communicate(timeout=25)
        assert not child.returncode and not out and not err, (out, err)


def authorize(owner, company):
    owner.execute("INSERT INTO worker_firms VALUES ('estim_consumer',%s)", (company,))


@pytest.mark.parametrize("submitted", [(34 << 20, 1450000)], indirect=True)
def test_delivery(submitted, owner, environment, site, google, cluster, tmp_path):
    company, _, user, url, docs = submitted
    cloud, env, _ = environment
    authorize(owner, company)
    checked = []

    def observe(body):
        if model_step(body) == "frame":
            current, _ = snapshot(user, url)
            checked.append(current["state"])
            print("first source seconds", time.monotonic() - started)
        return answer(body)

    cloud.model = observe
    started = time.monotonic()
    once(env)
    assert status(user, url)["state"] == "queued"
    once(env)
    current, first = snapshot(user, url)
    assert current["state"] == "completed", (current, len(cloud.asked))
    assert checked == ["reading"] and current["steps"] == len(cloud.asked) == 8
    assert len(current["draft"]) == 2 and not cloud.objects
    assert {env["AI_GATEWAY_URL"], env["PARTS_URL"]} == set(cloud.identities)
    expected = [(len(doc), hashlib.sha256(doc).hexdigest()) for doc in docs]
    assert [(size, sha) for _, size, sha in cloud.seen[0]] == expected
    before = len(cloud.seen)
    assert not cloud.staged and max(cloud.uploaded) == CHUNK
    ledger, = owner.execute("SELECT ledger FROM reading_results").fetchone()
    assert {e["experiment"] for e in ledger if e["event"] == "experiment"} == {serve.MANAGED}
    print("loopback seconds", time.monotonic() - started)
    second = firm(owner)
    pid, other = member(owner, google, site[0], second, "second")
    grant(owner, second, pid)
    authorize(owner, second)
    upload = start(other, second, intent(*docs))
    for i, data in enumerate(docs):
        for part, offset in enumerate(range(0, len(data), CHUNK)):
            assert send(other, upload, data[offset:offset + CHUNK], i, part) == 204
    second_url = submit(other, upload)
    owner.execute("DELETE FROM tender_creators WHERE person=%s", (pid,))
    assert other("POST", f"/api/firms/{second}/uploads", intent(b"new"))[0] == 403
    cloud.model = answer
    with process("consumer", env):
        wait_for(lambda: status(other, second_url)["state"] == "completed")
    final, page = snapshot(other, second_url)
    assert final["steps"] == 8 and len(cloud.asked) == 16
    assert other("GET", first)[0] == user("GET", page)[0] == 403
    chunks = sum((len(doc) + CHUNK - 1) // CHUNK for doc in docs)
    assert len({name for name, _, _ in cloud.reads}) == 2 and len(set(cloud.reads)) == 2 * chunks
    same = zip(cloud.seen[0], cloud.seen[before], strict=True)
    assert not cloud.staged and all(a[0] != b[0] and a[1:] == b[1:] for a, b in same)
    assert owner.execute("SELECT count(DISTINCT request_key),count(DISTINCT receipt) FROM provider_steps"
                         " WHERE usd>0 AND answer IS NOT NULL").fetchone() == (16, 16)
    assert owner.execute("SELECT count(*) FROM reading_results").fetchone() == (2,)

    # Neither the uploader's files nor the worker's scratch directory travel to this API process.
    empty = tmp_path / "cold"
    empty.mkdir()
    with replica(cluster, empty) as port:
        for account, own, foreign in ((user, url, page), (other, second_url, first)):
            fresh = Client(port, account.cookie, headers=account.headers)
            assert [p["id"] for p in status(fresh, "/api/projects")] == [own.split("/")[3]]
            assert snapshot(fresh, own)[0]["state"] == "completed"
            assert status(fresh, own + "/review")["sources"]
            assert fresh("GET", foreign)[0] == 403
    assert not list(empty.iterdir())


def test_missing_original_never_falls_back_to_disk(submitted, owner, environment, tmp_path):
    company, _, user, url, docs = submitted
    cloud, env, _ = environment
    authorize(owner, company)
    once(env)
    upload = status(user, url.partition("/runs/")[0] + "/upload")
    assert original(user, upload)[::2] == (200, docs[0])
    local = tmp_path / "projects" / upload["tender"] / "tender" / upload["files"][0]["path"]
    local.parent.mkdir(parents=True)
    local.write_bytes(docs[0])
    key, = [k for k in cloud.bucket.objects if upload["files"][0]["version"] in k[1]]
    del cloud.bucket.objects[key]
    assert original(user, upload)[0] == 409
    once(env)
    assert status(user, url)["state"] == "stopped"
    assert user("GET", url + "/review")[0] == 404
    assert not cloud.asked and not owner.execute("SELECT FROM provider_steps").fetchall()


def wait_for(predicate):
    deadline = time.monotonic() + 15
    while not predicate():
        assert time.monotonic() < deadline
        time.sleep(0.05)


@pytest.mark.parametrize("at_reply", ["live", "expired", "reconciliation", "withdrawn", "changed"])
def test_replace_worker_after_dispatch(submitted, owner, environment, at_reply):
    company, _, user, url, _ = submitted
    cloud, env, _ = environment
    authorize(owner, company)
    once(env)
    entered, finish = threading.Event(), threading.Event()

    def hold(body):
        if model_step(body) == "frame":
            entered.set()
            assert finish.wait(15)
        return answer(body)

    cloud.model = hold
    try:
        with process("consumer", env) as consumer:
            assert entered.wait(12)
            _, old = snapshot(user, url)
            consumer.terminate()
            assert consumer.wait(timeout=5) == 0
        if at_reply != "live":
            expire(owner)
        if at_reply in ("reconciliation", "withdrawn"):
            once(env)
            assert status(user, url)["reason"] == "reconciliation"
        if at_reply == "withdrawn":
            owner.execute("DELETE FROM worker_firms WHERE login = 'estim_consumer'")
            authorize(owner, company)
        if at_reply == "changed":
            owner.execute("UPDATE provider_steps SET fingerprint = 'changed' WHERE receipt IS NULL")
    finally:
        finish.set()
    wait_for(lambda: owner.execute("SELECT count(*) FROM provider_steps WHERE receipt IS NULL").fetchone() == (0,))
    assert not list(Path(env["TMPDIR"]).glob("estim-*"))
    if at_reply == "live":
        expire(owner)
    once(env)
    if at_reply in ("withdrawn", "changed"):
        assert status(user, url)["reason"] == "reconciliation"
        assert owner.execute("SELECT usd > 0, answer FROM provider_steps WHERE late").fetchall() == [(True, None)]
        return
    result, current = snapshot(user, url)
    assert result["state"] == "completed" and result["steps"] == len(cloud.asked) == 8
    assert old != current and user("GET", old)[0] == 403
    assert owner.execute("SELECT count(*) FROM job_attempts").fetchone() == (3,)
    assert owner.execute("SELECT count(*) FROM reading_results").fetchone() == (1,)


@pytest.mark.parametrize("case", ["refused", "unknown", "cancel", "revoke", "expire", "storage"])
def test_stop(submitted, owner, environment, case):
    company, pid, user, url, _ = submitted
    cloud, env, _ = environment
    authorize(owner, company)

    def intercept():
        if case == "revoke":
            owner.execute("DELETE FROM assignments WHERE person=%s", (pid,))
        if case == "expire":
            expire(owner)

    def model(body):
        if case == "refused":
            return 503, {}
        if case == "unknown":
            return 200, {}
        if case == "cancel":
            owner.execute("DELETE FROM tender_creators WHERE person=%s", (pid,))
            assert user("POST", url + "/cancel")[0] == 202
        return answer(body)

    cloud.model = model
    cloud.before_provider = intercept
    once(env)
    if case == "storage":
        key = next(iter(cloud.bucket.objects))
        generation, raw = cloud.bucket.objects[key]
        cloud.bucket.objects[key] = (generation + 1, raw)
    once(env)
    assert not cloud.staged
    if case == "expire":
        assert status(user, url)["state"] == "queued"
        assert not cloud.asked and not owner.execute("SELECT FROM provider_steps").fetchall()
        cloud.before_provider = lambda: None
        once(env)
        assert status(user, url)["state"] == "completed" and len(cloud.asked) == 8
        return
    once(env)
    reason = {"refused": "provider_refused", "unknown": "reconciliation", "cancel": "cancelled",
              "revoke": "revoked", "storage": "reader_failed"}[case]
    assert owner.execute("SELECT state,reason FROM jobs").fetchone() == ("stopped", reason)
    assert not owner.execute("SELECT FROM reading_results").fetchall()
    rows = owner.execute("SELECT receipt,status,usd,answer FROM provider_steps").fetchall()
    expected = {"refused": 2, "revoke": 0, "storage": 0}.get(case, 1)
    assert len(rows) == len(cloud.asked) == expected
    if case == "storage":
        detail = status(user, url + "?preview=latest")
        assert detail["failure"] == {"reason": "input-unavailable", "file": "folder/0.pdf"}
    for receipt, code, cost, data in rows:
        assert data is None and receipt
        assert code == {"refused": 503, "unknown": 502, "cancel": 200}[case]
        if case == "cancel":
            assert cost > 0
        else:
            assert cost == (0 if case == "refused" else None)


@pytest.mark.parametrize("environment", ["0", "12"], indirect=True)
def test_closed_or_exhausted(submitted, owner, environment):
    company, _, user, url, _ = submitted
    cloud, env, gate = environment
    authorize(owner, company)
    if env["MANAGED_LIMIT_USD"] != "0":
        account = serve.Gateway(gate | {"FIRESTORE_HOST": gate["LOCAL_CLOUD"], "STORAGE_HOST": gate["LOCAL_CLOUD"],
                                       "VERTEX_HOST": gate["LOCAL_CLOUD"], "GITHUB_API": gate["LOCAL_CLOUD"],
                                       "TOKEN_URL": gate["LOCAL_CLOUD"] + "/computeMetadata/token"},
                                opener=cloud.urlopen)
        account.store.put(account.store.counter, {"spent": 12 * serve.UNITS, "held": 0})
        account.store.put(serve.CONTROL, serve.pilot_guard(12 * serve.UNITS, 0, "managed"))
    before = dict(cloud.docs)
    once(env)
    once(env)
    stopped = status(user, url + "?preview=latest")
    assert stopped["state"] == "stopped" and stopped["failure"]["reason"] == "gateway"
    assert not cloud.asked and cloud.docs == before and not owner.execute("SELECT FROM provider_steps").fetchall()


@pytest.mark.parametrize("environment", ["0"], indirect=True)
@pytest.mark.parametrize("pending", [False, True])
def test_scratch_failure_never_requeues_or_hides_a_dispatch(submitted, owner, environment, monkeypatch, pending):
    company, _, user, url, _ = submitted
    cloud, env, _ = environment
    authorize(owner, company)
    once(env)

    def full(calls):
        if pending:
            # Simulate the durable barrier only. No provider request or receipt.
            owner.execute("""
                SELECT * FROM dispatch_for('estim_consumer',%s,%s,%s,'frame:0:0',gen_random_uuid(),%s,true,NULL)
            """, (*calls.attempt.key, bytes(32)))
        raise OSError(errno.ENOSPC if pending else errno.EDQUOT, "private scratch path")

    with monkeypatch.context() as patch:
        for key, value in env.items():
            patch.setenv(key, value)
        patch.setattr(worker.Calls, "restore_cuts", full)
        assert managed_service.consume(env["DATABASE_URL"], True) == 0
    once(env)  # a fresh supervisor cannot pick it up again
    job = status(user, url + "?preview=latest")
    assert job["state"] == "stopped" and not job["running"] and "private scratch path" not in str(job)
    assert job["failure"]["reason"] == ("reconciliation" if pending else "worker-capacity")
    assert owner.execute("SELECT receipt FROM provider_steps").fetchall() == ([(None,)] if pending else [])
    assert owner.execute("SELECT state, lease_until FROM jobs").fetchall() == [("stopped", None)]
    assert owner.execute("SELECT count(*) FROM job_attempts").fetchone() == (2,)
    assert not cloud.asked and not cloud.docs


def test_private_routes_need_a_grant_and_exact_bytes(submitted, owner, services, environment):
    company, _, _, _, _ = submitted
    cloud, env, _ = environment
    authorize(owner, company)
    once(env)

    def denied(path, data, secret, code=403):
        target = env["PARTS_URL" if path == "/part" else "AI_GATEWAY_URL"]
        req = urllib.request.Request(target + path, data, {"Authorization": f"Bearer {secret}",
                                                          "X-Serverless-Authorization": "Bearer forged",
                                                          "X-Firm": str(company)})
        with pytest.raises(urllib.error.HTTPError) as err:
            urllib.request.urlopen(req, timeout=5)
        assert err.value.code == code

    denied("/part", company.bytes, "storage")
    denied("/part", b"originals/another/firm", "storage")
    denied("/generate/gemini-3.8-flash", b"{}", "models")
    denied("/balance", b"", "storage", 401)
    denied("/balance", company.bytes, "models")
    with psycopg.connect(services["consumer"], autocommit=True) as db:
        row = db.execute("SELECT * FROM estim.claim_job(true)").fetchone()
        assert row
        body, model, mime = b'{"a":1}', "gemini-3.8-flash", "application/pdf"
        digest = fingerprint("generate", model, body, ((mime, b"a"),))
        permit = db.execute("SELECT estim.issue_call(%s,%s,%s,'list-1',gen_random_uuid(),%s,NULL)",
                            (*row[:3], digest)).fetchone()
        assert permit
        media = [[mime, 1, hashlib.sha256(b"a").hexdigest()]]
        head = json.dumps([str(permit[0]), "generate", model, len(body), media]).encode() + b"\n"
        prefix = permit[0].bytes + digest + bytes(4)
        denied("/dispatch", head + body, "wrong", 401)
        denied("/dispatch", head + b'{"a":2}', "models")
        denied("/stage", company.bytes + prefix[16:] + b"a", "models")
        denied("/stage", prefix + b"a", "wrong", 401)
        denied("/stage", permit[0].bytes + bytes(36) + b"a", "models")
        assert not cloud.uploaded
        endpoint = private.Endpoint(env["AI_GATEWAY_URL"], env["AI_GATEWAY_TOKEN"], env["LOCAL_CLOUD"])
        assert endpoint.post("/stage", prefix + b"b", 0, 5)[0] == 200
        assert len(cloud.staged) == 1
        denied("/stage", prefix + b"a", "models")
        denied("/dispatch", head + body, "models")
        assert not cloud.staged
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            db.execute("SELECT estim.stage_piece(%s,%s,0,gen_random_uuid(),1)", (*permit, digest))
        permit = db.execute("SELECT estim.issue_call(%s,%s,%s,'list-2',gen_random_uuid(),%s,NULL)",
                            (*row[:3], digest)).fetchone()
        assert permit
        prefix = permit[0].bytes + digest
        assert endpoint.post("/stage", prefix + bytes(4) + b"a", 0, 5)[0] == 200
        expire(owner)
        denied("/stage", prefix + (1).to_bytes(4) + b"a", "models")
        assert endpoint.post("/discard", permit[0].bytes, 0, 5)[0] == 200
    assert not cloud.staged and not cloud.docs and not cloud.asked


def test_bad_files_do_not_buy_a_partial_reading(owner, site, google, environment):
    company = firm(owner)
    pid, user = member(owner, google, site[0], company, "bad-file")
    grant(owner, company, pid)
    authorize(owner, company)
    cloud, env, _ = environment
    data = b"invalid"
    upload = start(user, company, intent(data))
    assert send(user, upload, data) == 204
    url = submit(user, upload)
    once(env)
    once(env)
    final = status(user, url + "?preview=latest")
    assert final["state"] == "stopped" and final["failure"]["reason"] == "unsupported"
    assert final["files"][0]["reason"] == "broken" and not cloud.asked and not cloud.docs


@pytest.fixture
def mixed_submission(owner, site, google, environment):
    company = firm(owner)
    pid, user = member(owner, google, site[0], company, "estimator")
    grant(owner, company, pid)
    authorize(owner, company)
    cloud, env, _ = environment
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as packed:
        packed.writestr("El/Plan 1.dwg", b"drawing")
        packed.writestr("Bilagor/Plan 1.pdf", b"invalid")
    data = [documents()[0], archive.getvalue()]
    body = intent(*data)
    body["files"][0]["path"] = "Beskrivning.pdf"
    body["files"][1]["path"] = "Ritningar.zip"
    upload = start(user, company, body)
    for i, raw in enumerate(data):
        assert send(user, upload, raw, i) == 204
    url = submit(user, upload)
    once(env)
    originals = owner.execute("SELECT * FROM manifests ORDER BY path").fetchall()
    once(env)
    assert not cloud.asked and not cloud.docs and not cloud.uploaded
    assert len(originals) == 2 and owner.execute("SELECT * FROM manifests ORDER BY path").fetchall() == originals
    return company, user, upload, url


def submit_pair(user, company, name):
    docs = documents()
    upload = start(user, company, intent(*docs) | {"name": name})
    for i, doc in enumerate(docs):
        assert send(user, upload, doc, i) == 204
    return upload["tender"], submit(user, upload)


def test_mixed_submission_stops_only_this_tender_and_limits_file_details_to_assignees(
        mixed_submission, environment, site, google, owner):
    company, user, upload, url = mixed_submission
    cloud, env, _ = environment
    peer, viewer = member(owner, google, site[0], company, "viewer")
    _, other = member(owner, google, site[0], firm(owner), "stranger")
    private = url + "?preview=latest"
    for denied in (other, viewer):
        code, _, data = denied("GET", private)
        assert code == 403 and b"Plan 1" not in data
    assign(owner, company, upload["tender"], peer, "viewer")
    code, headers, raw = viewer("GET", private)
    assert code == 200 and headers["Cache-Control"] == "no-store"
    job = json.loads(raw)
    assert not job["own"] and job["state"] == "stopped" and job["reason"] == "reader_failed"
    assert job["failure"] == {"step": "intake", "reason": "unsupported"}
    assert job["verified_files"] == job["total_files"] == 2 and job["verified_bytes"] == job["total_bytes"]
    assert [(f["name"], f["kind"], f.get("reason")) for f in job["files"]] == [
        ("Beskrivning.pdf", "pdf", None),
        ("Ritningar.zip/Bilagor/Plan 1.pdf", "unread", "broken"),
        ("Ritningar.zip/El/Plan 1.dwg", "unread", "dwg"),
    ]
    assert all(not {"path", "why", "sha256", "digests", "generations"} & f.keys() for f in job["files"])
    assert not job["draft"] and not job["steps"] and "preview" not in job
    assert "failure" not in status(user, url) and "files" not in status(user, url)
    assert "Plan 1" not in str(status(viewer, "/api/projects"))
    assert user("POST", url + "/retry")[0] == 403 and seal(user, upload) == 200
    assert user("GET", url + "/review")[0] == user("POST", url + "/review/export", {"revision": "partial"})[0] == 404
    owner.execute("DELETE FROM assignments WHERE person=%s", (peer,))
    assert viewer("GET", private)[0] == 401
    _, next_url = submit_pair(user, company, "Skola")
    once(env)
    once(env)
    assert snapshot(user, next_url)[0]["state"] == "completed" and len(cloud.asked) == 8
    assert status(user, private)["files"] == job["files"]


@pytest.mark.skipif(not os.getenv("ESTIM_TEST_BROWSER"), reason="set ESTIM_TEST_BROWSER=1 to run Chromium")
def test_file_diagnosis_browser(mixed_submission, owner, site, google, environment, tmp_path):
    company, user, upload, _ = mixed_submission
    cloud, env, _ = environment
    stored, url = submit_pair(user, company, "Kontor")
    once(env)

    def interrupt(tender, run, calls):
        managed_reader.run_reader(tender, run, calls, 12)
        owner.execute("UPDATE jobs SET lease_until = now() WHERE id = %s", (calls.attempt.run,))

    with claimed(env) as (attempt, gateway, fetch):
        worker.deliver(attempt, fetch, tmp_path, interrupt, gateway)
    assert snapshot(user, url)[0]["state"] == "queued"
    key = next(k for k in cloud.bucket.objects if stored in k[1])
    generation, _ = cloud.bucket.objects[key]
    cloud.bucket.objects[key] = (generation, b"wrong bytes")
    once(env)
    finished, _ = submit_pair(user, company, "Skola")
    once(env)
    once(env)
    peer, viewer = member(owner, google, site[0], company, "viewer")
    assign(owner, company, upload["tender"], peer, "viewer")
    _, other = member(owner, google, site[0], firm(owner), "stranger")
    app = ROOT / "app"
    subprocess.run(["node_modules/.bin/vite", "build", "--outDir", tmp_path / "app"],
                   env={**os.environ, "VITE_ESTIM_API": "/"}, cwd=app, check=True, stdout=subprocess.DEVNULL)
    config = {"baseURL": user.origin, "slug": upload["tender"], "storage": stored, "finished": finished,
              "owner": user.cookie, "viewer": viewer.cookie,
              "other": other.cookie, "proof": os.getenv("ESTIM_READING_PROOF")}
    subprocess.run(["node", "e2e-live/managed-files.mjs"], cwd=app, input=json.dumps(config), text=True,
                   check=True, timeout=60)
    assert owner.execute("SELECT state, steps FROM jobs ORDER BY submitted").fetchall() == [
        ("stopped", 0), ("stopped", 8), ("completed", 8)]
    assert len(cloud.asked) == 16 and owner.execute("SELECT count(*) FROM reading_results").fetchone() == (1,)


def test_startup_refuses_missing_or_foreign_settings(environment, services):
    cloud, env, gate = environment
    for role, settings in [
        ("consumer", {}), ("consumer", env | {"PARTS_TOKEN": "models"}),
        ("consumer", env | {"DATABASE_URL": services["parts"]}),
        ("consumer", env | {"AI_GATEWAY_URL": "https://gateway.invalid"}),
        ("consumer", env | {"DATABASE_URL": "host=invalid.example"}),
        ("gateway", gate | {"ESTIM_PROVIDER": ""}), ("gateway", gate | {"ESTIM_PROVIDER": "vertex-eu"}),
        ("gateway", gate | {"LOCAL_CLOUD": "https://provider.invalid"}),
        ("gateway", gate | {"MANAGED_LIMIT_USD": "nan"}),
        ("gateway", gate | {"FILES_BUCKET": f"{PROJECT}-ai-gateway-files"}),
    ]:
        with process(role, settings, "--once") as child:
            out, err = child.communicate(timeout=10)
            assert child.returncode and not out and "Traceback" not in err
    assert not cloud.identities and not cloud.asked and not cloud.docs and not cloud.reads


def test_child_blocks_hosted_urls_dns_and_nonlocal_sockets():
    # Emit the audit events only. Even a regression in the guard cannot send packets.
    probe = """
import sys
sys.path.insert(0,sys.argv[1])
from tools.managed_service import local_only
sys.addaudithook(local_only)
for event, args in [('urllib.Request', ('https://storage.googleapis.com/',)),
                    ('socket.getaddrinfo', ('metadata.google.internal',)),
                    ('socket.connect', (None, ('192.0.2.1',443)))]:
    try:
        sys.audit(event, *args)
    except PermissionError:
        continue
    raise AssertionError(event)
"""
    subprocess.run([sys.executable, "-I", "-c", probe, ROOT], env={"PATH": os.defpath}, check=True, timeout=10)


@contextmanager
def claimed(env):
    def endpoint(service):
        return private.Endpoint(env[service + "_URL"], env[service + "_TOKEN"], env["LOCAL_CLOUD"])

    with private.database(env["DATABASE_URL"], "estim_consumer") as db:
        row = db.execute("SELECT * FROM claim_job(true)").fetchone()
        assert row
        attempt = worker.Attempt(db, *row, on_lease_loss=lambda: pytest.fail("lost lease"))
        yield attempt, private.Connection(endpoint("AI_GATEWAY"), attempt), partial(endpoint("PARTS").fetch, attempt)


def test_tender_size_and_request_groups(owner, site, google, environment, tmp_path):
    """Match the observed envelope with independent, synthetic one-page documents."""
    company = firm(owner)
    pid, user = member(owner, google, site[0], company, "groups")
    grant(owner, company, pid)
    authorize(owner, company)
    cloud, env, _ = environment
    cloud.model = fake.answer
    workbook = openpyxl.Workbook()
    sheet_data = workbook.active
    assert sheet_data
    sheet_data.append(["Post", "Antal"])
    sheet_data.append(["Uttag", 2])
    sheet = io.BytesIO()
    workbook.save(sheet)
    groups = [(20, 17158862), (20, 17158862), (13, 12121654)]
    sizes = [7973113]

    def spread(count, total):
        size, extra = divmod(total, count)
        sizes.extend([size] * (count - 1) + [size + extra])

    spread(19, groups[0][1] - sizes[0])
    for count, total in groups[1:]:
        spread(count, total)
    spread(101 - len(sizes), 55434242 - sum(sizes) - len(sheet.getvalue()))
    docs = [sized_pdf(pdf([f"Montera jordade uttag i rum {i}"]), size) for i, size in enumerate(sizes)]
    docs.append(sheet.getvalue())
    body = intent(*docs)
    for i, file in enumerate(body["files"]):
        file["path"] = f"{i:03}.pdf" if i < 101 else "sheet.xlsx"
    upload = start(user, company, body)
    for i, doc in enumerate(docs):
        for part, offset in enumerate(range(0, len(doc), CHUNK)):
            assert send(user, upload, doc[offset:offset + CHUNK], i, part) == 204
    url = submit(user, upload)
    once(env)
    checked = status(user, url)
    assert checked["verified_files"] == 102 and checked["verified_bytes"] == 55434242
    assert max(map(len, docs)) == 7973113

    def grouped(tender, run, calls):
        with intake.workers() as pool:
            data = intake.intake(tender, run, False, pool, integrated=True)
        calls.checkpoint()
        assert len(calls.allowed) == 101 and data["files"][-1]["kind"] == "xlsx"
        start = 0
        for index, (count, _) in enumerate(groups):
            pages = frozenset((f["id"], 1) for f in data["files"][start:start + count])
            parts, files = read.tender_parts(data, run, read.Choice(pages, pages), verify=True)
            question = ASK[GENERATE] | {"contents": [{"role": "user", "parts": parts}]}
            send = calls.prepare(f"group-{index}", "generate", "gemini-3.8-flash", question, files)
            if callable(send):
                assert send()
            else:
                assert index == 0 and send == saved
            start += count
            if index == 0 and interrupt:
                raise RuntimeError("replace reader")
        finish(run)

    interrupt = True
    with claimed(env) as (attempt, gateway, fetch), pytest.raises(RuntimeError, match="replace reader"):
        worker.deliver(attempt, fetch, tmp_path, grouped, gateway)
    assert not cloud.staged and len(cloud.asked) == 1
    saved, = owner.execute("SELECT answer FROM provider_steps").fetchone()
    expire(owner)
    interrupt = False
    with claimed(env) as (attempt, gateway, fetch):
        worker.deliver(attempt, fetch, tmp_path, grouped, gateway)
    assert status(user, url)["state"] == "completed"
    assert [(len(batch), sum(size for _, size, _ in batch)) for batch in cloud.seen] == groups
    assert [sha for batch in cloud.seen for _, _, sha in batch] == [hashlib.sha256(d).hexdigest() for d in docs[:53]]
    assert max(cloud.uploaded) == CHUNK and sum(cloud.uploaded) == sum(size for _, size in groups)
    assert not cloud.staged and len(cloud.asked) == 3
    assert owner.execute("SELECT count(DISTINCT receipt) FROM provider_steps").fetchone() == (3,)
    print("verified", checked["verified_files"], checked["verified_bytes"], "largest", max(sizes),
          "groups", groups, "max transfer", max(cloud.uploaded), "receipts", len(cloud.asked))


def test_fast_concurrency_waits_before_permits(submitted, owner, environment, tmp_path):
    company, *_ = submitted
    cloud, env, _ = environment
    authorize(owner, company)
    once(env)
    arrived = threading.Event()
    release = threading.Event()

    def hold(body):
        if len(cloud.asked) >= 4:
            arrived.set()
        assert release.wait(10)
        return fake.answer(body)

    cloud.model = hold
    with claimed(env) as (attempt, gateway, _), attempt.heartbeat(), ThreadPoolExecutor(8) as pool:
        calls = worker.Calls(attempt, gateway, tmp_path, tmp_path)
        jobs = [pool.submit(calls, f"list-{i}:0:1", "generate", "gemini-3.8-flash", ASK[GENERATE]) for i in range(8)]
        try:
            assert arrived.wait(8)
            assert owner.execute("SELECT used, count(*) FROM call_grants GROUP BY used").fetchall() == [(True, 4)]
            owner.execute("UPDATE call_grants SET expires = now() - interval '62 seconds'")
        finally:
            release.set()
        assert all(job.result() for job in jobs)
    assert len(cloud.asked) == 8
    assert owner.execute("SELECT count(DISTINCT receipt) FROM provider_steps").fetchone() == (8,)


def test_request_limits_precede_permit_and_payment(submitted, owner, environment, tmp_path):
    company, _, user, url, _ = submitted
    cloud, env, _ = environment
    authorize(owner, company)
    once(env)
    with claimed(env) as (attempt, gateway, fetch):
        calls = worker.Calls(attempt, gateway, tmp_path, tmp_path)
        with pytest.raises(Refused) as exc:
            calls("wide", "generate", "gemini-3.8-flash", {"text": "a" * serve.ASKED})
        assert exc.value.status == 413
        path = tmp_path / "large.pdf"
        with path.open("wb") as stream:
            stream.truncate(MAX_ATTACHMENT + 1)
        mime, sha = "application/pdf", "a" * 64
        calls.allowed[path] = (mime, sha)
        parts = [{"inline_data": {"sha256": sha, "mime_type": mime}}]
        with pytest.raises(Refused, match="attachment exceeds") as exc:
            calls.prepare("large", "generate", "gemini-3.8-flash", {"contents": [{"parts": parts}]}, {sha: path})
        assert exc.value.status == 413

        def oversized(tender, run, calls):
            # A sparse archive entry exercises the actual limit without allocating 128 MiB of padding.
            entry = run / "unzipped" / path.name
            entry.parent.mkdir()
            path.rename(entry)
            doc = dict(id="D1", name=entry.name, path=str(entry), bytes=entry.stat().st_size,
                       sha256=worker.file_hash(entry), kind="pdf", pages=[{"p": 1}])
            data = {"files": [doc]}
            (run / "intake.json").write_text(json.dumps(data))
            (run / "files.json").write_text(json.dumps(intake.file_check(data)))
            calls.checkpoint()
            pytest.fail("oversize page reached the reader")

        worker.deliver(attempt, fetch, tmp_path, oversized, gateway)
    result = status(user, url + "?preview=latest")
    assert result["state"] == "stopped"
    assert result["failure"] == {"step": "intake", "reason": "too-large", "file": "large.pdf"}
    assert not cloud.uploaded and not cloud.asked and not cloud.docs
    assert not owner.execute("SELECT FROM call_grants").fetchall()


def test_staged_generation_replaced_after_budget_hold(submitted, owner, environment):
    company, _, user, url, _ = submitted
    cloud, env, _ = environment
    authorize(owner, company)
    foreign = {}

    def replace_one():
        key = next(iter(cloud.staged))
        foreign[key] = (9999, b"unrelated generation")
        cloud.staged.update(foreign)

    cloud.before_provider = replace_one
    once(env)
    once(env)
    assert status(user, url)["state"] == "stopped"
    assert foreign and cloud.staged == foreign
    assert not cloud.asked and not owner.execute("SELECT FROM provider_steps").fetchall()
    assert not any("/holds/" in name for name in cloud.docs)
    assert not owner.execute("SELECT FROM call_grants").fetchall()
