"""Offline cutover and recovery on disposable databases, a synthetic bucket and the real Estim HTTP API."""
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
import zipfile
from typing import LiteralString, cast
from uuid import uuid4

import psycopg
import pytest
from PIL import Image
from psycopg import sql
from standin_identity import PROJECT
from test_jobs import status, submit
from test_membership import ROOT, account, assign, member, replica, sign_in
from test_private_upload import intent, send, start
from test_review import action, workbook
from test_workers import a4_pdf

from api import backup, migration, recovery, serve, store
from api.postgres import Database
from pipeline import intake

pytest_plugins = ("test_review", "test_managed_service")


def put(file, content):
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(content if isinstance(content, bytes) else json.dumps(content).encode())


def uid():
    return str(uuid4())


@pytest.fixture
def pilot(tmp_path, google):
    root = tmp_path / "pilot"
    log = store.Store(root / "runs", root / "state")
    company, person, project = uid(), uid(), uid()
    subject, credentials = account(google, "old")
    for run, quantity in [("first", 3), ("second", 9)]:
        path = root / "runs/demo" / run
        pdf = a4_pdf([["synthetic " + run]])
        sha = hashlib.sha256(pdf).hexdigest()
        folder = "tender" if run == "second" else "versions/" + sha
        put(root / "projects/demo" / folder / "plan.pdf", pdf)
        put(path / "intake.json", {"files": [{"id": "D1", "name": "plan.pdf", "bytes": len(pdf), "sha256": sha,
                                             "pages": [{"p": 1}]}]})
        put(path / "b/manifest.json", {"id": "demo", "docs": {"D1": {"pages": 1, "lines": True}}})
        (path / "b/pages").mkdir()
        Image.new("RGB", (4, 4), (quantity, 0, 0)).save(path / "b/pages/D1-1.webp", lossless=True)
        put(path / "b/lines/D1.json", [[[1, 2, 8, 3, "quote"]]])
        put(path / "calls/1.json", {"answer": "old"})
        put(path / "bundle.json", {
            "meta": {"id": "demo", "name": "Demo", "addedAt": "2026-01-01"},
            "settings": [], "sections": [{"k": "1", "name": "Test"}], "crew": {"mont": 2, "hoursPerWeek": 40},
            "posts": [{"nr": "1.1", "sec": "1", "q": quantity, "t": 2, "lvl": "B", "unit": "st"}]})
        put(path / "report.json", {"run_id": run, "slug": "demo", "hours": quantity * 2, "posts": 1,
                                   "calls": {"1.json": backup.checksum(path / "calls/1.json")}})
        log.pin("demo", run)
        log.add("demo", run, {"id": uid(), "run_id": run, "kind": "override",
                              "key": "1.1", "value": {"q": quantity + 1}}, "past")
    log.pin("demo", "first")
    with log.tx() as db:
        db.execute("INSERT INTO removed VALUES ('gone','2026-12-01','owner')")
        db.execute("CREATE TABLE logins (digest text)")
        db.execute("INSERT INTO logins VALUES ('expired-secret')")
    plan = {"inventory": migration.inventory(root), "people": {person: {"issuer": PROJECT, "uid": subject}},
            "firms": {company: {"name": "AB", "members": {person: "admin"}}},
            "tenders": {"demo": {"id": project, "firm": company, "assignments": {person: "owner"},
                                 "authors": {"past": person}}}}
    return root, plan, credentials


