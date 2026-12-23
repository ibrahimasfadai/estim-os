"""Private service roles, authenticated loopback requests and disposable PostgreSQL."""
import collections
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
import uuid
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from typing import Any, LiteralString, cast

import openpyxl
import psycopg
import pytest
from client import Client
from reader import pdf
from standin_identity import PROJECT, TOKEN
from test_membership import UPGRADE, firm, member, replica

from ai_gateway import fake, serve
from ai_gateway.fake import invented as answer
from ai_gateway.fake import model_step
from ai_gateway.fake import outline as outline  # tests/test_repairs.py takes these three from here
from ai_gateway.fake import ref as ref
from ai_gateway.fake import reply as reply
from api import reading, worker
from api.review import excel, named, purchases, replay, takes
from tools import monitoring

pytest_plugins = ("test_membership",)  # pytest loads the disposable PostgreSQL fixtures
ROOT = Path(__file__).resolve().parents[1]
ENTRY = ROOT / "tools/managed_service.py"
NAME = "Private tender"
CHUNK = 4 << 20
NOTE = "Villkor arbetet i hus ett"
DWG = b"AC1032 invented drawing"


@pytest.fixture
def services(owner, cluster):
    if not UPGRADE:    # an upgraded schema holds its services already
        owner.execute(cast(LiteralString, (ROOT / "deploy/managed/services.sql").read_text()))
    return {name: cluster + " user=estim_" + name for name in ("parts", "gateway", "consumer")}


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


def start(user, company, body):
    status, _, reply = user("POST", f"/api/firms/{company}/uploads", body)
    assert status == 201
    return json.loads(reply)


def base(upload):
    return f"/api/projects/{upload['tender']}"


def send(client, upload, raw, file=0, part=0):
    headers = {"X-Estim-Version": upload["files"][file]["version"], "X-Estim-Part": str(part)}
    return client.raw("PUT", base(upload) + "/upload", raw, headers)[0]


def submit(user, upload):
    versions = [f["version"] for f in upload["files"]]
    status, _, reply = user("POST", base(upload) + "/upload/seal", {"versions": versions})
    assert status == 202
    job = json.loads(reply)
    assert job["tender"] == upload["tender"] and job["state"] == "pending_verification"
    return base(upload) + "/runs/" + job["run_id"]


def uploaded(user, company, files):
    """Send a small tender of {path: bytes}, in path order, and submit it."""
    upload = start(user, company, {"name": NAME, "request": str(uuid.uuid4()),
                                   "files": [describe(*file) for file in files.items()]})
    for i, raw in enumerate(files.values()):
        assert send(user, upload, raw, i) == 204
    return submit(user, upload)


def status(user, url):
    code, _, data = user("GET", url)
    assert code == 200
    return json.loads(data)


def expire(owner):
    owner.execute("UPDATE jobs SET lease_until = clock_timestamp() - interval '1 second'")


@pytest.fixture
def bucket(monkeypatch):
    objects = fake.Bucket(TOKEN)
    open_local = urllib.request.urlopen

    def intercept(req, *args, **kwargs):
        if getattr(req, "host", None) == "storage.googleapis.com":
            assert req.type == "https"
            return objects.urlopen(req)
        return open_local(req, *args, **kwargs)

    monkeypatch.setattr(urllib.request, "urlopen", intercept)
    return objects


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
    docs = [pdf([f"Installera {i} uttag", "Angebud", "Pris kr"]) for i in (1, 2)]
    if sizes := getattr(request, "param", None):
        docs = [sized_pdf(doc, size) for doc, size in zip(docs, sizes, strict=True)]
    upload = start(user, company, intent(*docs))
    for i, data in enumerate(docs):
        for part, offset in enumerate(range(0, len(data), CHUNK)):
            assert send(user, upload, data[offset:offset + CHUNK], i, part) == 204
    return company, pid, user, submit(user, upload), docs


