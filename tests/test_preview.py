"""Requirements and preliminary counts in progress, through the same HTTP and run lock as an upload."""
import io
import json
import os
import signal
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import openpyxl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import test_integrated
import test_rerun
from client import Client, logged_in
from test_login import started

from api import reading as actions
from api.store import Store
from pipeline import event, load, preview, save
from pipeline import run as pipeline_run
from pipeline.check import resolve_quote
from pipeline.preview import clear, publish
from pipeline.run import reading

URL = "/api/projects/test/runs/r1"
STATUS = URL + "?preview=latest"
QUOTE = "6 laddboxar"
REF = {"d": "D1", "p": 2, "line": 2, "endLine": 2, "q": QUOTE}
ROW = {"text": "Montera sex laddboxar", "refs": [REF]}
OTHER = {"d": "D2", "p": 1, "line": 1, "endLine": 2, "q": "Ingår i garaget"}
TALLY = {"what": "Laddboxar", "n": 6, "how": "Enligt beskrivningen", "src": REF, "refs": [], "guide": None}
world = test_rerun.world
pilot = test_integrated.pilot


def source(run):
    save(run / "intake.json", {"files": [
        {"id": "D1", "name": "El/Beskrivning.pdf", "path": "/private/secret", "pages": [
            {"p": 1, "w": 10, "h": 15}, {"p": 2, "w": 10, "h": 15, "ocr": True}]},
        {"id": "D2", "name": "Bilaga.pdf", "pages": [{"p": 1, "w": 10, "h": 12}]},
        {"name": "kopia.pdf", "pages": []},
    ]})
    save(run / "b/lines/D1.json", [[[1, 2, 3, 4, "private"]], [[1, 2, 3, 4, QUOTE], [1, 20, 3, 4, QUOTE]]])
    save(run / "b/lines/D2.json", [[[5, 6, 7, 8, "Ingår"], [5, 9, 7, 8, "i garaget"]]])
    save(run / "b/pages/D1-1.webp", b"private")
    save(run / "b/pages/D1-2.webp", b"cited")
    save(run / "b/pages/D2-1.webp", b"also cited")


def page(p):
    return URL + "/preview/page?attempt=" + p["attempt"] + "&d=D1&p=2"


@pytest.fixture
def live(tmp_path):
    run = tmp_path / "runs/test/r1"
    source(run)
    srv = started(tmp_path)
    try:
        client, _ = logged_in(srv)
        with reading(run):
            publish(run, [ROW], 1, 3)
            yield client, run
    finally:
        srv.shutdown()
        srv.server_close()


def test_only_cited_rows_and_their_checked_occurrences_reach_the_snapshot(live):
    client, run = live
    bad = [None, {}, REF | {"q": "8 laddboxar"}, REF | {"p": 1}, REF | {"p": True}, REF | {"line": 0},
           REF | {"endLine": 3}, REF | {"d": "../D1"}, REF | {"line": None}, OTHER | {"line": 2}]
    rows = [{"text": "private", "refs": bad}, {"text": "private"}, {"text": " ", "refs": [REF]},
            ROW | {"refs": [REF | {"label": "private", "r": [[9, 9, 9, 9]]}, OTHER], "why": "private", "hours": 3}]
    before = json.dumps(rows)
    publish(run, rows, 2, 3)
    assert json.dumps(rows) == before
    snapshot = load(run / "preview.json")
    assert snapshot["rows"] == [{"text": ROW["text"], "refs": [
        REF | {"name": "El/Beskrivning.pdf", "ar": 1.5, "ocr": True, "boxes": [[1, 20, 3, 4]]},
        OTHER | {"name": "Bilaga.pdf", "ar": 1.2, "ocr": False, "boxes": [[5, 6, 7, 8], [5, 9, 7, 8]]}]}]
    assert (snapshot["slug"], snapshot["run_id"], snapshot["processed"], snapshot["total"]) == ("test", "r1", 2, 3)
    assert "private" not in json.dumps(snapshot)
    assert client("GET", page(snapshot).replace("D1&p=2", "D2&p=1"))[2] == b"also cited"


