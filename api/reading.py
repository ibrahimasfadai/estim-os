"""A tender's upload and its reading (see api/README.md). The API starts pipeline/run.py as a process of its own and
tells the app only what the run folder holds, so it can stop and start again without losing a reading."""
import email.message
import email.parser
import fcntl
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAX_UPLOAD = 4 << 30
CHUNK = 1 << 20
MAX_PART_HEAD = 16 << 10
SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")


class Refused(Exception):
    def __init__(self, status: int, why: str):
        super().__init__(why)
        self.status = status


def folder(runs: Path, slug: str, run_id: str) -> Path | None:
    """runs/<slug>/<run_id>, when both names are folders there; a name never leaves runs/."""
    d = runs / slug
    if d in runs.iterdir() and d.is_dir() and d / run_id in d.iterdir() and (d / run_id).is_dir():
        return d / run_id
    return None


def upload(projects: Path, runs: Path, slug: str, ctype: str, length: int | None, body, name: str, by: str) -> str:
    """Store a multipart/form-data body of length bytes as the tender of the new project slug, start its reading and
    return the run id. Each file part goes to projects/<slug>/tender/ at the path its filename names; who uploaded it,
    when, and the name the project is shown by, when given, to projects/<slug>/upload.json. The files land in a folder
    of their own first, which becomes the project only when every file is in: a refused upload leaves nothing. Raises
    Refused."""
    if not SLUG.fullmatch(slug):
        raise Refused(400, f"a project slug is 1 to 63 of a-z, 0-9 and -, starting with a letter or digit: {slug!r}")
    if length is None:
        raise Refused(411, "an upload needs Content-Length")
    if length > MAX_UPLOAD:
        raise Refused(413, f"an upload takes at most {MAX_UPLOAD >> 30} GiB")
    head = email.message.Message()
    head["Content-Type"] = ctype
    boundary = head.get_param("boundary")
    if head.get_content_type() != "multipart/form-data" or not isinstance(boundary, str):
        raise Refused(400, "an upload is multipart/form-data, one part per file")
    if (projects / slug).exists() or (runs / slug).exists():
        raise Refused(409, f"project {slug} exists; an upload makes a new project")
    projects.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".upload-", dir=projects))
    try:
        if not receive(body, length, boundary.encode(), staging / "tender"):
            raise Refused(400, "the upload holds no file")
        made = {"by": by, "at": datetime.now(UTC).isoformat(timespec="seconds"), "name": name.strip() or None}
        (staging / "upload.json").write_text(json.dumps(made, ensure_ascii=False))
        if (runs / slug).exists():
            raise Refused(409, f"project {slug} exists; an upload makes a new project")
        try:
            staging.rename(projects / slug)
        except OSError:
            raise Refused(409, f"project {slug} exists; an upload makes a new project") from None
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    run_id = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    start(projects, runs, slug, run_id)
    return run_id


def receive(body, length: int, boundary: bytes, tender: Path) -> list[str]:
    """Write each part of a multipart/form-data body to tender/, at the path its filename names, as it streams in.
    Returns the names."""
    delim, buf, left, names = b"\r\n--" + boundary, b"\r\n", length, []

    def more() -> bool:
        nonlocal buf, left
        chunk = body.read(min(CHUNK, left)) if left else b""
        if not chunk:
            return False
        buf, left = buf + chunk, left - len(chunk)
        return True

    def upto(mark: bytes, sink, most: int | None = None) -> None:
        """Pass what comes before mark to sink as it streams in, or in one piece of at most `most` bytes, and drop
        mark."""
        nonlocal buf
        while (i := buf.find(mark)) < 0:
            if most is None and len(buf) >= len(mark):
                sink(buf[:len(buf) - len(mark) + 1])
                buf = buf[len(buf) - len(mark) + 1:]
            if (most is not None and len(buf) > most) or not more():
                raise Refused(400, "the upload is not multipart/form-data as its Content-Type says")
        sink(buf[:i])
        buf = buf[i + len(mark):]

    upto(delim, lambda _: None)
    while True:
        while len(buf) < 2 and more():
            pass
        if buf.startswith(b"--"):
            return names
        upto(b"\r\n", lambda _: None, 1024)
        head: list[bytes] = []
        upto(b"\r\n\r\n", head.append, MAX_PART_HEAD)
        name = email.parser.HeaderParser().parsestr(b"".join(head).decode("utf-8", "replace")).get_filename()
        if name is None:
            raise Refused(400, "each part of an upload is a file with a filename")
        try:
            path = place(tender, name)
            with path.open("xb") as f:
                upto(delim, f.write)
        except OSError as e:
            raise Refused(400, f"the file {name!r} cannot be stored: {e.strerror}") from None
        names.append(name)


