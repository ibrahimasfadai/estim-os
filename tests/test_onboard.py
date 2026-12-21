"""The onboarding script waits while another operation, such as the daily backup, holds the database, stops at once on
any other refusal, and reports only its own job's rows. Driven over real HTTP against a local server that answers as
Cloud SQL's admin API does."""
import importlib.util
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("onboard", ROOT / "deploy" / "managed" / "onboard.py")
onboard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(onboard)

BUSY = {"error": {"code": 409, "message": "Operation failed because another operation was already in progress.",
                  "errors": [{"domain": "global", "reason": "operationInProgress"}]}}
TAKEN = {"error": {"code": 409, "message": "The user already exists.",
                   "errors": [{"domain": "global", "reason": "alreadyExists"}]}}


def serve(answers: list[tuple[int, dict]]):
    """A server that gives the answers in order and records each request body."""
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            code, body = answers[min(len(seen), len(answers)) - 1]
            data = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, seen


@pytest.fixture
def call(monkeypatch):
    monkeypatch.setattr(onboard.time, "sleep", lambda s: None)
    google = object.__new__(onboard.Google)
    google.project, google.token = "p", "t"
    return google


def test_a_busy_database_is_waited_out(call):
    server, seen = serve([(409, BUSY), (409, BUSY), (200, {"name": "op1", "status": "DONE"})])
    with server:
        answer = call("POST", f"http://127.0.0.1:{server.server_port}/users", {"name": "estim_onboard"})
    assert answer == {"name": "op1", "status": "DONE"}
    assert seen == [{"name": "estim_onboard"}] * 3


def test_another_refusal_stops_at_once(call):
    server, seen = serve([(409, TAKEN), (200, {})])
    with server, pytest.raises(SystemExit, match="HTTP 409 The user already exists"):
        call("POST", f"http://127.0.0.1:{server.server_port}/users", {"name": "estim_onboard"})
    assert len(seen) == 1


def test_a_database_busy_too_long_stops(call):
    server, seen = serve([(409, BUSY)])
    with server, pytest.raises(SystemExit, match="stayed busy"):
        call("POST", f"http://127.0.0.1:{server.server_port}/users", {"name": "estim_onboard"})
    assert len(seen) == 90


def test_a_run_reads_only_its_own_answer():
    """On 21 Dec a second run 25 seconds after the first printed the first run's rows as its own."""
    def entry(execution, added):
        return {"labels": {"run.googleapis.com/execution_name": execution},
                "textPayload": "ONBOARD " + json.dumps({"firm": "f", "added": {"firms": added}})}

    entries = [entry("estim-onboard-s2tmv", 1), entry("estim-onboard-jdt72", 0)]
    assert onboard.own_lines(entries, "estim-onboard-jdt72") == [entries[1]["textPayload"]]
    assert onboard.own_lines(entries, "") == []