def test_tallies_keep_checked_occurrences_once_without_changing_the_reader_input(live):
    client, run = live
    wrong = REF | {"q": "8 laddboxar"}
    first = REF | {"line": 1, "endLine": 1}
    tallies = [TALLY | {"refs": [wrong, REF, first, first], "posts": ["private"], "why": "private"},
               TALLY | {"src": wrong, "n": None, "refs": [OTHER, OTHER], "how": "Antal saknas"},
               TALLY | {"n": 0}, TALLY | {"src": None, "guide": OTHER},
               TALLY | {"src": wrong, "refs": [None, OTHER | {"line": 2}], "guide": REF},
               TALLY | {"what": " "}, TALLY | {"how": None}, TALLY | {"n": True}, TALLY | {"n": -1},
               TALLY | {"n": float("inf")}, {k: v for k, v in TALLY.items() if k != "n"}]
    before = json.dumps(tallies)
    publish(run, [], 2, 3, tallies)
    assert json.dumps(tallies) == before
    snapshot = json.loads(client("GET", STATUS)[2])["preview"]
    assert not snapshot["rows"] and "private" not in json.dumps(snapshot)
    six, unknown, zero = snapshot["tallies"]
    ref = REF | {"name": "El/Beskrivning.pdf", "ar": 1.5, "ocr": True, "boxes": [[1, 20, 3, 4]]}
    assert six == {"what": "Laddboxar", "n": 6, "how": TALLY["how"], "countSource": True,
                   "refs": [ref, ref | first | {"boxes": [[1, 2, 3, 4]]}]}
    assert unknown == {"what": "Laddboxar", "n": None, "how": "Antal saknas", "countSource": False, "refs": [
        OTHER | {"name": "Bilaga.pdf", "ar": 1.2, "ocr": False, "boxes": [[5, 6, 7, 8], [5, 9, 7, 8]]}]}
    assert zero == six | {"n": 0, "refs": [ref]}


def test_failed_count_evidence_cannot_be_replaced_by_a_scope_quote(live):
    from pipeline.evidence import resolve

    client, run = live
    wrong = TALLY | {"src": REF | {"q": "8 laddboxar"}, "refs": [OTHER]}
    lines = {d: load(run / f"b/lines/{d}.json") for d in ("D1", "D2")}
    checked, drops = resolve({"tallies": [wrong]}, lines, frozenset({("D1", 2), ("D2", 1)}), "list-1")
    [failed] = checked["tallies"]
    assert len(drops) == 1 and failed["quantityReason"] and failed["refs"] == [OTHER | {"q": "Ingår\ni garaget"}]
    publish(run, [ROW], 2, 3, [failed, wrong, TALLY | {"src": None, "refs": [REF]}])
    snapshot = json.loads(client("GET", STATUS)[2])["preview"]
    [scope] = snapshot["tallies"]
    assert scope["n"] == 6 and not scope["countSource"]
    assert client("GET", page(snapshot).replace("D1&p=2", "D2&p=1"))[0] == 404


def test_guide_repeated_as_a_source_is_still_only_a_guide(live):
    client, run = live
    same = TALLY | {"guide": REF}
    another = REF | {"line": 1, "endLine": 1}
    publish(run, [], 2, 3, [same, same | {"src": None, "refs": [REF]},
                            same | {"src": None, "refs": [REF | {"q": "laddboxar"}]},
                            same | {"src": None, "refs": [REF, another]}])
    [shown] = json.loads(client("GET", STATUS)[2])["preview"]["tallies"]
    assert not shown["countSource"] and [r["line"] for r in shown["refs"]] == [1]


def test_only_current_tally_sources_extend_the_pages_of_a_legacy_preview(live, monkeypatch):
    client, run = live
    path = run / "preview.json"
    legacy = load(path)
    legacy.pop("tallies", None)
    save(path, legacy)
    url = page(legacy).replace("D1&p=2", "D2&p=1")
    assert json.loads(client("GET", STATUS)[2])["preview"] == legacy
    assert client("GET", page(legacy))[0] == 200 and client("GET", url)[0] == 404
    publish(run, [ROW], 2, 3, [TALLY | {"src": None, "guide": OTHER}])
    assert client("GET", url)[0] == 404
    publish(run, [ROW], 3, 3, [TALLY | {"src": None, "refs": [OTHER]}])
    snapshot = json.loads(client("GET", URL + "?preview=" + legacy["version"])[2])["preview"]
    assert snapshot["rows"] == legacy["rows"] and snapshot["tallies"][0]["n"] == 6
    assert client("GET", url)[2] == b"also cited"
    assert client("GET", url.replace(legacy["attempt"], "old"))[0] == 404
    assert client("GET", page(legacy)[:-1] + "1")[0] == 404
    monkeypatch.setattr(os, "kill", lambda *_: None)
    assert client("POST", URL + "/cancel", headers={"X-Reading-Attempt": legacy["attempt"]})[0] == 202
    publish(run, [], 3, 3, [TALLY | {"src": OTHER}])
    assert not path.exists()
    save(path, snapshot)
    assert "preview" not in json.loads(client("GET", STATUS)[2]) and client("GET", url)[0] == 404


