"""Offline recovery for frozen local copies. Restore data, recheck authority and hold all unfinished work."""
import hashlib
import json
from contextlib import nullcontext
from pathlib import Path
from time import time
from typing import LiteralString

from psycopg import Connection, sql

from api import backup, migration, review
from api.backup import ACCESS, GLOBAL, PROJECT, freeze, require, sequence
from api.uploads import CHUNK

# Strip authority and leases even from the portable copy. A stopped reconciliation job can normally requeue.
HOLD: dict[tuple[str, str], LiteralString] = {
    ("uploads", "state"): "CASE WHEN state='sealed' THEN state ELSE 'cancelled' END",
    ("jobs", "recovered"): "true",
    ("jobs", "state"): "CASE WHEN state='completed' THEN state ELSE 'stopped' END",
    ("jobs", "reason"): "CASE WHEN state='completed' THEN reason ELSE 'recovery_hold' END",
    ("jobs", "worker"): "NULL::name", ("jobs", "lease_until"): "NULL::timestamptz", ("jobs", "dispatching"): "false",
}


def columns(db: Connection, table: str) -> list:
    return [name for name, in db.execute("""
        SELECT attname FROM pg_attribute WHERE attrelid=%s::regclass
        AND attnum>0 AND NOT attisdropped AND attgenerated='' ORDER BY attnum
    """, (table,))]


def dump(db: Connection, root: Path | None, tender: str | None = None) -> dict:
    """Binary COPY preserves exact numerics, JSON nulls, images and arrays. Hash the ordered rows again on readback."""
    result = {}
    if root:
        root.mkdir()
    for table, order in (GLOBAL if tender is None else PROJECT).items():
        fields = [sql.SQL(HOLD[table, c]) if (table, c) in HOLD else sql.Identifier(c) for c in columns(db, table)]
        where = sql.SQL("")
        if tender:
            key = "id" if table == "tenders" else "tender"
            if table in ("job_attempts", "reading_pages", "reading_cuts", "provider_steps",
                         "reading_results", "review_events"):
                where = sql.SQL("WHERE job IN (SELECT id FROM jobs WHERE tender={})").format(sql.Literal(tender))
            else:
                where = sql.SQL("WHERE {}={}").format(sql.Identifier(key), sql.Literal(tender))
        query = sql.SQL("COPY (SELECT {} FROM {} {} ORDER BY {}) TO STDOUT (FORMAT BINARY)").format(
            sql.SQL(",").join(fields), sql.Identifier(table), where,
            sql.SQL(",").join(map(sql.Identifier, order.split(","))))
        sha = hashlib.sha256()
        with (root / table).open("xb") if root else nullcontext() as out, db.cursor().copy(query) as rows:
            for chunk in rows:
                sha.update(chunk)
                if out:
                    out.write(chunk)
        result[table] = sha.hexdigest()
    return result


def load(db: Connection, folder: Path, tables: dict):
    for table in tables:
        query = sql.SQL("COPY {} ({}) FROM STDIN (FORMAT BINARY)").format(
            sql.Identifier(table), sql.SQL(",").join(map(sql.Identifier, columns(db, table))))
        with (folder / table).open("rb") as src, db.cursor().copy(query) as rows:
            while chunk := src.read(1 << 20):
                rows.write(chunk)


def access(db: Connection):
    return {table: [list(map(str, row)) for row in db.execute(
        sql.SQL("SELECT * FROM {} ORDER BY 1,2,3").format(sql.Identifier(table)))] for table in ACCESS}


def exclusions(db: Connection):
    return [row for row, in db.execute("SELECT to_jsonb(e) FROM recovery_exclusions e ORDER BY tender")]


def bindings(db: Connection, sealed: dict | None = None) -> dict:
    """A purge may remove either parent. Reconcile all surviving claims before filtering by tender."""
    known = sealed or {"firms": {}, "versions": {}}
    for firm, tender, version in db.execute("""
        SELECT firm,id,NULL::uuid FROM tenders
        UNION ALL SELECT firm,tender,id FROM file_versions
        UNION ALL SELECT j.firm,j.tender,(v->>'id')::uuid FROM jobs j, jsonb_array_elements(j.inputs) v
        UNION ALL SELECT firm,tender,version FROM recovery_exclusions
    """):
        require(known["firms"].setdefault(str(tender), str(firm)) == str(firm)
                and (version is None or known["versions"].setdefault(str(version), str(tender)) == str(tender)),
                "reconcile deletion firm, tender and version")
    return known


