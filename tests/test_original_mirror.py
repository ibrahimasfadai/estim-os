"""Rebuild managed originals from a socket-only recovery copy and synthetic versioned buckets."""
import email.message
import hashlib
import io
import json
import sys
import urllib.error
import urllib.request
from urllib.parse import parse_qs, unquote, urlsplit

import psycopg
import pytest
from standin_identity import PROJECT, TOKEN
from test_membership import firm, member
from test_private_upload import CHUNK, base, grant, intent, seal, send, start
from test_recovery import fresh

from api import backup, recovery
from tools import originals, recover

pytest_plugins = ("test_private_upload", "test_managed_service")


@pytest.fixture
def uploads(site, owner, google, bucket, deliver):
    made = []
    for name, raw in [("north", b"x" * CHUNK + b"end"), ("south", b"second")]:
        company = firm(owner)
        person, user = member(owner, google, site[0], company, name)
        grant(owner, company, person)
        upload = start(user, company, intent(raw))
        for i in range(0, len(raw), CHUNK):
            assert send(user, upload, raw[i:i + CHUNK], part=i // CHUNK) == 204
        assert seal(user, upload) == 202 and deliver()
        made.append((company, upload["tender"], upload["files"][0]["version"]))
    return made


@pytest.fixture
def mirror(uploads, owner, bucket, monkeypatch, tmp_path):
    return storage(owner, bucket, monkeypatch, tmp_path)


@pytest.fixture
def interrupted(uploads, owner, site, google, bucket, monkeypatch, tmp_path, request):
    company = firm(owner)
    person, user = member(owner, google, site[0], company, "interrupted")
    suffix = grant(owner, company, person)
    first = b"a" * CHUNK
    upload = start(user, company, intent(first + b"x", b"last"))
    assert send(user, upload, first) == 204
    if getattr(request, "param", "open") == "cancelled":
        assert user("POST", base(upload) + "/upload/cancel")[0] == 204
    return upload, f"{PROJECT}-firm-{suffix}", storage(owner, bucket, monkeypatch, tmp_path)


def storage(owner, bucket, monkeypatch, tmp_path):
    # The current object can change. Only a GET selecting the recorded generation can retrieve the old bytes.
    stored: dict[tuple[str, str, str | None], bytes | None] = {
        (name, path, str(g)): raw for (name, path), (g, raw) in bucket.objects.items()}
    reads = []
    metadata = {}
    scratch = tmp_path / "empty"
    scratch.mkdir(mode=0o700)

    def get(req, **kwargs):
        url = urlsplit(req.full_url)
        assert req.get_method() == "GET"
        if url.hostname == "metadata.google.internal":
            assert url.path == "/computeMetadata/v1/instance/service-accounts/default/token"
            return io.BytesIO(json.dumps({"access_token": TOKEN}).encode())
        assert url.scheme == "https" and url.netloc == "storage.googleapis.com"
        assert req.get_header("Authorization") == "Bearer " + TOKEN
        name, path = url.path.removeprefix("/storage/v1/b/").split("/o/")
        query = parse_qs(url.query)
        if query:
            generation, = query["generation"]
            assert query["ifGenerationMatch"] == [generation]
        else:
            # Only a metadata lookup is allowed for an expected part with no database receipt.
            generation = next((g for n, p, g in stored if (n, p) == (name, unquote(path))), None)
        key = name, unquote(path), generation
        reads.append(key)
        if key not in stored:
            raise urllib.error.HTTPError(req.full_url, 404, "absent", email.message.Message(), None)
        raw = stored[key]
        if raw is None:
            raise urllib.error.HTTPError(req.full_url, 403, "denied", email.message.Message(), None)
        if "alt" in query:
            assert query["alt"] == ["media"]
            return io.BytesIO(raw)
        meta = dict(bucket=name, name=key[1], generation=generation, size=str(len(raw)))
        return io.BytesIO(json.dumps(meta | metadata).encode())

    def run(project=PROJECT):
        monkeypatch.setattr(sys, "argv", ["recover.py", "mirror", "--socket", owner.info.host,
                                         "--current", owner.info.dbname, "--bucket-project", project,
                                         "--output", str(scratch / "objects")])
        return recover.main()

    monkeypatch.setattr(urllib.request, "urlopen", get)
    return run, scratch, stored, reads, metadata


@pytest.mark.parametrize("interrupted", ["open", "cancelled"], indirect=True)
def test_unsubmitted_upload_keeps_only_receipted_parts_on_restore(interrupted, owner, roles, cluster, tmp_path):
    upload, name, (run, scratch, stored, reads, _) = interrupted
    tender = upload["tender"]
    first, last = (f["version"] for f in upload["files"])
    report = run()
    assert report["projects"] == 3 and report["parts"] == 4 and report["incomplete"] == 1
    assert set(reads) - set(stored) == {
        (name, f"originals/{tender}/{first}/1", None), (name, f"originals/{tender}/{last}/0", None)}
    archive = tmp_path / "archive"
    saved = recovery.capture(owner, scratch, archive)
    with fresh(cluster) as db:
        restored = tmp_path / "restored"
        result = recovery.restore(owner, db, archive, saved["digest"], restored)
        assert result["projects"] == 3 and result["cancelled"] == 1
        assert db.execute("SELECT state FROM uploads WHERE tender=%s", (tender,)).fetchone() == ("cancelled",)
        assert not db.execute("SELECT FROM jobs WHERE tender=%s", (tender,)).fetchall()
        assert backup.files(restored / "objects") == backup.files(scratch / "objects")


def test_unsubmitted_upload_refuses_unreceipted_object_or_lost_receipted_part(interrupted):
    upload, name, (run, scratch, stored, _, _) = interrupted
    # Check every expected key, even when an earlier unreceipted part was absent.
    stray = name, f"originals/{upload['tender']}/{upload['files'][1]['version']}/0", "999"
    stored[stray] = b"last"
    with pytest.raises(backup.RecoveryError, match="receipt"):
        run()
    stored[stray] = None
    with pytest.raises(backup.RecoveryError, match="access"):
        run()
    del stored[stray]
    key = next(k for k in stored if k[0] == name)
    stored[key] = b"b" * CHUNK
    with pytest.raises(backup.RecoveryError, match="digest"):
        run()
    del stored[key]
    with pytest.raises(backup.RecoveryError, match="generation"):
        run()
    assert not list(scratch.iterdir())


@pytest.mark.parametrize("cancel", [False, True])
def test_missing_receipt_after_submission_is_never_an_interrupted_upload(
        site, owner, google, bucket, monkeypatch, tmp_path, cancel):
    company = firm(owner)
    person, user = member(owner, google, site[0], company, "submitted")
    grant(owner, company, person)
    upload = start(user, company, intent(b"sent"))
    assert send(user, upload, b"sent") == 204 and seal(user, upload) == 202
    if cancel:
        assert user("POST", base(upload) + "/upload/cancel")[0] == 204
    owner.execute("UPDATE file_versions SET generations='{}'")
    owner.execute("UPDATE jobs SET inputs=upload_inputs(tender)")
    bucket.objects.clear()
    run, scratch, _, reads, _ = storage(owner, bucket, monkeypatch, tmp_path)
    with pytest.raises(backup.RecoveryError, match="incomplete"):
        run()
    assert not reads and not list(scratch.iterdir())


def test_empty_scratch_to_checked_archive_and_restore(mirror, owner, roles, cluster, tmp_path):
    run, scratch, stored, reads, _ = mirror
    expected = {f"{name.split('-firm-')[1]}/{path}/{g}": hashlib.sha256(raw).hexdigest()
                for (name, path, g), raw in stored.items()}
    stored[("unrelated", "unlisted", "77")] = b"ignore"
    assert not list(scratch.iterdir())
    assert run() == dict(projects=2, versions=2, parts=3, incomplete=0, digest=backup.digest(expected))
    assert set(reads) == set(stored) - {("unrelated", "unlisted", "77")}
    assert backup.files(scratch / "objects") == expected
    with pytest.raises(backup.RecoveryError, match="fresh"):
        run()
    archive = tmp_path / "archive"
    result = recovery.capture(owner, scratch, archive)
    assert len(recovery.checked(archive, result["digest"])["projects"]) == 2
    with fresh(cluster) as db:
        out = tmp_path / "restored"
        report = recovery.restore(owner, db, archive, result["digest"], out)
        assert report["projects"] == 2 and report["held"] == 2
        assert backup.files(out / "objects") == expected


def test_exclude_entire_tender_before_reading_and_reject_wrong_firm(mirror, owner, uploads):
    run, scratch, stored, reads, _ = mirror
    company, tender, version = uploads[0]
    owner.execute("INSERT INTO recovery_exclusions(firm,tender,version) VALUES (%s,%s,%s)",
                  (uploads[1][0], tender, version))
    with pytest.raises(backup.RecoveryError, match="deletion"):
        run()
    assert not reads and not list(scratch.iterdir())
    owner.execute("UPDATE recovery_exclusions SET firm=%s", (company,))
    owner.execute("INSERT INTO tenders (firm,name,imported,run_id) VALUES (%s,'old',true,'pin')", (company,))
    legacy = scratch / "projects"
    legacy.mkdir()
    (legacy / "old").write_bytes(b"untouched")
    assert run()["parts"] == 1
    assert set(reads) == {key for key in stored if tender not in key[1]}
    assert not any(tender in path for path in backup.files(scratch))
    assert (legacy / "old").read_bytes() == b"untouched"


def test_stale_snapshot_cannot_fetch_archive_or_restore_an_excluded_tender(mirror, owner, uploads, roles, cluster,
                                                                          tmp_path):
    run, scratch, _, reads, _ = mirror
    run()
    archive = tmp_path / "before"
    saved = recovery.capture(owner, scratch, archive)
    reads.clear()
    output = tmp_path / "unsafe"
    with psycopg.connect(cluster, user="postgres") as stale, fresh(cluster) as target:
        stale.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        assert not stale.execute("SELECT FROM estim.recovery_exclusions").fetchall()
        owner.execute("INSERT INTO recovery_exclusions(firm,tender,version) VALUES (%s,%s,%s)", uploads[0])
        with pytest.raises(backup.RecoveryError, match="snapshot"):
            originals.mirror(stale, PROJECT, output)
        assert not reads and not output.exists()
        with pytest.raises(backup.RecoveryError, match="snapshot"):
            recovery.capture(stale, scratch, output)
        assert not output.exists()
        with pytest.raises(backup.RecoveryError, match="snapshot"):
            recovery.restore(stale, target, archive, saved["digest"], output)
        assert not output.exists() and not target.execute("SELECT FROM tenders").fetchall()


def test_refuse_damaged_part_or_different_object_without_partial_output(mirror, uploads):
    run, scratch, stored, reads, metadata = mirror
    key = next(k for k in stored if uploads[0][1] in k[1] and k[1].endswith("/1"))
    raw = stored.pop(key)
    stored[(*key[:2], "999")] = raw
    with pytest.raises(backup.RecoveryError):
        run()
    assert key in reads and any(k[1].endswith("/0") for k in reads)
    assert not list(scratch.iterdir())
    for data, mismatch in [(b"bad", {}), (raw[:-1], {}), (raw, {"generation": "999"}), (raw, {"name": "other"}),
                           (raw, {"bucket": next(k[0] for k in stored if k[0] != key[0])})]:
        stored[key] = data
        metadata.clear()
        metadata.update(mismatch)
        with pytest.raises(backup.RecoveryError):
            run()
        assert not list(scratch.iterdir())


def test_wrong_project_and_changed_sealed_inventory_are_not_backups(mirror, owner):
    run, scratch, _, reads, _ = mirror
    with pytest.raises(backup.RecoveryError):
        run("other-project")
    assert not reads
    owner.execute("UPDATE file_versions SET sha256=repeat('0',64)")
    owner.execute("UPDATE jobs j SET verified=(SELECT jsonb_object_agg(id,sha256) FROM file_versions "
                  "WHERE tender=j.tender)")
    with pytest.raises(backup.RecoveryError, match="whole"):
        run()
    assert not list(scratch.iterdir())
    owner.execute("UPDATE file_versions SET generations[1]=0")
    owner.execute("UPDATE jobs SET inputs=upload_inputs(tender)")
    with pytest.raises(backup.RecoveryError, match="generation"):
        run()
    owner.execute("UPDATE file_versions SET generations='{}'")
    owner.execute("UPDATE jobs SET inputs=upload_inputs(tender)")
    with pytest.raises(backup.RecoveryError, match="incomplete"):
        run()
    assert not list(scratch.iterdir())