def test_preview_boxes_match_final_checked_numbers_and_multiline_occurrences(tmp_path):
    run = tmp_path / "runs/test/r1"
    source(run)
    pages = [[[0, 0, 100, 2, "16 uttag här, 6 uttag där"]],
             [[0, 0, 100, 2, "EE: 6 uttag, 6"], [0, 4, 100, 2, "uttag."]]]
    save(run / "b/lines/D1.json", pages)
    save(run / "b/lines/D2.json", [[[0, 0, 100, 2, "D1a, AD1 och dörr D2."]]])
    refs = [REF | {"p": p, "q": "6 uttag", "line": 1, "endLine": p} for p in (1, 2)]
    with reading(run):
        publish(run, [{"text": "Montera uttag enligt D1", "refs": refs}], 2, 3)
        snapshot = load(run / "preview.json")
    assert snapshot["docs"] == [{"id": "D1", "name": "Beskrivning", "printed": False},
                                {"id": "D2", "name": "Bilaga", "printed": True}]
    boxes = [r["boxes"] for r in snapshot["rows"][0]["refs"]]
    assert boxes == [resolve_quote(pages, p, "6 uttag", 1, p) for p in (1, 2)]
    assert boxes[0][0][0] > 45 and len(boxes[1]) == 2


def test_workbook_amount_is_used_for_highlighting_but_never_restored_in_the_preview(pilot, monkeypatch):
    tender = Path(pilot["args"][0])
    (tender / "Hus 2.pdf").unlink()
    book = openpyxl.Workbook()
    sheet = book.worksheets[0]
    sheet.title = "Installera 2 uttag"
    sheet["A1"] = "Fast tillägg 17295 kr"
    sheet["A2"], sheet["B2"] = "Armaturer", "Kostnad"
    book.save(tender / "Hus 2.xlsx")
    masked = "Fast tillägg [belopp maskerat] kr"

    def reply(step, request):
        answer = test_integrated.reply(step, request)
        if step == "list-1":
            answer["krav"][1]["refs"] = [test_integrated.ref(2) | {"line": 2, "endLine": 2, "q": masked}]
            answer["sidor"][1]["form"] = False
        if step == "review":
            answer["checklist"][0]["refs"] = [test_integrated.ref(1)]
        return answer

    snapshots = []

    def observe(run, *args):
        publish(run, *args)
        snapshots.append(load(run / "preview.json"))

    pilot["reply"] = reply
    monkeypatch.setattr(preview, "publish", observe)
    run = pipeline_run.main(pilot["args"])
    final = load(run / "bundle.json")["krav"]
    assert len(snapshots[0]["rows"]) == len(final) == 2
    shown = snapshots[0]["rows"][1]["refs"][0]
    printed = final[1]["refs"][0]
    assert shown["q"] == masked and printed["q"] == "Fast tillägg 17295 kr"
    assert "17295" not in json.dumps([snapshots[0]["rows"], pilot["requests"]])
    lines = load(run / "b/lines/D2.json")
    assert shown["boxes"] == resolve_quote(lines, printed["p"], printed["q"], printed["line"], printed["endLine"])


