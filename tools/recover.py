"""Private recovery on a socket-only PostgreSQL copy. Only mirror contacts bucket storage."""
import argparse
import json
import os
import re
import sys
import time
from pathlib import Path
from tempfile import NamedTemporaryFile

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from api import backup, migration, recovery
from tools import originals


def mapping(pairs):
    result = dict(pairs)
    backup.require(len(result) == len(pairs), "remove duplicate mapping keys")
    return result


def database(folder: Path, name: str):
    backup.require(folder.is_absolute() and folder.is_dir() and not folder.is_symlink()
                   and folder.stat().st_uid == os.getuid() and not folder.stat().st_mode & 0o077
                   and "," not in str(folder) and re.fullmatch("[a-z][a-z0-9_]{0,62}", name),
                   "use a private local cluster")
    with NamedTemporaryFile() as empty:
        return psycopg.connect(host=str(folder), dbname=name, user="postgres", connect_timeout=3,
                               autocommit=True, passfile=empty.name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="action", required=True)
    for action in ("inventory", "migrate", "mirror", "backup", "check", "restore", "rollback"):
        sub = modes.add_parser(action)
        if action == "mirror":
            sub.add_argument("--bucket-project", required=True, help="read private generations using machine identity")
        else:
            sub.add_argument("source", type=Path)
        if action in ("restore", "rollback", "check"):
            sub.add_argument("--digest", required=True)
        if action == "check":
            sub.add_argument("--max-age-hours", type=int, required=True)
        if action == "migrate":
            sub.add_argument("--mapping", type=Path, required=True)
        if action not in ("check", "inventory"):
            sub.add_argument("--socket", type=Path, required=True)
            sub.add_argument("--output", type=Path, required=True)
            if action != "migrate":
                sub.add_argument("--current", required=True)
            if action not in ("backup", "mirror"):
                sub.add_argument("--target", required=True)
    args = parser.parse_args()
    if args.action == "inventory":
        return migration.inventory_report(args.source)
    if args.action == "check":
        info = recovery.checked(args.source, args.digest)
        age = time.time() - info["created"]
        backup.require(0 <= age < args.max_age_hours * 3600, "refresh stale backup")
        return {"age_seconds": round(age), "projects": len(info["projects"])}
    if args.action == "migrate":
        with database(args.socket, args.target) as db:
            plan = json.loads(args.mapping.read_bytes(), object_pairs_hook=mapping)
            return migration.migrate(db, args.source, plan, args.output)
    with database(args.socket, args.current) as current:
        if args.action == "mirror":
            return originals.mirror(current, args.bucket_project, args.output)
        if args.action == "backup":
            return recovery.capture(current, args.source, args.output)
        backup.require(args.current != args.target, "use a separate target database")
        with database(args.socket, args.target) as db:
            return recovery.restore(current, db, args.source, args.digest, args.output)


if __name__ == "__main__":
    os.umask(0o077)
    for key in list(os.environ):
        if key.startswith("PG"):
            del os.environ[key]
    start = time.monotonic()
    try:
        report = main()
    except Exception as exc:
        # Never emit SQL detail, file paths, project IDs or operator input in an alert.
        reason = str(exc) if isinstance(exc, backup.RecoveryError) else "check isolated inputs, schema and mappings"
        print(json.dumps({"alert": reason, "error": type(exc).__name__}), file=sys.stderr)
        sys.exit(1)
    if any(report.get(k) for k in ("held", "reconcile", "unassigned", "cancelled", "incomplete")):
        report["alert"] = "manual review required before reopening"
    print(json.dumps(dict(report, seconds=round(time.monotonic() - start, 3))))
    sys.exit(2 if "alert" in report else 0)
