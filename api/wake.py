"""Private development endpoint. Cloud Run checks the Scheduler identity at ingress."""
import json
import os
import re
import sys
from contextlib import closing
from http.client import HTTPConnection, HTTPSConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from time import time
from uuid import NAMESPACE_URL, uuid5

from psycopg import ProgrammingError
from psycopg.conninfo import conninfo_to_dict

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from api.private import database


def request(client: HTTPConnection, method: str, path: str, headers: dict) -> dict:
    # Direct connections only. Neither credentials nor errors follow redirects.
    with closing(client):
        client.request(method, path, headers=headers)
        with client.getresponse() as response:
            if not 200 <= response.status < 300:
                raise ValueError
            body = response.read(65537)
            if len(body) > 65536:
                raise ValueError
            data = json.loads(body)
            if not isinstance(data, dict) or "error" in data:
                raise ValueError
            return data


def tick(url: str, target: str) -> None:
    with database(url, "estim_wake") as db:
        # A session lock across polls, but no open transaction during VM I/O.
        if db.execute("SELECT pg_try_advisory_lock(hashtextextended('estim.reader_needed',0))").fetchone() != (True,):
            return
        if db.execute("SELECT estim.reader_needed()").fetchone() != (True,):
            return
        account = "/computeMetadata/v1/instance/service-accounts/default/token"
        token = request(HTTPConnection("metadata.google.internal", timeout=5), "GET", account,
                        {"Metadata-Flavor": "Google"})["access_token"]

        def compute(method, path):
            return request(HTTPSConnection("compute.googleapis.com", timeout=8), method, target + path,
                           {"Authorization": "Bearer " + token})

        state = compute("GET", "?fields=status")["status"]
        if state in ("PROVISIONING", "STAGING", "RUNNING", "STOPPING", "REPAIRING"):
            return  # The next minute's poll covers new arrivals while the host is shutting down.
        if state != "TERMINATED":
            raise ValueError
        if db.execute("SELECT estim.reader_needed()").fetchone() != (True,):
            return  # Rights or work changed since the first read.
        # Redeliveries in this polling interval share one operation, even after a lost response.
        key = uuid5(NAMESPACE_URL, f"{target}/{int(time() // 60)}")
        operation = compute("POST", f"/start?requestId={key}")
        if operation["status"] not in ("PENDING", "RUNNING", "DONE"):
            raise ValueError


def server(address: tuple[str, int], url: str, project: str):
    if not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", project):
        raise ValueError("invalid project")
    target = f"/compute/v1/projects/{project}/zones/europe-north1-a/instances/estim-dev-consumer"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            if (self.path != "/wake" or "Transfer-Encoding" in self.headers
                    or self.headers.get_all("Content-Length", []) not in ([], ["0"])):
                code = 400
            else:
                try:
                    tick(url, target)
                    code = 204
                except Exception:
                    code = 503  # No job state, credentials or provider error body leave this service.
            self.send_response(code)
            self.send_header("Content-Length", "0")
            self.end_headers()

    return ThreadingHTTPServer(address, Handler)


def settings():
    if os.getenv("ENVIRONMENT") != "development" or os.getenv("K_SERVICE") != "estim-wake-dev":
        raise SystemExit("requires the private development wake service")
    project = os.environ["GOOGLE_CLOUD_PROJECT"]
    url = os.environ["DATABASE_URL"]
    try:
        params = conninfo_to_dict(url)
    except ProgrammingError:
        raise SystemExit("invalid database configuration") from None
    if (params.get("host") != f"/cloudsql/{project}:europe-north1:estim-dev" or not params.get("user")
            or "service" in params or "hostaddr" in params
            or os.getenv("PGHOSTADDR") or os.getenv("PGHOST") or os.getenv("PGSERVICE")):
        raise SystemExit("private database socket required")
    return url, project


if __name__ == "__main__":
    with server(("0.0.0.0", int(os.environ["PORT"])), *settings()) as app:
        app.serve_forever()
