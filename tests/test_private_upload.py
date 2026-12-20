"""Private uploads through the authenticated HTTP API and a disposable PostgreSQL cluster."""
import email.message
import hashlib
import io
import json
import os
import subprocess
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

import psycopg
import pytest
from client import Client
from standin_identity import PROJECT, TOKEN
from test_membership import RUN, assign, firm, member, replica, sign_in, tender

from api import serve, worker
from api.objects import Objects, Part
from api.reading import Refused

pytest_plugins = ("test_membership",)  # pytest loads the disposable PostgreSQL fixtures

PDF = b"%PDF-1.7 synthetic"
NAME = "Private tender"
CHUNK = 4 << 20


def describe(path, raw):
    return {"path": path, "size": len(raw), "digests": [
        hashlib.sha256(raw[i:i + CHUNK]).hexdigest() for i in range(0, len(raw), CHUNK)]}


def intent(*files):
    return {"name": NAME, "request": str(uuid.uuid4()),
            "files": [describe(f"folder/{i}.pdf", raw) for i, raw in enumerate(files)]}


def grant(db, company, person):
    suffix = uuid.uuid4().hex[:20]
    db.execute("INSERT INTO firm_buckets VALUES (%s,%s)", (company, suffix))
    db.execute("INSERT INTO tender_creators VALUES (%s,%s)", (company, person))
    db.execute("INSERT INTO reading_grants VALUES (%s,%s)", (company, person))
    db.execute("INSERT INTO worker_firms VALUES ('estim_worker',%s)", (company,))
    return suffix


def start(user, company, body):
    status, _, reply = user("POST", f"/api/firms/{company}/uploads", body)
    assert status == 201
    return json.loads(reply)


def test_only_an_explicit_creator_can_open_one_private_tender(site, owner, google, capfd):
    port, db = site
    a, b = firm(owner), firm(owner)
    pid, user = member(owner, google, port, a, "creator")
    _, admin = member(owner, google, port, a, "admin", "admin")
    body = intent(PDF)
    url = f"/api/firms/{a}/uploads"
    for client in (user, admin):
        assert client("POST", url, body)[0] == 403
    grant(owner, a, pid)
    assert user("POST", f"/api/firms/{b}/uploads", body)[0] == 403
    assert user("POST", url, body, {"X-Estim-Session": "old"})[0] == 401
    assert user("POST", url, body | {"files": []})[0] == 400
    for path in ("../other", "x//file", "/root", "x\\file", "x/.", "x\0a"):
        assert user("POST", url, body | {"files": [describe(path, PDF)]})[0] == 400
    assert user("POST", url, body | {"files": body["files"] * 2})[0] == 400
    made = start(user, a, body)
    assert start(user, a, body) == made
    assert user("POST", url, body | {"name": "changed"})[0] == 409
    slug = made["tender"]
    assert owner.execute("SELECT firm, tender::text, person, role FROM assignments").fetchall() == [
        (a, slug, pid, "owner")]
    assert made["files"][0]["accepted"] == 0
    assert json.loads(user("GET", "/api/uploads")[2])["firms"] == [str(a)]
    assert json.loads(admin("GET", "/api/uploads")[2]) == {"firms": [], "uploads": []}
    assert admin("GET", f"/api/projects/{slug}/upload")[0] == 403
    assert user("DELETE", f"/api/projects/{slug}")[0] == 403
    assert user("POST", f"/api/projects/{slug}", body)[0] == 403
    with db.pool.connection() as conn:
        for table in ("uploads", "file_versions", "manifests", "firm_buckets", "tender_creators"):
            assert conn.execute(f"SELECT * FROM {table}").fetchall() == []
    user("GET", "/api/uploads?secret=do-not-log")
    log = capfd.readouterr().err
    assert all(x not in log for x in (NAME, "do-not-log", str(a), slug, user.cookie, "folder/0.pdf"))


def base(upload):
    return f"/api/projects/{upload['tender']}"


def headers(upload, file=0, part=0):
    return {"X-Estim-Version": upload["files"][file]["version"], "X-Estim-Part": str(part)}


def send(client, upload, raw=PDF, file=0, part=0):
    return client.raw("PUT", base(upload) + "/upload", raw, headers(upload, file, part))[0]


