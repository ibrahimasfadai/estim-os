"""Private, disposable PostgreSQL cluster. No external URL, uploaded tender or email service."""
import json
import os
import secrets
import shutil
import subprocess
import sys
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from typing import LiteralString, cast

import psycopg
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from client import Client  # noqa: E402
from standin_identity import PROJECT  # noqa: E402
from test_login import RUN, invent  # noqa: E402

from api import serve  # noqa: E402
from api.postgres import Database  # noqa: E402


@pytest.fixture(scope="module")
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
                owner.execute("CREATE ROLE estim_app LOGIN")
                owner.execute("CREATE ROLE estim_worker LOGIN")
            yield url
        finally:
            subprocess.run(["pg_ctl", "-D", root, "-w", "stop"], check=True)
    finally:
        sock.rmdir()


@pytest.fixture
def owner(cluster):
    with psycopg.connect(cluster, user="postgres", autocommit=True) as db:
        db.execute(cast(LiteralString, (ROOT / "api/schema.sql").read_text()))
        db.execute("SET search_path = estim, pg_catalog")
        yield db
        db.execute("DROP SCHEMA estim CASCADE")


def firm(db):
    return db.execute("INSERT INTO firms (name) VALUES ('Firma') RETURNING id").fetchone()[0]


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
def site(cluster, owner, tmp_path, google, request):
    data = Database(cluster + " user=estim_app", tmp_path / "runs", size=getattr(request, "param", 1))
    srv = serve.server(data, tmp_path / "projects", app=tmp_path / "app", google=google.google())
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        yield srv.server_address[1], data
    finally:
        srv.shutdown()
        srv.server_close()


def account(google, name):
    email, password = f"{name}@example.test", secrets.token_urlsafe(24)
    uid = google.add(email, password, verified=True)
    return uid, {"email": email, "password": password}


def sign_in(port, credentials):
    client = Client(port)
    status, headers, body = client("POST", "/api/login", credentials)
    client.take(status, headers)
    if status == 200:
        client.headers["X-Estim-Session"] = json.loads(body)["session"]
    return status, client


def member(db, google, port, company, name, role="member"):
    uid, credentials = account(google, name)
    pid = db.execute("INSERT INTO people (issuer,uid) VALUES (%s,%s) RETURNING id", (PROJECT, uid)).fetchone()[0]
    db.execute("INSERT INTO memberships VALUES (%s,%s,%s)", (company, pid, role))
    status, client = sign_in(port, credentials)
    assert status == 200
    return pid, client


def edit(pid, value):
    return {"by": str(pid), "id": str(uuid.uuid4()), "kind": "note", "key": "1.1", "run_id": RUN, "value": value}


def test_only_firm_admins_can_look_up_an_existing_invitee(site, owner, google, capfd):
    port, _ = site
    a, b = firm(owner), firm(owner)
    _, admin = member(owner, google, port, a, "admin", "admin")
    _, other = member(owner, google, port, b, "other", "admin")
    _, colleague = member(owner, google, port, a, "colleague")
    uid, invited = account(google, "invited")
    url = f"/api/firms/{a}/members"
    address = {"email": "  INVITED@Example.test "}
    missing = {"email": "missing@example.test"}
    calls = len(google.calls)
    for client, expected in [(Client(port), 401), (other, 403), (colleague, 403)]:
        known = client("POST", url, address)
        assert known[0] == expected
        assert client("POST", url, missing)[::2] == known[::2]
    assert len(google.calls) == calls
    assert admin("POST", url, {**missing, "uid": uid})[0] == 400
    assert admin("POST", url, missing)[0] == 422
    assert not google.find(PROJECT, missing["email"])
    google.set({"block": invited["email"]})
    assert admin("POST", url, address)[0] == 422
    google.set({"unblock": invited["email"]})
    google.account(invited["email"])["emailVerified"] = False
    assert admin("POST", url, address)[0] == 422
    google.account(invited["email"])["emailVerified"] = True
    assert admin("POST", url, {"email": "colleague@example.test"})[0] == 409
    assert not owner.execute("SELECT FROM invitations").fetchall()
    status, headers, body = admin("POST", url, address)
    assert status == 201 and headers["Cache-Control"] == "no-store"
    result = json.loads(body)
    assert list(result) == ["invitation"]
    code = result["invitation"]
    row = owner.execute("""
        SELECT uid, firm, expires BETWEEN now() + interval '23 hours' AND now() + interval '24 hours', digest
        FROM invitations JOIN people ON person = id
    """).fetchone()
    assert row[:3] == (uid, a, True) and row[3] != code
    assert sign_in(port, {**invited, "invitation": code})[0] == 200
    assert not google.sent and not any("signUp" in call for call in google.calls)
    assert code not in capfd.readouterr().err


