"""One private wake endpoint for the dedicated development reader. All services are local."""
import json
import threading
from contextlib import contextmanager
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import ClassVar, LiteralString, cast

import psycopg
import pytest
from test_jobs import expire, submit

from api import private, wake

pytest_plugins = ("test_jobs",)
MANAGED = Path(__file__).resolve().parents[1] / "deploy/managed"


@pytest.fixture(scope="module")
def logins(cluster):
    with psycopg.connect(cluster, user="postgres") as db:
        db.execute("CREATE ROLE estim_consumer")
        db.execute("CREATE ROLE estim_gateway")
        db.execute("CREATE ROLE estim_parts")
        db.execute("CREATE ROLE estim_wake")
        db.execute("CREATE ROLE reader LOGIN IN ROLE estim_consumer")
        db.execute("CREATE ROLE observer LOGIN IN ROLE estim_wake")


@pytest.fixture
def url(owner, logins, cluster):
    for script in ("services.sql", "wake.sql"):
        owner.execute(cast(LiteralString, (MANAGED / script).read_text()))
    return cluster + " user=observer"


def test_only_submitted_jobs_for_the_reader_create_demand(url, cluster, submission, owner, deliver):
    company, _, user, upload = submission
    with (private.database(url, "estim_wake") as db,
          private.database(cluster + " user=reader", "estim_consumer") as reader):
        def needed():
            return db.execute("SELECT estim.reader_needed()").fetchone()

        assert needed() == (False,)
        job = submit(user, upload)
        assert needed() == (False,)  # another consumer owns this firm
        owner.execute("INSERT INTO worker_firms VALUES ('reader',%s)", (company,))
        assert needed() == (True,)
        assert reader.execute("SELECT estim.reader_needed()").fetchone() == (True,)
        assert deliver()
        assert needed() == (True,)
        assert reader.execute("SELECT * FROM estim.claim_job(true)").fetchone()
        assert needed() == (True,)
        expire(owner)
        assert needed() == (True,)
        assert user("POST", job + "/cancel")[0] == 202
        assert needed() == (False,)


def test_observer_has_only_a_demand_bit(url, owner):
    with private.database(url, "estim_wake") as db:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            db.execute("SELECT * FROM estim.jobs")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            db.execute("SELECT * FROM estim.claim_job(true)")
    owner.execute("GRANT estim_parts TO observer")
    try:
        for role in ("estim_wake", "estim_parts"):
            with pytest.raises(ValueError, match="isolated"):
                private.database(url, role)
    finally:
        owner.execute("REVOKE estim_parts FROM observer")


@contextmanager
def serve(server):
    with server:
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            thread.join(5)


@pytest.fixture
def cloud(monkeypatch):
    class Cloud(BaseHTTPRequestHandler):
        starts: ClassVar[list[str]] = []
        checks: ClassVar[list[str]] = []
        state = "TERMINATED"
        failure = False
        lost = False
        during = staticmethod(lambda: None)

        def reply(self, body):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(body).encode())

        def do_GET(self):
            if self.path == "/computeMetadata/v1/instance/service-accounts/default/token":
                assert self.headers["Metadata-Flavor"] == "Google" and "Authorization" not in self.headers
                self.reply({"access_token": "local-token"})
            else:
                assert self.path == TARGET + "?fields=status"
                assert self.headers["Authorization"] == "Bearer local-token"
                self.checks.append(self.state)
                self.during()
                self.reply({"status": self.state})

        def do_POST(self):
            assert self.path.startswith(TARGET + "/start?requestId=")
            assert self.headers["Authorization"] == "Bearer local-token"
            self.starts.append(self.path)
            if self.lost:
                return
            self.reply({"error": {"errors": ["not public"]}} if self.failure else {"status": "PENDING"})

    monkeypatch.setattr(wake, "time", lambda: 120)
    with serve(ThreadingHTTPServer(("127.0.0.1", 0), Cloud)) as port:
        def local(host, timeout):
            assert host in ("metadata.google.internal", "compute.googleapis.com")
            return HTTPConnection("127.0.0.1", port, timeout=timeout)

        monkeypatch.setattr(wake, "HTTPConnection", local)
        monkeypatch.setattr(wake, "HTTPSConnection", local)
        yield Cloud


