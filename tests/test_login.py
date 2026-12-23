"""Without a session the server gives out nothing but the app's own files, and with one a person is only themselves.
Only a person of a firm whom the owner added in Google's console logs in, and one blocked or deleted there is out
within a minute. Driven over real HTTP against the API on PostgreSQL and the stand-in of Google's log-in service,
tests/standin_identity.py: every route of the server's own table, log-in and log-out, the email that sets a password,
Google blocking, deleting and not answering, the guess limit and who a change is from. tests/test_proxy.py has what
Google's load balancer adds. The accounts are invented, and each password is made fresh by the test."""
import itertools
import json
import re
import secrets
import socket
import sqlite3
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from client import Client  # noqa: E402
from standin_identity import KEY, OTHER, OTHER_KEY, PROJECT, TOKEN, config  # noqa: E402
from test_membership import INDEX, RUN, assign, edit, enrol, firm, invent, member, tender  # noqa: E402

from api import identity, serve  # noqa: E402
from api.store import Store  # noqa: E402

pytest_plugins = ("test_membership",)  # pytest loads the disposable PostgreSQL fixtures
EMAIL = "testa@example.test"
WRONG = (401, b'{"error": "wrong email or password"}')
NO_FIRM = (403, b'{"error": "membership or verification required", "code": "membership"}')
SAID_NO = (502, b'{"error": "Google\'s log-in service said no; the server\'s log says why"}')
NO_ANSWER = (503, b'{"error": "Google\'s log-in service does not answer"}')


def url(pattern: str, slug: str) -> str:
    """The route's path, with a value for each placeholder that names what the fixture slug holds."""
    for name, value in [("<slug>", slug), ("<run_id>", RUN), ("<*path>", "pages/D1-1.webp"), ("<action>", "export"),
                        ("<firm>", str(uuid.uuid4()))]:
        pattern = pattern.replace(name, value)
    return pattern


def fresh() -> str:
    return secrets.token_urlsafe(16)


