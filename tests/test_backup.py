import json
import shutil
import sqlite3
import sys
import threading
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from client import Client, logged_in  # noqa: E402
from test_remove import EMAIL, RUN, project, start  # noqa: E402

from api import backup, serve  # noqa: E402
from pipeline import save  # noqa: E402

DEMO_PINNED = "20260102-000000"


def note(client: Client, slug: str, text: str, run: str | None = None) -> str:
    c = {"id": str(uuid.uuid4()), "run_id": run or (DEMO_PINNED if slug == "demo" else RUN), "kind": "note",
         "key": "1.1", "value": text, "by": EMAIL}
    assert client("POST", f"/api/projects/{slug}/changes", c)[0] == 201
    return c["id"]


def ids(client: Client) -> list[str]:
    return [json.loads(line)["id"] for line in client("GET", "/api/changes")[2].splitlines()]


def owner(root: Path, *cmd: str) -> None:
    serve.main([*cmd, "--runs", str(root / "runs"), "--projects", str(root / "projects"), "--state",
                str(root / "state")])


def table(db: Path, sql: str) -> list:
    with sqlite3.connect(db) as c:
        return c.execute(sql).fetchall()


@pytest.fixture
def root(tmp_path):
    for slug in ("demo", "demo-2", "gone"):
        project(tmp_path, slug, slug.title(), slug)
    run = tmp_path / "runs" / "demo" / DEMO_PINNED
    for f in ("bundle.json", "report.json"):
        save(run / f, (tmp_path / "runs" / "demo" / RUN / f).read_bytes())
    return tmp_path