def test_import_without_quality_or_sources_is_inspectable(imported, owner, site, tmp_path):
    slug, credentials = imported
    assert not site[1].runs.exists()
    code, client = sign_in(site[0], credentials)
    assert code == 200 and status(client, "/api/projects")[0]["hours"] == 6
    url = "/api/projects/" + slug
    data = status(client, url)
    assert data["meta"]["id"] == slug and "qualityReview" not in data
    assert status(client, url + "/state")["state"]["overrides"]["1.1"] == {"q": 4}
    page = (tmp_path / "pilot/runs/demo/first/b/pages/D1-1.webp").read_bytes()
    assert client("GET", f"/b/{slug}/pages/D1-1.webp")[2] == page
    assert client("GET", url + "/runs/first/review")[0] != 200
    assert client("POST", url + "/runs/first/review/approve", {"revision": "old"})[0] != 200
    assert owner.execute("SELECT run_id,value FROM changes ORDER BY seq").fetchall() == [
        ("first", {"q": 4}), ("second", {"q": 10})]
    assert owner.execute("SELECT slug FROM legacy_removals").fetchall() == [("gone",)]
    assert not owner.execute("SELECT FROM review_events").fetchall()


def fresh(cluster):
    dbname = "restore_" + uuid4().hex
    with psycopg.connect(cluster, user="postgres", autocommit=True) as db:
        db.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(dbname)))
    db = psycopg.connect(cluster, user="postgres", dbname=dbname, autocommit=True)
    for path in ("api/schema.sql", "deploy/managed/services.sql"):
        db.execute(cast(LiteralString, (ROOT / path).read_text()))
    db.execute("SET search_path=estim,pg_catalog")
    return db


def mirror(bucket, data):
    for (name, path), (generation, raw) in bucket.objects.items():
        put(data / "objects" / name.split("-firm-")[1] / path / str(generation), raw)


@pytest.mark.parametrize("problem", ["owner", "member", "author", "tender", "document", "evidence", "changed",
                                     "call", "total", "link"])
def test_failed_import_leaves_no_tenders(pilot, owner, tmp_path, problem):
    root, plan, _ = pilot
    item = plan["tenders"]["demo"]
    if problem == "owner":
        item["assignments"] = {}
    if problem == "member":
        plan["firms"][item["firm"]]["members"] = {}
    if problem == "author":
        item["authors"] = {}
    if problem == "tender":
        plan["tenders"] = {}
    if problem == "document":
        next((root / "projects/demo/versions").rglob("plan.pdf")).write_bytes(b"bad")
        plan["inventory"] = migration.inventory(root)
    if problem == "link":
        (root / "runs/demo/first/alias").symlink_to(root / "state/estim.db")
    if problem == "total":
        report = root / "runs/demo/second/report.json"
        put(report, store.load(report) | {"hours": 91})
        plan["inventory"] = migration.inventory(root)
    if problem == "call":
        put(root / "runs/demo/second/calls/1.json", {"answer": "different"})
        plan["inventory"] = migration.inventory(root)
    if problem == "evidence":
        (root / "runs/demo/first/b/pages/D1-1.webp").write_bytes(b"corrupt")
        plan["inventory"] = migration.inventory(root)
    if problem == "changed":
        put(root / "runs/demo/second/b/lines/D1.json", ["changed"])
    with pytest.raises(backup.Refused):
        migration.migrate(owner, root, plan, tmp_path / "out")
    assert not owner.execute("SELECT FROM people").fetchall() and not (tmp_path / "out").exists()


def test_restore_legacy_and_rollback_after_deletion(pilot, owner, cluster, roles, tmp_path):
    root, plan, _ = pilot
    slug = plan["tenders"]["demo"]["id"]
    data, archive = tmp_path / "out", tmp_path / "before"
    assert migration.migrate(owner, root, plan, data) == dict(projects=1, runs=2, edits=2, removed=1)
    result = recovery.capture(owner, data, archive)
    assert result["versions"] == 2
    with fresh(cluster) as db:
        recovery.restore(owner, db, archive, result["digest"], tmp_path / "check")
        assert backup.files(tmp_path / "check") == backup.files(data)
        assert db.execute("SELECT run_id FROM tenders").fetchone() == ("first",)
        assert db.execute("SELECT max(seq) FROM changes").fetchone() == (2,)
        assert db.execute("SELECT nextval('changes_seq_seq')").fetchone() == (3,)
        assert db.execute("SELECT inventory->'runs'->'first'->'edited' FROM legacy_imports").fetchone() == (8,)
    with fresh(cluster) as db, owner.transaction(force_rollback=True):
        owner.execute("UPDATE tenders SET run_id='second'")
        with pytest.raises(backup.Refused, match="newer edits"):
            recovery.restore(owner, db, archive, result["digest"], tmp_path / "stale")
    owner.execute("INSERT INTO recovery_exclusions(firm,tender) SELECT firm,id FROM tenders")
    with fresh(cluster) as db:
        report = recovery.restore(owner, db, archive, result["digest"], tmp_path / "rollback")
        assert report["excluded"] == 1 and not backup.files(tmp_path / "rollback")
        assert not db.execute("SELECT FROM changes").fetchall()
        assert db.execute("SELECT tender::text FROM recovery_exclusions").fetchone() == (slug,)
    assert migration.inventory(root) == plan["inventory"]


