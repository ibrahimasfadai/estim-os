"""Behind Google's load balancer (--public) the server answers only as the public origin, counts wrong passwords against
the address the balancer wrote for the visitor, keeps its session in a __Host- cookie and tells the browser to stay on
https. Driven over real HTTP against the API on PostgreSQL with --public, as the live site runs it; each test's client
stands where the balancer does, so it ends X-Forwarded-For as the balancer does, with the visitor's address and then its
own. On Cloud Run every connection comes from one link-local address, which a process bound to 127.0.0.1 cannot be
given, so those tests hand the server a connection as if it had accepted one from there. The accounts are invented, in
the stand-in log-in service, and each password is made fresh by the test."""
import argparse
import json
import secrets
import socket
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from client import Client  # noqa: E402
from test_login import url  # noqa: E402
from test_membership import INDEX, assign, edit, enrol, firm, invent, replica, tender  # noqa: E402

from api import serve  # noqa: E402
from api.identity import SESSION_TTL  # noqa: E402

pytest_plugins = ("test_membership",)  # pytest loads the disposable PostgreSQL fixtures
PUBLIC, HOST, COOKIE = "https://estim.example", "estim.example", "__Host-estim_session"
HSTS = "max-age=31536000"
EMAIL, OTHER = "testa@example.test", "prova@example.test"
# two visitors, the load balancer, and the one address every connection comes from on Cloud Run
HERE, THERE, BALANCER, INSIDE = "203.0.113.5", "198.51.100.7", "192.0.2.10", "169.254.1.1"


@pytest.fixture
def public() -> str:
    return PUBLIC


@pytest.fixture
def server(server, monkeypatch):
    """The server of tests/test_membership.py. Whatever the test sent, no request ended in a traceback."""
    crashed = []
    monkeypatch.setattr(server, "handle_error", lambda *_: crashed.append(sys.exc_info()[1]))
    yield server
    assert crashed == []


@pytest.fixture
def port(server) -> int:
    return server.server_address[1]


@pytest.fixture
def company(owner) -> str:
    return firm(owner)


@pytest.fixture
def password(owner, google, company) -> str:
    """The password of EMAIL, an estimator of the company."""
    return enrol(owner, google, company, "testa")[1]["password"]


def browser(port: int, addr: str = HERE) -> Client:
    """A browser at addr that opens the app at the public origin, as the load balancer passes its requests on: addressed
    to the public host, with addr and then the balancer's address last in X-Forwarded-For."""
    return Client(port, origin=PUBLIC, name=COOKIE, headers={"Host": HOST, "X-Forwarded-For": f"{addr}, {BALANCER}"})


def wrong(port: int, addr: str, email: str = EMAIL) -> int:
    return browser(port, addr).login(email, secrets.token_urlsafe(16))


def parse(answer: bytes) -> tuple[int, dict[str, str], bytes]:
    assert answer, "no answer"
    head, _, body = answer.partition(b"\r\n\r\n")
    status, *lines = head.decode("latin-1").split("\r\n")
    return int(status.split()[1]), dict(line.split(": ", 1) for line in lines), body


def by_hand(port: int, request: str) -> tuple[int, dict[str, str], bytes]:
    """The answer to a request written byte for byte, as http.client will not write it."""
    with socket.create_connection(("127.0.0.1", port), timeout=5) as raw:
        raw.sendall(request.encode("latin-1"))
        return parse(b"".join(iter(lambda: raw.recv(65536), b"")))


def log_in_from(srv: serve.Server, peer: str, email: str, password: str, *lines: str) -> int:
    """The status of a log-in with the header lines on a connection from peer, another machine: the server is handed
    one end of a socket as it is handed each connection it accepts, and the request is written on the other end."""
    body = json.dumps({"email": email, "password": password})
    request = "\r\n".join(["POST /api/login HTTP/1.0", f"Host: {HOST}", f"Origin: {PUBLIC}", *lines,
                           "Content-Type: application/json", f"Content-Length: {len(body)}", "", body])
    ours, theirs = socket.socketpair()
    with ours:
        ours.settimeout(5)
        srv.process_request(theirs, (peer, 40000))
        ours.sendall(request.encode())
        return parse(b"".join(iter(lambda: ours.recv(65536), b"")))[0]


