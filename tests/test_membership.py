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


def built(root: Path) -> None:
    """The built app."""
    save(root / "app" / "index.html", INDEX)
    save(root / "app" / "assets" / "main.js", b"export {}")


def tender(db, company, account) -> tuple[str, str]:
    """A tender the account uploaded to the company, waiting to be read: its id and its reading's."""
    slug = db.execute("INSERT INTO tenders (firm, name, managed) VALUES (%s,'Demo',true) RETURNING id",
                      (company,)).fetchone()[0]
    assign(db, company, slug, account, "owner")
    suffix = uuid.uuid4().hex[:20]
    db.execute("INSERT INTO firm_buckets VALUES (%s,%s) ON CONFLICT DO NOTHING", (company, suffix))
    db.execute("INSERT INTO tender_creators VALUES (%s,%s)", (company, account))
    db.execute("INSERT INTO reading_grants VALUES (%s,%s)", (company, account))
    db.execute("INSERT INTO uploads (firm, tender, person, request, suffix, state)"
               " SELECT firm, %s, %s, %s, suffix, 'sealed' FROM firm_buckets WHERE firm = %s",
               (slug, account, uuid.uuid4(), company))
    run = db.execute("INSERT INTO jobs (firm, tender, person, suffix, inputs, state)"
                     " SELECT firm, tender, person, suffix, '[]', 'queued' FROM uploads WHERE tender = %s RETURNING id",
                     (slug,)).fetchone()[0]
    return str(slug), str(run)


def assign(db, company, slug, account, role="editor"):
    db.execute("INSERT INTO assignments VALUES (%s,%s,%s,%s)", (company, slug, account, role))


@pytest.fixture
def public() -> str | None:
    """No --public, as on a developer's machine. tests/test_proxy.py puts an origin in its place."""
    return None


@pytest.fixture
def server(cluster, owner, tmp_path, google, public):
    srv = serve.server(Database(cluster + " user=estim_app", size=1), google.google(), app=tmp_path / "app",
                       public=public)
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


def test_a_tender_is_there_for_those_assigned_to_it_and_each_does_only_what_their_role_may(site, owner, google):
    """Two firms with a tender of the same name. Who may delete one, download its files and correct it is in
    tests/test_managed_service.py, and who may set its bid status is below."""
    port, data = site
    a, b = firm(owner), firm(owner)
    (pid, user), (edits, editor), (view, viewer), (_, boss), (other, outsider) = (
        member(owner, google, port, company, name, role) for company, name, role in [
            (a, "owner", "member"), (a, "editor", "member"), (a, "viewer", "member"), (a, "admin", "admin"),
            (b, "other", "admin")])
    (one, run), (two, theirs) = tender(owner, a, pid), tender(owner, b, other)
    assign(owner, a, one, edits)
    assign(owner, a, one, view, "viewer")
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        assign(owner, b, one, other)
    enrol(owner, google, a, "colleague")
    at, colleague = f"/api/projects/{one}", {"uid": google.account("colleague@example.test")["localId"]}
    everyone = {"owner": user, "editor": editor, "viewer": viewer, "admin": boss, "outsider": outsider}
    for name, client in everyone.items():
        assigned = name in ("owner", "editor", "viewer")
        assert [p["id"] for p in json.loads(client("GET", "/api/projects")[2])] == (
            [one] if assigned else [two] if name == "outsider" else []), name
        assert client("GET", f"{at}/runs/{run}")[0] == (200 if assigned else 403), name
    assert user("GET", f"{at}/runs/{theirs}")[0] == 404
    # The cookie alone, as from a tab that knows no session, reads no tender and changes nothing.
    bare = Client(port, user.cookie)
    assert (bare("GET", f"{at}/runs/{run}")[0], bare("POST", f"{at}/runs/{run}/cancel")[0]) == (403, 401)

    member_of_firm = f"/api/firms/{a}/members"
    for method, path, body, may in [
            ("POST", f"{at}/runs/{run}/retry", None, {"owner": 409}),    # the reading waits already
            ("POST", f"{at}/runs/{run}/cancel", None, {"owner": 202}),
            ("POST", f"{at}/members", {**colleague, "role": "viewer"}, {"owner": 204}),
            ("DELETE", f"{at}/members", colleague, {"owner": 204}),
            ("POST", member_of_firm, {"email": "other@example.test"}, {"admin": 201}),
            ("DELETE", member_of_firm, colleague, {"admin": 204})]:
        for name in ("outsider", "viewer", "editor", "admin", "owner"):
            assert everyone[name](method, path, body)[0] == may.get(name, 403), (name, method, path)
    assert json.loads(user("GET", f"{at}/runs/{run}")[2])["reason"] == "cancelled"

    # The same physical connection also denies reads with no context after a rollback.
    with pytest.raises(RuntimeError), data.request(user.cookie) as scoped:
        assert len(scoped.listed()) == 1
        raise RuntimeError
    with data.pool.connection() as db:
        for table in ("memberships", "assignments", "tenders", "uploads", "job_status"):
            assert db.execute(f"SELECT * FROM {table}").fetchall() == []


