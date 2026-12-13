"""Behind the proxy (--public) the server answers only as the public origin, counts wrong passwords against the address
the proxy wrote, keeps its session in a __Host- cookie and tells the browser to stay on https. Driven over real HTTP
against api/serve.py started with --public as a process of its own; each test's client stands where the proxy on this
machine does, so it writes X-Forwarded-For as the proxy would. A connection from another machine is the one thing a
process bound to 127.0.0.1 cannot be given, so that test hands the server a connection as if it had accepted one from
afar. The accounts are invented, and each password is made fresh by the test."""
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import threading
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from client import Client  # noqa: E402

from api import serve  # noqa: E402
from api.accounts import SESSION_TTL, Accounts  # noqa: E402
from api.store import Store  # noqa: E402
from pipeline import save  # noqa: E402

PUBLIC, HOST, COOKIE = "https://estim.example", "estim.example", "__Host-estim_session"
HSTS = "max-age=31536000"
RUN = "20260101-000000"
EMAIL, NAME = "testa@example.com", "Testa Testsson"
OTHER = "prova@example.com", "Prova Provsson"
INDEX = b"<!doctype html><title>Estim</title>"
# an address of the browser the proxy writes last in X-Forwarded-For, and another
HERE, THERE = "203.0.113.5", "198.51.100.7"


def invent(root: Path) -> list[str]:
    """An invented world under root: one finished run of the project demo and the built app. Its flags for serve.py."""
    d = root / "runs" / "demo" / RUN
    save(d / "bundle.json", {"meta": {"id": "demo", "name": "Demo", "addedAt": RUN},
                             "posts": [{"nr": "1.1", "sec": "1", "name": "Laddbox", "q": 6, "unit": "st", "t": 1.5}],
                             "krav": [{"id": "K1", "text": "Laddboxar monteras", "posts": ["1.1"]}]})
    save(d / "report.json", {"posts": 1, "hours": 9.0})
    save(d / "intake.json", {"files": []})
    save(d / "b" / "pages" / "D1-1.webp", b"RIFF....WEBP")
    save(root / "app" / "index.html", INDEX)
    save(root / "app" / "assets" / "main.js", b"export {}")
    return ["--runs", str(root / "runs"), "--projects", str(root / "projects"), "--state", str(root / "state"),
            "--app", str(root / "app")]


@pytest.fixture
def public(tmp_path):
    """The port of `api/serve.py --public https://estim.example` on the invented world, and its accounts. Whatever the
    test sent, the server's log holds no traceback."""
    flags, log = invent(tmp_path), tmp_path / "server.log"
    with log.open("w") as err:
        proc = subprocess.Popen([sys.executable, "-I", str(ROOT / "api" / "serve.py"), *flags, "--port", "0",
                                 "--public", PUBLIC], stdout=subprocess.PIPE, stderr=err, text=True,
                                env={**os.environ, "ESTIM_DATA": str(tmp_path)})
    try:
        started = proc.stdout.readline() if proc.stdout else ""
        found = re.search(rf"on http://127\.0\.0\.1:(\d+) for {PUBLIC},", started)
        assert found, f"the server did not start: {started!r} {log.read_text()}"
        yield int(found[1]), Accounts(tmp_path / "state" / "estim.db")
    finally:
        proc.terminate()
        proc.wait(10)
    assert "Traceback" not in log.read_text()


def browser(port: int, addr: str = HERE) -> Client:
    """A browser at addr that opens the app at the public origin, as the proxy passes its requests on: addressed to the
    public host, with addr written last in X-Forwarded-For."""
    return Client(port, origin=PUBLIC, name=COOKIE, headers={"Host": HOST, "X-Forwarded-For": addr})


def person(port: int, accounts: Accounts, email=EMAIL, name=NAME, addr=HERE) -> tuple[Client, str]:
    """A browser at addr logged in as a new invented account, and its password."""
    password, client = secrets.token_urlsafe(16), browser(port, addr)
    assert client.set_password(accounts.add(email, name), password) == 200
    return client, password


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