def dump(db: Path) -> dict[str, list]:
    tables = [t for (t,) in table(db, "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
    return {t: table(db, f"SELECT * FROM {t}") for t in tables}


def test_a_backup_is_whole_while_a_change_is_being_written(root):
    db = root / "state" / "estim.db"
    start(root).server_close()
    with sqlite3.connect(db) as c:
        c.executemany("INSERT INTO changes (id, slug, run_id, at, kind, key, value, who, post) VALUES "
                      "(?, 'demo', ?, '2026-12-13T10:00:00.000+00:00', 'note', '1.1', ?, ?, 'null')",
                      [(str(uuid.uuid4()), RUN, json.dumps("x" * 500), EMAIL) for _ in range(300)])
    before = table(db, "SELECT * FROM changes ORDER BY seq")
    writer = sqlite3.connect(db, isolation_level=None)
    writer.execute("PRAGMA cache_size = 2")                    # its change reaches the file before it is committed
    writer.execute("BEGIN")
    writer.execute("DELETE FROM changes WHERE slug = 'demo'")
    made = threading.Thread(target=owner, args=(root, "backup", str(root / "backups")))
    made.start()
    time.sleep(0.5)
    assert made.is_alive()                                     # it waits for the change to be committed or undone
    writer.execute("ROLLBACK")
    made.join()
    [copy] = (root / "backups").iterdir()
    assert table(copy, "PRAGMA integrity_check") == [("ok",)]
    assert table(copy, "SELECT * FROM changes ORDER BY seq") == before


def test_a_backup_holds_the_changes_a_server_committed_that_are_still_in_the_wal_file(root):
    """In WAL mode a commit lands in estim.db-wal and reaches estim.db only at a checkpoint, so a copy of the file alone
    misses it. SQLite's backup reads it."""
    db = root / "state" / "estim.db"
    srv = start(root)
    with sqlite3.connect(db) as c:
        assert c.execute("PRAGMA journal_mode = WAL").fetchone() == ("wal",)
    held = sqlite3.connect(db)
    held.execute("SELECT count(*) FROM changes").fetchone()     # an open connection: no close checkpoints the WAL
    client, _ = logged_in(srv)
    made = {note(client, "demo", f"Kolla {i}") for i in range(3)}
    alone = root / "file-alone.db"
    shutil.copyfile(db, alone)
    with sqlite3.connect(f"{alone.as_uri()}?immutable=1", uri=True) as c:
        assert c.execute("SELECT count(*) FROM changes").fetchone() == (0,)
    owner(root, "backup", str(root / "backups"))
    held.close()
    srv.shutdown()
    srv.server_close()
    [copy] = (root / "backups").iterdir()
    assert table(copy, "PRAGMA integrity_check") == [("ok",)]
    assert {i for (i,) in table(copy, "SELECT id FROM changes")} == made


class Faulty:
    """The database's connection: SQLite's backup lands, then `then` changes the copy, as a failing disk would."""

    def __init__(self, c: sqlite3.Connection, then):
        self.c, self.then = c, then

    def __getattr__(self, name: str):
        return getattr(self.c, name)

    def backup(self, target: sqlite3.Connection, **kw):
        self.c.backup(target, **kw)
        self.then(target)


def damage(copy: sqlite3.Connection) -> None:
    path, size = copy.execute("PRAGMA database_list").fetchone()[2], copy.execute("PRAGMA page_size").fetchone()[0]
    with Path(path).open("r+b") as f:
        f.seek(2 * size)
        f.write(b"\xff" * size)


def shorten(copy: sqlite3.Connection) -> None:
    copy.execute("DELETE FROM changes WHERE seq = (SELECT max(seq) FROM changes)")
    copy.commit()


@pytest.mark.parametrize(("then", "said"), [(damage, "is damaged|is no database"), (shorten, "the copy holds")])
def test_a_copy_that_comes_out_damaged_or_short_is_refused_and_leaves_no_file(root, monkeypatch, then, said):
    db = root / "state" / "estim.db"
    srv = start(root)
    note(logged_in(srv)[0], "demo", "Kolla")
    srv.shutdown()
    srv.server_close()

    def connect(path, *args, **kwargs):
        c = sqlite3.connect(path, *args, **kwargs)
        return Faulty(c, then) if str(path) == str(db) else c
    monkeypatch.setattr(backup, "sqlite3", SimpleNamespace(connect=connect, DatabaseError=sqlite3.DatabaseError))
    with pytest.raises(backup.Refused, match=said):
        backup.backup(db, root / "backups")
    assert list((root / "backups").iterdir()) == []


def test_two_backups_in_one_second_are_two_files(root):
    db = root / "state" / "estim.db"
    srv = start(root)
    srv.server_close()
    folder = root / "backups"
    made = {backup.backup(db, folder)[0] for _ in range(2)}
    assert len(made) == 2 and sorted(made) == sorted(folder.iterdir())


def test_a_backup_never_writes_over_another(root, monkeypatch, capsys):
    srv = start(root)
    client, _ = logged_in(srv)
    note(client, "demo", "Kolla")
    monkeypatch.setattr(backup, "stamp", lambda: "20261213-120000")
    folder = root / "säkerhets kopior #1?"
    owner(root, "backup", str(folder))
    assert capsys.readouterr().out.startswith(f"{folder / 'estim-20261213-120000.db'}: whole, 1 accounts, "
                                              "1 changes, 0 links, 1 pins, 0 removed, 1 sessions\n")
    first = (folder / "estim-20261213-120000.db").read_bytes()
    note(client, "demo", "Kolla igen")
    with pytest.raises(SystemExit, match="exists; a backup never writes over another"):
        owner(root, "backup", str(folder))
    assert [p.name for p in folder.iterdir()] == ["estim-20261213-120000.db"]
    assert (folder / "estim-20261213-120000.db").read_bytes() == first
    srv.server_close()


def test_a_restore_takes_only_a_whole_backup_of_estim_db(root):
    start(root).server_close()
    db = (root / "state" / "estim.db").read_bytes()
    save(root / "junk.db", b"SQLite format 3\x00" + b"\x00" * 200)
    with sqlite3.connect(root / "other.db") as c:
        c.execute("CREATE TABLE t (x)")
    for source, said in [(root / "junk.db", "is no database|is damaged"), (root / "missing.db", "is no database"),
                         (root / "other.db", "is no backup of estim.db")]:
        with pytest.raises(SystemExit, match=said):
            owner(root, "restore", str(source))
    assert (root / "state" / "estim.db").read_bytes() == db and not list((root / "state").glob("estim-*"))


def test_a_restore_is_refused_while_a_server_uses_the_database_and_no_server_starts_during_one(root):
    srv = start(root)
    client, _ = logged_in(srv)
    note(client, "demo", "Kolla")
    owner(root, "backup", str(root / "backups"))
    [copy] = (root / "backups").iterdir()
    note(client, "demo", "Kolla igen")
    db = (root / "state" / "estim.db").read_bytes()
    with pytest.raises(SystemExit, match=r"refused: a server uses .*; stop it first"):
        owner(root, "restore", str(copy))
    assert (root / "state" / "estim.db").read_bytes() == db and not list((root / "state").glob("estim-*"))
    srv.shutdown()
    srv.server_close()
    with backup.using(root / "state", alone=True), pytest.raises(backup.Refused, match="a restore is putting"):
        start(root)
    owner(root, "restore", str(copy))
    assert len(table(root / "state" / "estim.db", "SELECT * FROM changes")) == 1


def test_a_restore_brings_back_exactly_the_backup_keeps_what_it_replaced_and_logs_no_one_in(root, capsys):
    db = root / "state" / "estim.db"
    srv = start(root)
    a, password = logged_in(srv)
    link = srv.accounts.add("ny@example.com", "Ny Nysson")
    first = [note(a, "demo", "Kolla"), note(a, "demo-2", "Kabel"), note(a, "gone", "Borttagen sedan")]
    pins = table(db, "SELECT * FROM pins ORDER BY slug")
    owner(root, "backup", str(root / "backups"))
    [copy] = (root / "backups").iterdir()

    owner(root, "pin", "demo", RUN)
    then = [note(a, "demo", "Efter", RUN), note(a, "demo-2", "Efter")]
    b, _ = logged_in(srv, "andra@example.com", "Andra Andersson")
    assert a("DELETE", "/api/projects/gone")[0] == 204
    removed = table(db, "SELECT * FROM removed")
    srv.shutdown()
    srv.server_close()
    replaced = dump(db)

    capsys.readouterr()
    owner(root, "restore", str(copy))
    said = capsys.readouterr().out
    [kept] = (root / "state").glob("estim-*-replaced.db")
    assert said.endswith(f"no one is logged in; the database it replaced is {kept}\n")
    assert dump(kept) == replaced
    assert [r[1] for r in table(kept, "SELECT * FROM changes ORDER BY seq")] == first[:2] + then

    srv = start(root)
    assert table(db, "PRAGMA integrity_check") == [("ok",)]
    assert ids(logged_in(srv, "tredje@example.com", "Tredje Tredjesson")[0]) == first[:2]
    assert table(db, "SELECT * FROM pins ORDER BY slug") == [p for p in pins if p[0] != "gone"]
    assert table(db, "SELECT * FROM removed") == removed
    assert table(db, "SELECT count(*) FROM sessions WHERE email != 'tredje@example.com'") == [(0,)]
    port = srv.server_address[1]
    assert Client(port, a.cookie)("GET", "/api/me")[0] == 401 and Client(port, b.cookie)("GET", "/api/me")[0] == 401
    assert Client(port).set_password(link, "ett långt lösenord") == 410
    assert Client(port).login(EMAIL, password) == 200
    assert Client(port).login("andra@example.com", password) == 401
    assert not (root / "runs" / "gone").exists()
    srv.shutdown()
    srv.server_close()


def test_a_project_removed_and_made_again_before_the_backup_keeps_its_new_changes_after_a_restore(root):
    srv = start(root)
    a, _ = logged_in(srv)
    note(a, "gone", "Den gamla")
    assert a("DELETE", "/api/projects/gone")[0] == 204
    project(root, "gone", "Gone", "gone")
    kept = note(a, "gone", "Den nya")
    owner(root, "backup", str(root / "backups"))
    [copy] = (root / "backups").iterdir()
    srv.shutdown()
    srv.server_close()
    owner(root, "restore", str(copy))
    assert [r[0] for r in table(root / "state" / "estim.db", "SELECT id FROM changes")] == [kept]