def plain(status: int, body: bytes) -> bool:
    """A refusal is one line of JSON that says why."""
    return status in (400, 403) and b"\n" not in body and set(json.loads(body)) == {"error"}


def test_a_request_to_the_public_host_is_served_and_one_to_any_other_host_or_none_is_refused(
        cluster, password, tmp_path):
    """Against api/serve.py started as a program, as deploy/managed/start.sh starts it."""
    invent(tmp_path)
    with replica(cluster, tmp_path, "--public", PUBLIC, "--app", str(tmp_path / "app")) as port:
        a = browser(port)
        assert a.login(EMAIL, password) == 200
        assert a("GET", "/")[::2] == (200, INDEX) and a("GET", "/api/me")[0] == 200
        for host in ["evil.example", f"{HOST}.evil.example", f"evil.{HOST}", f"{HOST}:8443", "localhost",
                     f"localhost:{port}", "127.0.0.1", f"127.0.0.1:{port}", ""]:
            for method, path in [("GET", "/"), ("GET", "/api/me"), ("POST", "/api/logout")]:
                status, _, body = a(method, path, headers={"Host": host})
                assert plain(status, body) and status == 403, (host, method, path)
        cookie = f"Cookie: {COOKIE}={a.cookie}"
        for hosts in [[], [HOST, "evil.example"], ["evil.example", HOST]]:  # none, and two
            status, _, body = by_hand(port, "\r\n".join(["GET /api/me HTTP/1.0", *[f"Host: {h}" for h in hosts],
                                                         cookie, "", ""]))
            assert plain(status, body) and status == 403, hosts
        assert a("GET", "/api/me")[0] == 200                                # still logged in


def test_a_request_that_changes_anything_is_taken_only_from_the_public_origin(port, owner, password, company, tmp_path):
    person, = owner.execute("SELECT person FROM memberships").fetchone()
    slug = tender(owner, tmp_path, company)
    assign(owner, company, slug, person, "owner")
    a, to, made = browser(port), f"/api/projects/{slug}/changes", edit(person, "Kolla")
    assert a.login(EMAIL, password) == 200
    for origin in ["http://estim.example", "https://estim.example:8443", "http://estim.example:443",
                   "https://evil.example", "https://estim.example.evil.example", "null", "http://[", None]:
        for method, path, body in [("POST", to, made), ("DELETE", f"/api/projects/{slug}", None),
                                   ("POST", "/api/logout", None),
                                   ("POST", "/api/login", {"email": EMAIL, "password": password})]:
            status, _, said = a(method, path, body, {"Origin": origin})
            assert (status, json.loads(said)) == (403, {"error": "a change is taken only from the app's own page"}), (
                origin, path)
    assert a("GET", "/api/changes")[:3:2] == (200, b"")                     # nothing stored, and still logged in
    assert a("POST", to, made)[0] == 201                                    # from the public origin it is taken


def test_the_session_is_a_host_cookie_that_is_secure_and_a_cookie_under_the_old_name_is_no_session(port, password):
    held = browser(port)
    status, headers, body = held("POST", "/api/login", {"email": EMAIL, "password": password})
    name, _, rest = headers["Set-Cookie"].partition("=")
    value, *attrs = rest.split("; ")
    assert status == 200 and name == COOKIE
    assert attrs == ["Path=/", "HttpOnly", "SameSite=Lax", f"Max-Age={SESSION_TTL}", "Secure"]   # and no Domain
    held.cookie = value
    assert held("GET", "/api/me")[0] == 200
    for header in [f"estim_session={value}", f"__host-estim_session={value}", f"__Secure-estim_session={value}"]:
        assert browser(port)("GET", "/api/me", headers={"Cookie": header})[0] == 401, header
    status, headers, _ = held("POST", "/api/logout", headers={"X-Estim-Session": json.loads(body)["session"]})
    assert (status, headers["Set-Cookie"]) == (204, f"{COOKIE}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0; Secure")
    assert held("GET", "/api/me")[0] == 401