def seal(client, upload):
    return client("POST", base(upload) + "/upload/seal", {"versions": [f["version"] for f in upload["files"]]})[0]


def read(client, upload, file=0, part=0):
    return client("GET", base(upload) + "/files", headers=headers(upload, file, part))


class Bucket:
    def __init__(self):
        self.token = TOKEN
        self.objects = {}
        self.written = []
        self.after = lambda: None

    def request(self, req, **kwargs):
        url = urllib.parse.urlsplit(req.full_url)
        assert url.scheme == "https" and url.netloc == "storage.googleapis.com"
        if req.get_header("Authorization") != "Bearer " + self.token:
            raise urllib.error.HTTPError(req.full_url, 401, "expired", email.message.Message(), None)
        query = urllib.parse.parse_qs(url.query)
        bucket, _, path = url.path.split("/storage/v1/b/")[1].partition("/o")
        if req.get_method() == "POST":
            assert url.path.startswith("/upload/") and query["uploadType"] == ["media"]
            assert query["ifGenerationMatch"] == ["0"]
            key = bucket, query["name"][0]
            if key in self.objects:
                raise urllib.error.HTTPError(req.full_url, 412, "exists", email.message.Message(), None)
            self.written.append(len(req.data))
            self.objects[key] = (100 + len(self.objects), req.data)
        else:
            assert req.get_method() == "GET"
            key = bucket, urllib.parse.unquote(path[1:])
        if key not in self.objects:
            raise urllib.error.HTTPError(req.full_url, 404, "absent", email.message.Message(), None)
        gen, raw = self.objects[key]
        self.after()
        if query.get("ifGenerationMatch", [str(gen)])[0] not in ("0", str(gen)):
            raise urllib.error.HTTPError(req.full_url, 412, "changed", email.message.Message(), None)
        meta = {"bucket": bucket, "name": key[1], "generation": str(gen), "size": str(len(raw))}
        if query.get("alt") == ["media"]:
            assert query["ifGenerationMatch"] == [str(gen)]
            return io.BytesIO(raw)
        return io.BytesIO(json.dumps(meta).encode())


@pytest.fixture
def bucket(monkeypatch):
    objects = Bucket()
    open_local = urllib.request.urlopen

    def intercept(req, *args, **kwargs):
        if getattr(req, "host", None) == "storage.googleapis.com":
            return objects.request(req, **kwargs)
        return open_local(req, *args, **kwargs)

    monkeypatch.setattr(urllib.request, "urlopen", intercept)
    monkeypatch.setattr(serve.reading, "start", lambda *args: pytest.fail("managed transfer launched a reader"))
    return objects


def test_long_transfer_refreshes_a_rejected_token_once(google, bucket, monkeypatch):
    objects = Objects(google.google())
    part = Part("a" * 20, uuid.uuid4(), uuid.uuid4(), 0, len(PDF), hashlib.sha256(PDF).hexdigest())
    assert objects.recover(part) is None
    bucket.token = "rotated"
    monkeypatch.setattr("standin_identity.TOKEN", bucket.token)
    generation = objects.write(part, PDF)
    assert bucket.written == [len(PDF)]
    bucket.token = TOKEN
    monkeypatch.setattr("standin_identity.TOKEN", TOKEN)
    assert objects.read(part, generation) == PDF
    bucket.token = "unavailable"
    before = len(google.calls)
    with pytest.raises(Refused) as refused:
        objects.read(part, generation)
    assert refused.value.status == 503 and len(google.calls) == before + 1


@pytest.fixture
def deliver(cluster, google, tmp_path):
    def once(reader=None, gateway=None):
        return worker.work(cluster + " user=estim_worker", Objects(google.google()).fetch, tmp_path, reader, gateway)
    return once


