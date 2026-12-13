"""The server keeps every change in its run's log and folds it into the app's ProjState. Driven over real HTTP against
a small runs folder in a temp dir, logged in as an invented account."""
import json
import subprocess
import sys
import threading
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from client import logged_in  # noqa: E402

from api import serve  # noqa: E402
from api.store import Store  # noqa: E402
from pipeline import save  # noqa: E402

OLD, NEW = "20260101-000000", "20260102-000000"
POSTS = [{"nr": "1.1", "sec": "1", "name": "Laddbox", "q": 14, "unit": "st", "t": 1.1, "lvl": "B", "refs": []},
         {"nr": "1.2", "sec": "1", "name": "Kabel", "q": None, "unit": "m", "t": 0.25, "lvl": "SM", "refs": []}]
KRAV = [{"id": "K1", "text": "Laddboxar monteras", "cat": "arbete", "status": "kalkyl", "posts": ["1.1"], "refs": []},
        {"id": "K2", "text": "Kabel dras", "cat": "arbete", "status": "kalkyl", "posts": ["1.2"], "refs": []},
        {"id": "K3", "text": "Ansvarsförsäkring", "cat": "villkor", "status": "info", "posts": [], "refs": []},
        {"id": "K4", "text": "Laddboxar märks", "cat": "arbete", "status": "kalkyl", "posts": ["1.1"], "refs": []}]
EMPTY = {"overrides": {}, "settings": {}, "reviewed": {}, "pageReviewed": {}, "accepted": {}, "anbud": {},
         "checklist": {}, "notes": {}, "missing": {}, "signoff": {}}


def start(root: Path, email: str = "testa@example.com"):
    srv = serve.server(Store(root / "runs", root / "state"), root / "projects")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, logged_in(srv, email)[0]


@pytest.fixture
def api(tmp_path):
    for run in (OLD, NEW, "20260103-000000"):
        d = tmp_path / "runs" / "demo" / run
        save(d / "bundle.json", {"meta": {"id": "demo", "name": "Demo", "addedAt": run}, "posts": POSTS, "krav": KRAV})
        if run == "20260103-000000":
            continue                                        # no report.json: still running
        save(d / "report.json", {"posts": 2, "hours": 15.4})
        save(d / "run.json", {"run_id": run})
        save(d / "b" / "manifest.json", {"id": "demo", "docs": {}})
        save(d / "b" / "pages" / "D1-1.webp", b"RIFF....WEBP")
    save(tmp_path / "runs" / "spend.jsonl", "")
    srv, api = start(tmp_path)
    yield api
    srv.shutdown()
    srv.server_close()


def change(kind, key, value, run=NEW, **kw):
    return {"id": str(uuid.uuid4()), "run_id": run, "kind": kind, "key": key, "value": value, "by": "testa@example.com",
            **kw}


def post(api, body):
    return api("POST", "/api/projects/demo/changes", body)


def test_state_folds_the_log_like_the_app_store(api, tmp_path):
    for c in [change("override", "1.1", {"q": 12}), change("override", "1.1", {"t": 2.5}),
              change("override", "1.1", {"q": None}), change("override", "1.2", {"q": 3}),
              change("override", "1.2", None), change("reviewed", "1", "2026-12-10T10:00:00Z"),
              change("anbud", "f1", "12"), change("anbud", "f1", None), change("note", "1.1", "Kolla")]:
        assert post(api, c)[0] == 201
    state = {**EMPTY, "overrides": {"1.1": {"t": 2.5}}, "reviewed": {"1": "2026-12-10T10:00:00Z"},
             "notes": {"1.1": "Kolla"}}
    assert {k: v for k, v in json.loads(api("GET", "/api/projects/demo/state")[2]).items() if k != "by"} == {
        "run_id": NEW, "state": state}
    _, restarted = start(tmp_path, "andra@example.com")
    assert json.loads(restarted("GET", "/api/projects/demo/state")[2])["state"] == state
    log = [json.loads(line) for line in api("GET", "/api/changes?slug=demo")[2].splitlines()]
    assert len(log) == 9 and {c["run_id"] for c in log} == {NEW}
    assert log[0]["post"] == {"nr": "1.1", "name": "Laddbox", "sec": "1", "lvl": "B", "q": 14, "unit": "st", "t": 1.1}
    assert log[5]["post"] is None and log[8]["post"]["nr"] == "1.1" and log[8]["who"] == "testa@example.com"


