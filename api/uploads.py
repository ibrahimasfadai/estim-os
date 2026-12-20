"""One private submission per new tender. The API never accepts an object name or bucket from a caller."""
import hashlib
import re
from uuid import UUID

from psycopg import Connection
from psycopg.types.json import Jsonb

from api.identity import NoAccess
from api.objects import Objects, Part
from api.reading import MAX_UPLOAD, Refused

CHUNK = 4 << 20


def validate(body) -> tuple[UUID, str, list[dict]]:
    invalid = Refused(400, "invalid upload")
    if not isinstance(body, dict) or set(body) != {"name", "request", "files"}:
        raise invalid
    try:
        ticket = UUID(str(body["request"]))
    except ValueError:
        raise invalid from None
    name, files = body["name"], body["files"]
    if not isinstance(name, str) or not name.strip() or len(name) > 256 or not name.isprintable():
        raise invalid
    if not isinstance(files, list) or not files:
        raise invalid
    total, paths = 0, set()
    for f in files:
        if not isinstance(f, dict) or set(f) != {"path", "size", "digests"}:
            raise invalid
        path, size, digests = f["path"], f["size"], f["digests"]
        if not isinstance(path, str) or not path.isprintable() or "\\" in path or len(path.encode()) > 1024:
            raise invalid
        if any(p in ("", ".", "..") or len(p.encode()) > 255 for p in path.split("/")) or path in paths:
            raise invalid
        paths.add(path)
        if type(size) is not int or size <= 0:
            raise invalid
        total += size
        if total > MAX_UPLOAD:
            raise Refused(413, "upload too large")
        if not isinstance(digests, list) or len(digests) != (size + CHUNK - 1) // CHUNK or not all(
                isinstance(d, str) and re.fullmatch("[0-9a-f]{64}", d) for d in digests):
            raise invalid
    for path in paths:
        parts = path.split("/")
        if any("/".join(parts[:i]) in paths for i in range(1, len(parts))):
            raise invalid
    return ticket, name.strip(), sorted(files, key=lambda f: f["path"])


def available(db: Connection) -> dict:
    firms = [str(r[0]) for r in db.execute("SELECT firm FROM firm_buckets ORDER BY firm")]
    uploads = [{"tender": str(t), "firm": str(f), "name": n, "state": state}
               for t, f, n, state in db.execute("""
        SELECT u.tender, u.firm, t.name, u.state FROM uploads u JOIN tenders t ON t.id = u.tender
        WHERE u.person = actor() AND (u.state = 'sealed' OR (u.state = 'open' AND u.expires > now()))
        ORDER BY u.expires DESC
    """)]
    return {"firms": firms, "uploads": uploads}


def status(db: Connection, slug: str, objects: Objects | None = None) -> dict:
    row = db.execute("""
        SELECT u.firm, t.name, u.state, u.suffix FROM uploads u JOIN tenders t ON t.id = u.tender
        WHERE u.tender = %s AND u.person = actor() AND (u.state = 'sealed' OR (u.state = 'open' AND u.expires > now()))
    """, (slug,)).fetchone()
    if not row:
        raise NoAccess
    firm, name, state, suffix = row
    files = [{"version": str(v), "path": path, "size": size, "digests": digests, "accepted": count}
             for v, path, size, digests, count in db.execute("""
        SELECT id, path, size, digests, cardinality(generations) FROM file_versions WHERE tender = %s
    """, (slug,))]
    files.sort(key=lambda f: f["path"])
    # The browser sends one part at a time in this order. A lost storage response can
    # leave the next object complete just before its database receipt.
    if objects and state == "open":
        for f in files:
            index = f["accepted"]
            if index < len(f["digests"]):
                part = Part(suffix, UUID(slug), UUID(f["version"]), index,
                            min(CHUNK, f["size"] - index * CHUNK), f["digests"][index])
                if generation := objects.recover(part):
                    record(db, slug, "accept", part.version, index, generation)
                    f["accepted"] += 1
                break
    return {"tender": slug, "firm": str(firm), "name": name, "state": state, "files": files}


