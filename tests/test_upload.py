"""An upload and its reading, driven over real HTTP: the API in a thread, pipeline/run.py as the process the API starts,
and the AI gateway as a stand-in on this machine whose model answers {} to every step (tests/standin.py). The
stand-in can hold a step's request until it is let go, refuse it as the AI gateway refuses, or pass on Google's refusal
of the AI gateway's account. Every file here is invented."""
import contextlib
import hashlib
import http.client
import io
import json
import os
import random
import shlex
import signal
import subprocess
import sys
import threading
import time
import types
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from client import logged_in  # noqa: E402
from standin import PROVIDER, REFUSED, Gateway  # noqa: E402
from standin_identity import Identity  # noqa: E402
from test_broken import changed_after_zipping, mismatched, workbook  # noqa: E402
from test_rerun import pdf  # noqa: E402
from test_scans import drawn  # noqa: E402

from api import serve  # noqa: E402
from api.identity import Google  # noqa: E402
from api.reading import CHUNK, MAX_PART_HEAD  # noqa: E402
from api.store import Store  # noqa: E402

SPEC = pdf(["Arbetet omfattar 14 laddboxar."])
TENDER = [("Beskrivning.pdf", SPEC), ("kopia/Beskrivning.pdf", SPEC), ("Plan garage.dwg", b"\x00dwg"),
          ("Trasig.pdf", b"not a pdf")]
BOUNDARY = b"estim-test-boundary"
DELIMITER = b"\r\n--" + BOUNDARY                          # what ends a part's bytes


def head(name: str) -> bytes:
    """The header of a file part, as a browser writes it."""
    return (f'Content-Disposition: form-data; name="file"; filename="{name}"\r\n'
            'Content-Type: application/octet-stream').encode()


def opening(part_head: bytes) -> bytes:
    """What comes before a part's bytes in the body."""
    return b"--" + BOUNDARY + b"\r\n" + part_head + b"\r\n\r\n"


def multipart(parts: list[tuple[bytes, bytes]]) -> bytes:
    """A multipart/form-data body of these parts, each its header and its bytes."""
    return b"".join(opening(h) + raw + b"\r\n" for h, raw in parts) + b"--" + BOUNDARY + b"--\r\n"


class Api:
    """The API on a data folder, over HTTP, logged in as an invented account."""

    def __init__(self, data: Path, email: str = "testa@example.com", google: Google | None = None):
        self.data = data
        self.srv = serve.server(Store(data / "runs", data / "state"), data / "projects", google=google)
        threading.Thread(target=self.srv.serve_forever, args=(0.01,), daemon=True).start()
        self.client = logged_in(self.srv, email)[0]

    def raw(self, method: str, path: str, body: bytes | None = None, ctype: str = "") -> tuple[int, bytes]:
        status, _, data = self.client.raw(method, path, body, {"Content-Type": ctype or None})
        return status, data

    def call(self, method: str, path: str, body: bytes | None = None, ctype: str = "") -> tuple[int, dict]:
        status, data = self.raw(method, path, body, ctype)
        return status, json.loads(data)

    def upload(self, slug: str, files: list[tuple[str, bytes]], query: str = "") -> tuple[int, dict]:
        return self.send(slug, multipart([(head(name), raw) for name, raw in files]), query)

    def send(self, slug: str, body: bytes, query: str = "") -> tuple[int, dict]:
        return self.call("POST", f"/api/projects/{slug}{query}", body,
                         f"multipart/form-data; boundary={BOUNDARY.decode()}")

    def begin(self, slug: str, length: int) -> http.client.HTTPConnection:
        """An upload of a body of length bytes whose headers are sent: the test sends the body with send and reads the
        answer with getresponse."""
        c = self.client
        conn = http.client.HTTPConnection("127.0.0.1", c.port, timeout=30)
        conn.putrequest("POST", f"/api/projects/{slug}")
        for k, v in {"Origin": c.origin, "Cookie": f"{c.name}={c.cookie}", "Content-Length": str(length),
                     "Content-Type": f"multipart/form-data; boundary={BOUNDARY.decode()}"}.items():
            conn.putheader(k, v)
        conn.endheaders()
        return conn

    def status(self, slug: str, run_id: str) -> dict:
        """The run's status less the server's time, which each answer has anew."""
        said = self.call("GET", f"/api/projects/{slug}/runs/{run_id}")[1]
        return {k: v for k, v in said.items() if k != "now"}

    def ended(self, slug: str, run_id: str) -> dict:
        """The run's status once no process reads it."""
        until = time.monotonic() + 60
        while (s := self.status(slug, run_id))["running"] or not s["events"]:
            assert time.monotonic() < until, s
            time.sleep(0.05)
        return s

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


def written(data: Path, slug: str, run_id: str) -> list[dict]:
    """The events as the pipeline wrote them in the run folder, each with its why."""
    return [json.loads(line) for line in (data / "runs" / slug / run_id / "events.jsonl").read_text().splitlines()]


def until(check, seconds: float = 30):
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end
        time.sleep(0.02)


def files(folder: Path) -> dict:
    """{path: bytes} of every file under folder."""
    return {p: p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def stop_readings(data: Path) -> None:
    """Kill each process the API started on data, reading or waiting to, so a failed test leaves none behind."""
    found = subprocess.run(["pgrep", "-f", "--", f"--runs {data / 'runs'}"], capture_output=True, text=True).stdout
    for pid in map(int, found.split()):
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, signal.SIGKILL)