def test_resume_at_next_part_and_seal_once(cluster, site, owner, google, bucket, tmp_path, deliver):
    port, db = site
    a = firm(owner)
    pid, user = member(owner, google, port, a, "owner")
    suffix = grant(owner, a, pid)
    large = b"x" * CHUNK + PDF
    upload = start(user, a, intent(PDF, large))
    url = base(upload) + "/upload"
    assert seal(user, upload) == 409
    assert send(user, upload, PDF[:-1]) == 400
    assert send(user, upload, b"y" * len(PDF)) == 400
    assert send(user, upload, PDF, 1, 1) == 409
    assert not bucket.objects
    assert send(user, upload) == 204
    assert send(user, upload, large[:CHUNK], 1) == 204
    assert seal(user, upload) == 409
    assert read(user, upload)[0] == 403
    assert owner.execute("SELECT * FROM manifests").fetchall() == []
    # A new API instance has no in-memory state from the first two requests.
    (tmp_path / "runs").mkdir()
    with replica(cluster, tmp_path) as other:
        fresh = Client(other, user.cookie, headers=user.headers)
        resumed = json.loads(fresh("GET", url)[2])
    assert [f["accepted"] for f in resumed["files"]] == [1, 1]
    assert send(user, resumed, PDF, 1, 1) == 204
    assert {key[0] for key in bucket.objects} == {f"{PROJECT}-firm-{suffix}"}
    assert user("POST", url + "/seal", {"versions": [str(uuid.uuid4())]})[0] == 409
    owner.execute("DELETE FROM reading_grants WHERE person=%s", (pid,))
    assert seal(user, resumed) == 403 and not deliver()
    owner.execute("INSERT INTO reading_grants VALUES (%s,%s)", (a, pid))
    assert seal(user, resumed) == seal(user, resumed) == 202
    assert bucket.written == [len(PDF), CHUNK, len(PDF)]
    assert read(user, resumed)[0] == 403
    assert deliver()
    assert seal(user, resumed) == 200 and not deliver()
    assert read(user, resumed)[::2] == (200, PDF)
    assert read(user, resumed, 1, 0)[2] + read(user, resumed, 1, 1)[2] == large
    assert send(user, resumed) == 409
    assert user("POST", url + "/cancel")[0] == 409
    assert owner.execute("SELECT generations FROM manifests ORDER BY path").fetchall() == [([100],), ([101, 102],)]
    assert owner.execute("SELECT sha256 FROM manifests ORDER BY path").fetchall() == [
        (hashlib.sha256(raw).hexdigest(),) for raw in (PDF, large)]
    with pytest.raises(psycopg.errors.InsufficientPrivilege), db.request(user.cookie) as request:
        request.db.execute("UPDATE file_versions SET generations = '{}'")
    assert not (tmp_path / "projects").exists() and list((tmp_path / "runs").iterdir()) == []


def test_same_names_and_bytes_are_private_even_with_a_hash_or_stale_link(site, owner, google, bucket, deliver):
    port, db = site
    a, b = firm(owner), firm(owner)
    alice, first = member(owner, google, port, a, "alice")
    bob, second = member(owner, google, port, b, "bob")
    peer, colleague = member(owner, google, port, a, "colleague")
    grant(owner, a, alice)
    grant(owner, b, bob)
    body = intent(PDF)
    left, right = start(first, a, body), start(second, b, body)
    assert left["tender"] != right["tender"] and headers(left) != headers(right)
    for client, own, other in [(first, left, right), (second, right, left)]:
        assert send(client, other) == seal(client, other) == 403
        assert client.raw("PUT", base(own) + "/upload", PDF, headers(other))[0] == 403
        assert send(client, own) == 204
        assert seal(client, own) == 202 and deliver()
        assert read(client, own)[::2] == (200, PDF)
        assert json.loads(client("GET", "/api/uploads")[2])["uploads"][0]["tender"] == own["tender"]
    assert len({k[0] for k in bucket.objects}) == len({k[1] for k in bucket.objects}) == 2
    for stranger in (second, colleague):
        assert read(stranger, left)[0] == 403
        assert stranger("GET", base(left) + "/upload")[0] == 403
        assert stranger("POST", base(left) + "/upload/cancel")[0] == 403
    url = base(left) + "/files"
    assert Client(port, first.cookie)("GET", url, headers=headers(left))[0] == 403
    assert first("GET", url, headers=headers(right))[0] == 403
    assert first("GET", url, headers=headers(left) | {"X-Estim-Version": hashlib.sha256(PDF).hexdigest()})[0] == 403
    assert first("GET", url, headers=headers(left) | {"X-Estim-Session": "old"})[0] == 401
    with db.request(second.cookie) as scoped:
        assert scoped.db.execute("SELECT firm FROM manifests").fetchall() == [(b,)]
    assign(owner, a, left["tender"], peer, "viewer")
    assert read(colleague, left)[::2] == (200, PDF)
    def revoke():
        owner.execute("DELETE FROM assignments WHERE person=%s", (peer,))
    bucket.after = revoke
    code, _, data = read(colleague, left)
    assert code == 403 and PDF not in data
    assert read(colleague, left)[0] == 401


