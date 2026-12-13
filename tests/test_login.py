"""Without a session the server gives out nothing but the app's own files, and with one a person is only themselves.
Driven over real HTTP: every route of the server's own table, the set-password link, log-in and log-out, the guess
limit and who a change is from. The accounts are invented, and each password is made fresh by the test."""
import json
import secrets
import socket
import sqlite3
import sys
import threading
import time
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from client import Client, logged_in  # noqa: E402

from api import accounts, serve  # noqa: E402
from api.store import Store  # noqa: E402
from pipeline import save  # noqa: E402

RUN = "20260101-000000"
EMAIL, NAME = "testa@example.com", "Testa Testsson"
# a value for each placeholder of the routes, naming what the world below holds
SAMPLE = {"slug": "demo", "run_id": RUN, "path": ["pages", "D1-1.webp"]}
INDEX = b"<!doctype html><title>Estim</title>"


def url(pattern: str) -> str:
    def one(w: str) -> str:
        if w.startswith("<*"):
            return "/".join(SAMPLE[w[2:-1]])
        return SAMPLE[w[1:-1]] if w.startswith("<") else w
    return "/".join(one(w) for w in pattern.split("/"))


def change(kind, key, value, **kw):
    return {"id": str(uuid.uuid4()), "run_id": RUN, "kind": kind, "key": key, "value": value, **kw}


def fresh() -> str:
    return secrets.token_urlsafe(16)


@pytest.fixture
def world(tmp_path):
    d = tmp_path / "runs" / "demo" / RUN
    save(d / "bundle.json", {"meta": {"id": "demo", "name": "Demo", "addedAt": RUN},
                             "posts": [{"nr": "1.1", "sec": "1", "name": "Laddbox", "q": 6, "unit": "st", "t": 1.5}],
                             "krav": [{"id": "K1", "text": "Laddboxar monteras", "posts": ["1.1"]}]})
    save(d / "report.json", {"posts": 1, "hours": 9.0})
    save(d / "intake.json", {"files": []})
    save(d / "b" / "pages" / "D1-1.webp", b"RIFF....WEBP")
    save(tmp_path / "app" / "index.html", INDEX)
    save(tmp_path / "app" / "assets" / "main.js", b"export {}")
    srv = serve.server(Store(tmp_path / "runs", tmp_path / "state"), tmp_path / "projects", app=tmp_path / "app")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv
    srv.shutdown()
    srv.server_close()


def test_the_routes_a_browser_without_a_session_reaches_are_log_in_set_password_and_the_app_s_files():
    named = {("POST", "/api/login"), ("POST", "/api/password"), ("GET", "/<*path>")}
    assert named == serve.OPEN


def test_every_route_of_the_server_answers_401_without_a_session_and_is_reached_with_one(world):
    anyone, (person, _) = Client(world.server_address[1]), logged_in(world)
    routes = sorted(serve.ROUTES, key=lambda r: r[1] == "/api/logout")     # log-out last: it ends the session
    for method, pattern, _ in routes:
        if (method, pattern) in serve.OPEN:
            continue
        status, _, body = anyone(method, url(pattern))
        assert (status, json.loads(body)) == (401, {"error": "log in first"}), f"{method} {pattern} without a session"
        assert person(method, url(pattern))[0] != 401, f"{method} {pattern} with a session"