def retained(db: Connection) -> dict:
    return dict(db.execute("""SELECT id::text,firm::text FROM tenders t
        WHERE NOT EXISTS (SELECT FROM recovery_exclusions e WHERE e.tender=t.id) ORDER BY id""").fetchall())


def content(db: Connection, source: Path, dest: Path, tender: str) -> int:
    """Copy only retained manifests. A part is identified by its bucket, tender, version, position AND generation."""
    row = db.execute("SELECT managed,imported FROM tenders WHERE id=%s", (tender,)).fetchone()
    assert row
    if not row[0]:
        legacy = db.execute("SELECT inventory FROM legacy_imports WHERE tender=%s", (tender,)).fetchone()
        require(row[1] and legacy, "inventory legacy runs before backup")
        assert legacy
        for kind in ("projects", "runs"):
            folder = Path(kind) / tender
            require(not (source / kind).is_symlink(), "check legacy path")
            tree = backup.files(source / folder)
            require(tree == legacy[0]["files"][kind], "recover changed legacy content")
            for path, sha in tree.items():
                backup.transfer(source / folder / path, dest / folder / path, sha)
        return sum(len(r["versions"]) for r in legacy[0]["runs"].values())

    versions = db.execute("""
        SELECT u.suffix,v.id,v.size,v.sha256,v.digests,v.generations,u.state,j.verified->>v.id::text
        FROM uploads u JOIN file_versions v USING(firm,tender) LEFT JOIN jobs j USING(firm,tender)
        WHERE tender=%s
    """, (tender,)).fetchall()
    require(versions, "recover upload manifest")
    for suffix, version, size, sha, digests, generations, state, verified in versions:
        require(state != "sealed" or (sha and len(digests) == len(generations)), "recover sealed version")
        whole = hashlib.sha256()
        for i, generation in enumerate(generations):
            require(generation > 0, "recover object generation")
            rel = Path("objects") / suffix / "originals" / tender / str(version) / str(i) / str(generation)
            path = source / rel
            require(path.resolve() == source.resolve() / rel and path.is_file()
                    and path.stat().st_size == min(CHUNK, size - i * CHUNK), "recover missing object generation")
            backup.transfer(path, dest / rel, digests[i])
            whole.update((dest / rel).read_bytes())
        require(all(v is None or v == whole.hexdigest() for v in (sha, verified)), "recover whole file digest")
    return len(versions)


