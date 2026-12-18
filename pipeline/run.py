"""One tender, end to end: answer-key guard, intake, read, check -> runs/<slug>/<run_id>/ (see pipeline/README.md).

Run: .venv/bin/python -I pipeline/run.py <tender dir> <slug> [--run-id ID | --from RUN] [--plan | --only STEP]
     [--fresh] [--mask-amounts]
Without --run-id or --from a new run starts. With --run-id the run continues: intake and every step whose request is
the one its record holds are kept, so rerunning a finished run with unchanged code makes no model request and writes
the same bundle.json. --from starts a new run as a copy of a stored one. --plan says which steps would be asked and
asks nothing. --only asks one step and builds no result.
While it reads a run, the process holds the run's lock and writes its events (see pipeline/README.md); SIGTERM cancels.
The model steps start once intake has the text; the workers draw the page pictures meanwhile, and the result is built
once every picture is drawn.
"""
import argparse
import fcntl
import os
import shutil
import signal
import sys
import time
from collections.abc import Iterator
from concurrent.futures import Executor
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pipeline import Refused, data_dir, dump, event, load, save, step_events, why  # noqa: E402
from pipeline.check import build, overlaps  # noqa: E402
from pipeline.intake import READ, file_check, guard, intake, labels, pictures, summary, workers  # noqa: E402
from pipeline.read import Only, Reader, Stop, aside, read, records, step_of  # noqa: E402

INVOCATION_FILES = ("lock", "events.jsonl", "log.txt")


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def main(argv=None) -> Path:
    data = data_dir()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("tender", type=Path, help="the tender folder as received")
    ap.add_argument("slug", help="the project slug; the bundle's meta.id")
    ap.add_argument("--run-id", help="continue or rerun this run instead of starting a new one")
    ap.add_argument("--from", dest="source", type=Path, metavar="RUN",
                    help="start the run as a copy of this stored run folder; the source is not changed")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--plan", action="store_true", help="print each step that would be asked and the first part of "
                      "its request that differs from the stored one; ask nothing and write nothing")
    mode.add_argument("--only", metavar="STEP", help="ask this one step when its request differs, keep its answer in "
                      "calls/ (the old record moves aside) and stop: no result is built")
    ap.add_argument("--fresh", action="store_true", help="redo intake and ask every step again (old records are "
                    "moved to calls-<time>/)")
    ap.add_argument("--mask-amounts", action="store_true",
                    help="evaluation only, for a tender whose input document carries the firm's own prices: "
                         "amounts in kronor are masked in the text the model reads")
    ap.add_argument("--model", default="gemini-4-neon")
    ap.add_argument("--thinking", default="high")
    ap.add_argument("--keys", type=Path, default=data / "MANIFEST.json",
                    help="MANIFEST.json whose role 'estimate' files are answer keys the guard refuses")
    ap.add_argument("--runs", type=Path, default=data / "runs")
    a = ap.parse_args(argv)
    tender = a.tender.expanduser().resolve()
    source = a.source.expanduser().resolve() if a.source else None
    settings = {"tender": str(tender), "model": a.model, "thinking": a.thinking, "mask_amounts": a.mask_amounts}
    if (a.plan or a.only) and not (source or a.run_id):
        raise SystemExit(f"--{'plan' if a.plan else 'only'} needs a stored run: pass --run-id or --from")
    if source and not (source / "run.json").is_file():
        raise SystemExit(f"refused: {source} is not a run folder (it has no run.json)")
    if source and (made := load(source / "run.json")["settings"]) != settings:
        raise SystemExit(f"refused: {source} was made with {made}; pass the same flags")
    if a.plan:
        guard(tender, a.keys.expanduser())
        return plan(source or a.runs / a.slug / a.run_id, settings, a.fresh)
    run_id = a.run_id or datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    run = a.runs / a.slug / run_id
    if source and run.exists():
        raise SystemExit(f"refused: {run} exists; --from starts a new run")
    try:
        with reading(run), workers() as pool:
            return read_run(a, run, tender, source, settings, pool)
    except Only:
        return run
    except Stop as e:
        raise SystemExit(f"stopped: {e}\nrerun with --run-id {run_id} to continue") from None


@contextmanager
def reading(run: Path) -> Iterator[None]:
    """Hold the run's lock while this process reads it, with its pid in the lock file, and write to the run's events
    when the invocation starts and how it ends. A second process on the same run waits here until the first ends.
    SIGTERM, the API's cancel, ends the process at once: requests under way are dropped, the folder is left as it is,
    and --run-id continues it."""
    run.mkdir(parents=True, exist_ok=True)
    with (run / "lock").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        lock.truncate(0)
        lock.write(str(os.getpid()))
        lock.flush()

        def cancel(signum, frame):
            event(run, "run", "end", outcome="cancelled")
            os._exit(128 + signum)

        before = signal.signal(signal.SIGTERM, cancel)
        event(run, "run", "start")
        try:
            yield
        except BaseException as e:
            event(run, "run", "end", outcome=outcome(e), **why(e))
            raise
        else:
            event(run, "run", "end", outcome="done")
        finally:
            signal.signal(signal.SIGTERM, before)
            lock.truncate(0)


