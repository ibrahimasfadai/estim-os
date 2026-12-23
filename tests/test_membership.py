"""Private, disposable PostgreSQL cluster. No external URL, uploaded tender or email service. Its fixtures also serve
tests/test_login.py, tests/test_proxy.py and tests/test_managed_service.py."""
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import LiteralString, cast

import psycopg
import pytest
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from client import Client  # noqa: E402
from standin_identity import PROJECT  # noqa: E402

from api import serve  # noqa: E402
from api.identity import NoAccess  # noqa: E402
from api.postgres import Database  # noqa: E402
from pipeline import save  # noqa: E402

RUN = "20260101-000000"
INDEX = b"<!doctype html><title>Estim</title>"


@pytest.fixture(scope="session")
def cluster(tmp_path_factory):
    if not shutil.which("initdb") or not shutil.which("pg_ctl"):
        if os.getenv("ESTIM_REQUIRE_POSTGRES"):
            pytest.fail("the managed job and isolation tests require PostgreSQL")
        pytest.skip("put PostgreSQL initdb and pg_ctl on PATH")
    root = tmp_path_factory.mktemp("postgres")
    # Keep the socket name below the macOS 103-byte limit even in a long worktree.
    sock = ROOT / ("." + secrets.token_hex(2))
    sock.mkdir(mode=0o700)
    try:
        subprocess.run(["initdb", "-D", root, "--no-locale", "-E", "UTF8", "-U", "postgres", "-A", "trust"],
                       check=True, capture_output=True)
        subprocess.run(["pg_ctl", "-D", root, "-l", root / "log", "-o", f"-h '' -k '{sock}'", "-w", "start"],
                       check=True)
        try:
            url = f"host='{sock}' dbname=postgres"
            with psycopg.connect(url, user="postgres") as owner:
                for role in ("estim_app", "estim_consumer", "estim_parts", "estim_gateway"):
                    owner.execute(cast(LiteralString, f"CREATE ROLE {role} LOGIN"))
            yield url
        finally:
            subprocess.run(["pg_ctl", "-D", root, "-w", "stop"], check=True)
    finally:
        sock.rmdir()


# Set by deploy/managed/upgrade_check.py: a commit, and the migration files that upgrade its SQL.
UPGRADE = os.environ.get("ESTIM_UPGRADE_FROM")


def installed() -> list[str]:
    """api/schema.sql, or with UPGRADE the schema and services of that commit and then the migration files: the
    database Finland has once it took them."""
    if not UPGRADE:
        return [(ROOT / "api/schema.sql").read_text()]
    old = [subprocess.run(["git", "-C", ROOT, "show", f"{UPGRADE}:{path}"], capture_output=True, text=True,
                          check=True).stdout for path in ("api/schema.sql", "deploy/managed/services.sql")]
    return old + [(ROOT / path).read_text() for path in os.environ["ESTIM_UPGRADE_FILES"].split()]


@pytest.fixture
def owner(cluster):
    with psycopg.connect(cluster, user="postgres", autocommit=True) as db:
        for text in installed():
            db.execute(cast(LiteralString, text))
        db.execute("SET search_path = estim, pg_catalog")
        yield db
        db.execute("DROP SCHEMA estim CASCADE")


def firm(db):
    return db.execute("INSERT INTO firms (name) VALUES ('Firma') RETURNING id").fetchone()[0]


def invent(root: Path) -> None:
    """One finished run of the project demo, and the built app."""
    d = root / "runs" / "demo" / RUN
    save(d / "bundle.json", {"meta": {"id": "demo", "name": "Demo", "addedAt": RUN},
                             "posts": [{"nr": "1.1", "sec": "1", "name": "Laddbox", "q": 6, "unit": "st", "t": 1.5}],
                             "krav": [{"id": "K1", "text": "Laddboxar monteras", "posts": ["1.1"]}]})
    save(d / "report.json", {"posts": 1, "hours": 9.0})
    save(d / "intake.json", {"files": []})
    save(d / "b" / "pages" / "D1-1.webp", b"RIFF....WEBP")
    save(root / "app" / "index.html", INDEX)
    save(root / "app" / "assets" / "main.js", b"export {}")


