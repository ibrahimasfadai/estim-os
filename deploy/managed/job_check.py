"""Submit synthetic jobs to the installed apps and consumer on isolated loopback."""
import hashlib
import io
import json
import threading
import time
import zipfile
from urllib.parse import parse_qs, unquote, urlsplit
from uuid import uuid4

from ai_gateway import fake


class Cloud(fake.Cloud):
    def __init__(self):
        super().__init__()
        self.reads = []
        self.balances = 0
        self.writes = []

    def refusal(self, method, url, headers):
        # Record even rejected provider requests, holds and staging attempts.
        if method != "GET" and not (method == "POST" and urlsplit(url).path.endswith("/documents:runQuery")):
            self.writes.append(urlsplit(url).path)
        return super().refusal(method, url, headers)

    def handle(self, method, url, body, *, attachments=()):
        location = urlsplit(url)
        path = unquote(location.path)
        if path.endswith("/identity"):
            return 200, b"loopback-id"
        if path.startswith("/storage/v1/b/"):
            if method != "GET" or parse_qs(location.query) != {"alt": ["media"], "ifGenerationMatch": ["100"]}:
                return 412, b""
            self.reads.append(path)
            return 200, self.objects[path]
        if path.endswith("/databases/ai-gateway-dev/documents/experiments/managed-reading-v1"):
            self.balances += 1
        return super().handle(method, url, body)


def exercise(db, cloud, firm, suffix, client, tab, name, data, expected):
    file = {"path": name, "size": len(data), "digests": [hashlib.sha256(data).hexdigest()]}
    intent = {"name": "Demo", "request": str(uuid4()), "files": [file]}
    code, _, body = client("POST", f"/api/firms/{firm}/uploads", intent, tab)
    assert code == 201, code
    upload = json.loads(body)
    tender, version = upload["tender"], upload["files"][0]["version"]
    # Supply just the object and its generation. Only the installed worker can verify or seal it.
    key = f"/storage/v1/b/standin-project-firm-{suffix}/o/originals/{tender}/{version}/0"
    cloud.objects[key] = data
    db.execute("UPDATE estim.file_versions SET generations = ARRAY[100::bigint] WHERE id = %s", (version,))
    project = f"/api/projects/{tender}"
    code, _, body = client("POST", project + "/upload/seal", {"versions": [version]}, tab)
    assert code == 202, code
    run = json.loads(body)["run_id"]
    deadline = time.monotonic() + 60
    while True:
        code, _, body = client("GET", f"{project}/runs/{run}?preview=latest", headers=tab)
        assert code == 200, code
        job = json.loads(body)
        if job["state"] in ("stopped", "completed"):
            break
        assert time.monotonic() < deadline, (name, job["state"])
        time.sleep(0.2)
    assert job["state"] == "stopped" and not job["running"] and job["reason"] == "reader_failed", job
    assert job["failure"] and job["failure"]["reason"] == expected, job
    assert job["verified_files"] == 1 and job["verified_bytes"] == len(data) and job["steps"] == 0
    assert cloud.reads.count(key) == 2  # verification and reading, both via the parts broker
    assert db.execute("SELECT phase FROM estim.job_attempts WHERE job = %s AND worker = 'reader' ORDER BY phase",
                      (run,)).fetchall() == [("pending_verification",), ("reading",)]
    print(f"{name} stopped with {expected} after one verification and one reading.")


def check_jobs(db, firm, person, client, tab):
    suffix = uuid4().hex[:20]
    db.execute("INSERT INTO estim.firm_buckets VALUES (%s, %s)", (firm, suffix))
    db.execute("INSERT INTO estim.tender_creators VALUES (%s, %s)", (firm, person))
    db.execute("INSERT INTO estim.reading_grants VALUES (%s, %s)", (firm, person))
    db.execute("INSERT INTO estim.worker_firms VALUES ('reader', %s)", (firm,))
    cloud = Cloud()
    with fake.server(cloud, 9196) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            large = bytes(3 << 20)
            archive = io.BytesIO()
            with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("large.csv", large)
            exercise(db, cloud, firm, suffix, client, tab, "large.csv", large, "worker-capacity")
            exercise(db, cloud, firm, suffix, client, tab, "archive.zip", archive.getvalue(), "worker-capacity")
            assert cloud.balances == 0
            exercise(db, cloud, firm, suffix, client, tab, "small.csv", b"Item,Count\nSocket,3\n", "gateway")
        finally:
            server.shutdown()
    assert cloud.balances > 0 and not cloud.writes and not cloud.asked and not cloud.docs
    assert not db.execute("SELECT FROM estim.provider_steps").fetchall()
    assert not db.execute("SELECT FROM estim.reading_results").fetchall()
    assert not db.execute("SELECT FROM estim.jobs WHERE state <> 'stopped' OR lease_until IS NOT NULL").fetchall()
    print("Closed managed balance observed. No provider requests, ledger entries, results or outstanding leases.")