def from_afar(srv: serve.Server, addr: str, request: bytes) -> tuple[int, dict[str, str], bytes]:
    """The answer to a request on a connection from addr, another machine: the server is handed one end of a socket as
    it is handed each connection it accepts, with addr as the peer, and the request is written on the other end."""
    ours, theirs = socket.socketpair()
    with ours:
        ours.settimeout(5)
        srv.process_request(theirs, (addr, 40000))
        ours.sendall(request)
        return parse(b"".join(iter(lambda: ours.recv(65536), b"")))


def log_in(host: str, origin: str, email: str, password: str, *lines: str) -> bytes:
    """A log-in addressed to host from a page of origin, as bytes."""
    body = json.dumps({"email": email, "password": password})
    return "\r\n".join(["POST /api/login HTTP/1.0", f"Host: {host}", f"Origin: {origin}", *lines,
                        "Content-Type: application/json", f"Content-Length: {len(body)}", "", body]).encode()


def plain(status: int, body: bytes) -> bool:
    """A refusal is one line of JSON that says why."""
    return status in (400, 403) and b"\n" not in body and set(json.loads(body)) == {"error"}


def test_a_request_to_the_public_host_is_served_and_one_to_any_other_host_or_none_is_refused(public):
    port, accounts = public
    a, _ = person(port, accounts)
    assert a("GET", "/")[::2] == (200, INDEX) and a("GET", "/api/me")[0] == 200
    for host in ["evil.example", f"{HOST}.evil.example", f"evil.{HOST}", f"{HOST}:8443", "localhost",
                 f"localhost:{port}", "127.0.0.1", f"127.0.0.1:{port}", ""]:
        for method, path in [("GET", "/"), ("GET", "/api/me"), ("POST", "/api/logout")]:
            status, _, body = a(method, path, headers={"Host": host})
            assert plain(status, body) and status == 403, (host, method, path)
    cookie = f"Cookie: {COOKIE}={a.cookie}"
    for hosts in [[], [HOST, "evil.example"], ["evil.example", HOST]]:      # none, and two
        status, _, body = by_hand(port, "\r\n".join(["GET /api/me HTTP/1.0", *[f"Host: {h}" for h in hosts], cookie,
                                                     "", ""]))
        assert plain(status, body) and status == 403, hosts
    assert a("GET", "/api/me")[0] == 200                                    # still logged in


@pytest.mark.parametrize("origin", ["http://estim.example", "https://estim.example:8443", "http://estim.example:443",
                                    "https://evil.example", "https://estim.example.evil.example", "null", "http://[",
                                    None])
def test_a_request_that_changes_anything_is_taken_only_from_the_public_origin(public, origin):
    port, accounts = public
    a, password = person(port, accounts)
    sent = {"Origin": origin}
    made = {"id": str(uuid.uuid4()), "run_id": RUN, "kind": "override", "key": "1.1", "value": {"q": 3}, "by": EMAIL}
    for method, path, body in [("POST", "/api/projects/demo/changes", made), ("DELETE", "/api/projects/demo", None),
                               ("POST", "/api/logout", None)]:
        status, _, said = a(method, path, body, sent)
        assert plain(status, said) and status == 403, (method, path)
    status, _, said = browser(port)("POST", "/api/login", {"email": EMAIL, "password": password}, sent)
    assert plain(status, said) and status == 403
    assert a("GET", "/api/changes")[:3:2] == (200, b"")                     # nothing stored, and still logged in
    assert a("POST", "/api/projects/demo/changes", made)[0] == 201          # from the public origin it is taken
    assert browser(port).login(EMAIL, password) == 200