def test_bad_changes_are_refused(api):
    good = change("override", "1.1", {"q": 12})
    for bad in [{**good, "kind": "price"}, {k: v for k, v in good.items() if k != "value"}, {**good, "id": "1"},
                {**good, "key": "9.9"}, {**good, "value": {"q": "12"}}, {**good, "value": {"x": 1}}]:
        assert post(api, bad)[0] == 400
    assert api("GET", "/api/changes")[2] == b""


def test_a_missing_report_is_kept_and_a_bad_one_refused(api):
    on_page, plain = {"text": "Skyltning av laddplatser", "d": "D1", "p": 2}, {"text": "Ritning E-02 saknas"}
    assert post(api, change("missing", "m1", on_page))[0] == 201
    assert post(api, change("missing", "m2", plain))[0] == 201
    for bad in [{"text": ""}, {"text": "  "}, {"d": "D1", "p": 2}, {"text": "x", "p": 2}, {"text": "x", "d": ""},
                {"text": "x", "d": "D1", "p": 0}, {"text": "x", "d": "D1", "p": "2"}, {"text": "x", "page": 2},
                "Skyltning"]:
        assert post(api, change("missing", "m3", bad))[0] == 400, bad
    state = json.loads(api("GET", "/api/projects/demo/state")[2])["state"]
    assert state["missing"] == {"m1": on_page, "m2": plain}
    log = [json.loads(line) for line in api("GET", "/api/changes?slug=demo")[2].splitlines()]
    assert [(c["kind"], c["key"], c["value"], c["post"]) for c in log] == [("missing", "m1", on_page, None),
                                                                          ("missing", "m2", plain, None)]


def test_a_signoff_is_kept_with_who_undone_and_refused_on_another_run(api):
    wrong = {"ok": False, "text": "Kabel till två av platserna saknas"}
    for key, value in [("K1", {"ok": True}), ("K2", wrong), ("K3", {"ok": True}), ("K3", None), ("K4", {"ok": True})]:
        assert post(api, change("signoff", key, value))[0] == 201
    assert json.loads(api("GET", "/api/projects/demo/state")[2])["state"] == {
        **EMPTY, "signoff": {"K1": {"ok": True}, "K2": wrong, "K4": {"ok": True}}}
    status, _, body = post(api, change("signoff", "K3", {"ok": True}, run=OLD))
    assert status == 409 and json.loads(body)["run_id"] == NEW
    for bad in [{"ok": True, "text": "x"}, {"ok": False}, {"ok": False, "text": " "}, {"ok": 1}, {"ok": "true"},
                {"text": "x"}, True, "ok"]:
        assert post(api, change("signoff", "K3", bad))[0] == 400, bad
    assert post(api, change("signoff", "K9", {"ok": True}))[0] == 400
    log = [json.loads(line) for line in api("GET", "/api/changes?slug=demo")[2].splitlines()]
    who = "testa@example.com"
    assert [(c["key"], c["value"], c["who"], c["run_id"]) for c in log] == [
        ("K1", {"ok": True}, who, NEW), ("K2", wrong, who, NEW), ("K3", {"ok": True}, who, NEW), ("K3", None, who, NEW),
        ("K4", {"ok": True}, who, NEW)]


def test_a_repeated_id_is_stored_once(api):
    c = change("override", "1.1", {"q": 12})
    assert post(api, c)[0] == 201
    status, _, body = post(api, {**c, "value": {"q": 99}})
    assert status == 200 and json.loads(body)["value"] == {"q": 12}
    assert len(api("GET", "/api/changes")[2].splitlines()) == 1
    assert json.loads(api("GET", "/api/projects/demo/state")[2])["state"]["overrides"] == {"1.1": {"q": 12}}