def by_hand(server: serve.Server, request: str) -> bytes:
    """The whole answer to a request written byte for byte, as a client that is not http.client may write it; a server
    that holds the request unanswered fails it after 5 s."""
    port = server.server_address[1]
    with socket.create_connection(("127.0.0.1", port), timeout=5) as raw:
        raw.sendall(f"{request}\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode("latin-1"))
        return b"".join(iter(lambda: raw.recv(65536), b""))


def browser(server: serve.Server) -> Client:
    return Client(server.server_address[1])


def log_in(client: Client, email: str, password: str) -> tuple[int, bytes]:
    status, _, body = client("POST", "/api/login", {"email": email, "password": password})
    return status, body


def reset(client: Client, email: str) -> tuple[int, bytes]:
    status, _, body = client("POST", "/api/reset", {"email": email})
    return status, body


@pytest.fixture
def password(owner, google) -> str:
    """The password of EMAIL, an estimator of the one firm."""
    return enrol(owner, google, firm(owner), "testa")[1]["password"]


@pytest.fixture
def a(server, password) -> Client:
    """EMAIL's browser, logged in."""
    client = browser(server)
    assert client.login(EMAIL, password) == 200
    return client


@pytest.fixture
def slug(owner, tmp_path, password) -> str:
    """The firm's one tender, which EMAIL owns."""
    company, person = owner.execute("SELECT firm, person FROM memberships").fetchone()
    made = tender(owner, tmp_path, company)
    assign(owner, company, made, person, "owner")
    return made


@pytest.fixture
def later(server, owner):
    """later(s) lets s seconds pass. The database's clock cannot be moved, so each time that the database and the
    server hold moves s seconds back."""
    def to(seconds: int) -> None:
        owner.execute("UPDATE logins SET checked = checked - %s, expires = expires - make_interval(secs => %s)",
                      (seconds, seconds))
        owner.execute("UPDATE attempts SET expires = expires - make_interval(secs => %s)", (seconds,))
        server.sessions.asked = {key: at - seconds for key, at in server.sessions.asked.items()}
    return to


def test_the_routes_a_browser_without_a_session_reaches_are_log_in_the_email_that_sets_a_password_and_the_app_s_files():
    named = {("POST", "/api/login"), ("POST", "/api/reset"), ("GET", "/<*path>")}
    assert named == serve.OPEN


def test_every_route_answers_401_without_a_session_and_is_reached_with_one_and_no_reply_is_kept_sniffed_or_framed(
        server, google, a, slug):
    anyone = browser(server)
    routes = sorted(serve.ROUTES, key=lambda r: r[1] == "/api/logout")     # log-out last: it ends the session
    for method, pattern, _ in routes:
        for who in (anyone, a):
            status, headers, body = who(method, url(pattern, slug))
            if who is a:
                assert status != 401, f"{method} {pattern} with a session"
            elif (method, pattern) not in serve.OPEN:
                assert (status, body) == (401, b'{"error": "log in first"}'), f"{method} {pattern} without a session"
            said = (headers["X-Content-Type-Options"], headers["Content-Security-Policy"], headers["Cache-Control"],
                    headers["Server"])
            kept = None if (method, pattern) == ("GET", "/<*path>") else "no-store"
            assert said == ("nosniff", "script-src 'self'; frame-ancestors 'none'", kept, "estim"), (method, pattern)
    for method, pattern, _ in routes:
        for who in (anyone, a):
            who(method, url(pattern, slug), {"email": "ny@example.test", "password": fresh()})
    assert [c for c in google.calls if "signUp" in c] == []


def test_any_method_on_any_path_but_the_app_s_files_gets_401_without_a_session(server, slug):
    anyone = browser(server)
    paths = ["/api/projects", f"/api/changes?slug={slug}", "/api/nothing", "/b", f"/b/{slug}/pages/D1-1.webp",
             f"/b/{slug}/../bundle.json", f"/b/{slug}/%2e%2e/bundle.json", f"/api/projects/{slug}/state",
             f"/api/projects/{slug}/runs/{RUN}", f"/api/projects/{slug}", "/api/me", "/api/logout", "/api/password",
             "/api/signup"]
    for method, path in itertools.product(["GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE"], paths):
        status, _, body = anyone(method, path)
        assert (status, body) == (401, b'{"error": "log in first"}' if method != "HEAD" else b""), f"{method} {path}"
    answer = by_hand(server, "HEAD /api/projects HTTP/1.0")                 # http.client reads no body after HEAD
    assert answer.startswith(b"HTTP/1.0 401") and answer.endswith(b"\r\n\r\n")


def test_the_app_s_files_are_open_and_a_path_that_leaves_them_is_refused(server, tmp_path):
    invent(tmp_path)
    anyone = browser(server)
    for path in ["/", "/projekt", "/p/demo/oversikt", "/logga-in", "/nothing.js"]:
        assert anyone("GET", path)[::2] == (200, INDEX), path
    status, headers, body = anyone("GET", "/assets/main.js")
    assert (status, headers["Content-Type"], body) == (200, "text/javascript", b"export {}")
    out = f"runs/demo/{RUN}/bundle.json"
    for path in [f"/../{out}", f"/%2e%2e/{out}", f"/assets/..%2f..%2f{out.replace('/', '%2f')}"]:
        assert anyone("GET", path)[0] == 403, path


@pytest.mark.parametrize("protection", [True, False])
def test_an_estimator_logs_in_and_anyone_else_is_refused(server, owner, google, password, protection):
    """Alike whether Google's email enumeration protection is on, as in the live project, or off."""
    google.set({"protection": protection})
    a = browser(server)
    status, headers, body = a("POST", "/api/login", {"email": " Testa@Example.TEST ", "password": password})
    a.take(status, headers)
    assert headers["Set-Cookie"].split("; ")[1:] == ["Path=/", "HttpOnly", "SameSite=Lax",
                                                     f"Max-Age={identity.SESSION_TTL}"]
    made, me = json.loads(body), json.loads(a("GET", "/api/me")[2])
    assert me["email"] == EMAIL and [f["name"] for f in me["firms"]] == ["Firma"]
    assert (status, made) == (200, {k: v for k, v in me.items() if k != "firms"})
    for email, said in [(EMAIL, password + "x"), (EMAIL, ""), ("ingen@example.test", password)]:
        stranger = browser(server)
        assert log_in(stranger, email, said) == WRONG, (email, said)
        assert stranger("GET", "/api/me")[0] == 401
    assert owner.execute("SELECT email FROM logins").fetchall() == [(EMAIL,)]


def test_a_person_of_no_firm_or_whose_email_is_not_verified_is_refused_and_told_so(server, owner, google, password):
    google.add("ny@example.test", new := fresh(), verified=True)            # added in Google's console, in no firm
    assert log_in(browser(server), "ny@example.test", new) == NO_FIRM
    google.account(EMAIL)["emailVerified"] = False
    assert log_in(browser(server), EMAIL, password) == NO_FIRM
    google.account(EMAIL)["emailVerified"] = True
    a, b = browser(server), browser(server)
    assert a.login(EMAIL, password) == 200
    company, person = owner.execute("SELECT firm, person FROM memberships").fetchone()
    enrol(owner, google, company, "prova")                                  # a colleague, who stays in the firm
    with owner.transaction():                                               # the person leaves it
        owner.execute("DELETE FROM memberships WHERE person = %s", (person,))
        assert b.login(EMAIL, password) == 200                              # and logs in before that is committed
    assert a("GET", "/api/me")[0] == b("GET", "/api/me")[0] == 401
    assert log_in(browser(server), EMAIL, password) == NO_FIRM


def test_a_password_and_google_s_tokens_and_key_are_never_stored_or_logged_and_the_session_only_as_its_hash(
        server, owner, google, later, password, capfd):
    """Also where the server logs what Google said: a log-in, a reset and a session asked about while Google says no,
    and while it does not answer, by a 503 or on a port nothing listens on."""
    first, second, other = browser(server), browser(server), browser(server)
    assert first.login(EMAIL, password) == second.login(EMAIL, password) == 200
    assert other.login("ingen@example.test", password + "x") == 401
    assert reset(other, EMAIL)[0] == 202
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        closed = f"127.0.0.1:{s.getsockname()[1]}"                          # nothing listens on it
    for trouble, login, asked in [({"refuse": "OPERATION_NOT_ALLOWED"}, SAID_NO, (202, b"{}")),
                                  ({"refuse": None, "outage": True}, NO_ANSWER, NO_ANSWER),
                                  (None, NO_ANSWER, NO_ANSWER)]:
        if trouble:
            google.set(trouble)
        else:
            server.sessions.google = identity.Google(PROJECT, KEY, f"http://{closed}", closed)
        later(identity.RECHECK)
        assert first("GET", "/api/me")[0] == 200                            # Google confirmed it under an hour ago
        assert log_in(other, EMAIL, password) == login and reset(other, EMAIL) == asked
    log = capfd.readouterr()
    assert "POST /api/login" in log.err                                     # the server's log is the one read here
    assert all(why in log.err for why in ("Google: OPERATION_NOT_ALLOWED", "Google: HTTP 503", "Connection refused"))
    stored = owner.execute("""SELECT string_agg(table_to_xml(tablename::regclass, true, false, '')::text, '')
                              FROM pg_tables WHERE schemaname = 'estim'""").fetchone()[0]    # every row there is
    assert identity.digest(first.cookie or "") in stored and identity.digest(second.cookie or "") in stored
    assert "ingen@example.test" not in stored                               # the wrong try is there, not whose
    assert len(google.issued) == 4
    for secret in [password, first.cookie, second.cookie, KEY, TOKEN, *google.issued]:
        assert secret and secret not in log.out + log.err and secret not in stored


def test_a_blocked_person_is_out_within_a_minute_and_kept_out(server, owner, google, later, a, password, slug):
    _, stranger = member(owner, google, a.port, firm(owner), "prova")
    b = browser(server)
    assert b.login(EMAIL, password) == 200
    google.set({"block": EMAIL})
    assert a("GET", "/api/me")[0] == 200                                    # Google confirmed it under a minute ago
    later(identity.RECHECK)
    assert stranger("GET", "/api/me")[0] == 200                             # Google's yes to one is a yes to no other
    assert a("GET", "/api/projects")[0] == 401 and b("GET", f"/b/{slug}/pages/D1-1.webp")[0] == 401
    assert a("GET", "/api/me")[0] == 401
    assert log_in(browser(server), EMAIL, password) == (403, b'{"error": "this account is blocked"}')
    google.set({"unblock": EMAIL})
    assert a("GET", "/api/me")[0] == 401                                    # its session stays ended
    assert browser(server).login(EMAIL, password) == 200


def test_a_deleted_person_is_out_within_a_minute_and_refused_as_anyone_else(server, google, later, a, password):
    google.set({"delete": EMAIL})
    later(identity.RECHECK - 20)
    assert a("GET", "/api/me")[0] == 200
    later(20)
    assert a("GET", "/api/me")[0] == 401
    assert log_in(browser(server), EMAIL, password) == WRONG


def test_a_person_whose_email_the_owner_changes_is_out_within_a_minute_and_logs_in_under_the_new_one(
        server, google, later, a, password):
    """A change is from the session's email, so a session goes on under no email but the account's."""
    google.set({"email": [EMAIL, "ny@example.test"]})
    later(identity.RECHECK)
    assert a("GET", "/api/me")[0] == 401
    b = browser(server)
    assert b.login(EMAIL, password) == 401 and b.login("ny@example.test", password) == 200
    assert json.loads(b("GET", "/api/me")[2])["email"] == "ny@example.test"


def test_a_session_is_asked_about_once_a_minute_and_not_on_every_request(google, later, a):
    lookups = lambda: len([c for c in google.calls if c.endswith("accounts:lookup")])  # noqa: E731
    asked = lookups()
    for more in (0, 1):
        later(more * identity.RECHECK)
        for _ in range(10):
            assert a("GET", "/api/me")[0] == 200
        assert lookups() == asked + more


def at_once(client: Client) -> list[int]:
    """The replies to eight requests sent at once, as opening a project sends them."""
    with ThreadPoolExecutor(8) as pool:
        return list(pool.map(lambda _: client("GET", "/api/me")[0], range(8)))


def test_a_google_that_hangs_holds_up_one_request_of_a_session_a_minute_and_not_each(google, later, a, monkeypatch):
    monkeypatch.setattr(identity, "TIMEOUT", 0.3)
    later(identity.RECHECK)
    google.set({"hang": 2})
    asked = len(google.calls)
    assert at_once(a) == [200] * 8
    assert len(google.calls) == asked + 1    # one asked, for its token, which hangs; no other waited
    start = time.monotonic()
    for _ in range(5):
        assert a("GET", "/api/me")[0] == 200
    assert time.monotonic() - start < identity.TIMEOUT
    assert len(google.calls) == asked + 1
    later(identity.RECHECK)
    assert a("GET", "/api/me")[0] == 200
    assert len(google.calls) == asked + 2


def test_requests_sent_at_once_after_an_idle_hour_keep_the_session_while_one_asks_google(google, later, a):
    """A tab left open over lunch: only the request that asks Google may end the session."""
    later(identity.GRACE + 5)
    google.set({"hang": 0.5})
    assert at_once(a) == [200] * 8
    google.set({"hang": 0})
    assert a("GET", "/api/me")[0] == 200


def test_while_google_does_not_answer_a_session_holds_an_hour_after_google_last_confirmed_it(
        server, google, later, a, password):
    later(identity.GRACE - 20)
    assert a("GET", "/api/me")[0] == 200                                    # confirmed now, so its hour starts again
    google.set({"outage": True})
    later(identity.GRACE - 20)
    assert a("GET", "/api/me")[0] == 200
    later(identity.RECHECK - 20)
    assert a("GET", "/api/me")[0] == 200                                    # this request does not put off the next ask
    later(20)
    assert a("GET", "/api/me")[0] == 401
    google.set({"outage": False})
    assert a("GET", "/api/me")[0] == 401                                    # it does not come back
    assert browser(server).login(EMAIL, password) == 200


def test_a_new_password_from_google_s_email_ends_the_sessions_started_before_it(server, google, later, a, password):
    b, new = browser(server), fresh()
    assert reset(b, EMAIL)[0] == 202
    google.set({"follow": {"email": EMAIL, "password": new}})
    assert b.login(EMAIL, new) == 200 and browser(server).login(EMAIL, password) == 401
    later(identity.RECHECK)
    assert a("GET", "/api/me")[0] == 401
    assert b("GET", "/api/me")[0] == 200


def test_a_session_ends_at_log_out_at_the_browser_s_next_log_in_and_at_its_end(server, later, a, password):
    port, b = server.server_address[1], browser(server)
    assert b.login(EMAIL, password) == 200
    assert a("POST", "/api/logout")[0] == 204
    assert a("GET", "/api/me")[0] == 401                                    # the same cookie, sent again
    assert b("GET", "/api/me")[0] == 200
    before = Client(port, b.cookie)
    assert b.login(EMAIL, password) == 200
    assert before("GET", "/api/me")[0] == 401 and b("GET", "/api/me")[0] == 200
    held = str(b.cookie)
    for forged in [secrets.token_urlsafe(32), f"{held}x", held[:-1], held.upper(), "", "; estim_session"]:
        assert Client(port, forged)("GET", "/api/me")[0] == 401, forged
    later(identity.SESSION_TTL - 60)
    assert b("GET", "/api/me")[0] == 200
    later(60)
    assert b("GET", "/api/me")[0] == 401


def test_when_google_does_not_answer_a_log_in_says_so_and_never_wrong_password_and_is_not_counted(
        server, google, password):
    guess = browser(server)
    assert [guess.login(EMAIL, fresh()) for _ in range(4)] == [401] * 4
    google.set({"outage": True})
    for said in [password, fresh()] * 4:
        assert log_in(guess, EMAIL, said) == NO_ANSWER
        assert reset(guess, EMAIL) == NO_ANSWER
    assert guess("GET", "/api/me")[0] == 401
    google.set({"outage": False})
    assert [guess.login(EMAIL, said) for said in (fresh(), password)] == [401, 429]    # the fifth in a row
    assert reset(guess, EMAIL)[0] == 202


def test_the_answer_of_another_project_or_one_the_server_may_not_ask_is_refused(server, owner, google, password, capfd):
    """IDENTITY_API_KEY of another project signs in that project's account; GOOGLE_CLOUD_PROJECT of another project is
    one the machine's identity has no role in. Neither logs anyone in, nor says wrong password."""
    google.add(EMAIL, password, project=OTHER, verified=True)
    for project, key in [(PROJECT, OTHER_KEY), (OTHER, OTHER_KEY), (PROJECT, "not-a-key")]:
        server.sessions.google = identity.Google(project, key, google.url, google.url[7:])
        guess = browser(server)
        assert log_in(guess, EMAIL, password) == SAID_NO, (project, key)
        assert guess("GET", "/api/me")[0] == 401
    assert owner.execute("SELECT count(*) FROM logins").fetchone() == (0,)
    log = capfd.readouterr().err
    assert "IDENTITY_API_KEY is another project's" in log and "The caller does not have permission" in log


def lacking(change) -> dict:
    """README's config with one thing changed."""
    made = config()
    change(made)
    return made


def test_no_one_logs_in_while_google_s_project_lets_anyone_make_an_account_or_takes_a_short_password(
        server, google, password, capfd):
    guess = browser(server)
    for made, why in [
            (lacking(lambda c: c["client"]["permissions"].update(disabledUserSignup=False)), "self sign-up is open"),
            (lacking(lambda c: c["passwordPolicyConfig"]["passwordPolicyVersions"][0]["customStrengthOptions"].update(
                minPasswordLength=7)), "the password policy does not require 8 characters"),
            (lacking(lambda c: c["passwordPolicyConfig"].update(passwordPolicyEnforcementState="OFF")),
             "the password policy"),
            (lacking(lambda c: c["passwordPolicyConfig"].update(forceUpgradeOnSignin=False)), "also at sign-in"),
            (lacking(lambda c: c.pop("passwordPolicyConfig")), "the password policy"),
            ({}, "self sign-up is open")]:
        google.set({"config": made})
        assert log_in(guess, EMAIL, password) == SAID_NO
        assert why in capfd.readouterr().err
    assert "accounts:signInWithPassword" not in " ".join(google.calls)      # the password never went to Google
    google.set({"config": config()})
    assert guess.login(EMAIL, password) == 200


@pytest.mark.parametrize("protection", [True, False])
def test_forgot_password_asks_google_for_its_email_in_swedish_and_tells_no_one_which_emails_have_an_account(
        server, google, protection):
    """Alike whether Google's email enumeration protection is on, or off, where Google says which emails have none and
    which are blocked."""
    anyone = browser(server)
    for email in (EMAIL, "spärrad@example.test", "full@example.test"):
        google.add(email, fresh())
    google.set({"protection": protection, "block": "spärrad@example.test",
                "exceed": "full@example.test"})                             # Google's own limit for the account
    for email in [" Testa@Example.test", "ingen@example.test", "spärrad@example.test", "full@example.test"]:
        assert reset(anyone, email) == (202, b"{}"), email
    assert [(s["email"], s["locale"]) for s in google.sent] == [(EMAIL, "sv")]
    assert [reset(anyone, "full@example.test")[0] for _ in range(3)] == [202, 202, 429]
    for body in [{"email": "ingen"}, {"email": "x" * 243 + "@example.com"}, {"mail": EMAIL}, {"email": 1}]:
        assert anyone("POST", "/api/reset", body)[0] == 400, body
    assert anyone("GET", "/api/me")[0] == 401


def test_a_hundred_connections_at_once_are_each_answered_within_a_second(server):
    together = threading.Barrier(100)

    def knock(_) -> tuple[int, float]:
        together.wait()
        t = time.perf_counter()
        return browser(server)("GET", "/api/me")[0], time.perf_counter() - t
    with ThreadPoolExecutor(100) as pool:
        got = list(pool.map(knock, range(100)))
    assert [s for s, _ in got] == [401] * 100
    assert max(t for _, t in got) < 1                       # a connection the kernel dropped is tried again after 1 s


def test_a_connection_that_sends_its_headers_and_no_body_or_nothing_at_all_is_closed_at_the_limit(server, monkeypatch):
    """The limit is a minute at most; the test shortens it to a second. Without it each such connection holds a thread
    for ever."""
    assert serve.Handler.timeout is not None and serve.Handler.timeout <= 60
    monkeypatch.setattr(serve.Handler, "timeout", 1)
    port = server.server_address[1]
    headers = socket.create_connection(("127.0.0.1", port), timeout=5)
    headers.sendall(f"POST /api/login HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nOrigin: http://127.0.0.1:{port}\r\n"
                    "Content-Type: application/json\r\nContent-Length: 1000\r\n\r\n".encode())
    nothing = socket.create_connection(("127.0.0.1", port), timeout=5)
    t = time.monotonic()
    for s in (headers, nothing):
        with s:
            assert s.recv(1) == b""
    assert time.monotonic() - t < 3


def test_a_page_of_another_site_that_reaches_this_machine_by_a_name_of_its_own_is_refused(a, slug):
    for host in ["evil.example", f"evil.example:{a.port}", f"127.0.0.1.evil.example:{a.port}",
                 "localhost.evil.example"]:
        status, headers, _ = a("GET", "/api/projects", headers={"Host": host})
        assert (status, headers["Cache-Control"]) == (403, "no-store"), host
        assert a("GET", "/p/demo", headers={"Host": host})[0] == 403, host
        assert a("POST", "/api/logout", headers={"Host": host, "Origin": f"http://{host}"})[0] == 403, host
    assert a("GET", "/api/me")[0] == 200                                    # still logged in


def test_a_change_is_the_session_s_whatever_the_body_says_and_one_made_by_someone_else_is_not_stored(
        server, owner, google, a, slug):
    company, person = owner.execute("SELECT firm, person FROM memberships").fetchone()
    colleague, b = member(owner, google, a.port, company, "prova")
    assign(owner, company, slug, colleague)
    to, made = f"/api/projects/{slug}/changes", edit(person, "Kolla")
    for body in [made, {k: v for k, v in made.items() if k != "by"}, {**made, "by": EMAIL}, {**made, "by": None}]:
        status, _, said = b("POST", to, body)
        assert (status, json.loads(said)["error"]) == (401, "this change was made by someone else than who is logged "
                                                            "in here; log in as them to save it"), body
    assert a("GET", "/api/changes")[:3:2] == (200, b"")
    assert a("POST", to, {**made, "who": "Prova Provsson"})[0] == 201
    assert b("POST", to, {**edit(colleague, 3), "kind": "settings", "key": "k", "who": EMAIL})[0] == 201
    log = [json.loads(line) for line in a("GET", "/api/changes")[2].splitlines()]
    assert [(c["key"], c["who"]) for c in log] == [("1.1", EMAIL), ("k", "prova@example.test")]
    by = json.loads(b("GET", f"/api/projects/{slug}/state")[2])["by"]
    assert (by["notes"], by["settings"]) == ({"1.1": EMAIL}, {"k": "prova@example.test"})


def test_a_request_that_changes_anything_from_another_origin_is_refused(server, owner, google, a, slug, password):
    person, = owner.execute("SELECT person FROM memberships").fetchone()
    for origin in ["http://evil.example", "null", None, "http://127.0.0.1:1", f"http://localhost:{a.port}"]:
        sent = {"Origin": origin}
        for method, path, body in [("POST", f"/api/projects/{slug}/changes", edit(person, "Kolla")),
                                   ("DELETE", f"/api/projects/{slug}", None), ("POST", "/api/logout", None),
                                   ("POST", "/api/login", {"email": EMAIL, "password": password}),
                                   ("POST", "/api/reset", {"email": EMAIL})]:
            status, _, said = a(method, path, body, sent)
            assert (status, json.loads(said)) == (403, {"error": "a change is taken only from the app's own page"}), (
                origin, path)
    assert google.sent == []
    assert a("GET", "/api/changes")[:3:2] == (200, b"")                     # nothing stored, and still logged in


def test_a_request_the_server_cannot_take_is_refused_in_one_line(server, a, slug):
    """A body whose length is no number of bytes, one over a megabyte, refused unread, and a request it cannot read."""
    signed = f"Origin: {a.origin}\r\nCookie: estim_session={a.cookie}\r\nX-Estim-Session: " + a.headers[
        "X-Estim-Session"]
    for path in ["/api/login", "/api/reset", f"/api/projects/{slug}/changes", f"/api/firms/{uuid.uuid4()}/uploads"]:
        for length, status in [("-1", 400), ("abc", 400), ("+2", 400), ("\xb2", 400), (2**20 + 1, 413)]:
            answer = by_hand(server, f"POST {path} HTTP/1.0\r\n{signed}\r\nContent-Length: {length}")
            assert answer.startswith(f"HTTP/1.0 {status} ".encode()), (path, length, answer[:60])
    assert a("GET", "/api/changes")[:3:2] == (200, b"")
    for request, status in [("POST /api/login HTTP/1.0\r\nOrigin: http://[", 403), ("GET http://[ HTTP/1.0", 400),
                            ("TRACE / HTTP/1.0", 501)]:
        head, _, body = by_hand(server, request).partition(b"\r\n\r\n")
        assert head.startswith(f"HTTP/1.0 {status} ".encode()) and b"X-Content-Type-Options: nosniff" in head
        assert b"Strict-Transport-Security" not in head and set(json.loads(body)) == {"error"} and b"\n" not in body


def test_the_sixth_wrong_password_in_a_row_is_refused_unasked_for_a_quarter_of_an_hour(
        server, owner, google, later, password):
    """An email is one account however it is typed. Without --public an X-Forwarded-For, here a new one for each try,
    changes nothing."""
    def guess(email: str, said: str) -> tuple[int, bytes]:
        visitor = Client(server.server_address[1], headers={"X-Forwarded-For": f"10.0.0.{next(n)}, 192.0.2.10"})
        return log_in(visitor, email, said)
    n = itertools.count(1)
    for typed in [[EMAIL, EMAIL.upper(), f" {EMAIL}", "Testa@example.test", "testa@Example.test "],
                  ["ingen@example.test"] * 5]:                              # an account, and an email with none
        assert [guess(email, fresh()) for email in typed] == [WRONG] * 5
        asked = len(google.calls)
        assert guess(typed[0], password) == (429, b'{"error": "too many wrong passwords; wait a quarter of an hour"}')
        assert len(google.calls) == asked                                   # Google was not asked
    later(14 * 60)
    assert guess(EMAIL, password)[0] == 429
    assert owner.execute("SELECT count(*) FROM attempts").fetchone() == (10,)    # a refused try is not kept
    later(60)
    assert guess(EMAIL, password)[0] == 200
    assert owner.execute("SELECT count(*) FROM attempts").fetchone() == (0,)    # nor one of over a quarter ago
    assert guess("x" * 243 + "@example.com", fresh()) == (400, b'{"error": "an email has at most 254 characters"}')


def test_a_right_password_starts_the_email_s_count_again_and_not_the_address_s(server, password):
    guess = browser(server)
    for said in [200] * 4 + [429]:                                          # after twenty wrong ones
        assert [guess.login(EMAIL, fresh()) for _ in range(4)] == [401] * 4
        assert guess.login(EMAIL, password) == said


def test_google_holding_back_tries_is_said_as_ours_at_a_log_in_and_not_at_a_reset(server, google, password):
    google.set({"refuse": "TOO_MANY_ATTEMPTS_TRY_LATER"})
    assert log_in(browser(server), EMAIL, password)[0] == 429
    assert reset(browser(server), EMAIL)[0] == 202                          # alike whatever Google says


def test_a_server_without_its_google_settings_does_not_start_and_says_which(cluster, owner, tmp_path, monkeypatch):
    monkeypatch.delenv("IDENTITY_API_KEY")
    monkeypatch.setenv("ESTIM_DATA", str(tmp_path))
    monkeypatch.setenv("DATABASE_URL", cluster + " user=estim_app")
    with pytest.raises(SystemExit, match=re.escape("no IDENTITY_API_KEY in the environment or $ESTIM_DATA/.env")):
        serve.main(["--port", "0"])
    (tmp_path / ".env").write_text(f"AI_GATEWAY_URL=http://x\nIDENTITY_API_KEY={KEY}\n")
    assert serve.setting("IDENTITY_API_KEY") == KEY
    assert identity.Google.from_settings(serve.setting).key == KEY


@pytest.fixture
def world(tmp_path):
    """The SQLite server, for the one test of its store below."""
    invent(tmp_path)
    srv = serve.server(Store(tmp_path / "runs", tmp_path / "state"), tmp_path / "projects", app=tmp_path / "app")
    yield srv
    srv.server_close()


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