@pytest.fixture
def imported(pilot, owner, tmp_path):
    root, plan, credentials = pilot
    began = time.perf_counter()
    migration.migrate(owner, root, plan, tmp_path / "imported")
    print(f"migration {time.perf_counter()-began:.3f}s")
    return plan["tenders"]["demo"]["id"], credentials


def test_restore_completed_review_and_hold_inflight(imported, ready, services, owner, site, google, cluster,
                                                   bucket, deliver, tmp_path):
    company, user, url = ready
    initial = status(user, url)
    assert action(user, url, "correct", initial, nr="1.1", quantity=4)[0] == 200
    assert action(user, url, "approve", status(user, url))[0] == 200
    final = status(user, url)
    assert final["hours"] == 12 and final["approved"]
    colleague, _ = member(owner, google, site[0], company, "colleague")
    assign(owner, company, url.split("/")[3], colleague, "viewer")
    owner.execute("INSERT INTO invitations SELECT 'old',firm,person,now()+interval '1 hour' FROM memberships LIMIT 1")
    # A worker has reserved a charge and holds a live lease. Two more jobs have yet to run.
    for i in range(3):
        data = b"next" + bytes([i])
        upload = start(user, company, intent(data))
        assert send(user, upload, data) == 204
        submit(user, upload)
        if i < 2:
            assert deliver()
    owner.execute("INSERT INTO worker_firms VALUES ('estim_consumer',%s)", (company,))
    with psycopg.connect(services["consumer"], autocommit=True) as worker:
        run = worker.execute("SELECT * FROM estim.claim_job(true)").fetchone()
        assert run and run[4] == "reading"
        key = (*run[:3], "open", uuid4(), b"signature")
        permit = worker.execute("SELECT estim.issue_call(%s,%s,%s,%s,%s,%s,NULL)", key).fetchone()
        assert permit
        with psycopg.connect(services["gateway"]) as gateway:
            gateway.execute("SELECT estim.seal_media(%s,%s)", (permit[0], key[-1]))
            gateway.execute("SELECT * FROM estim.resolve_call(%s,%s,true)", (permit[0], key[-1]))
        worker.execute("SELECT estim.issue_part(%s,%s,%s,%s,%s,0,%s)",
                       (*run[:3], run[4], run[6][0]["id"], run[6][0]["generations"][0]))
    data = tmp_path / "imported"
    mirror(bucket, data)
    archive = tmp_path / "archive"
    start_time = time.perf_counter()
    result = recovery.capture(owner, data, archive)
    print(f"capture {time.perf_counter()-start_time:.3f}s")
    assert result["versions"] == 7
    owner.execute("DELETE FROM memberships WHERE person=%s", (colleague,))
    bills = "SELECT request_key,receipt,usd,answer FROM provider_steps ORDER BY request_key"
    receipts = owner.execute(bills).fetchall()
    assert len(receipts) > 1
    with fresh(cluster) as db, owner.transaction(force_rollback=True):
        owner.execute("UPDATE provider_steps SET usd=1,receipt='late',status=200 WHERE request_key=%s", (key[4],))
        with pytest.raises(backup.Refused, match="charges"):
            recovery.restore(owner, db, archive, result["digest"], tmp_path / "missing-bill")
    for i in range(3):
        with fresh(cluster) as db:
            out = tmp_path / f"recovered{i}"
            start_time = time.perf_counter()
            report = recovery.restore(owner, db, archive, result["digest"], out)
            print(f"isolated restore {time.perf_counter()-start_time:.3f}s {report}")
            assert report["reconcile"] == 1 and report["held"] == 3
            assert not db.execute("SELECT FROM memberships WHERE person=%s", (colleague,)).fetchall()
            assert not db.execute("SELECT FROM assignments WHERE person=%s", (colleague,)).fetchall()
            assert db.execute(bills).fetchall() == receipts
            for table in ("worker_firms", "tender_creators", "reading_grants", "logins", "invitations",
                          "part_grants", "call_grants"):
                assert not db.execute(f"SELECT FROM {table}").fetchall()
            assert backup.files(out / "objects") == backup.files(data / "objects")
            db.execute("INSERT INTO worker_firms VALUES ('estim_worker',%s)", (company,))
            db.execute("INSERT INTO tender_creators SELECT DISTINCT firm,person FROM uploads")
            db.execute("INSERT INTO reading_grants SELECT DISTINCT firm,person FROM uploads")
            with psycopg.connect(cluster, dbname=db.info.dbname, user="estim_worker") as worker:
                assert not worker.execute("SELECT * FROM estim.claim_job(true)").fetchall()
            with pytest.raises(psycopg.errors.CheckViolation):
                db.execute("UPDATE jobs SET state='queued' WHERE state='stopped'")
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                db.execute("SELECT reconcile_step(%s,'bill',1,'answer')", (key[4],))
            check = Database(cluster + " dbname=" + db.info.dbname + " user=estim_app", out / "runs")
            srv = serve.server(check, out / "projects", google=google.google())
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            try:
                slug, legacy = imported
                code, old = sign_in(srv.server_address[1], legacy)
                assert code == 200 and [p["id"] for p in status(old, "/api/projects")] == [slug]
                assert old("GET", url)[0] == 403
                assert status(old, "/api/projects/" + slug + "/state")["state"]["overrides"]["1.1"]["q"] == 4
                credentials = google.account("owner@example.test")
                code, restored = sign_in(srv.server_address[1], dict(email="owner@example.test",
                                                                      password=credentials["password"]))
                assert code == 200 and status(restored, url) == final
                workbook(action(restored, url, "export", final), 4)
                assert restored("GET", url + "/page?attempt=" + final["attempt"] + "&d=D1&p=2")[0] == 200
            finally:
                srv.shutdown()
                srv.server_close()


