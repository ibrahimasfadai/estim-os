"""Private service entry points. Run with python -I. No environment or provider is implicit."""
import argparse
import math
import os
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
from contextlib import suppress
from functools import partial
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import psycopg
from psycopg.conninfo import conninfo_to_dict

from ai_gateway import serve
from api import private, worker
from api.identity import Google
from api.objects import Objects
from api.reading import Refused

METADATA = "http://metadata.google.internal"
LOG = "log.txt"  # In a delivery's scratch: what the supervisor puts in the machine's log. No tender text.
IDLE = 3
IDLE_EXIT = 42  # Reserved for the host wrapper, never a delivery status.


def local_only(event, args):
    if event == "urllib.Request":
        host = urlsplit(args[0]).hostname
    elif event in ("socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr"):
        host = args[0]
    elif event == "socket.connect" and isinstance(args[1], tuple):
        host = args[1][0]
    else:
        return
    if host != "127.0.0.1":
        raise PermissionError("local services cannot access the network")


def direct_http():
    # Allow HTTP(S) only, without ambient proxies or credential-bearing redirects.
    client = urllib.request.OpenerDirector()
    for handler in (urllib.request.HTTPHandler(), urllib.request.HTTPSHandler(),
                    urllib.request.HTTPDefaultErrorHandler(), urllib.request.HTTPErrorProcessor()):
        client.add_handler(handler)
    urllib.request.install_opener(client)