def test_a_tender_not_marked_as_managed_is_refused_on_every_route_and_is_in_no_list(site, owner, google):
    port, _ = site
    company = firm(owner)
    pid, user = member(owner, google, port, company, "owner")
    slug, run = tender(owner, company, pid)
    own = [(method, pattern.replace("<slug>", slug).replace("<run_id>", run).replace("<action>", "export")
            .replace("<*path>", "manifest.json")) for method, pattern, _ in serve.ROUTES if "<slug>" in pattern]
    owner.execute("UPDATE tenders SET managed = false")
    assert len(own) > 10 and [(*route, code) for route in own if (code := user(*route, {})[0]) != 403] == []
    owner.execute("DELETE FROM jobs")
    assert user("GET", "/api/projects")[2] == b"[]"


def test_only_the_tender_owner_can_assign_a_current_member_and_revoke_them(site, owner, google):
    port, _ = site
    a, b = firm(owner), firm(owner)
    pid, user = member(owner, google, port, a, "owner")
    _, admin = member(owner, google, port, a, "admin", "admin")
    member(owner, google, port, b, "other")
    slug, run = tender(owner, a, pid)
    path = f"/api/projects/{slug}/runs/{run}"
    access = f"/api/projects/{slug}/members"
    uid = google.account("admin@example.test")["localId"]
    foreign = google.account("other@example.test")["localId"]
    assert admin("POST", access, {"uid": uid, "role": "editor"})[0] == 403
    assert user("POST", access, {"uid": foreign, "role": "viewer"})[0] == 403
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
    google.set({"refuse": "Quota exceeded for project 111122223333."})
    refused = admin("POST", f"/api/firms/{company}/members", {"email": people[0]["email"]})
    assert (refused[0], refused[2]) == (502, b'{"error": "account lookup failed"}')    # and not in Google's words


def test_an_editor_sets_the_bid_status_a_viewer_reads_it_and_another_firm_does_neither(site, owner, google):
    port, data = site
    a, b = firm(owner), firm(owner)
    uploader, _ = enrol(owner, google, a, "uploader")
    one, _ = tender(owner, a, uploader)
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
def test_the_api_does_not_start_while_a_table_it_reads_has_no_row_security(cluster, owner, table):
    url, name = cluster + " user=estim_app", sql.Identifier(table)
    owner.execute(sql.SQL("ALTER TABLE {} DISABLE ROW LEVEL SECURITY").format(name))
    with pytest.raises(ValueError, match="row security"):
        Database(url)
    owner.execute(sql.SQL("ALTER TABLE {} ENABLE ROW LEVEL SECURITY").format(name))
    Database(url).pool.close()


@contextmanager
def replica(cluster, root, *flags):
    env = {**os.environ, "DATABASE_URL": cluster + " user=estim_app", "TMPDIR": str(root)}
    with subprocess.Popen([sys.executable, "-I", str(ROOT / "tests/replica.py"), "--port", "0", *flags],
                          stdout=subprocess.PIPE, text=True, env=env) as process:
        try:
            assert process.stdout
            started = re.search(r" on http://127\.0\.0\.1:(\d+)", process.stdout.readline())
            assert started
            yield int(started[1])
        finally:
            process.terminate()
