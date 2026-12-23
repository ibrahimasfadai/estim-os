"""A tender's upload, its reading and its removal (see api/README.md). The API starts pipeline/run.py as a process of
its own and tells the app only what the run folder holds, so it can stop and start again without losing a reading."""
import email.message
import email.parser
import fcntl
import hashlib
import json
import math
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path

from api.store import SLUG, Store

ROOT = Path(__file__).resolve().parents[1]
MAX_UPLOAD = 4 << 30
CHUNK = 1 << 20
MAX_PART_HEAD = 16 << 10
GONE = ".removing-"
NOT_STARTED = "the reading could not start; the server's log says why"
BEGIN = 60


class Refused(Exception):
    """A request refused with status and why, which the browser gets; logged, when given, goes to the server's log and
    not to the browser."""

    def __init__(self, status: int, why: str, logged: str | None = None):
        super().__init__(why)
        self.status = status
        self.logged = logged


def folder(runs: Path, slug: str, run_id: str) -> Path | None:
    """runs/<slug>/<run_id>, when both names are folders there; a name never leaves runs/."""
    d = runs / slug
    if not SLUG.fullmatch(slug) or d not in runs.iterdir() or not d.is_dir():
        return None
    run = d / run_id
    if run.name == run_id and run in d.iterdir() and not run.is_symlink() and run.is_dir():
        return run
    return None


def upload(projects: Path, runs: Path, slug: str, ctype: str, length: int | None, body, name: str, by: str) -> str:
    """Store a multipart/form-data body of length bytes as the tender of the new project slug, start its reading and
    return the run id. Each file part goes to projects/<slug>/tender/ at the path its filename names; who uploaded it,
    when, and the name the project is shown by, when given, to projects/<slug>/upload.json. The files land in a folder
    of their own first, which becomes the project only when every file is in: a refused upload leaves nothing, also one
    whose reading could not start. Raises Refused."""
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
    if taken(projects, runs, slug):
        raise Refused(409, f"project {slug} exists; an upload makes a new project")
    projects.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".upload-", dir=projects))
    try:
        if not receive(body, length, boundary.encode(), staging / "tender"):
            raise Refused(400, "the upload holds no file")
        made = {"by": by, "at": datetime.now(UTC).isoformat(timespec="seconds"), "name": name.strip() or None}
        (staging / "upload.json").write_text(json.dumps(made, ensure_ascii=False))
        # Reserve the name together with removal and other uploads. Waiting for the reader to start
        # (up to BEGIN seconds) only needs to exclude actions on this project.
        with ExitStack() as held:
            with locked(runs):
                if taken(projects, runs, slug):
                    raise Refused(409, f"project {slug} exists; an upload makes a new project")
                run_id = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
                try:
                    (runs / slug).mkdir()
                except OSError as e:
                    why = f"reading {slug}/{run_id} could not start: {type(e).__name__}: {e}"
                    raise Refused(503, NOT_STARTED, why) from None
                try:
                    held.enter_context(locked(runs / slug))
                    staging.rename(projects / slug)
                except BaseException:
                    (runs / slug).rmdir()
                    raise
            try:
                start(projects, runs, slug, run_id)
            except Refused:
                (projects / slug).rename(staging)
                shutil.rmtree(runs / slug, ignore_errors=True)
                raise
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return run_id


def taken(projects: Path, runs: Path, slug: str) -> bool:
    return any(os.path.lexists(p) for p in (projects / slug, runs / slug, *removal_paths(projects, runs, slug)))