def test_mask_ending_a_quote_selects_the_right_amount_without_disclosing_it_over_http(live):
    client, run = live
    clear(run)
    lines = [[], [[0, 0, 100, 4, "Avdrag 413 kr, fast tillägg 17295 kr"]]]
    save(run / "b/lines/D1.json", lines)
    masked = REF | {"line": 1, "endLine": 1, "q": "fast tillägg [belopp maskerat]"}
    row = {"text": "Fast tillägg [belopp maskerat]", "refs": [masked, masked | {"q": "Okänt [belopp maskerat]"}]}
    tally = TALLY | {"what": "Tillägg 17295 kr", "how": "Avdrag 413 kr", "src": masked, "refs": [masked]}
    publish(run, [row], 1, 3, [tally])
    code, _, body = client("GET", STATUS)
    assert code == 200
    [shown] = json.loads(body)["preview"]["rows"]
    assert "17295" not in json.dumps(shown)
    assert shown["text"] == row["text"]
    [quote] = shown["refs"]
    assert quote["q"] == masked["q"]
    assert quote["boxes"] == resolve_quote(lines, 2, "fast tillägg 17295", 1, 1)
    assert json.loads(body)["preview"]["tallies"] == [
        {"what": "Tillägg [belopp maskerat] kr", "how": "Avdrag [belopp maskerat] kr", "n": 6,
         "countSource": True, "refs": [quote]}]


def test_masked_workbook_is_indexed_once_per_attempt(live, monkeypatch):
    from pipeline import check

    _, run = live
    clear(run)
    original, visits = check._workbook_view, []

    def observe(pages):
        visits.append(len(pages))
        return original(pages)

    monkeypatch.setattr(check, "_workbook_view", observe)
    save(run / "b/lines/D1.json", [[], [[0, i, 100, 4, f"Tillägg {1000+i} kr"] for i in range(10)]])
    rows = [{"text": "Tillägg", "refs": [REF | {"line": i, "endLine": i, "q": "Tillägg [belopp maskerat] kr"}]}
            for i in range(1, 11)]
    publish(run, rows[:3], 1, 3)
    publish(run, rows, 2, 3)
    assert len(load(run / "preview.json")["rows"]) == 10
    assert visits == [2]
    clear(run)
    publish(run, rows, 2, 3)
    assert visits == [2, 2]


def test_retry_before_first_lock_is_conditional_on_the_reader_still_not_having_started(tmp_path, monkeypatch):
    run = tmp_path / "runs/test/r1"
    (tmp_path / "projects/test/tender").mkdir(parents=True)
    save(run / "log.txt", "")
    srv = started(tmp_path)
    try:
        client, _ = logged_in(srv)
        header = {"X-Reading-Attempt": client("GET", STATUS)[1]["X-Reading-Attempt"]}
        assert header["X-Reading-Attempt"] == "unstarted"
        monkeypatch.setattr(actions, "start", lambda *_: save(run / "lock", "42"))
        assert client("POST", URL + "/retry", headers=header)[0] == 202
        assert client("POST", URL + "/retry", headers=header)[0] == 409
    finally:
        srv.shutdown()
        srv.server_close()


@pytest.mark.parametrize("integrated", [False, True])
def test_cancel_signals_its_reader_while_an_unrelated_upload_is_starting(tmp_path, monkeypatch, integrated):
    projects, runs = tmp_path / "projects", tmp_path / "runs"
    run = runs / "test/r1"
    source(run)
    save(run / "run.json", {"settings": {"integrated": {}} if integrated else {}})
    starting, release = threading.Event(), threading.Event()
    signals = []

    def paused(*_):
        starting.set()
        assert release.wait(10)

    monkeypatch.setattr(actions, "start", paused)
    monkeypatch.setattr(os, "kill", lambda pid, sig: signals.append((pid, sig)))
    body = b'--part\r\nContent-Disposition: form-data; name="file"; filename="Other.csv"\r\n\r\nA\r\n--part--\r\n'
    with reading(run, integrated), ThreadPoolExecutor(2) as pool:
        if integrated:
            publish(run, [ROW], 1, 3)
        upload = pool.submit(actions.upload, projects, runs, "other", "multipart/form-data; boundary=part",
                             len(body), io.BytesIO(body), "Other", "test")
        try:
            assert starting.wait(3)
            pool.submit(actions.cancel, run, actions.attempt(run)).result(timeout=2)
            assert signals == [(os.getpid(), signal.SIGTERM)]
            assert not (run / "preview.json").exists()
            assert bool(list(run.glob(".preview-cancelled-*"))) == integrated
            # The starting project itself remains protected even before its process holds the PID lock.
            store = Store(runs, tmp_path / "state")
            with pytest.raises(actions.Refused) as refused:
                pool.submit(actions.remove, projects, store, "other", "test").result(timeout=2)
            assert refused.value.status == 409
        finally:
            release.set()
            upload.result()


