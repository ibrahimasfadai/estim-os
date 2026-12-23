"""One private schema shared by the API instances. Each request borrows a connection for one transaction."""
import secrets
from contextlib import contextmanager
from datetime import date
from uuid import UUID

from psycopg import Connection, DataError, errors
from psycopg_pool import ConnectionPool

from api import reading
from api.identity import SESSION_TTL, WINDOW, NoAccess, Release, Throttled, digest


def person(email: str, account: UUID, session: UUID) -> dict:
    return {"email": email, "id": str(account), "session": str(session)}


class Database:
    def __init__(self, url: str, size: int = 8):
        self.pool = ConnectionPool(url, min_size=1, max_size=size, timeout=5, open=False,
                                   kwargs={"options": "-c search_path=pg_catalog,estim"})
        try:
            self.pool.open(wait=True, timeout=5)
            with self.pool.connection() as db:
                if not db.execute("""
                    SELECT 1 FROM pg_roles WHERE rolname = current_user AND NOT rolsuper AND NOT rolbypassrls
                    AND pg_has_role('estim_app', 'USAGE') AND NOT has_schema_privilege('estim', 'CREATE')
                    AND NOT EXISTS (SELECT FROM pg_class WHERE relnamespace = 'estim'::regnamespace AND relkind = 'r'
                        AND has_any_column_privilege(oid, 'SELECT') AND NOT row_security_active(oid))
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
            yield Tenders(db)


def bid(body) -> tuple:
    """A bid status from the app as bid_status takes it: the status, then the amount in whole kronor, the day, the
    reason and the note, each null when left out. The schema refuses what the status does not take."""
    if not (isinstance(body, dict) and body.keys() <= {"status", "amount", "day", "reason", "note"}
            and isinstance(body.get("status"), str)):
        raise reading.Refused(400, "expected a JSON object with status")
    amount, day, reason, note = body.get("amount"), body.get("day"), body.get("reason"), body.get("note")
    try:
        if not (amount is None or type(amount) is int) or not all(
                v is None or isinstance(v, str) for v in (day, reason, note)):
            raise ValueError
        return body["status"], amount, None if day is None else date.fromisoformat(day), reason, note
    except ValueError:
        raise reading.Refused(400, "amount is whole kronor, day an ISO date, reason and note text") from None


class Tenders:
    def __init__(self, db: Connection):
        self.db = db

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
        return [{"id": str(firm), "name": name, "role": role, "upload": upload} for firm, name, role, upload in
                self.db.execute("""
            SELECT firm, name, role, firm IN (SELECT firm FROM firm_buckets)
            FROM memberships JOIN firms ON id = firm ORDER BY firm
        """)]

    def require(self, slug: str, method: str) -> None:
        """Refuse a tender the caller is not assigned to and a method their role on it does not take. One not marked as
        managed has no files or reading in this database, and no caller gets it."""
        row = self.db.execute("""
            SELECT a.role FROM assignments a JOIN tenders t ON t.id = a.tender
            WHERE a.tender::text = %s AND t.managed
        """, (slug,)).fetchone()
        allowed = {"viewer": {"GET"}, "editor": {"GET", "POST"}, "owner": {"GET", "POST", "PUT", "DELETE"}}
        if not row or method not in allowed[row[0]]:
            raise NoAccess

    def listed(self) -> list[dict]:
        out = []
        read = self.db.execute("""
            SELECT t.id::text, t.firm::text, coalesce(nullif(btrim(r.bundle->'meta'->>'name'), ''), t.name),
                   a.role, j.id::text, j.submitted, j.state, j.reason, j.running,
                   j.state = 'completed' AND coalesce(r.bundle ? 'qualityReview', false),
                   r.bundle->'meta'->>'client', r.bundle->'meta'->>'place', r.bundle->'meta'->>'deadline', b.bid
            FROM tenders t JOIN assignments a ON a.firm = t.firm AND a.tender = t.id
            JOIN job_status j ON j.tender = t.id
            LEFT JOIN reading_results r ON r.firm = t.firm AND r.job = j.id
            -- The bid status standing on the tender, null when none was set (schema.sql, bid_status).
            LEFT JOIN LATERAL (
                SELECT jsonb_build_object('status', s.status, 'amount', s.amount, 'day', s.day, 'reason', s.reason,
                                          'note', s.note)
                FROM bid_status s WHERE s.firm = t.firm AND s.tender = t.id ORDER BY s.seq DESC LIMIT 1) b(bid) ON true
        """)
        for slug, firm, name, role, run, at, state, reason, running, done, client, place, deadline, bid in read:
            row = {"id": slug, "firm": firm, "name": name, "role": role, "removable": role == "owner", "run_id": run,
                   "addedAt": at.isoformat(), "bid": bid}
            if done:
                # A finished reading opens from its stored result (review.delivered).
                out.append({**row, "managed": True, "client": client or "", "place": place or "",
                            "deadline": deadline or ""})
            else:
                out.append({**row, "reading": {"job": state, "reason": reason, "running": running, "end": None}})
        out += [{"id": slug, "firm": firm, "name": name, "role": role, "removable": role == "owner", "run_id": None,
                 "addedAt": at.isoformat(), "upload": "open"}
                for slug, firm, name, role, at in self.db.execute("""
            SELECT t.id::text, t.firm::text, t.name, a.role, u.expires - interval '24 hours'
            FROM uploads u JOIN tenders t ON t.id = u.tender
            JOIN assignments a ON a.firm = u.firm AND a.tender = u.tender AND a.person = u.person
            WHERE u.person = actor() AND u.state = 'open' AND u.expires > now()
        """)]
        return sorted(out, key=lambda p: p["addedAt"], reverse=True)

    def set_bid(self, slug: str, body) -> dict:
        """Set the bid status of a tender assigned to the caller as its editor or owner, and return it as the list
        gives it."""
        try:
            row = self.db.execute("""
                INSERT INTO bid_status (firm, tender, status, amount, day, reason, note, author)
                SELECT firm, id, %s, %s, %s, %s, %s, actor() FROM tenders WHERE id::text = %s
                RETURNING jsonb_build_object('status', status, 'amount', amount, 'day', day, 'reason', reason,
                                             'note', note)
            """, (*bid(body), slug)).fetchone()
        except (errors.CheckViolation, DataError):    # DataError: a value the column cannot hold, as past bigint
            raise reading.Refused(400, "no such status, or a field the status does not take") from None
        except errors.InsufficientPrivilege:
            raise NoAccess from None
        if not row:
            raise NoAccess
        return row[0]