def cli(*args, expected=0):
    proc = subprocess.run([sys.executable, "-I", ROOT / "tools/recover.py", *args],
                          capture_output=True, env={"PATH": os.environ["PATH"]}, timeout=30)
    assert proc.returncode == expected, proc.stderr
    return json.loads(proc.stderr if expected == 1 else proc.stdout)


def test_cli_alerts_and_rollback(pilot, owner, roles, cluster, tmp_path):
    root, plan, _ = pilot
    assert cli("inventory", root)["inventory"] == plan["inventory"]
    path, data, archive = tmp_path / "map", tmp_path / "data", tmp_path / "backup"
    sock = owner.info.host
    put(path, plan)
    with fresh(cluster) as db:
        source = db.info.dbname
    assert cli("migrate", root, "--socket", sock, "--target", source, "--mapping", path,
               "--output", data)["edits"] == 2
    params = ["--socket", sock, "--current", source]
    result = cli("backup", data, *params, "--output", archive)
    check = [archive, "--digest", result["digest"]]
    assert cli("check", *check, "--max-age-hours", "24")["projects"] == 1
    assert cli("check", *check, "--max-age-hours", "0", expected=1)["alert"] == "refresh stale backup"
    with fresh(cluster) as db:
        name = db.info.dbname
    target = [*params, "--target", name]
    original = (archive / "global/people").read_bytes()
    (archive / "global/people").write_bytes(b"private person data")
    for task, args in [("check", ["--max-age-hours", "24"]), ("restore", [*target, "--output", tmp_path / "x"])]:
        alert = cli(task, *check, *args, expected=1)
        assert alert == {"alert": "replace damaged backup", "error": "RecoveryError"}
    assert not (tmp_path / "x").exists()
    (archive / "global/people").write_bytes(original)
    report = cli("rollback", *check, *target, "--output", tmp_path / "rollback")
    print(f"rollback {report['seconds']}s")
    assert backup.files(data) == backup.files(tmp_path / "rollback")
    with psycopg.connect(cluster, user="postgres", dbname=name) as restored:
        assert restored.execute("SELECT run_id FROM estim.tenders").fetchone() == ("first",)
    assert cli("restore", *check, *target, "--output", tmp_path / "another", expected=1)["alert"].startswith(
        "use an empty")
    with psycopg.connect(cluster, user="postgres", dbname=source) as current:
        current.execute("DELETE FROM estim.assignments")
    with fresh(cluster) as db:
        target = [*params, "--target", db.info.dbname]
    report = cli("restore", *check, *target, "--output", tmp_path / "held", expected=2)
    assert report["unassigned"] == 1 and report["alert"] == "manual review required before reopening"
    assert migration.inventory(root) == plan["inventory"]