def tender(db, root, company, *, finished=True):
    slug = str(db.execute("INSERT INTO tenders (firm, name, run_id) VALUES (%s,'Demo',%s) RETURNING id",
                          (company, RUN if finished else None)).fetchone()[0])
    invent(root)
    (root / "runs/demo").rename(root / "runs" / slug)
    run = root / "runs" / slug / RUN
    if not finished:
        (run / "bundle.json").unlink()
        (run / "report.json").unlink()
    return slug


def assign(db, company, slug, account, role="editor"):
    db.execute("INSERT INTO assignments VALUES (%s,%s,%s,%s)", (company, slug, account, role))


@pytest.fixture
def public() -> str | None:
    """No --public, as on a developer's machine. tests/test_proxy.py puts an origin in its place."""
    return None


@pytest.fixture
def server(cluster, owner, tmp_path, google, public):
    data = Database(cluster + " user=estim_app", tmp_path / "runs", size=1)
    srv = serve.server(data, tmp_path / "projects", app=tmp_path / "app", public=public, google=google.google())
    threading.Thread(target=srv.serve_forever, args=(0.01,), daemon=True).start()
    try:
        yield srv
    finally:
        srv.shutdown()
        srv.server_close()


@pytest.fixture
def site(server):
    return server.server_address[1], server.database


def account(google, name):
    email, password = f"{name}@example.test", secrets.token_urlsafe(24)
    uid = google.add(email, password, verified=True)
    return uid, {"email": email, "password": password}


def sign_in(port, credentials):
    client = Client(port)
    return client.login(**credentials), client


def enrol(db, google, company, name, role="member"):
    """An account whose person belongs to the company: the person's id, and the email and password."""
    uid, credentials = account(google, name)
    pid = db.execute("INSERT INTO people (issuer,uid) VALUES (%s,%s) RETURNING id", (PROJECT, uid)).fetchone()[0]
    db.execute("INSERT INTO memberships VALUES (%s,%s,%s)", (company, pid, role))
    return pid, credentials


def member(db, google, port, company, name, role="member"):
    pid, credentials = enrol(db, google, company, name, role)
    status, client = sign_in(port, credentials)
    assert status == 200
    return pid, client


def edit(pid, value):
    return {"by": str(pid), "id": str(uuid.uuid4()), "kind": "note", "key": "1.1", "run_id": RUN, "value": value}


