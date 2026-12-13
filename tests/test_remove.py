import fcntl
import hashlib
import json
import os
import secrets
import sqlite3
import sys
import threading
import uuid
from itertools import count
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from client import Client, logged_in  # noqa: E402

from api import reading, serve  # noqa: E402
from api.store import Store  # noqa: E402
from pipeline import save  # noqa: E402

RUN = "20260101-000000"
EMAIL = "testa@example.com"
NAME = "Brf Lönnen"


def project(root: Path, slug: str, name: str, secret: str) -> None:
    run = root / "runs" / slug / RUN
    save(run / "bundle.json", {"meta": {"id": slug, "name": name, "addedAt": RUN, "note": secret},
                               "posts": [{"nr": "1.1", "sec": "1", "name": "Laddbox", "q": 6, "unit": "st", "t": 1.5}],
                               "krav": [{"id": "K1", "text": "Laddboxar monteras", "posts": ["1.1"]}]})
    save(run / "report.json", {"posts": 1, "hours": 9.0})
    page = {"p": 1, "drawing": True, "labels": {secret: [[1, 2]]}}
    save(run / "intake.json", {"files": [{"id": "D1", "pages": [page]}]})
    save(run / "events.jsonl", json.dumps({"step": "run", "event": "end", "outcome": "done", "why": secret}) + "\n")
    save(run / "lock", b"")
    save(run / "b" / "manifest.json", {"id": slug, "docs": {"D1": secret}})
    save(run / "b" / "pages" / "D1-1.webp", f"RIFF{secret}WEBP".encode())
    save(root / "projects" / slug / "tender" / "Beskrivning.pdf", f"%PDF {secret}".encode())
    save(root / "projects" / slug / "upload.json", {"by": EMAIL, "at": "2026-12-13T10:00:00+00:00", "name": name})


@pytest.fixture
def world(tmp_path):
    secret = secrets.token_hex(8)
    project(tmp_path, "demo", NAME, secret)
    project(tmp_path, "demo-2", "Kv Linden", "demo-2-stays")
    save(tmp_path / "outside" / "keep.pdf", b"%PDF outside")
    (tmp_path / "runs" / "demo" / RUN / "b" / "pages" / "D1-2.webp").symlink_to(tmp_path / "outside" / "keep.pdf")
    (tmp_path / "projects" / "demo" / "tender" / "bilagor").symlink_to(tmp_path / "outside", target_is_directory=True)
    save(tmp_path / "projects" / ".upload-x1" / "tender" / "a.pdf", b"%PDF staging")
    save(tmp_path / "runs" / "spend.jsonl", "")
    srv = start(tmp_path)
    client, _ = logged_in(srv)
    for slug, text in [("demo", f"Kolla {secret}"), ("demo-2", "Kolla demo-2-stays")]:
        for kind, key, value in [("note", "1.1", text), ("signoff", "K1", {"ok": True})]:
            body = {"id": str(uuid.uuid4()), "run_id": RUN, "kind": kind, "key": key, "value": value, "by": EMAIL}
            assert client("POST", f"/api/projects/{slug}/changes", body)[0] == 201
    yield tmp_path, srv, client, secret
    srv.shutdown()
    srv.server_close()


def start(root: Path) -> serve.Server:
    srv = serve.server(Store(root / "runs", root / "state"), root / "projects", app=root / "app")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def files(root: Path) -> dict[str, str]:
    out = {}
    for d, dirs, names in os.walk(root):
        for n in names + [x for x in dirs if Path(d, x).is_symlink()]:
            p = Path(d, n)
            rel = str(p.relative_to(root))
            if not rel.startswith("state/"):
                out[rel] = f"-> {p.readlink()}" if p.is_symlink() else hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def holding(root: Path, needle: str) -> list[str]:
    out = []
    for d, _, names in os.walk(root):
        for n in names:
            p = Path(d, n)
            if not p.is_symlink() and needle.encode() in p.read_bytes():
                out.append(str(p.relative_to(root)))
    return out


def reads(client: Client, slug: str) -> dict[str, tuple[int, bytes]]:
    out = {}
    for method, pattern, _ in serve.ROUTES:
        if method != "GET":
            continue
        paths = ["pages/D1-1.webp", "pages/D1-2.webp", "manifest.json"] if "<*path>" in pattern else [""]
        for path in paths:
            url = pattern.replace("<slug>", slug).replace("<run_id>", RUN).replace("<*path>", path or "x")
            if pattern == "/<*path>":
                url = f"/p/{slug}/oversikt"
            if pattern == "/api/changes":
                url = f"/api/changes?slug={slug}"
            status, _, body = client("GET", url)
            out[url] = (status, body)
    return out


def taken(client: Client, slug: str) -> bool:
    status = client.raw("POST", f"/api/projects/{slug}", b"--x--\r\n",
                        {"Content-Type": "multipart/form-data; boundary=x"})[0]
    assert status in (400, 409), status
    return status == 409


