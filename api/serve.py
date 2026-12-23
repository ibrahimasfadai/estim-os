"""Serve assigned tenders and the app from the private PostgreSQL database DATABASE_URL names (see api/README.md).

Run: .venv/bin/python -I api/serve.py [--app app/dist] [--port 8787]
     [--host 127.0.0.1 | --public https://estim.example.se]
"""
import argparse
import json
import mimetypes
import os
import re
import sys
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit
from uuid import UUID

import psycopg
from psycopg_pool import PoolTimeout

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from api import reading, review, uploads  # noqa: E402
from api.identity import (  # noqa: E402
    MAX_EMAIL,
    SESSION_TTL,
    Blocked,
    Google,
    NoAccess,
    Said,
    Sessions,
    Throttled,
    Unreachable,
    counted,
)
from api.objects import Objects  # noqa: E402
from api.postgres import Database, Tenders  # noqa: E402

LOCAL = r"(localhost|127\.0\.0\.1)(:\d+)?"
MAX_BODY = 1 << 20
# The files a private reading's review downloads, by action (api/review.py, decide): their type and name.
FILES = {"export": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "Kalkyl.xlsx"),
         "purchases": ("text/csv; charset=utf-8", "Inkop.csv")}
COOKIE = "estim_session"
# behind the proxy (--public) the browser keeps this cookie only from https, for this host alone and every path, so no
# other host of the site can set it; and it is told to reach the app by https only for a year
HOST_COOKIE = f"__Host-{COOKIE}"
HSTS = ("Strict-Transport-Security", "max-age=31536000")


class Server(ThreadingHTTPServer):
    # connections the kernel holds until the server takes them. With socketserver's 5, Linux reset part of a burst of 16
    # (its SYN cookies failed), as twenty people opening a project at once would be. The kernel caps it at somaxconn.
    request_queue_size = 1024
    sessions: Sessions
    app: Path
    public: str | None
    cookie: str

    def __init__(self, address: tuple[str, int], database: Database):
        self.database = database  # before the bind, whose failure calls server_close
        super().__init__(address, Handler)

    def server_close(self):
        super().server_close()
        self.database.pool.close()