@pytest.mark.parametrize("public", ["https://localhost:8443"])
def test_a_public_origin_on_this_machine_still_gets_a_secure_host_cookie(port, public, password):
    client = Client(port, origin=public, headers={"Host": "localhost:8443"})
    status, headers, _ = client("POST", "/api/login", {"email": EMAIL, "password": password})
    assert status == 200 and headers["Set-Cookie"].startswith(f"{COOKIE}=")
    assert headers["Set-Cookie"].endswith("; Secure")


def test_every_reply_tells_the_browser_to_stay_on_https(port, password, tmp_path):
    invent(tmp_path)
    anyone, a = browser(port), browser(port)
    assert a.login(EMAIL, password) == 200
    replies = [a("GET", "/assets/main.js"), a("GET", "/api/nothing"),
               a("GET", "/api/me", headers={"Host": "evil.example"}),
               a("POST", "/api/logout", headers={"Origin": "http://estim.example"}),
               *[who(method, url(pattern, "demo")) for who in (anyone, a) for method, pattern, _ in sorted(
                   serve.ROUTES, key=lambda r: r[1] == "/api/logout")],     # log-out last: it ends the session
               by_hand(port, f"POST /api/login HTTP/1.0\r\nHost: {HOST}\r\nOrigin: {PUBLIC}\r\nContent-Length: -1\r\n"
                             "\r\n"),
               by_hand(port, f"GET http://[ HTTP/1.0\r\nHost: {HOST}\r\n\r\n"),
               by_hand(port, f"TRACE / HTTP/1.0\r\nHost: {HOST}\r\n\r\n"),
               by_hand(port, "GET / HTTP/1.0\r\n" + "".join(f"X-{i}: 1\r\n" for i in range(101)) + "\r\n")]
    assert {status for status, *_ in replies} >= {200, 204, 400, 401, 403, 404, 431, 501}
    assert [(status, headers) for status, headers, _ in replies if headers["Strict-Transport-Security"] != HSTS] == []


def test_five_wrong_passwords_stop_that_email_from_that_address_only(port, owner, google, password, company):
    other = enrol(owner, google, company, "prova")[1]["password"]
    assert [wrong(port, HERE) for _ in range(4)] == [401] * 4
    assert browser(port, THERE).login(EMAIL, password) == 200                 # the owner, from where they are
    assert wrong(port, HERE) == 401
    assert browser(port, HERE).login(OTHER, other) == 200                  # the address, to another account
    assert browser(port, HERE).login(EMAIL, password) == 429               # which that log-in does not free
    assert browser(port, THERE).login(EMAIL, password) == 200


def test_an_ipv6_line_that_takes_a_new_address_for_every_try_is_counted_as_its_64(port, password):
    assert [wrong(port, f"2001:db8:1:1::{i}") for i in range(1, 6)] == [401] * 5    # a home or mobile line owns its /64
    assert browser(port, "2001:db8:1:1:ffff::6").login(EMAIL, password) == 429
    assert browser(port, "2001:DB8:1:1:0:0:0:7").login(EMAIL, password) == 429  # however it is written
    assert browser(port, "2001:db8:1:2::1").login(EMAIL, password) == 200     # another line
    assert [wrong(port, f"2001:db8:2:2::{i:x}", f"n{i}@example.test") for i in range(1, 21)] == [401] * 20
    assert browser(port, "2001:db8:2:2::99").login(EMAIL, password) == 429
    assert browser(port, "2001:db8:2:3::99").login(EMAIL, password) == 200


def test_an_ipv4_address_written_as_ipv6_is_that_address_and_an_entry_that_is_no_address_is_counted_too(port, password):
    for addr in ["::ffff:203.0.113.5", "203.0.113.5", "::ffff:cb00:7105", "::FFFF:203.0.113.5", "203.0.113.5"]:
        assert wrong(port, addr) == 401, addr
    assert browser(port, "203.0.113.5").login(EMAIL, password) == 429
    assert browser(port, "::ffff:203.0.113.5").login(EMAIL, password) == 429
    assert browser(port, "::ffff:203.0.113.6").login(EMAIL, password) == 200  # another IPv4 address, not one /64
    assert [wrong(port, "unknown") for _ in range(5)] == [401] * 5
    assert browser(port, "unknown").login(EMAIL, password) == 429