def test_the_session_is_a_host_cookie_that_is_secure_and_a_cookie_under_the_old_name_is_no_session(public):
    port, accounts = public
    status, headers, _ = browser(port)("POST", "/api/password", {"token": accounts.add(EMAIL, NAME),
                                                                 "password": secrets.token_urlsafe(16)})
    name, _, rest = headers["Set-Cookie"].partition("=")
    value, *attrs = rest.split("; ")
    assert status == 200 and name == COOKIE
    assert attrs == ["Path=/", "HttpOnly", "SameSite=Lax", f"Max-Age={SESSION_TTL}", "Secure"]   # and no Domain
    held = browser(port)
    held.cookie = value
    assert held("GET", "/api/me")[0] == 200
    for header in [f"estim_session={value}", f"__host-estim_session={value}", f"__Secure-estim_session={value}"]:
        assert browser(port)("GET", "/api/me", headers={"Cookie": header})[0] == 401, header
    status, headers, _ = held("POST", "/api/logout")
    assert (status, headers["Set-Cookie"]) == (204, f"{COOKIE}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0; Secure")
    assert held("GET", "/api/me")[0] == 401


def test_every_reply_tells_the_browser_to_stay_on_https(public):
    port, accounts = public
    anyone, (a, _) = browser(port), person(port, accounts)
    said = []
    for method, pattern, _ in sorted(serve.ROUTES, key=lambda r: r[1] == "/api/logout"):    # log-out last
        path = pattern.replace("<slug>", "demo").replace("<run_id>", RUN).replace("<*path>", "pages/D1-1.webp")
        for who in (anyone, a):
            status, headers, _ = who(method, path)
            said.append((status, headers["Strict-Transport-Security"], method, pattern))
    a, _ = person(port, accounts)
    replies = [a("GET", "/"), a("GET", "/assets/main.js"), a("GET", "/api/nothing"), a("GET", "/b/demo/../../run.json"),
               a("GET", "/api/me", headers={"Host": "evil.example"}),
               a("POST", "/api/logout", headers={"Origin": "http://estim.example"}),
               by_hand(port, f"POST /api/login HTTP/1.0\r\nHost: {HOST}\r\nOrigin: {PUBLIC}\r\nContent-Length: -1\r\n"
                             "\r\n"),
               by_hand(port, f"GET http://[ HTTP/1.0\r\nHost: {HOST}\r\n\r\n"),
               by_hand(port, f"TRACE / HTTP/1.0\r\nHost: {HOST}\r\n\r\n"),
               by_hand(port, "GET / HTTP/1.0\r\n" + "".join(f"X-{i}: 1\r\n" for i in range(101)) + "\r\n")]
    said += [(status, headers["Strict-Transport-Security"], "", "") for status, headers, _ in replies]
    assert {s for s, *_ in said} >= {200, 204, 400, 401, 403, 404, 431, 501}
    assert [s for s in said if s[1] != HSTS] == []


def test_the_address_is_the_one_the_proxy_wrote_last_and_not_one_the_browser_wrote_before_it(public):
    port, accounts = public
    _, password = person(port, accounts)
    for i in range(20):
        made_up = browser(port, f"10.0.{i}.1, {HERE}")
        assert made_up.login(f"n{i}@example.com", secrets.token_urlsafe(16)) == 401, i
    assert browser(port, f"10.0.99.1, {HERE}").login(EMAIL, password) == 429
    assert browser(port, HERE).login(EMAIL, password) == 429
    assert browser(port, f"{HERE}, {THERE}").login(EMAIL, password) == 200     # another browser


def test_of_two_header_lines_the_address_is_the_last_entry_of_the_proxy_s_line_after_the_browser_s(public):
    port, accounts = public
    _, password = person(port, accounts)
    for i in range(5):                                        # the browser's own line first, a new address each time
        lines = (f"X-Forwarded-For: 10.0.{i}.1", f"X-Forwarded-For: {HERE}")
        assert by_hand(port, log_in(HOST, PUBLIC, EMAIL, secrets.token_urlsafe(16), *lines).decode())[0] == 401, i
    lines = ("X-Forwarded-For: 10.0.99.1", f"X-Forwarded-For: {HERE}")
    assert by_hand(port, log_in(HOST, PUBLIC, EMAIL, password, *lines).decode())[0] == 429
    lines = (f"X-Forwarded-For: {HERE}", f"X-Forwarded-For: {THERE}")
    assert by_hand(port, log_in(HOST, PUBLIC, EMAIL, password, *lines).decode())[0] == 200


