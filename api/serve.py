"""Serve assigned tenders and the app. DATABASE_URL selects the private PostgreSQL database.
Only the loopback identity simulator can use the shared SQLite fixtures (see api/README.md).

Run: .venv/bin/python -I api/serve.py [--runs runs] [--projects projects] [--state state] [--app app/dist]
     [--port 8787] [--host 127.0.0.1 | --public https://estim.example.se]
     .venv/bin/python -I api/serve.py pin <slug> <run_id>
     .venv/bin/python -I api/serve.py project remove <slug>
     .venv/bin/python -I api/serve.py backup <folder>
     .venv/bin/python -I api/serve.py restore <backup file>
     .venv/bin/python -I api/serve.py routes
"""
import argparse
import errno
import json
import mimetypes
import os
import re
import sys
from collections.abc import Callable
from contextlib import ExitStack
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit
from uuid import UUID

import psycopg
from psycopg_pool import PoolTimeout

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from api import backup, reading, review, uploads  # noqa: E402
from api.identity import (  # noqa: E402
    MAX_EMAIL,
    SESSION_TTL,
    Blocked,
    Google,
    LocalLogins,
    NoAccess,
    Said,
    Sessions,
    Throttled,
    Unreachable,
    counted,
)
from api.objects import Objects  # noqa: E402
from api.postgres import Database, Tenders  # noqa: E402
from api.store import Invalid, Stale, Store, authors, fold, label_index  # noqa: E402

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
    store: Store
    database: Database | None = None
    sessions: Sessions
    projects: Path
    app: Path
    loopback: bool
    public: str | None
    cookie: str

    def __init__(self, address: tuple[str, int], held: ExitStack):
        self.held = held  # before the bind, whose failure calls server_close
        super().__init__(address, Handler)

    def server_close(self):
        super().server_close()
        self.held.close()