@pytest.fixture
def world(tmp_path, monkeypatch):
    """$ESTIM_DATA with no answer-key manifest, the stand-in AI gateway, and the API; the process the API starts
    takes the environment."""
    data = tmp_path / "data"
    (data / "runs").mkdir(parents=True)
    gw = Gateway(data / "runs")
    monkeypatch.setenv("ESTIM_DATA", str(data))
    monkeypatch.setenv("AI_GATEWAY_URL", f"http://127.0.0.1:{gw.srv.server_address[1]}")
    monkeypatch.setenv("AI_GATEWAY_TOKEN", "caller-token")
    api = Api(data)
    yield api, gw, data
    stop_readings(data)
    gw.close()
    api.close()


@pytest.fixture
def east_of_utc():
    """The API's local time hours off UTC, whatever this machine's is."""
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("TZ", "Asia/Kolkata")
        time.tzset()
        yield
    time.tzset()


@pytest.fixture(scope="module")
def read_through_a_restart(tmp_path_factory):
    """The invented tender uploaded and read to the end. The API stops while the frame's request is under way, and
    another API on the same folders sees the reading to its end."""
    data = tmp_path_factory.mktemp("restart") / "data"
    (data / "runs").mkdir(parents=True)
    gw, google = Gateway(data / "runs"), Identity()          # its own: the one of each test starts empty
    gw.hold.add("frame")
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("ESTIM_DATA", str(data))
        mp.setenv("AI_GATEWAY_URL", f"http://127.0.0.1:{gw.srv.server_address[1]}")
        mp.setenv("AI_GATEWAY_TOKEN", "caller-token")
        first = Api(data, google=google.google())
        status, made = first.upload("brf-test", TENDER)
        assert status == 202 and made["slug"] == "brf-test"
        until(lambda: "frame" in gw.steps())
        before = first.status("brf-test", made["run_id"])
        first.close()
        api = Api(data, "andra@example.com", google.google())
        gw.go.set()
        yield api, gw, data, made["run_id"], before
    stop_readings(data)
    gw.close()
    api.close()
    google.close()


def test_the_check_names_each_file_with_its_kind_and_pages_a_duplicate_and_why_a_file_is_not_read(
        read_through_a_restart):
    api, _, _, run_id, _ = read_through_a_restart
    assert api.ended("brf-test", run_id)["files"] == [
        {"name": "Beskrivning.pdf", "bytes": len(SPEC), "kind": "pdf", "pages": 1},
        {"name": "Plan garage.dwg", "bytes": 4, "kind": "unread", "pages": 0,
         "why": "a DWG drawing is not read; as a PDF it is", "reason": "dwg"},
        {"name": "Trasig.pdf", "bytes": 9, "kind": "unread", "pages": 0,
         "why": "the file cannot be opened: Failed to load document (PDFium: Data format error).", "reason": "broken"},
        {"name": "kopia/Beskrivning.pdf", "bytes": len(SPEC), "kind": "duplicate", "pages": 0,
         "duplicate_of": "Beskrivning.pdf"}]


def test_no_model_request_is_made_before_the_check_is_stored(read_through_a_restart):
    api, gw, _, run_id, _ = read_through_a_restart
    api.ended("brf-test", run_id)
    assert gw.asked and all(stored for _, stored in gw.asked)


def test_the_events_are_the_ones_the_pipeline_wrote_in_order_after_the_api_was_restarted(read_through_a_restart):
    """The API that saw the start stopped during the frame; the one started after tells every event the pipeline wrote,
    in the order of its file: each step's start and end, the four closing steps side by side, and the run's end. The
    finished reading is the project's result."""
    api, _, data, run_id, before = read_through_a_restart
    after = api.ended("brf-test", run_id)
    run = data / "runs" / "brf-test" / run_id
    assert after["events"] == [{k: v for k, v in json.loads(line).items() if k != "why"}
                               for line in (run / "events.jsonl").read_text().splitlines()]
    assert after["events"][:len(before["events"])] == before["events"] and before["running"]
    told = [(e["step"], e["event"]) for e in after["events"]]
    assert told[:9] == [("run", "start"), ("guard", "start"), ("guard", "end"), ("intake", "start"),
                        ("intake", "end"), ("list-1", "start"), ("list-1", "end"), ("frame", "start"), ("frame", "end")]
    last = ("review-a", "review-b", "antal", "docs-1")
    assert sorted(told[9:-3]) == sorted((s, e) for s in last for e in ("start", "end"))
    assert told[-3:] == [("check", "start"), ("check", "end"), ("run", "end")]
    assert after["events"][-1]["outcome"] == "done"
    status, bundle = api.call("GET", "/api/projects/brf-test")
    assert status == 200 and bundle["meta"]["id"] == "brf-test"


def test_a_status_says_the_server_s_time_which_the_app_counts_a_step_s_time_against(read_through_a_restart):
    api, _, _, run_id, _ = read_through_a_restart
    before = datetime.now(UTC).replace(microsecond=0)
    said = api.call("GET", f"/api/projects/brf-test/runs/{run_id}")[1]
    assert before <= datetime.fromisoformat(said["now"]) <= datetime.now(UTC)


@pytest.mark.parametrize("name", ["../ute.pdf", "/tmp/ute.pdf", "a/../../ute.pdf", "a/./ute.pdf", "a//ute.pdf", "..",
                                  "", "a\\..\\ute.pdf"])