def test_five_wrong_passwords_stop_that_email_from_that_address_only(public):
    port, accounts = public
    _, password = person(port, accounts)
    _, other = person(port, accounts, *OTHER)
    for _ in range(4):
        assert browser(port, HERE).login(EMAIL, secrets.token_urlsafe(16)) == 401
    assert browser(port, THERE).login(EMAIL, password) == 200                 # the owner, from where they are
    assert browser(port, HERE).login(EMAIL, secrets.token_urlsafe(16)) == 401
    assert browser(port, HERE).login(EMAIL, password) == 429
    assert browser(port, THERE).login(EMAIL, password) == 200
    assert browser(port, HERE).login(OTHER[0], other) == 200                  # the address, to another account


def test_an_ipv6_line_that_takes_a_new_address_for_every_try_is_counted_as_its_64(public):
    port, accounts = public
    _, password = person(port, accounts)
    for i in range(1, 6):                                                     # a home or mobile line owns its /64
        assert browser(port, f"2001:db8:1:1::{i}").login(EMAIL, secrets.token_urlsafe(16)) == 401, i
    assert browser(port, "2001:db8:1:1:ffff::6").login(EMAIL, password) == 429
    assert browser(port, "2001:DB8:1:1:0:0:0:7").login(EMAIL, password) == 429  # however it is written
    assert browser(port, "2001:db8:1:2::1").login(EMAIL, password) == 200     # another line
    for i in range(1, 21):
        assert browser(port, f"2001:db8:2:2::{i:x}").login(f"n{i}@example.com", secrets.token_urlsafe(16)) == 401, i
    assert browser(port, "2001:db8:2:2::99").login(EMAIL, password) == 429
    assert browser(port, "2001:db8:2:3::99").login(EMAIL, password) == 200


def test_an_ipv4_address_written_as_ipv6_is_that_address_and_an_entry_that_is_no_address_is_counted_too(public):
    port, accounts = public
    _, password = person(port, accounts)
    for addr in ["::ffff:203.0.113.5", "203.0.113.5", "::ffff:cb00:7105", "::FFFF:203.0.113.5", "203.0.113.5"]:
        assert browser(port, addr).login(EMAIL, secrets.token_urlsafe(16)) == 401, addr
    assert browser(port, "203.0.113.5").login(EMAIL, password) == 429
    assert browser(port, "::ffff:203.0.113.5").login(EMAIL, password) == 429
    assert browser(port, "::ffff:203.0.113.6").login(EMAIL, password) == 200  # another IPv4 address, not one /64
    for _ in range(5):
        assert browser(port, "unknown").login(EMAIL, secrets.token_urlsafe(16)) == 401
    assert browser(port, "unknown").login(EMAIL, password) == 429


@pytest.fixture
def in_process(tmp_path):
    """serve.server on the invented world as main starts it with --public, in this process."""
    invent(tmp_path)
    srv = serve.server(Store(tmp_path / "runs", tmp_path / "state"), tmp_path / "projects", app=tmp_path / "app",
                       public=PUBLIC)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv
    srv.shutdown()
    srv.server_close()


def test_a_connection_from_another_machine_has_no_say_through_the_header(in_process):
    password = secrets.token_urlsafe(16)
    assert browser(in_process.server_address[1]).set_password(in_process.accounts.add(EMAIL, NAME), password) == 200
    named = f"X-Forwarded-For: {HERE}"                      # each try names as its address the browser at HERE
    for i in range(20):
        assert from_afar(in_process, THERE, log_in(HOST, PUBLIC, f"n{i}@example.com", "wrong", named))[0] == 401, i
    assert from_afar(in_process, THERE, log_in(HOST, PUBLIC, EMAIL, password, named))[0] == 429
    assert browser(in_process.server_address[1], HERE).login(EMAIL, password) == 200