@pytest.mark.parametrize("when", ["put", "seal"])
def test_revoked_during_storage_cannot_finish_even_after_readmission(site, owner, google, bucket, when, deliver):
    port, _ = site
    a = firm(owner)
    pid, user = member(owner, google, port, a, "revoked")
    grant(owner, a, pid)
    upload = start(user, a, intent(PDF))
    if when == "seal":
        assert send(user, upload) == 204

    def revoke():
        owner.execute("DELETE FROM memberships WHERE person = %s", (pid,))

    bucket.after = revoke
    if when == "put":
        assert send(user, upload) == 403
    else:
        assert seal(user, upload) == 202 and deliver()
    assert seal(user, upload) == 401
    owner.execute("INSERT INTO memberships VALUES (%s, %s, 'member')", (a, pid))
    assign(owner, a, upload["tender"], pid, "owner")
    owner.execute("INSERT INTO tender_creators VALUES (%s, %s)", (a, pid))
    owner.execute("INSERT INTO reading_grants VALUES (%s, %s)", (a, pid))
    person = google.account("revoked@example.test")
    code, fresh = sign_in(port, {"email": person["email"], "password": person["password"]})
    assert code == 200 and seal(fresh, upload) == 403
    assert owner.execute("SELECT state FROM uploads").fetchone() == ("cancelled",)
    assert owner.execute("SELECT * FROM manifests").fetchall() == []


def test_cancel_and_expiry_leave_no_manifest(site, owner, google, bucket):
    port, _ = site
    a = firm(owner)
    pid, user = member(owner, google, port, a, "cancel")
    grant(owner, a, pid)
    upload = start(user, a, intent(PDF))
    assert send(user, upload) == 204
    assert user("POST", base(upload) + "/upload/cancel")[0] == 204
    assert seal(user, upload) == send(user, upload) == 403
    expired = start(user, a, intent(PDF))
    owner.execute("UPDATE uploads SET expires = now()")
    assert send(user, expired) == seal(user, expired) == 403
    assert json.loads(user("GET", "/api/uploads")[2])["uploads"] == []
    assert owner.execute("SELECT * FROM manifests").fetchall() == []


@pytest.mark.parametrize("change", ["generation", "size", "digest"])
def test_changed_object_is_never_sealed(site, owner, google, bucket, deliver, change):
    port, _ = site
    company = firm(owner)
    pid, user = member(owner, google, port, company, "changed")
    grant(owner, company, pid)
    upload = start(user, company, intent(PDF))
    assert send(user, upload) == 204 and seal(user, upload) == 202
    bucket.objects[next(iter(bucket.objects))] = {
        "generation": (101, PDF), "size": (100, PDF[:-1]), "digest": (100, b"y" * len(PDF))
    }[change]
    assert deliver() and not deliver()
    assert owner.execute("SELECT state, reason FROM jobs").fetchone() == ("stopped", "invalid_input")
    assert not owner.execute("SELECT FROM manifests").fetchall()


def browser(tmp_path, user, **settings):
    if not os.getenv("ESTIM_TEST_BROWSER"):
        pytest.skip("set ESTIM_TEST_BROWSER=1 to run Chromium on the local fixtures")
    app = Path(__file__).resolve().parents[1] / "app"
    subprocess.run(["node_modules/.bin/vite", "build", "--outDir", tmp_path / "app"],
                   env={**os.environ, "VITE_ESTIM_API": "/"}, cwd=app, check=True, stdout=subprocess.DEVNULL)
    subprocess.run(["node", "e2e-live/private-upload.mjs"], cwd=app, check=True, timeout=60, text=True,
                   input=json.dumps({"baseURL": user.origin, "cookie": user.cookie, **settings}))