def rows(db: Path, slug: str) -> dict[str, list]:
    with sqlite3.connect(db) as c:
        return {t: c.execute(f"SELECT * FROM {t} WHERE slug = ?", (slug,)).fetchall()
                for t in ("changes", "pins", "removed")}


def test_a_removed_project_leaves_no_file_row_or_route_that_gives_out_a_byte_of_it_and_nothing_else_is_touched(world):
    root, srv, client, secret = world
    before, other = files(root), rows(srv.store.db, "demo-2")
    served = reads(client, "demo")
    assert served["/api/projects/demo"][0] == 200 and secret.encode() in served["/b/demo/pages/D1-1.webp"][1]
    assert sum(secret.encode() in body for _, body in served.values()) >= 5
    assert taken(client, "demo")

    assert client("DELETE", "/api/projects/demo")[:3:2] == (204, b"")

    assert files(root) == {k: v for k, v in before.items() if not k.startswith(("runs/demo/", "projects/demo/"))}
    assert (root / "outside" / "keep.pdf").read_bytes() == b"%PDF outside"
    assert holding(root, secret) == [] and holding(root, NAME) == []
    for url, (status, body) in reads(client, "demo").items():
        assert secret.encode() not in body and NAME.encode() not in body, url
        assert status == 404 or not url.startswith(("/api/projects/demo", "/b/demo")), url
    late = {"id": str(uuid.uuid4()), "run_id": RUN, "kind": "note", "key": "1.1", "value": "sent late", "by": EMAIL}
    assert client("POST", "/api/projects/demo/changes", late)[:3:2] == (410, b'{"error": "no project demo"}')
    assert client("GET", "/api/changes?slug=demo")[2] == b""
    assert [p["id"] for p in json.loads(client("GET", "/api/projects")[2])] == ["demo-2"]
    removed = rows(srv.store.db, "demo")
    assert (removed["changes"], removed["pins"]) == ([], [])
    [(slug, at, who)] = removed["removed"]
    assert (slug, who) == ("demo", EMAIL) and at.startswith("20")
    assert rows(srv.store.db, "demo-2") == other

    assert client("DELETE", "/api/projects/demo")[:3:2] == (404, b'{"error": "no project demo"}')
    assert len(rows(srv.store.db, "demo")["removed"]) == 1
    assert not taken(client, "demo")


@pytest.mark.parametrize("slug", ["..%2fstate", "..", "%2e%2e", "demo%2f..%2f..%2foutside", ".upload-x1",
                                  ".removing-demo", "DEMO", "dem", "demo-", "demo%00", "demo%20"])
def test_a_name_that_is_not_one_project_s_own_removes_nothing(world, slug):
    root, srv, client, _ = world
    before, db = files(root), srv.store.db.read_bytes()
    status, _, _ = client("DELETE", f"/api/projects/{slug}")
    assert status in (400, 404), slug
    assert files(root) == before and srv.store.db.read_bytes() == db


def test_a_project_folder_that_is_a_link_is_removed_as_a_link_and_what_it_points_at_stays(world):
    root, _, client, _ = world
    project(root / "elsewhere", "linked", "Kv Linkad", "linked")
    (root / "runs" / "linked").symlink_to(root / "elsewhere" / "runs" / "linked", target_is_directory=True)
    (root / "projects" / "linked").symlink_to(root / "elsewhere" / "projects" / "linked", target_is_directory=True)
    kept = files(root / "elsewhere")
    assert client("GET", "/api/projects/linked")[0] == 200
    assert client("DELETE", "/api/projects/linked")[0] == 204
    assert not os.path.lexists(root / "runs" / "linked") and not os.path.lexists(root / "projects" / "linked")
    assert files(root / "elsewhere") == kept


def test_a_project_being_read_is_not_removed(world):
    root, srv, client, _ = world
    before, db = files(root), srv.store.db.read_bytes()
    with (root / "runs" / "demo" / RUN / "lock").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        status, _, body = client("DELETE", "/api/projects/demo")
        assert (status, json.loads(body)) == (409, {"error": "the project is being read; cancel the reading first"})
        assert files(root) == before and srv.store.db.read_bytes() == db
    assert client("DELETE", "/api/projects/demo")[0] == 204


def test_the_owner_removes_a_project_with_a_command_and_a_project_with_no_run(world, capsys):
    root, srv, _, secret = world
    flags = ["--runs", str(root / "runs"), "--projects", str(root / "projects"), "--state", str(root / "state")]
    serve.main(["project", "remove", "demo", *flags])
    assert capsys.readouterr().out.startswith("demo: removed")
    assert rows(srv.store.db, "demo")["removed"][0][2] == "owner" and holding(root, secret) == []
    with pytest.raises(SystemExit, match="refused: no project demo"):
        serve.main(["project", "remove", "demo", *flags])
    save(root / "projects" / "only-tender" / "tender" / "a.pdf", b"%PDF")
    save(root / "projects" / "only-tender" / "upload.json", {"by": EMAIL, "at": "2026-12-13T10:00:00+00:00"})
    serve.main(["project", "remove", "only-tender", *flags])
    assert not (root / "projects" / "only-tender").exists()


