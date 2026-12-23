"""What the run folder of a reading holds, read by the worker while the reader writes it and once it has ended. The
reader's files can hold tender text and Google's own words, so only what is checked here leaves the folder. Beside it,
the refusal every route answers with and the limit on an upload."""
import hashlib
import json
import math
from pathlib import Path

MAX_UPLOAD = 4 << 30


class Refused(Exception):
    """A request refused with status and why, which the browser gets."""

    def __init__(self, status: int, why: str):
        super().__init__(why)
        self.status = status


def events(run: Path) -> list[dict]:
    """The run's events, oldest first, but a last line the pipeline is still writing, each without its why: that can
    hold Google's whole answer, and the app says why from reason."""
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


def attempt(run: Path) -> str:
    """The invocation that reads the run, by when it took the lock, as preview.json names it."""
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


def linked_run(run: Path) -> bool:
    # Asset paths resolve relative to b. Its root and files read directly must stay in this run.
    direct = ("b", "b/labels.json", "bundle.json", "report.json", "intake.json", "files.json",
              "events.jsonl", "attempts.jsonl", "run.json", "lock")
    return run.is_symlink() or any((run / name).is_symlink() for name in direct)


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