TARGET = "/compute/v1/projects/fake-dev/zones/europe-north1-a/instances/estim-dev-consumer"


@pytest.fixture
def ping(url, submission, owner):
    owner.execute("INSERT INTO worker_firms VALUES ('reader',%s)", (submission[0],))
    with serve(wake.server(("127.0.0.1", 0), url, "fake-dev")) as port:
        def post(path="/wake", body=b""):
            conn = HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("POST", path, body)
            with conn.getresponse() as response:
                assert not response.read()
                return response.status
        yield post


def test_repeated_delivery_and_lost_reply_keep_one_operation(ping, cloud, submission, owner):
    _, _, user, upload = submission
    assert ping() == 204 and not cloud.checks
    submit(user, upload)
    assert ping("/wake?vm=other") == ping(body=b"other") == 400
    assert not cloud.checks
    cloud.state = "STOPPING"
    assert ping() == 204 and not cloud.starts
    cloud.state = "TERMINATED"
    cloud.lost = True
    assert ping() == 503
    cloud.lost = False
    assert ping() == 204
    assert len(cloud.starts) == 2 and cloud.starts[0] == cloud.starts[1]
    cloud.state = "RUNNING"
    assert ping() == 204 and len(cloud.starts) == 2
    assert not owner.execute("SELECT FROM job_attempts").fetchall()
    assert not owner.execute("SELECT FROM provider_steps").fetchall()


def test_recheck_revocation_and_handle_overlapping_requests(ping, cloud, submission, owner):
    _, _, user, upload = submission
    submit(user, upload)

    def revoke():
        assert ping() == 204  # A second tick must not re-enter the VM operation.
        owner.execute("DELETE FROM worker_firms WHERE login='reader'")

    cloud.during = staticmethod(revoke)
    assert ping() == 204
    assert len(cloud.checks) == 1 and not cloud.starts
    owner.execute("REVOKE EXECUTE ON FUNCTION reader_needed() FROM estim_wake")
    assert ping() == 503 and len(cloud.checks) == 1


def test_operation_errors_do_not_report_success(ping, cloud, submission, monkeypatch):
    _, _, user, upload = submission
    submit(user, upload)
    cloud.failure = True
    assert ping() == 503
    monkeypatch.setattr(wake, "time", lambda: 180)
    cloud.failure = False
    assert ping() == 204
    assert len(cloud.starts) == 2 and cloud.starts[0] != cloud.starts[1]


def test_private_development_socket_is_mandatory(monkeypatch):
    address = "/cloudsql/fake-dev:europe-north1:estim-dev"
    url = f"host={address} user=observer dbname=estim"
    for key in ("PGHOSTADDR", "PGHOST", "PGSERVICE"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("K_SERVICE", "estim-wake-dev")
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "fake-dev")
    monkeypatch.setenv("DATABASE_URL", url)
    assert wake.settings() == (url, "fake-dev")
    for key, value in [("ENVIRONMENT", "production"), ("K_SERVICE", "estim-dev"), ("PGSERVICE", "other"),
                       ("PGHOSTADDR", "127.0.0.1"), ("PGHOST", "elsewhere"), ("GOOGLE_CLOUD_PROJECT", "other")]:
        with monkeypatch.context() as change, pytest.raises(SystemExit):
            change.setenv(key, value)
            wake.settings()
    for bad in ("host=localhost", "host=/cloudsql", url + " service=another", url + " hostaddr=127.0.0.1",
                url + " host=" + address + ",localhost", url + " badparam=private-value"):
        monkeypatch.setenv("DATABASE_URL", bad)
        with pytest.raises(SystemExit) as exc:
            wake.settings()
        assert "private-value" not in str(exc.value)
