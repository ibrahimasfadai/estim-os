"""SQLite pilot backups and the shared checks for offline recovery."""
import fcntl
import hashlib
import json
import os
import secrets
import shutil
import sqlite3
import tempfile
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path

from psycopg import Connection, sql

from api.identity import SCHEMA as SESSIONS
from api.store import SCHEMA as CHANGES


class Refused(Exception):
    pass


def stamp() -> str:
    """The UTC time to the microsecond: two backups in one second, the day's and a deploy's, are two files."""
    return datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%f")


@contextmanager
def using(state: Path, alone: bool = False) -> Iterator[None]:
    """Hold state/server.lock as long as the block runs: shared by each server, alone by a restore, so a restore never
    replaces a database a server uses and no server starts during one. Raises Refused when the other holds it."""
    state.mkdir(parents=True, exist_ok=True)
    fd = os.open(state / "server.lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            fcntl.flock(fd, (fcntl.LOCK_EX if alone else fcntl.LOCK_SH) | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Refused(f"a server uses {state}; stop it first" if alone else
                          f"a restore is putting a backup in place in {state}") from None
        yield
    finally:
        os.close(fd)


def counts(db: sqlite3.Connection) -> dict[str, int]:
    tables = [t for (t,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table' "
                                       "AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    return {t: db.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0] for t in tables}


def readonly(path: Path) -> sqlite3.Connection:
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)


def checked_counts(path: Path) -> dict[str, int]:
    try:
        with closing(readonly(path)) as db:
            if (said := db.execute("PRAGMA integrity_check").fetchall()) != [("ok",)]:
                raise Refused(f"{path} is damaged: {said[:3]}")
            return counts(db)
    except sqlite3.DatabaseError as e:
        raise Refused(f"{path} is no database: {e}") from None


def copy(db: Path, to: Path) -> dict[str, int]:
    part = to.with_name(f".{to.name}.{secrets.token_hex(4)}.part")
    try:
        with closing(sqlite3.connect(db, timeout=30)) as src, closing(sqlite3.connect(part)) as dst:
            src.execute("BEGIN")                                 # one read: the counts and the copy see the same rows
            made = counts(src)
            src.backup(dst)
            src.rollback()
            dst.execute("PRAGMA journal_mode = DELETE")          # one file, also when estim.db is in WAL mode
        if (got := checked_counts(part)) != made:
            raise Refused(f"the copy holds {got}, the database {made}")
        try:
            os.link(part, to)
        except FileExistsError:
            raise Refused(f"{to} exists; a backup never writes over another") from None
        return made
    finally:
        part.unlink(missing_ok=True)


def backup(db: Path, folder: Path) -> tuple[Path, dict[str, int]]:
    """A checked copy of db in folder, named by the time it was made, and its row counts. Raises Refused."""
    if not db.is_file():
        raise Refused(f"no database {db}")
    folder.mkdir(parents=True, exist_ok=True)
    to = folder / f"estim-{stamp()}.db"
    return to, copy(db, to)


def restore(db: Path, source: Path) -> tuple[Path | None, dict[str, int]]:
    """Put the backup source in place of db, while no server uses it, and return where the database it replaced is
    kept, beside it under the time, and the counts now. No one stays logged in: sessions are not brought back. A
    project removed after the backup was made stays removed: its line is carried over, and its changes and pin are
    deleted again. Raises Refused."""
    if not {"changes", "pins"} <= checked_counts(source).keys():
        raise Refused(f"{source} is no backup of estim.db")
    with using(db.parent, alone=True):
        kept = None
        if db.is_file():
            kept = db.with_name(f"estim-{stamp()}-replaced.db")
            copy(db, kept)
        with closing(sqlite3.connect(":memory:")) as new, closing(sqlite3.connect(db, timeout=30)) as live, \
                closing(readonly(source)) as src:
            src.backup(new)
            new.executescript(CHANGES + SESSIONS)
            live.executescript(CHANGES)
            had = {tuple(r) for r in new.execute("SELECT slug, at, who FROM removed")}
            since = [r for r in live.execute("SELECT slug, at, who FROM removed ORDER BY at") if tuple(r) not in had]
            with new:
                new.execute("PRAGMA secure_delete = ON")
                new.execute("DELETE FROM logins")
                for slug, at, who in since:
                    new.execute("INSERT INTO removed VALUES (?, ?, ?)", (slug, at, who))
                    new.execute("DELETE FROM changes WHERE slug = ?", (slug,))
                    new.execute("DELETE FROM pins WHERE slug = ?", (slug,))
            new.backup(live)
        return kept, checked_counts(db)


class RecoveryError(Refused):
    """Fixed operator instruction safe to include in a health alert."""


def require(condition, action: str) -> None:
    if not condition:
        raise RecoveryError(action)


def digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def checksum(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def files(root: Path) -> dict[str, str]:
    """Inventory a frozen, private directory. Never follow links, devices or named pipes."""
    result = {}

    def visit(folder):
        require(folder.is_dir() and not folder.is_symlink(), "check source directory")
        for path in folder.iterdir():
            require(not path.is_symlink(), "remove links from fixture")
            if path.is_dir():
                visit(path)
            else:
                require(path.is_file() and path.stat().st_nlink == 1, "check file type")
                result[path.relative_to(root).as_posix()] = checksum(path)
    visit(root)
    return result


def transfer(source: Path, target: Path, expected: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with source.open("rb") as src, target.open("xb") as dst:
        shutil.copyfileobj(src, dst)
    require(checksum(target) == expected, "recover exact file version")


@contextmanager
def isolated(output: Path) -> Iterator[Path]:
    """Publish only a checked tree. Failed transactions and interrupted copies never reuse an old destination."""
    require(not output.exists() and not output.is_symlink(), "choose a fresh output directory")
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp) / "data"
        stage.mkdir(mode=0o700)
        yield stage
        require(not output.exists() and not output.is_symlink(), "output already in use")
        stage.rename(output)


# In foreign key order. Unknown tables require an explicit retention decision. Nothing writes the four legacy_ tables,
# but the database holds them until #273 drops them.
GLOBAL = {"firms": "id", "people": "id", "firm_buckets": "firm", "legacy_removals": "slug,at"}
PROJECT = {"tenders": "id", "legacy_imports": "tender", "legacy_runs": "run_id", "legacy_assets": "run_id,path",
           "changes": "seq", "bid_status": "seq", "uploads": "tender",
           "file_versions": "id", "jobs": "id", "job_attempts": "id", "reading_pages": "attempt,path",
           "reading_cuts": "path", "provider_steps": "step,retry", "reading_results": "job", "review_events": "seq",
           "operator_audit": "id"}
ACCESS = ("memberships", "assignments")
OMIT = {"logins", "invitations", "attempts", "tender_creators", "reading_grants", "worker_firms",
        "part_grants", "call_grants", "operator_grants"}


def freeze(db: Connection, *, target=False):
    require(db.info.host.startswith("/") and db.execute("SHOW listen_addresses").fetchone() == ("",),
            "use a private socket-only PostgreSQL cluster")
    # Table locks cannot refresh a snapshot taken before a deletion was committed.
    require(db.execute("SHOW transaction_isolation").fetchone() == ("read committed",),
            "use read committed to avoid a stale deletion snapshot")
    db.execute("SET LOCAL search_path = pg_catalog,estim")
    db.execute("SET LOCAL row_security = off")
    # Review revisions include the database's JSON timestamp representation.
    db.execute("SET LOCAL timezone = DEFAULT")
    tables = {name for name, in db.execute("SELECT tablename FROM pg_tables WHERE schemaname='estim'")}
    keep = GLOBAL.keys() | PROJECT.keys() | set(ACCESS) | {"recovery_exclusions"}
    require(keep <= tables <= keep | OMIT, "review recovery schema")
    names = sql.SQL(",").join(map(sql.Identifier, sorted(tables)))
    mode = sql.SQL("ACCESS EXCLUSIVE" if target else "SHARE")
    db.execute(sql.SQL("LOCK TABLE {} IN {} MODE NOWAIT").format(names, mode))
    if target:
        require(not db.execute("""SELECT 1 FROM pg_stat_activity WHERE datname=current_database()
            AND pid<>pg_backend_pid() AND backend_type='client backend'""").fetchone(), "disconnect target clients")
        for name in tables:
            require(not db.execute(sql.SQL("SELECT 1 FROM {} LIMIT 1").format(sql.Identifier(name))).fetchone(),
                    "use an empty isolated database")


def sequence(db: Connection):
    db.execute("SELECT setval('changes_seq_seq',coalesce(max(seq),0)+1,false) FROM changes")
    db.execute("SELECT setval('bid_status_seq_seq',coalesce(max(seq),0)+1,false) FROM bid_status")