class Handler(BaseHTTPRequestHandler):
    # a connection that sends nothing for a minute is closed, so one that stops before its request's end holds no
    # thread. The minute runs from the last piece, so an upload of any size on a slow line passes while its pieces come.
    # A reply is one write, which the minute bounds whole (see Accounts in api/README.md).
    timeout = 60
    server: Server
    store: Tenders
    who: dict
    query: dict[str, list[str]]

    endpoint = "HTTP"

    def log_request(self, code="-", size="-"):
        # Request targets may carry file names, project IDs or query secrets.
        self.log_message("%s %s", self.endpoint, code)

    def version_string(self) -> str:
        return "estim"

    pending: tuple
    defer = False

    def send(self, status: int, body: bytes, ctype="application/json; charset=utf-8", headers=(), kept=False):
        if self.defer:
            self.pending = (status, body, ctype, headers, kept)
        else:
            self.respond(status, body, ctype, headers, kept)

    def respond(self, status: int, body: bytes, ctype, headers, kept):
        """Every reply is read only as its Content-Type, runs no script but the app's own and is shown in no other
        site's frame; none but the app's own files (kept) may be kept by a browser or a proxy, so nothing of a project
        is given to the next person on the way."""
        self.send_response(status)
        always = [("Content-Type", ctype), ("Content-Length", str(len(body))), ("X-Content-Type-Options", "nosniff"),
                  ("Content-Security-Policy", "script-src 'self'; frame-ancestors 'none'"),
                  *([HSTS] if self.server.public else [])]
        for k, v in [*always, *([] if kept else [("Cache-Control", "no-store")]), *headers]:
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def reply(self, status: int, obj, headers=()):
        self.send(status, json.dumps(obj, ensure_ascii=False).encode(), headers=headers)

    def send_error(self, code: int, message: str | None = None, _explain: str | None = None):
        """A request the server cannot read, or whose method it has not, is refused like any other: one line, with the
        headers of every reply."""
        self.reply(code, {"error": message or self.responses.get(code, ("refused",))[0]})

    def dispatch(self):
        # Release the connection and commit successful writes before sending any bytes.
        self.defer = True
        try:
            self.route_request()
        except (NoAccess, psycopg.errors.InsufficientPrivilege):
            self.reply(403, {"error": "access denied"})
        except reading.Refused as e:
            self.reply(e.status, {"error": str(e)})
        except (psycopg.Error, PoolTimeout) as e:
            self.log_message("database: %s", type(e).__name__)
            self.reply(503, {"error": "database unavailable"})
        self.defer = False
        self.respond(*self.pending)

    def route_request(self):
        """The one way into a route: a request addressed to another host is refused, a request without a session gets
        401 unless its route is in OPEN, and a request that changes anything is refused unless the app's own page sent
        it."""
        host, public = self.headers.get("Host", ""), self.server.public
        try:
            url = urlsplit(self.path)
        except ValueError:
            return self.reply(400, {"error": "the request's path is no path"})
        if public and [h.lower() for h in self.headers.get_all("Host", [])] != [urlsplit(public).netloc]:
            return self.reply(403, {"error": f"this server answers only to {public}"})
        if not public and not re.fullmatch(LOCAL, host):
            return self.reply(403, {"error": "this server answers only to localhost and 127.0.0.1"})
        found = route(self.command, [unquote(p) for p in url.path.split("/")[1:]])
        if found:
            self.endpoint = f"{self.command} {found[0]}"
        token = cookie(self.headers.get("Cookie", ""), self.server.cookie)
        public_route = found and (self.command, found[0]) in OPEN
        who = None if public_route else self.server.sessions.session(token)
        if who is None and not public_route:
            return self.reply(401, {"error": "log in first"})
        if self.command not in ("GET", "HEAD") and not self.from_app(host):
            return self.reply(403, {"error": "a change is taken only from the app's own page"})
        if found is None:
            return self.reply(404, {"error": f"no route {self.command} {url.path}"})
        self.who, self.query = who or {}, parse_qs(url.query)
        _, handle, params = found
        if public_route:
            return handle(self, **params)
        # A cookie follows a sign-in in another tab. The tab's id does not, so a tender needs it also to be read.
        tab = self.headers.get("X-Estim-Session")
        if (tab or self.command != "GET") and tab != self.who["session"]:
            return self.reply(401, {"error": "session changed"})
        if handle == Handler.logout:
            return self.logout()
        if "slug" in params and not tab:
            raise NoAccess
        # A slow client sending JSON must not tie up a pooled connection.
        if handle == Handler.part and self.command == "PUT":
            n = self.length() or 0
            if not 0 < n <= uploads.CHUNK:
                raise reading.Refused(413, "invalid part length")
            self._chunk = self.rfile.read(n)
        if handle in (Handler.assignment, Handler.membership, Handler.begin, Handler.seal, Handler.decision,
                      Handler.bid):
            self._body = self.body()
        assert token is not None
        if handle in (Handler.seal, Handler.retry):
            # Submission authorizes work after this browser session ends. Require
            # fresh verification even during the ordinary login cache's grace period.
            try:
                if not self.server.sessions.session(token, fresh=True):
                    raise NoAccess
            except (Said, Unreachable):
                raise reading.Refused(503, "identity unavailable") from None
        if handle == Handler.membership and self.command == "POST":
            # Authorize before looking up an account. Don't hold a connection while
            # waiting for Google. The invitation write rechecks the role under lock.
            with self.server.database.request(token) as access:
                access.require_admin(params["firm"])
            params["uid"] = self.invitee()
        with self.server.database.request(token) as self.store:
            if slug := params.get("slug"):
                self.store.require(slug, self.command)
            handle(self, **params)
            # Do not publish a result if access ended during a file read, or before a write commits.
            if not self.store.active():
                raise NoAccess

    do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = dispatch

    def from_app(self, host: str) -> bool:
        """Whether the app's own page sent the request: its Origin is the public origin, scheme, host and port, or
        without one the address the request was sent to."""
        origin = self.headers.get("Origin", "")
        if self.server.public:
            return origin == self.server.public
        try:
            return bool(host) and urlsplit(origin).netloc == host
        except ValueError:
            return False

    def address(self) -> str:
        """Whom the request is from, for the guess limit: with --public the second entry from the end of
        X-Forwarded-For. Google's load balancer writes the visitor's address and then its own last, so what a visitor
        writes stands further forward. With fewer than two entries, or without --public, the connection's address."""
        entries = ",".join(self.headers.get_all("X-Forwarded-For", [])).split(",")
        return entries[-2].strip() if self.server.public and len(entries) > 1 else self.client_address[0]

    def throttled(self, error: str):
        """429, and a line in the log with the address the tries were counted by, to compare with the visitor's in
        Cloud Run's own log. An entry that is no address is cut short, and log_message escapes a line break in it."""
        self.log_message("too many tries, counted by %.64s", counted(self.address()))
        self.reply(429, {"error": error})

    def set_cookie(self, value: str, age: int) -> tuple[str, str]:
        """The session cookie, Secure behind the proxy."""
        secure = "; Secure" if self.server.public else ""
        return "Set-Cookie", f"{self.server.cookie}={value}; Path=/; HttpOnly; SameSite=Lax; Max-Age={age}{secure}"

    def length(self) -> int | None:
        """The body's length in bytes, None when the request does not give it. Raises Refused for a length that is not a
        whole number of bytes, which would leave the request unread or unanswered."""
        n = self.headers.get("Content-Length")
        if n is not None and not (n.isascii() and n.isdigit()):
            raise reading.Refused(400, "Content-Length is not a number of bytes")
        return None if n is None else int(n)

    def body(self):
        if hasattr(self, "_body"):
            return self._body
        n = self.length() or 0
        if n > MAX_BODY:
            raise reading.Refused(413, f"body over {MAX_BODY} bytes")
        try:
            return json.loads(self.rfile.read(n))
        except ValueError:
            raise reading.Refused(400, "the body is not JSON") from None

    def fields(self, *names: str) -> list[str]:
        """The named string fields of a JSON object body. Raises Refused."""
        b = self.body()
        if not (isinstance(b, dict) and all(isinstance(b.get(n), str) for n in names)):
            raise reading.Refused(400, f"expected a JSON object with {', '.join(names)}")
        return [b[n] for n in names]

    def start(self, made: tuple[str, dict]):
        token, person = made
        self.reply(200, person, [self.set_cookie(token, SESSION_TTL)])

    def login(self):
        try:
            body = self.body()
            if not isinstance(body, dict) or not all(isinstance(body.get(k), str) for k in ("email", "password")):
                return self.reply(400, {"error": "expected a JSON object with email, password"})
            invitation = body.get("invitation")
            if invitation is not None and not isinstance(invitation, str):
                raise NoAccess
            made = self.server.sessions.login(body["email"], body["password"], self.address(), invitation)
        except NoAccess:
            return self.reply(403, {"error": "membership or verification required", "code": "membership"})
        except reading.Refused as e:
            return self.reply(e.status, {"error": str(e)})
        except Throttled:
            return self.throttled("too many wrong passwords; wait a quarter of an hour")
        except Blocked:
            return self.reply(403, {"error": "this account is blocked"})
        except (Said, Unreachable) as e:
            return self.google(e)
        except ValueError as e:
            return self.reply(400, {"error": str(e)})
        if made is None:
            return self.reply(401, {"error": "wrong email or password"})
        self.server.sessions.end(cookie(self.headers.get("Cookie", ""), self.server.cookie))
        self.start(made)

    def reset(self):
        try:
            email, = self.fields("email")
            if said := self.server.sessions.reset(email, self.address()):
                self.log_message("Google: %s", said)
        except reading.Refused as e:
            return self.reply(e.status, {"error": str(e)})
        except Throttled:
            return self.throttled("too many requests for the email; wait a quarter of an hour")
        except Unreachable as e:
            return self.google(e)
        except ValueError as e:
            return self.reply(400, {"error": str(e)})
        self.reply(202, {})

    def google(self, e: Said | Unreachable):
        """502 when Google said no, 503 when it did not answer; why goes to the log and not to the browser."""
        self.log_message("Google: %s", e)
        if isinstance(e, Said):
            return self.reply(502, {"error": "Google's log-in service said no; the server's log says why"})
        self.reply(503, {"error": "Google's log-in service does not answer"})

    def logout(self):
        self.server.sessions.end(cookie(self.headers.get("Cookie", ""), self.server.cookie))
        self.send(204, b"", headers=[self.set_cookie("", 0)])

    def me(self):
        self.reply(200, {**self.who, "firms": self.store.member_of()})

    def invitee(self) -> str | None:
        google = self.server.sessions.google
        body = self.body()
        try:
            if isinstance(body, dict) and "email" in body:
                address, = self.fields("email")
                address = address.strip().lower()
                if "uid" in body or "@" not in address or len(address) > MAX_EMAIL:
                    raise reading.Refused(400, "expected one email address")
                account = google.by_email(address)
            else:
                uid, = self.fields("uid")
                account = google.account(uid)
        except (Said, Unreachable) as e:
            raise reading.Refused(503 if isinstance(e, Unreachable) else 502, "account lookup failed") from None
        if account and account.get("emailVerified") is True and not account.get("disabled"):
            return account.get("localId")
        return None

    def membership(self, firm: str, uid: str | None = None):
        try:
            target = UUID(firm)
        except ValueError:
            raise NoAccess from None
        project = self.server.sessions.google.project
        if self.command == "POST":
            if not uid:
                # A demoted admin must not learn even a negative lookup result.
                self.store.require_admin(firm)
                raise reading.Refused(422, "an active account with a verified email is required")
            self.reply(201, {"invitation": self.store.invite(target, project, uid)})
        else:
            uid, = self.fields("uid")
            if not uid:
                raise NoAccess
            self.store.revoke(target, project, uid)
            self.send(204, b"")

    def assignment(self, slug: str):
        if self.command == "POST":
            uid, role = self.fields("uid", "role")
        else:
            uid, = self.fields("uid")
            role = None
        self.store.assign(slug, self.server.sessions.google.project, uid, role)
        self.send(204, b"")

    def bid(self, slug: str):
        self.reply(200, self.store.set_bid(slug, self.body()))

    def projects(self):
        self.reply(200, self.store.listed())

    def bundle(self, slug: str):
        run, bundle, _, _ = review.delivered(self.store.db, slug)
        self.reply(200, bundle, [("X-Run-Id", run)])

    def begin(self, firm: str):
        self.reply(201, uploads.create(self.store.db, firm, self.body()))

    def progress(self, slug: str):
        objects = Objects(self.server.sessions.google) if self.command == "POST" else None
        self.reply(200, uploads.status(self.store.db, slug, objects))

    def part(self, slug: str):
        db = self.store.db
        data = self._chunk if self.command == "PUT" else None
        raw = uploads.transfer(db, Objects(self.server.sessions.google), slug,
                               self.headers.get("X-Estim-Version", ""), self.headers.get("X-Estim-Part", ""), data)
        if data is None:
            assert isinstance(raw, bytes)
            self.send(200, raw, "application/octet-stream", headers=[("Content-Disposition", "attachment")])
        else:
            self.send(204, b"")

    def seal(self, slug: str):
        receipt = uploads.submit(self.store.db, slug, self.body())
        self.reply(202 if receipt["state"] == "pending_verification" else 200, receipt)

    def status(self, slug: str, run_id: str):
        self.reply(200, uploads.job(self.store.db, slug, run_id))

    def review(self, slug: str, run_id: str):
        self.reply(200, review.current(self.store.db, slug, run_id))

    def source(self, slug: str, run_id: str):
        self.send(200, review.page(self.store.db, slug, run_id, self.query), "image/webp")

    def decision(self, slug: str, run_id: str, action: str):
        result = review.decide(self.store.db, slug, run_id, action, self.body(), self.who["email"])
        if isinstance(result, bytes):
            kind, name = FILES[action]
            return self.send(200, result, kind, headers=[("Content-Disposition", f'attachment; filename="{name}"')])
        self.reply(200, result)

    def cancel(self, slug: str, run_id: str):
        uploads.cancel(self.store.db, slug, run_id)
        self.reply(202, uploads.job(self.store.db, slug, run_id))

    def retry(self, slug: str, run_id: str):
        uploads.resume(self.store.db, slug, run_id)
        self.reply(202, uploads.job(self.store.db, slug, run_id))

    def remove(self, slug: str):
        uploads.remove(self.store.db, Objects(self.server.sessions.google), slug)
        self.send(204, b"")

    def asset(self, slug: str, path: list[str]):
        """A finished reading's manifest, file check and cited pages."""
        db = self.store.db
        if path == ["manifest.json"] or path == ["files.json"]:
            _, bundle, sources, files = review.delivered(db, slug)
            return self.reply(200, review.manifest(slug, bundle, sources) if path[0] == "manifest.json" else files)
        if len(path) == 2 and path[0] == "pages":
            return self.send(200, review.cited(db, slug, path[1]), "image/webp")
        raise reading.Refused(404, "no such file")

    def app(self, path: list[str]):
        """A file of the built app, or its index.html for any other path, which the app's router reads."""
        base = self.server.app.resolve()
        file = base.joinpath(*path).resolve()
        if not file.is_relative_to(base):
            return self.reply(403, {"error": "path leaves its folder"})
        if not file.is_file():
            file = base / "index.html"
        if not file.is_file():
            return self.reply(404, {"error": "no such file"})
        self.send(200, file.read_bytes(), mimetypes.guess_type(file.name)[0] or "application/octet-stream", kept=True)