def test_same_project_retry_waits_for_cancel_cleanup_even_after_the_reader_exits(tmp_path, monkeypatch):
    projects, runs = tmp_path / "projects", tmp_path / "runs"
    run = runs / "test/r1"
    source(run)
    (projects / "test/tender").mkdir(parents=True)
    signalled, release = threading.Event(), threading.Event()
    retrying, started_again = threading.Event(), threading.Event()

    def signal_reader(pid, sig):
        assert (pid, sig) == (os.getpid(), signal.SIGTERM)
        signalled.set()
        assert release.wait(10)

    def start_again(*_):
        started_again.set()
        save(run / "preview.json", {"attempt": "next"})

    def retry():
        retrying.set()
        actions.retry(projects, runs, run, actions.attempt(run))

    monkeypatch.setattr(os, "kill", signal_reader)
    monkeypatch.setattr(actions, "start", start_again)
    with ThreadPoolExecutor(2) as pool:
        try:
            with pytest.raises(InterruptedError), reading(run, True):
                publish(run, [ROW], 1, 3)
                cancel = pool.submit(actions.cancel, run, actions.attempt(run))
                assert signalled.wait(3)
                raise InterruptedError
            resumed = pool.submit(retry)
            assert retrying.wait(3)
            assert not started_again.wait(0.2)
        finally:
            release.set()
        cancel.result()
        resumed.result()
    assert load(run / "preview.json") == {"attempt": "next"}


def test_malformed_snapshot_never_interrupts_progress_or_serves_a_page(live):
    client, run = live
    path = run / "preview.json"
    old = load(path)
    row = old["rows"][0]
    ref = row["refs"][0]
    tally = {"what": "Laddboxar", "n": 6, "how": "Enligt beskrivningen", "countSource": True, "refs": [ref]}
    for bad in ({"private": "secret"}, {"tallies": None}, {"tallies": [None]}, {"tallies": [tally | {"posts": []}]},
                {"tallies": [tally | {"countSource": "false"}]},
                *({"tallies": [tally | {"n": n}]} for n in (False, -1, "6", float("inf"))),
                {"tallies": [tally | {"what": ""}]}, {"tallies": [tally | {"how": 1}]},
                {"tallies": [tally | {"refs": []}]}, {"tallies": [tally | {"refs": [ref | {"extra": "private"}]}]},
                {"rows": None}, {"rows": [None]}, {"docs": None}, {"docs": []}, {"processed": -1},
                {"rows": [row | {"private": "secret"}]}, {"rows": [row | {"refs": None}]},
                {"rows": [row | {"refs": [ref | {"boxes": [[0, 1, 2]]}]}]}):
        save(path, old | bad)
        code, _, body = client("GET", STATUS)
        assert code == 200 and json.loads(body)["running"] and "preview" not in json.loads(body)
        assert client("GET", page(old))[0] == 404
    publish(run, [ROW], 2, 3)
    assert json.loads(client("GET", STATUS)[2])["preview"]["processed"] == 2


def test_accepted_cancel_revokes_even_a_replacement_in_flight(live, monkeypatch):
    client, run = live
    path = run / "preview.json"
    old = load(path)
    calls = []
    monkeypatch.setattr(os, "kill", lambda pid, sig: calls.append((pid, sig)))
    assert client("POST", URL + "/cancel", headers={"X-Reading-Attempt": "old"})[0] == 409
    assert calls == []
    replace = Path.replace

    def cancel_before_replace(self, target):
        assert target == path
        pending = self.read_bytes()
        header = {"X-Reading-Attempt": old["attempt"]}
        assert client("POST", URL + "/cancel", headers=header)[0] == 202
        # Simulate the worker already writing the next file when cleanup removed the previous one.
        self.write_bytes(pending)
        result = replace(self, target)
        assert "preview" not in json.loads(client("GET", STATUS)[2])
        assert client("GET", page(old))[0] == 404
        return result

    monkeypatch.setattr(Path, "replace", cancel_before_replace)
    publish(run, [ROW, ROW], 2, 3)
    assert not path.exists()
    clear(run)
    publish(run, [ROW], 3, 3)
    assert not path.exists()
    assert calls == [(os.getpid(), signal.SIGTERM)]


