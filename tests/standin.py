"""The AI gateway as the reader meets it, on this machine, with the stand-in model of ai_gateway/fake.py, which answers
{} to every step. It can hold a step's request until it is let go, tell a step to wait for requests under way, fail
it with HTTP 503, or refuse it as the AI gateway refuses. tests/test_upload.py drives it in Python, and app/e2e-live
over HTTP:

    .venv/bin/python -I tests/standin.py <port>
    POST /standin {"hold": [step], "busy": {step: n}, "fail": {step: n}, "refuse": [step]}   from now on
    POST /standin {"go": true}                                                              lets held requests go

A step is the request's X-Step header."""
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ai_gateway import fake  # noqa: E402
from ai_gateway.serve import STOP, WHY  # noqa: E402

REFUSED = f"{WHY['day']} {STOP}"


class Gateway:
    """`asked` keeps each request's step and whether the run's file check was stored when it came. A step in `hold`
    waits until `go` is set; a step in `busy` is told to wait for requests under way, and one in `fail` gets HTTP 503
    with a retry delay of 0.05 s, as many times as it holds; a step in `refuse` is refused."""

    def __init__(self, runs: Path | None = None, port: int = 0):
        self.runs, self.asked, self.hold, self.refuse, self.go = runs, [], set(), set(), threading.Event()
        self.busy: dict[str, int] = {}
        self.fail: dict[str, int] = {}
        gw = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.path == "/standin":
                    gw.set(body)
                    return self.reply(204, b"", {})
                step = self.headers["X-Step"]
                stored = bool(gw.runs and (gw.runs / self.headers["X-Run"] / "files.json").is_file())
                gw.asked.append((step, stored))
                if step in gw.hold:
                    gw.go.wait(60)
                if gw.busy.get(step):
                    gw.busy[step] -= 1
                    self.reply(429, b"requests under way", {"Retry-After": "0.05"})
                elif gw.fail.get(step):
                    gw.fail[step] -= 1
                    self.reply(503, json.dumps({"error": {"details": [{"retryDelay": "0.05s"}]}}).encode(), {})
                elif step in gw.refuse:
                    self.reply(429, REFUSED.encode(), {"X-AI-Gateway": "refused"})
                else:
                    self.reply(200, json.dumps(fake.answer(body)[1]).encode(), {})

            def reply(self, status: int, out: bytes, headers: dict):
                self.send_response(status)
                for k, v in headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            def log_message(self, *args):
                pass

        self.srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def set(self, what: dict) -> None:
        """Let held requests go, or say what to hold, keep busy, fail and refuse from now on."""
        if what.get("go"):
            self.go.set()
            return
        self.go.set()
        self.go = threading.Event()
        self.hold, self.refuse = set(what.get("hold", [])), set(what.get("refuse", []))
        self.busy, self.fail = dict(what.get("busy", {})), dict(what.get("fail", {}))

    def steps(self, since: int = 0) -> list[str]:
        return [s for s, _ in self.asked[since:]]

    def close(self):
        self.go.set()
        self.srv.shutdown()


if __name__ == "__main__":
    gateway = Gateway(port=int(sys.argv[1]))
    print(f"stand-in AI gateway on http://127.0.0.1:{gateway.srv.server_address[1]}", flush=True)
    threading.Event().wait()
