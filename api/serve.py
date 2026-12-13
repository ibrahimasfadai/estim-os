"""Serve each project's pinned run to the app and keep the estimator's changes (see api/README.md).

Run: .venv/bin/python -I api/serve.py [--runs runs] [--projects projects] [--state state] [--port 8787]
     [--host 127.0.0.1]
     .venv/bin/python -I api/serve.py pin <slug> <run_id>
"""
import argparse
import json
import mimetypes
import os
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from api import reading  # noqa: E402
from api.store import Invalid, Stale, Store, fold  # noqa: E402

LOCAL = r"(localhost|127\.0\.0\.1)(:\d+)?"
MAX_BODY = 1 << 20


class Server(ThreadingHTTPServer):
    store: Store
    projects: Path
    loopback: bool


class Handler(BaseHTTPRequestHandler):
    server: Server

    def send(self, status: int, body: bytes, ctype="application/json; charset=utf-8", headers=()):
        self.send_response(status)
        for k, v in [("Content-Type", ctype), ("Content-Length", str(len(body))), *headers]:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def reply(self, status: int, obj):
        self.send(status, json.dumps(obj, ensure_ascii=False).encode())

    def end_headers(self):
        if re.fullmatch("http://" + LOCAL, origin := self.headers.get("Origin", "")):
            for k, v in [("Allow-Origin", origin), ("Allow-Methods", "GET, POST, OPTIONS"),
                         ("Allow-Headers", "Content-Type"), ("Expose-Headers", "X-Run-Id")]:
                self.send_header("Access-Control-" + k, v)
        self.send_header("Vary", "Origin")
        super().end_headers()

    def do_OPTIONS(self):
        self.send(204, b"")

    def do_GET(self):
        origin, method = self.headers.get("Origin"), self.command
        if self.server.loopback and not re.fullmatch(LOCAL, self.headers.get("Host", "")):
            return self.reply(403, {"error": "this server answers only to localhost and 127.0.0.1"})
        if method == "POST" and origin and not re.fullmatch("http://" + LOCAL, origin):
            return self.reply(403, {"error": f"origin {origin} may not write"})
        store, url = self.server.store, urlsplit(self.path)
        match method, [unquote(p) for p in url.path.split("/")[1:]]:
            case "GET", ["api", "projects"]:
                done = [{**p, "name": p["name"] or reading.name(self.server.projects, p["id"])}
                        for p in store.projects()]
                self.reply(200, reading.unfinished(store.runs, self.server.projects, {p["id"] for p in done}) + done)
            case "GET", ["api", "changes"]:
                slug = parse_qs(url.query).get("slug", [None])[0]
                lines = "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in store.changes(slug))
                self.send(200, lines.encode(), "application/x-ndjson; charset=utf-8")
            case "GET", ["api", "projects", slug]:
                if run := self.pinned(slug):
                    self.send(200, (store.runs / slug / run / "bundle.json").read_bytes(), headers=[("X-Run-Id", run)])
            case "POST", ["api", "projects", slug]:
                n = self.headers.get("Content-Length", "")
                self.answer(202, lambda: {"slug": slug, "run_id": reading.upload(
                    self.server.projects, store.runs, slug, self.headers.get("Content-Type", ""),
                    int(n) if n.isdigit() else None, self.rfile, parse_qs(url.query).get("name", [""])[0])})
            case "GET", ["api", "projects", slug, "runs", run_id]:
                if run := self.run(slug, run_id):
                    self.reply(200, reading.status(run))
            case "POST", ["api", "projects", slug, "runs", run_id, "cancel"]:
                if run := self.run(slug, run_id):
                    self.answer(202, lambda: reading.cancel(run) or {"run_id": run_id})
            case "POST", ["api", "projects", slug, "runs", run_id, "retry"]:
                if run := self.run(slug, run_id):
                    self.answer(202, lambda: reading.retry(self.server.projects, store.runs, run) or {"run_id": run_id})
            case "GET", ["api", "projects", slug, "labels"]:
                if run := self.pinned(slug):
                    self.reply(200, labels(store.runs / slug / run))
            case "GET", ["api", "projects", slug, "state"]:
                if run := self.pinned(slug):
                    self.reply(200, {"run_id": run, "state": fold(store.changes(slug, run))})
            case "POST", ["api", "projects", slug, "changes"]:
                if run := self.pinned(slug):
                    self.add(slug, run)
            case "GET", ["b", slug, *rest] if rest:
                if run := self.pinned(slug):
                    self.asset((store.runs / slug / run / "b").resolve(), rest)
            case _:
                self.reply(404, {"error": f"no route {method} {url.path}"})

    def pinned(self, slug: str) -> str | None:
        if not (run := self.server.store.pinned(slug)):
            self.reply(404, {"error": f"no finished run for {slug!r}"})
        return run

    def run(self, slug: str, run_id: str) -> Path | None:
        if not (run := reading.folder(self.server.store.runs, slug, run_id)):
            self.reply(404, {"error": f"no run {slug}/{run_id}"})
        return run

    def answer(self, status: int, do):
        """Reply status with what do returns, or the status and words it was refused with."""
        try:
            self.reply(status, do())
        except reading.Refused as e:
            self.reply(e.status, {"error": str(e)})

    def add(self, slug: str, run: str):
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            return self.reply(413, {"error": f"body over {MAX_BODY} bytes"})
        try:
            change, created = self.server.store.add(slug, run, json.loads(self.rfile.read(n)))
        except Stale as e:
            return self.reply(409, {"error": f"this change was made on another run; {e}", "run_id": e.pinned})
        except ValueError as e:
            return self.reply(400, {"error": str(e)})
        self.reply(201 if created else 200, change)

    def asset(self, base: Path, parts: list[str]):
        path = base.joinpath(*parts).resolve()
        if not path.is_relative_to(base):
            return self.reply(403, {"error": "path leaves the run's b/ folder"})
        if not path.is_file():
            return self.reply(404, {"error": "no such file"})
        self.send(200, path.read_bytes(), mimetypes.guess_type(path.name)[0] or "application/octet-stream")

    do_POST = do_GET