@pytest.mark.parametrize("metadata", [True, False])
def test_cancel_before_first_group_does_not_revoke_a_retry(tmp_path, monkeypatch, metadata):
    run = tmp_path / "runs/test/r1"
    source(run)
    if metadata:
        save(run / "run.json", {"settings": {"integrated": {"experiment": "test"}}})
    srv = started(tmp_path)
    try:
        client, _ = logged_in(srv)
        monkeypatch.setattr(os, "kill", lambda *_: None)
        with pytest.raises(InterruptedError), reading(run):
            old = client("GET", URL)[1]["X-Reading-Attempt"]
            assert client("POST", URL + "/cancel", headers={"X-Reading-Attempt": old})[0] == 202
            publish(run, [ROW], 1, 3)
            assert not (run / "preview.json").exists()
            raise InterruptedError
        with reading(run):
            clear(run)
            publish(run, [ROW], 1, 3)
            assert json.loads(client("GET", STATUS)[2])["preview"]["attempt"] != old
            assert not list(run.glob(".preview-cancelled-*"))
    finally:
        srv.shutdown()
        srv.server_close()


def test_removing_a_dead_reader_does_not_make_its_pid_look_live(tmp_path, monkeypatch):
    run = tmp_path / "runs/test/r1"
    source(run)
    save(tmp_path / "projects/test/upload.json", {"name": "Test"})
    save(run / "lock", str(os.getpid()))
    event(run, "run", "start")
    publish(run, [ROW], 1, 3)
    old = load(run / "preview.json")
    srv = started(tmp_path)
    try:
        client, _ = logged_in(srv)
        rename = Path.rename
        observed = []

        def watch(self, target):
            if self == run.parent:
                status = json.loads(client("GET", STATUS)[2])
                observed.append((status["running"], "preview" in status, client("GET", page(old))[0]))
            return rename(self, target)

        monkeypatch.setattr(Path, "rename", watch)
        assert client("DELETE", "/api/projects/test")[0] == 204
        assert observed == [(False, False, 404)]
    finally:
        srv.shutdown()
        srv.server_close()


def test_preview_is_opt_in_read_only_and_only_cited_pages_are_served(live):
    client, run = live
    anon = Client(client.port)
    snapshot = load(run / "preview.json")
    url = page(snapshot)
    for path in (STATUS, url):
        assert anon("GET", path)[0] == 401
        assert client("GET", path)[1]["Cache-Control"] == "no-store"
    assert client("POST", url)[0] == 404
    assert "preview" not in json.loads(client("GET", URL)[2])
    assert json.loads(client("GET", STATUS)[2])["preview"] == snapshot
    assert json.loads(client("GET", URL + "?preview=" + snapshot["version"])[2])["preview"] == snapshot["version"]
    status, headers, body = client("GET", url)
    assert (status, headers["Content-Type"], body) == (200, "image/webp", b"cited")
    for other in (url[:-1] + "1", url.replace("D1&p=2", "D2&p=1"), url.replace("D1", "..%2fD1"),
                  url.replace(snapshot["attempt"], "old"), url.replace("/test/", "/other/"),
                  url.replace("/r1/", "/r2/"), url.replace("/r1/", "/.%2fr1/"), url + "&d=D2"):
        assert client("GET", other)[0] == 404
    for method, path in (("GET", "/api/projects/test"), ("GET", "/b/test/pages/D1-2.webp"),
                         ("POST", "/api/projects/test/changes")):
        assert client(method, path)[0] == 404
    assert not (run / "bundle.json").exists() and not (run / "report.json").exists()
    image = run / "b/pages/D1-2.webp"
    image.unlink()
    image.symlink_to(run / "intake.json")
    assert client("GET", url)[0] == 403