class Handler(BaseHTTPRequestHandler):
    # a connection that sends nothing for a minute is closed, so one that stops before its request's end holds no
    # thread. The minute runs from the last piece, so an upload of any size on a slow line passes while its pieces come.
    # A reply is one write, which the minute bounds whole (see Accounts in api/README.md).
    timeout = 60
    server: Server
    store: Store | Tenders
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
        if self.server.loopback and not public and not re.fullmatch(LOCAL, host):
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
        database = self.server.database
        if not database:
            self.store = self.server.store
            return handle(self, **params)
        if public_route:
            return handle(self, **params)
        # A cookie follows a sign-in in another tab. The tab's id does not.
        tab = self.headers.get("X-Estim-Session")
        if (tab or self.command != "GET") and tab != self.who["session"]:
            return self.reply(401, {"error": "session changed"})
        if handle == Handler.logout:
            return self.logout()
        if handle in (Handler.progress, Handler.part) and not tab:
            raise NoAccess
        if handle == Handler.upload:
            raise NoAccess  # the shared SQLite upload path cannot create a private tender
        # A slow client sending JSON must not tie up a pooled connection.
        if handle == Handler.part and self.command == "PUT":
            n = self.length() or 0
            if not 0 < n <= uploads.CHUNK:
                raise reading.Refused(413, "invalid part length")
            self._chunk = self.rfile.read(n)
        if handle in (Handler.add, Handler.assignment, Handler.membership, Handler.begin, Handler.seal,
                      Handler.decision, Handler.bid):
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
            with database.request(token) as access:
                access.require_admin(params["firm"])
            params["uid"] = self.invitee()
        with database.request(token) as self.store:
            if slug := params.get("slug"):
                self.submission = self.store.require(slug, self.command)
                if self.submission and not tab and handle in (
                        Handler.status, Handler.preview_page, Handler.review, Handler.source, Handler.bundle,
                        Handler.asset):
                    raise NoAccess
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
        """The session cookie, Secure behind the proxy and unless the request is addressed to this machine."""
        local = not self.server.public and re.fullmatch(LOCAL, self.headers.get("Host", ""))
        secure = "" if local else "; Secure"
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

    def answer(self, status: int, do):
        """Reply status with what do returns, or the status and words it was refused with."""
        try:
            self.reply(status, do())
        except reading.Refused as e:
            if e.logged:
                self.log_message("%s", e.logged)
            self.reply(e.status, {"error": str(e)})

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
        if self.server.database:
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
        if isinstance(self.store, Tenders):
            self.who["firms"] = self.store.member_of()
        self.reply(200, self.who)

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
        if not isinstance(self.store, Tenders):
            raise NoAccess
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
        if not isinstance(self.store, Tenders):
            raise NoAccess
        if self.command == "POST":
            uid, role = self.fields("uid", "role")
        else:
            uid, = self.fields("uid")
            role = None
        self.store.assign(slug, self.server.sessions.google.project, uid, role)
        self.send(204, b"")

    def bid(self, slug: str):
        self.reply(200, self.private().set_bid(slug, self.body()))

    def projects(self):
        store = self.store
        if isinstance(store, Tenders):
            return self.reply(200, store.listed(self.server.projects))
        done = [{**p, "name": p["name"] or reading.name(self.server.projects, p["id"])} for p in store.projects()]
        listed = reading.unfinished(store.runs, self.server.projects, {p["id"] for p in done}) + done
        self.reply(200, [{**p, "removable": reading.uploaded(self.server.projects, p["id"])} for p in listed])

    def changes(self):
        cs = self.store.changes(self.query.get("slug", [None])[0])
        self.send(200, "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cs).encode(),
                  "application/x-ndjson; charset=utf-8")

    def bundle(self, slug: str):
        if isinstance(self.store, Tenders) and self.submission:
            run, bundle, _, _ = review.delivered(self.store.db, slug)
            return self.send(200, json.dumps(bundle, ensure_ascii=False).encode(), headers=[("X-Run-Id", run)])
        if run := self.pinned(slug):
            if isinstance(self.store, Tenders) and self.store.imported:
                bundle = self.store.asset(slug, run, "bundle.json")
            else:
                bundle = (self.store.runs / slug / run / "bundle.json").read_bytes()
            self.send(200, bundle, headers=[("X-Run-Id", run)])

    def private(self) -> Tenders:
        if not isinstance(self.store, Tenders):
            raise reading.Refused(404, "no managed tender")
        return self.store

    def begin(self, firm: str):
        self.reply(201, uploads.create(self.private().db, firm, self.body()))

    def progress(self, slug: str):
        objects = Objects(self.server.sessions.google) if self.command == "POST" else None
        self.reply(200, uploads.status(self.private().db, slug, objects))

    def part(self, slug: str):
        db = self.private().db
        data = self._chunk if self.command == "PUT" else None
        raw = uploads.transfer(db, Objects(self.server.sessions.google), slug,
                               self.headers.get("X-Estim-Version", ""), self.headers.get("X-Estim-Part", ""), data)
        if data is None:
            assert isinstance(raw, bytes)
            self.send(200, raw, "application/octet-stream", headers=[("Content-Disposition", "attachment")])
        else:
            self.send(204, b"")

    def seal(self, slug: str):
        receipt = uploads.submit(self.private().db, slug, self.body())
        self.reply(202 if receipt["state"] == "pending_verification" else 200, receipt)

    def upload(self, slug: str):
        store = self.store
        self.answer(202, lambda: {"slug": slug, "run_id": reading.upload(
            self.server.projects, store.runs, slug, self.headers.get("Content-Type", ""), self.length(), self.rfile,
            self.query.get("name", [""])[0], self.who["email"])})

    def status(self, slug: str, run_id: str):
        if isinstance(self.store, Tenders) and self.submission:
            return self.reply(200, uploads.job(self.store.db, slug, run_id))
        if isinstance(self.store, Tenders) and self.store.imported:
            if run_id != self.store.pinned(slug):
                raise reading.Refused(404, "no such run")
            status = json.loads(self.store.asset(slug, run_id, "status.json"))
            status["now"] = datetime.now(UTC).isoformat(timespec="milliseconds")
            return self.reply(200, status)
        if run := self.run(slug, run_id):
            stamp = reading.attempt(run)
            status = reading.status(run)
            if (isinstance(self.store, Store) and status["running"] and "preview" in self.query
                    and (snapshot := reading.preview(self.store, run, status["events"]))
                    and snapshot["attempt"] == stamp):
                version = snapshot["version"]
                status["preview"] = version if self.query["preview"] == [version] else snapshot
            self.reply(200, status, [("X-Reading-Attempt", stamp)])

    def preview_page(self, slug: str, run_id: str):
        """Only pages cited by this reading, never an arbitrary path into an unfinished run."""
        if isinstance(self.store, Tenders):
            raise NoAccess
        if not (run := self.run(slug, run_id)):
            return
        snapshot = reading.preview(self.store, run, reading.events(run))
        if snapshot and self.query.get("attempt") == [snapshot["attempt"]]:
            for row in snapshot["rows"] + snapshot.get("tallies", []):
                for ref in row["refs"]:
                    doc, page = ref["d"], ref["p"]
                    if self.query.get("d") == [doc] and self.query.get("p") == [str(page)]:
                        return self.file(run.resolve() / "b/pages", [f"{doc}-{page}.webp"], None, kept=False)
        self.reply(404, {"error": "no such page"})

    def review(self, slug: str, run_id: str):
        self.reply(200, review.current(self.private().db, slug, run_id))

    def source(self, slug: str, run_id: str):
        self.send(200, review.page(self.private().db, slug, run_id, self.query), "image/webp")

    def decision(self, slug: str, run_id: str, action: str):
        result = review.decide(self.private().db, slug, run_id, action, self.body(), self.who["email"])
        if isinstance(result, bytes):
            kind, name = FILES[action]
            return self.send(200, result, kind, headers=[("Content-Disposition", f'attachment; filename="{name}"')])
        self.reply(200, result)

    def cancel(self, slug: str, run_id: str):
        if isinstance(self.store, Tenders):
            if not self.submission:
                raise reading.Refused(409, "no active reading")
            uploads.cancel(self.store.db, slug, run_id)
            return self.reply(202, uploads.job(self.store.db, slug, run_id))
        if run := self.run(slug, run_id):
            self.answer(202, lambda: reading.cancel(run, self.headers.get("X-Reading-Attempt")) or {"run_id": run_id})

    def retry(self, slug: str, run_id: str):
        if isinstance(self.store, Tenders):
            if not self.submission:
                raise NoAccess
            uploads.resume(self.store.db, slug, run_id)
            return self.reply(202, uploads.job(self.store.db, slug, run_id))
        if run := self.run(slug, run_id):
            self.answer(202, lambda: reading.retry(self.server.projects, self.store.runs, run,
                                                   self.headers.get("X-Reading-Attempt"))
                        or {"run_id": run_id})

    def labels(self, slug: str):
        if run := self.pinned(slug):
            if isinstance(self.store, Tenders) and self.store.imported:
                return self.send(200, self.store.asset(slug, run, "b/labels.json"))
            self.reply(200, label_index(self.store.runs / slug / run))

    def state(self, slug: str):
        if run := self.pinned(slug):
            cs = self.store.changes(slug, run)
            self.reply(200, {"run_id": run, "state": fold(cs), "by": authors(cs)})

    def add(self, slug: str):
        if isinstance(self.store, Tenders) and self.submission:
            raise NoAccess
        if not (isinstance(self.store, Tenders) and self.store.imported) and not reading.taken(
                self.server.projects, self.store.runs, slug):
            return self.reply(410, {"error": f"no project {slug}"})
        if not (run := self.pinned(slug)):
            return
        try:
            body = self.body()
            if isinstance(body, dict) and body.get("by") != self.who.get("id", self.who["email"]):
                return self.reply(401, {"error": "this change was made by someone else than who is logged in here; "
                                                 "log in as them to save it"})
            change, created = self.store.add(slug, run, body, self.who["email"])
        except reading.Refused as e:
            return self.reply(e.status, {"error": str(e)})
        except Stale as e:
            return self.reply(409, {"error": f"this change was made on another run; {e}", "run_id": e.pinned})
        except ValueError as e:
            return self.reply(400, {"error": str(e)})
        self.reply(201 if created else 200, change)

    def remove(self, slug: str):
        # The local file removal journal cannot commit with a PostgreSQL transaction.
        if not isinstance(self.store, Store):
            raise NoAccess
        try:
            if not reading.remove(self.server.projects, self.store, slug, self.who["email"]):
                return self.reply(404, {"error": f"no project {slug}"})
        except reading.Refused as e:
            return self.reply(e.status, {"error": str(e)})
        self.send(204, b"")

    def asset(self, slug: str, path: list[str]):
        if isinstance(self.store, Tenders) and self.submission:
            return self.delivered(slug, path)
        if run := self.pinned(slug):
            if isinstance(self.store, Tenders) and self.store.imported:
                if any(p in ("", ".", "..") or "/" in p or "\\" in p or "\x00" in p for p in path):
                    raise NoAccess
                data = self.store.asset(slug, run, "b/" + "/".join(path))
                return self.send(200, data, mimetypes.guess_type(path[-1])[0] or "application/octet-stream")
            self.file((self.store.runs / slug / run / "b").resolve(), path, None, kept=False)

    def delivered(self, slug: str, path: list[str]):
        """A finished private reading's manifest, file check and cited pages, at the paths of a finished run's."""
        db = self.private().db
        if path == ["manifest.json"] or path == ["files.json"]:
            _, bundle, sources, files = review.delivered(db, slug)
            return self.reply(200, review.manifest(slug, bundle, sources) if path[0] == "manifest.json" else files)
        if len(path) == 2 and path[0] == "pages":
            return self.send(200, review.cited(db, slug, path[1]), "image/webp")
        raise reading.Refused(404, "no such file")

    def app(self, path: list[str]):
        """A file of the built app, or its index.html for any other path, which the app's router reads."""
        self.file(self.server.app.resolve(), path, "index.html", kept=True)

    def file(self, base: Path, parts: list[str], otherwise: str | None, kept: bool):
        path = base.joinpath(*parts).resolve()
        if not path.is_relative_to(base):
            return self.reply(403, {"error": "path leaves its folder"})
        if not path.is_file() and otherwise:
            path = base / otherwise
        if not path.is_file():
            return self.reply(404, {"error": "no such file"})
        self.send(200, path.read_bytes(), mimetypes.guess_type(path.name)[0] or "application/octet-stream", kept=kept)

    def pinned(self, slug: str) -> str | None:
        if not (run := self.store.pinned(slug)):
            self.reply(404, {"error": f"no finished run for {slug!r}"})
        return run

    def run(self, slug: str, run_id: str) -> Path | None:
        if not (run := reading.folder(self.store.runs, slug, run_id)):
            self.reply(404, {"error": f"no run {slug}/{run_id}"})
            return None
        if isinstance(self.store, Tenders) and reading.linked_run(run):
            raise NoAccess
        return run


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
    ("GET", "/api/changes", Handler.changes),
    ("GET", "/api/projects/<slug>", Handler.bundle),
    ("POST", "/api/projects/<slug>", Handler.upload),
    ("DELETE", "/api/projects/<slug>", Handler.remove),
    ("GET", "/api/projects/<slug>/runs/<run_id>", Handler.status),
    ("GET", "/api/projects/<slug>/runs/<run_id>/preview/page", Handler.preview_page),
    ("GET", "/api/projects/<slug>/runs/<run_id>/review", Handler.review),
    ("GET", "/api/projects/<slug>/runs/<run_id>/review/page", Handler.source),
    ("POST", "/api/projects/<slug>/runs/<run_id>/review/<action>", Handler.decision),
    ("POST", "/api/projects/<slug>/runs/<run_id>/cancel", Handler.cancel),
    ("POST", "/api/projects/<slug>/runs/<run_id>/retry", Handler.retry),
    ("POST", "/api/projects/<slug>/status", Handler.bid),
    ("POST", "/api/projects/<slug>/members", Handler.assignment),
    ("DELETE", "/api/projects/<slug>/members", Handler.assignment),
    ("GET", "/api/projects/<slug>/labels", Handler.labels),
    ("GET", "/api/projects/<slug>/state", Handler.state),
    ("POST", "/api/projects/<slug>/changes", Handler.add),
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