def test_a_project_the_app_did_not_upload_is_not_offered_and_not_removed_by_the_route_or_the_command(world):
    root, srv, client, _ = world
    project(root, "kv-test", "Kv Test", "kv-test")
    (root / "projects" / "kv-test" / "upload.json").unlink()
    save(root / "projects" / "kv-test" / "estimate" / "offer.txt", "Anbud: 1 240 000 kr")
    note = {"id": str(uuid.uuid4()), "run_id": RUN, "kind": "note", "key": "1.1", "value": "Kolla", "by": EMAIL}
    assert client("POST", "/api/projects/kv-test/changes", note)[0] == 201
    listed = json.loads(client("GET", "/api/projects")[2])
    assert {p["id"]: p["removable"] for p in listed} == {"demo": True, "demo-2": True, "kv-test": False}
    before, db = files(root), srv.store.db.read_bytes()

    status, _, body = client("DELETE", "/api/projects/kv-test")
    said = "kv-test was not uploaded in the app, so it is not removed"
    assert (status, json.loads(body)) == (403, {"error": said})
    flags = ["--runs", str(root / "runs"), "--projects", str(root / "projects"), "--state", str(root / "state")]
    with pytest.raises(SystemExit, match=f"refused: {said}"):
        serve.main(["project", "remove", "kv-test", *flags])
    assert files(root) == before and srv.store.db.read_bytes() == db
    assert (root / "projects" / "kv-test" / "estimate" / "offer.txt").read_text() == "Anbud: 1 240 000 kr"


class Cut(Exception):
    pass


def cut_after(monkeypatch, n: int) -> None:
    calls = count(1)

    def step(fn):
        def done(*args, **kwargs):
            out = fn(*args, **kwargs)
            if next(calls) == n:
                raise Cut
            return out
        return done
    for owner, name in [(Path, "replace"), (Path, "rename"), (Path, "unlink"), (Store, "forget"), (reading, "drop")]:
        monkeypatch.setattr(owner, name, step(getattr(owner, name)))


@pytest.mark.parametrize("then", ["start", "removal"])
def test_a_removal_cut_off_after_any_step_is_whole_or_gone_and_the_next_start_or_removal_finishes_it(
        tmp_path, monkeypatch, then):
    steps = 0
    for n in count(1):
        root = tmp_path / str(n)
        project(root, "demo", NAME, "cut")
        project(root, "demo-2", "Kv Linden", "stays")
        srv = start(root)
        client, _ = logged_in(srv)
        body = {"id": str(uuid.uuid4()), "run_id": RUN, "kind": "note", "key": "1.1", "value": "Kolla", "by": EMAIL}
        assert client("POST", "/api/projects/demo/changes", body)[0] == 201
        assert len(json.loads(client("GET", "/api/projects")[2])) == 2
        other = files(root / "runs" / "demo-2"), rows(srv.store.db, "demo-2")
        cut_after(monkeypatch, n)
        try:
            reading.remove(root / "projects", srv.store, "demo", EMAIL)
        except Cut:
            steps = n
        monkeypatch.undo()
        if steps < n:
            assert n > 5, "a removal has at least: note, move runs, move projects, forget, delete them"
            break
        listed = [p["id"] for p in json.loads(client("GET", "/api/projects")[2])]
        whole = client("GET", "/api/projects/demo")[0] == 200 and client("GET", "/b/demo/pages/D1-1.webp")[0] == 200
        assert ("demo" in listed) == whole and set(listed) <= {"demo", "demo-2"}, n
        for hidden in ["/api/projects/.removing-demo", "/b/.removing-demo/pages/D1-1.webp",
                       f"/api/projects/.removing-demo/runs/{RUN}"]:
            assert client("GET", hidden)[0] == 404, (n, hidden)
        assert whole <= (len(rows(srv.store.db, "demo")["changes"]) == 1), n
        assert not list(root.glob("*/.removing-demo")) or (root / "runs" / ".removing-demo.json").exists(), n
        unfinished = whole or (root / "runs" / ".removing-demo.json").exists()
        assert taken(client, "demo") == unfinished, n
        if then == "start":
            srv.shutdown()
            srv.server_close()
            srv = start(root)
            client, _ = logged_in(srv, "andra@example.com", "Andra Andersson")
        else:
            assert client("DELETE", "/api/projects/demo")[0] in (204, 404)
        assert holding(root, "cut") == [] and not list(root.glob("*/.removing-*")), n
        assert not (root / "runs" / "demo").exists() and not (root / "projects" / "demo").exists()
        assert [(r[0], r[2]) for r in rows(srv.store.db, "demo")["removed"]] == [("demo", EMAIL)], n
        assert rows(srv.store.db, "demo")["changes"] == [] and client("DELETE", "/api/projects/demo")[0] == 404
        assert (files(root / "runs" / "demo-2"), rows(srv.store.db, "demo-2")) == other
        assert not taken(client, "demo"), n
        srv.shutdown()
        srv.server_close()
