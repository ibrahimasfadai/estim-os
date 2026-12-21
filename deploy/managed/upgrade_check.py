"""The upgrade rehearsal of .github/workflows/check.yml. Finland's database takes SQL only by a manual apply of a
migration file, any deploy/managed/*.sql but services.sql and wake.sql, and keeps the column order the apply leaves.
When HEAD adds or changes a migration file against a base, this builds the database the migration files upgrade in a
disposable PostgreSQL as Finland's was built, applies them as estim_owner and requires pg_dump's schema of the result,
column order included, to equal a fresh build of HEAD. Then tests/test_managed_service.py reads tenders on that
upgraded schema. A HEAD that adds or changes no migration file passes and says so.

Which migrations Finland took is the variable APPLIED of the GitHub environment development, which a check cannot
read. So a migration file the base holds counts as not yet taken when HEAD changes it: the database is built from the
SQL just before main added the oldest such file, and then takes every migration file main added since, in the order it
added them. HEAD's new migration files come last. With none of the base's files changed, the database is built from
the base's SQL and takes HEAD's new files. A migration file HEAD no longer holds is never applied: delete one once
Finland took it.

    .venv/bin/python -I deploy/managed/upgrade_check.py <base>
"""
import difflib
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import LiteralString, cast

import psycopg

ROOT = Path(__file__).resolve().parents[2]
FRESH = ("api/schema.sql", "deploy/managed/services.sql", "deploy/managed/wake.sql")
MIGRATIONS = ":(glob)deploy/managed/*.sql"    # * stops at /, so files in subfolders are not migrations
# Each login and its group, as deploy/managed/check.sh makes them.
LOGINS = (("estim_api", "estim_app"), ("broker", "estim_parts"), ("gateway", "estim_gateway"),
          ("reader", "estim_consumer"), ("observer", "estim_wake"))


def git(*args: str) -> str:
    return subprocess.run(["git", "-C", ROOT, *args], capture_output=True, text=True, check=True).stdout


def upgrades(base: str) -> tuple[str, list[str]]:
    """The commit whose SQL the migration files upgrade, and the files in the order they are applied. No files when
    HEAD adds or changes none."""
    merge = git("merge-base", base, "HEAD").strip()
    changed = set(git("diff", "--name-only", "--no-renames", "--diff-filter=AM", f"{merge}..HEAD", "--",
                      MIGRATIONS).split()) - set(FRESH)
    came: dict[str, str] = {}    # each migration file main holds, by the commit that added it, oldest first
    commit = ""
    for line in git("log", "--first-parent", "--reverse", "--diff-filter=A", "--name-only", "--format=commit %H",
                    merge, "--", MIGRATIONS).splitlines():
        if line.startswith("commit "):
            commit = line.removeprefix("commit ")
        elif line and line not in FRESH:
            came.pop(line, None)
            came[line] = commit
    order = list(came)
    held = [path for path in order if path in changed]
    if not held:
        return merge, sorted(changed)
    since = [path for path in order[order.index(held[0]):] if (ROOT / path).is_file()]
    return git("rev-parse", f"{came[held[0]]}^").strip(), since + sorted(changed - set(came))


@contextmanager
def database() -> Iterator[str]:
    """A disposable PostgreSQL on a socket alone, with the roles Finland's SQL names and a database estim of
    estim_owner, which the SQL takes as its owner."""
    root = Path(tempfile.mkdtemp())
    sock = Path(tempfile.mkdtemp(prefix="pg", dir="/tmp"))    # below the 103 bytes macOS allows a socket path
    try:
        subprocess.run(["initdb", "-D", root / "data", "--no-locale", "-E", "UTF8", "-U", "postgres", "-A", "trust"],
                       check=True, capture_output=True)
        subprocess.run(["pg_ctl", "-D", root / "data", "-l", root / "log", "-o", f"-h '' -k '{sock}'", "-w",
                        "start"], check=True, capture_output=True)
        try:
            with psycopg.connect(f"host='{sock}' dbname=postgres", user="postgres", autocommit=True) as su:
                su.execute("CREATE ROLE estim_owner NOLOGIN")
                for login, group in LOGINS:
                    su.execute(cast(LiteralString, f"CREATE ROLE {group} NOLOGIN"))
                    su.execute(cast(LiteralString, f"CREATE ROLE {login} LOGIN IN ROLE {group}"))
                su.execute("CREATE DATABASE estim OWNER estim_owner")
            yield f"host='{sock}' dbname=estim"
        finally:
            subprocess.run(["pg_ctl", "-D", root / "data", "-w", "stop"], check=True, capture_output=True)
    finally:
        shutil.rmtree(root, ignore_errors=True)
        shutil.rmtree(sock, ignore_errors=True)


def run(url: str, texts: list[str]) -> None:
    """Each text in turn as estim_owner, which runs Finland's bootstrap and its applies."""
    with psycopg.connect(url, user="postgres", autocommit=True) as db:
        db.execute("SET ROLE estim_owner")
        for text in texts:
            db.execute(cast(LiteralString, text), prepare=False)


def schema(url: str) -> list[str]:
    """pg_dump's schema, without the \\restrict lines, whose key changes with each dump."""
    out = subprocess.run(["pg_dump", "--schema-only", "-U", "postgres", "-d", url], capture_output=True, text=True,
                         check=True).stdout
    return [line for line in out.splitlines() if not line.startswith(("\\restrict ", "\\unrestrict "))]


def main(base: str) -> int:
    start, files = upgrades(base)
    if not files:
        print("upgrade rehearsal: HEAD adds or changes no migration file.")
        return 0
    named = f"{start[:7]}'s SQL and then {', '.join(files)}"
    with database() as url:
        run(url, [(ROOT / path).read_text() for path in FRESH])
        fresh = schema(url)
    with database() as url:
        run(url, [git("show", f"{start}:{path}") for path in FRESH])
        run(url, [(ROOT / path).read_text() for path in files])
        upgraded = schema(url)
    diff = list(difflib.unified_diff(upgraded, fresh, named, "a fresh build of HEAD", lineterm=""))
    print("\n".join(diff) or f"upgrade rehearsal: {named} has the schema of a fresh build of HEAD.", flush=True)
    env = dict(os.environ, ESTIM_UPGRADE_FROM=start, ESTIM_UPGRADE_FILES=" ".join(files), ESTIM_REQUIRE_POSTGRES="1")
    tests = subprocess.run([sys.executable, "-I", "-m", "pytest", "-q", "-p", "no:cacheprovider",
                            "tests/test_managed_service.py"], cwd=ROOT, env=env)
    print(f"upgrade rehearsal: tests/test_managed_service.py on {named}: "
          + ("passed." if tests.returncode == 0 else "failed."))
    return 1 if diff or tests.returncode else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