def test_damaged_source_late_edits_and_deleted_version(ready, owner, roles, cluster, tmp_path, bucket):
    company, user, url = ready
    initial = status(user, url)
    assert action(user, url, "approve", initial)[0] == 200
    mirror(bucket, tmp_path)
    archive, out = tmp_path / "snapshot", tmp_path / "restored"
    file = next(p for p in (tmp_path / "objects").rglob("*") if p.is_file())
    original = file.read_bytes()
    file.unlink()
    with pytest.raises(backup.Refused, match="generation"):
        recovery.capture(owner, tmp_path, archive)
    file.write_bytes(bytes(len(original)))
    with pytest.raises(backup.Refused, match="version"):
        recovery.capture(owner, tmp_path, archive)
    file.write_bytes(original)
    for damage, reason in [
        ("UPDATE reading_pages SET image='bad'", "evidence"),
        ("UPDATE provider_steps SET answer='bad'", "receipts"),
        ("UPDATE review_events SET revision='bad'", "history"),
        ("UPDATE reading_results SET report='{}', bundle='{}'", "published"),
    ]:
        with owner.transaction(force_rollback=True):
            owner.execute(damage)
            with pytest.raises(backup.Refused, match=reason):
                recovery.capture(owner, tmp_path, archive)
            assert not archive.exists()
    result = recovery.capture(owner, tmp_path, archive)
    assert action(user, url, "correct", initial, nr="1.1", quantity=5)[0] == 200
    with fresh(cluster) as db:
        with pytest.raises(backup.Refused, match="newer edits"):
            recovery.restore(owner, db, archive, result["digest"], out)
        assert not out.exists() and not db.execute("SELECT FROM firms").fetchall()
        owner.execute("INSERT INTO recovery_exclusions(firm,tender,version) SELECT firm,tender,id "
                      "FROM file_versions WHERE firm=%s LIMIT 1", (company,))
        file.unlink()
        report = recovery.restore(owner, db, archive, result["digest"], out)
        assert report["excluded"] == 1 and not backup.files(out)
        assert not db.execute("SELECT FROM file_versions").fetchall()
        assert not db.execute("SELECT FROM reading_pages").fetchall()
        assert not db.execute("SELECT FROM reading_results").fetchall()