@pytest.mark.parametrize("known", [True, False])
def test_invitation_checks_authority_again_after_the_provider_lookup(site, owner, google, monkeypatch, known):
    port, _ = site
    company = firm(owner)
    manager, admin = member(owner, google, port, company, "admin", "admin")
    if known:
        account(google, "invited")
    path = f"/api/firms/{company}/members"
    address = {"email": "invited@example.test"}
    google.set({"outage": True})
    assert admin("POST", path, address)[0] == 503
    google.set({"outage": False})
    lookup = serve.Google.by_email

    def demote_while_waiting(provider, email):
        owner.execute("UPDATE memberships SET role = 'member' WHERE person = %s", (manager,))
        return lookup(provider, email)

    monkeypatch.setattr(serve.Google, "by_email", demote_while_waiting)
    assert admin("POST", path, address)[0] == 403
    assert not owner.execute("SELECT FROM invitations").fetchall()


@pytest.mark.parametrize("site", [2], indirect=True)
def test_only_the_invited_verified_account_can_redeem_once_even_in_a_race(site, google, owner):
    port, _ = site
    a, b = firm(owner), firm(owner)
    _, admin = member(owner, google, port, a, "admin", "admin")
    uid, invited = account(google, "invited")
    _, wrong = account(google, "other")
    url = f"/api/firms/{a}/members"
    assert sign_in(port, invited)[0] == 403
    assert admin("POST", f"/api/firms/{b}/members", {"uid": uid})[0] == 403
    status, _, body = admin("POST", url, {"uid": uid})
    assert status == 201
    code = json.loads(body)["invitation"]
    assert owner.execute("SELECT digest FROM invitations").fetchone()[0] != code
    assert sign_in(port, {**wrong, "uid": uid, "invitation": code})[0] == 403
    google.account(invited["email"])["emailVerified"] = False
    assert sign_in(port, {**invited, "invitation": code})[0] == 403
    google.account(invited["email"])["emailVerified"] = True
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: sign_in(port, {**invited, "invitation": code}), range(2)))
    assert sorted(s for s, _ in results) == [200, 403]
    user = next(c for s, c in results if s == 200)
    assert json.loads(user("GET", "/api/me")[2])["firms"] == [{"id": str(a), "name": "Firma", "role": "member"}]
    assert user("POST", url, {"uid": uid})[0] == 403
    assert admin("DELETE", url, {"uid": uid})[0] == 204
    assert user("GET", "/api/me")[0] == 401
    assert sign_in(port, {**invited, "invitation": code})[0] == 403
    fresh = json.loads(admin("POST", url, {"uid": uid})[2])["invitation"]
    owner.execute("UPDATE invitations SET expires = now()")
    assert sign_in(port, {**invited, "invitation": fresh})[0] == 403
    fresh = json.loads(admin("POST", url, {"uid": uid})[2])["invitation"]
    google.set({"delete": invited["email"]})
    _, replacement = account(google, "invited")
    assert sign_in(port, {**replacement, "invitation": fresh})[0] == 403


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


