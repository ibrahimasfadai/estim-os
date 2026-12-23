"""What an offline recovery checks and copies by: the tables in order, a frozen database, and a tree of files that is
published whole or not at all."""
import hashlib
import json
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from psycopg import Connection, sql


class RecoveryError(Exception):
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