@contextmanager
def locked(directory: Path, *, wait: bool = True) -> Iterator[None]:
    """Lock the directory itself, so no extra file outlives removal. It may have moved while we waited."""
    with ExitStack() as held:
        try:
            fd = os.open(directory, os.O_RDONLY)
            held.callback(os.close, fd)
            fcntl.flock(fd, fcntl.LOCK_EX if wait else fcntl.LOCK_EX | fcntl.LOCK_NB)
            current = os.path.samestat(directory.stat(), os.fstat(fd))
        except FileNotFoundError:
            current = False
        except BlockingIOError:
            raise Refused(409, "the project is being read; cancel the reading first") from None
        if not current:
            raise Refused(404, "no such project")
        yield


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
        except (TimeoutError, ConnectionError):     # the connection's, while the next piece is read
            raise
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
    the run's log.txt. Returns when the process holds the run's lock or has begun and ended. Raises Refused (503) when
    the reading could not start: the run's folder or the process could not be made, the process ended before it began,
    or it had not begun after BEGIN seconds, and is stopped; why goes to the server's log."""
    run = runs / slug / run_id
    try:
        run.mkdir(parents=True, exist_ok=True)
        begun = starts(run)
        with (run / "log.txt").open("ab") as log:
            proc = subprocess.Popen([sys.executable, "-I", str(ROOT / "pipeline" / "run.py"),
                                     str(projects / slug / "tender"), slug, "--run-id", run_id, "--runs", str(runs)],
                                    stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                    start_new_session=True,
                                    env={k: v for k, v in os.environ.items() if k != "DATABASE_URL"})
    except OSError as e:
        raise Refused(503, NOT_STARTED, f"reading {slug}/{run_id} could not start: {type(e).__name__}: {e}") from None
    threading.Thread(target=proc.wait, daemon=True).start()
    until = time.monotonic() + BEGIN
    while proc.poll() is None and holder(run) is None:
        if time.monotonic() > until:
            with suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
            raise Refused(503, NOT_STARTED, f"reading {slug}/{run_id} had not begun after {BEGIN} s, so it was stopped")
        time.sleep(0.02)
    if proc.poll() is not None and starts(run) == begun:
        said = (run / "log.txt").read_text(errors="replace").strip().splitlines()[-1:] or ["nothing"]
        raise Refused(503, NOT_STARTED, f"reading {slug}/{run_id} ended before it began, with exit status "
                                        f"{proc.returncode}; its log ends: {said[0]}")


def starts(run: Path) -> int:
    """How many times a process has begun to read run."""
    return sum(e["step"] == "run" and e["event"] == "start" for e in events(run))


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


# The steps a reading names once its files are read, in order, by the pipeline steps that do each of them.
STEPS = ("facts", "build", "link")
STEP_OF = {"advice": "facts", "frame": "facts", "review": "build", "posts": "build", "reconcile": "build",
           "check": "link"}


def step(run: Path) -> str | None:
    """The last of STEPS that a pipeline step of run has started. A step asked again never takes the reading back."""
    started = {STEP_OF.get(e["step"].partition("-")[0]) for e in events(run) if e["event"] == "start"}
    return next((s for s in reversed(STEPS) if s in started), None)


def status(run: Path) -> dict:
    """Whether a process reads run now, its file check (null before intake wrote it), its events, oldest first, and the
    server's time, against which the app counts how long a step has run."""
    check = run / "files.json"
    return {"run_id": run.name, "running": holder(run) is not None,
            "files": json.loads(check.read_bytes()) if check.is_file() else None, "events": events(run),
            "now": datetime.now(UTC).isoformat(timespec="milliseconds")}


def latest(project: Path) -> Path | None:
    return max((r for r in project.iterdir() if not r.is_symlink() and r.is_dir()), key=lambda r: r.name, default=None)


def attempt(run: Path) -> str:
    """A missing first lock also has an identity, so retry can be conditional after an interrupted launch."""
    try:
        return str((run / "lock").stat().st_mtime_ns)
    except FileNotFoundError:
        return "unstarted"


def _number(n) -> bool:
    return type(n) in (float, int) and math.isfinite(n)


def _text(s) -> bool:
    return isinstance(s, str) and bool(s.strip())


def _citation(ref: dict, docs: set[str], sheet: bool = False) -> bool:
    """A quote with its lines. With sheet, also a whole page that things were counted on, which has neither."""
    return (set(ref) == {"d", "name", "p", "line", "endLine", "q", "ar", "ocr", "boxes"}
            and ref["d"] in docs and _text(ref["name"]) and type(ref["p"]) is int and ref["p"] > 0
            and ((sheet and [ref["q"], ref["line"], ref["endLine"]] == ["", 0, 0])
                 or (_text(ref["q"]) and all(type(ref[k]) is int and ref[k] > 0 for k in ("line", "endLine"))))
            and ref["line"] <= ref["endLine"] and isinstance(ref["ocr"], bool)
            and _number(ref["ar"]) and ref["ar"] > 0 and isinstance(ref["boxes"], list) and bool(ref["boxes"])
            and all(isinstance(b, list) and len(b) == 4 and all(map(_number, b)) for b in ref["boxes"]))