def labels(run: Path) -> dict:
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


def server(store: Store, projects: Path, host="127.0.0.1", port=0) -> Server:
    srv = Server((host, port), Handler)
    srv.store, srv.projects, srv.loopback = store, projects, host in ("127.0.0.1", "localhost")
    return srv


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", nargs="*", help="pin <slug> <run_id>: show that run for the project from now on")
    data = Path(os.environ.get("ESTIM_DATA") or "~/estim-os-data").expanduser()
    ap.add_argument("--runs", type=Path, default=data / "runs")
    ap.add_argument("--projects", type=Path, default=data / "projects", help="an upload's tender goes to "
                    "<projects>/<slug>/tender/")
    ap.add_argument("--state", type=Path, default=data / "state", help="holds estim.db, the log of changes")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8787)
    a = ap.parse_intermixed_args(argv)
    if not a.runs.is_dir():
        ap.error(f"no runs folder {a.runs}")
    store = Store(a.runs, a.state)
    if a.cmd:
        if len(a.cmd) != 3 or a.cmd[0] != "pin":
            ap.error("the only command is: pin <slug> <run_id>")
        try:
            old = store.pin(*a.cmd[1:])
        except Invalid as e:
            raise SystemExit(f"refused: {e}") from None
        print(f"{a.cmd[1]}: {old} -> {a.cmd[2]}")
        return
    srv = server(store, a.projects, a.host, a.port)
    if not srv.loopback:
        print(f"warning: {a.host} serves firm data to anyone who reaches this port, without login", file=sys.stderr)
    print(f"serving {a.runs} on http://{a.host}:{srv.server_address[1]}, changes in {store.db}", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == "__main__":
    main()