def create(db: Connection, firm: str, body) -> dict:
    ticket, name, files = validate(body)
    try:
        company = UUID(firm)
    except ValueError:
        raise NoAccess from None
    row = db.execute("SELECT open_upload(%s,%s,%s,%s)", (company, ticket, name, Jsonb(files))).fetchone()
    if not row or not row[0]:
        raise NoAccess
    result = status(db, str(row[0]))
    expected = [{k: f[k] for k in ("path", "size", "digests")} for f in result["files"]]
    if name != result["name"] or files != expected:
        raise Refused(409, "upload intent changed")
    return result


def record(db: Connection, slug: str, operation: str, version=None, number=None, generation=None, verified=None):
    row = db.execute("SELECT record_upload(%s,%s,%s,%s,%s,%s)",
                     (slug, operation, version, number, generation, Jsonb(verified))).fetchone()
    if not row or row[0] is None:
        raise NoAccess
    if not row[0]:
        raise Refused(409, "upload state changed")


def transfer(db: Connection, objects: Objects, slug: str, version: str, number: str, data: bytes | None):
    if not re.fullmatch("[0-9]{1,4}", number):
        raise NoAccess
    index = int(number)
    row = db.execute("""
        SELECT u.suffix, u.tender, v.id, v.size, v.digests, v.generations, u.state, u.person = actor()
        FROM uploads u JOIN file_versions v USING (firm, tender)
        WHERE u.tender = %s AND v.id::text = %s AND (u.state = 'sealed' OR (u.state = 'open' AND u.expires > now()))
    """, (slug, version)).fetchone()
    if not row:
        raise NoAccess
    suffix, tender, vid, size, digests, generations, state, own = row
    if index >= len(digests):
        raise NoAccess
    part = Part(suffix, tender, vid, index, min(CHUNK, size - index * CHUNK), digests[index])
    if data is None:
        if state != "sealed":
            raise NoAccess
        return objects.read(part, generations[index])
    if not own:
        raise NoAccess
    if state != "open" or index != len(generations):
        raise Refused(409, "upload state changed")
    part.check(data, 400)
    generation = objects.write(part, data)
    record(db, slug, "accept", vid, index, generation)


def seal(db: Connection, objects: Objects, slug: str, body):
    upload = status(db, slug)
    if not isinstance(body, dict) or body.get("versions") != [f["version"] for f in upload["files"]]:
        raise Refused(409, "file versions changed")
    if upload["state"] == "sealed":
        return
    if any(f["accepted"] != len(f["digests"]) for f in upload["files"]):
        raise Refused(409, "upload incomplete")
    verified = {}
    for suffix, tender, vid, size, digests, generations in db.execute("""
        SELECT u.suffix, u.tender, v.id, v.size, v.digests, v.generations
        FROM uploads u JOIN file_versions v USING (firm, tender) WHERE u.tender = %s
    """, (slug,)):
        digest = hashlib.sha256()
        for i, generation in enumerate(generations):
            # A fresh snapshot between reads lets cancellation and revocation commit
            # during storage I/O. Only record_upload locks the final transition.
            row = db.execute("""
                SELECT u.state FROM uploads u JOIN assignments a USING (firm, tender, person)
                WHERE u.tender = %s AND u.person = actor() AND a.role = 'owner'
                    AND (u.state = 'sealed' OR u.expires > clock_timestamp())
            """, (tender,)).fetchone()
            if not row:
                raise NoAccess
            if row[0] == "sealed":
                return
            if row[0] != "open":
                raise Refused(409, "upload state changed")
            part = Part(suffix, tender, vid, i, min(CHUNK, size - i * CHUNK), digests[i])
            digest.update(objects.read(part, generation))
        verified[str(vid)] = digest.hexdigest()
    record(db, slug, "sealed", verified=verified)