@pytest.mark.parametrize("method", ["GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE"])
def test_any_method_on_any_path_but_the_app_s_files_gets_401_without_a_session(world, method):
    anyone = Client(world.server_address[1])
    for path in ["/api/projects", "/api/changes?slug=demo", "/api/nothing", "/b", "/b/demo/pages/D1-1.webp",
                 "/b/demo/../run.json", "/b/demo/%2e%2e/%2e%2e/%2e%2e/state/estim.db", "/api/projects/demo/state",
                 f"/api/projects/demo/runs/{RUN}", f"/api/projects/demo/runs/{RUN}/cancel",
                 f"/api/projects/demo/runs/{RUN}/retry", "/api/projects/brf-ny", "/api/me", "/api/logout"]:
        status, _, body = anyone(method, path)
        assert (status, body) == (401, b'{"error": "log in first"}' if method != "HEAD" else b""), f"{method} {path}"
    if method == "HEAD":                                                    # http.client reads no body after HEAD
        with socket.create_connection(("127.0.0.1", world.server_address[1])) as raw:
            raw.sendall(f"HEAD /api/projects HTTP/1.0\r\nHost: 127.0.0.1:{world.server_address[1]}\r\n\r\n".encode())
            answer = b"".join(iter(lambda: raw.recv(65536), b""))
        assert answer.startswith(b"HTTP/1.0 401") and answer.endswith(b"\r\n\r\n")
    assert not world.projects.exists()                                       # no upload was stored


def test_the_app_s_files_are_open_and_a_path_that_leaves_them_is_refused(world):
    anyone = Client(world.server_address[1])
    for path in ["/", "/projekt", "/p/demo/oversikt", "/logga-in", "/losenord", "/nothing.js"]:
        assert anyone("GET", path)[::2] == (200, INDEX), path
    status, headers, body = anyone("GET", "/assets/main.js")
    assert (status, headers["Content-Type"], body) == (200, "text/javascript", b"export {}")
    for path in ["/../state/estim.db", "/%2e%2e/state/estim.db", "/assets/..%2f..%2fstate%2festim.db",
                 "/%2e%2e%2fruns%2fdemo%2f20260101-000000%2fbundle.json"]:
        assert anyone("GET", path)[0] == 403, path


def test_a_password_a_link_and_a_session_are_never_stored_or_logged_as_they_are(world, capfd):
    port, password = world.server_address[1], fresh()
    token = world.accounts.add(EMAIL, NAME)
    first, second = Client(port), Client(port)
    assert first.set_password(token, password) == 200
    assert second.login(EMAIL, password) == 200 and second.login(EMAIL, password + "x") == 401
    log = capfd.readouterr()
    assert "POST /api/login" in log.err                                     # the server's log is the one read here
    stored = b"".join(p.read_bytes() for p in (world.store.db.parent).iterdir())
    for secret in [password, token, first.cookie, second.cookie]:
        assert secret and secret not in log.out + log.err
        assert secret.encode() not in stored
    with sqlite3.connect(world.store.db) as db:
        assert db.execute("SELECT password FROM accounts").fetchone()[0].startswith("scrypt$")


def test_the_app_asks_for_the_length_of_password_the_server_takes():
    assert f"const MIN = {accounts.MIN_PASSWORD} " in (ROOT / "app" / "src" / "screens" / "SetPassword.tsx").read_text()


def test_a_link_sets_a_password_once_and_not_after_its_time_and_a_new_link_replaces_it(world, monkeypatch):
    port, password = world.server_address[1], fresh()
    token = world.accounts.add(EMAIL, NAME)
    first = Client(port)
    assert first.set_password(token, "elva tecken") == 400                # too short, and the link stays good
    assert first.set_password(token, password) == 200
    assert Client(port).set_password(token, fresh()) == 410                # the same link again
    assert Client(port).login(EMAIL, password) == 200                       # the password it set holds

    replaced = world.accounts.add("prova@example.com", "Prova Provsson")
    newest = world.accounts.add("prova@example.com", "Prova Provsson")
    assert Client(port).set_password(replaced, fresh()) == 410
    late = world.accounts.add("sena@example.com", "Sena Sensson")
    now = time.time()
    monkeypatch.setattr(accounts.time, "time", lambda: now + accounts.LINK_TTL + 1)
    assert Client(port).set_password(late, fresh()) == 410
    monkeypatch.undo()
    assert Client(port).set_password(newest, fresh()) == 200


