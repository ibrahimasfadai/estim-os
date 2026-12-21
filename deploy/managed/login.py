"""Log in on one managed instance and end the same PostgreSQL session on another."""
import io
import json
import os
import secrets
import socket
import statistics
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

import openpyxl
import psycopg

sys.path.insert(0, str(Path.cwd()))
from api import review
from deploy.managed.job_check import check_jobs
from tests.client import Client
from tests.standin_identity import PROJECT, Identity

origin = os.environ["PUBLIC_ORIGIN"]
email = "estimator@example.invalid"
password = secrets.token_urlsafe(16)


def browser(port: int) -> Client:
    # A listener bound only to the simulator's 127.0.0.1 must not pass as Cloud Run.
    for _ in range(150):
        try:
            with socket.create_connection(("127.0.0.2", port), timeout=1):
                return Client(port, origin=origin, headers={"Host": urlsplit(origin).netloc},
                              name="__Host-estim_session")
        except ConnectionRefusedError:
            time.sleep(0.1)
    raise SystemExit(f"Managed app did not listen on 0.0.0.0:{port}. Check DATABASE_URL, schema and runtime role.")


def assign(uid: str):
    firm, person, tender = uuid4(), uuid4(), uuid4()
    with psycopg.connect(host="/cloudsql", dbname="postgres", user="postgres") as db:
        db.execute("INSERT INTO estim.firms (id, name) VALUES (%s, 'Demo')", (firm,))
        db.execute("INSERT INTO estim.people (id, issuer, uid) VALUES (%s, %s, %s)", (person, PROJECT, uid))
        db.execute("INSERT INTO estim.memberships VALUES (%s, %s, 'member')", (firm, person))
        db.execute("INSERT INTO estim.tenders (firm, id, name, run_id) VALUES (%s, %s, 'Demo', 'run1')", (firm, tender))
        db.execute("INSERT INTO estim.assignments VALUES (%s, %s, %s, 'viewer')", (firm, tender, person))
    return firm, str(person), str(tender)


# serve.py with --public and no DATABASE_URL, outside the identity simulator, must fail before serving.
Path(os.environ["ESTIM_DATA"], "runs").mkdir(parents=True, exist_ok=True)
legacy = subprocess.run([sys.executable, "-I", "api/serve.py", "--public", origin],
                        env={"ESTIM_DATA": os.environ["ESTIM_DATA"]}, capture_output=True, timeout=10)
assert legacy.returncode == 2 and b"DATABASE_URL is required" in legacy.stderr
workbook = review.excel(dict(name="Demo", posts=[], hours=0, number=1, products=[], sources=[], history=[]))
assert openpyxl.load_workbook(io.BytesIO(workbook))["Kalkyl"]["B2"].value == "Demo"

identity = Identity(port=9192)
try:
    firm, person, tender = assign(identity.add(email, password))
    first, second = browser(9191), browser(9193)
    status, _, page = first("GET", "/logga-in")
    assert status == 200 and b"/assets/" in page
    assert first("GET", "/api/me")[0] == 401
    assert first("GET", "/", headers={"Host": "other.example"})[0] == 403
    credentials = {"email": email, "password": password}
    assert first("POST", "/api/login", credentials, {"Origin": "https://other.example"})[0] == 403
    assert first.login(email, "wrong") == 401
    assert first.login(email, password) == 403  # assigned, still unverified
    identity.add(email, password, verified=True)
    times = []
    for login in range(3):
        start = time.perf_counter()
        status, headers, body = first("POST", "/api/login", credentials)
        times.append((time.perf_counter() - start) * 1000)
        first.take(status, headers)
        assert status == 200 and first.cookie
        assert {"Secure", "HttpOnly", "Path=/", "SameSite=Lax"} <= set(headers["Set-Cookie"].split("; "))
        session = json.loads(body)["session"]
        second.cookie = first.cookie
        status, _, body = second("GET", "/api/me")
        who = json.loads(body)
        assert status == 200 and who["id"] == person and who["email"] == email and who["session"] == session
        status, _, body = second("GET", f"/api/projects/{tender}/state")
        assert status == 200 and json.loads(body)["run_id"] == "run1"
        assert second("POST", "/api/logout")[0] == 401  # missing the tab's session ID
        tab = {"X-Estim-Session": session}
        if login == 2:
            with psycopg.connect(host="/cloudsql", dbname="postgres", user="postgres", autocommit=True) as db:
                check_jobs(db, firm, person, first, tab)
        assert second("POST", "/api/logout", headers=tab)[0] == 204
        for client in (first, second):
            assert client("GET", "/api/me")[0] == 401  # replay the original cookie
    print(f"PostgreSQL: three cross-instance logins, guarded logouts and replays passed. "
          f"Median POST /api/login {statistics.median(times):.1f} ms.")
finally:
    identity.close()
