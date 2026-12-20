"""Rehearse private historical storage with synthetic migrations, socket-only PostgreSQL and a fake bucket."""
import json
import re
import shutil
import tracemalloc
from dataclasses import replace

import psycopg
import pytest
from standin_identity import PROJECT
from test_recovery import fresh, put, uid

from api import backup, migration, recovery, store
from api.objects import Objects
from api.reading import Refused
from api.uploads import CHUNK
from tools import historical_archive as history

pytest_plugins = ("test_recovery",)


@pytest.fixture
def migrated(pilot, owner, tmp_path):
    root, plan, _ = pilot
    for folder in ("projects", "runs"):
        shutil.copytree(root / folder / "demo", root / folder / "other")
    for run in (root / "runs/other").iterdir():
        bundle = store.load(run / "bundle.json")
        bundle["meta"]["id"] = "other"
        put(run / "bundle.json", bundle)
        put(run / "report.json", store.load(run / "report.json") | {"slug": "other"})
    store.Store(root / "runs", root / "state").pin("other", "second")
    put(root / "projects/other/tender/Private/Ålder.txt", b"private synthetic tender")
    put(root / "runs/demo/first/empty", b"")
    person = next(iter(plan["people"]))
    company = uid()
    plan["firms"][company] = {"name": "Other", "members": {person: "admin"}}
    plan["tenders"]["other"] = {"id": uid(), "firm": company, "assignments": {person: "owner"}, "authors": {}}
    plan["inventory"] = migration.inventory(root)
    data = tmp_path / "imported"
    migration.migrate(owner, root, plan, data)
    for slug, item in plan["tenders"].items():
        suffix = ("a" if slug == "demo" else "b") * 20
        owner.execute("INSERT INTO firm_buckets VALUES (%s,%s)", (item["firm"], suffix))
    return data


@pytest.mark.usefixtures("services")
def test_new_machine_needs_only_current_db_and_private_buckets(migrated, owner, bucket, google, cluster, tmp_path):
    original = backup.files(migrated)
    assert history.archive(owner, Objects(google.google()), migrated) == 2
    assert len(bucket.objects) == len(original) and 0 in bucket.written
    assert all(re.fullmatch("history/[0-9a-f]{64}", name) for _, name in bucket.objects)
    assert {name for name, _ in bucket.objects} == {f"{PROJECT}-firm-{c * 20}" for c in "ab"}
    assert [name for (name, _), (_, raw) in bucket.objects.items() if raw == b"private synthetic tender"] == [
        f"{PROJECT}-firm-{'b' * 20}"]
    for receipt, in owner.execute("SELECT inventory->'archive' FROM legacy_imports"):
        assert "plan.pdf" not in json.dumps(receipt) and "calls" not in json.dumps(receipt)
    for role in ("app", "worker", "consumer", "parts", "gateway"):
        with psycopg.connect(cluster, user="estim_" + role, autocommit=True) as db:
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                db.execute("SELECT inventory FROM estim.legacy_imports")
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                history.restore(db, Objects(google.google()), tmp_path / role)
            assert not (tmp_path / role).exists()

    shutil.rmtree(migrated)
    shutil.rmtree(tmp_path / "pilot")
    output = tmp_path / "replacement"
    with psycopg.connect(cluster, user="postgres", autocommit=True) as current:
        assert history.restore(current, Objects(google.google()), output) == 2
        assert backup.files(output) == original and output.stat().st_mode & 0o077 == 0
        with pytest.raises(backup.Refused, match="fresh"):
            history.restore(current, Objects(google.google()), output)
        # Feed the recovered trees directly into the existing checked backup and restore.
        archive = tmp_path / "backup"
        proof = recovery.capture(current, output, archive)
        with fresh(cluster) as target:
            recovery.restore(current, target, archive, proof["digest"], tmp_path / "rollback")
            assert backup.files(tmp_path / "rollback") == original