def _valid(data: dict) -> bool:
    """An unreadable optional snapshot must never break progress or expose extra fields."""
    fields = {"slug", "run_id", "attempt", "version", "processed", "total", "rows", "docs"}
    tallies = data.get("tallies", [])  # Older snapshots held only requirements.
    read = data.get("read", {})  # A managed group's pages by file name.
    if not (fields <= data.keys() <= fields | {"tallies", "read"} and isinstance(tallies, list)
            and isinstance(read, dict) and all(_text(k) and type(n) is int and n > 0 for k, n in read.items())
            and _text(data["version"]) and type(data["processed"]) is int and type(data["total"]) is int
            and 0 <= data["processed"] <= data["total"] and isinstance(data["docs"], list)
            and isinstance(data["rows"], list)):
        return False
    ids = set()
    for doc in data["docs"]:
        if not (set(doc) == {"id", "name", "printed"} and _text(doc["id"]) and doc["id"].isalnum()
                and _text(doc["name"]) and isinstance(doc["printed"], bool)):
            return False
        ids.add(doc["id"])

    def cited(refs) -> bool:
        return isinstance(refs, list) and bool(refs) and all(_citation(r, ids) for r in refs)

    return (all(set(row) == {"text", "refs"} and _text(row["text"]) and cited(row["refs"]) for row in data["rows"])
            and all(set(t) == {"what", "n", "how", "countSource", "refs"} and isinstance(t["countSource"], bool)
                    and _text(t["what"]) and _text(t["how"])
                    and (t["n"] is None or (_number(t["n"]) and t["n"] >= 0)) and cited(t["refs"]) for t in tallies))


def checkpoint(run: Path, saved: set[str]) -> tuple[list | None, dict | None, dict[str, bytes]]:
    """Read only the private attempt folder. Never retain the reader's diagnostic text."""
    path = run / "preview.json"
    if linked_run(run) or path.is_symlink() or (run / "b/pages").is_symlink():
        raise ValueError("linked preview")
    if not path.exists():
        files = json.loads((run / "files.json").read_bytes())
        return [{k: v for k, v in f.items() if k != "why"} for f in files], None, {}
    data = json.loads(path.read_bytes())
    group = data.pop("group", None)
    if not (type(group) is int and group > 0 and data["slug"] == run.parent.name and data["run_id"] == run.name
            and data["attempt"] == attempt(run) and _valid(data)):
        raise ValueError("invalid preview")
    pages = {}
    for row in data["rows"] + data.get("tallies", []):
        for ref in row["refs"]:
            name = f"{ref['d']}-{ref['p']}.webp"
            if name in pages or name in saved:
                continue
            asset = run / "b/pages" / name
            if asset.is_symlink() or not asset.is_file():
                raise ValueError("missing page")
            pages[name] = asset.read_bytes()
    return None, data | {"group": group}, pages


def final_sources(run: Path, bundle: dict, report: dict, saved: set[str]) -> tuple[dict, dict[str, bytes]]:
    """Only final citations authorize pages. A checkpoint may already hold some of the same bytes."""
    if "posts" not in bundle:
        return {}, {}
    path = run / "sources.json"
    try:
        if path.is_symlink() or (run / "b/pages").is_symlink():
            raise ValueError("linked sources")
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != report["sources_sha256"]:
            raise ValueError("changed final sources")
        data = json.loads(raw)
        docs = {d["id"] for d in bundle["docs"] if d["id"].isalnum()}
        if (data["bundle"] != hashlib.sha256((run / "bundle.json").read_bytes()).hexdigest()
                or not all(_citation(r, docs, sheet=True) for r in data["refs"])):
            raise ValueError("invalid result sources")
        names = {f"{r['d']}-{r['p']}.webp" for r in data["refs"]}
        if names != data["pages"].keys():
            raise ValueError("wrong pages")
        pages = {}
        for name in names - saved:
            asset = run / "b/pages" / name
            if asset.is_symlink() or not asset.is_file() or asset.stat().st_nlink != 1:
                raise ValueError("missing final page")
            pages[name] = asset.read_bytes()
        return data, pages
    except (OSError, KeyError, TypeError, AttributeError) as exc:
        raise ValueError("missing final sources") from exc


def failure(run: Path) -> dict:
    """The first failed operation, its section and, when our check rejected its answer twice, the check's own words as
    error. Never the event's why, which can hold Google's whole answer."""
    if linked_run(run):
        return {"reason": "record"}
    log = events(run)
    if log and log[-1].get("outcome") == "done":
        return {"reason": "record"}  # The reader finished but its files are not the ones its report names.
    failed = next((e for e in log if e["event"] == "fail"), log[-1] if log else {})
    step = failed.get("step")
    start = next((e for e in log if e["step"] == step and e["event"] == "start"), {})
    told = {"step": step, "section": start.get("section"), "reason": failed.get("reason")}
    if told["reason"] == "incomplete":
        kept = (json.loads(p.read_bytes()) for p in (run / "calls").glob("*.incomplete.json"))
        last = max((c for c in kept if c["step"] == step), key=lambda c: c.get("retry", 0), default={})
        told["error"] = last.get("invalid")
    return told