def test_a_change_on_another_run_is_refused_and_changes_stay_with_their_run(api, tmp_path):
    projects = json.loads(api("GET", "/api/projects")[2])
    assert [(p["id"], p["run_id"], p["changes"]) for p in projects] == [("demo", NEW, 0)]
    status, _, body = post(api, change("override", "1.1", {"q": 1}, run=OLD))
    assert status == 409 and json.loads(body)["run_id"] == NEW
    on_new = change("override", "1.1", {"q": 12})
    assert post(api, on_new)[0] == 201
    serve.main(["pin", "demo", OLD, "--runs", str(tmp_path / "runs"), "--state", str(tmp_path / "state")])
    assert api("GET", "/api/projects/demo")[1]["X-Run-Id"] == OLD
    assert json.loads(api("GET", "/api/projects/demo/state")[2]) == {"run_id": OLD, "state": EMPTY, "by": EMPTY}
    assert post(api, change("override", "1.1", {"q": 1}))[0] == 409
    assert post(api, on_new)[0] == 200                      # a retry of a stored change still succeeds
    assert [c["run_id"] for c in map(json.loads, api("GET", "/api/changes")[2].splitlines())] == [NEW]


def test_assets_come_from_the_pinned_run_and_nothing_outside_b(api):
    status, headers, body = api("GET", "/b/demo/pages/D1-1.webp")
    assert (status, headers["Content-Type"], body) == (200, "image/webp", b"RIFF....WEBP")
    assert api("GET", "/b/demo/manifest.json")[1]["Content-Type"] == "application/json"
    for path in ["/b/demo/../run.json", "/b/demo/%2e%2e/run.json", "/b/demo/%2E%2E%2Frun.json",
                 "/b/demo/pages/..%2f..%2frun.json", "/b/demo/%2fetc%2fpasswd"]:
        assert api("GET", path)[0] == 403, path
    assert api("GET", "/b/%2e%2e/demo/b/manifest.json")[0] == 404
    assert api("GET", "/b/demo/pages/D9-1.webp")[0] == 404


INTAKE = {"files": [
    {"id": "D1", "kind": "pdf", "pages": [{"p": 1, "text": "Beskrivning"}]},
    {"id": "D2", "kind": "pdf", "pages": [{"p": 1, "drawing": True, "labels": {"A1": [[10.5, 20], [30, 20], [90, 5]]}},
                                          {"p": 2, "drawing": True, "labels": {}}]},
    {"name": "Plan.dwg", "kind": "unread", "pages": []}]}


def test_labels_are_the_index_the_pinned_runs_result_was_built_with(api, tmp_path):
    index = {"D2": {"1": {"A1": [[10.5, 20], [30, 20]]}, "2": {}}, "D3": {"1": {"K2": [[40, 40]]}}}
    save(tmp_path / "runs" / "demo" / NEW / "intake.json", INTAKE)
    save(tmp_path / "runs" / "demo" / NEW / "b" / "labels.json", index)
    status, _, body = api("GET", "/api/projects/demo/labels")
    assert (status, json.loads(body)) == (200, index)
    assert api("GET", "/api/projects/other/labels")[0] == 404


def test_a_second_server_on_a_taken_port_says_so_in_one_line_and_exits_non_zero(tmp_path):
    save(tmp_path / "runs" / "spend.jsonl", "")
    first = serve.server(Store(tmp_path / "runs", tmp_path / "state"), tmp_path / "projects")
    port = first.server_address[1]
    try:
        flags = ["--runs", str(tmp_path / "runs"), "--projects", str(tmp_path / "projects"), "--state",
                 str(tmp_path / "state"), "--port", str(port)]
        second = subprocess.run([sys.executable, "-I", str(ROOT / "api" / "serve.py"), *flags],
                                capture_output=True, text=True, timeout=60)
    finally:
        first.server_close()
    assert (second.returncode, second.stdout, second.stderr) == (1, "", f"refused: port {port} on 127.0.0.1 is taken\n")


def test_a_result_built_before_its_label_index_was_kept_shows_the_labels_intake_stored(api, tmp_path):
    save(tmp_path / "runs" / "demo" / NEW / "intake.json", INTAKE)
    status, _, body = api("GET", "/api/projects/demo/labels")
    assert (status, json.loads(body)) == (200, {"D2": {"1": {"A1": [[10.5, 20], [30, 20], [90, 5]]}, "2": {}}})
