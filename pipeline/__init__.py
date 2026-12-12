"""Estim pipeline: code prepares the tender, Gemini reads it in bounded pieces, code verifies every quote.
See pipeline/README.md for the run folder."""
import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path


def save(path: Path, data) -> None:
    """Write bytes, text or a JSON value to a temp path beside `path`, then rename it into place."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if not isinstance(data, (bytes, str)):
        data = json.dumps(data, ensure_ascii=False, indent=1)
    if isinstance(data, str):
        data = data.encode()
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


def load(path: Path):
    return json.loads(path.read_text())


def event(run: Path, step: str, kind: str, **more) -> None:
    """Add a line to run/events.jsonl: the time, the step, what happened to it (start, end, wait, fail) and more. The
    line goes in one write, so lines that threads write side by side do not mix."""
    line = {"at": datetime.now(UTC).isoformat(timespec="seconds"), "step": step, "event": kind, **more}
    run.mkdir(parents=True, exist_ok=True)
    fd = os.open(run / "events.jsonl", os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
    try:
        os.write(fd, (json.dumps(line, ensure_ascii=False) + "\n").encode())
    finally:
        os.close(fd)


@contextmanager
def step_events(run: Path, name: str) -> Iterator[None]:
    """The events of a step: its start, then its end, or its failure and why."""
    event(run, name, "start")
    try:
        yield
    except BaseException as e:
        event(run, name, "fail", why=str(e) or type(e).__name__)
        raise
    event(run, name, "end")


def data_dir() -> Path:
    """$ESTIM_DATA, default ~/estim-os-data: the tenders, runs/, .env with the Vertex AI project and MANIFEST.json."""
    return Path(os.environ.get("ESTIM_DATA") or "~/estim-os-data").expanduser()