def test_identical_tenders_restrict_every_route_and_retry_to_the_assignment(site, owner, google, tmp_path):
    port, data = site
    a, b = firm(owner), firm(owner)
    one, two = tender(owner, tmp_path, a), tender(owner, tmp_path, b)
    pending = tender(owner, tmp_path, a, finished=False)
    pid, user = member(owner, google, port, a, "estimator")
    other, outsider = member(owner, google, port, b, "other")
    _, admin = member(owner, google, port, a, "admin", "admin")
    view, viewer = member(owner, google, port, a, "viewer")
    assign(owner, a, one, pid)
    assign(owner, a, pending, pid)
    assign(owner, a, one, view, "viewer")
    assign(owner, b, two, other)
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        assign(owner, b, one, other)
    base = f"/api/projects/{one}"
    log = base + "/changes"
    note = edit(pid, "Private A")
    assert user("POST", log, note)[0] == 201
    assert user("POST", log, note)[0] == 200
    assert outsider("POST", f"/api/projects/{two}/changes",
                    {**edit(other, "Private B"), "id": note["id"]})[0] == 201
    for client, expected in [(user, {one, pending}), (admin, set()), (outsider, {two}), (viewer, {one})]:
        assert {p["id"] for p in json.loads(client("GET", "/api/projects")[2])} == expected
        assert (b"Private A" in client("GET", "/api/changes")[2]) == (one in expected)
        assert (b"Private B" in client("GET", "/api/changes")[2]) == (two in expected)
        assert (b"Private A" in client("GET", f"/api/changes?slug={one}")[2]) == (one in expected)
        for path in [base, base + "/state", base + "/labels", f"/b/{one}/pages/D1-1.webp", base + "/runs/" + RUN]:
            assert client("GET", path)[0] == (200 if one in expected else 403), path
        if client != user:
            assert client("POST", log, edit(view, "forbidden"))[0] == 403
            assert client("DELETE", base)[0] == 403
            assert client("GET", f"/api/projects/{pending}/runs/{RUN}")[0] == 403
            for action in ("cancel", "retry"):
                assert client("POST", f"{base}/runs/{RUN}/{action}")[0] == 403
    assert user("POST", f"{base}/runs/{RUN}/cancel")[0] == 409
    assert json.loads(viewer("GET", base + "/state")[2])["state"]["notes"]["1.1"] == "Private A"
    assert user("GET", f"/b/{one}/../../{two}/{RUN}/bundle.json")[0] == 403
    assert user("GET", f"/api/projects/{one}/runs/..%2F{two}%2F{RUN}")[0] == 404
    assert user("POST", log, edit(other, "wrong account"))[0] == 401
    assert Client(port, user.cookie)("POST", log, note)[0] == 401
    assert user("POST", base, {})[0] == 403
    assert user("GET", f"/api/projects/{pending}/runs/{RUN}")[0] == 200
    (tmp_path / "runs" / one / "linked").symlink_to(tmp_path / "runs" / two / RUN)
    assert user("GET", base + "/runs/linked")[0] == 404
    # The same physical connection also denies reads with no context after a rollback.
    with pytest.raises(RuntimeError), data.request(user.cookie) as scoped:
        assert len(scoped.changes()) == 1
        raise RuntimeError
    with data.pool.connection() as db:
        for table in ("memberships", "assignments", "tenders", "changes"):
            assert db.execute(f"SELECT * FROM {table}").fetchall() == []
    with pytest.raises(psycopg.errors.InsufficientPrivilege), data.request(viewer.cookie) as scoped:
        scoped.add(one, RUN, edit(view, "forbidden"), "viewer@example.test")


def test_only_the_tender_owner_can_assign_a_current_member_and_revoke_them(site, owner, google, tmp_path):
    port, _ = site
    a, b = firm(owner), firm(owner)
    slug = tender(owner, tmp_path, a)
    pid, user = member(owner, google, port, a, "owner")
    _, admin = member(owner, google, port, a, "admin", "admin")
    _, outsider = member(owner, google, port, b, "other")
    assign(owner, a, slug, pid, "owner")
    path = f"/api/projects/{slug}"
    access = path + "/members"
    uid = google.account("admin@example.test")["localId"]
    foreign = google.account("other@example.test")["localId"]
    assert admin("POST", access, {"uid": uid, "role": "editor"})[0] == 403
    assert user("POST", access, {"uid": foreign, "role": "viewer"})[0] == 403
    assert outsider("GET", path)[0] == 403
    assert user("POST", access, {"uid": uid, "role": "owner"})[0] == 403
    assert user("POST", access, {"uid": uid, "role": "editor"})[0] == 204
    assert admin("GET", path)[0] == 200
    assert admin("POST", access, {"uid": uid, "role": "editor"})[0] == 403
    assert user("DELETE", access, {"uid": uid})[0] == 204
    assert admin("GET", path)[0] == 401


def test_an_invitation_lets_in_only_the_person_it_is_for_once_and_within_a_day(site, owner, google):
    port, company = site[0], firm(owner)
    _, admin = member(owner, google, port, company, "admin", "admin")
    people = [account(google, name)[1] for name in ("new", "other")]
    new, other = [{**who, "invitation": json.loads(admin("POST", f"/api/firms/{company}/members", {
        "email": who["email"]})[2])["invitation"]} for who in people]

    def enter(who):
        return Client(port)("POST", "/api/login", who)[0]
    assert enter({**other, "invitation": new["invitation"]}) == 403
    assert [enter(new), enter(new)] == [200, 403]
    assert owner.execute("SELECT role FROM memberships ORDER BY role").fetchall() == [("admin",), ("member",)]
    owner.execute("UPDATE invitations SET expires = expires - interval '1 day'")
    assert enter(other) == 403