# Every route the server has, tried in order. <name> takes one path segment, <*name> the rest of the path.
ROUTES = [
    ("POST", "/api/login", Handler.login),
    ("POST", "/api/reset", Handler.reset),
    ("POST", "/api/logout", Handler.logout),
    ("GET", "/api/me", Handler.me),
    ("POST", "/api/firms/<firm>/members", Handler.membership),
    ("DELETE", "/api/firms/<firm>/members", Handler.membership),
    ("POST", "/api/firms/<firm>/uploads", Handler.begin),
    ("GET", "/api/projects/<slug>/upload", Handler.progress),
    ("POST", "/api/projects/<slug>/upload/resume", Handler.progress),
    ("PUT", "/api/projects/<slug>/upload", Handler.part),
    ("POST", "/api/projects/<slug>/upload/seal", Handler.seal),
    ("GET", "/api/projects/<slug>/files", Handler.part),
    ("GET", "/api/projects", Handler.projects),
    ("GET", "/api/projects/<slug>", Handler.bundle),
    ("DELETE", "/api/projects/<slug>", Handler.remove),
    ("GET", "/api/projects/<slug>/runs/<run_id>", Handler.status),
    ("GET", "/api/projects/<slug>/runs/<run_id>/review", Handler.review),
    ("GET", "/api/projects/<slug>/runs/<run_id>/review/page", Handler.source),
    ("POST", "/api/projects/<slug>/runs/<run_id>/review/<action>", Handler.decision),
    ("POST", "/api/projects/<slug>/runs/<run_id>/cancel", Handler.cancel),
    ("POST", "/api/projects/<slug>/runs/<run_id>/retry", Handler.retry),
    ("POST", "/api/projects/<slug>/status", Handler.bid),
    ("POST", "/api/projects/<slug>/members", Handler.assignment),
    ("DELETE", "/api/projects/<slug>/members", Handler.assignment),
    ("GET", "/b/<slug>/<*path>", Handler.asset),
    ("GET", "/<*path>", Handler.app),
]
# The routes a browser with no session needs: the app's own files, log-in, and the email that sets a password.
OPEN = {("POST", "/api/login"), ("POST", "/api/reset"), ("GET", "/<*path>")}
# The first segments the API uses; the app's files are every other path.
API_ROOTS = {p.split("/")[1] for _, p, _ in ROUTES if not p.startswith("/<")}


