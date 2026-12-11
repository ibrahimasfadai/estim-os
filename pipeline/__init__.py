"""Estim pipeline: code prepares the tender, Gemini reads it in bounded pieces, code verifies every quote.
See pipeline/README.md for the run folder."""
import json
import os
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


def data_dir() -> Path:
    """$ESTIM_DATA, default ~/estim-os-data: the tenders, runs/, .env with the Vertex AI project and MANIFEST.json."""
    return Path(os.environ.get("ESTIM_DATA") or "~/estim-os-data").expanduser()