def test_a_session_ends_at_log_out_at_its_end_and_when_the_password_is_set_again(world, monkeypatch):
    port = world.server_address[1]
    a, password = logged_in(world)
    b, c = Client(port), Client(port)
    assert b.login(EMAIL, password) == 200 and c.login(EMAIL, password) == 200
    assert a("POST", "/api/logout")[0] == 204
    assert a("GET", "/api/me")[0] == 401                                    # the same cookie, sent again
    assert b("GET", "/api/me")[:3:2] == (200, json.dumps({"email": EMAIL, "name": NAME}).encode())
    held = str(b.cookie)
    for forged in [secrets.token_urlsafe(32), f"{held}x", held[:-1], held.upper(), "", "; estim_session"]:
        assert Client(port, forged)("GET", "/api/me")[0] == 401, forged

    d = Client(port)
    assert d.set_password(world.accounts.add(EMAIL, NAME), fresh()) == 200
    assert b("GET", "/api/me")[0] == 401 and c("GET", "/api/me")[0] == 401
    assert d("GET", "/api/me")[0] == 200
    now = time.time()
    monkeypatch.setattr(accounts.time, "time", lambda: now + accounts.SESSION_TTL + 1)
    assert d("GET", "/api/me")[0] == 401


def test_the_cookie_is_http_only_same_site_and_secure_off_this_machine(world):
    body = {"token": world.accounts.add(EMAIL, NAME), "password": fresh()}
    status, headers, _ = Client(world.server_address[1])("POST", "/api/password", body)
    attrs = headers["Set-Cookie"].split("; ")[1:]
    assert status == 200 and attrs == ["Path=/", "HttpOnly", "SameSite=Lax", f"Max-Age={accounts.SESSION_TTL}"]
    world.loopback = False
    status, headers, _ = Client(world.server_address[1], origin="https://estim.example")(
        "POST", "/api/password", {"token": world.accounts.add(EMAIL, NAME), "password": fresh()},
        {"Host": "estim.example"})
    assert status == 200 and headers["Set-Cookie"].endswith("; Secure")


def test_a_change_and_an_upload_are_the_session_s_whatever_the_body_says(world, tmp_path):
    a, _ = logged_in(world)
    b, _ = logged_in(world, "prova@example.com", "Prova Provsson")
    to = "/api/projects/demo/changes"
    assert a("POST", to, change("signoff", "K1", {"ok": True}, who="Prova Provsson"))[0] == 201
    assert b("POST", to, change("override", "1.1", {"q": 3}, who=EMAIL))[0] == 201
    log = [json.loads(line) for line in a("GET", "/api/changes")[2].splitlines()]
    assert [(c["key"], c["who"]) for c in log] == [("K1", EMAIL), ("1.1", "prova@example.com")]
    by = json.loads(b("GET", "/api/projects/demo/state")[2])["by"]
    assert (by["signoff"], by["overrides"]) == ({"K1": NAME}, {"1.1": "Prova Provsson"})


@pytest.mark.parametrize("origin", ["http://evil.example", "null", None, "http://127.0.0.1:1", "http://localhost:{port}"])
def test_a_request_that_changes_anything_from_another_origin_is_refused(world, origin):
    port = world.server_address[1]
    a, password = logged_in(world)
    sent = {"Origin": origin.format(port=port) if origin else None}
    form = b"--x\r\nContent-Disposition: form-data; name=file; filename=a.pdf\r\n\r\n%PDF\r\n--x--\r\n"
    for path, body, ctype in [("/api/projects/demo/changes", json.dumps(change("override", "1.1", {"q": 3})), None),
                              ("/api/projects/brf-ny", form, "multipart/form-data; boundary=x"),
                              (f"/api/projects/demo/runs/{RUN}/retry", b"", None),
                              ("/api/logout", b"", None)]:
        status, _, _ = a.raw("POST", path, body if isinstance(body, bytes) else body.encode(),
                             {**sent, "Content-Type": ctype})
        assert status == 403, path
    status, _, _ = Client(port)("POST", "/api/login", {"email": EMAIL, "password": password}, sent)
    assert status == 403
    assert a("GET", "/api/changes")[:3:2] == (200, b"")                     # nothing stored, and still logged in
    assert not (world.projects / "brf-ny").exists()