def test_deletion_must_match_live_and_archived_version(ready, owner, roles, cluster, tmp_path, bucket):
    firm, user, url = ready
    tender = url.split("/")[3]
    other = start(user, firm, intent(b"other"))["tender"]
    version, = owner.execute("SELECT id FROM file_versions WHERE tender=%s LIMIT 1", (tender,)).fetchone()
    mirror(bucket, tmp_path)
    archive, out = tmp_path / "before", tmp_path / "out"
    result = recovery.capture(owner, tmp_path, archive)
    insert = "INSERT INTO recovery_exclusions(firm,tender,version) VALUES (%s,%s,%s)"
    with fresh(cluster) as db:
        for record in [(uid(), tender, version), (firm, other, version), (firm, uid(), version)]:
            with owner.transaction(force_rollback=True):
                owner.execute(insert, record)
                with pytest.raises(backup.Refused, match="deletion"):
                    recovery.capture(owner, tmp_path, out)
                owner.execute("DELETE FROM file_versions WHERE id=%s", (version,))
                with pytest.raises(backup.Refused, match="deletion"):
                    recovery.restore(owner, db, archive, result["digest"], out)
                assert not out.exists() and not db.execute("SELECT FROM firms").fetchall()
        # No job was submitted for this upload. Only the protected index still knows its binding.
        with owner.transaction(force_rollback=True):
            purged, = owner.execute("DELETE FROM file_versions WHERE tender=%s RETURNING id", (other,)).fetchone()
            owner.execute(insert, (firm, tender, purged))
            with pytest.raises(backup.Refused, match="deletion"):
                recovery.restore(owner, db, archive, result["digest"], out)
        owner.execute(insert, (firm, tender, version))
        owner.execute("DELETE FROM file_versions WHERE id=%s", (version,))
        restored = recovery.restore(owner, db, archive, result["digest"], out)
        assert restored["excluded"] == 1 and not any(tender in k for k in backup.files(out))
        assert not db.execute("SELECT FROM tenders WHERE id=%s", (tender,)).fetchone()
        assert db.execute("SELECT version FROM recovery_exclusions").fetchone() == (version,)
        # The next snapshot sees neither the purged tender nor its file rows.
        assert recovery.capture(db, out, tmp_path / "after")["projects"] == 1


def test_reviewed_unindexed_replies_are_only_history(pilot, owner, roles, cluster, tmp_path):
    root, plan, _ = pilot
    run = root / "runs/demo/second"
    report = store.load(run / "report.json")
    del report["calls"]
    put(run / "report.json", report)
    put(run / "calls/2.json", {"answer": "historical"})
    data, archive = tmp_path / "out", tmp_path / "archive"
    inventory = cli("inventory", root)
    missing = inventory["unindexed"]
    assert missing["runs"] == 1 and missing["replies"] == 2
    plan["inventory"] = inventory["inventory"]
    with pytest.raises(backup.Refused, match="unverified"):
        migration.migrate(owner, root, plan, data)
    plan["unindexed"] = missing
    put(run / "calls/2.json", {"answer": "changed"})
    plan["inventory"] = migration.inventory(root)
    with pytest.raises(backup.Refused, match="unverified"):
        migration.migrate(owner, root, plan, data)
    plan.update(cli("inventory", root))
    result = migration.migrate(owner, root, plan, data)
    assert result["unverified_runs"] == 1 and result["unverified_replies"] == 2
    captured = recovery.capture(owner, data, archive)
    with fresh(cluster) as db:
        recovery.restore(owner, db, archive, captured["digest"], tmp_path / "restored")
        audit = db.execute("SELECT inventory->'runs'->'second'->'unverifiedReplies' FROM legacy_imports").fetchone()
        assert audit == (dict(count=2, digest=backup.digest(migration.replies(run))),)
        assert not db.execute("SELECT FROM provider_steps").fetchall()
        assert not db.execute("SELECT FROM review_events").fetchall()
        assert not db.execute("SELECT FROM jobs").fetchall()
        slug = plan["tenders"]["demo"]["id"]
        assert backup.files(tmp_path / "restored/runs" / slug / "second/calls") == backup.files(run / "calls")