def test_publication_is_atomic_and_a_late_group_cannot_replace_newer_progress(live, monkeypatch):
    client, run = live
    path = run / "preview.json"
    old = load(path)
    replace = Path.replace
    observations = []

    def watch(self, target):
        observations.append((self.parent, target, json.loads(client("GET", STATUS)[2])["preview"]))
        return replace(self, target)

    monkeypatch.setattr(Path, "replace", watch)
    publish(run, [ROW, ROW], 2, 3)
    now = load(path)
    publish(run, [ROW], 1, 3)
    assert observations == [(run, path, old)]
    assert now["version"] != old["version"] and now["attempt"] == old["attempt"]
    assert now["processed"] == 2 and len(now["rows"]) == 2
    assert json.loads(client("GET", URL + "?preview=" + old["version"])[2])["preview"] == now
    clear(run)
    clear(run)
    assert not path.exists()
    assert "preview" not in json.loads(client("GET", STATUS)[2])
    assert client("GET", page(now))[0] == 404


def test_a_failed_write_leaves_the_previous_list_intact_and_a_broken_snapshot_can_be_replaced(live, monkeypatch):
    client, run = live
    path = run / "preview.json"
    old = load(path)

    def full(self, target):
        raise OSError("no space")

    with monkeypatch.context() as mp:
        mp.setattr(Path, "replace", full)
        publish(run, [ROW, ROW], 2, 3)
    assert json.loads(client("GET", STATUS)[2])["preview"] == old
    path.write_text("{")
    assert "preview" not in json.loads(client("GET", STATUS)[2])
    publish(run, [ROW, ROW], 2, 3)
    assert json.loads(client("GET", STATUS)[2])["preview"]["processed"] == 2


@pytest.mark.parametrize("stale", ["cancelled", "failed", "done", "stopped", "refused", "newer", "finished",
                                   "pinned", "wrong project", "wrong run", "broken"])
def test_a_stale_snapshot_and_its_sources_are_absent_even_while_the_process_holds_the_lock(live, stale):
    client, run = live
    path = run / "preview.json"
    old = load(path)
    if stale == "newer":
        (run.parent / "r2").mkdir()
    elif stale in ("finished", "pinned"):
        result = run if stale == "finished" else run.parent / "r0"
        save(result / "bundle.json", {})
        save(result / "report.json", {})
    elif stale == "wrong project":
        save(path, old | {"slug": "other"})
    elif stale == "wrong run":
        save(path, old | {"run_id": "r0"})
    elif stale == "broken":
        path.write_text("{")
    else:
        event(run, "run", "end", outcome=stale)
    assert "preview" not in json.loads(client("GET", STATUS)[2])
    assert client("GET", page(old))[0] == 404


def test_a_retry_with_the_same_run_id_rejects_the_previous_attempt_and_its_page_url(tmp_path, monkeypatch):
    run = tmp_path / "runs/test/r1"
    source(run)
    srv = started(tmp_path)
    try:
        client, _ = logged_in(srv)
        monkeypatch.setattr(os, "kill", lambda *_: pytest.fail("stale cancel signalled the retry"))
        with pytest.raises(InterruptedError), reading(run):
            publish(run, [ROW], 1, 3)
            raise InterruptedError
        previous = load(run / "preview.json")
        header = {"X-Reading-Attempt": previous["attempt"]}
        assert "preview" not in json.loads(client("GET", STATUS)[2])
        assert client("POST", URL + "/retry", headers=header)[0] == 409
        with reading(run):
            assert client("POST", URL + "/cancel", headers=header)[0] == 409
            assert "preview" not in json.loads(client("GET", STATUS)[2])
            publish(run, [ROW], 1, 3)
            now = json.loads(client("GET", STATUS)[2])["preview"]
            assert now["attempt"] != previous["attempt"]
            assert client("GET", page(previous))[0] == 404
            assert client("GET", page(now))[2] == b"cited"
    finally:
        srv.shutdown()
        srv.server_close()


def test_identical_stored_answers_rebuild_byte_for_byte_with_or_without_the_preview(world):
    run = pipeline_run.main(world["args"])
    sent = len(world["sent"])
    before = pipeline_run.rebuild(run)
    with reading(run):
        ref = REF | {"d": "D2", "p": 1, "q": "Laddbox 11 kW"}
        publish(run, [{"text": ref["q"], "refs": [ref]}], 2, 2)
        assert load(run / "preview.json")["rows"]
        assert pipeline_run.rebuild(run) == before
        clear(run)
        assert pipeline_run.rebuild(run) == before
    assert len(world["sent"]) == sent