def test_private_upload_browser_recovers_accepted_bytes(site, owner, google, bucket, tmp_path, deliver):
    port, _ = site
    a = firm(owner)
    pid, user = member(owner, google, port, a, "browser")
    grant(owner, a, pid)
    b = firm(owner)
    owner.execute("INSERT INTO memberships VALUES (%s,%s,'member')", (b, pid))
    grant(owner, b, pid)
    browser(tmp_path, user, a=str(a), b=str(b))
    assert owner.execute("SELECT firm FROM uploads").fetchall() == [(b,)]
    assert bucket.written == [len(PDF), CHUNK, 3]
    assert owner.execute("SELECT state FROM jobs").fetchone() == ("pending_verification",)
    assert deliver()
    assert owner.execute("SELECT count(*) FROM manifests").fetchone() == (2,)


def test_private_submit_from_another_desktop(site, owner, google, bucket, tmp_path, deliver):
    port, _ = site
    company = firm(owner)
    pid, user = member(owner, google, port, company, "desktop")
    grant(owner, company, pid)
    cancelled = start(user, company, intent(PDF))
    assert send(user, cancelled) == 204
    first = bytes(CHUNK)
    upload = start(user, company, intent(PDF, first + PDF))
    assert send(user, upload) == send(user, upload, first, 1) == 204

    def disconnect():
        raise OSError("lost final storage response")

    bucket.after = disconnect
    assert send(user, upload, PDF, 1, 1) == 503
    bucket.after = lambda: None
    assert seal(user, upload) == 409
    person = google.account("desktop@example.test")
    code, fresh = sign_in(port, {"email": person["email"], "password": person["password"]})
    assert code == 200 and fresh.cookie != user.cookie
    browser(tmp_path, fresh, tender=upload["tender"], cancelled=cancelled["tender"])
    assert bucket.written == [len(PDF), len(PDF), CHUNK, len(PDF)]
    assert owner.execute("SELECT tender::text, state FROM jobs").fetchall() == [
        (upload["tender"], "pending_verification")]
    assert deliver() and not deliver()
    assert owner.execute("SELECT count(*) FROM manifests").fetchone() == (2,)


@pytest.mark.parametrize("when", ["put", "seal"])
@pytest.mark.parametrize("site", [2], indirect=True)
def test_cancel_while_storage_is_busy_blocks_the_inflight_request(site, owner, google, bucket, when, deliver):
    port, _ = site
    a = firm(owner)
    pid, user = member(owner, google, port, a, "cancel")
    grant(owner, a, pid)
    upload = start(user, a, intent(PDF))
    if when == "seal":
        assert send(user, upload) == 204

    def cancel():
        assert user("POST", base(upload) + "/upload/cancel")[0] == 204

    bucket.after = cancel
    if when == "put":
        assert send(user, upload) == 409
    else:
        assert seal(user, upload) == 202 and deliver()
    assert owner.execute("SELECT state FROM uploads").fetchone() == ("cancelled",)
    assert owner.execute("SELECT * FROM manifests").fetchall() == []


def test_managed_files_cannot_follow_a_link_to_another_tender(site, owner, google, tmp_path):
    port, _ = site
    a, b = firm(owner), firm(owner)
    one, two = tender(owner, tmp_path, a), tender(owner, tmp_path, b)
    pid, user = member(owner, google, port, a, "reader")
    assign(owner, a, one, pid)
    here, other = (tmp_path / "runs" / t / RUN for t in (one, two))
    (other / "b/labels.json").write_text('{"private": 1}')
    (here / "b").rename(here / "assets")
    (here / "b").symlink_to(other / "b")
    assert user("GET", f"/b/{one}/labels.json")[0] == 403
    assert user("GET", f"/api/projects/{one}/labels")[0] == 403
    assert user("POST", f"/api/projects/{one}/runs/{RUN}/retry")[0] == 403


def test_storage_response_lost_before_database_receipt_recovers_without_overwrite(
        site, owner, google, bucket, capfd, deliver):
    port, _ = site
    a = firm(owner)
    pid, user = member(owner, google, port, a, "interrupted")
    grant(owner, a, pid)
    upload = start(user, a, intent(PDF))

    def lost():
        raise OSError("sensitive https://storage.invalid/?token=test-secret")

    bucket.after = lost
    assert send(user, upload) == 503
    assert seal(user, upload) == 409
    bucket.after = lambda: None
    code, _, data = user("POST", base(upload) + "/upload/resume")
    assert code == 200 and json.loads(data)["files"][0]["accepted"] == 1
    assert seal(user, upload) == 202 and deliver()
    assert bucket.written == [len(PDF)]
    log = capfd.readouterr().err
    assert all(value not in log for value in ("test-secret", "sensitive", NAME, TOKEN, "https://", "originals/"))