def required(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise SystemExit(f"missing {name}")
    return value


def loopback(name: str) -> str:
    value = required(name)
    port = urlsplit(value).port
    if not port or value != f"http://127.0.0.1:{port}":
        raise SystemExit(f"{name} must be a loopback origin")
    return value


def endpoint(name, local):
    token = required(name + "_TOKEN")
    if local:
        return private.Endpoint(loopback(name + "_URL"), token, loopback("LOCAL_CLOUD"))
    number = required("PROJECT_NUMBER")
    suffix = "-dev" if required("ENVIRONMENT") == "development" else ""
    service = "ai-gateway" if name == "AI_GATEWAY" else "estim-parts"
    if not number.isdecimal() or required("ENVIRONMENT") not in ("production", "development"):
        raise SystemExit("invalid service environment")
    return private.Endpoint(f"https://{service}{suffix}-{number}.europe-north1.run.app", token, METADATA)


def gateway(local: bool):
    if required("ESTIM_PROVIDER") != ("standin" if local else "vertex-eu"):
        raise SystemExit("provider is not enabled for this environment")
    project = required("GOOGLE_CLOUD_PROJECT")
    name = required("K_SERVICE")
    if (name not in ("ai-gateway", "ai-gateway-dev") or name != required("FIRESTORE_DATABASE")
            or required("FILES_BUCKET") != f"{project}-staging" or required("VERTEX_LOCATION") != "eu"):
        raise SystemExit("invalid private gateway configuration")
    env = {k: os.environ[k] for k in (*serve.NEEDS, "K_SERVICE", "FIRESTORE_DATABASE", "VERTEX_LOCATION")
           if k in os.environ}
    env["MANAGED_LIMIT_USD"] = os.getenv("MANAGED_LIMIT_USD", "0")
    if local:
        host = loopback("LOCAL_CLOUD")
        env.update(VERTEX_HOST=host, STORAGE_HOST=host, FIRESTORE_HOST=host,
                   TOKEN_URL=host + "/computeMetadata/token")
    return serve.Gateway(env, staged_media=True)


class Originals(Objects):
    def __init__(self, project, local):
        self.origin = loopback("LOCAL_STORAGE") if local else "https://storage.googleapis.com"
        metadata = loopback("LOCAL_CLOUD") if local else METADATA
        super().__init__(Google(project, "", metadata=urlsplit(metadata).netloc))

    def url(self, part):
        return self.origin + urlsplit(super().url(part)).path


def consume(url, local):
    parts, channel = endpoint("PARTS", local), endpoint("AI_GATEWAY", local)
    if parts.token == channel.token:
        raise SystemExit("private services require distinct tokens")
    cap = float(os.getenv("MANAGED_LIMIT_USD", "0"))
    if not math.isfinite(cap) or not 0 <= cap <= 1_000_000:
        raise SystemExit("invalid managed budget")
    from tools.managed_reader import SCRATCH_LIMITS, run_reader

    with private.database(url, "estim_consumer") as db:
        for name in ("DATABASE_URL", "PARTS_TOKEN", "AI_GATEWAY_TOKEN"):
            os.environ.pop(name, None)
        row = db.execute("SELECT * FROM claim_job(true)").fetchone()
        if not row:
            return IDLE
        # Only the disposable delivery exits. The supervisor cleans its scratch and the gateway owns any late bill.
        attempt = worker.Attempt(db, *row, on_lease_loss=os._exit)
        try:
            root = Path(tempfile.gettempdir())
            worker.deliver(attempt, partial(parts.fetch, attempt), root,
                           partial(run_reader, limit=cap, log=root / LOG), private.Connection(channel, attempt))
        except OSError as error:
            if error.errno not in SCRATCH_LIMITS:
                raise
            # Retrying the same input on identical scratch cannot help. fail_job checks the
            # lease and gives any unresolved provider step precedence over the capacity error.
            with suppress(psycopg.errors.InsufficientPrivilege):
                attempt.fail({"reason": "worker-capacity"})
        return 0


def needed(url):
    # A skipped lock or a lease held by a previous process can also produce an empty claim.
    with private.database(url, "estim_consumer") as db:
        row = db.execute("SELECT session_user, estim.reader_needed()").fetchone()
        if not row or row[0] != "reader":
            raise SystemExit("on-demand reader login required")
        return row[1] is not False


def supervise(url, local, once):
    # One fresh address space per phase. The supervisor owns cleanup even after a timeout or crash.
    if endpoint("PARTS", local).token == endpoint("AI_GATEWAY", local).token:
        raise SystemExit("private services require distinct tokens")
    on_demand = (not once and not local and os.getenv("ESTIM_ON_DEMAND") == "1"
                 and os.getenv("ENVIRONMENT") == "development")
    if on_demand:
        needed(url)  # Check the login and observer before claiming work.
    else:
        with private.database(url, "estim_consumer"):
            pass
    idle_since = None
    keys = ("ESTIM_SERVICES", "DATABASE_URL", "GOOGLE_CLOUD_PROJECT", "PROJECT_NUMBER", "ENVIRONMENT",
            "PARTS_TOKEN", "AI_GATEWAY_TOKEN", "MANAGED_LIMIT_USD", "PARTS_URL", "AI_GATEWAY_URL", "LOCAL_CLOUD",
            "ESTIM_FIRST_WAIT")
    env = {k: os.environ[k] for k in keys if k in os.environ}
    while True:
        with tempfile.TemporaryDirectory(prefix="estim-") as root:
            env.update(TMPDIR=root, HOME=root)
            with subprocess.Popen([sys.executable, "-I", __file__, "delivery"], env=env, cwd=root,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as child:
                try:
                    code = child.wait(timeout=1800)
                except subprocess.TimeoutExpired:
                    code = 1
                finally:
                    if child.poll() is None:
                        child.kill()
            if (log := Path(root, LOG)).is_file():
                print(log.read_text(), end="", file=sys.stderr, flush=True)
        if code not in (0, IDLE):
            if once:
                raise SystemExit("delivery interrupted, lease recovery required")
            print("delivery interrupted, lease recovery pending", file=sys.stderr, flush=True)
            time.sleep(5)
        if once:
            return
        if on_demand:
            if code != IDLE or needed(url):
                idle_since = None
            elif idle_since is None:
                idle_since = time.monotonic()
            elif time.monotonic() - idle_since >= 120:
                print("estim-consumer-idle", flush=True)
                raise SystemExit(IDLE_EXIT)
        if code == IDLE:
            time.sleep(2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=["consumer", "delivery", "parts", "gateway"])
    parser.add_argument("--once", action="store_true", help="claim at most one phase")
    args = parser.parse_args()
    os.umask(0o077)
    mode = required("ESTIM_SERVICES")
    local = mode == "loopback"
    if local:
        sys.addaudithook(local_only)
    elif mode != "cloud-run":
        raise SystemExit("private services disabled")
    direct_http()
    url = required("DATABASE_URL")
    params = conninfo_to_dict(url)
    host = str(params.get("host", ""))
    if (os.getenv("PGHOSTADDR") or os.getenv("PGSERVICE") or not host.startswith("/") or "," in host
            or "service" in params or "hostaddr" in params
            or (not local and not host.startswith(f"/cloudsql/{required('GOOGLE_CLOUD_PROJECT')}:europe-north1:"))):
        raise SystemExit("private database socket required")
    if args.role == "delivery":
        if Path(tempfile.gettempdir()).resolve() != Path.cwd():
            raise SystemExit("use the consumer supervisor")
        signal.alarm(1800)
        raise SystemExit(consume(url, local))
    if args.role == "consumer":
        def terminate(*_):
            raise SystemExit(0)

        signal.signal(signal.SIGTERM, terminate)
        return supervise(url, local, args.once)
    address = ("127.0.0.1" if local else "0.0.0.0", int(os.getenv("PORT", "8080")))
    if args.role == "parts":
        service = Originals(required("GOOGLE_CLOUD_PROJECT"), local)
        secret = required("PARTS_TOKEN")
    else:
        service = gateway(local)
        secret = required("AI_GATEWAY_TOKEN")
    with private.server(address, url, secret, service) as server:
        print(f"ready {server.server_port}", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    try:
        main()
    except (psycopg.Error, ValueError, OSError, Refused):
        raise SystemExit("private service failed closed") from None
