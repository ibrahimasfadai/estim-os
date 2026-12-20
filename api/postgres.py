"""One private schema shared by the API instances. Each request borrows a connection for one transaction."""
import secrets
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID

from psycopg import Connection
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from api import reading
from api.identity import SESSION_TTL, WINDOW, NoAccess, Release, Throttled, digest
from api.store import COLS, Stale, load, parse, snapshot


def person(email: str, account: UUID, session: UUID) -> dict:
    return {"email": email, "id": str(account), "session": str(session)}


class Database:
    def __init__(self, url: str, runs: Path, size: int = 8):
        self.runs = runs
        self.pool = ConnectionPool(url, min_size=1, max_size=size, timeout=5, open=False,
                                   kwargs={"options": "-c search_path=pg_catalog,estim"})
        try:
            self.pool.open(wait=True, timeout=5)
            with self.pool.connection() as db:
                if not db.execute("""
                    SELECT 1 FROM pg_roles WHERE rolname = current_user AND NOT rolsuper AND NOT rolbypassrls
                    AND pg_has_role('estim_app', 'USAGE') AND NOT has_schema_privilege('estim', 'CREATE')
                    AND row_security_active('estim.tenders') AND row_security_active('estim.changes')
                    AND row_security_active('estim.reading_pages') AND row_security_active('estim.reading_results')
                    AND row_security_active('estim.review_events')
                    AND row_security_active('estim.jobs') AND NOT pg_has_role('estim_worker', 'USAGE')
                    AND row_security_active('estim.uploads') AND row_security_active('estim.file_versions')
                    AND row_security_active('estim.assignments') AND row_security_active('estim.memberships')
                """).fetchone():
                    raise ValueError("the API needs a non-owner role with row security")
        except BaseException:
            self.pool.close()
            raise

    def reserve(self, source: str, target: str, per_source: int, per_target: int) -> Release:
        with self.pool.connection() as db:
            row = db.execute("SELECT reserve_attempt(%s,%s,%s,%s,%s)",
                             (source, target, per_source, per_target, WINDOW)).fetchone()
            if not row or not row[0]:
                raise Throttled
            ticket = row[0]

        def release(success: bool):
            with self.pool.connection() as db:
                db.execute("SELECT release_attempt(%s,%s,%s)", (source, ticket, success))

        return release

    def issue(self, key: str, project: str, account: dict, invitation: str | None) -> dict:
        if account.get("emailVerified") is not True:
            raise NoAccess
        email = account["email"].lower()
        with self.pool.connection() as db:
            row = db.execute("SELECT * FROM start_login(%s,%s,%s,%s,%s,%s,%s)", (
                project, account["localId"], email, int(account.get("validSince") or 0),
                digest(invitation) if invitation is not None else None, key, SESSION_TTL)).fetchone()
            if not row:
                raise NoAccess
            return person(email, *row)

    def lookup(self, key: str, project: str) -> tuple | None:
        with self.pool.connection() as db:
            row = db.execute("SELECT * FROM session_info(%s,%s)", (key, project)).fetchone()
            if row:
                uid, email, since, checked, account, session = row
                return uid, email, since, checked, person(email, account, session)
        return None

    def confirm(self, key: str) -> None:
        with self.pool.connection() as db:
            db.execute("SELECT confirm_login(%s)", (key,))

    def delete(self, key: str) -> None:
        with self.pool.connection() as db:
            db.execute("SELECT end_login(%s)", (key,))

    @contextmanager
    def request(self, token: str):
        with self.pool.connection() as db:
            db.execute("SELECT set_config('estim.session', %s, true)", (digest(token),))
            yield Tenders(db, self.runs)


LOG = """SELECT id::text, tender::text, run_id, at, kind, key, value, who, post FROM changes"""


def change(row: tuple) -> dict:
    return dict(zip(COLS, (*row[:3], row[3].isoformat(timespec="milliseconds"), *row[4:]), strict=True))


