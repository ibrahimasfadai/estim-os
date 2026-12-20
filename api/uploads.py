"""One private submission per new tender. The API never accepts an object name or bucket from a caller."""
import re
from uuid import UUID

from psycopg import Connection, errors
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
    uploads = [{"tender": str(t), "firm": str(f), "name": n, "state": state, "run_id": run}
               for t, f, n, state, run in db.execute("""
        SELECT u.tender, u.firm, t.name, coalesce(j.state,u.state), j.id::text
        FROM uploads u JOIN tenders t ON t.id = u.tender LEFT JOIN job_status j ON j.tender = u.tender
        WHERE u.person = actor()
        AND (j.id IS NOT NULL OR u.state = 'sealed' OR (u.state = 'open' AND u.expires > now()))
        ORDER BY u.expires DESC
    """)]
    return {"firms": firms, "uploads": uploads}


def status(db: Connection, slug: str, objects: Objects | None = None) -> dict:
    row = db.execute("""
        SELECT u.firm, t.name, coalesce(j.state,u.state), u.suffix, j.id::text
        FROM uploads u JOIN tenders t ON t.id = u.tender LEFT JOIN job_status j ON j.tender = u.tender
        WHERE u.tender = %s AND u.person = actor()
        AND (j.id IS NOT NULL OR u.state = 'sealed' OR (u.state = 'open' AND u.expires > now()))
    """, (slug,)).fetchone()
    if not row:
        raise NoAccess
    firm, name, state, suffix, run = row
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
                    if not db.execute("""
                        SELECT 1 FROM uploads WHERE tender = %s AND person = actor() AND state = 'open'
                            AND expires > clock_timestamp()
                    """, (slug,)).fetchone():
                        raise NoAccess
                    objects.read(part, generation)
                    record(db, slug, "accept", part.version, index, generation)
                    f["accepted"] += 1
                break
    return {"tender": slug, "firm": str(firm), "name": name, "state": state, "run_id": run, "files": files}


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


def record(db: Connection, slug: str, operation: str, version=None, number=None, generation=None):
    row = db.execute("SELECT record_upload(%s,%s,%s,%s,%s)",
                     (slug, operation, version, number, generation)).fetchone()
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
        WHERE u.tender = %s AND v.id::text = %s
        AND (u.state = 'sealed' OR (u.state IN ('open','pending_verification') AND u.expires > now()))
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


def submit(db: Connection, slug: str, body) -> dict:
    versions = body.get("versions") if isinstance(body, dict) and set(body) == {"versions"} else None
    if not isinstance(versions, list) or not versions or any(not isinstance(v, str) for v in versions):
        raise Refused(409, "file versions changed")
    try:
        ids = [UUID(v) for v in versions]
        if versions != list(map(str, ids)):
            raise ValueError
        row = db.execute("SELECT submit_job(%s,%s)", (slug, ids)).fetchone()
    except (ValueError, errors.RaiseException):
        raise Refused(409, "incomplete or changed upload") from None
    if not row or not row[0]:
        raise NoAccess
    return job(db, slug, str(row[0]))


def job(db: Connection, slug: str, run_id: str, version: str | None = None, inspect=False) -> dict:
    # Counts and snapshot are from a single statement, even as the next group lands.
    row = db.execute("""
        SELECT jsonb_build_object(
            'state', state, 'reason', reason, 'running', running, 'steps', steps, 'own', own,
            'verified_bytes', verified_bytes, 'verified_files', verified_files,
            'total_bytes', total_bytes, 'total_files', total_files,
            'processed', coalesce((preview->>'processed')::int, 0),
            'total', coalesce((preview->>'total')::int, (SELECT sum((f->>'pages')::int)
                FROM jsonb_array_elements(files) f)),
            'requirements', coalesce(jsonb_array_length(preview->'rows'), 0),
            'tallies', coalesce(jsonb_array_length(preview->'tallies'), 0),
            'timeline', jsonb_build_object(
                'now', statement_timestamp(), 'submitted', submitted, 'sealed', sealed, 'progress', progress,
                'finished', finished, 'refusal', refusal, 'expired', expired,
                'queue_seconds', floor(extract(epoch FROM statement_timestamp()-waiting_since)),
                'first_source_ms', round(1000 * extract(epoch FROM first_source-submitted)),
                'attempts', coalesce((SELECT jsonb_agg(jsonb_build_object(
                    'phase', a.phase, 'started', a.started, 'heartbeat', a.heartbeat,
                    'ended', a.ended, 'outcome', coalesce(a.outcome, CASE WHEN expired THEN 'expired' END),
                    'wait_seconds', floor(extract(epoch FROM a.started-a.queued))
                ) ORDER BY a.started) FROM job_attempts a WHERE a.job=job_status.id), '[]')
            )
        ), CASE WHEN %s::text IS NOT NULL THEN files END, failure, draft,
        CASE WHEN %s::text IS NULL THEN NULL WHEN preview->>'version' = %s THEN preview->'version'
            ELSE preview END, operator_report(id, %s)
        FROM job_status WHERE tender = %s AND id::text = %s
    """, (version, version, version, inspect, slug, run_id)).fetchone()
    if not row:
        raise Refused(404, "no such reading")
    result = {"tender": slug, "run_id": run_id, **row[0]}
    if inspect and row[5]:
        result["operations"] = row[5]
    elif row[5]:
        result["operator"] = row[5]["enabled"]
    if version is not None:
        result.update(files=row[1], failure=row[2], draft=row[3])
        if row[4]:
            result["preview"] = row[4]
    return result


def page(db: Connection, slug: str, run_id: str, query: dict) -> bytes:
    if set(query) != {"attempt", "d", "p"} or any(len(v) != 1 for v in query.values()):
        raise NoAccess
    doc, page_number = query["d"][0], query["p"][0]
    if not doc.isalnum() or not page_number.isdecimal():
        raise NoAccess
    row = db.execute("""
        SELECT p.image FROM reading_pages p JOIN jobs j ON j.id = p.job AND j.firm = p.firm
        WHERE j.tender = %s AND j.id::text = %s AND p.attempt::text = %s AND p.path = %s
        AND EXISTS (SELECT FROM jsonb_array_elements(j.preview->'rows' || coalesce(j.preview->'tallies','[]')) r,
                    jsonb_array_elements(r->'refs') ref WHERE ref->>'d' = %s AND ref->>'p' = %s)
    """, (slug, run_id, query["attempt"][0], f"{doc}-{page_number}.webp", doc, page_number)).fetchone()
    if not row:
        raise NoAccess
    return row[0]


def cancel(db: Connection, slug: str, run_id: str):
    row = db.execute("SELECT cancel_job(%s,%s)", (slug, run_id)).fetchone()
    if not row or not row[0]:
        raise Refused(409, "no active reading")
