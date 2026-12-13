"""A backup of estim.db, the change log with the pins and the accounts, and its restore (see api/README.md). Both go
through SQLite's own backup, so a copy holds what was committed, also what still waits in a WAL file, and a restore
replaces the database in one transaction."""
import fcntl
import os
import secrets
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path

from api.accounts import SCHEMA as ACCOUNTS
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
    kept, beside it under the time, and the counts now. No one stays logged in: sessions and the links that set a
    password are not brought back; accounts and their password hashes are. A project removed after the backup was
    made stays removed: its line is carried over, and its changes and pin are deleted again. Raises Refused."""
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
            new.executescript(CHANGES + ACCOUNTS)
            live.executescript(CHANGES)
            had = {tuple(r) for r in new.execute("SELECT slug, at, who FROM removed")}
            since = [r for r in live.execute("SELECT slug, at, who FROM removed ORDER BY at") if tuple(r) not in had]
            with new:
                new.execute("PRAGMA secure_delete = ON")
                new.execute("DELETE FROM sessions")
                new.execute("DELETE FROM links")
                for slug, at, who in since:
                    new.execute("INSERT INTO removed VALUES (?, ?, ?)", (slug, at, who))
                    new.execute("DELETE FROM changes WHERE slug = ?", (slug,))
                    new.execute("DELETE FROM pins WHERE slug = ?", (slug,))
            new.backup(live)
        return kept, checked_counts(db)
