"""Without a session the server gives out nothing but the app's own files, and with one a person is only themselves.
Only a person the owner added in Google's console logs in, and one blocked or deleted there is out within a minute.
Driven over real HTTP against the stand-in of Google's log-in service, tests/standin_identity.py: every route of the
server's own table, log-in and log-out, the email that sets a password, Google blocking, deleting and not answering,
the guess limit and who a change is from. The accounts are invented, and each password is made fresh by the test."""
import gc
import json
import re
import secrets
import socket
import sqlite3
import sys
import threading
import time
import tracemalloc
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from client import Client, logged_in  # noqa: E402
from standin_identity import KEY, OTHER, OTHER_KEY, PROJECT, TOKEN, config  # noqa: E402

from api import identity, serve  # noqa: E402
from api.store import Store  # noqa: E402
from pipeline import save  # noqa: E402

RUN = "20260101-000000"
EMAIL = "testa@example.com"
# a value for each placeholder of the routes, naming what the world below holds
SAMPLE = {"firm": str(uuid.uuid4()), "slug": "demo", "run_id": RUN, "path": ["pages", "D1-1.webp"],
          "action": "export"}
INDEX = b"<!doctype html><title>Estim</title>"
WRONG = (401, b'{"error": "wrong email or password"}')
SAID_NO = (502, b'{"error": "Google\'s log-in service said no; the server\'s log says why"}')
NO_ANSWER = (503, b'{"error": "Google\'s log-in service does not answer"}')


def url(pattern: str) -> str:
    def one(w: str) -> str:
        if w.startswith("<*"):
            return "/".join(SAMPLE[w[2:-1]])
        return SAMPLE[w[1:-1]] if w.startswith("<") else w
    return "/".join(one(w) for w in pattern.split("/"))


def change(kind, key, value, **kw):
    return {"id": str(uuid.uuid4()), "run_id": RUN, "kind": kind, "key": key, "value": value, "by": EMAIL, **kw}


def fresh() -> str:
    return secrets.token_urlsafe(16)