def test_switch_and_revoke_while_reading_block_old_tabs_and_queued_edits(site, owner, google, tmp_path):
    port, _ = site
    a = firm(owner)
    slug = tender(owner, tmp_path, a)
    pid, first = member(owner, google, port, a, "first")
    other, credentials = account(google, "second")
    second = owner.execute("INSERT INTO people (issuer,uid) VALUES (%s,%s) RETURNING id",
                           (PROJECT, other)).fetchone()[0]
    owner.execute("INSERT INTO memberships VALUES (%s,%s,'member')", (a, second))
    for person in (pid, second):
        assign(owner, a, slug, person)
    base = f"/api/projects/{slug}"
    queued = edit(pid, "first tab")
    old_cookie = first.cookie
    status, headers, body = first("POST", "/api/login", credentials)
    first.take(status, headers)
    assert status == 200 and first.cookie != old_cookie
    assert Client(port, old_cookie)("GET", base)[0] == 401
    assert first("GET", base)[0] == 401
    assert first("POST", base + "/changes", queued)[0] == 401
    first.headers["X-Estim-Session"] = json.loads(body)["session"]
    assert first("POST", base + "/changes", queued)[0] == 401
    assert first("GET", "/api/changes")[2] == b""
    assert first("GET", base + "/runs/" + RUN)[0] == 200
    owner.execute("DELETE FROM assignments WHERE person=%s", (second,))
    assert first("GET", base + "/runs/" + RUN)[0] == 401
    assert first("POST", base + "/changes", edit(second, "late"))[0] == 401
    assign(owner, a, slug, second)
    assert first("GET", base)[0] == 401
    assert owner.execute("SELECT count(*) FROM changes").fetchone() == (0,)


def test_api_refuses_the_schema_owner_and_missing_production_url(cluster, owner, tmp_path, monkeypatch):
    with pytest.raises(ValueError):
        Database(cluster + " user=postgres", tmp_path)
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("IDENTITY_URL")
    monkeypatch.setenv("ESTIM_DATA", str(tmp_path))
    with pytest.raises(SystemExit):
        serve.main(["--runs", str(tmp_path), "--port", "0"])


def test_revoke_before_status_is_returned(site, owner, google, tmp_path, monkeypatch):
    port, _ = site
    a = firm(owner)
    slug = tender(owner, tmp_path, a, finished=False)
    pid, user = member(owner, google, port, a, "reader")
    assign(owner, a, slug, pid)

    def while_reading(run):
        owner.execute("DELETE FROM memberships WHERE person = %s", (pid,))
        return {"run_id": run.name, "files": ["private.pdf"]}

    monkeypatch.setattr(serve.reading, "status", while_reading)
    status, _, body = user("GET", f"/api/projects/{slug}/runs/{RUN}")
    assert status == 403 and b"private.pdf" not in body