def test_pending_list_does_not_follow_another_tenders_events(site, owner, google, tmp_path):
    port, _ = site
    a, b = firm(owner), firm(owner)
    one, two = tender(owner, tmp_path, a, finished=False), tender(owner, tmp_path, b)
    pid, user = member(owner, google, port, a, "viewer")
    assign(owner, a, one, pid, "viewer")
    here, other = (tmp_path / "runs" / t / RUN / "events.jsonl" for t in (one, two))
    other.write_text('{"step":"run","event":"end","reason":"private-source"}\n')
    here.symlink_to(other)
    assert user("GET", "/api/projects")[::2] == (200, b"[]")
    assert user("GET", f"/api/projects/{one}/runs/{RUN}")[0] == 403


@pytest.mark.parametrize("site", [2], indirect=True)
@pytest.mark.parametrize("during", ["cancel", "revoke", "expire", "seal"])
def test_seal_rechecks_access_before_the_next_part(site, owner, google, bucket, during, deliver):
    port, _ = site
    a = firm(owner)
    pid, user = member(owner, google, port, a, "owner")
    grant(owner, a, pid)
    first = b"x" * CHUNK
    upload = start(user, a, intent(first + PDF))
    assert send(user, upload, first) == send(user, upload, PDF, part=1) == 204
    reads = 0

    def during_read():
        nonlocal reads
        reads += 1
        if reads != 1:
            return
        if during == "cancel":
            assert user("POST", base(upload) + "/upload/cancel")[0] == 204
        elif during == "revoke":
            owner.execute("DELETE FROM assignments WHERE person=%s", (pid,))
        elif during == "expire":
            owner.execute("UPDATE uploads SET expires = now()")
        else:
            assert seal(user, upload) == 202

    bucket.after = during_read
    assert seal(user, upload) == 202 and deliver()
    assert reads == (2 if during == "seal" else 1)
    assert owner.execute("SELECT count(*) FROM manifests").fetchone() == (int(during == "seal"),)


def test_max_upload_submission_never_reads_objects_in_the_request(site, owner, google, bucket, deliver):
    port, _ = site
    company = firm(owner)
    pid, user = member(owner, google, port, company, "large")
    suffix = grant(owner, company, pid)
    part = bytes(CHUNK)
    body = intent(part)
    body["files"][0]["size"] *= 1024
    body["files"][0]["digests"] *= 1024
    upload = start(user, company, body)
    version = upload["files"][0]["version"]
    owner.execute("UPDATE file_versions SET generations = array_fill(1::bigint, ARRAY[1024])")
    for i in range(1024):
        bucket.objects[f"{PROJECT}-firm-{suffix}", f"originals/{upload['tender']}/{version}/{i}"] = (1, part)
    reads = 0

    def count():
        nonlocal reads
        reads += 1

    bucket.after = count
    code = seal(user, upload)
    assert reads == 0
    assert code == 202
    assert not owner.execute("SELECT FROM manifests").fetchall()
    assert deliver() and reads == 1024
    assert owner.execute("SELECT state, verified_bytes FROM jobs").fetchone() == ("queued", 4 << 30)


def test_lost_upload_receipt_rechecks_access_between_metadata_and_media(site, owner, google, bucket):
    company = firm(owner)
    pid, user = member(owner, google, site[0], company, "resume")
    grant(owner, company, pid)
    upload = start(user, company, intent(PDF))
    assert send(user, upload) == 204
    owner.execute("UPDATE file_versions SET generations = '{}'")
    calls = []

    def revoke():
        calls.append(1)
        owner.execute("DELETE FROM tender_creators WHERE person = %s", (pid,))

    bucket.after = revoke
    assert user("POST", base(upload) + "/upload/resume")[0] == 403
    assert len(calls) == 1
    owner.execute("INSERT INTO tender_creators VALUES (%s,%s)", (company, pid))
    assert seal(user, upload) == 403