class Tenders:
    def __init__(self, db: Connection, runs: Path):
        self.db, self.runs = db, runs

    def active(self) -> bool:
        return bool(self.db.execute("SELECT 1 WHERE actor() IS NOT NULL").fetchone())

    def require_admin(self, firm: str) -> None:
        # Row security limits this query to the caller's own memberships.
        query = "SELECT 1 FROM memberships WHERE firm::text = %s AND role = 'admin'"
        if not self.db.execute(query, (firm,)).fetchone():
            raise NoAccess

    def invite(self, firm: UUID, project: str, uid: str) -> str:
        code = secrets.token_urlsafe(32)
        row = self.db.execute("SELECT invite(%s,%s,%s,%s)", (firm, project, uid, digest(code))).fetchone()
        if not row or not row[0]:
            self.require_admin(str(firm))
            raise reading.Refused(409, "already a member")
        return code

    def revoke(self, firm: UUID, project: str, uid: str):
        row = self.db.execute("SELECT revoke_member(%s,%s,%s)", (firm, project, uid)).fetchone()
        if not row or not row[0]:
            raise NoAccess

    def assign(self, slug: str, project: str, uid: str, role: str | None):
        row = self.db.execute("SELECT assign(%s,%s,%s,%s)", (slug, project, uid, role)).fetchone()
        if not row or not row[0]:
            raise NoAccess

    def member_of(self) -> list:
        return [{"id": str(firm), "name": name, "role": role} for firm, name, role in self.db.execute(
            "SELECT firm, name, role FROM memberships JOIN firms ON id = firm ORDER BY firm")]

    def require(self, slug: str, method: str) -> bool:
        """Authorize and select the source of truth in one snapshot, even before a job becomes visible."""
        row = self.db.execute("""
            SELECT a.role, t.managed FROM assignments a JOIN tenders t ON t.id = a.tender
            WHERE a.tender::text = %s
        """, (slug,)).fetchone()
        allowed = {"viewer": {"GET"}, "editor": {"GET", "POST"}, "owner": {"GET", "POST", "PUT", "DELETE"}}
        if not row or method not in allowed[row[0]] or (not row[1] and (self.runs / slug).is_symlink()):
            raise NoAccess
        return row[1]

    def pinned(self, slug: str) -> str | None:
        row = self.db.execute("SELECT run_id FROM tenders WHERE id::text = %s AND NOT managed", (slug,)).fetchone()
        if row and row[0] and reading.linked_run(self.runs / slug / row[0]):
            raise NoAccess
        return row[0] if row else None

    def listed(self, projects: Path) -> list[dict]:
        out = [{"id": slug, "firm": firm, "name": name, "role": role, "removable": False, "run_id": run,
                "addedAt": at.isoformat(), "reading": {"job": state, "reason": reason, "running": running, "end": None}}
               for slug, firm, name, role, run, at, state, reason, running in self.db.execute("""
            SELECT t.id::text, t.firm::text, t.name, a.role, j.id::text, j.submitted, j.state, j.reason, j.running
            FROM tenders t JOIN assignments a ON a.firm = t.firm AND a.tender = t.id
            JOIN job_status j ON j.tender = t.id WHERE t.managed
        """)]
        rows = self.db.execute("""
            SELECT t.id::text, t.firm::text, t.name, t.run_id, a.role,
                   (SELECT count(*) FROM changes c WHERE c.tender = t.id AND c.run_id = t.run_id)
            FROM tenders t JOIN assignments a ON a.firm = t.firm AND a.tender = t.id
            WHERE NOT t.managed ORDER BY t.id
        """)
        for slug, firm, name, run, role, count in rows:
            folder = self.runs / slug
            if folder.is_symlink() or (run and reading.linked_run(folder / run)):
                continue
            info = {"id": slug, "firm": firm, "name": name, "role": role, "removable": False}
            if run:
                d = folder / run
                meta, report = load(d / "bundle.json")["meta"], load(d / "report.json")
                out.append({**info, "run_id": run, "addedAt": meta["addedAt"], "posts": report["posts"],
                            "hours": report["hours"], "changes": count})
            elif pending := reading.pending(folder, projects, private_name=name):
                out.append({**pending, **info})
        return sorted(out, key=lambda p: p["addedAt"], reverse=True)

    def changes(self, slug: str | None = None, run_id: str | None = None) -> list[dict]:
        return [change(r) for r in self.db.execute(
            LOG + " WHERE (%s::text IS NULL OR tender::text = %s) AND (%s::text IS NULL OR run_id = %s) ORDER BY seq",
            (slug, slug, run_id, run_id))]

    def add(self, slug: str, run: str, body, who: str) -> tuple[dict, bool]:
        edit = parse(body)
        key = (slug, edit["id"])
        query = LOG + " WHERE tender::text = %s AND id = %s"
        if old := self.db.execute(query, key).fetchone():
            return change(old), False
        if edit["run_id"] != run:
            raise Stale(run)
        post = snapshot(self.runs, slug, run, edit)
        created = self.db.execute("""
            INSERT INTO changes (firm, tender, id, run_id, kind, key, value, author, who, post)
            SELECT firm, id, %s, %s, %s, %s, %s, actor(), %s, %s FROM tenders WHERE id::text = %s AND run_id = %s
            ON CONFLICT DO NOTHING
        """, (edit["id"], run, edit["kind"], edit["key"], Jsonb(edit["value"]), who, Jsonb(post), slug, run))
        if row := self.db.execute(query, key).fetchone():
            return change(row), created.rowcount == 1
        raise NoAccess