def test_private_browser_invitation_and_switch_with_a_waiting_change(site, owner, google, tmp_path):
    if not os.getenv("ESTIM_TEST_BROWSER"):
        pytest.skip("set ESTIM_TEST_BROWSER=1 to run Chromium on the local fixtures")
    port, _ = site
    subprocess.run(["node_modules/.bin/vite", "build", "--outDir", tmp_path / "app"], cwd=ROOT / "app",
                   env={**os.environ, "VITE_ESTIM_API": "/"}, check=True)
    a, b = firm(owner), firm(owner)
    manager, admin = member(owner, google, port, b, "admin", "admin")
    owner.execute("UPDATE firms SET name = 'Norr' WHERE id = %s", (b,))
    owner.execute("INSERT INTO memberships VALUES (%s,%s,'member'), (%s,%s,'admin')",
                  (a, manager, firm(owner), manager))
    uid, first = account(google, "first")
    other, second = account(google, "second")
    reader, viewer = account(google, "viewer")
    run = "20260101-120000"
    slug = str(owner.execute("INSERT INTO tenders (firm, name, run_id) VALUES (%s,'Demo',%s) RETURNING id",
                             (a, run)).fetchone()[0])
    folder = tmp_path / "runs" / slug
    shutil.copytree(ROOT / "app/e2e-live/runs/brf-lonnen", folder)
    bundle = folder / run / "bundle.json"
    result = json.loads(bundle.read_text())
    result["meta"]["id"] = slug
    result["anbud"].update({"exports": ["xlsx-form"], "sections": [{"id": "S1", "title": "Pris", "fields": []}]})
    bundle.write_text(json.dumps(result))
    for subject, company in [(uid, a), (other, b), (reader, a)]:
        pid = owner.execute("INSERT INTO people (issuer,uid) VALUES (%s,%s) RETURNING id",
                            (PROJECT, subject)).fetchone()[0]
        owner.execute("INSERT INTO memberships VALUES (%s,%s,'member')", (company, pid))
        if subject == reader:
            assign(owner, company, slug, pid, "viewer")
        if subject == uid:
            assign(owner, company, slug, pid)
            _, prior = sign_in(port, first)
            override = {**edit(pid, {"q": 10}), "kind": "override", "run_id": run}
            assert prior("POST", f"/api/projects/{slug}/changes", override)[0] == 201
            assert prior("POST", "/api/logout")[0] == 204
    path = f"/api/firms/{b}/members"
    expired = json.loads(admin("POST", path, {"email": first["email"]})[2])["invitation"]
    owner.execute("UPDATE invitations SET expires = now()")
    data = {"baseURL": f"http://127.0.0.1:{port}", "first": first, "second": second, "expired": expired, "slug": slug,
            "viewer": viewer, "standin": google.url,
            "revoke": {"uid": other, "path": path, "cookie": f"estim_session={admin.cookie}",
                       "session": admin.headers["X-Estim-Session"]}}
    subprocess.run(["node", "e2e-live/membership.mjs"], input=json.dumps(data), text=True, cwd=ROOT / "app",
                   check=True, timeout=60)
    assert not google.sent
    assert owner.execute("SELECT firm FROM memberships JOIN people ON id = person WHERE uid = %s AND firm <> %s",
                         (uid, a)).fetchall() == [(b,)]
    assert owner.execute("SELECT key, who FROM changes ORDER BY seq").fetchall() == [
        ("1.1", first["email"]), ("K2", first["email"])]


@contextmanager
def replica(cluster, root):
    env = {**os.environ, "DATABASE_URL": cluster + " user=estim_app", "ESTIM_DATA": str(root)}
    with subprocess.Popen([sys.executable, "-I", str(ROOT / "tests/replica.py"), "--port", "0"],
                          stdout=subprocess.PIPE, text=True, env=env) as process:
        try:
            assert process.stdout
            origin = process.stdout.readline().split(" on ")[1].split(",")[0]
            yield int(origin.split(":")[-1])
        finally:
            process.terminate()


def test_shared_limits_and_sessions_across_replicas_and_restarts(cluster, owner, tmp_path, google):
    company = firm(owner)
    (tmp_path / "runs").mkdir()
    with replica(cluster, tmp_path) as first, replica(cluster, tmp_path) as second:
        pid, signed_in = member(owner, google, first, company, "member")
        public = [Client(first), Client(second)]
        other = Client(second, signed_in.cookie, headers=signed_in.headers)
        assert json.loads(other("GET", "/api/me")[2])["id"] == str(pid)
        assert public[1]("GET", "/api/me")[0] == 401
        email = "unknown@example.test"
        with ThreadPoolExecutor(8) as pool:
            tries = list(pool.map(lambda i: public[i % 2].login(email, secrets.token_hex()), range(8)))
            resets = list(pool.map(lambda i: public[i % 2]("POST", "/api/reset", {"email": email})[0], range(6)))
        assert sorted(tries) == [401] * 5 + [429] * 3
        assert sorted(resets) == [202] * 3 + [429] * 3
        assert other("POST", "/api/logout")[0] == 204
        assert signed_in("GET", "/api/me")[0] == 401
        _, active = member(owner, google, first, company, "active")
    with replica(cluster, tmp_path) as restarted:
        guest = Client(restarted)
        assert Client(restarted, active.cookie)("GET", "/api/me")[0] == 200
        assert guest("GET", "/api/projects")[0] == 401
        assert Client(restarted, signed_in.cookie)("GET", "/api/me")[0] == 401
        before = len(google.calls)
        assert guest.login(email.upper(), secrets.token_hex()) == 429
        assert guest("POST", "/api/reset", {"email": email})[0] == 429
        assert len(google.calls) == before
        owner.execute("UPDATE attempts SET expires = now()")
        assert guest.login(email, secrets.token_hex()) == 401
        assert guest("POST", "/api/reset", {"email": email})[0] == 202