def setting(name: str) -> str | None:
    """A setting from the environment, else from $ESTIM_DATA/.env."""
    if os.environ.get(name):
        return os.environ[name]
    env = Path(os.environ.get("ESTIM_DATA") or "~/estim-os-data").expanduser() / ".env"
    for line in env.read_text().splitlines() if env.is_file() else []:
        if line.strip().startswith(f"{name}="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return None


def server(store: Store | Database, projects: Path, host="127.0.0.1", port=0, app: Path = ROOT / "app" / "dist",
           public: str | None = None, google: Google | None = None) -> Server:
    """A server on the store, which it holds from a restore until server_close; behind the proxy, it answers as the
    public origin (see public_origin); its accounts are in google, by default the one the settings name. It first
    finishes each removal of a project that was cut off. Raises backup.Refused during a restore, and LookupError for a
    setting that is missing."""
    with ExitStack() as held:
        if isinstance(store, Database):
            held.callback(store.pool.close)
            sessions = Sessions(store, google or Google.from_settings(setting))
        else:
            google = google or Google.from_settings(setting)
            if urlsplit(google.url).hostname != "127.0.0.1":
                raise ValueError("the SQLite fixture requires the local identity simulator")
            held.enter_context(backup.using(store.db.parent))
            for slug in reading.finish_removals(projects, store):
                print(f"note: {slug} is being read, so its removal is finished at the next start", file=sys.stderr)
            sessions = Sessions(LocalLogins(store.db), google)
        srv = Server((host, port), held)
        srv.held = held.pop_all()
    if isinstance(store, Database):
        srv.database = store
    else:
        srv.store = store
    srv.sessions, srv.projects, srv.app = sessions, projects, app
    srv.loopback = host in ("127.0.0.1", "localhost")
    srv.public, srv.cookie = public, HOST_COOKIE if public else COOKIE
    return srv


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", nargs="*", help="pin <slug> <run_id> | project remove <slug> | backup <folder> | "
                    "restore <backup file> | routes")
    data = Path(os.environ.get("ESTIM_DATA") or "~/estim-os-data").expanduser()
    ap.add_argument("--runs", type=Path, default=data / "runs")
    ap.add_argument("--projects", type=Path, default=data / "projects", help="an upload's tender goes to "
                    "<projects>/<slug>/tender/")
    ap.add_argument("--state", type=Path, default=data / "state", help="holds estim.db: the changes and the sessions")
    ap.add_argument("--app", type=Path, default=ROOT / "app" / "dist", help="the built app, served at every path "
                    "outside /api/ and /b/")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8787)
    ap.add_argument("--public", type=public_origin, help="the https origin the app is opened at, through "
                    "Google's load balancer (see Behind a proxy in api/README.md)")
    a = ap.parse_intermixed_args(argv)
    url = os.environ.get("DATABASE_URL")
    if url is not None and a.cmd and a.cmd != ["routes"]:
        ap.error("SQLite maintenance commands do not apply to DATABASE_URL")
    match a.cmd:
        case ["routes"]:
            for method, pattern, _ in ROUTES:
                print(method, pattern, "open" if (method, pattern) in OPEN else "session")
            return
        case ["pin", slug, run_id]:
            if not a.runs.is_dir():
                ap.error(f"no runs folder {a.runs}")
            try:
                old = Store(a.runs, a.state).pin(slug, run_id)
            except Invalid as e:
                raise SystemExit(f"refused: {e}") from None
            print(f"{slug}: {old} -> {run_id}")
            return
        case ["project", "remove", slug]:
            if not a.runs.is_dir():
                ap.error(f"no runs folder {a.runs}")
            try:
                if not reading.remove(a.projects, Store(a.runs, a.state), slug, "owner"):
                    raise SystemExit(f"refused: no project {slug}")
            except reading.Refused as e:
                raise SystemExit(f"refused: {e}") from None
            print(f"{slug}: removed from {a.projects}, {a.runs} and {a.state / 'estim.db'}")
            return
        case ["backup", folder]:
            try:
                to, n = backup.backup(a.state / "estim.db", Path(folder).expanduser())
            except backup.Refused as e:
                raise SystemExit(f"refused: {e}") from None
            print(f"{to}: whole, {', '.join(f'{v} {k}' for k, v in n.items())}")
            return
        case ["restore", source]:
            try:
                kept, n = backup.restore(a.state / "estim.db", Path(source).expanduser())
            except backup.Refused as e:
                raise SystemExit(f"refused: {e}") from None
            print(f"{a.state / 'estim.db'} is {source}: {', '.join(f'{v} {k}' for k, v in n.items())}; no one is "
                  f"logged in" + (f"; the database it replaced is {kept}" if kept else ""))
            return
        case [_, *_]:
            ap.error("the commands are: pin <slug> <run_id>, project remove <slug>, backup <folder>, "
                     "restore <backup file>, routes")
    if not url and not a.runs.is_dir():
        ap.error(f"no runs folder {a.runs}")
    cloud = os.environ.get("K_SERVICE")
    if a.public and a.host != "127.0.0.1" and not (cloud and url and a.host == "0.0.0.0"):
        ap.error("--public listens on 127.0.0.1 only outside Cloud Run; leave out --host")
    if not a.public and (cloud or (url and a.host not in ("127.0.0.1", "localhost"))):
        ap.error("a remote PostgreSQL-backed listener needs --public")
    if not url and (cloud or url is not None or urlsplit(setting("IDENTITY_URL") or "").hostname != "127.0.0.1"):
        ap.error("DATABASE_URL is required outside the local identity simulator")
    try:
        store = Database(url, a.runs) if url else Store(a.runs, a.state)
        srv = server(store, a.projects, a.host, a.port, a.app, a.public)
    except backup.Refused as e:
        raise SystemExit(f"refused: {e}") from None
    except (ValueError, psycopg.Error, PoolTimeout) as e:
        raise SystemExit(f"refused: check DATABASE_URL, schema and runtime role ({type(e).__name__})") from None
    except LookupError as e:
        raise SystemExit(f"refused: no {e} in the environment or $ESTIM_DATA/.env, so no one could log in; see "
                         "Accounts in api/README.md") from None
    except OSError as e:
        if e.errno != errno.EADDRINUSE:
            raise
        raise SystemExit(f"refused: port {a.port} on {a.host} is taken") from None
    if not srv.loopback:
        print(f"note: the session cookie is Secure on {a.host}, so log-in works only behind https", file=sys.stderr)
    location = "PostgreSQL" if isinstance(store, Database) else store.db
    print(f"serving {a.runs} and the app in {a.app} on http://{a.host}:{srv.server_address[1]}"
          f"{f' for {a.public}' if a.public else ''}, changes and sessions in {location}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