def test_the_sixth_wrong_password_in_a_row_is_refused_unchecked_for_an_account_and_for_an_email_with_none(world):
    _, password = logged_in(world)
    guess = Client(world.server_address[1])

    def timed(email: str, password: str):
        t = time.perf_counter()
        status, _, body = guess("POST", "/api/login", {"email": email, "password": password})
        return status, body, time.perf_counter() - t
    for email in [EMAIL, "ingen@example.com"]:
        checked = [timed(email, fresh()) for _ in range(accounts.TRIES)]
        assert [a[:2] for a in checked] == [(401, b'{"error": "wrong email or password"}')] * accounts.TRIES
        status, body, took = timed(email, password)
        assert (status, body) == (429, b'{"error": "too many wrong passwords; wait a quarter of an hour"}')
        assert took < min(a[2] for a in checked) / 3                    # no password was hashed for it


def test_a_right_password_starts_the_count_again(world):
    _, password = logged_in(world)
    guess = Client(world.server_address[1])
    for _ in range(3):
        for _ in range(accounts.TRIES - 1):
            assert guess.login(EMAIL, fresh()) == 401
        assert guess.login(EMAIL, password) == 200


def test_one_address_is_refused_after_its_wrong_passwords_whatever_the_emails(world):
    _, password = logged_in(world)
    guess = Client(world.server_address[1])
    for i in range(accounts.TRIES_FROM):
        assert guess.login(f"n{i}@example.com", fresh()) == 401
    assert guess.login(EMAIL, password) == 429


def test_a_wrong_email_takes_as_long_as_a_wrong_password(world):
    logged_in(world)
    world.accounts.add("ny@example.com", "Ny Nysson")                     # an account whose password is not set yet

    def took(email: str) -> float:
        t = time.perf_counter()
        assert Client(world.server_address[1]).login(email, fresh()) == 401
        return time.perf_counter() - t
    known = min(took(EMAIL) for _ in range(4))
    for other in [[f"x{i}@example.com" for i in range(4)], ["ny@example.com"] * 4]:
        assert 0.5 < min(map(took, other)) / known < 2


def test_the_owner_makes_an_account_and_removes_it_with_a_command(world, capsys):
    port, password, state = world.server_address[1], fresh(), str(world.store.db.parent)
    serve.main(["user", "add", "Testa@Example.com", NAME, "--state", state, "--url", f"http://127.0.0.1:{port}/"])
    link = capsys.readouterr().out.split()[-1]
    assert link.startswith(f"http://127.0.0.1:{port}/losenord#")
    person = Client(port)
    assert person.set_password(link.split("#", 1)[1], password) == 200
    assert json.loads(person("GET", "/api/me")[2]) == {"email": EMAIL, "name": NAME}
    serve.main(["user", "remove", EMAIL, "--state", state])
    assert person("GET", "/api/me")[0] == 401 and Client(port).login(EMAIL, password) == 401


def test_a_first_start_on_a_database_from_before_adds_the_accounts_and_leaves_changes_and_pins(world, tmp_path):
    db = tmp_path / "before" / "estim.db"
    Store(world.store.runs, db.parent)
    with sqlite3.connect(db) as c:
        c.execute("INSERT INTO pins VALUES ('demo', ?)", (RUN,))
        c.execute("INSERT INTO changes (id, slug, run_id, at, kind, key, value, who, post) VALUES "
                  "(?, 'demo', ?, '2026-12-01T10:00:00.000+00:00', 'note', '1.1', '\"Kolla\"', 'E', 'null')",
                  (str(uuid.uuid4()), RUN))
    with sqlite3.connect(db) as c:
        before = [c.execute(f"SELECT * FROM {t}").fetchall() for t in ("changes", "pins")]
    serve.server(Store(world.store.runs, db.parent), tmp_path / "projects").server_close()
    with sqlite3.connect(db) as c:
        assert c.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert [c.execute(f"SELECT * FROM {t}").fetchall() for t in ("changes", "pins")] == before
        assert {t for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'")} >= {
            "changes", "pins", "accounts", "links", "sessions"}