def route(method: str, parts: list[str]) -> tuple[str, Callable[..., None], dict] | None:
    """(pattern, handler, values of its placeholders) of the first route that takes the request, or None."""
    for m, pattern, fn in ROUTES:
        if m == method and (values := fit(pattern.split("/")[1:], parts)) is not None:
            return pattern, fn, values
    return None


def fit(want: list[str], parts: list[str]) -> dict | None:
    values: dict = {}
    for i, w in enumerate(want):
        if w.startswith("<*"):
            if len(parts) <= i or (i == 0 and parts[0] in API_ROOTS):
                return None
            values[w[2:-1]] = parts[i:]
            return values
        if i >= len(parts) or not parts[i] or (not w.startswith("<") and w != parts[i]):
            return None
        if w.startswith("<"):
            values[w[1:-1]] = parts[i]
    return values if len(parts) == len(want) else None


def cookie(header: str, name: str) -> str | None:
    for part in header.split(";"):
        k, _, v = part.strip().partition("=")
        if k == name:
            return v
    return None


def public_origin(text: str) -> str:
    """The https origin the app is opened at, as a browser writes it in Origin: https://host, and :port unless 443."""
    u = urlsplit(text)
    if u.scheme != "https" or not u.hostname or "@" in u.netloc or u.path not in ("", "/") or u.query or u.fragment:
        raise argparse.ArgumentTypeError(f"{text!r} is not an https origin such as https://estim.example.se")
    return f"https://{u.hostname}" + ("" if u.port in (None, 443) else f":{u.port}")


