"""Estim pipeline: code prepares the tender, Gemini reads it in bounded pieces, code verifies every quote.
See pipeline/README.md for the run folder."""
import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path


def dump(data) -> bytes:
    """Bytes, text or a JSON value as the bytes save writes of it."""
    if not isinstance(data, (bytes, str)):
        data = json.dumps(data, ensure_ascii=False, indent=1)
    return data.encode() if isinstance(data, str) else data


def save(path: Path, data) -> None:
    """Write bytes, text or a JSON value to a temp path beside `path`, then rename it into place."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_bytes(dump(data))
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


class Refused(SystemExit):
    """The run is refused before anything is read. reason names why in one word an app can name: answer-key (the
    folder holds an answer key), settings (the run was made with other flags) or missing (a PDF is no longer at the path
    intake.json holds)."""

    def __init__(self, reason: str, message: str):
        super().__init__(message)
        self.reason = reason


def why(e: BaseException) -> dict:
    """What an event says of the exception that ended a step or a run: why, in English, and reason, the word for it
    that Stop and Refused carry."""
    reason = getattr(e, "reason", None)
    return {"why": str(e) or type(e).__name__, **({"reason": reason} if isinstance(reason, str) else {})}


@contextmanager
def step_events(run: Path, step: str, **told) -> Iterator[dict]:
    """The events of a step: its start, then its end, or its failure, why and its reason. told goes on its start and
    its end, and what the step puts in the dict it is given goes on its end."""
    event(run, step, "start", **told)
    end: dict = {}
    try:
        yield end
    except BaseException as e:
        event(run, step, "fail", **why(e))
        raise
    event(run, step, "end", **told, **end)


def data_dir() -> Path:
    """$ESTIM_DATA, default ~/estim-os-data: the tenders, runs/, .env with the Vertex AI project and MANIFEST.json."""
    return Path(os.environ.get("ESTIM_DATA") or "~/estim-os-data").expanduser()