def test_a_file_name_that_would_leave_the_tender_folder_is_refused_and_nothing_is_stored(world, tmp_path, name):
    api, gw, data = world
    before = files(tmp_path)
    status, said = api.upload("brf-test", [("Beskrivning.pdf", SPEC), (name, SPEC)])
    assert status == 400 and "not a path inside the tender folder" in said["error"]
    assert files(tmp_path) == before and not (data / "projects" / "brf-test").exists() and gw.asked == []
    assert [p.name for p in (data / "projects").iterdir()] == []


@pytest.mark.parametrize("slug", ["%2e%2e%2fute", ".ute", "Brf%20Test"])
def test_a_project_name_that_is_not_a_plain_slug_is_refused_and_nothing_is_stored(world, tmp_path, slug):
    api, gw, _ = world
    before = files(tmp_path)
    status, said = api.upload(slug, [("Beskrivning.pdf", SPEC)])
    assert status == 400 and "slug" in said["error"]
    assert files(tmp_path) == before and gw.asked == []


@pytest.mark.usefixtures("east_of_utc")
def test_files_of_a_few_mib_are_stored_byte_for_byte_wherever_they_end_against_the_pieces_an_upload_is_read_in(world):
    """The API reads an upload in pieces of CHUNK bytes. Six files of about a MiB each end so that the delimiter after
    each starts exactly on a piece's edge, a byte either side of it, or is cut by the edge half way, after all but its
    last byte, or just after it. The run is named by the time in UTC."""
    api, _, data = world
    shifts = [0, -1, 1, -len(DELIMITER) // 2, 1 - len(DELIMITER), -len(DELIMITER)]
    sent, at, rand = [], 0, random.Random(81)
    for i, shift in enumerate(shifts):
        at += len(opening(head(f"D{i + 1}.bin")))
        sent.append((f"D{i + 1}.bin", rand.randbytes((i + 1) * CHUNK + shift - at)))
        at = (i + 1) * CHUNK + shift + 2
    body = multipart([(head(name), raw) for name, raw in sent])
    assert [body.index(raw) + len(raw) - (i + 1) * CHUNK for i, (_, raw) in enumerate(sent)] == shifts
    before = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    status, made = api.send("brf-test", body)
    assert status == 202 and before <= made["run_id"] <= datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    tender = data / "projects" / "brf-test" / "tender"
    assert files(tender) == {tender / name: raw for name, raw in sent}


def test_a_file_is_stored_as_its_bytes_come_in_and_not_held_until_the_upload_has_ended(world):
    """So an upload of 4 GiB never sits in memory: the first file is on disk while the end of the second is on its
    way."""
    api, _, data = world
    rand = random.Random(82)
    first, second = rand.randbytes(5 * CHUNK // 2), rand.randbytes(2 * CHUNK)
    body = multipart([(head("D1.bin"), first), (head("D2.bin"), second)])
    upload = api.begin("brf-test", len(body))
    try:
        upload.send(body[:-100])
        until(lambda: first in files(data / "projects").values(), 10)
        upload.send(body[-100:])
        status = upload.getresponse().status
    finally:
        upload.close()
    tender = data / "projects" / "brf-test" / "tender"
    assert status == 202 and files(tender) == {tender / "D1.bin": first, tender / "D2.bin": second}


def test_an_upload_that_takes_longer_than_the_limit_is_stored_while_its_pieces_keep_coming(world, monkeypatch):
    """The limit counts from the last piece and not from the start, so a slow line's upload of any size ends well; the
    test shortens it to a second and pauses half of one between the pieces."""
    api, _, data = world
    monkeypatch.setattr(serve.Handler, "timeout", 1)
    raw = random.Random(81).randbytes(3 * CHUNK)
    body = multipart([(head("D1.bin"), raw)])
    upload = api.begin("brf-test", len(body))
    t = time.monotonic()
    try:
        for i in range(6):
            upload.send(body[len(body) * i // 6:len(body) * (i + 1) // 6])
            time.sleep(0.5)
        status = upload.getresponse().status
    finally:
        upload.close()
    tender = data / "projects" / "brf-test" / "tender"
    assert status == 202 and files(tender) == {tender / "D1.bin": raw} and time.monotonic() - t > 2


def test_an_upload_whose_pieces_stop_for_longer_than_the_limit_is_closed_unanswered_and_leaves_nothing(
        world, monkeypatch, capsys):
    api, _, data = world
    monkeypatch.setattr(serve.Handler, "timeout", 1)
    body = multipart([(head("D1.bin"), random.Random(81).randbytes(3 * CHUNK))])
    upload = api.begin("brf-test", len(body))
    try:
        upload.send(body[:CHUNK])
        assert upload.sock.recv(1) == b""
    finally:
        upload.close()
    assert not (data / "projects").exists() or list((data / "projects").iterdir()) == []
    assert "Request timed out" in capsys.readouterr().err


def long_head(size: int) -> tuple[bytes, bytes]:
    """A file part's header of size bytes, and before it a file whose bytes put that header's end exactly on the edge
    of the first piece the upload is read in, so its blank line has not come in when the piece is read."""
    padded = head("D2.bin") + b"\r\nX-Pad: "
    padded += b"x" * (size - len(padded))
    return padded, random.Random(83).randbytes(CHUNK - len(opening(head("D1.bin"))) - len(DELIMITER + b"\r\n") - size)


def test_a_part_header_that_fills_its_limit_up_to_a_piece_s_edge_is_read(world):
    api, _, data = world
    second, first = long_head(MAX_PART_HEAD)
    body = multipart([(head("D1.bin"), first), (second, SPEC)])
    assert body.index(second) + len(second) == CHUNK
    assert api.send("brf-test", body)[0] == 202
    tender = data / "projects" / "brf-test" / "tender"
    assert files(tender) == {tender / "D1.bin": first, tender / "D2.bin": SPEC}


def test_a_part_header_past_its_limit_is_refused_and_nothing_is_stored(world, tmp_path):
    """A part's header may hold MAX_PART_HEAD bytes in memory and no more."""
    api, gw, _ = world
    second, first = long_head(MAX_PART_HEAD + 1)
    before = files(tmp_path)
    assert api.send("brf-test", multipart([(head("D1.bin"), first), (second, SPEC)]))[0] == 400
    assert files(tmp_path) == before and gw.asked == []


def test_a_file_name_that_is_not_utf_8_is_stored_with_its_bytes(world):
    """A browser writes the name in UTF-8; a name in Latin-1 is taken with the byte UTF-8 lacks replaced."""
    api, _, data = world
    latin = 'Content-Disposition: form-data; name="file"; filename="Ritning \xe5.pdf"'.encode("latin-1")
    assert api.send("brf-test", multipart([(latin, SPEC)]))[0] == 202
    assert list(files(data / "projects" / "brf-test" / "tender").values()) == [SPEC]


def test_an_upload_to_a_name_another_upload_took_while_it_came_in_is_refused_and_leaves_the_other_as_it_is(world):
    """The app then uploads under the next name."""
    api, _, data = world
    late = multipart([(head("Sen.pdf"), SPEC)])
    upload = api.begin("brf-test", len(late))
    try:
        upload.send(late[:-1])
        until(lambda: (data / "projects").is_dir() and any((data / "projects").iterdir()))
        assert api.upload("brf-test", TENDER)[0] == 202
        upload.send(late[-1:])
        answer = upload.getresponse()
        status, said = answer.status, json.loads(answer.read())
    finally:
        upload.close()
    assert status == 409 and "exists" in said["error"]
    tender = data / "projects" / "brf-test" / "tender"
    assert files(tender) == {tender / name: raw for name, raw in TENDER}
    assert [p.name for p in (data / "projects").iterdir()] == ["brf-test"]


@contextlib.contextmanager
def cannot_start(way: str, data: Path, tmp_path: Path) -> Iterator[str]:
    """While it holds, a reading cannot start: its run's folder cannot be made (a full or read-only data disk), its
    process cannot be started (the Python the server runs from is gone), the process ends before it begins (a Python
    without the pipeline's packages), or it has not begun in its time (a disk that stopped answering), and is stopped,
    also when it ends by itself the moment its time is up. Yields what the server's log says why."""
    with pytest.MonkeyPatch.context() as mp:
        if way == "folder":
            (data / "runs").chmod(0o555)
            try:
                yield f"PermissionError: [Errno 13] Permission denied: '{data / 'runs' / 'brf-test'}'"
            finally:
                (data / "runs").chmod(0o755)
            return
        python, pid = tmp_path / "python", tmp_path / "pid"
        if way == "hangs":
            python.write_text(f"#!/bin/sh\necho $$ > {pid}\nexec sleep 600\n")
            python.chmod(0o755)
            mp.setattr(sys, "executable", str(python))
            mp.setattr("api.reading.BEGIN", 1)
            yield "had not begun after 1 s, so it was stopped"
            assert not alive(int(pid.read_text()))
            return
        if way == "ends as its time is up":
            python.write_text(f"#!/bin/sh\necho $$ > {pid}\nexec sleep 600\n")
            python.chmod(0o755)
            mp.setattr(sys, "executable", str(python))
            mp.setattr("api.reading.BEGIN", 1)
            began: list[float] = []

            def clock() -> float:
                now = time.monotonic()
                if not began:
                    began.append(now)
                elif now > began[0] + 1 and alive(int(pid.read_text())):
                    os.kill(int(pid.read_text()), signal.SIGKILL)
                    until(lambda: not alive(int(pid.read_text())))
                return now

            mp.setattr("api.reading.time", types.SimpleNamespace(monotonic=clock, sleep=time.sleep))
            yield "had not begun after 1 s, so it was stopped"
            return
        if way == "ends":
            python.write_text("#!/bin/sh\necho \"ModuleNotFoundError: No module named 'docx'\" >&2\nexit 1\n")
            python.chmod(0o755)
        mp.setattr(sys, "executable", str(python))
        yield ("ModuleNotFoundError: No module named 'docx'" if way == "ends" else
               f"FileNotFoundError: [Errno 2] No such file or directory: '{python}'")


@pytest.mark.parametrize("way", ["folder", "process", "ends", "hangs", "ends as its time is up"])
def test_an_upload_whose_reading_cannot_start_is_refused_keeps_nothing_and_its_name_can_be_sent_again(
        world, tmp_path, capsys, way):
    """The server's log says why; the browser is told only that the reading could not start."""
    api, _, data = world
    with cannot_start(way, data, tmp_path) as why:
        refused = api.upload("brf-test", TENDER)
    assert refused == (503, {"error": "the reading could not start; the server's log says why"})
    assert why in capsys.readouterr().err
    assert [*(data / "projects").iterdir(), *(data / "runs").iterdir()] == []
    assert api.call("GET", "/api/projects") == (200, [])
    status, made = api.upload("brf-test", TENDER)
    assert (status, made["slug"]) == (202, "brf-test")
    assert api.ended("brf-test", made["run_id"])["events"][-1]["outcome"] == "done"


def test_an_upload_whose_reading_takes_more_than_ten_seconds_to_begin_is_answered_once_it_runs(world, tmp_path):
    """As on the first start after an install, while the pipeline's libraries load for the first time. The status the
    app asks next says that the reading runs, not that it stopped."""
    api, gw, _ = world
    gw.hold.add("frame")
    python = tmp_path / "python"
    python.write_text(f"#!/bin/sh\nsleep 11\nexec {shlex.quote(sys.executable)} \"$@\"\n")
    python.chmod(0o755)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(sys, "executable", str(python))
        status, made = api.upload("brf-test", TENDER)
    assert status == 202
    assert api.status("brf-test", made["run_id"])["running"]


def test_a_reading_that_began_and_ended_before_the_api_saw_its_lock_is_kept(world, tmp_path):
    """Only a process that ended before it began is a reading that could not start; one that wrote that it began is
    the reading's own, however soon it ended."""
    api, _, data = world
    began = {"at": "2026-01-01T12:00:00+00:00", "step": "run", "event": "start"}
    python = tmp_path / "python"
    python.write_text(f"#!/bin/sh\necho '{json.dumps(began)}' >> \"$8/$4/$6/events.jsonl\"\n")
    python.chmod(0o755)
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(sys, "executable", str(python))
        status, made = api.upload("brf-test", TENDER)
    assert status == 202
    assert api.status("brf-test", made["run_id"]) == {"run_id": made["run_id"], "running": False, "files": None,
                                                      "events": [began]}
    assert (data / "projects" / "brf-test" / "tender").is_dir()


def test_a_retry_whose_reading_cannot_start_is_refused_and_leaves_the_run_as_it_was(world, tmp_path, capsys):
    api, gw, data = world
    gw.hold.add("frame")
    _, made = api.upload("brf-test", TENDER)
    until(lambda: "frame" in gw.steps())
    run = f"/api/projects/brf-test/runs/{made['run_id']}"
    assert api.call("POST", f"{run}/cancel")[0] == 202
    stopped = api.ended("brf-test", made["run_id"])
    with cannot_start("ends", data, tmp_path) as why:
        status, _ = api.call("POST", f"{run}/retry")
    assert status == 503 and why in capsys.readouterr().err
    assert api.status("brf-test", made["run_id"]) == stopped


def test_an_upload_with_no_file_is_refused_and_makes_no_project(world, tmp_path):
    api, gw, data = world
    before = files(tmp_path)
    status, said = api.upload("brf-test", [])
    assert status == 400 and said["error"] == "the upload holds no file"
    assert files(tmp_path) == before and not (data / "projects" / "brf-test").exists() and gw.asked == []


@pytest.mark.parametrize(("slug", "run_id"), [("brf-test", ".."), ("brf-test", "%2e%2e"), ("brf-test", "."),
                                              ("..", "runs"), ("%2e%2e", "projects")])
def test_a_path_that_is_not_a_run_folder_is_not_found_for_status_cancel_or_retry(world, tmp_path, slug, run_id):
    api, gw, data = world
    (data / "projects" / "brf-test" / "tender").mkdir(parents=True)
    (data / "projects" / "brf-test" / "tender" / "Beskrivning.pdf").write_bytes(SPEC)
    (data / "runs" / "brf-test" / "20260101-120000").mkdir(parents=True)
    before = files(tmp_path)
    for method, tail in [("GET", ""), ("POST", "/cancel"), ("POST", "/retry")]:
        status, said = api.call(method, f"/api/projects/{slug}/runs/{run_id}{tail}")
        assert status == 404 and said["error"].startswith("no run "), method + tail
    assert files(tmp_path) == before and gw.asked == []


def test_the_events_leave_out_a_line_the_pipeline_is_still_writing(world):
    api, _, data = world
    run = data / "runs" / "brf-test" / "20260101-120000"
    run.mkdir(parents=True)
    written = [{"at": "2026-01-01T12:00:00+00:00", "step": "run", "event": "start"},
               {"at": "2026-01-01T12:00:00+00:00", "step": "guard", "event": "start"}]
    (run / "events.jsonl").write_text("".join(json.dumps(e) + "\n" for e in written) + '{"at": "2026-01-01T1')
    assert api.status("brf-test", run.name) == {"run_id": run.name, "running": False, "files": None,
                                                 "events": written}


@pytest.mark.parametrize("taken", ["projects/brf-test/tender/Beskrivning.pdf",
                                   "runs/brf-test/20260101-120000/run.json"])
def test_an_upload_to_a_project_that_exists_is_refused_and_changes_nothing(world, tmp_path, taken):
    api, gw, data = world
    (data / taken).parent.mkdir(parents=True)
    (data / taken).write_bytes(b"{}")
    before = files(tmp_path)
    status, said = api.upload("brf-test", [("Beskrivning.pdf", SPEC)])
    assert status == 409 and "exists" in said["error"]
    assert files(tmp_path) == before and gw.asked == []


def test_cancel_stops_the_process_and_leaves_the_run_folder_as_it_was_and_retry_asks_no_answered_step(world):
    """Cancel during the frame revokes the preview while preserving every saved answer for retry."""
    api, gw, data = world
    gw.answers["list-1"] = {"sidor": [{"d": "D1", "p": 1, "bild": False}],
                            "krav": [{"cat": "arbete", "text": "Montera laddboxar",
                                      "refs": [{"d": "D1", "p": 1, "q": "14 laddboxar"}]}]}
    gw.hold.add("frame")
    _, made = api.upload("brf-test", TENDER)
    until(lambda: "frame" in gw.steps())
    run = data / "runs" / "brf-test" / made["run_id"]
    pid, before = int((run / "lock").read_text()), files(run)
    snapshot = json.loads(before.pop(run / "preview.json"))
    assert snapshot["rows"][0]["refs"][0]["q"] == "14 laddboxar"
    url = f"/api/projects/brf-test/runs/{made['run_id']}/preview/page?attempt={snapshot['attempt']}&d=D1&p=1"
    assert api.client("GET", url)[2] == before[run / "b/pages/D1-1.webp"]
    assert api.call("POST", f"/api/projects/brf-test/runs/{made['run_id']}/cancel")[0] == 202
    stopped = api.ended("brf-test", made["run_id"])
    until(lambda: not alive(pid))
    after = files(run)
    marker = run / f".preview-cancelled-{snapshot['attempt']}"
    assert after.pop(marker) == b""
    assert api.client("GET", url)[0] == 404
    events = run / "events.jsonl"
    assert {p: b for p, b in after.items() if p != events} == {p: b for p, b in before.items() if p != events}
    assert after[events].startswith(before[events])
    assert [json.loads(line) for line in after[events][len(before[events]):].splitlines()] == [stopped["events"][-1]]
    assert stopped["events"][-1] | {"at": ""} == {"at": "", "step": "run", "event": "end", "outcome": "cancelled"}
    gw.hold.clear()
    asked = len(gw.asked)
    assert api.call("POST", f"/api/projects/brf-test/runs/{made['run_id']}/retry")[0] == 202
    assert api.ended("brf-test", made["run_id"])["events"][-1]["outcome"] == "done"
    assert not marker.exists() and not (run / "preview.json").exists()
    assert "frame" in gw.steps(asked) and "list-1" not in gw.steps(asked)


def test_the_list_shows_a_project_being_read_then_stopped_then_finished_by_the_name_it_was_uploaded_with(world):
    """A reading is listed before it has a result, with how its last invocation ended; once finished, it is listed as
    a result. The stand-in's result has no project name, so the list keeps the name the upload gave. The upload keeps
    who made it."""
    api, gw, data = world
    gw.hold.add("frame")
    _, made = api.upload("brf-test", TENDER, "?name=Brf%20L%C3%B6nnen")
    assert json.loads((data / "projects" / "brf-test" / "upload.json").read_text())["by"] == "testa@example.com"
    until(lambda: "frame" in gw.steps())
    run_id = made["run_id"]
    created = json.loads((data / "runs" / "brf-test" / run_id / "run.json").read_text())["created"]
    reading = {"id": "brf-test", "name": "Brf Lönnen", "run_id": run_id, "addedAt": created, "removable": True}
    assert api.call("GET", "/api/projects") == (200, [{**reading, "reading": {"running": True, "end": None}}])
    api.call("POST", f"/api/projects/brf-test/runs/{run_id}/cancel")
    end = api.ended("brf-test", run_id)["events"][-1]
    assert api.call("GET", "/api/projects") == (200, [{**reading, "reading": {"running": False, "end": end}}])
    gw.hold.clear()
    api.call("POST", f"/api/projects/brf-test/runs/{run_id}/retry")
    api.ended("brf-test", run_id)
    status, listed = api.call("GET", "/api/projects")
    assert status == 200 and [(p["id"], p["name"], p["run_id"], "reading" in p) for p in listed] == [
        ("brf-test", "Brf Lönnen", run_id, False)]


def test_a_reading_whose_process_died_is_listed_as_not_read_with_no_end(world):
    api, gw, data = world
    gw.hold.add("frame")
    _, made = api.upload("brf-test", TENDER)
    until(lambda: "frame" in gw.steps())
    os.kill(int((data / "runs" / "brf-test" / made["run_id"] / "lock").read_text()), signal.SIGKILL)
    until(lambda: not api.status("brf-test", made["run_id"])["running"])
    status, listed = api.call("GET", "/api/projects")
    assert status == 200 and [(p["name"], p["reading"]) for p in listed] == [
        ("brf-test", {"running": False, "end": None})]


def scans(n: int) -> bytes:
    """A PDF of n scanned pages with no text layer: intake reads each page from its picture, which takes it a while."""
    page, raw = drawn()[0], io.BytesIO()
    page.save(raw, "PDF", resolution=200, save_all=True, append_images=[page] * (n - 1))
    return raw.getvalue()


def test_a_reading_cut_while_its_files_are_read_in_reads_only_the_files_left_when_it_is_continued(world, workers):
    """The process is killed while intake reads the third file, as on 16 Dec 2026 two intake runs of the largest test
    tender were killed with the session that started them, after 39 minutes, and had kept nothing. Until the reading
    is continued, no process reads it and it has no end and no file check, which the wait screen says as a reading
    stopped unexpectedly whose read part is kept, with a button to go on (gone in app/src/app/reading.ts). Intake
    keeps each PDF in file order once its text is read, and draws no picture of a PDF before all are kept. So it is
    cut once the second is kept, while Tesseract reads the four scanned pages of the third. Retry reads the files
    left: the two kept before the cut are not read again, and every file is read."""
    api, _, data = world
    tender = [("A.pdf", pdf(["Arbetet omfattar 14 laddboxar."])), ("B.pdf", pdf(["Kabelstegar monteras."])),
              ("C.pdf", scans(4))]
    _, made = api.upload("brf-test", tender)
    run = data / "runs" / "brf-test" / made["run_id"]
    until(lambda: (run / "intake" / "D2.json").is_file())
    os.kill(int((run / "lock").read_text()), signal.SIGKILL)
    cut = api.ended("brf-test", made["run_id"])
    assert not (run / "intake.json").is_file()
    assert cut["files"] is None and [(e["step"], e["event"]) for e in cut["events"]] == [
        ("run", "start"), ("guard", "start"), ("guard", "end"), ("intake", "start")]
    assert sorted(p.name for p in (run / "intake").iterdir()) == ["D1.json", "D2.json"]
    assert not list(run.glob("b/pages/*"))
    read_before = {p: (p.stat().st_ino, p.stat().st_mtime_ns) for p in (run / "b" / "lines").iterdir()}
    assert sorted(p.name for p in read_before) == ["D1.json", "D2.json"]
    assert api.call("POST", f"/api/projects/brf-test/runs/{made['run_id']}/retry")[0] == 202
    done = api.ended("brf-test", made["run_id"])
    assert done["events"][-1]["outcome"] == "done"
    assert {p: (p.stat().st_ino, p.stat().st_mtime_ns) for p in read_before} == read_before
    assert [(f["name"], f["kind"], f["pages"]) for f in done["files"]] == [
        ("A.pdf", "pdf", 1), ("B.pdf", "pdf", 1), ("C.pdf", "pdf", 4)]
    assert not (run / "intake").exists()


def test_a_reading_cancelled_while_its_files_are_read_in_leaves_no_process_behind(world, workers):
    """Cancel ends the reading's process at once, and the workers that read the PDFs' pages are not told: each ends
    itself once that process is gone. It is cancelled once the second PDF is kept, while a worker reads the third."""
    api, _, data = world
    tender = [("A.pdf", pdf(["Arbetet omfattar 14 laddboxar."])), ("B.pdf", pdf(["Kabelstegar monteras."])),
              ("C.pdf", scans(4))]
    _, made = api.upload("brf-test", tender)
    run = data / "runs" / "brf-test" / made["run_id"]
    until(lambda: (run / "intake" / "D2.json").is_file())
    found = subprocess.run(["pgrep", "-P", (run / "lock").read_text().strip()], capture_output=True, text=True)
    workers = [int(pid) for pid in found.stdout.split()]
    try:
        assert workers
        assert api.call("POST", f"/api/projects/brf-test/runs/{made['run_id']}/cancel")[0] == 202
        events = api.ended("brf-test", made["run_id"])["events"]
        assert [(e["step"], e["event"]) for e in events][-2:] == [("intake", "start"), ("run", "end")]
        assert events[-1]["outcome"] == "cancelled"
        until(lambda: not any(alive(pid) for pid in workers))
    finally:
        for pid in workers:
            with contextlib.suppress(ProcessLookupError):
                os.kill(pid, signal.SIGKILL)


def test_a_project_read_twice_without_a_result_is_listed_by_its_latest_reading(world):
    api, _, data = world
    ends = {}
    for run_id, outcome in [("20260101-120000", "cancelled"), ("20260102-120000", "stopped")]:
        run = data / "runs" / "brf-test" / run_id
        run.mkdir(parents=True)
        (run / "run.json").write_text(json.dumps({"created": f"2026-01-{run_id[6:8]}T12:00:00+00:00"}))
        ends[run_id] = {"at": f"2026-01-{run_id[6:8]}T12:05:00+00:00", "step": "run", "event": "end",
                        "outcome": outcome}
        (run / "events.jsonl").write_text(json.dumps(ends[run_id]) + "\n")
    assert api.call("GET", "/api/projects") == (200, [
        {"id": "brf-test", "name": "brf-test", "run_id": "20260102-120000", "addedAt": "2026-01-02T12:00:00+00:00",
         "reading": {"running": False, "end": ends["20260102-120000"]}, "removable": False}])


def test_retry_while_the_run_is_being_read_is_refused_and_starts_no_second_reading(world):
    api, gw, _ = world
    gw.hold.add("frame")
    _, made = api.upload("brf-test", TENDER)
    until(lambda: "frame" in gw.steps())
    status, said = api.call("POST", f"/api/projects/brf-test/runs/{made['run_id']}/retry")
    assert (status, said) == (409, {"error": "a process reads this run now"})
    gw.go.set()
    events = api.ended("brf-test", made["run_id"])["events"]
    assert [e for e in events if e["step"] == "run"] == [events[0], events[-1]] and events[-1]["outcome"] == "done"
    assert gw.steps().count("frame") == 1


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_a_reading_the_ai_gateway_refuses_ends_with_an_event_that_says_so_and_retry_continues_it(world):
    api, gw, data = world
    gw.refuse.add("frame")
    _, made = api.upload("brf-test", TENDER)
    stopped = api.ended("brf-test", made["run_id"])["events"]
    assert [(e["step"], e["event"], e.get("outcome"), e.get("reason")) for e in stopped[-2:]] == [
        ("frame", "fail", None, "gateway"), ("run", "end", "stopped", "gateway")]
    assert [e.get("why") for e in written(data, "brf-test", made["run_id"])[-2:]] == [REFUSED, REFUSED]
    assert "Report that the AI gateway refused." in REFUSED
    gw.refuse.clear()
    asked = len(gw.asked)
    assert api.call("POST", f"/api/projects/brf-test/runs/{made['run_id']}/retry")[0] == 202
    assert api.ended("brf-test", made["run_id"])["events"][-1]["outcome"] == "done"
    assert gw.steps(asked)[0] == "frame" and "list-1" not in gw.steps(asked)


def test_a_reading_google_refuses_is_stopped_as_the_providers_and_no_text_of_googles_answer_leaves_the_api(world):
    """The stand-in passes on Google's refusal of the AI gateway's account at the first request, as the live AI gateway
    did on 13 Dec 2026: the reading stops after that one request with the reason provider. Neither the run's status
    nor the project list sends any text of Google's answer, not three of its words in a row, its status or its project
    number. The run folder's log keeps the answer for the owner."""
    api, gw, data = world
    gw.provider.add("list-1")
    _, made = api.upload("brf-test", TENDER)
    run_id = made["run_id"]
    events = api.ended("brf-test", run_id)["events"]
    assert [(e["step"], e["event"], e.get("outcome"), e.get("reason")) for e in events[-2:]] == [
        ("list-1", "fail", None, "provider"), ("run", "end", "stopped", "provider")]
    assert gw.steps() == ["list-1"]
    sent = (api.raw("GET", f"/api/projects/brf-test/runs/{run_id}")[1] + api.raw("GET", "/api/projects")[1]).decode()
    google = PROVIDER["error"]
    words = google["message"].split()
    for text in [google["status"], "111122223333", *(" ".join(words[i:i + 3]) for i in range(len(words) - 2))]:
        assert text not in sent, text
    log, until = data / "runs" / "brf-test" / run_id / "log.txt", time.monotonic() + 10
    while google["message"] not in log.read_text():    # the process says why it stopped after it lets go of the run
        assert time.monotonic() < until, log.read_text()
        time.sleep(0.05)


def test_a_zip_that_cannot_be_unpacked_and_files_that_do_not_open_are_listed_as_unread_and_the_reading_goes_on(world):
    api, _, _ = world
    bilagor = changed_after_zipping({"Lista.csv": b"Artikel;Antal\nRor;4\n", "Plan.csv": b"Kabel;12\n"}, "Lista.csv")
    _, made = api.upload("brf-test", [*TENDER, ("Ritningar.zip", b"PK not a zip"), ("Bilagor.zip", bilagor),
                                      ("Mängd.xlsx", workbook({"xl/worksheets/sheet1.xml": mismatched}))])
    ended = api.ended("brf-test", made["run_id"])
    unread = [f for f in ended["files"] if f["kind"] == "unread"]
    assert {"name": "Ritningar.zip", "bytes": 12, "kind": "unread", "pages": 0,
            "why": "the zip file cannot be unpacked", "reason": "zip"} in unread
    assert [(f["name"], f["reason"], f["why"]) for f in unread if f["reason"] == "broken"] == [
        ("Bilagor.zip/Lista.csv", "broken", "the file cannot be unpacked: Bad CRC-32 for file 'Lista.csv'"),
        ("Mängd.xlsx", "broken", "the file cannot be opened: mismatched tag: line 1, column 515"),
        ("Trasig.pdf", "broken", "the file cannot be opened: Failed to load document (PDFium: Data format error).")]
    assert {"name": "Bilagor.zip/Plan.csv", "bytes": 9, "kind": "csv", "pages": 1} in ended["files"]
    assert ended["events"][-1]["outcome"] == "done"


def test_a_step_the_ai_gateway_keeps_waiting_says_once_that_it_waits_and_why_and_then_ends(world):
    api, gw, data = world
    gw.busy["frame"] = 2
    _, made = api.upload("brf-test", TENDER)
    api.ended("brf-test", made["run_id"])
    events = written(data, "brf-test", made["run_id"])
    assert [(e["event"], e.get("why"), e.get("reason")) for e in events if e["step"] == "frame"] == [
        ("start", None, None), ("wait", "requests under way hold what is left of the AI gateway's limit", "held"),
        ("end", None, None)]
    assert gw.steps().count("frame") == 3 and events[-1]["outcome"] == "done"


def test_a_step_the_ai_gateway_fails_says_that_it_asks_again_and_why_and_then_ends(world):
    api, gw, data = world
    gw.fail["list-1"] = 1
    _, made = api.upload("brf-test", TENDER)
    api.ended("brf-test", made["run_id"])
    events = written(data, "brf-test", made["run_id"])
    assert [(e["event"], e.get("why"), e.get("reason")) for e in events if e["step"] == "list-1"] == [
        ("start", None, None), ("wait", "the AI gateway answered HTTP 503; the request is tried again", "retry"),
        ("end", None, None)]
    assert gw.steps().count("list-1") == 2 and events[-1]["outcome"] == "done"


def test_an_upload_that_holds_an_answer_key_is_refused_before_anything_is_read(world):
    api, gw, data = world
    key = b"%PDF-1.4\nOffert nr 1: 14 laddboxar\n"
    keys = [{"path": "Offert.pdf", "role": "estimate", "sha256": hashlib.sha256(key).hexdigest()}]
    (data / "MANIFEST.json").write_text(json.dumps({"projects": {"brf-key": {"files": keys}}}))
    _, made = api.upload("brf-test", [*TENDER, ("bilagor/Bilaga 3.pdf", key)])
    stopped = api.ended("brf-test", made["run_id"])
    end = stopped["events"][-1]
    assert (end["step"], end["event"], end["outcome"], end["reason"]) == ("run", "end", "refused", "answer-key")
    assert "answer key" in written(data, "brf-test", made["run_id"])[-1]["why"]
    assert stopped["files"] is None and gw.asked == []
    assert not (data / "runs" / "brf-test" / made["run_id"] / "intake.json").exists()