def server(database: Database, google: Google, host="127.0.0.1", port=0, app: Path = ROOT / "app" / "dist",
           public: str | None = None) -> Server:
    """A server on the database, whose connections it closes with itself. Its accounts are in google; behind the proxy
    it answers as the public origin (see public_origin)."""
    srv = Server((host, port), database)
    srv.sessions, srv.app = Sessions(database, google), app
    srv.public, srv.cookie = public, HOST_COOKIE if public else COOKIE
    return srv


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--app", type=Path, default=ROOT / "app" / "dist", help="the built app, served at every path "
                    "outside /api/ and /b/")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8787)
    ap.add_argument("--public", type=public_origin, help="the https origin the app is opened at, through "
                    "Google's load balancer (see Behind a proxy in api/README.md)")
    a = ap.parse_args(argv)
    url, cloud = os.environ.get("DATABASE_URL"), os.environ.get("K_SERVICE")
    if not url:
        ap.error("DATABASE_URL is required")
    if a.public and a.host != "127.0.0.1" and not (cloud and a.host == "0.0.0.0"):
        ap.error("--public listens on 127.0.0.1 only outside Cloud Run; leave out --host")
    if not a.public and (cloud or a.host not in ("127.0.0.1", "localhost")):
        ap.error("a remote listener needs --public")
    try:
        google = Google.from_settings()
        srv = server(Database(url), google, a.host, a.port, a.app, a.public)
    except (ValueError, psycopg.Error, PoolTimeout) as e:
        raise SystemExit(f"refused: check DATABASE_URL, schema and runtime role ({type(e).__name__})") from None
    except LookupError as e:
        raise SystemExit(f"refused: no {e} in the environment, so no one could log in; see Accounts in api/README.md"
                         ) from None
    print(f"serving the app in {a.app} on http://{a.host}:{srv.server_address[1]}"
          f"{f' for {a.public}' if a.public else ''}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