def preview(store: Store, run: Path, told: list[dict]) -> dict | None:
    """Only the current invocation of the reading the project list shows. A killed reader can leave a snapshot,
    and a retry takes the same folder and rewrites its lock. Looking here must never pin a result."""
    last = next((e for e in reversed(told) if e["step"] == "run"), None)
    if not last or last["event"] != "start":
        return None
    with suppress(OSError, ValueError, KeyError, TypeError, OverflowError, RecursionError):
        data = json.loads((run / "preview.json").read_bytes())
        if (data["slug"] == run.parent.name and data["run_id"] == run.name and _valid(data)
                and run == latest(run.parent) and not store.finished(run.parent.name) and holder(run)
                and data["attempt"] == attempt(run) and not (run / f".preview-cancelled-{data['attempt']}").exists()):
            return data
    return None


def uploaded(projects: Path, slug: str) -> bool:
    """Whether the app's upload made the project. Only such a project is removed: the others are the test tenders,
    whose folders hold the firm's offer and the readings the scorecard rests on."""
    return (projects / slug / "upload.json").is_file()


def name(projects: Path, slug: str) -> str:
    """The name the upload gave the project, or its slug."""
    path = projects / slug / "upload.json"
    return (json.loads(path.read_text()).get("name") if path.is_file() else None) or slug


def unfinished(runs: Path, projects: Path, finished: set[str]) -> list[dict]:
    """One entry per project in runs/ that has no finished run, newest first: its latest run, when that run was made,
    whether a process reads it now, and the event its last invocation ended with (null while none has)."""
    out = [p for d in runs.iterdir() if d.name not in finished and SLUG.fullmatch(d.name)
           and (p := pending(d, projects))]
    return sorted(out, key=lambda p: p["addedAt"], reverse=True)


def linked_run(run: Path) -> bool:
    # Asset paths resolve relative to b. Its root and files read directly must stay in this run.
    direct = ("b", "b/labels.json", "bundle.json", "report.json", "intake.json", "files.json",
              "events.jsonl", "attempts.jsonl", "run.json", "lock")
    return run.is_symlink() or any((run / name).is_symlink() for name in direct)


def pending(d: Path, projects: Path, *, private_name: str | None = None) -> dict | None:
    """The latest reading of one project, after checking access to that folder."""
    if not d.is_dir() or not (run := latest(d)):
        return None
    if private_name is not None and linked_run(run):
        return None
    meta = run / "run.json"
    told = [e for e in events(run) if e.get("step") == "run"]
    title = name(projects, d.name) if private_name is None else private_name
    return {"id": d.name, "name": title, "run_id": run.name,
            "addedAt": json.loads(meta.read_text())["created"] if meta.is_file() else
            datetime.fromtimestamp(run.stat().st_mtime, UTC).isoformat(timespec="seconds"),
            "reading": {"running": holder(run) is not None,
                        "end": told[-1] if told and told[-1].get("event") == "end" else None}}


def cancel(run: Path, expected: str | None = None) -> None:
    """Revoke this attempt before SIGTERM. A worker about to replace preview.json can finish after the 202."""
    with locked(run.parent):
        stamp = attempt(run)
        pid = holder(run)
        if pid is None:
            raise Refused(409, "no process reads this run")
        if not pid or stamp == "unstarted":
            raise Refused(409, "the reading is starting; ask again")
        if expected and expected != stamp:
            raise Refused(409, "another attempt reads this run")
        try:
            # Either reader can publish, even if its first group has not finished yet.
            (run / f".preview-cancelled-{stamp}").touch()
            if attempt(run) != stamp or holder(run) != pid:
                raise Refused(409, "no process reads this run")
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            raise Refused(409, "no process reads this run") from None
        except OSError:
            raise Refused(503, "the cancellation could not be recorded") from None
        with suppress(OSError):
            (run / "preview.json").unlink(missing_ok=True)
            for tmp in run.glob(".preview.json.*.tmp"):
                tmp.unlink(missing_ok=True)