def snapshot(user, url, pages=2):
    s = status(user, url)
    assert s["processed"] == s["total"] == sum(s["read"].values()) == pages
    assert s["read"] == {f["name"]: f["pages"] for f in s["files"]}
    assert s["total_files"] == len(s["files"]) == 2
    assert s["verified_bytes"] == s["total_bytes"] == sum(f["bytes"] for f in s["files"])
    assert not {"hours", "bundle", "report", "preview", "draft", "timeline"} & s.keys()
    return s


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
def environment(services, owner, bucket, tmp_path):
    if "MUTANT_UNDER_TEST" in os.environ:    # with these the job faults often runs into its 20 minutes
        pytest.skip("mutmut does not run the tests that start a worker")
    cloud = fake.Private(bucket, PROJECT)
    server = fake.server(cloud, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        local = f"http://127.0.0.1:{server.server_port}"
        env = dict(PATH=os.defpath, TMPDIR=str(tmp_path), ESTIM_SERVICES="loopback", PORT="0",
                   GOOGLE_CLOUD_PROJECT=PROJECT, LOCAL_CLOUD=local)
        gate = dict(env, ESTIM_PROVIDER="standin", AI_GATEWAY_TOKEN="models", K_SERVICE="ai-gateway-dev",
                    FIRESTORE_DATABASE="ai-gateway-dev", FILES_BUCKET=f"{PROJECT}-staging", VERTEX_LOCATION="eu",
                    DAY_LIMIT_USD="12", MONTH_LIMIT_USD="12", MANAGED_LIMIT_USD="12", DATABASE_URL=services["gateway"])
        broker = dict(env, PARTS_TOKEN="storage", LOCAL_STORAGE=local, DATABASE_URL=services["parts"])
        with process("gateway", gate) as g, process("parts", broker) as b:
            worker = dict(env, PARTS_TOKEN="storage", PARTS_URL=ready(b), AI_GATEWAY_TOKEN="models",
                          AI_GATEWAY_URL=ready(g), MANAGED_LIMIT_USD="12", DATABASE_URL=services["consumer"])
            yield cloud, worker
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
    cloud, env = environment
    authorize(owner, company)
    checked = []

    def observe(body):
        named = {"frame": "facts", "review": "build"}.get(model_step(body))
        if named:
            wait_for(lambda: status(user, url)["step"] == named)
            checked.append(snapshot(user, url)["state"])
        return answer(body)

    cloud.model = observe
    once(env)
    assert status(user, url)["state"] == "queued"
    once(env)
    current = snapshot(user, url)
    assert current["state"] == "completed", (current, len(cloud.asked))
    assert checked == ["reading", "reading"] and current["steps"] == len(cloud.asked) == 8
    assert {env["AI_GATEWAY_URL"], env["PARTS_URL"]} == set(cloud.identities)
    expected = [(len(doc), hashlib.sha256(doc).hexdigest()) for doc in docs]
    assert [(size, sha) for _, size, sha in cloud.seen[0]] == expected
    before = len(cloud.seen)
    assert not cloud.staged and max(cloud.uploaded) == CHUNK
    ledger, = owner.execute("SELECT ledger FROM reading_results").fetchone()
    assert {e["experiment"] for e in ledger if e["event"] == "experiment"} == {serve.MANAGED}
    second = firm(owner)
    pid, other = member(owner, google, site[0], second, "second")
    grant(owner, second, pid)
    authorize(owner, second)
    upload = start(other, second, intent(*docs))
    for i, data in enumerate(docs):
        for part, offset in enumerate(range(0, len(data), CHUNK)):
            assert send(other, upload, data[offset:offset + CHUNK], i, part) == 204
    second_url = submit(other, upload)
    assert listed(other) == {upload["tender"]: (NAME, None)}
    owner.execute("DELETE FROM tender_creators WHERE person=%s", (pid,))
    assert other("POST", f"/api/firms/{second}/uploads", intent(b"new"))[0] == 403
    cloud.model = answer
    with process("consumer", env):
        wait_for(lambda: status(other, second_url)["state"] == "completed")
    final = snapshot(other, second_url)
    assert final["steps"] == 8 and len(cloud.asked) == 16
    assert listed(other) == {upload["tender"]: ("Husen", None)}
    assert other("GET", url)[0] == user("GET", second_url)[0] == 403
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
        for account, own, foreign in ((user, url, second_url), (other, second_url, url)):
            fresh = Client(port, account.cookie, headers=account.headers)
            assert [p["id"] for p in status(fresh, "/api/projects")] == [own.split("/")[3]]
            assert snapshot(fresh, own)["state"] == "completed"
            assert status(fresh, own + "/review")["sources"]
            assert fresh("GET", foreign)[0] == 403
    assert not list(empty.iterdir())


def test_an_estimate_whose_second_build_differs_is_shown_and_the_log_names_the_file(submitted, owner, environment,
                                                                                    tmp_path, monkeypatch):
    company, _, user, url, _ = submitted
    cloud, env = environment
    cloud.model = answer
    authorize(owner, company)
    once(env)
    tools = tmp_path / "code/tools"    # this code with a reader whose second build makes other sources
    tools.mkdir(parents=True)
    for folder in ("ai_gateway", "api", "pipeline"):
        (tools.parent / folder).symlink_to(ROOT / folder)
    (tools / ENTRY.name).write_bytes(ENTRY.read_bytes())
    (tools / "managed_reader.py").write_text((ROOT / "tools/managed_reader.py").read_text() + """
from pipeline import run
made = run.rebuild
run.rebuild = lambda folder: made(folder) | {"sources.json": b"Villkor"}
""")
    monkeypatch.setattr(sys.modules[__name__], "ENTRY", tools / ENTRY.name)
    with process("consumer", env, "--once") as child:
        out, err = child.communicate(timeout=25)
    assert snapshot(user, url)["state"] == "completed" and status(user, url + "/review")["posts"]
    assert (child.returncode, out) == (0, "")
    assert err == f"reading {url.split('/')[-1]}: the second build differs: sources.json\n"


def listed(client):
    return {p["id"]: (p["name"], p.get("upload")) for p in status(client, "/api/projects")}


def test_an_unsent_upload_is_listed_to_its_creator_until_it_expires(owner, site, google):
    company = firm(owner)
    pid, user = member(owner, google, site[0], company, "creator")
    other, colleague = member(owner, google, site[0], company, "colleague")
    assert [f["upload"] for f in status(user, "/api/me")["firms"]] == [False]
    grant(owner, company, pid)
    assert [f["upload"] for f in status(user, "/api/me")["firms"]] == [True]
    assert [f["upload"] for f in status(colleague, "/api/me")["firms"]] == [False]
    upload = start(user, company, intent(b"%PDF-1.4"))
    assert listed(user) == {upload["tender"]: (NAME, "open")}
    owner.execute("INSERT INTO assignments VALUES (%s,%s,%s,'editor')", (company, upload["tender"], other))
    assert listed(colleague) == {}
    owner.execute("UPDATE uploads SET expires = now() - interval '1 second'")
    assert listed(user) == {}


def test_a_file_name_that_leaves_the_tender_or_takes_anothers_place_is_refused_and_makes_no_tender(owner, site, google):
    company = firm(owner)
    pid, user = member(owner, google, site[0], company, "creator")
    grant(owner, company, pid)
    for names in (["../ute.pdf"], ["/tmp/ute.pdf"], ["a/../../ute.pdf"], ["a/./ute.pdf"], ["a//ute.pdf"], [".."],
                  ["a\\ute.pdf"], ["a\0.pdf"], [""], ["a.pdf", "a.pdf"], ["a", "a/ute.pdf"]):
        made = {"name": NAME, "request": str(uuid.uuid4()), "files": [describe(name, b"%PDF") for name in names]}
        assert user("POST", f"/api/firms/{company}/uploads", made)[0] == 400, names
    assert owner.execute("SELECT count(*) FROM tenders").fetchone() == (0,)


def test_only_the_owner_deletes_a_tender_and_then_no_row_and_no_file_of_it_is_left(owner, site, google, bucket,
                                                                                 environment, monkeypatch):
    cloud, env = environment
    ours, theirs = firm(owner), firm(owner)
    pid, user = member(owner, google, site[0], ours, "owner")
    editor, colleague = member(owner, google, site[0], ours, "colleague", "admin")
    other, outsider = member(owner, google, site[0], theirs, "outsider")
    for company, person in ((ours, pid), (theirs, other)):
        grant(owner, company, person)
        authorize(owner, company)
    doc, more = (pdf([f"Installera {n} uttag", "Angebud", "Pris kr"]) for n in (1, 2))
    url, foreign = (uploaded(who, company, {"a.pdf": doc, "b.pdf": more})
                    for who, company in ((user, ours), (outsider, theirs)))
    tender = url.split("/runs/")[0]
    owner.execute("INSERT INTO assignments VALUES (%s,%s,%s,'editor')", (ours, tender.split("/")[-1], editor))

    def left(at):
        """The rows that name the tender or its reading, by table, and its files."""
        ids = [f"%{at.split('/')[i]}%" for i in (3, 5)]
        tables = [name for name, in owner.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'estim'")]
        rows = {name: sorted(row for row, in owner.execute(cast(LiteralString, f"SELECT t::text FROM {name} t"
                                                                " WHERE t::text LIKE ANY(%s)"), (ids,)))
                for name in tables}
        return {k: v for k, v in rows.items() if v}, sorted(name for _, name in bucket.objects if ids[0][1:-1] in name)

    during = []

    def ask(body):
        if not during:
            during.append(user("DELETE", tender)[0])
        return answer(body)

    cloud.model = ask
    assert user("DELETE", tender)[0] == 409    # it waits for its file check
    for _ in range(4):    # each tender's file check and its reading
        once(env)
    assert status(user, url)["state"] == status(outsider, foreign)["state"] == "completed" and during == [409]
    assert user("POST", tender + "/status", {"status": "won"})[0] == 200
    owner.execute("INSERT INTO operator_audit (firm, tender, person, action, allowed)"
                  " SELECT firm, tender, person, 'inspect', true FROM uploads")
    owner.execute("INSERT INTO reading_cuts SELECT firm, id, 'a.pdf', '%PDF' FROM jobs")
    whole, untouched = left(url), left(foreign)
    assert whole[0].keys() >= {"tenders", "assignments", "uploads", "file_versions", "jobs", "job_attempts",
                               "provider_steps", "reading_pages", "reading_cuts", "reading_results", "bid_status",
                               "operator_audit"} and len(whole[1]) == 2

    assert [p["removable"] for who in (user, colleague) for p in status(who, "/api/projects")] == [True, False]
    assert colleague("DELETE", tender)[0] == outsider("DELETE", tender)[0] == 403
    assert left(url) == whole

    # The bucket refuses the second file: the tender stays whole in the list, and the next delete finishes it.
    handle, stuck = bucket.handle, urllib.parse.quote(whole[1][1], safe="")
    with monkeypatch.context() as broken:
        broken.setattr(bucket, "handle", lambda method, at, body: (503, b"") if method == "DELETE" and stuck in at
                       else handle(method, at, body))
        assert user("DELETE", tender)[0] == 503
    rows, files = left(url)
    assert rows == whole[0] and whole[1][1] in files and user("GET", url)[0] == 200
    assert user("DELETE", tender)[0] == 204
    rows, files = left(url)
    assert rows.keys() == {"recovery_exclusions"} and not files
    assert user("GET", tender)[0] == user("DELETE", tender)[0] == 403 and status(user, "/api/projects") == []
    assert left(foreign) == untouched and status(colleague, "/api/projects") == []

    unsent = start(user, ours, intent(doc, b"%PDF never sent"))
    assert send(user, unsent, doc) == 204
    at = f"{base(unsent)}/runs/{unsent['files'][0]['version']}"
    assert len(left(at)[1]) == 1 and user("DELETE", base(unsent))[0] == 204
    rows, files = left(at)
    assert rows.keys() == {"recovery_exclusions"} and not files


def wait_for(predicate):
    deadline = time.monotonic() + 15
    while not predicate():
        assert time.monotonic() < deadline
        time.sleep(0.05)


def test_replace_worker_after_dispatch(submitted, owner, environment):
    company, _, user, url, _ = submitted
    cloud, env = environment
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
            wait_for(lambda: status(user, url)["step"] == "facts")
            consumer.terminate()
            assert consumer.wait(timeout=5) == 0
    finally:
        finish.set()
    wait_for(lambda: owner.execute("SELECT count(*) FROM provider_steps WHERE receipt IS NULL").fetchone() == (0,))
    assert not list(Path(env["TMPDIR"]).glob("estim-*"))
    expire(owner)
    once(env)
    result = snapshot(user, url)
    assert result["state"] == "completed" and result["steps"] == len(cloud.asked) == 8
    assert owner.execute("SELECT count(*) FROM job_attempts").fetchone() == (3,)
    assert owner.execute("SELECT count(*) FROM reading_results").fetchone() == (1,)



def refused(code=429):
    return code, {"error": {"code": code, "status": "RESOURCE_EXHAUSTED" if code == 429 else "UNAVAILABLE"}}


def holds(cloud):
    return [name for name in cloud.docs if "/documents/holds/" in name]


def tries(owner, step):
    return owner.execute("SELECT retry, status, usd > 0, answer IS NOT NULL, receipt IS NOT NULL FROM provider_steps"
                         " WHERE step LIKE %s ORDER BY retry", (step + ":%",)).fetchall()


def test_a_step_google_refuses_three_times_waits_and_the_reading_completes(submitted, owner, environment):
    company, _, user, url, _ = submitted
    cloud, env = environment
    authorize(owner, company)
    once(env)
    asked, held, answered, refused_once = collections.Counter(), [], threading.Event(), threading.Event()

    def busy(body):
        step = model_step(body)
        asked[step] += 1
        if step == "frame":
            held.append(len(holds(cloud)))
            if asked[step] <= 3:
                return refused()
        if step == "posts-1" and not answered.is_set():
            refused_once.set()
            return refused()
        if step == "posts-2":
            # Answer only once posts-1 waits: the other steps go on while one step waits.
            assert refused_once.wait(10)
            answered.set()
        return answer(body)

    cloud.model = busy
    states = []
    with process("consumer", dict(env, ESTIM_FIRST_WAIT="0.2")):
        while (state := status(user, url))["state"] != "completed":
            assert state["state"] in ("queued", "reading"), state
            if 1 <= asked["frame"] <= 3:
                states.append(state["state"])
            time.sleep(0.05)
    assert set(states) == {"reading"}
    assert snapshot(user, url)["steps"] == 8 and asked["frame"] == 4 and asked["posts-1"] >= 2
    refusal = (429, False, False, True)
    assert tries(owner, "frame") == [(0, *refusal), (1, *refusal), (2, *refusal), (3, 200, True, True, True)]
    # Each try held room only while Google had it, and each step was paid once.
    assert held == [1, 1, 1, 1] and not holds(cloud)
    assert owner.execute("SELECT DISTINCT count(*) FILTER (WHERE usd > 0) FROM provider_steps GROUP BY step"
                         ).fetchall() == [(1,)]
    receiver = monitoring.MemoryReceiver()
    assert monitoring.rehearse(owner, receiver, job=uuid.UUID(url.rsplit("/", 1)[1])) == 1
    retried = receiver.payloads[0].count(b'"langfuse.observation.metadata.retry"')
    assert retried == 3 + asked["posts-1"] - 1


@pytest.mark.parametrize("code", [429, 503])
def test_a_step_refused_eight_times_stops_the_reading_as_one_refused_twice_did(submitted, owner, environment, code):
    company, _, user, url, _ = submitted
    cloud, env = environment
    authorize(owner, company)
    asked = collections.Counter()

    def busy(body):
        asked[model_step(body)] += 1
        return refused(code) if model_step(body) == "frame" else answer(body)

    cloud.model = busy
    env = dict(env, ESTIM_FIRST_WAIT="0.01")
    once(env)
    once(env)
    state = status(user, url)
    assert state["state"] == "stopped" and state["failure"] == {"step": "frame", "section": None,
                                                                "reason": "provider_refused"}, state
    assert asked["frame"] == 8
    assert tries(owner, "frame") == [(n, code, False, False, True) for n in range(8)]
    assert not holds(cloud)


def test_what_the_worker_takes_from_a_readers_log_is_whole_lines_and_never_why_a_step_failed(tmp_path):
    """The reader writes the log while the worker reads it, and why can hold Google's whole answer."""
    log = tmp_path / "events.jsonl"
    log.write_text('{"step": "frame", "event": "start"}\n{"step": "review", "ev')
    assert reading.step(tmp_path) == "facts"
    log.write_text('{"step": "review", "event": "start"}\n'
                   + json.dumps({"step": "review", "event": "fail", "reason": "provider",
                                 "why": "Quota exceeded for project 111122223333."}) + "\n")
    assert reading.step(tmp_path) == "build"
    assert reading.failure(tmp_path) == {"step": "review", "section": None, "reason": "provider"}
    assert not [e for e in reading.events(tmp_path) if "why" in e]



def test_what_the_worker_takes_of_a_group_is_its_progress_and_the_pages_it_cites(tmp_path):
    (tmp_path / "b/pages").mkdir(parents=True)
    for name in ("D1-1", "D1-2", "D1-3"):
        (tmp_path / f"b/pages/{name}.webp").write_bytes(name.encode())
    told = {"group": 1, "processed": 3, "total": 4, "read": {"1.pdf": 3},
            "docs": [{"id": "D1", "name": "1", "printed": False}]}

    def taken(**more):
        (tmp_path / "preview.json").write_text(json.dumps(told | {"pages": [["D1", 1], ["D1", 2]]} | more))
        return reading.checkpoint(tmp_path, {"D1-1.webp"})

    assert taken() == (None, told, {"D1-2.webp": b"D1-2"})
    for wrong in ({"rows": [NOTE]}, {"pages": [["D2", 1]]}, {"processed": 5}):
        with pytest.raises(ValueError, match="invalid preview"):
            taken(**wrong)


def test_a_tender_no_file_of_which_can_be_read_stops_before_any_request_and_lists_its_files(owner, site, google,
                                                                                               environment):
    cloud, env = environment
    company = firm(owner)
    pid, user = member(owner, google, site[0], company, "drawings")
    grant(owner, company, pid)
    authorize(owner, company)
    url = uploaded(user, company, {"Plan 1.dwg": DWG + b" 1", "Plan 2.dwg": DWG + b" 2"})
    once(env)
    once(env)
    state = status(user, url)
    assert state["state"] == "stopped" and state["failure"] == {"reason": "unsupported", "step": "intake"}, state
    assert [(f["name"], f["kind"], f["reason"]) for f in state["files"]] == [
        ("Plan 1.dwg", "unread", "dwg"), ("Plan 2.dwg", "unread", "dwg")]
    assert not cloud.asked and state["steps"] == 0 and not state["resumable"]


def rejected(*steps):
    """The model's answers, but our own check refuses every answer to a step whose name starts with one of steps."""
    def wrong(body):
        code, out = answer(body)
        if model_step(body).startswith(steps):
            out["candidates"][0]["content"]["parts"][0]["text"] = "{}"
        return code, out
    return wrong


def test_an_answer_rejected_twice_keeps_the_checks_words_on_the_server_only(submitted, owner, environment):
    """The reading goes on without section 2, and its failure names the step that stopped it, not the section."""
    company, _, user, url, _ = submitted
    cloud, env = environment
    authorize(owner, company)

    def wrong(body):
        if model_step(body) == "review":
            wait_for(lambda: len(tries(owner, "posts-2")) == 2)
        return rejected("posts-2", "review")(body)

    cloud.model = wrong
    once(env)
    once(env)
    state = status(user, url)
    shown = {"step": "review", "section": None, "reason": "incomplete"}
    assert state["state"] == "stopped" and state["failure"] == shown, state
    assert owner.execute("SELECT failure FROM jobs").fetchone() == ({**shown, "error": "wrong object fields"},)


@pytest.mark.parametrize("step", ["frame", "posts-"])
def test_a_reading_that_counted_nothing_keeps_its_requirements_and_has_no_file(submitted, owner, environment, step):
    company, _, user, url, _ = submitted
    cloud, env = environment
    authorize(owner, company)
    cloud.model = rejected(step)
    once(env)
    once(env)
    assert status(user, url)["state"] == "completed", status(user, url)
    result = json.loads(user("GET", url + "/review")[2])
    assert not any(p["included"] for p in result["posts"])
    assert [(len(k["refs"]), k["posts"]) for k in result["krav"]] == [(1, []), (1, [])]
    assert [action(user, url + "/review", kind, result)[0] for kind in ("export", "purchases")] == [409, 409]


def test_an_answer_of_unknown_cost_after_a_refusal_stops_the_reading_for_reconciliation(submitted, owner,
                                                                                         environment):
    company, _, user, url, _ = submitted
    cloud, env = environment
    authorize(owner, company)
    asked = collections.Counter()

    def busy(body):
        step = model_step(body)
        asked[step] += 1
        if step != "frame":
            return answer(body)
        if asked[step] == 1:
            return refused()
        code, out = answer(body)
        del out["usageMetadata"]    # the cost of this answer cannot be counted
        return code, out

    cloud.model = busy
    env = dict(env, ESTIM_FIRST_WAIT="0.01")
    once(env)
    once(env)
    state = status(user, url)
    assert state["state"] == "stopped" and state["failure"]["reason"] == "reconciliation", state
    assert asked["frame"] == 2 and [row[:2] for row in tries(owner, "frame")] == [(0, 429), (1, 502)]
    assert owner.execute("SELECT usd FROM provider_steps WHERE step LIKE 'frame:%' AND retry = 1").fetchone() == (None,)

def test_a_cancel_while_a_step_waits_ends_the_reading_within_seconds(submitted, owner, environment):
    company, _, user, url, _ = submitted
    cloud, env = environment
    authorize(owner, company)
    asked = collections.Counter()

    def busy(body):
        asked[model_step(body)] += 1
        return refused() if model_step(body) == "frame" else answer(body)

    cloud.model = busy
    env = dict(env, ESTIM_FIRST_WAIT="30")
    once(env)
    with process("consumer", env, "--once") as consumer:
        wait_for(lambda: [row[:2] for row in tries(owner, "frame")] == [(0, 429)])
        time.sleep(3)    # past the heartbeat's report of the step, which would also end it
        began = time.monotonic()
        assert user("POST", url + "/cancel")[0] == 202
        consumer.wait(timeout=10)
    assert time.monotonic() - began < 2 and asked["frame"] == 1
    assert status(user, url)["state"] == "stopped"


def test_a_cancel_while_the_model_works_ends_the_delivery_cleanly(submitted, owner, environment):
    company, _, user, url, _ = submitted
    cloud, env = environment
    authorize(owner, company)
    ended = threading.Event()

    def cancel(body):
        if model_step(body) == "frame":
            assert user("POST", url + "/cancel")[0] == 202
            ended.wait(30)    # longer than once waits, so only the heartbeat can end the delivery in time
        return answer(body)

    cloud.model = cancel
    once(env)
    once(env)
    ended.set()
    assert status(user, url)["reason"] == "cancelled"


def test_a_lost_database_connection_during_a_wait_leaves_the_lease_to_the_heartbeat():
    blips = iter([psycopg.OperationalError("connection lost")])

    def renew():
        if blip := next(blips, None):
            raise blip

    calls = worker.Calls(cast(worker.Attempt, SimpleNamespace(renew=renew)), cast(Any, None), Path(), Path())
    calls.pause(1.1)
    assert next(blips, None) is None

def test_the_gateways_own_refusal_while_a_step_waits_stops_the_reading_at_once(submitted, owner, environment):
    company, _, user, url, _ = submitted
    cloud, env = environment
    authorize(owner, company)
    asked = collections.Counter()

    def busy(body):
        asked[model_step(body)] += 1
        if model_step(body) != "frame":
            return answer(body)
        cloud.docs[f"projects/{PROJECT}/databases/ai-gateway-dev/documents/{serve.CONTROL}"]["paused"] = {
            "booleanValue": True}
        return refused()

    cloud.model = busy
    env = dict(env, ESTIM_FIRST_WAIT="0.01")
    once(env)
    once(env)
    state = status(user, url)
    assert state["state"] == "stopped" and state["refusal"] == "paused", state
    assert asked["frame"] == 1 and tries(owner, "frame") == [(0, 429, False, False, True)]

def supply(body):
    """Material obligations, a final-only citation on page 2, and "ST" on the first work item but "st" on its
    linked purchase and on the second item. The second item and its purchase name the first document by its code D1,
    and the first purchase holds D2, which the first document prints as a door type."""
    step = model_step(body)
    code, result = answer(body)
    part = result["candidates"][0]["content"]["parts"][0]
    value = json.loads(part["text"].replace("Installera", "Leverera och montera"))
    if step == "frame":
        value["pages"]["sections"][0]["pages"][0]["p"] = [1, 2]
        value["outline"][1]["name"] += " enligt D1"
    if step == "list-1":
        value["tallies"] = []
        for row in value["krav"]:
            row.update(cat="material", text=row["refs"][0]["q"])
    if step.startswith("posts-"):
        value["products"][0]["materialIds"] = ["K" + step[-1]]
    if step == "posts-1":
        value["posts"][0]["unit"] = "ST"
        value["posts"][0]["refs"].append(dict(d="D1", p=2, line=1, endLine=1, q=NOTE))
        value["products"][0]["name"] = "Uttag vid D2 enligt D1"
    if step == "posts-2":
        value["posts"][0]["name"] += " enligt D1"
        value["products"][0]["name"] = "Uttag enligt D1"
    part["text"] = json.dumps(value)
    return code, result


@pytest.fixture
def review(owner, site, google, environment):
    cloud, env = environment
    company = firm(owner)
    pid, user = member(owner, google, site[0], company, "owner")
    grant(owner, company, pid)
    authorize(owner, company)
    docs = [pdf(["Leverera och montera 1 uttag", "Angebud", "Pris kr"], [NOTE, "Dorrtyp D2"]),
            pdf(["Leverera och montera 2 uttag", "Angebud", "Pris kr"])]
    # The drawing is not read: the reading completes without it and its file check names it.
    url = uploaded(user, company, {"folder/0.pdf": docs[0], "folder/1.pdf": docs[1], "folder/Plan.dwg": DWG})
    once(env)
    assert user("GET", url + "/review")[0] == 404
    cloud.model = supply
    once(env)
    assert status(user, url)["state"] == "completed"
    return user, url + "/review"


def action(user, url, kind, review, **fields):
    return user("POST", url + "/" + kind, {"revision": review["revision"], **fields})


def workbook(reply, quantity):
    code, headers, body = reply
    assert code == 200 and headers["Cache-Control"] == "no-store"
    assert "attachment" in headers["Content-Disposition"]
    book = openpyxl.load_workbook(io.BytesIO(body), data_only=True)
    assert book.sheetnames == ["Kalkyl", "Inköp"]
    rows = list(book["Kalkyl"].values)
    assert book["Kalkyl"].freeze_panes == "C2"
    assert book["Kalkyl"]["G2"].alignment.wrap_text
    assert book["Kalkyl"]["F2"].data_type == "n"
    assert rows[1][2:8] == (quantity, "ST", 2, quantity * 2, "H1 s. 1, H1 s. 2", "Satt av dig")
    assert rows[-1] == ("Totalt", "Husen", None, None, None, quantity * 2 + 4, None, None)
    # The reading's D1 is the document Hus 1, as on screen; a text that holds the tender's own D2 stays as it is.
    assert [row[1] for row in rows[1:-1]] == ["Uttag hus 1", "Uttag hus 2 enligt Hus 1"]
    assert [row[:3] for row in list(book["Inköp"].values)[1:]] == [
        ("Uttag vid D2 enligt D1", quantity, "st"), ("Uttag enligt Hus 1", 2, "st")]


def test_only_a_quantity_the_reading_did_not_give_blocks():
    """Nothing in the app links a requirement to a post or confirms a purchase, so neither holds the download. The
    screen shows and marks an assumed purchase's quantity; neither file can mark it, so there it is empty, also once
    the estimator has changed its post."""
    ref = {"d": "D1", "p": 1, "line": 0, "endLine": 0, "q": "Uttag"}
    posts = [{"nr": nr, "sec": "1", "name": "Uttag", "unit": "st", "q": q, "t": 2, "lvl": lvl, "refs": [ref]}
             for nr, q, lvl in (("1.1", 3, "B"), ("1.2", None, "SM"))]
    bundle = {"posts": posts, "checklist": [], "flags": [{"id": "F1", "kind": "fraga", "internal": True}],
              "krav": [{"id": "K1", "status": "fraga", "cat": "arbete", "posts": [], "refs": [ref]}],
              "products": [{"id": "P1", "name": "Uttag", "posts": ["1.1"], "materialIds": [], "q": 3, "unit": "st",
                            "refs": [ref], "lvl": "A"}]}

    def at(history):
        return replay("run", "Husen", "1", bundle, {"refs": [ref]}, b"", history)

    first = at([])
    assert first["blocked"] == ["1.2"] and [p["missing"] for p in first["posts"]] == [False, True]
    assert first["products"][0]["q"] == 3 and first["hours"] == 6
    filled = at([{"nr": "1.2", "quantity": 5, "revision": first["revision"]}])
    assert not filled["blocked"] and filled["posts"][1]["missing"] and filled["hours"] == 16
    changed = at([{"nr": "1.1", "quantity": 7, "revision": first["revision"]}])
    assert changed["products"][0]["q"] == 7
    for result in (first, changed):
        book = openpyxl.load_workbook(io.BytesIO(excel(result, [])), data_only=True)
        assert list(book["Inköp"].values)[1][:3] == ("Uttag", None, "st")
        assert purchases(result).decode("utf-8-sig").splitlines()[1:] == ["Uttag;;st;"]


def test_a_proposal_blocks_nothing_and_the_file_names_it_as_moment_does():
    """A proposal's hours stay out of the total, as on Moment, until a quantity is saved for it."""
    ref = {"d": "D1", "p": 1, "line": 0, "endLine": 0, "q": "Uttag"}
    post = {"nr": "1.1", "sec": "1", "name": "Uttag", "unit": "st", "q": 4, "t": 2, "lvl": "SP", "refs": [ref]}
    bundle = {"posts": [post], "checklist": [], "flags": [], "krav": [], "products": []}

    def at(history):
        result = replay("run", "Husen", "1", bundle, {"refs": [ref]}, b"", history)
        return result, list(openpyxl.load_workbook(io.BytesIO(excel(result, [])), data_only=True)["Kalkyl"].values)

    proposed, rows = at([])
    assert not proposed["blocked"] and proposed["hours"] == 0 and rows[1][5:] == (0, "D1 s. 1", "Förslag")
    saved, rows = at([{"nr": "1.1", "quantity": 5, "revision": proposed["revision"]}])
    assert saved["hours"] == 10 and rows[1][5:] == (10, "D1 s. 1", "Satt av dig")


def test_the_file_names_a_level_as_the_screen_does_and_a_colleagues_quantity_as_a_colleagues():
    """The Säkerhet column says what Moment's chip says to the person who downloads the file."""
    ref = {"d": "D1", "p": 1, "line": 0, "endLine": 0, "q": "Uttag"}
    posts = [{"nr": f"1.{i}", "sec": "1", "name": "Uttag", "unit": "st", "q": 4, "t": 1, "lvl": lvl, "refs": [ref]}
             for i, lvl in enumerate(["B", "R", "A"], 1)]
    bundle = {"posts": posts, "checklist": [], "flags": [], "krav": [], "products": []}
    first = replay("run", "Husen", "1", bundle, {"refs": [ref]}, b"", [])
    result = replay("run", "Husen", "1", bundle, {"refs": [ref]}, b"", [
        {"nr": "1.3", "quantity": 5, "revision": first["revision"], "who": "kollega@firma.se"}])

    def column(who):
        rows = list(openpyxl.load_workbook(io.BytesIO(excel(result, [], who)), data_only=True)["Kalkyl"].values)
        return [r[7] for r in rows[1:-1]]

    assert column("du@firma.se") == ["Står i underlaget", "Räknat ur ritning", "Satt av en kollega"]
    assert column("kollega@firma.se")[2] == "Satt av dig"


def test_an_assumed_quantity_confirmed_as_it_stands_is_the_persons():
    """Bekräfta (reference design §19) saves the figure an assumed post shows while nobody has changed it, and the file
    then names it as the person's. A stated figure, or one confirmed already, takes no such correction, and a quantity
    set back to the reading's is still none."""
    ref = {"d": "D1", "p": 1, "line": 0, "endLine": 0, "q": "Uttag"}
    posts = [{"nr": f"1.{i}", "sec": "1", "name": "Uttag", "unit": "st", "q": 4, "t": 1, "lvl": lvl, "refs": [ref]}
             for i, lvl in enumerate(["A", "B"], 1)]
    bundle = {"posts": posts, "checklist": [], "flags": [], "krav": [], "products": []}

    def at(*edits):
        history = [{"nr": "1.1", "before": before, "quantity": q, "revision": "r", "who": "du@firma.se"}
                   for before, q in edits]
        return replay("run", "Husen", "1", bundle, {"refs": [ref]}, b"", history)

    first = at()
    assumed, stated = first["posts"]
    assert takes(assumed, 4) and not takes(stated, 4) and takes(stated, 5)
    confirmed = at((4, 4))
    post = confirmed["posts"][0]
    assert post["corrected"] and post["q"] == 4 and confirmed["revision"] != first["revision"] and not takes(post, 4)
    book = openpyxl.load_workbook(io.BytesIO(excel(confirmed, [], "du@firma.se")), data_only=True)
    assert list(book["Kalkyl"].values)[1][7] == "Satt av dig"
    assert not at((4, 6), (6, 4))["posts"][0]["corrected"]


def test_the_purchase_list_holds_the_rows_and_columns_of_inkop():
    """Swedish separators, so a spreadsheet in Sweden opens it in columns; a purchase with no count leaves it empty."""
    rows = purchases({"products": [{"name": "Kabel", "q": 12.5, "unit": "m", "enr": "24 803 65"},
                                   {"name": "Uttag; dubbelt", "q": None, "unit": "st"},
                                   {"name": "Dosa", "q": 3, "unit": "st"}]})
    assert rows.startswith(b"\xef\xbb\xbf") and rows.decode("utf-8-sig").splitlines() == [
        "Artikel;Mängd;Enhet;E-nummer", "Kabel;12,5;m;24 803 65", '"Uttag; dubbelt";;st;', "Dosa;3;st;"]


def test_the_purchase_list_writes_tender_text_that_looks_like_a_formula_as_text():
    """A spreadsheet runs a cell that starts with =, +, - or @. Tender text keeps its letters and is never run."""
    rows = purchases({"products": [{"name": "=1+1", "q": 2, "unit": "@st", "enr": "+46"},
                                   {"name": "-Kabel", "q": 1, "unit": "m", "enr": "\t24"}]})
    assert rows.decode("utf-8-sig").splitlines()[1:] == ["'=1+1;2;'@st;'+46", "'-Kabel;1;m;'\t24"]


def test_every_shown_text_names_its_documents_and_refs_quotes_and_figures_stay():
    """The prose of a private reading as the screens and both files read it. A text that holds a code the tender
    prints and the row does not cite, here D4 as a door type, stays whole. With no checkpoint every code counts as
    printed, so only a code of a document the row cites is named."""
    def doc(i, name, summary=""):
        return {"id": i, "name": name, "short": name, "file": f"{name}.pdf",
                "pages": [{"status": "read", "summary": summary}]}

    ref = {"d": "D1", "p": 3, "line": 0, "endLine": 0, "q": "Uttag"}
    estimate = {"q": 4, "lo": 2, "hi": 6, "basis": "D16 rad 4"}
    docs = [doc("D1", "Rambeskrivning el", "Hänvisar till D16"), doc("D4", "Administrativa föreskrifter"),
            doc("D16", "Armaturlista")]
    b = {"sections": [{"k": "1", "name": "D1 uttag", "scope": "Enligt D1"}],
         "posts": [{"nr": "1.1", "name": "Uttag enligt D1", "basis": "Antal från D1 s. 3", "ingar": "Allt i D16",
                    "note": "Se D1 s. 2", "q": 4, "refs": [ref], "estimate": estimate},
                   {"nr": "1.2", "name": "Dörr D4 i D1", "q": 1, "refs": [ref]}],
         "flags": [{"id": "f1", "title": "D16 saknar datum", "desc": "D16 s. 12", "refs": [ref]}],
         "krav": [{"id": "k1", "text": "Enligt D1 ska", "why": "Se D16", "refs": [ref]}],
         "checklist": [{"id": "c1", "label": "D1 kanalisation", "note": "Se D1", "state": "med"}],
         "tables": [{"id": "t1", "title": "Armaturer ur D16", "note": "D16 s. 1",
                     "cols": [{"k": "typ", "label": "Typ i D16"}],
                     "rows": [{"id": "r1", "cells": {"typ": "Se D16", "n": 7}, "refs": [ref]}]}],
         "products": [{"id": "p1", "name": "Armatur ur D16", "data": "D16 rad 1", "q": 7, "refs": [ref],
                       "estimate": estimate}],
         "overview": {"scopeIn": ["Uttag enligt D1"], "scopeOut": ["Allt i D16"], "lead": "D1"}, "docs": docs}
    out = named(b, b, [{"id": d["id"], "printed": d["id"] == "D4"} for d in docs])
    el, lista = "Rambeskrivning el", "Armaturlista"
    post = out["posts"][0]
    assert [out["sections"][0]["name"], out["sections"][0]["scope"]] == [f"{el} uttag", f"Enligt {el}"]
    assert [post[k] for k in ("name", "basis", "ingar", "note")] == [
        f"Uttag enligt {el}", f"Antal från {el} s. 3", f"Allt i {lista}", f"Se {el} s. 2"]
    assert out["posts"][1] == b["posts"][1]
    assert post["estimate"] == {**estimate, "basis": f"{lista} rad 4"} and post["q"] == 4 and post["refs"] == [ref]
    assert [out["flags"][0]["title"], out["flags"][0]["desc"], out["krav"][0]["text"], out["krav"][0]["why"]] == [
        f"{lista} saknar datum", f"{lista} s. 12", f"Enligt {el} ska", f"Se {lista}"]
    assert [out["checklist"][0]["label"], out["checklist"][0]["note"]] == [f"{el} kanalisation", f"Se {el}"]
    table = out["tables"][0]
    assert [table["title"], table["note"], table["cols"][0]["label"], table["rows"][0]["cells"]] == [
        f"Armaturer ur {lista}", f"{lista} s. 1", f"Typ i {lista}", {"typ": f"Se {lista}", "n": 7}]
    product = out["products"][0]
    assert [product["name"], product["data"], product["estimate"]["basis"], product["q"]] == [
        f"Armatur ur {lista}", f"{lista} rad 1", f"{lista} rad 4", 7]
    assert out["overview"] == {"scopeIn": [f"Uttag enligt {el}"], "scopeOut": [f"Allt i {lista}"], "lead": "D1"}
    assert out["docs"][0]["pages"][0]["summary"] == f"Hänvisar till {lista}"
    assert [d["name"] for d in out["docs"]] == [d["name"] for d in docs] and out["flags"][0]["refs"] == [ref]
    unknown = named(b, b, None)
    assert [unknown["posts"][0][k] for k in ("name", "ingar")] == [f"Uttag enligt {el}", "Allt i D16"]


def test_no_chip_text_or_excel_cell_shows_a_code_of_the_reading():
    """As Finland's reading of the 402-page tender has them. Its short "E-61-01-1110 (D84)" for the file
    EL/E-61-01-1100.pdf holds the reading's code, so chips and the Excel name the file. The tender prints D70 only in
    "Glamox D70-S195", yet a count or a quantity that cites the drawing D70 is named. A post's prose that names a shared
    row or a requirement listing the post puts it as the place of its source. A word a quote of the row prints, or a
    hyphen joins to a code, is the tender's and stays: the product that cites D70, a door type D70 its post quotes, S1
    and K3 in "YD11-K3". The id of a row with no source stays too."""
    def doc(i, file, short, pages=1):
        return {"id": i, "name": f"EL/{file}", "file": file, "short": short,
                "pages": [{"status": "read", "summary": ""}] * pages}

    def ref(d, p=1, q="Uttag"):
        return {"d": d, "p": p, "line": 1, "endLine": 1, "q": q}

    def row(i, posts, *source):
        return {"id": i, "posts": posts, "cells": {}} | ({"refs": list(source)} if source else {})

    docs = [doc("D84", "E-61-01-1100.pdf", "E-61-01-1110 (D84)"),
            doc("D70", "A-48-1-05-1100 DÖRRTYPER.pdf", "Dörrar botten/källare"),
            doc("D90", "E-63-01-1100.pdf", "E-63-01-1100"), doc("D94", "E-BSK.pdf", "E-BSK", 30)]
    count = {"id": "n60", "refs": [ref("D70")], "cells": {"how": "Räknade dörrar med symbol A på ritning D70 sida 1."}}
    b = {"docs": docs,
         "posts": [{"nr": "1.1", "name": "Projektering", "note": "Inventering enligt krav K468.",
                    "estimate": {"q": 1, "lo": 1, "hi": 1, "basis": "Med 20 h centralinventering (S2)."},
                    "refs": [ref("D94", 13)]},
                   {"nr": "1.3", "name": "Inventering", "basis": "S4", "refs": [ref("D94", 13)]},
                   {"nr": "1.9", "name": "Drift", "note": "Med 4 h driftutbildning (ref shared S5) samt DU-pärm.",
                    "refs": [ref("D94", 28)]},
                   {"nr": "1.10", "name": "Service", "note": "Fyra besök (S6).", "refs": [ref("D94", 28)]},
                   {"nr": "4.4", "name": "Sensorer", "note": "11 st slavsensorer S1 vid YD11-K3.",
                    "refs": [ref("D90", q="Slavsensor S1")]},
                   {"nr": "5.5", "name": "Dörrautomatik", "basis": "Räknat på ritning D70.", "refs": [ref("D94", 12)],
                    "qtyRefs": [ref("D70")]},
                   {"nr": "5.6", "name": "Dörrtyp", "note": "Dörr D70 typ 2 enligt ritning.",
                    "refs": [ref("D70", q="Dörr D70 typ 2")]}],
         "products": [{"id": "p1", "name": "Glamox D70-S195 G2", "refs": [ref("D70", q="Armatur L10t")]}],
         "krav": [{"id": "K468", "text": "20 h inventering", "posts": ["1.1"], "refs": [ref("D94", 13)]},
                  {"id": "K3", "text": "Dörrautomatik", "posts": ["4.4"], "refs": [ref("D70")]}],
         "tables": [{"id": "shared", "title": "Gemensamma", "cols": [], "rows": [
                        row("S1", ["4.4"], ref("D94", 3)), row("S2", ["1.1"], ref("D94", 3)),
                        row("S4", ["1.3"], ref("D94", 13)), row("S5", ["1.9"], ref("D94", 28)), row("S6", ["1.10"])]},
                    {"id": "counts", "title": "Antal", "cols": [], "rows": [count]}]}
    out = named(b, b, [{"id": d["id"], "printed": d["id"] == "D70"} for d in docs])
    assert [d["short"] for d in out["docs"]] == ["E-61-01-1100", "Dörrar botten/källare", "E-63-01-1100", "E-BSK"]
    drawing = "EL/A-48-1-05-1100 DÖRRTYPER.pdf"
    assert out["tables"][1]["rows"][0]["cells"]["how"] == f"Räknade dörrar med symbol A på ritning {drawing} sida 1."
    assert out["products"][0]["name"] == "Glamox D70-S195 G2"
    assert out["posts"][0]["estimate"]["basis"] == "Med 20 h centralinventering (E-BSK s. 3)."
    assert [(p["nr"], p.get("basis"), p.get("note")) for p in out["posts"]] == [
        ("1.1", None, "Inventering enligt krav E-BSK s. 13."), ("1.3", "S4", None),
        ("1.9", None, "Med 4 h driftutbildning (E-BSK s. 28) samt DU-pärm."), ("1.10", None, "Fyra besök (S6)."),
        ("4.4", None, "11 st slavsensorer S1 vid YD11-K3."), ("5.5", f"Räknat på ritning {drawing}.", None),
        ("5.6", None, "Dörr D70 typ 2 enligt ritning.")]
    post = {"nr": "2.2", "sec": "2", "name": "Golvbox", "unit": "st", "q": 4, "t": 1, "lvl": "R",
            "refs": [ref("D94", 11)], "qtyRefs": [ref("D84")]}
    result = replay("run", "Bilia", "1", {"posts": [post], "checklist": [], "flags": [], "krav": [], "products": []},
                    {"refs": [ref("D84")]}, b"", [])
    rows = list(openpyxl.load_workbook(io.BytesIO(excel(result, docs)), data_only=True)["Kalkyl"].values)
    assert rows[1][6] == "E-61-01-1100, E-BSK s. 11"


def test_the_purchase_list_follows_the_excel_files_rights(review, owner, site, google):
    """The owner downloads it without approving, an editor only an approved version, and a viewer never."""
    user, url = review
    slug = url.split("/")[3]
    company = next(p for p in status(user, "/api/projects") if p["id"] == slug)["firm"]
    people = {role: member(owner, google, site[0], company, role) for role in ("editor", "viewer")}
    for role, (pid, _) in people.items():
        owner.execute("INSERT INTO assignments VALUES (%s,%s,%s,%s)", (company, slug, pid, role))
    editor, viewer = people["editor"][1], people["viewer"][1]
    initial = status(user, url)
    assert [action(c, url, "purchases", initial)[0] for c in (editor, viewer)] == [409, 403]
    code, headers, body = action(user, url, "purchases", initial)
    assert code == 200 and headers["Content-Type"] == "text/csv; charset=utf-8"
    assert headers["Cache-Control"] == "no-store" and "attachment" in headers["Content-Disposition"]
    assert body.decode("utf-8-sig").splitlines() == [
        "Artikel;Mängd;Enhet;E-nummer", "Uttag vid D2 enligt D1;1;st;", "Uttag enligt Hus 1;2;st;"]
    assert not status(user, url)["approved"]
    assert action(user, url, "export", initial)[0] == 200 and status(user, url)["approved"]
    code, _, again = action(editor, url, "purchases", initial)
    assert (code, again) == (200, body) and action(viewer, url, "purchases", initial)[0] == 403


def test_a_finished_reading_opens_as_a_finished_run_to_its_assignees_only(review, owner, site, google):
    user, url = review
    slug = url.split("/")[3]
    row = next(p for p in status(user, "/api/projects") if p["id"] == slug)
    assert row["managed"] and "reading" not in row and {"client", "place", "deadline"} <= row.keys()
    shown = status(user, url)
    cited = shown["sources"][0]
    # A private reading keeps no page text: its checkpoint says the tender prints D2, on D1, and not D1. The bundle and
    # the calculation name D1 as the screens show it and keep a text that holds D2 as it is.
    assert [p["name"] for p in shown["posts"]] == ["Uttag hus 1", "Uttag hus 2 enligt Hus 1"]
    assert [p["name"] for p in shown["products"]] == ["Uttag vid D2 enligt D1", "Uttag enligt Hus 1"]
    paths = [f"/api/projects/{slug}", f"/b/{slug}/manifest.json", f"/b/{slug}/files.json",
             f"/b/{slug}/pages/{cited['d']}-{cited['p']}.webp"]
    code, headers, body = user("GET", paths[0])
    bundle = json.loads(body)
    assert code == 200 and bundle["meta"]["id"] == slug and headers["X-Run-Id"] == row["run_id"]
    assert [p["name"] for p in bundle["posts"]] == ["Uttag hus 1", "Uttag hus 2 enligt Hus 1"]
    assert status(user, paths[1])["docs"][cited["d"]]["pages"] >= cited["p"]
    assert [(f["name"], f["reason"]) for f in status(user, paths[2]) if f["kind"] == "unread"] == [
        ("folder/Plan.dwg", "dwg")]
    code, headers, body = user("GET", paths[3])
    assert code == 200 and headers["Content-Type"] == "image/webp" and body[:4] == b"RIFF"
    # A file a finished run has and a private reading does not keep is missing, never refused: the app leaves on 403.
    for path in (f"/b/{slug}/lines/{cited['d']}.json", f"/b/{slug}/pages/{cited['d']}-999.webp",
                 f"/b/{slug}/pages/x.webp", f"/b/{slug}/guides.json", f"/api/projects/{slug}/labels",
                 *(f"/b/{slug}/{out}" for out in ("../manifest.json", "%2e%2e/%2e%2e/etc/hosts", "/etc/hosts",
                                                  "pages/..%2fmanifest.json", "pages/../files.json"))):
        assert user("GET", path)[0] == 404, path
    colleague = member(owner, google, site[0], row["firm"], "colleague")[1]
    outsider = member(owner, google, site[0], firm(owner), "outsider")[1]
    for other in (colleague, outsider, Client(site[0], user.cookie)):
        assert [other("GET", path)[0] for path in paths] == [403] * len(paths)


def test_search_finds_nothing_in_a_tender_the_person_may_not_open(review, owner, site, google):
    """Sök reads the project list, the bundle and the quotes of the review; someone not assigned gets none of them."""
    user, url = review
    slug = url.split("/")[3]
    row = next(p for p in status(user, "/api/projects") if p["id"] == slug)
    assert any(NOTE in s["q"] for s in status(user, url)["sources"])
    colleague = member(owner, google, site[0], row["firm"], "colleague")[1]
    outsider = member(owner, google, site[0], firm(owner), "outsider")[1]
    for other in (colleague, outsider):
        assert slug not in {p["id"] for p in status(other, "/api/projects")}
    for other in (colleague, outsider, Client(site[0], user.cookie)):
        for path in (f"/api/projects/{slug}", url):
            code, _, body = other("GET", path)
            assert code == 403 and NOTE.encode() not in body


def test_a_quantity_set_back_to_the_readings_is_no_correction(review):
    user, url = review
    initial = status(user, url)
    code, _, data = action(user, url, "correct", initial, nr="1.1", quantity=4)
    changed = json.loads(data)
    assert code == 200 and next(p for p in changed["posts"] if p["nr"] == "1.1")["corrected"]
    code, _, data = action(user, url, "correct", changed, nr="1.1", quantity=1)
    restored = json.loads(data)
    assert code == 200 and restored["posts"] == initial["posts"] and restored["hours"] == initial["hours"]
    assert restored["products"] == initial["products"] and restored["revision"] != initial["revision"]


def test_reopen_and_recalculate_on_an_independent_instance(review, cluster, tmp_path):
    user, url = review
    initial = status(user, url)
    assert not initial["blocked"] and initial["hours"] == 6 and not initial["approved"]
    current = initial
    empty = tmp_path / "cold"
    empty.mkdir()
    with replica(cluster, empty) as port:
        other = Client(port, user.cookie, headers=user.headers)
        for q in (4, 8, 3):
            code, _, data = action(other, url, "correct", current, nr="1.1", quantity=q)
            updated = json.loads(data)
            assert code == 200 and updated["hours"] == 2 * q + 4
            assert updated["products"][0]["q"] == q
            assert not updated["approved"] and updated == status(user, url)
            assert action(user, url, "approve", updated)[0] == 404
            assert action(user, url, "export", current)[0] == 409
            # The owner's download approves the version on screen, and a second one records nothing.
            workbook(action(user, url, "export", updated), q)
            current = status(other, url)
            assert current["approved"] and current["revision"] == updated["revision"]
            workbook(action(other, url, "export", current), q)
    assert status(user, url) == current
    assert [e["nr"] for e in current["history"]] == ["1.1", None] * 3
    assert [(e["before"], e["quantity"]) for e in current["history"] if e["nr"]] == [(1, 4), (4, 8), (8, 3)]



def stored(owner):
    """Everything a refused continue must leave as it was."""
    return owner.execute("SELECT (SELECT jsonb_agg(to_jsonb(j)) FROM jobs j),"
                         " (SELECT jsonb_agg(to_jsonb(p) ORDER BY step, retry) FROM provider_steps p)").fetchone()


def resumed(user, url, env, state="completed"):
    """Click Fortsätt läsa and let the reader take the job once."""
    assert status(user, url)["resumable"], status(user, url)
    code, _, body = user("POST", url + "/retry")
    assert code == 202 and json.loads(body)["state"] == "queued", body
    once(env)
    after = status(user, url)
    assert after["state"] == state, after
    return after


def test_a_reading_stopped_by_a_money_limit_goes_on_for_its_uploader_and_pays_no_answer_twice(submitted, owner, site,
                                                                                              google, environment):
    company, _, user, url, _ = submitted
    cloud, env = environment
    authorize(owner, company)
    colleague, other = member(owner, google, site[0], company, "colleague")
    owner.execute("INSERT INTO assignments VALUES (%s,%s,%s,'editor')", (company, url.split("/")[3], colleague))
    outsider = member(owner, google, site[0], firm(owner), "outsider")[1]

    def today(**counts):
        """Set what the gateway counts of its limit for the day, 12 here, as another writer would."""
        day, = (name for name in cloud.docs if "/documents/days/" in name)
        cloud.docs[day].update({name: serve.encode(count) for name, count in counts.items()})
        cloud.times[day] += "'"

    def spend(body):
        if model_step(body) == "frame":
            today(spent_usd=12.0)
        return answer(body)

    cloud.model = spend
    once(env)
    once(env)
    stopped = status(user, url)
    assert (stopped["state"], stopped["refusal"], stopped["resumable"]) == ("stopped", "day", True), stopped
    paid, before = len(cloud.asked), stored(owner)
    assert paid and not status(other, url)["resumable"]
    google.set({"outage": True})    # the sign-in is confirmed anew for a click, as for a submission
    assert user("POST", url + "/retry")[0] == 503 and stored(owner) == before
    google.set({"outage": False})
    assert [c("POST", url + "/retry")[0] for c in (other, outsider)] == [403, 403] and stored(owner) == before

    # The limit still holds: the reading stops again, and nothing new is paid.
    assert resumed(user, url, env, "stopped")["refusal"] == "day" and len(cloud.asked) == paid
    today(spent_usd=0.0, held_usd=0.0, booked_units=0, spent_floor_units=0)
    cloud.model = answer
    assert user("POST", url + "/retry")[0] == 202
    queued = stored(owner)
    assert user("POST", url + "/retry")[0] == 409 and stored(owner) == queued
    once(env)
    final = snapshot(user, url)
    assert final["state"] == "completed" and not final["resumable"] and final["steps"] == len(cloud.asked) == 8
    assert status(user, url + "/review")["posts"]
    finished = stored(owner)
    assert user("POST", url + "/retry")[0] == 409 and stored(owner) == finished


def test_a_reading_begun_before_a_group_lost_its_requirements_and_counts_goes_on_and_finishes(submitted, owner,
                                                                                               environment):
    """The live database holds groups as earlier releases stored them, without the page of a count they left out.
    PostgreSQL takes a group back only as it is stored."""
    company, _, user, url, _ = submitted
    cloud, env = environment
    authorize(owner, company)
    cloud.model = rejected("review")
    once(env)
    once(env)
    source = ref(1) | {"name": "0", "boxes": [[0, 0, 9, 9]], "ar": 1.4, "ocr": False}
    held = json.dumps({"rows": [{"text": "Montera i hus 1", "refs": [source]}],
                       "tallies": [{"what": "Uttag hus 1", "n": 1, "how": "Angivet", "countSource": True,
                                    "refs": [source]}]})
    owner.execute("UPDATE jobs SET preview = preview || %s, checked_groups = (SELECT jsonb_object_agg(key, value || %s)"
                  " FROM jsonb_each(checked_groups))", (held, held))
    assert owner.execute("DELETE FROM reading_pages WHERE path = 'D1-1.webp'").rowcount == 1
    paid, cloud.model = len(cloud.asked), answer
    assert resumed(user, url, env)["processed"] == 2
    assert status(user, url + "/review")["posts"] and len(cloud.asked) == paid + 1


@pytest.mark.parametrize("halves", [False, True])
def test_a_group_the_reader_asked_for_stops_the_reading_when_postgresql_refuses_it(submitted, owner, environment,
                                                                                     halves):
    """Only a group an earlier release stored, whose answers are all stored too, may differ from the stored progress.
    Of a group read in halves, the attempt before may have stored the whole's answer, which was cut at its limit."""
    company, _, user, url, _ = submitted
    cloud, env = environment
    authorize(owner, company)

    def cut(body):
        whole = "--- D1 " in (text := json.dumps(body["contents"])) and "--- D2 " in text
        code, out = (answer if whole else rejected("list-1"))(body)
        out["candidates"][0]["finishReason"] = "MAX_TOKENS" if whole else "STOP"
        return code, out

    def other(body):
        if model_step(body) == "list-1":
            owner.execute("UPDATE jobs SET preview = '{\"total\": 99}'")
        return answer(body)

    once(env)
    if halves:
        cloud.model = cut
        once(env)
        assert status(user, url)["failure"]["step"] == "list-1-a" and user("POST", url + "/retry")[0] == 202
    cloud.model = other
    once(env)
    assert status(user, url)["failure"] == {"reason": "record"}


def test_a_refused_answer_is_checked_again_for_free_and_each_click_buys_that_step_one_more(owner, site, google,
                                                                                             environment):
    """The second group of pages is refused three times, section 2 and the review twice each."""
    cloud, env = environment
    company = firm(owner)
    pid, user = member(owner, google, site[0], company, "owner")
    grant(owner, company, pid)
    authorize(owner, company)
    url = uploaded(user, company, {
        "0.pdf": pdf(["Leverera och montera 1 uttag"], [NOTE, "Dorrtyp D2"]),
        "1.pdf": pdf(["Leverera och montera 2 uttag", "Angebud", "Pris kr"])})
    asked = collections.Counter()

    def wrong(body):
        step = model_step(body)
        if step == "list-1" and "--- D1 " not in body["contents"][0]["parts"][1]["text"]:
            step = "list-2"
        asked[step] += 1
        if step == "review":
            wait_for(lambda: len(tries(owner, "posts-2")) == 2)
        refuse = step in ("posts-2", "review") or (step == "list-2" and asked[step] <= 3)
        return rejected(model_step(body))(body) if refuse else supply(body)

    cloud.model = wrong
    once(env)
    once(env)
    assert status(user, url)["failure"] == {"step": "list-2", "section": None, "reason": "incomplete"}
    assert asked == {"list-1": 1, "list-2": 2}
    assert resumed(user, url, env, "stopped")["failure"]["step"] == "list-2" and asked["list-2"] == 3
    # The fourth answer is accepted. The reading goes on without section 2, and the review stops it.
    assert resumed(user, url, env, "stopped")["failure"]["step"] == "review"
    once_each = {"list-1": 1, "form-1": 1, "frame": 1, "posts-1": 1}
    assert asked == {**once_each, "list-2": 4, "posts-2": 2, "review": 2}

    # As after a repaired check: the review's second answer is one the check accepts, so no third is bought.
    raw, = owner.execute("SELECT answer FROM provider_steps WHERE step = 'review:1:1'").fetchone()
    raw = json.dumps(json.loads(raw) | supply(cloud.asked[-1])[1]).encode()
    owner.execute("UPDATE provider_steps SET answer = %s, answer_sha256 = sha256(%s) WHERE step = 'review:1:1'",
                  (raw, raw))
    resumed(user, url, env)
    assert asked == {**once_each, "list-2": 4, "posts-2": 2, "review": 2}
    assert [p["included"] for p in status(user, url + "/review")["posts"]] == [True, False]
    receiver = monitoring.MemoryReceiver()
    assert monitoring.rehearse(owner, receiver, job=uuid.UUID(url.rsplit("/", 1)[1])) == 1
    assert receiver.payloads[0].count(b'"langfuse.observation.metadata.retry"') == 3 + 1 + 1


def test_a_reading_goes_on_with_three_new_deliveries_after_three_were_lost(submitted, owner, services, environment):
    """An answer that comes after its delivery was lost also puts the reading back, with three new ones."""
    company, _, user, url, _ = submitted
    cloud, env = environment
    authorize(owner, company)
    once(env)
    entered, finish = threading.Event(), threading.Event()

    def hold(body):
        if model_step(body) == "frame":
            entered.set()
            assert finish.wait(15)
        return answer(body)

    def lose(deliveries):
        with psycopg.connect(services["consumer"], autocommit=True) as reader:
            for _ in range(deliveries):
                assert reader.execute("SELECT run FROM estim.claim_job(true)").fetchone()
                expire(owner)

    cloud.model = hold
    try:
        with process("consumer", env) as consumer:
            assert entered.wait(12)
            consumer.terminate()
            assert consumer.wait(timeout=5) == 0
        expire(owner)
    finally:
        finish.set()
    wait_for(lambda: status(user, url)["state"] == "queued")
    paid = len(cloud.asked)
    lose(3)
    once(env)
    stopped = status(user, url)
    assert (stopped["state"], stopped["reason"]) == ("stopped", "attempts_exhausted"), stopped
    assert user("POST", url + "/retry")[0] == 202
    lose(2)
    assert len(cloud.asked) == paid
    once(env)
    final = snapshot(user, url)
    assert final["state"] == "completed" and final["steps"] == len(cloud.asked) == 8
    assert status(user, url + "/review")["posts"]


def test_a_step_google_was_too_busy_for_gets_eight_new_tries_and_keeps_every_receipt(submitted, owner, environment):
    company, _, user, url, _ = submitted
    cloud, env = environment
    authorize(owner, company)
    asked = collections.Counter()

    def busy(body):
        step = model_step(body)
        asked[step] += 1
        return refused() if step == "frame" and asked[step] <= 16 else answer(body)

    cloud.model = busy
    short = dict(env, ESTIM_FIRST_WAIT="0.01")
    once(env)
    once(short)
    assert status(user, url)["reason"] == "provider_refused" and asked["frame"] == 8
    resumed(user, url, short, "stopped")
    assert asked["frame"] == 16
    # The first new try goes out at once: a wait of 30 s would outlast the delivery.
    resumed(user, url, dict(env, ESTIM_FIRST_WAIT="30"))
    refusal = (429, False, False, True)
    assert tries(owner, "frame") == [*((n, *refusal) for n in range(-16, 0)), (0, 200, True, True, True)]
    assert asked == {"list-1": 1, "form-1": 1, "frame": 17, "posts-1": 1, "posts-2": 1, "review": 1}
    assert snapshot(user, url)["steps"] == 8 and status(user, url + "/review")["posts"]
    receiver = monitoring.MemoryReceiver()
    assert monitoring.rehearse(owner, receiver, job=uuid.UUID(url.rsplit("/", 1)[1])) == 1
    assert receiver.payloads[0].count(b'"langfuse.observation.metadata.retry"') == 16


@pytest.mark.parametrize("why", ["unknown cost", "refused request", "cut answer", "lost file checks"])
def test_a_stop_that_cannot_go_on_offers_nothing_and_a_click_changes_nothing(submitted, owner, services, environment,
                                                                            why):
    company, _, user, url, _ = submitted
    cloud, env = environment
    authorize(owner, company)

    def wrong(body):
        code, out = answer(body)
        if model_step(body) == "frame":
            if why == "refused request":
                return refused(400)
            if why == "cut answer":
                out["candidates"][0]["finishReason"] = "MAX_TOKENS"
            else:
                del out["usageMetadata"]
        return code, out

    cloud.model = wrong
    if why == "lost file checks":
        with psycopg.connect(services["consumer"], autocommit=True) as reader:
            for _ in range(3):
                assert reader.execute("SELECT run FROM estim.claim_job(true)").fetchone()
                expire(owner)
    once(env)
    once(env)
    reason = {"unknown cost": "reconciliation", "refused request": "provider_refused",
              "cut answer": "reader_failed", "lost file checks": "attempts_exhausted"}[why]
    for expected in (reason, "cancelled"):
        state, before = status(user, url), stored(owner)
        assert (state["state"], state["reason"], state["resumable"]) == ("stopped", expected, False), state
        assert user("POST", url + "/retry")[0] == 409 and stored(owner) == before
        assert user("POST", url + "/cancel")[0] == 202
        if why != "unknown cost":
            break