def test_interrupted_second_firm_commits_nothing_and_retry_never_overwrites(migrated, owner, bucket, google, tmp_path):
    objects = Objects(google.google())

    def interrupt():
        if len({name for name, _ in bucket.objects}) > 1:
            raise OSError("lost write response")

    bucket.after = interrupt
    with pytest.raises(Refused):
        history.archive(owner, objects, migrated)
    assert owner.execute("SELECT FROM legacy_imports WHERE inventory ? 'archive'").fetchall() == []
    with pytest.raises(backup.Refused):
        history.restore(owner, objects, tmp_path / "partial")
    assert not (tmp_path / "partial").exists()
    leftovers = bucket.objects.copy()
    bucket.after = lambda: None
    assert history.archive(owner, objects, migrated) == 2
    assert leftovers.items() <= bucket.objects.items()
    with pytest.raises(backup.Refused, match="preserve"):
        history.archive(owner, objects, migrated)


def test_read_back_before_committing_and_never_upload_excluded_content(migrated, owner, bucket, google):
    objects = Objects(google.google())
    owner.execute("""INSERT INTO recovery_exclusions(firm,tender)
        SELECT firm,tender FROM legacy_imports WHERE slug='other'""")

    def damage():
        key = next(iter(bucket.objects))
        generation, raw = bucket.objects[key]
        bucket.objects[key] = (generation, raw + b"!")

    bucket.after = damage
    with pytest.raises(Refused):
        history.archive(owner, objects, migrated)
    assert len(bucket.objects) == 1
    assert not owner.execute("SELECT FROM legacy_imports WHERE inventory ? 'archive'").fetchall()
    bucket.after = lambda: None
    assert history.archive(owner, objects, migrated) == 1
    assert all(name.endswith("a" * 20) for name, _ in bucket.objects)
    assert owner.execute("SELECT slug FROM legacy_imports WHERE inventory ? 'archive'").fetchall() == [("demo",)]


def test_each_exact_generation_is_required(migrated, owner, bucket, google, tmp_path):
    objects = Objects(google.google())
    history.archive(owner, objects, migrated)
    key = next(reversed(bucket.objects))
    gen, raw = bucket.objects.pop(key)
    for replacement in (None, (gen + 1, raw), (gen, bytes(len(raw))), (gen, raw + b"!")):
        if replacement:
            bucket.objects[key] = replacement
        with pytest.raises(Refused):
            history.restore(owner, objects, tmp_path / "broken")
        assert not (tmp_path / "broken").exists()


def test_reject_wrong_authority_or_inventory_before_reading(migrated, owner, bucket, google, tmp_path):
    objects = Objects(google.google())
    history.archive(owner, objects, migrated)
    bucket.after = lambda: pytest.fail("read before checking bindings")
    output = tmp_path / "bad"
    with pytest.raises(backup.Refused, match="binding"):
        history.restore(owner, Objects(replace(google.google(), project="other-project")), output)
    for statement in (
        "UPDATE firm_buckets SET suffix=repeat('c',20) WHERE suffix=repeat('a',20)",
        "DELETE FROM firm_buckets",
        "DELETE FROM legacy_imports",
        "UPDATE tenders SET imported=false",
        "UPDATE tenders SET run_id='missing'",
        "UPDATE legacy_imports SET inventory=inventory #- '{files,projects,tender/plan.pdf}'",
        "UPDATE legacy_imports SET inventory=jsonb_set(inventory,'{archive,files,0,parts,0,0}','42')",
        "UPDATE legacy_imports SET inventory=jsonb_set(inventory,'{files,runs,../escape}',to_jsonb(repeat('a',64)))",
        "UPDATE legacy_imports l SET inventory=(SELECT inventory FROM legacy_imports WHERE firm<>l.firm)",
        "INSERT INTO recovery_exclusions(firm,tender) SELECT gen_random_uuid(),id FROM tenders",
    ):
        with owner.transaction(force_rollback=True):
            owner.execute(statement)
            with pytest.raises(backup.Refused):
                history.restore(owner, objects, output)
            assert not output.exists()