def outcome(e: BaseException) -> str:
    """How an invocation ended, by what ended it."""
    match e:
        case Stop() | Only():
            return "stopped"
        case SystemExit():
            return "refused"
        case KeyboardInterrupt():
            return "cancelled"
        case _:
            return "failed"


def read_run(a: argparse.Namespace, run: Path, tender: Path, source: Path | None, settings: dict,
             pool: Executor) -> Path:
    """Guard, intake, read and check, in a run whose lock this process holds, with the workers of pool. The pictures
    of PDF pages that intake leaves, or that a cut left undrawn, are handed to the workers once the model can be asked,
    and the check waits for them before it builds the result. A run that stops or fails ends once the worker
    processes have drawn what they were handed."""
    t0 = time.time()
    with step_events(run, "guard"):
        guard(tender, a.keys.expanduser())
    if source:
        shutil.copytree(source, run, dirs_exist_ok=True, ignore=shutil.ignore_patterns(*INVOCATION_FILES))
        meta = load(run / "run.json")
        save(run / "run.json", {**meta, "run_id": run.name, "from": str(source)})
        print(f"copied {source} to {run}", flush=True)
    if (run / "run.json").is_file():
        meta = load(run / "run.json")
        if meta["settings"] != settings:
            raise Refused("settings", f"refused: run {run.name} was made with {meta['settings']}; pass the same "
                          "flags, or omit --run-id for a new run")
    else:
        meta = {"slug": a.slug, "run_id": run.name, "created": now(), "settings": settings, "invocations": []}
        save(run / "run.json", meta)
    if a.fresh and (run / "calls").is_dir():
        shutil.move(run / "calls", aside(run))
    if a.fresh:
        shutil.rmtree(run / "intake", ignore_errors=True)     # what a cut intake kept of each file is read again
    did_intake = a.fresh or not (run / "intake.json").is_file()
    if did_intake:
        with step_events(run, "intake"):
            data = intake(tender, run, a.mask_amounts, pool)
        print(summary(data), flush=True)
    else:
        data = load(run / "intake.json")
    reader = Reader(run, data, a.model, a.thinking, only=a.only)
    drawing = pictures(pool, run, data)

    def log_invocation(outcome):
        meta["invocations"].append({"started": datetime.fromtimestamp(t0, UTC).isoformat(timespec="seconds"),
                                    "seconds": round(time.time() - t0, 1), "intake": did_intake,
                                    "requests": reader.live, "outcome": outcome})
        save(run / "run.json", meta)

    try:
        draft = read(reader)
    except Only as e:
        log_invocation(f"only {e}")
        print(f"only {e}" + (f"\nno result was built: continue with --run-id {run.name} to ask the steps that take "
                             "its answer" if reader.live else ""), flush=True)
        raise
    except Stop as e:
        log_invocation(f"stopped: {e}")
        raise
    if a.only:
        log_invocation(f"only {a.only}: no such step")
        raise SystemExit(f"--only {a.only}: this reading has no such step; its steps are "
                         + ", ".join(step_of(name) for name in records(run)))
    reader.put_aside_unused()
    with step_events(run, "check"):
        for part in drawing:
            part.result()
        files, checked = result(run, data, draft, meta["created"])
    for path, value in files.items():
        save(run / path, value)
    log_invocation("done")
    save(run / "report.json", told := report(run, meta, checked))
    q = told["quotes"]
    print(f"done: {run}\n  this invocation: {reader.live} requests, {time.time() - t0:.0f} s"
          f"\n  run: {told['requests']} requests, wall {told['wall_seconds']:.0f} s; "
          f"quotes verified {q['verified']}, moved {q['moved']}, dropped {q['dropped']}; "
          f"{told['posts']} posts, {told['hours']} h", flush=True)
    return run


