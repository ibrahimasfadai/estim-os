"""Serve each project's pinned run and the app to the people the owner added in Google's console and keep the
estimator's changes (see api/README.md). Every route in ROUTES answers 401 without a session but the ones in OPEN.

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
import ipaddress
import json
import mimetypes
import os
import re
import sys
from collections.abc import Callable
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from api import backup, reading  # noqa: E402
from api.identity import SESSION_TTL, Blocked, Google, Said, Sessions, Throttled, Unreachable  # noqa: E402
from api.store import Invalid, Stale, Store, authors, fold  # noqa: E402

LOCAL = r"(localhost|127\.0\.0\.1)(:\d+)?"
MAX_BODY = 1 << 20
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
    # thread. The minute runs from the last piece, so an upload of any size on a slow line passes while its pieces come;
    # it is the minute Caddy gives a stalled request in front of the server. A reply is one write, which the minute
    # bounds whole (see Accounts in api/README.md).
    timeout = 60
    server: Server
    who: dict
    query: dict[str, list[str]]

    def version_string(self) -> str:
        return "estim"

    def send(self, status: int, body: bytes, ctype="application/json; charset=utf-8", headers=(), kept=False):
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
        who = self.server.sessions.session(cookie(self.headers.get("Cookie", ""), self.server.cookie))
        if who is None and not (found and (self.command, found[0]) in OPEN):
            return self.reply(401, {"error": "log in first"})
        if self.command not in ("GET", "HEAD") and not self.from_app(host):
            return self.reply(403, {"error": "a change is taken only from the app's own page"})
        if found is None:
            return self.reply(404, {"error": f"no route {self.command} {url.path}"})
        self.who, self.query = who or {}, parse_qs(url.query)
        found[1](self, **found[2])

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
        """Whom the request is from, for the guess limit: the connection's address, or behind the proxy the one the
        proxy wrote last in X-Forwarded-For, which only a connection from this machine may name."""
        peer = self.client_address[0]
        if not (self.server.public and ipaddress.ip_address(peer).is_loopback):
            return peer
        return ",".join(self.headers.get_all("X-Forwarded-For", [])).rsplit(",", 1)[-1].strip() or peer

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
            email, password = self.fields("email", "password")
            made = self.server.sessions.login(email, password, self.address())
        except reading.Refused as e:
            return self.reply(e.status, {"error": str(e)})
        except Throttled:
            return self.reply(429, {"error": "too many wrong passwords; wait a quarter of an hour"})
        except Blocked:
            return self.reply(403, {"error": "this account is blocked"})
        except (Said, Unreachable) as e:
            return self.google(e)
        except ValueError as e:
            return self.reply(400, {"error": str(e)})
        if made is None:
            return self.reply(401, {"error": "wrong email or password"})
        self.start(made)

    def reset(self):
        try:
            email, = self.fields("email")
            if said := self.server.sessions.reset(email, self.address()):
                self.log_message("Google: %s", said)
        except reading.Refused as e:
            return self.reply(e.status, {"error": str(e)})
        except Throttled:
            return self.reply(429, {"error": "too many requests for the email; wait a quarter of an hour"})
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
        self.reply(200, self.who)

    def projects(self):
        store = self.server.store
        done = [{**p, "name": p["name"] or reading.name(self.server.projects, p["id"])} for p in store.projects()]
        listed = reading.unfinished(store.runs, self.server.projects, {p["id"] for p in done}) + done
        self.reply(200, [{**p, "removable": reading.uploaded(self.server.projects, p["id"])} for p in listed])

    def changes(self):
        cs = self.server.store.changes(self.query.get("slug", [None])[0])
        self.send(200, "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cs).encode(),
                  "application/x-ndjson; charset=utf-8")

    def bundle(self, slug: str):
        if run := self.pinned(slug):
            bundle = (self.server.store.runs / slug / run / "bundle.json").read_bytes()
            self.send(200, bundle, headers=[("X-Run-Id", run)])

    def upload(self, slug: str):
        store = self.server.store
        self.answer(202, lambda: {"slug": slug, "run_id": reading.upload(
            self.server.projects, store.runs, slug, self.headers.get("Content-Type", ""), self.length(), self.rfile,
            self.query.get("name", [""])[0], self.who["email"])})

    def status(self, slug: str, run_id: str):
        if run := self.run(slug, run_id):
            stamp = reading.attempt(run)
            status = reading.status(run)
            if (status["running"] and "preview" in self.query
                    and (snapshot := reading.preview(self.server.store, run, status["events"]))
                    and snapshot["attempt"] == stamp):
                version = snapshot["version"]
                status["preview"] = version if self.query["preview"] == [version] else snapshot
            self.reply(200, status, [("X-Reading-Attempt", stamp)])

    def preview_page(self, slug: str, run_id: str):
        """Only pages cited by this reading, never an arbitrary path into an unfinished run."""
        if not (run := self.run(slug, run_id)):
            return
        snapshot = reading.preview(self.server.store, run, reading.events(run))
        if snapshot and self.query.get("attempt") == [snapshot["attempt"]]:
            for row in snapshot["rows"] + snapshot.get("tallies", []):
                for ref in row["refs"]:
                    doc, page = ref["d"], ref["p"]
                    if self.query.get("d") == [doc] and self.query.get("p") == [str(page)]:
                        return self.file(run.resolve() / "b/pages", [f"{doc}-{page}.webp"], None, kept=False)
        self.reply(404, {"error": "no such page"})

    def cancel(self, slug: str, run_id: str):
        if run := self.run(slug, run_id):
            self.answer(202, lambda: reading.cancel(run, self.headers.get("X-Reading-Attempt")) or {"run_id": run_id})

    def retry(self, slug: str, run_id: str):
        if run := self.run(slug, run_id):
            self.answer(202, lambda: reading.retry(self.server.projects, self.server.store.runs, run,
                                                   self.headers.get("X-Reading-Attempt"))
                        or {"run_id": run_id})

    def labels(self, slug: str):
        if run := self.pinned(slug):
            self.reply(200, label_index(self.server.store.runs / slug / run))

    def state(self, slug: str):
        if run := self.pinned(slug):
            cs = self.server.store.changes(slug, run)
            self.reply(200, {"run_id": run, "state": fold(cs), "by": authors(cs)})

    def add(self, slug: str):
        if not reading.taken(self.server.projects, self.server.store.runs, slug):
            return self.reply(410, {"error": f"no project {slug}"})
        if not (run := self.pinned(slug)):
            return
        try:
            body = self.body()
            if isinstance(body, dict) and body.get("by") != self.who["email"]:
                return self.reply(401, {"error": "this change was made by someone else than who is logged in here; "
                                                 "log in as them to save it"})
            change, created = self.server.store.add(slug, run, body, self.who["email"])
        except reading.Refused as e:
            return self.reply(e.status, {"error": str(e)})
        except Stale as e:
            return self.reply(409, {"error": f"this change was made on another run; {e}", "run_id": e.pinned})
        except ValueError as e:
            return self.reply(400, {"error": str(e)})
        self.reply(201 if created else 200, change)

    def remove(self, slug: str):
        try:
            if not reading.remove(self.server.projects, self.server.store, slug, self.who["email"]):
                return self.reply(404, {"error": f"no project {slug}"})
        except reading.Refused as e:
            return self.reply(e.status, {"error": str(e)})
        self.send(204, b"")

    def asset(self, slug: str, path: list[str]):
        if run := self.pinned(slug):
            self.file((self.server.store.runs / slug / run / "b").resolve(), path, None, kept=False)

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
        if not (run := self.server.store.pinned(slug)):
            self.reply(404, {"error": f"no finished run for {slug!r}"})
        return run

    def run(self, slug: str, run_id: str) -> Path | None:
        if not (run := reading.folder(self.server.store.runs, slug, run_id)):
            self.reply(404, {"error": f"no run {slug}/{run_id}"})
        return run


# Every route the server has, tried in order. <name> takes one path segment, <*name> the rest of the path.
ROUTES = [
    ("POST", "/api/login", Handler.login),
    ("POST", "/api/reset", Handler.reset),
    ("POST", "/api/logout", Handler.logout),
    ("GET", "/api/me", Handler.me),
    ("GET", "/api/projects", Handler.projects),
    ("GET", "/api/changes", Handler.changes),
    ("GET", "/api/projects/<slug>", Handler.bundle),
    ("POST", "/api/projects/<slug>", Handler.upload),
    ("DELETE", "/api/projects/<slug>", Handler.remove),
    ("GET", "/api/projects/<slug>/runs/<run_id>", Handler.status),
    ("GET", "/api/projects/<slug>/runs/<run_id>/preview/page", Handler.preview_page),
    ("POST", "/api/projects/<slug>/runs/<run_id>/cancel", Handler.cancel),
    ("POST", "/api/projects/<slug>/runs/<run_id>/retry", Handler.retry),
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


def label_index(run: Path) -> dict:
    """The label index the run's result was built with, {doc: {page: {label: [[x, y], ...]}}}: b/labels.json, code's
    index of each page of A3 or larger without its legend's rows. A result built before it was built with the labels
    intake stored for each drawing page, legend and all. A page whose text is drawn as curves has no label."""
    if (run / "b" / "labels.json").is_file():
        return json.loads((run / "b" / "labels.json").read_text())
    out = {}
    for f in json.loads((run / "intake.json").read_text())["files"]:
        for pg in f["pages"]:
            if pg.get("drawing"):
                out.setdefault(f["id"], {})[str(pg["p"])] = pg.get("labels") or {}
    return out


def setting(name: str) -> str | None:
    """A setting from the environment, else from $ESTIM_DATA/.env."""
    if os.environ.get(name):
        return os.environ[name]
    env = Path(os.environ.get("ESTIM_DATA") or "~/estim-os-data").expanduser() / ".env"
    for line in env.read_text().splitlines() if env.is_file() else []:
        if line.strip().startswith(f"{name}="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return None


def server(store: Store, projects: Path, host="127.0.0.1", port=0, app: Path = ROOT / "app" / "dist",
           public: str | None = None, google: Google | None = None) -> Server:
    """A server on the store, which it holds from a restore until server_close; behind the proxy, it answers as the
    public origin (see public_origin); its accounts are in google, by default the one the settings name. It first
    finishes each removal of a project that was cut off. Raises backup.Refused during a restore, and LookupError for a
    setting that is missing."""
    google = google or Google.from_settings(setting)
    held = ExitStack()
    held.enter_context(backup.using(store.db.parent))
    for slug in reading.finish_removals(projects, store):
        print(f"note: {slug} is being read, so its removal is finished at the next start", file=sys.stderr)
    srv = Server((host, port), held)
    srv.store, srv.sessions, srv.projects, srv.app = store, Sessions(store.db, google), projects, app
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
    ap.add_argument("--public", type=public_origin, help="the https origin the app is opened at, through a proxy on "
                    "this machine (see Behind a proxy in api/README.md)")
    a = ap.parse_intermixed_args(argv)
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
    if not a.runs.is_dir():
        ap.error(f"no runs folder {a.runs}")
    if a.public and a.host != "127.0.0.1":
        ap.error("--public listens on 127.0.0.1 only, for the proxy on this machine; leave out --host")
    store = Store(a.runs, a.state)
    try:
        srv = server(store, a.projects, a.host, a.port, a.app, a.public)
    except backup.Refused as e:
        raise SystemExit(f"refused: {e}") from None
    except LookupError as e:
        raise SystemExit(f"refused: no {e} in the environment or $ESTIM_DATA/.env, so no one could log in; see "
                         "Accounts in api/README.md") from None
    except OSError as e:
        if e.errno != errno.EADDRINUSE:
            raise
        raise SystemExit(f"refused: port {a.port} on {a.host} is taken") from None
    if not srv.loopback:
        print(f"note: the session cookie is Secure on {a.host}, so log-in works only behind https", file=sys.stderr)
    print(f"serving {a.runs} and the app in {a.app} on http://{a.host}:{srv.server_address[1]}"
          f"{f' for {a.public}' if a.public else ''}, changes and sessions in {store.db}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