def test_without_public_five_wrong_passwords_stop_that_email_from_that_address_only(tmp_path):
    invent(tmp_path)
    srv = serve.server(Store(tmp_path / "runs", tmp_path / "state"), tmp_path / "projects", app=tmp_path / "app")
    try:
        port, password = srv.server_address[1], secrets.token_urlsafe(16)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        assert Client(port).set_password(srv.accounts.add(EMAIL, NAME), password) == 200
        local = f"127.0.0.1:{port}"
        for _ in range(5):
            assert from_afar(srv, HERE, log_in(local, f"http://{local}", EMAIL, "wrong"))[0] == 401
        assert from_afar(srv, HERE, log_in(local, f"http://{local}", EMAIL, password))[0] == 429
        assert from_afar(srv, THERE, log_in(local, f"http://{local}", EMAIL, password))[0] == 200
        for i in range(5):                          # from this machine, a new address named each time: no proxy here
            named = Client(port, headers={"X-Forwarded-For": f"10.0.{i}.1"})
            assert named.login(EMAIL, secrets.token_urlsafe(16)) == 401, i
        assert Client(port, headers={"X-Forwarded-For": "10.0.99.1"}).login(EMAIL, password) == 429
    finally:
        srv.shutdown()
        srv.server_close()


def test_without_public_a_request_the_server_cannot_read_is_refused_in_one_line(tmp_path):
    invent(tmp_path)
    srv = serve.server(Store(tmp_path / "runs", tmp_path / "state"), tmp_path / "projects", app=tmp_path / "app")
    try:
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        for request in [f"POST /api/login HTTP/1.0\r\nHost: 127.0.0.1:{port}\r\nOrigin: http://[\r\n\r\n",
                        f"GET http://[ HTTP/1.0\r\nHost: 127.0.0.1:{port}\r\n\r\n"]:
            status, headers, body = by_hand(port, request)
            assert plain(status, body) and "Strict-Transport-Security" not in headers, request
        status, headers, body = by_hand(port, f"TRACE / HTTP/1.0\r\nHost: 127.0.0.1:{port}\r\n\r\n")
        assert (status, headers["X-Content-Type-Options"], b"\n" in body) == (501, "nosniff", False)
    finally:
        srv.shutdown()
        srv.server_close()


def test_user_add_prints_its_link_at_the_public_origin_and_public_is_an_https_origin(tmp_path, capsys):
    state = str(tmp_path / "state")
    for given, link in [(PUBLIC, PUBLIC), ("https://Estim.Example:443/", PUBLIC),
                        ("https://estim.example:8443", "https://estim.example:8443")]:
        serve.main(["user", "add", EMAIL, NAME, "--state", state, "--public", given])
        assert capsys.readouterr().out.split()[-1].startswith(f"{link}/losenord#"), given
    for wrong in ["http://estim.example", "estim.example", "https://estim.example/app", "https://a@estim.example",
                  "https://estim.example?x=1", "https://estim.example:99999", "https://"]:
        with pytest.raises(SystemExit):
            serve.main(["user", "add", EMAIL, NAME, "--state", state, "--public", wrong])
    # the header is the proxy's only on a server that it alone reaches; a server that starts would wait, so 10 s fail it
    refused = subprocess.run([sys.executable, "-I", str(ROOT / "api" / "serve.py"), *invent(tmp_path), "--port", "0",
                              "--public", PUBLIC, "--host", "localhost"], capture_output=True, text=True, timeout=10)
    assert refused.returncode == 2 and "--public listens on 127.0.0.1 only" in refused.stderr


def test_a_public_origin_on_this_machine_still_gets_a_secure_host_cookie(tmp_path):
    invent(tmp_path)
    srv = serve.server(Store(tmp_path / "runs", tmp_path / "state"), tmp_path / "projects", app=tmp_path / "app",
                       public="https://localhost:8443")
    try:
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        status, headers, _ = Client(srv.server_address[1], origin="https://localhost:8443", headers={
            "Host": "localhost:8443"})("POST", "/api/password", {"token": srv.accounts.add(EMAIL, NAME),
                                                                 "password": secrets.token_urlsafe(16)})
        assert status == 200 and headers["Set-Cookie"].startswith(f"{COOKIE}=")
        assert headers["Set-Cookie"].endswith("; Secure")
    finally:
        srv.shutdown()
        srv.server_close()