def test_nested_zip_requires_original_and_every_expansion(pilot, owner, tmp_path):
    root, plan, _ = pilot
    run = root / "runs/demo/second"
    tender = root / "projects/demo/tender"
    pdf = tender / "plan.pdf"
    with zipfile.ZipFile(tmp_path / "inner.zip", "w") as inner:
        inner.writestr("drawings/plan.pdf", pdf.read_bytes())
        inner.writestr("extra.txt", b"")
    pdf.unlink()
    (tender / "rfq").mkdir()
    original = tender / "rfq/archive.zip"
    with zipfile.ZipFile(original, "w") as outer:
        outer.write(tmp_path / "inner.zip", "parts/inner.zip")
    found = []
    intake._collect(tender, run, found)
    (name, _, _), (empty, _, _) = found
    docs = store.load(run / "intake.json")["files"]
    docs[0]["name"] = name
    docs.append(dict(id="D2", name=empty, kind="unread", bytes=0, sha256=hashlib.sha256(b"").hexdigest(), pages=[]))
    put(run / "intake.json", dict(files=docs))
    saved = original.read_bytes()
    put(tender / "other.txt", b"unrelated file")
    original.unlink()
    for changed in (False, True):
        if changed:
            with zipfile.ZipFile(original, "w") as outer:
                outer.writestr("parts/inner.zip", b"changed")
        plan["inventory"] = migration.inventory(root)
        with pytest.raises(backup.Refused, match="archive"):
            migration.migrate(owner, root, plan, tmp_path / "out")
    put(original, saved)
    plan["inventory"] = migration.inventory(root)
    assert migration.migrate(owner, root, plan, tmp_path / "out")["runs"] == 2


@pytest.mark.parametrize("run", ["first", "second"])
def test_check_lines_and_override_target_on_every_run(pilot, owner, tmp_path, run):
    root, plan, _ = pilot
    folder = root / "runs/demo" / run
    lines = folder / "b/lines/D1.json"
    put(lines, [])
    plan["inventory"] = migration.inventory(root)
    with pytest.raises(backup.Refused, match="lines"):
        migration.migrate(owner, root, plan, tmp_path / "out")
    put(lines, [[]])
    bundle = store.load(folder / "bundle.json")
    for nr in ("2.2", "1.1"):
        bundle["posts"][0].update(nr=nr, name="different post")
        put(folder / "bundle.json", bundle)
        plan["inventory"] = migration.inventory(root)
        with pytest.raises(backup.Refused, match="override"):
            migration.migrate(owner, root, plan, tmp_path / "out")


