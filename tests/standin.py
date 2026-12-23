"""The AI gateway as the reader meets it, on this machine, with the stand-in model of ai_gateway/fake.py, which answers
{} to every step, or the answer it is given for a step. It can hold a step's request until it is let go, tell a step
to wait for requests under way, fail it with HTTP 503, refuse it as the AI gateway refuses, or pass on Google's refusal
of the AI gateway's account as the live AI gateway does (HTTP 403, billing). A step is the request's X-Step header.
tests/test_upload.py drives it."""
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
# Google's answer when it refuses the AI gateway's account, as on 13 Dec 2026, its project number invented
PROVIDER = {"error": {"code": 403, "message": "There are issues with your billing account, please resolve / pay your "
                      "outstanding balance for project: projects/111122223333", "status": "PERMISSION_DENIED"}}


class Gateway:
    """`asked` keeps each request's step and whether the run's file check was stored when it came. A step in `hold`
    waits until `go` is set; a step in `busy` is told to wait for requests under way, and one in `fail` gets HTTP 503
    with a retry delay of 0.05 s, as many times as it holds; a step in `refuse` is refused, and one in `provider` gets
    Google's refusal of the AI gateway's account. A step in `answer` gets that JSON as the model's answer."""

    def __init__(self, runs: Path):
        self.runs, self.asked, self.hold, self.refuse, self.go = runs, [], set(), set(), threading.Event()
        self.provider: set[str] = set()
        self.busy: dict[str, int] = {}
        self.fail: dict[str, int] = {}
        self.answers: dict[str, object] = {}
        gw = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                step = self.headers["X-Step"]
                stored = (gw.runs / self.headers["X-Run"] / "files.json").is_file()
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
                elif step in gw.provider:
                    self.reply(403, json.dumps(PROVIDER).encode(), {"Content-Type": "application/json"})
                else:
                    out = fake.answer(body)[1]
                    if step in gw.answers:
                        out["candidates"][0]["content"]["parts"][0]["text"] = json.dumps(gw.answers[step])
                    self.reply(200, json.dumps(out).encode(), {})

            def reply(self, status: int, out: bytes, headers: dict):
                self.send_response(status)
                for k, v in headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            def log_message(self, *args):
                pass

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.srv.serve_forever, args=(0.01,), daemon=True).start()

    def steps(self, since: int = 0) -> list[str]:
        return [s for s, _ in self.asked[since:]]

    def close(self):
        self.go.set()
        self.srv.shutdown()