def result(run: Path, data: dict, draft: dict, created: str) -> tuple[dict, dict]:
    """The files of the run's result but report.json, by their paths in the run, built by check from its intake and
    the model's draft, bundle.json last; and what check counted, for the report."""
    lines = {f["id"]: load(run / "b" / "lines" / f"{f['id']}.json") for f in data["files"] if f["kind"] in READ}
    index = labels(data)
    overlap = overlaps(data, index)
    bundle, checked, guided = build(draft, data, lines, run.parent.name, created, index, overlap)
    return {"b/labels.json": index,     # code's label index: the app draws a count's marks from it
            "b/overlaps.json": overlap,     # and counts a shared place once
            "b/guides.json": guided,     # the counts and posts the app shows as "ca", with the tender's line
            "b/files.json": file_check(data),     # the result's file check: see pipeline/README.md
            "bundle.json": bundle}, checked


def report(run: Path, meta: dict, checked: dict) -> dict:
    """report.json of a result built from every record in the run's calls/ (see pipeline/README.md)."""
    calls = [load(run / "calls" / name) for name in records(run)]
    return {"slug": run.parent.name, "run_id": run.name, "model": meta["settings"]["model"],
            "thinking": meta["settings"]["thinking"],
            "wall_seconds": round(sum(i["seconds"] for i in meta["invocations"] if i["intake"] or i["requests"]), 1),
            "requests": len(calls), "calls": records(run),
            "tokens": {k: sum(c["usage"][k] for c in calls) for k in ("prompt", "cached", "output", "thoughts")},
            **checked}


def rebuild(run: Path) -> dict[str, bytes]:
    """The result of a finished run as this code builds it from the run's intake and the answers its records hold,
    each file by its path in the run, report.json and then bundle.json last. It asks nothing, also when a step's
    request differs from its record, and writes nothing. Raises Stop when the records now in calls/ are not the ones
    the stored result was built from, a step has none, or one is of a step this code does not ask, as the form's of a
    reading made when the form had a request of its own; and Refused when a PDF is no longer where intake.json says."""
    meta, data = load(run / "run.json"), load(run / "intake.json")
    if load(run / "report.json").get("calls") != records(run):
        raise Stop("record", "the records in calls/ are not the ones its result was built from")
    reader = Reader(run, data, meta["settings"]["model"], meta["settings"]["thinking"], stored=True)
    draft = read(reader)
    if unused := [step_of(name) for name in records(run) if run / "calls" / name not in reader.used]:
        raise Stop("record", f"the records of {', '.join(unused)} answer no step this code asks")
    files, checked = result(run, data, draft, meta["created"])
    bundle = files.pop("bundle.json")
    files |= {"report.json": report(run, meta, checked), "bundle.json": bundle}
    return {path: dump(value) for path, value in files.items()}


def put(run: Path, files: dict[str, bytes]) -> Path:
    """Put each file in the run by its path, in one rename, in the order given, and keep each file it replaces at the
    same path in a new folder replaced-<time> of the run, which it returns. The replaced file is linked there first,
    so its path never lacks a file. When a file cannot be kept or put in place, each file it replaced is renamed
    back, which needs no free space, and each file it made where the run had none is removed: the result is as it
    was, and the error is raised again."""
    kept = run / f"replaced-{datetime.now(UTC).strftime('%Y%m%d-%H%M%S-%f')}"
    linked, made = [], []     # each path whose file is linked into kept; each path the run had no file at
    try:
        for path, data in files.items():
            if (run / path).is_file():
                (kept / path).parent.mkdir(parents=True, exist_ok=True)
                (kept / path).hardlink_to(run / path)
                linked.append(path)
            else:
                made.append(path)
            save(run / path, data)
    except BaseException:
        for path in made:
            (run / path).unlink(missing_ok=True)
        for path in linked:
            old, new = kept / path, run / path
            if old.samefile(new):
                old.unlink()     # the new file never went in: the link is all there is to take back
            else:
                old.replace(new)
        for folder in sorted([kept, *kept.rglob("*")] if kept.is_dir() else [], reverse=True):
            folder.rmdir()
        raise
    return kept


def plan(run: Path, settings: dict, fresh: bool) -> Path:
    """Print each step a continued run would ask and why, from its stored intake and records; write nothing."""
    if not (run / "run.json").is_file():
        raise SystemExit(f"--plan: {run} is not a run folder (it has no run.json)")
    if (made := load(run / "run.json")["settings"]) != settings:
        raise SystemExit(f"refused: {run} was made with {made}; pass the same flags")
    if fresh or not (run / "intake.json").is_file():
        print(f"{run}: intake and every step are asked: " + ("--fresh" if fresh else "it has no intake.json"))
        return run
    reader = Reader(run, load(run / "intake.json"), settings["model"], settings["thinking"], plan=True)
    read(reader)
    lines = [line for _, line in sorted(reader.planned)]
    print("\n".join([f"{run}: {len(lines)} steps would be asked", *lines]) if lines else
          f"{run}: nothing is asked; every step's request is the one its record holds", flush=True)
    return run


if __name__ == "__main__":
    main()