def test_an_editor_sets_the_bid_status_a_viewer_reads_it_and_another_firm_does_neither(site, owner, google, tmp_path):
    port, data = site
    a, b = firm(owner), firm(owner)
    one = tender(owner, tmp_path, a)
    pid, editor = member(owner, google, port, a, "editor")
    view, viewer = member(owner, google, port, a, "viewer")
    _, outsider = member(owner, google, port, b, "other")
    assign(owner, a, one, pid)
    assign(owner, a, one, view, "viewer")
    status = f"/api/projects/{one}/status"

    def bids(client):
        return {p["id"]: p["bid"] for p in json.loads(client("GET", "/api/projects")[2])}

    assert bids(editor) == {one: None}
    sent = {"status": "submitted", "amount": 7826738, "day": "2026-12-21", "note": "Förbehåll om tidplanen"}
    code, _, body = editor("POST", status, sent)
    assert code == 200 and json.loads(body) == {**sent, "reason": None}
    assert bids(viewer) == bids(editor) == {one: {**sent, "reason": None}}
    assert viewer("POST", status, {"status": "won"})[0] == 403
    assert outsider("POST", status, {"status": "won"})[0] == 403
    assert bids(outsider) == {}
    for wrong in ({"status": "new", "note": "Ny"}, {"status": "calculating", "amount": 1},
                  {"status": "declined", "reason": "price"}, {"status": "sold"},
                  {"status": "won", "day": "21 dec 2026"}, {"status": "won", "amount": 1.5},
                  {"status": "won", "note": ""}, {"status": "won", "who": "me"}, ["won"],
                  {"status": "won", "amount": 10**20}, {"status": "lost", "note": "a\x00b"},
                  {"status": "lost", "reason": "capacity"}):
        assert editor("POST", status, wrong)[0] == 400, wrong
    # A lost or declined bid keeps the sum and day it was submitted with (map §3, §7.3).
    lost = {"status": "lost", "amount": 7826738, "day": "2026-12-21", "reason": "price", "note": None}
    assert editor("POST", status, lost)[0] == 200
    assert bids(viewer)[one] == lost
    declined = {**lost, "status": "declined", "reason": "capacity"}
    assert editor("POST", status, declined)[0] == 200
    assert bids(viewer)[one] == declined
    with data.request(outsider.cookie) as scoped:
        assert scoped.db.execute("SELECT * FROM bid_status").fetchall() == []
        with pytest.raises(NoAccess):
            scoped.set_bid(one, {"status": "won"})
    with pytest.raises(psycopg.errors.InsufficientPrivilege), data.request(viewer.cookie) as scoped:
        scoped.db.execute("INSERT INTO bid_status (firm, tender, status, author) VALUES (%s,%s,'won',actor())",
                          (a, one))


@pytest.mark.parametrize("table", ["tenders", "firms", "reading_results"])    # of the last it reads some columns only
def test_the_api_does_not_start_while_a_table_it_reads_has_no_row_security(cluster, owner, tmp_path, table):
    url, name = cluster + " user=estim_app", sql.Identifier(table)
    owner.execute(sql.SQL("ALTER TABLE {} DISABLE ROW LEVEL SECURITY").format(name))
    with pytest.raises(ValueError, match="row security"):
        Database(url, tmp_path)
    owner.execute(sql.SQL("ALTER TABLE {} ENABLE ROW LEVEL SECURITY").format(name))
    Database(url, tmp_path).pool.close()


@contextmanager
def replica(cluster, root, *flags):
    env = {**os.environ, "DATABASE_URL": cluster + " user=estim_app", "ESTIM_DATA": str(root)}
    with subprocess.Popen([sys.executable, "-I", str(ROOT / "tests/replica.py"), "--port", "0", *flags],
                          stdout=subprocess.PIPE, text=True, env=env) as process:
        try:
            assert process.stdout
            started = re.search(r" on http://127\.0\.0\.1:(\d+)", process.stdout.readline())
            assert started
            yield int(started[1])
        finally:
            process.terminate()