def place(tender: Path, name: str) -> Path:
    """Where the file name is stored: inside tender, at the relative path it gives with / between folders. A name
    that would leave tender is refused."""
    parts = name.split("/")
    if "\\" in name or "\0" in name or any(p in ("", ".", "..") for p in parts):
        raise Refused(400, f"the file name {name!r} is not a path inside the tender folder")
    path = tender.joinpath(*parts)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def start(projects: Path, runs: Path, slug: str, run_id: str) -> None:
    """Start pipeline/run.py on the project's tender as a process of its own, which outlives the API, its output in
    the run's log.txt. Returns when the process holds the run's lock or has ended, ten seconds at most."""
    run = runs / slug / run_id
    run.mkdir(parents=True, exist_ok=True)
    with (run / "log.txt").open("ab") as log:
        proc = subprocess.Popen([sys.executable, "-I", str(ROOT / "pipeline" / "run.py"),
                                 str(projects / slug / "tender"), slug, "--run-id", run_id, "--runs", str(runs)],
                                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    threading.Thread(target=proc.wait, daemon=True).start()
    until = time.monotonic() + 10
    while proc.poll() is None and holder(run) is None and time.monotonic() < until:
        time.sleep(0.02)


def holder(run: Path) -> int | None:
    """The pid of the process that reads run now, 0 while it has not written it, or None when none does."""
    try:
        with (run / "lock").open() as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                return int(lock.read() or 0)
            return None
    except FileNotFoundError:
        return None


def events(run: Path) -> list[dict]:
    """The run's events, oldest first, but a last line the pipeline is still writing, each without its why: that is
    English for the owner and can hold Google's whole answer, and the app says why from reason."""
    raw = (run / "events.jsonl").read_bytes() if (run / "events.jsonl").is_file() else b""
    lines = raw[:raw.rfind(b"\n") + 1].splitlines()
    return [{k: v for k, v in json.loads(line).items() if k != "why"} for line in lines]


def status(run: Path) -> dict:
    """Whether a process reads run now, its file check (null before intake wrote it), and its events, oldest first."""
    check = run / "files.json"
    return {"run_id": run.name, "running": holder(run) is not None,
            "files": json.loads(check.read_bytes()) if check.is_file() else None, "events": events(run)}


def name(projects: Path, slug: str) -> str:
    """The name the upload gave the project, or its slug."""
    path = projects / slug / "upload.json"
    return (json.loads(path.read_text()).get("name") if path.is_file() else None) or slug


def unfinished(runs: Path, projects: Path, finished: set[str]) -> list[dict]:
    """One entry per project in runs/ that has no finished run, newest first: its latest run, when that run was made,
    whether a process reads it now, and the event its last invocation ended with (null while none has)."""
    out = []
    for d in runs.iterdir():
        ids = sorted(r.name for r in d.iterdir() if r.is_dir()) if d.is_dir() and d.name not in finished else []
        if not ids:
            continue
        run = d / ids[-1]
        meta = run / "run.json"
        told = [e for e in events(run) if e.get("step") == "run"]
        out.append({"id": d.name, "name": name(projects, d.name), "run_id": run.name,
                    "addedAt": json.loads(meta.read_text())["created"] if meta.is_file() else
                    datetime.fromtimestamp(run.stat().st_mtime, UTC).isoformat(timespec="seconds"),
                    "reading": {"running": holder(run) is not None,
                                "end": told[-1] if told and told[-1].get("event") == "end" else None}})
    return sorted(out, key=lambda p: p["addedAt"], reverse=True)


def cancel(run: Path) -> None:
    """Ask the process that reads run to stop: it writes that it was cancelled and ends, and the folder stays as it
    is."""
    pid = holder(run)
    if pid is None:
        raise Refused(409, "no process reads this run")
    if not pid:
        raise Refused(409, "the reading is starting; ask again")
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        raise Refused(409, "no process reads this run") from None


def retry(projects: Path, runs: Path, run: Path) -> None:
    """Continue a stopped run where it stopped: run.py --run-id asks no step that was answered."""
    if holder(run) is not None:
        raise Refused(409, "a process reads this run now")
    if (run / "bundle.json").is_file() and (run / "report.json").is_file():
        raise Refused(409, "this run is finished")
    if not (projects / run.parent.name / "tender").is_dir():
        raise Refused(404, f"no tender in {projects / run.parent.name}")
    start(projects, runs, run.parent.name, run.name)