def verify(db: Connection, tender: str, root: Path):
    """Check cross-table invariants which a valid dump of a damaged source would otherwise preserve."""
    legacy = db.execute("""SELECT l.slug,t.run_id,l.firm,l.inventory FROM legacy_imports l
        JOIN tenders t ON t.id=l.tender WHERE l.tender=%s AND t.imported""", (tender,)).fetchone()
    if legacy:
        edits = [dict(kind=k, key=f, value=v, run_id=r, post=p) for k, f, v, r, p in db.execute(
            "SELECT kind,key,value,run_id,post FROM changes WHERE tender=%s ORDER BY seq", (tender,))]
        slug, pin, firm, audit = legacy
        history = migration.results(root, tender, slug, edits, pin)
        # New edits can legitimately change the total since import.
        require(history.keys() == audit["runs"].keys() and all(
            record == {**audit["runs"][run], "edited": record["edited"]} for run, record in history.items()),
            "reconcile imported history")
        migration.screen(db, root, firm, tender, audit)
        return history
    require(not db.execute("""SELECT 1 FROM uploads u LEFT JOIN jobs j USING(firm,tender)
        WHERE u.tender=%s AND u.state IN ('sealed','pending_verification') AND j.id IS NULL""", (tender,)).fetchone(),
            "recover submitted job")
    require(not db.execute("""
        SELECT 1 FROM jobs j JOIN uploads u USING(firm,tender)
        LEFT JOIN reading_results r ON r.job=j.id
        WHERE j.tender=%s AND (
            j.inputs IS DISTINCT FROM upload_inputs(j.tender)
            OR (u.state='sealed' AND EXISTS (SELECT FROM file_versions v WHERE v.tender=j.tender
                AND v.sha256 IS DISTINCT FROM j.verified->>v.id::text))
            OR j.verified_files <> (SELECT count(*) FROM jsonb_object_keys(j.verified))
            OR j.verified_bytes <> (SELECT coalesce(sum(size),0) FROM file_versions v
                                    WHERE v.tender=j.tender AND j.verified ? v.id::text)
            OR (j.state='completed') <> (r.job IS NOT NULL)
            OR (r.job IS NOT NULL AND (u.state<>'sealed' OR j.attempt IS DISTINCT FROM r.attempt OR
                r.fingerprint IS DISTINCT FROM review_fingerprint(j.tender,r.bundle,r.sources,j.files)))
            OR (r.job IS NOT NULL AND NOT provider_complete(j.id))
            OR EXISTS (SELECT FROM provider_steps p WHERE p.job=j.id AND
                p.answer_sha256 IS DISTINCT FROM sha256(p.answer))
            OR j.steps <> (SELECT count(*) FROM provider_steps p WHERE p.job=j.id AND p.answer IS NOT NULL)
        )
    """, (tender,)).fetchone(), "reconcile inputs, receipts and published result")
    for run, ticket, preview, sources, name, bundle, files, fingerprint in db.execute("""
        SELECT j.id,j.attempt,j.preview,r.sources,t.name,r.bundle,j.files,r.fingerprint FROM jobs j
        JOIN tenders t ON t.id=j.tender LEFT JOIN reading_results r ON r.job=j.id
        WHERE j.tender=%s
    """, (tender,)):
        pages = dict(db.execute("SELECT path,encode(digest,'hex') FROM reading_pages WHERE job=%s AND attempt=%s",
                                (run, ticket)).fetchall())
        if preview:
            require(all(f"{ref['d']}-{ref['p']}.webp" in pages
                        for row in preview["rows"] + preview.get("tallies", []) for ref in row["refs"]),
                    "recover preview evidence")
        if sources is not None:
            cited = {f"{ref['d']}-{ref['p']}.webp" for ref in sources["refs"]}
            require(cited == sources["pages"].keys() and all(pages.get(p) == sources["pages"][p] for p in cited),
                    "recover cited evidence")
            require(bundle["meta"]["id"] == tender and "qualityReview" in bundle, "review managed result")
            history = review.events(db, str(run))
            args = str(run), name, str(ticket), bundle, sources, files, fingerprint
            result = review.replay(*args, [])
            for i, event in enumerate(history, 1):
                require(event["seq"] == i and event["revision"] == result["revision"], "reconcile approval history")
                if event["nr"] is None:
                    require(not result["blocked"], "review blocked approval")
                else:
                    require(any(p["nr"] == event["nr"] and p["q"] == event["before"] for p in result["posts"]),
                            "reconcile correction history")
                result = review.replay(*args, history[:i])
            return {k: result[k] for k in ("revision", "approved", "hours", "number")}


def capture(db: Connection, data: Path, archive: Path) -> dict:
    with db.transaction(), backup.isolated(archive) as stage:
        freeze(db)
        known = bindings(db)
        projects = retained(db)
        rows = {"global": dump(db, stage / "global")}
        versions, reviews = 0, {}
        for tender in projects:
            versions += content(db, data, stage, tender)
            reviews[tender] = verify(db, tender, stage)
            rows[tender] = dump(db, stage / tender, tender)
        states = dict(db.execute("""SELECT j.tender::text,jsonb_build_object('state',j.state,'reason',j.reason,
            'dispatching',j.dispatching,'upload',u.state) FROM jobs j JOIN uploads u USING (firm,tender)
            WHERE NOT EXISTS (SELECT FROM recovery_exclusions e WHERE e.tender=j.tender)""").fetchall())
        info = dict(format=2, bindings=known, created=time(), projects=projects, access=access(db), rows=rows,
                    reviews=reviews,
                    states=states, exclusions=exclusions(db), timezone=db.info.parameter_status("TimeZone"))
        (stage / "index.json").write_text(json.dumps(info, sort_keys=True))
        inventory = backup.files(stage)
        for key, tables in rows.items():
            require(all(inventory[f"{key}/{name}"] == sha for name, sha in tables.items()), "repeat failed backup")
        return dict(projects=len(projects), versions=versions, digest=backup.digest(inventory))