def retry(projects: Path, runs: Path, run: Path, expected: str | None = None) -> None:
    """Continue a stopped run where it stopped: run.py --run-id asks no step that was answered."""
    with locked(run.parent):
        if not run.is_dir():
            raise Refused(404, f"no run {run.parent.name}/{run.name}")
        if holder(run) is not None:
            raise Refused(409, "a process reads this run now")
        if expected and expected != attempt(run):
            raise Refused(409, "this attempt was already retried")
        if (run / "bundle.json").is_file() and (run / "report.json").is_file():
            raise Refused(409, "this run is finished")
        if not (projects / run.parent.name / "tender").is_dir():
            raise Refused(404, f"no tender in {projects / run.parent.name}")
        start(projects, runs, run.parent.name, run.name)


def removal_paths(projects: Path, runs: Path, slug: str) -> tuple[Path, Path, Path]:
    return runs / f"{GONE}{slug}.json", runs / f"{GONE}{slug}", projects / f"{GONE}{slug}"


def remove(projects: Path, store: Store, slug: str, who: str) -> bool:
    """Delete everything this server keeps of the project slug: projects/<slug>, runs/<slug>, its changes and its pin,
    and keep one line that who removed it, and when. False when nothing of slug is kept. Raises Refused for a name
    that is no slug (400), for a project the app did not upload (403) and while a process reads one of its runs (409).
    A removal already begun is finished whatever its project."""
    if not SLUG.fullmatch(slug):
        raise Refused(400, f"no project is named {slug!r}")
    runs = store.runs
    note, *moved = removal_paths(projects, runs, slug)
    with locked(runs):
        here = [p for p in (runs / slug, projects / slug) if os.path.lexists(p)]
        if not (here or os.path.lexists(note) or any(os.path.lexists(p) for p in moved) or store.holds(slug)):
            return False
        if not os.path.lexists(note) and not uploaded(projects, slug):
            raise Refused(403, f"{slug} was not uploaded in the app, so it is not removed")
        with ExitStack() as held:
            if (runs / slug).is_dir() and not (runs / slug).is_symlink():
                # Never wait for a reader startup while holding the lock for all project names.
                held.enter_context(locked(runs / slug, wait=False))
            for lock in sorted((runs / slug).glob("*/lock")) if (runs / slug).is_dir() else []:
                f = held.enter_context(lock.open("rb"))
                try:
                    # Exclude an exclusive reader, but let holder() take a shared lock. A dead reader's
                    # leftover pid must not appear to be running while removal holds this file.
                    fcntl.flock(f, fcntl.LOCK_SH | fcntl.LOCK_NB)
                except BlockingIOError:
                    raise Refused(409, "the project is being read; cancel the reading first") from None
            if not note.exists():
                made = {"who": who, "at": datetime.now(UTC).isoformat(timespec="milliseconds")}
                part = note.with_suffix(".part")
                part.write_text(json.dumps(made))
                part.replace(note)
            for p, to in zip((runs / slug, projects / slug), moved, strict=True):
                if os.path.lexists(p):
                    drop(to)
                    p.rename(to)
        made = json.loads(note.read_text())
        store.forget(slug, made["at"], made["who"])
        for p in reversed(moved):
            drop(p)
        note.unlink()
    return True


def drop(p: Path) -> None:
    if p.is_symlink() or p.is_file():
        p.unlink()
    elif p.exists():
        shutil.rmtree(p)


def finish_removals(projects: Path, store: Store) -> list[str]:
    left = []
    for note in sorted(store.runs.glob(f"{GONE}*.json")):
        slug = note.name[len(GONE):-len(".json")]
        try:
            remove(projects, store, slug, json.loads(note.read_text())["who"])
        except Refused:
            left.append(slug)
    return left


def result(run: Path) -> tuple[dict, dict]:
    """Accept only a finished managed invocation. Partial files and earlier end events are not results."""
    if linked_run(run) or run.parent.is_symlink() or run.parent.parent.is_symlink():
        raise Refused(409, "linked run")
    told = [e for e in events(run) if isinstance(e, dict) and e.get("step") == "run"]
    if [e.get("event") for e in told] != ["start", "end"] or told[-1].get("outcome") != "done":
        raise Refused(409, "unfinished run")
    try:
        bundle, report = (json.loads((run / name).read_bytes()) for name in ("bundle.json", "report.json"))
    except FileNotFoundError:
        raise Refused(409, "missing result") from None
    if not (isinstance(bundle, dict) and isinstance(bundle.get("meta"), dict)
            and bundle["meta"].get("id") == run.parent.name and isinstance(report, dict)
            and report.get("slug") == run.parent.name and report.get("run_id") == run.name):
        raise Refused(409, "invalid result")
    return bundle, report
