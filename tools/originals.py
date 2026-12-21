"""Build the objects directory for recovery from a frozen inventory and private generation reads."""
import hashlib
import re
from pathlib import Path

from psycopg import Connection

from api import backup, recovery
from api.backup import require
from api.identity import Google
from api.objects import Objects, Part
from api.reading import MAX_UPLOAD, Refused
from api.uploads import CHUNK


def read(objects: Objects, part: Part, generation: int) -> bytes:
    # A match precondition alone addresses the current object. Recovery can need an older generation.
    url = f"{objects.url(part)}?generation={generation}&ifGenerationMatch={generation}"
    try:
        meta = objects.request(url, 65536)
        require(meta and objects.generation(part, meta) == generation, "recover exact object generation")
        data = objects.request(url + "&alt=media", part.size)
        if data is None:
            raise backup.RecoveryError("recover missing object generation")
        part.check(data, 409)
        return data
    except Refused:
        raise backup.RecoveryError("check bucket access, generation and part digest") from None


def confirm_absent(objects: Objects, part: Part):
    # A PUT may have succeeded before its response or the database transaction was lost.
    try:
        require(objects.recover(part) is None, "reconcile stored part without a receipt")
    except Refused:
        raise backup.RecoveryError("check bucket access and missing receipts") from None


def mirror(db: Connection, project: str, output: Path) -> dict:
    require(re.fullmatch("[a-z][a-z0-9-]{4,28}[a-z0-9]", project), "check bucket project")
    objects = Objects(Google(project, ""))
    with backup.isolated(output) as stage, db.transaction():
        backup.freeze(db)
        recovery.bindings(db)
        managed = {t for t, in db.execute("SELECT id::text FROM tenders WHERE managed")}
        expected = {}
        incomplete = set()
        projects = versions = 0
        for tender, firm in recovery.retained(db).items():
            if tender not in managed:
                continue
            rows = db.execute("""
                SELECT b.suffix,v.tender,v.id,v.size,v.digests,v.generations,v.sha256,u.state,j.verified->>v.id::text,
                       u.state IN ('open','cancelled') AND j.id IS NULL
                FROM uploads u JOIN firm_buckets b USING(firm,suffix)
                JOIN file_versions v USING(firm,tender) LEFT JOIN jobs j USING(firm,tender)
                JOIN people p ON p.id=u.person
                WHERE u.tender=%s AND u.firm=%s AND p.issuer=%s
            """, (tender, firm, project)).fetchall()
            require(rows, "check managed upload, firm bucket and project")
            require(sum(r[3] for r in rows) <= MAX_UPLOAD, "check upload size")
            recovery.verify(db, tender, stage)
            projects += 1
            for suffix, target, version, size, digests, generations, sha, state, verified, unsubmitted in rows:
                require(re.fullmatch("[0-9a-f]{20}", suffix), "check firm bucket")
                if unsubmitted:
                    require(sha is None, "reconcile unsubmitted file hash")
                    incomplete.add(target)
                require(len(generations) <= len(digests) == (size + CHUNK - 1) // CHUNK
                        and (unsubmitted or len(generations) == len(digests))
                        and (state != "sealed" or sha), "reconcile incomplete upload receipts")
                whole = hashlib.sha256()
                for i, digest in enumerate(digests):
                    part = Part(suffix, target, version, i, min(CHUNK, size - i * CHUNK), digest)
                    if i >= len(generations):
                        confirm_absent(objects, part)
                        continue
                    generation = generations[i]
                    require(generation and generation > 0, "recover object generation")
                    data = read(objects, part, generation)
                    whole.update(data)
                    path = stage / suffix / part.name / str(generation)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with path.open("xb") as file:
                        file.write(data)
                    expected[path.relative_to(stage).as_posix()] = part.digest
                require(all(h is None or h == whole.hexdigest() for h in (sha, verified)), "recover whole file digest")
                versions += 1
        require(backup.files(stage) == expected, "repeat failed mirror")
        return dict(projects=projects, versions=versions, parts=len(expected), incomplete=len(incomplete),
                    digest=backup.digest(expected))