def checked(archive: Path, digest: str) -> dict:
    require(backup.digest(backup.files(archive)) == digest, "replace damaged backup")
    info = json.loads((archive / "index.json").read_text())
    require(info["format"] == 2, "repeat backup with version bindings")
    return info


def restore(current: Connection, db: Connection, archive: Path, digest: str, output: Path) -> dict:
    """A current frozen authority is mandatory, including for rollback. Never copy a deleted project's rows or files."""
    require(not output.resolve().is_relative_to(archive.resolve()), "keep the backup separate")
    with current.transaction(), db.transaction(), backup.isolated(output) as stage:
        freeze(current)
        freeze(db, target=True)
        info = checked(archive, digest)
        require(info["timezone"] == db.info.parameter_status("TimeZone") == current.info.parameter_status("TimeZone"),
                "match the review database time zone")
        exclusions_now = exclusions(current)
        require(all(e in exclusions_now for e in info["exclusions"]), "recover missing deletion records")
        bindings(current, info["bindings"])
        projects = retained(current)
        excluded = current.execute("SELECT * FROM recovery_exclusions").fetchall()
        denied = {str(t) for _, t, _, _ in excluded}
        require(projects == {t: f for t, f in info["projects"].items() if t not in denied},
                "reconcile new projects or missing deletion records")
        (stage / "runs").mkdir()
        (stage / "projects").mkdir()
        load(db, archive / "global", GLOBAL)
        require(info["rows"]["global"] == dump(current, None) == dump(db, None), "reconcile identities or firms")
        for row in excluded:
            db.execute("INSERT INTO recovery_exclusions VALUES (%s,%s,%s,%s)", row)
        versions = 0
        for tender in projects:
            require(info["rows"][tender] == dump(current, None, tender), "reconcile newer edits, versions or charges")
            load(db, archive / tender, PROJECT)
            require(info["rows"][tender] == dump(db, None, tender), "reconcile restored rows")
            versions += content(db, archive, stage, tender)
        sequence(db)

        # Only exact rights still in force can survive. No worker, invite, creator or session is restored.
        members = set()
        for table, live in access(current).items():
            for grant in live:
                if grant not in info["access"][table]:
                    continue
                if table == "memberships":
                    members.add((grant[0], grant[1]))
                if table == "memberships" or (grant[1] in projects and (grant[0], grant[2]) in members):
                    db.execute(sql.SQL("INSERT INTO {} VALUES ({})").format(
                        sql.Identifier(table), sql.SQL(",").join(sql.Placeholder() for _ in grant)), grant)
        for tender in projects:
            require(verify(db, tender, stage) == info["reviews"][tender], "reconcile revisions and approvals")
        require(not db.execute("""SELECT 1 FROM jobs WHERE NOT recovered OR state NOT IN ('completed','stopped') OR
            dispatching OR worker IS NOT NULL OR lease_until IS NOT NULL OR reason='reconciliation'""").fetchone(),
            "hold restored jobs")
        return dict(projects=len(projects), versions=versions, excluded=len(info["projects"])-len(projects),
                    held=len(db.execute("SELECT FROM jobs WHERE state='stopped'").fetchall()),
                    cancelled=len(db.execute("SELECT FROM uploads WHERE state='cancelled'").fetchall()),
                    unassigned=len(db.execute("""SELECT FROM tenders t WHERE NOT EXISTS (
                        SELECT FROM assignments WHERE tender=t.id AND role='owner')""").fetchall()),
                    reconcile=len(db.execute("SELECT FROM provider_steps WHERE usd IS NULL OR "
                                             "(status=200 AND answer IS NULL)").fetchall()))