def by_hand(port: int, request: str) -> bytes:
    """The whole answer to a request written byte for byte, as a client that is not http.client may write it; a server
    that holds the request unanswered fails it after 5 s."""
    with socket.create_connection(("127.0.0.1", port), timeout=5) as raw:
        raw.sendall(f"{request}\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode("latin-1"))
        return b"".join(iter(lambda: raw.recv(65536), b""))


def invent(root: Path) -> None:
    d = root / "runs" / "demo" / RUN
    save(d / "bundle.json", {"meta": {"id": "demo", "name": "Demo", "addedAt": RUN},
                             "posts": [{"nr": "1.1", "sec": "1", "name": "Laddbox", "q": 6, "unit": "st", "t": 1.5}],
                             "krav": [{"id": "K1", "text": "Laddboxar monteras", "posts": ["1.1"]}]})
    save(d / "report.json", {"posts": 1, "hours": 9.0})
    save(d / "intake.json", {"files": []})
    save(d / "b" / "pages" / "D1-1.webp", b"RIFF....WEBP")
    save(root / "app" / "index.html", INDEX)
    save(root / "app" / "assets" / "main.js", b"export {}")


def started(root: Path, google: identity.Google | None = None) -> serve.Server:
    srv = serve.server(Store(root / "runs", root / "state"), root / "projects", app=root / "app", google=google)
    threading.Thread(target=srv.serve_forever, args=(0.01,), daemon=True).start()
    return srv


@pytest.fixture
def world(tmp_path):
    invent(tmp_path)
    srv = started(tmp_path)
    yield srv
    srv.shutdown()
    srv.server_close()


@pytest.fixture
def later(monkeypatch):
    """The clock stopped on a whole second from the test's start; later(s) moves it s seconds on from there."""
    start = int(time.time())

    def to(seconds: int) -> None:
        monkeypatch.setattr(identity.time, "time", lambda: start + seconds)
    to(0)
    return to


def test_the_routes_a_browser_without_a_session_reaches_are_log_in_the_email_that_sets_a_password_and_the_app_s_files():
    named = {("POST", "/api/login"), ("POST", "/api/reset"), ("GET", "/<*path>")}
    assert named == serve.OPEN


def test_every_route_of_the_server_answers_401_without_a_session_and_is_reached_with_one_and_none_makes_an_account(
        world, google):
    anyone, (person, _) = Client(world.server_address[1]), logged_in(world)
    routes = sorted(serve.ROUTES, key=lambda r: r[1] == "/api/logout")     # log-out last: it ends the session
    for method, pattern, _ in routes:
        if (method, pattern) in serve.OPEN:
            continue
        status, _, body = anyone(method, url(pattern))
        assert (status, json.loads(body)) == (401, {"error": "log in first"}), f"{method} {pattern} without a session"
        assert person(method, url(pattern))[0] != 401, f"{method} {pattern} with a session"
    for method, pattern, _ in routes:
        for who in (anyone, person):
            who(method, url(pattern), {"email": "ny@example.com", "password": fresh()})
    assert [c for c in google.calls if "signUp" in c] == []


@pytest.mark.parametrize("method", ["GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE"])
def test_any_method_on_any_path_but_the_app_s_files_gets_401_without_a_session(world, method):
    anyone = Client(world.server_address[1])
    for path in ["/api/projects", "/api/changes?slug=demo", "/api/nothing", "/b", "/b/demo/pages/D1-1.webp",
                 "/b/demo/../run.json", "/b/demo/%2e%2e/%2e%2e/%2e%2e/state/estim.db", "/api/projects/demo/state",
                 f"/api/projects/demo/runs/{RUN}", f"/api/projects/demo/runs/{RUN}/cancel",
                 f"/api/projects/demo/runs/{RUN}/retry", "/api/projects/brf-ny", "/api/projects/demo", "/api/me",
                 "/api/logout", "/api/password", "/api/signup"]:
        status, _, body = anyone(method, path)
        assert (status, body) == (401, b'{"error": "log in first"}' if method != "HEAD" else b""), f"{method} {path}"
    if method == "HEAD":                                                    # http.client reads no body after HEAD
        answer = by_hand(world.server_address[1], "HEAD /api/projects HTTP/1.0")
        assert answer.startswith(b"HTTP/1.0 401") and answer.endswith(b"\r\n\r\n")
    assert not world.projects.exists()                                       # no upload was stored
    assert (world.store.runs / "demo" / RUN / "bundle.json").is_file()


def test_no_reply_but_the_app_s_files_may_be_kept_and_none_is_sniffed_runs_another_s_script_names_a_version_or_framed(
        world):
    anyone, (person, _) = Client(world.server_address[1]), logged_in(world)
    for method, pattern, _ in sorted(serve.ROUTES, key=lambda r: r[1] == "/api/logout"):
        for who in (anyone, person):
            status, headers, _ = who(method, url(pattern))
            said = (headers["X-Content-Type-Options"], headers["Content-Security-Policy"], headers["Cache-Control"],
                    headers["Server"])
            app = (method, pattern) == ("GET", "/<*path>")
            assert said == ("nosniff", "script-src 'self'; frame-ancestors 'none'", None if app else "no-store",
                            "estim"), (method, pattern, status)
    status, headers, _ = person("GET", "/api/projects", headers={"Host": "evil.example"})
    assert (status, headers["Cache-Control"]) == (403, "no-store")


def test_the_app_s_files_are_open_and_a_path_that_leaves_them_is_refused(world):
    anyone = Client(world.server_address[1])
    for path in ["/", "/projekt", "/p/demo/oversikt", "/logga-in", "/nothing.js"]:
        assert anyone("GET", path)[::2] == (200, INDEX), path
    status, headers, body = anyone("GET", "/assets/main.js")
    assert (status, headers["Content-Type"], body) == (200, "text/javascript", b"export {}")
    for path in ["/../state/estim.db", "/%2e%2e/state/estim.db", "/assets/..%2f..%2fstate%2festim.db",
                 "/%2e%2e%2fruns%2fdemo%2f20260101-000000%2fbundle.json"]:
        assert anyone("GET", path)[0] == 403, path


@pytest.mark.parametrize("protection", [True, False])
def test_a_person_the_owner_added_logs_in_and_anyone_else_is_refused(world, google, protection):
    """Alike whether Google's email enumeration protection is on, as in the pilot firm's project, or off."""
    port, password = world.server_address[1], fresh()
    google.add(EMAIL, password)
    google.set({"protection": protection})
    person = Client(port)
    assert person.login(" Testa@Example.COM ", password) == 200
    assert person("GET", "/api/me")[::2] == (200, json.dumps({"email": EMAIL}).encode())
    for email, said in [(EMAIL, password + "x"), (EMAIL, ""), ("ingen@example.com", password)]:
        stranger = Client(port)
        assert stranger("POST", "/api/login", {"email": email, "password": said})[::2] == WRONG, (email, said)
        assert stranger("GET", "/api/me")[0] == 401
    with sqlite3.connect(world.store.db) as db:
        assert db.execute("SELECT email FROM logins").fetchall() == [(EMAIL,)]


def closed_port() -> str:
    """host:port of a port nothing listens on."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return f"127.0.0.1:{s.getsockname()[1]}"


def test_a_password_and_google_s_tokens_and_key_are_never_stored_or_logged_and_the_session_only_as_its_hash(
        tmp_path, google, capfd, later):
    """Also where the server logs what Google said: a log-in, a reset and a session asked about while Google says no,
    and while it does not answer, by a 503 or on a port nothing listens on."""
    invent(tmp_path)
    google.add(EMAIL, password := fresh())
    srv = started(tmp_path)
    port = srv.server_address[1]
    first, second = Client(port), Client(port)
    try:
        assert first.login(EMAIL, password) == 200
        assert second.login(EMAIL, password) == 200 and second.login(EMAIL, password + "x") == 401
        assert first("GET", "/api/me")[0] == 200
        assert Client(port)("POST", "/api/reset", {"email": EMAIL})[0] == 202
        for i, (trouble, login, reset) in enumerate([({"refuse": "OPERATION_NOT_ALLOWED"}, SAID_NO, (202, b"{}")),
                                                     ({"outage": True}, NO_ANSWER, NO_ANSWER)]):
            google.set(trouble)
            later((i + 1) * identity.RECHECK)
            assert first("GET", "/api/me")[0] == 200                         # Google confirmed it under an hour ago
            assert Client(port)("POST", "/api/login", {"email": EMAIL, "password": password})[::2] == login
            assert Client(port)("POST", "/api/reset", {"email": EMAIL})[::2] == reset
            google.set({"refuse": None, "outage": False})
    finally:
        srv.shutdown()
        srv.server_close()
    closed = closed_port()
    srv = started(tmp_path, identity.Google(PROJECT, KEY, f"http://{closed}", closed))
    port = srv.server_address[1]
    try:
        later(3 * identity.RECHECK)
        assert Client(port, first.cookie)("GET", "/api/me")[0] == 200
        assert Client(port)("POST", "/api/login", {"email": EMAIL, "password": password})[::2] == NO_ANSWER
        assert Client(port)("POST", "/api/reset", {"email": EMAIL})[::2] == NO_ANSWER
    finally:
        srv.shutdown()
        srv.server_close()
    log = capfd.readouterr()
    assert "POST /api/login" in log.err                                     # the server's log is the one read here
    assert all(why in log.err for why in ("Google: OPERATION_NOT_ALLOWED", "Google: HTTP 503", "Connection refused"))
    stored = b"".join(p.read_bytes() for p in (tmp_path / "state").iterdir())
    assert len(google.issued) == 4
    for secret in [password, first.cookie, second.cookie, KEY, TOKEN, *google.issued]:
        assert secret and secret not in log.out + log.err
        assert secret.encode() not in stored
    with sqlite3.connect(tmp_path / "state" / "estim.db") as db:
        assert {identity.digest(c or "") for c in (first.cookie, second.cookie)} == {
            t for (t,) in db.execute("SELECT token FROM logins")}


def test_the_app_asks_for_the_length_of_password_google_takes():
    assert f"const MIN = {identity.MIN_PASSWORD} " in (ROOT / "app" / "src" / "screens" / "LogIn.tsx").read_text()


def test_a_blocked_person_is_out_within_a_minute_and_kept_out(world, google, later):
    a, password = logged_in(world)
    b = Client(world.server_address[1])
    assert b.login(EMAIL, password) == 200
    google.set({"block": EMAIL})
    assert a("GET", "/api/me")[0] == 200                                     # Google confirmed it under a minute ago
    later(identity.RECHECK)
    assert a("GET", "/api/projects")[0] == 401 and b("GET", "/b/demo/pages/D1-1.webp")[0] == 401
    assert a("GET", "/api/me")[0] == 401
    status, _, body = Client(world.server_address[1])("POST", "/api/login", {"email": EMAIL, "password": password})
    assert (status, body) == (403, b'{"error": "this account is blocked"}')
    google.set({"unblock": EMAIL})
    assert a("GET", "/api/me")[0] == 401                                    # its session stays ended
    assert Client(world.server_address[1]).login(EMAIL, password) == 200


def test_a_deleted_person_is_out_within_a_minute_and_refused_as_anyone_else(world, google, later):
    a, password = logged_in(world)
    google.set({"delete": EMAIL})
    later(identity.RECHECK - 1)
    assert a("GET", "/api/me")[0] == 200
    later(identity.RECHECK)
    assert a("GET", "/api/me")[0] == 401
    assert Client(world.server_address[1])("POST", "/api/login", {"email": EMAIL, "password": password})[::2] == WRONG


def test_a_person_whose_email_the_owner_changes_is_out_within_a_minute_and_logs_in_under_the_new_one(
        world, google, later):
    """A change is from the session's email, so a session goes on under no email but the account's."""
    a, password = logged_in(world)
    google.set({"email": [EMAIL, "ny@example.com"]})
    later(identity.RECHECK)
    assert a("GET", "/api/me")[0] == 401
    b = Client(world.server_address[1])
    assert b.login(EMAIL, password) == 401 and b.login("ny@example.com", password) == 200
    assert b("GET", "/api/me")[::2] == (200, json.dumps({"email": "ny@example.com"}).encode())


def test_a_session_is_asked_about_once_a_minute_and_not_on_every_request(world, google, later):
    a, _ = logged_in(world)
    lookups = lambda: len([c for c in google.calls if c.endswith("accounts:lookup")])  # noqa: E731
    asked = lookups()
    for _ in range(10):
        assert a("GET", "/api/me")[0] == 200
    assert lookups() == asked
    later(identity.RECHECK)
    for _ in range(10):
        assert a("GET", "/api/me")[0] == 200
    assert lookups() == asked + 1


def test_a_google_that_hangs_holds_up_one_request_of_a_session_a_minute_and_not_each(world, google, later,
                                                                                  monkeypatch):
    monkeypatch.setattr(identity, "TIMEOUT", 0.3)
    a, _ = logged_in(world)
    later(identity.RECHECK)
    google.set({"hang": 2})
    asked, answers = len(google.calls), []
    at_once = [threading.Thread(target=lambda: answers.append(a("GET", "/api/me")[0])) for _ in range(8)]
    for t in at_once:
        t.start()
    for t in at_once:
        t.join()
    assert answers == [200] * 8
    assert len(google.calls) == asked + 1    # one asked, for its token, which hangs; no other waited
    start = time.monotonic()
    for _ in range(5):
        assert a("GET", "/api/me")[0] == 200
    assert time.monotonic() - start < identity.TIMEOUT
    assert len(google.calls) == asked + 1
    later(2 * identity.RECHECK)
    assert a("GET", "/api/me")[0] == 200
    assert len(google.calls) == asked + 2


def test_requests_sent_at_once_after_an_idle_hour_keep_the_session_while_one_asks_google(world, google, later):
    """A tab left open over lunch: opening a project sends its requests at once, and only the one that asks Google may
    end the session."""
    a, _ = logged_in(world)
    later(identity.GRACE + 5)
    google.set({"hang": 0.5})
    answers: list[int] = []
    at_once = [threading.Thread(target=lambda: answers.append(a("GET", "/api/me")[0])) for _ in range(8)]
    for t in at_once:
        t.start()
    for t in at_once:
        t.join()
    assert answers == [200] * 8
    google.set({"hang": 0})
    assert a("GET", "/api/me")[0] == 200


def test_while_google_does_not_answer_a_session_holds_an_hour_after_google_last_confirmed_it(world, google, later):
    a, password = logged_in(world)
    google.set({"outage": True})
    later(identity.GRACE - 1)
    assert a("GET", "/api/me")[0] == 200
    later(identity.GRACE)
    assert a("GET", "/api/me")[0] == 200                                    # Google was asked a second ago
    later(identity.GRACE - 1 + identity.RECHECK)
    assert a("GET", "/api/me")[0] == 401
    google.set({"outage": False})
    assert a("GET", "/api/me")[0] == 401                                    # it does not come back
    assert Client(world.server_address[1]).login(EMAIL, password) == 200


def test_a_session_google_confirmed_again_holds_its_hour_from_then(world, google, later):
    a, _ = logged_in(world)
    later(identity.GRACE - 10)
    assert a("GET", "/api/me")[0] == 200                                    # confirmed now
    google.set({"outage": True})
    later(2 * identity.GRACE - 11)
    assert a("GET", "/api/me")[0] == 200
    later(2 * identity.GRACE - 11 + identity.RECHECK)
    assert a("GET", "/api/me")[0] == 401


def test_a_new_password_from_google_s_email_ends_the_sessions_started_before_it(world, google, later):
    port = world.server_address[1]
    a, old = logged_in(world)
    assert Client(port)("POST", "/api/reset", {"email": EMAIL})[0] == 202
    new = fresh()
    google.set({"follow": {"email": EMAIL, "password": new}})
    b = Client(port)
    assert b.login(EMAIL, new) == 200 and Client(port).login(EMAIL, old) == 401
    later(identity.RECHECK)
    assert a("GET", "/api/me")[0] == 401
    assert b("GET", "/api/me")[0] == 200


def test_a_session_ends_at_log_out_and_at_its_end(world, later):
    port = world.server_address[1]
    a, password = logged_in(world)
    b = Client(port)
    assert b.login(EMAIL, password) == 200
    assert a("POST", "/api/logout")[0] == 204
    assert a("GET", "/api/me")[0] == 401                                    # the same cookie, sent again
    assert b("GET", "/api/me")[0] == 200
    held = str(b.cookie)
    for forged in [secrets.token_urlsafe(32), f"{held}x", held[:-1], held.upper(), "", "; estim_session"]:
        assert Client(port, forged)("GET", "/api/me")[0] == 401, forged
    later(identity.SESSION_TTL)
    assert b("GET", "/api/me")[0] == 401


@pytest.mark.parametrize("outage", ["503", "closed"])
def test_when_google_does_not_answer_a_log_in_says_so_and_never_wrong_password_and_is_not_counted(
        tmp_path, google, outage):
    invent(tmp_path)
    google.add(EMAIL, password := fresh())
    if outage == "503":
        srv = started(tmp_path)
        google.set({"outage": True})
    else:
        closed = closed_port()
        srv = started(tmp_path, identity.Google(PROJECT, KEY, f"http://{closed}", closed))
    try:
        guess = Client(srv.server_address[1])
        for said in [password, fresh()] * 4:
            assert guess("POST", "/api/login", {"email": EMAIL, "password": said})[::2] == NO_ANSWER
            assert guess("POST", "/api/reset", {"email": EMAIL})[::2] == NO_ANSWER
        assert guess("GET", "/api/me")[0] == 401
    finally:
        srv.shutdown()
        srv.server_close()
    if outage == "503":
        google.set({"outage": False})
        srv = started(tmp_path)
        try:
            assert Client(srv.server_address[1]).login(EMAIL, password) == 200   # the tries were not counted
        finally:
            srv.shutdown()
            srv.server_close()


def test_the_answer_of_another_project_or_one_the_server_may_not_ask_is_refused(tmp_path, google, capfd):
    """IDENTITY_API_KEY of another project signs in that project's account; GOOGLE_CLOUD_PROJECT of another project is
    one the machine's identity has no role in. Neither logs anyone in, nor says wrong password."""
    invent(tmp_path)
    password = fresh()
    google.add(EMAIL, password)
    google.add(EMAIL, password, project=OTHER)
    for wrong in [identity.Google(PROJECT, OTHER_KEY, google.url, google.url[7:]),
                  identity.Google(OTHER, OTHER_KEY, google.url, google.url[7:]),
                  identity.Google(PROJECT, "not-a-key", google.url, google.url[7:])]:
        srv = started(tmp_path, wrong)
        try:
            guess = Client(srv.server_address[1])
            assert guess("POST", "/api/login", {"email": EMAIL, "password": password})[::2] == SAID_NO, wrong
            assert guess("GET", "/api/me")[0] == 401
        finally:
            srv.shutdown()
            srv.server_close()
        with sqlite3.connect(tmp_path / "state" / "estim.db") as db:
            assert db.execute("SELECT count(*) FROM logins").fetchone() == (0,)
    log = capfd.readouterr().err
    assert "IDENTITY_API_KEY is another project's" in log and "The caller does not have permission" in log


def lacking(change) -> dict:
    """README's config with one thing changed."""
    made = config()
    change(made)
    return made


@pytest.mark.parametrize(("config", "why"), [
    (lacking(lambda c: c["client"]["permissions"].update(disabledUserSignup=False)), "self sign-up is open"),
    (lacking(lambda c: c["passwordPolicyConfig"]["passwordPolicyVersions"][0]["customStrengthOptions"].update(
        minPasswordLength=7)), "the password policy does not require 8 characters"),
    (lacking(lambda c: c["passwordPolicyConfig"].update(passwordPolicyEnforcementState="OFF")), "the password policy"),
    (lacking(lambda c: c["passwordPolicyConfig"].update(forceUpgradeOnSignin=False)), "also at sign-in"),
    (lacking(lambda c: c.pop("passwordPolicyConfig")), "the password policy"),
    ({}, "self sign-up is open"),
])
def test_no_one_logs_in_while_google_s_project_lets_anyone_make_an_account_or_takes_a_short_password(
        world, google, capfd, config, why):
    password = fresh()
    google.add(EMAIL, password)
    google.set({"config": config})
    guess = Client(world.server_address[1])
    assert guess("POST", "/api/login", {"email": EMAIL, "password": password})[::2] == SAID_NO
    assert "accounts:signInWithPassword" not in " ".join(google.calls)    # the password never went to Google
    assert why in capfd.readouterr().err
    google.reset()
    google.add(EMAIL, password)
    assert guess.login(EMAIL, password) == 200


@pytest.mark.parametrize("protection", [True, False])
def test_forgot_password_asks_google_for_its_email_in_swedish_and_tells_no_one_which_emails_have_an_account(
        world, google, protection):
    """Alike whether Google's email enumeration protection is on, or off, where Google says which emails have none and
    which are blocked."""
    google.set({"protection": protection})
    anyone = Client(world.server_address[1])
    google.add(EMAIL, fresh())
    google.add("spärrad@example.com", fresh())
    google.add("full@example.com", fresh())
    google.set({"block": "spärrad@example.com"})
    google.set({"exceed": "full@example.com"})                             # Google's own limit for the account
    for email in [" Testa@Example.com", "ingen@example.com", "spärrad@example.com", "full@example.com"]:
        assert anyone("POST", "/api/reset", {"email": email})[::2] == (202, b"{}"), email
    assert [(s["email"], s["locale"]) for s in google.sent] == [(EMAIL, "sv")]
    assert [anyone("POST", "/api/reset", {"email": "full@example.com"})[0] for _ in range(3)] == [202, 202, 429]
    for body in [{"email": "ingen"}, {"email": "x" * 243 + "@example.com"}, {"mail": EMAIL}, {"email": 1}]:
        assert anyone("POST", "/api/reset", body)[0] == 400, body
    assert anyone("GET", "/api/me")[0] == 401


def test_the_cookie_is_http_only_same_site_and_secure_off_this_machine(world, google):
    google.add(EMAIL, password := fresh())
    status, headers, _ = Client(world.server_address[1])("POST", "/api/login", {"email": EMAIL, "password": password})
    attrs = headers["Set-Cookie"].split("; ")[1:]
    assert status == 200 and attrs == ["Path=/", "HttpOnly", "SameSite=Lax", f"Max-Age={identity.SESSION_TTL}"]
    world.loopback = False
    status, headers, _ = Client(world.server_address[1], origin="https://estim.example")(
        "POST", "/api/login", {"email": EMAIL, "password": password}, {"Host": "estim.example"})
    assert status == 200 and headers["Set-Cookie"].endswith("; Secure")


def test_a_hundred_connections_at_once_are_each_answered_within_a_second(world):
    port, together = world.server_address[1], threading.Barrier(100)

    def knock(_) -> tuple[int, float]:
        together.wait()
        t = time.perf_counter()
        return Client(port)("GET", "/api/me")[0], time.perf_counter() - t
    with ThreadPoolExecutor(100) as pool:
        got = list(pool.map(knock, range(100)))
    assert [s for s, _ in got] == [401] * 100
    assert max(t for _, t in got) < 1                       # a connection the kernel dropped is tried again after 1 s


def test_a_connection_that_sends_its_headers_and_no_body_or_nothing_at_all_is_closed_at_the_limit(world, monkeypatch):
    """The limit is a minute at most; the test shortens it to a second. Without it each such connection holds a thread
    for ever."""
    assert serve.Handler.timeout is not None and serve.Handler.timeout <= 60
    monkeypatch.setattr(serve.Handler, "timeout", 1)
    port = world.server_address[1]
    headers = socket.create_connection(("127.0.0.1", port), timeout=5)
    headers.sendall(f"POST /api/login HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nOrigin: http://127.0.0.1:{port}\r\n"
                    "Content-Type: application/json\r\nContent-Length: 1000\r\n\r\n".encode())
    nothing = socket.create_connection(("127.0.0.1", port), timeout=5)
    t = time.monotonic()
    for s in (headers, nothing):
        with s:
            assert s.recv(1) == b""
    assert time.monotonic() - t < 3


def test_a_page_of_another_site_that_reaches_this_machine_by_a_name_of_its_own_is_refused(world):
    a, _ = logged_in(world)
    port = world.server_address[1]
    for host in ["evil.example", f"evil.example:{port}", f"127.0.0.1.evil.example:{port}", "localhost.evil.example"]:
        assert a("GET", "/api/projects", headers={"Host": host})[0] == 403, host
        assert a("GET", "/p/demo", headers={"Host": host})[0] == 403, host
        to, sent = "/api/projects/demo/changes", {"Host": host, "Origin": f"http://{host}"}
        assert a("POST", to, change("override", "1.1", {"q": 3}), sent)[0] == 403, host
    assert a("GET", "/api/changes")[:3:2] == (200, b"")                     # nothing stored


def test_a_change_and_an_upload_are_the_session_s_whatever_the_body_says_and_its_email_names_who(world):
    a, _ = logged_in(world)
    b, _ = logged_in(world, "prova@example.com")
    to = "/api/projects/demo/changes"
    assert a("POST", to, change("signoff", "K1", {"ok": True}, who="Prova Provsson"))[0] == 201
    assert b("POST", to, change("override", "1.1", {"q": 3}, who=EMAIL, by="prova@example.com"))[0] == 201
    log = [json.loads(line) for line in a("GET", "/api/changes")[2].splitlines()]
    assert [(c["key"], c["who"]) for c in log] == [("K1", EMAIL), ("1.1", "prova@example.com")]
    by = json.loads(b("GET", "/api/projects/demo/state")[2])["by"]
    assert (by["signoff"], by["overrides"]) == ({"K1": EMAIL}, {"1.1": "prova@example.com"})


def test_a_change_made_by_someone_else_than_the_session_s_person_is_refused_and_not_stored(world):
    a, _ = logged_in(world)
    b, _ = logged_in(world, "prova@example.com")
    to = "/api/projects/demo/changes"
    made = change("signoff", "K1", {"ok": True})
    unsigned = {k: v for k, v in made.items() if k != "by"}
    for body in [made, unsigned, {**made, "by": EMAIL.upper()}, {**made, "by": None}]:
        status, _, said = b("POST", to, body)
        assert (status, json.loads(said)["error"]) == (401, "this change was made by someone else than who is logged "
                                                            "in here; log in as them to save it"), body
    assert a("GET", "/api/changes")[:3:2] == (200, b"")
    assert a("POST", to, made)[0] == 201
    assert [json.loads(line)["who"] for line in a("GET", "/api/changes")[2].splitlines()] == [EMAIL]


@pytest.mark.parametrize("origin", ["http://evil.example", "null", None, "http://127.0.0.1:1", "http://localhost:{port}"])
def test_a_request_that_changes_anything_from_another_origin_is_refused(world, google, origin):
    port = world.server_address[1]
    a, password = logged_in(world)
    sent = {"Origin": origin.format(port=port) if origin else None}
    form = b"--x\r\nContent-Disposition: form-data; name=file; filename=a.pdf\r\n\r\n%PDF\r\n--x--\r\n"
    for method, path, body, ctype in [
            ("POST", "/api/projects/demo/changes", json.dumps(change("override", "1.1", {"q": 3})), None),
            ("POST", "/api/projects/brf-ny", form, "multipart/form-data; boundary=x"),
            ("POST", f"/api/projects/demo/runs/{RUN}/retry", b"", None),
            ("DELETE", "/api/projects/demo", b"", None),
            ("POST", "/api/logout", b"", None)]:
        status, _, _ = a.raw(method, path, body if isinstance(body, bytes) else body.encode(),
                             {**sent, "Content-Type": ctype})
        assert status == 403, path
    assert Client(port)("POST", "/api/login", {"email": EMAIL, "password": password}, sent)[0] == 403
    assert Client(port)("POST", "/api/reset", {"email": EMAIL}, sent)[0] == 403
    assert google.sent == []
    assert a("GET", "/api/changes")[:3:2] == (200, b"")                     # nothing stored, and still logged in
    assert not (world.projects / "brf-ny").exists() and (world.store.runs / "demo" / RUN / "bundle.json").is_file()


@pytest.mark.parametrize("length", ["-1", "abc", "+2", "\xb2"])
def test_a_body_whose_length_is_not_a_number_of_bytes_is_answered_400(world, length):
    a, _ = logged_in(world)
    for path in ["/api/login", "/api/reset", "/api/projects/demo/changes", "/api/projects/brf-ny"]:
        answer = by_hand(world.server_address[1], f"POST {path} HTTP/1.0\r\nOrigin: {a.origin}\r\n"
                                                  f"Cookie: estim_session={a.cookie}\r\nContent-Length: {length}")
        assert answer.startswith(b"HTTP/1.0 400 "), (path, answer[:60])
    assert a("GET", "/api/changes")[:3:2] == (200, b"") and not world.projects.exists()


def test_a_body_over_a_megabyte_is_refused_unread(world):
    a, _ = logged_in(world)
    for path in ["/api/login", "/api/reset", "/api/projects/demo/changes"]:
        answer = by_hand(world.server_address[1], f"POST {path} HTTP/1.0\r\nOrigin: {a.origin}\r\n"
                                                  f"Cookie: estim_session={a.cookie}\r\nContent-Length: {2**20 + 1}")
        assert answer.startswith(b"HTTP/1.0 413 "), (path, answer[:60])


def test_the_sixth_wrong_password_in_a_row_is_refused_unasked_for_a_quarter_of_an_hour(world, google, monkeypatch):
    _, password = logged_in(world)
    guess = Client(world.server_address[1])
    for email in [EMAIL, "ingen@example.com"]:                              # an account, and an email with none
        for _ in range(5):
            assert guess("POST", "/api/login", {"email": email, "password": fresh()})[::2] == WRONG
        asked = len(google.calls)
        status, _, body = guess("POST", "/api/login", {"email": email, "password": password})
        assert (status, body) == (429, b'{"error": "too many wrong passwords; wait a quarter of an hour"}')
        assert len(google.calls) == asked                                   # Google was not asked
    now = time.monotonic()
    monkeypatch.setattr(identity.time, "monotonic", lambda: now + 14 * 60)
    assert guess.login(EMAIL, password) == 429
    monkeypatch.setattr(identity.time, "monotonic", lambda: now + 15 * 60 + 1)
    assert guess.login(EMAIL, password) == 200


def test_the_email_that_sets_a_password_is_held_back_per_email_and_address_and_per_address(world, google):
    """Three for an email from one address and ten from an address, as api/README.md says."""
    google.add(EMAIL, fresh())
    anyone = Client(world.server_address[1])
    assert [anyone("POST", "/api/reset", {"email": EMAIL})[0] for _ in range(4)] == [202, 202, 202, 429]
    assert len(google.sent) == 3                                            # the one held back asked no one
    sessions = world.sessions
    sessions.reset(EMAIL, "203.0.113.9")                                    # the email's owner, from elsewhere
    assert len(google.sent) == 4
    for i in range(10):
        sessions.reset(f"n{i}@example.com", "203.0.113.7")
    with pytest.raises(identity.Throttled):
        sessions.reset("ny@example.com", "203.0.113.7")
    assert len([c for c in google.calls if c.endswith("sendOobCode")]) == 3 + 1 + 10


def test_google_holding_back_tries_is_said_as_ours_at_a_log_in_and_not_at_a_reset(world, google, monkeypatch):
    _, password = logged_in(world)

    def held(*_):
        raise identity.Said("TOO_MANY_ATTEMPTS_TRY_LATER")
    monkeypatch.setattr(identity.Google, "sign_in", held)
    monkeypatch.setattr(identity.Google, "send_reset", held)
    guess = Client(world.server_address[1])
    assert guess("POST", "/api/login", {"email": EMAIL, "password": password})[0] == 429
    assert guess("POST", "/api/reset", {"email": EMAIL})[0] == 202           # alike whatever Google says


def test_an_email_is_one_account_however_it_is_typed_and_its_wrong_passwords_count_together(world):
    _, password = logged_in(world)
    guess = Client(world.server_address[1])
    assert guess.login(" Testa@Example.COM ", password) == 200
    assert json.loads(guess("GET", "/api/me")[2])["email"] == EMAIL
    typed = ["testa@example.com", "TESTA@EXAMPLE.COM", " testa@example.com", "Testa@example.com", "testa@Example.com "]
    assert [guess.login(t, fresh()) for t in typed] == [401] * 5
    assert guess.login(EMAIL, password) == 429


def test_a_right_password_starts_the_count_again(world):
    _, password = logged_in(world)
    guess = Client(world.server_address[1])
    for _ in range(3):
        for _ in range(4):
            assert guess.login(EMAIL, fresh()) == 401
        assert guess.login(EMAIL, password) == 200


def test_one_address_is_refused_after_its_wrong_passwords_whatever_the_emails(world):
    _, password = logged_in(world)
    guess = Client(world.server_address[1])
    for i in range(20):
        assert guess.login(f"n{i}@example.com", fresh()) == 401
    assert guess.login(EMAIL, password) == 429


def test_the_server_holds_wrong_tries_of_the_last_quarter_of_an_hour_only_and_no_email_over_254_characters(
        world, monkeypatch):
    guess = Client(world.server_address[1])
    status, _, body = guess("POST", "/api/login", {"email": "x" * 243 + "@example.com", "password": fresh()})
    assert (status, body) == (400, b'{"error": "an email has at most 254 characters"}')

    def held() -> int:
        """Bytes still held that identity.py took. A full collection first empties CPython's free lists, whose parked
        floats and lists tracemalloc counts where they were made, so the count is what is in use."""
        gc.collect()
        kept = tracemalloc.take_snapshot().filter_traces([tracemalloc.Filter(True, identity.__file__)])
        return sum(s.size for s in kept.statistics("filename"))

    def email(i: int) -> str:
        return f"{i:04}".ljust(242, "x") + "@example.com"                  # 254 characters
    tracemalloc.start()
    try:
        assert [guess.login(email(i), fresh()) for i in range(20)] == [401] * 20      # the address's twenty
        full = held()
        assert [guess.login(email(i), fresh()) for i in range(20, 300)] == [429] * 280
        after = held()
        assert [guess.login(email(i), fresh()) for i in range(300, 3000)] == [429] * 2700
        assert (held() - after) / 2700 < 32         # a try kept holds at least its email's 254 characters
        now = time.monotonic()
        monkeypatch.setattr(identity.time, "monotonic", lambda: now + 15 * 60 + 1)
        assert guess.login(EMAIL, fresh()) == 401
        assert held() < full / 5
    finally:
        tracemalloc.stop()


def test_a_server_without_its_google_settings_does_not_start_and_says_which(tmp_path, monkeypatch, capsys):
    invent(tmp_path)
    monkeypatch.delenv("IDENTITY_API_KEY")
    monkeypatch.setenv("ESTIM_DATA", str(tmp_path))
    flags = ["--runs", str(tmp_path / "runs"), "--state", str(tmp_path / "state"), "--port", "0"]
    with pytest.raises(SystemExit, match=re.escape("no IDENTITY_API_KEY in the environment or $ESTIM_DATA/.env")):
        serve.main(flags)
    (tmp_path / ".env").write_text(f"AI_GATEWAY_URL=http://x\nIDENTITY_API_KEY={KEY}\n")
    assert serve.setting("IDENTITY_API_KEY") == KEY
    assert identity.Google.from_settings(serve.setting).key == KEY


def test_a_first_start_on_a_database_from_before_adds_the_logins_and_leaves_changes_pins_and_the_old_tables(
        world, tmp_path):
    """The old accounts, links and sessions of a database from before stay as they are: no code reads them, so they
    log no one in, and a live server's data is not deleted."""
    db = tmp_path / "before" / "estim.db"
    Store(world.store.runs, db.parent)
    with sqlite3.connect(db) as c:
        c.execute("INSERT INTO pins VALUES ('demo', ?)", (RUN,))
        c.execute("INSERT INTO changes (id, slug, run_id, at, kind, key, value, who, post) VALUES "
                  "(?, 'demo', ?, '2026-12-01T10:00:00.000+00:00', 'note', '1.1', '\"Kolla\"', 'E', 'null')",
                  (str(uuid.uuid4()), RUN))
        c.executescript("CREATE TABLE accounts (email TEXT PRIMARY KEY, name TEXT NOT NULL, password TEXT);"
                        "CREATE TABLE sessions (token TEXT PRIMARY KEY, email TEXT NOT NULL, until INTEGER NOT NULL);"
                        "INSERT INTO accounts VALUES ('e@example.com', 'E', 'scrypt$x');"
                        "INSERT INTO sessions VALUES ('t', 'e@example.com', 99999999999);")
    with sqlite3.connect(db) as c:
        before = [c.execute(f"SELECT * FROM {t}").fetchall() for t in ("changes", "pins", "accounts", "sessions")]
    serve.server(Store(world.store.runs, db.parent), tmp_path / "projects").server_close()
    with sqlite3.connect(db) as c:
        assert c.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert [c.execute(f"SELECT * FROM {t}").fetchall() for t in ("changes", "pins", "accounts", "sessions")] == \
            before
        assert {t for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'")} >= {
            "changes", "pins", "logins"}