def test_exclude_whole_tender_without_reading_or_deleting_objects(migrated, owner, bucket, google, tmp_path, cluster):
    objects = Objects(google.google())
    history.archive(owner, objects, migrated)
    originals = bucket.objects.copy()
    with psycopg.connect(cluster, user="postgres") as stale:
        stale.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        assert not stale.execute("SELECT FROM estim.recovery_exclusions").fetchall()
        owner.execute("""INSERT INTO recovery_exclusions(firm,tender,version)
            SELECT firm,tender,gen_random_uuid() FROM legacy_imports WHERE slug='other'""")
        with pytest.raises(backup.Refused, match="snapshot"):
            history.restore(stale, objects, tmp_path / "unsafe")
        assert not (tmp_path / "unsafe").exists()
    for key in originals:
        if key[0].endswith("b" * 20):
            del bucket.objects[key]  # The withheld bucket cannot be read, even during preflight.
    remaining = bucket.objects.copy()
    assert history.restore(owner, objects, tmp_path / "retained") == 1
    tender = owner.execute("SELECT tender::text FROM legacy_imports WHERE slug='demo'").fetchone()[0]
    assert backup.files(tmp_path / "retained") == {k: v for k, v in backup.files(migrated).items() if tender in k}
    assert bucket.objects == remaining
    owner.execute("""INSERT INTO recovery_exclusions(firm,tender)
        SELECT firm,tender FROM legacy_imports WHERE slug='demo'""")
    bucket.after = lambda: pytest.fail("excluded content read")
    assert history.restore(owner, objects, tmp_path / "none") == 0
    assert not backup.files(tmp_path / "none")


def test_preflight_refuses_unverified_files_and_links(migrated, owner, bucket, google):
    objects = Objects(google.google())
    folder = next((migrated / "projects").iterdir()) / "tender"
    path = folder / "plan.pdf"
    other = path.rename(migrated / "outside")
    for change in (lambda: path.write_bytes(b"changed"), lambda: path.symlink_to(other),
                   lambda: path.hardlink_to(other)):
        change()
        with pytest.raises(backup.Refused):
            history.archive(owner, objects, migrated)
        path.unlink()
    assert not bucket.objects


def test_changed_after_preflight_never_sends_unverified_bytes(migrated, owner, bucket, google):
    last = owner.execute("SELECT id::text FROM tenders ORDER BY id DESC LIMIT 1").fetchone()[0]
    changed = migrated / "projects" / last / "tender/plan.pdf"

    def replace_after_scan():
        changed.write_bytes(b"unverified")
        bucket.after = lambda: None

    bucket.after = replace_after_scan
    with pytest.raises(Refused):
        history.archive(owner, Objects(google.google()), migrated)
    assert bucket.objects and all(raw != b"unverified" for _, raw in bucket.objects.values())
    assert not owner.execute("SELECT FROM legacy_imports WHERE inventory ? 'archive'").fetchall()


def test_large_file_stays_chunked_through_both_passes(pilot, owner, google, tmp_path):
    root, plan, _ = pilot
    with (root / "projects/demo/tender/large").open("xb") as file:
        file.truncate(9 * CHUNK + 123)
    plan["inventory"] = migration.inventory(root)
    data = tmp_path / "large"
    migration.migrate(owner, root, plan, data)
    owner.execute("INSERT INTO firm_buckets SELECT id,repeat('a',20) FROM firms")
    expected = backup.files(data)
    sizes = []

    class DiskBucket(Objects):
        def write(self, part, data):
            sizes.append(len(data))
            with (tmp_path / part.name).open("xb") as out:
                out.write(data)
            return 17

        def read(self, part, generation):
            assert generation == 17 and part.size <= CHUNK
            return (tmp_path / part.name).read_bytes()

    (tmp_path / "history").mkdir()
    objects = DiskBucket(google.google())
    tracemalloc.start()
    try:
        history.archive(owner, objects, data)
        history.restore(owner, objects, tmp_path / "recreated")
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert sizes.count(CHUNK) == 9 and 123 in sizes and max(sizes) == CHUNK
    assert peak < 4 * CHUNK
    assert backup.files(tmp_path / "recreated") == expected