def test_twenty_wrong_passwords_stop_that_visitor_whatever_it_writes_and_no_other(server, password, capsys):
    def login(email: str, given: str, visitor: str) -> int:
        return log_in_from(server, INSIDE, email, given, f"X-Forwarded-For: {visitor}, {BALANCER}")
    for i in range(20):
        assert login(f"n{i}@example.test", "wrong", f"10.0.{i}.1, {HERE}") == 401, i     # a new one each time
    assert login(EMAIL, password, f"10.0.99.1, {HERE}") == 429
    assert login(EMAIL, password, HERE) == 429
    assert login(EMAIL, password, THERE) == 200
    assert login(EMAIL, password, f"{HERE}, {THERE}") == 200     # it names HERE in front of its own
    assert capsys.readouterr().err.count(f"counted by {HERE}\n") == 2


def test_the_address_is_the_one_the_balancer_wrote_also_on_a_line_of_its_own_and_with_none_the_connection_s(
        server, password):
    def login(peer: str, given: str, *lines: str) -> int:
        return log_in_from(server, peer, EMAIL, given, *[f"X-Forwarded-For: {line}" for line in lines])
    for i in range(5):                                        # the browser's own line first, a new address each time
        assert login(INSIDE, "wrong", f"10.0.{i}.1", f"{HERE}, {BALANCER}") == 401, i
    assert login(INSIDE, password, f"{HERE}, {BALANCER}") == 429             # one visitor, on one line or two
    assert login(INSIDE, password, HERE, f"{THERE}, {BALANCER}") == 200
    for i in range(5):                                        # no balancer's entry, only what the visitor wrote
        assert login(THERE, "wrong", f"10.0.{i}.1") == 401, i
    assert login(THERE, password, INSIDE) == login(THERE, password) == 429
    assert login(INSIDE, password, THERE) == 200


def test_the_email_that_sets_a_password_is_held_back_per_email_and_address_and_per_address(port, google, password):
    """Three for an email from one address and ten from an address, as api/README.md says."""
    def reset(addr: str, email: str = EMAIL) -> int:
        return browser(port, addr)("POST", "/api/reset", {"email": email})[0]
    assert [reset(HERE) for _ in range(4)] == [202, 202, 202, 429]
    assert reset(THERE) == 202                                              # the email's owner, from elsewhere
    assert len(google.sent) == 4                                            # the one held back asked no one
    assert [reset(BALANCER, f"n{i}@example.test") for i in range(11)] == [202] * 10 + [429]
    assert len([c for c in google.calls if c.endswith("sendOobCode")]) == 3 + 1 + 10


def test_a_refused_password_email_is_logged_on_one_line_with_the_address_it_was_counted_by(port, capsys):
    """An entry that is no address, which the load balancer never writes, can neither add a line nor fill the log."""
    for visitor, logged in [(HERE, HERE), (THERE, THERE), ("a\r\n b", r"a\x0d\x0a b"), ("c" * 1000, "c" * 64)]:
        asked = [browser(port, visitor)("POST", "/api/reset", {"email": EMAIL})[0] for _ in range(4)]
        assert asked == [202, 202, 202, 429], logged
        assert f"counted by {logged}\n" in capsys.readouterr().err


def test_public_is_an_https_origin_as_a_browser_writes_it_and_only_the_load_balancer_reaches_the_server(
        monkeypatch, tmp_path, capsys):
    for given, origin in [(PUBLIC, PUBLIC), ("https://Estim.Example:443/", PUBLIC),
                          ("https://estim.example:8443", "https://estim.example:8443")]:
        assert serve.public_origin(given) == origin, given
    for refused in ["http://estim.example", "estim.example", "https://estim.example/app", "https://a@estim.example",
                    "https://estim.example?x=1", "https://estim.example:99999", "https://"]:
        with pytest.raises((argparse.ArgumentTypeError, ValueError)):
            serve.public_origin(refused)
    monkeypatch.setenv("DATABASE_URL", f"host='{tmp_path}'")                # no database: nothing here may start
    for flags, why in [(["--public", PUBLIC, "--host", "localhost"], "--public listens on 127.0.0.1 only"),
                       (["--host", "0.0.0.0"], "a remote PostgreSQL-backed listener needs --public")]:
        with pytest.raises(SystemExit) as stopped:
            serve.main([*flags, "--port", "0"])
        assert stopped.value.code == 2 and why in capsys.readouterr().err