def test_imported_history_on_cold_instances_and_after_restore(imported, site, owner, roles, cluster, tmp_path, google):
    slug, credentials = imported
    url = "/api/projects/" + slug
    route = f"/b/{slug}/pages/D1-1.webp"
    page = (tmp_path / "pilot/runs/demo/first/b/pages/D1-1.webp").read_bytes()
    firm, person = owner.execute("SELECT firm,person FROM assignments").fetchone()
    viewer, colleague = member(owner, google, site[0], firm, "reader")
    assert colleague("GET", route)[0] == 403
    with site[1].request(colleague.cookie) as access:
        assert not access.db.execute("SELECT FROM legacy_assets").fetchall()
    assign(owner, firm, slug, viewer, "viewer")
    assert colleague("GET", route)[2] == page
    assert colleague("POST", url + "/changes", {})[0] == 403
    with site[1].request(colleague.cookie) as access:
        assert access.db.execute("SELECT DISTINCT run_id FROM legacy_assets").fetchall() == [("first",)]
        assert not access.db.execute("SELECT FROM legacy_assets WHERE path LIKE '%calls%'").fetchall()
    with pytest.raises(psycopg.errors.InsufficientPrivilege), site[1].request(colleague.cookie) as access:
        access.db.execute("SELECT inventory FROM legacy_imports")
    with replica(cluster, tmp_path / "cold") as port:
        code, user = sign_in(port, credentials)
        assert code == 200 and status(user, "/api/projects")[0]["id"] == slug
        assert status(user, url)["meta"]["id"] == slug
        assert status(user, url + "/labels") == {}
        assert not status(user, url + "/runs/first")["running"]
        assert user("GET", url + "/runs/second")[0] == 404
        assert user("GET", route)[2] == page
        assert user("GET", f"/b/{slug}/../calls/1.json")[0] != 200
        assert user("GET", f"/b/{slug}/guides.json")[0] == 404
        body = dict(by=str(person), id=uid(), kind="override", run_id="first", key="1.1", value={"q": 7})
        assert user("POST", url + "/changes", body)[0] == 201
        assert status(user, url + "/state")["state"]["overrides"]["1.1"] == {"q": 7}
    assert not (tmp_path / "cold/runs").exists()
    archive, out = tmp_path / "archive", tmp_path / "recovered"
    result = recovery.capture(owner, tmp_path / "imported", archive)
    owner.execute("DELETE FROM assignments WHERE person=%s", (viewer,))
    assert colleague("GET", route)[0] in (401, 403)
    with fresh(cluster) as db:
        recovery.restore(owner, db, archive, result["digest"], out)
        assert not db.execute("SELECT FROM assignments WHERE person=%s", (viewer,)).fetchall()
        with replica(cluster + " dbname=" + db.info.dbname, tmp_path / "fresh") as port:
            code, user = sign_in(port, credentials)
            assert code == 200 and user("GET", route)[2] == page
            assert status(user, url + "/state")["state"]["overrides"]["1.1"] == {"q": 7}
            assert status(user, "/api/projects")[0]["changes"] == 2


@pytest.mark.parametrize("damage", [
    "DELETE FROM legacy_assets WHERE path='b/pages/D1-1.webp'",
    "UPDATE legacy_assets SET body='bad' WHERE path='b/pages/D1-1.webp'",
    "UPDATE legacy_assets SET body='bad' WHERE path='bundle.json'",
])
def test_import_never_uses_disk_to_mask_damaged_database_assets(imported, site, owner, tmp_path, damage):
    slug, credentials = imported
    site[1].runs = tmp_path / "imported/runs"
    code, client = sign_in(site[0], credentials)
    assert code == 200
    owner.execute(damage)
    if "pages" in damage:
        assert client("GET", f"/b/{slug}/pages/D1-1.webp")[0] == 503
    assert client("GET", "/api/projects/" + slug)[0] == 503
    with pytest.raises(backup.Refused, match="asset"):
        recovery.capture(owner, tmp_path / "imported", tmp_path / "archive")


def test_member_copy_never_substitutes_for_an_archive_or_expansion(tmp_path):
    project, run = tmp_path / "project", tmp_path / "run"
    tender = project / "tender"
    archive = tender / "rfq/original.zip"
    member = "drawings/plan.pdf"
    pdf = b"synthetic"
    put(archive / member, pdf)

    def collect():
        found = []
        intake._collect(tender, run, found)
        (name, path, why), = found
        assert why is None
        return path, dict(name=name, path=str(path), sha256=backup.checksum(path), bytes=len(pdf))

    def check(doc):
        assert migration.originals(run, project, backup.files(project), [doc]) == [[doc["name"], doc["sha256"]]]

    # A real folder with this suffix is an ordinary input.
    path, ordinary = collect()
    check(ordinary)
    path.unlink()
    path.parent.rmdir()
    archive.rmdir()
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr(member, pdf)
    path, expanded = collect()
    check(expanded)
    source, sha = archive.read_bytes(), backup.checksum(archive)
    put(project / "versions" / expanded["sha256"] / expanded["name"], pdf)
    archive.unlink()
    with pytest.raises(backup.Refused, match="archive"):
        check(expanded)
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr(member, b"changed")
    with pytest.raises(backup.Refused, match="archive"):
        check(expanded)
    put(project / "versions" / sha / "rfq/original.zip", source)
    check(expanded)
    path.unlink()
    with pytest.raises(backup.Refused, match="archive"):
        check(expanded)