def test_provider_failure_returns_capacity_and_a_success_only_clears_its_email(cluster, owner, tmp_path, google):
    company = firm(owner)
    (tmp_path / "runs").mkdir()
    with replica(cluster, tmp_path) as first, replica(cluster, tmp_path) as second:
        a, b = Client(first), Client(second)
        uid, credentials = account(google, "member")
        pid = owner.execute("INSERT INTO people (issuer,uid) VALUES (%s,%s) RETURNING id", (PROJECT, uid)).fetchone()[0]
        owner.execute("INSERT INTO memberships VALUES (%s,%s,'member')", (company, pid))
        email = credentials["email"]
        google.set({"outage": True})
        assert a.login(email, secrets.token_hex()) == 503
        assert b("POST", "/api/reset", {"email": email})[0] == 503
        google.set({"outage": False})
        assert [a.login(email, secrets.token_hex()) for _ in range(4)] == [401] * 4
        assert b.login(email, credentials["password"]) == 200
        assert [a.login(email, secrets.token_hex()) for _ in range(5)] == [401] * 5
        for i in range(11):
            assert b.login(f"x{i}@example.test", secrets.token_hex()) == 401
        assert a.login("limit@example.test", secrets.token_hex()) == 429
        for i in range(10):
            assert a("POST", "/api/reset", {"email": f"x{i}@example.test"})[0] == 202
        assert b("POST", "/api/reset", {"email": email})[0] == 429


def test_managed_deletion_keeps_files_history_and_sessions_and_revocation_only_ends_its_target(
        site, owner, google, tmp_path):
    port, data = site
    a = firm(owner)
    slug = tender(owner, tmp_path, a)
    project = tmp_path / "projects" / slug
    project.mkdir(parents=True)
    (project / "upload.json").write_text("{}")
    run = tmp_path / "runs" / slug / RUN
    pid, user = member(owner, google, port, a, "owner")
    author, editor = member(owner, google, port, a, "editor")
    colleague, viewer = member(owner, google, port, a, "colleague")
    assign(owner, a, slug, pid, "owner")
    assign(owner, a, slug, author)
    assign(owner, a, slug, colleague, "viewer")
    base = f"/api/projects/{slug}"
    assert editor("POST", base + "/changes", edit(author, "keep this edit"))[0] == 201
    history = viewer("GET", "/api/changes")[2]
    assert b"keep this edit" in history
    bundle = (run / "bundle.json").read_bytes()
    assert user("DELETE", base)[0] == 403
    assert (project / "upload.json").read_text() == "{}"
    assert (run / "bundle.json").read_bytes() == bundle
    assert json.loads(user("GET", "/api/projects")[2])[0]["removable"] is False
    with pytest.raises(psycopg.errors.InsufficientPrivilege), data.request(user.cookie) as scoped:
        scoped.db.execute("DELETE FROM tenders WHERE id = %s", (slug,))
    for client in (user, editor, viewer):
        assert client("GET", "/api/changes")[::2] == (200, history)
    uid = google.account("editor@example.test")["localId"]
    assert user("DELETE", base + "/members", {"uid": uid})[0] == 204
    assert editor("GET", "/api/me")[0] == 401
    for client in (user, viewer):
        assert client("GET", "/api/changes")[::2] == (200, history)
