"""One tender, end to end: answer-key guard, intake, read, check -> runs/<slug>/<run_id>/ (see pipeline/README.md).

Run: .venv/bin/python -I pipeline/run.py <tender dir> <slug> [--run-id ID | --from RUN] [--plan | --only STEP]
     [--fresh] [--mask-amounts] [--integrated [--fast [--quality]]] [--form-limit TOKENS] [--stored]
Without --run-id or --from a new run starts. With --run-id the run continues: intake and every step whose request is
the one its record holds are kept, so rerunning a finished run with unchanged code makes no model request and writes
the same bundle.json. --from starts a new run as a copy of a stored one. For an interrupted integrated copy,
--run-id finishes copying from the original source before reading. --plan says which steps would be asked and asks
nothing. --only asks one step and builds no result.
While it reads a run, the process holds the run's lock and writes its events (see pipeline/README.md); SIGTERM cancels.
The model steps start once intake has the text; the workers draw the page pictures meanwhile, and the result is built
once every picture is drawn.
"""
import argparse
import fcntl
import hashlib
import json
import os
import shutil
import signal
import sys
import tempfile
import time
import traceback
from collections.abc import Iterator
from concurrent.futures import Executor
from contextlib import ExitStack, contextmanager, nullcontext
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ai_gateway.serve import MANAGED  # noqa: E402
from pipeline import Refused, data_dir, dump, event, load, preview, save, step_events, why  # noqa: E402
from pipeline.check import build, overlaps  # noqa: E402
from pipeline.intake import file_check, guard, intake, labels, pictures, summary, workers  # noqa: E402
from pipeline.read import (  # noqa: E402
    CALCULATION,
    EXPERIMENT,
    FAST_MODEL,
    FAST_OUT,
    MAX_OUT,
    Direct,
    Only,
    Reader,
    Stop,
    aside,
    read,
    records,
    step_of,
    tender_lines,
)

# The live reader's settings, as run.json keeps them beside the tender folder's path.
LIVE = {"model": FAST_MODEL, "thinking": "low", "mask_amounts": False,
        "integrated": {"experiment": MANAGED, "form_limit": FAST_OUT, "extract_thinking": "low", "mask_amounts": False,
                       "fast": True, "quality": True}}
INVOCATION_FILES = ("lock", "events.jsonl", "log.txt", "preview.json", "attempts.jsonl", ".replaceable")
REFRESH = ".fresh"
COPY = ".copy.json"


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def read_tender(tender: Path, run: Path, direct: Direct) -> None:
    """Read a tender folder with the live reader. The result, its answers and its events go to the run folder run, whose
    last two names are the tender's id and the run's. The model is asked through direct alone, and no setting of the
    machine changes the result. The same call again goes on where a reading stopped and asks only for what run lacks.
    Raises Stop when the reading cannot go on. One process reads: the server has memory for no more."""
    tender, run = tender.resolve(), run.resolve()
    with reading(run, True, signals=False), workers(1) as pool:
        read_run(run, tender, {"tender": str(tender), **LIVE}, pool, time.time(), direct)


def take_intake(stored: Path, run: Path) -> Path:
    """Give the new run folder run the intake of a stored one, without its answers, and return the tender folder that
    read_tender then takes. The tender's PDFs must be where the stored intake found them."""
    if not (run / "intake.json").is_file():
        for name in ("files.json", "b/manifest.json", "b/lines", "b/pages", "b/thumbs", "cuts", "intake.json"):
            if (stored / name).is_dir():
                shutil.copytree(stored / name, run / name, dirs_exist_ok=True)
            elif (stored / name).is_file():
                save(run / name, (stored / name).read_bytes())
    return Path(load(run / "intake.json")["root"])


def second_build(run: Path) -> str:
    """Build a finished run's result again and say how that went: "" when every file is the same, else the files that
    differ, or the type of the error that ended it and its line here. An error's words can quote the tender, so they
    are left out."""
    try:
        differ = [name for name, data in rebuild(run).items() if (run / name).read_bytes() != data]
    except (Exception, SystemExit) as error:
        at = [f for f in traceback.extract_tb(error.__traceback__) if Path(f.filename).parent == Path(__file__).parent]
        return f"failed: {type(error).__name__} at {Path(at[-1].filename).name}:{at[-1].lineno}"
    return f"differs: {', '.join(differ)}" if differ else ""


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
    mode.add_argument("--stored", action="store_true", help="rebuild a finished run in memory from its stored "
                      "answers and settings, making no request and writing nothing")
    mode.add_argument("--only", metavar="STEP", help="ask this one step when its request differs, keep its answer in "
                      "calls/ (the old record moves aside) and stop: no result is built")
    ap.add_argument("--fresh", action="store_true", help="redo intake and ask every step again (old records are "
                    "moved to calls-<time>/). For a finished integrated reading served by the app, use a new run ID")
    ap.add_argument("--mask-amounts", action="store_true",
                    help="evaluation only, for a tender whose input document carries the firm's own prices: "
                         "amounts in kronor are masked in the text the model reads")
    ap.add_argument("--integrated", action="store_true", default=os.environ.get("ESTIM_INTEGRATED") == "1",
                    help="development only: try the combined reading under the experiment budget")
    ap.add_argument("--fast", action="store_true", help="development only: use Flash with --integrated")
    ap.add_argument("--quality", action="store_true", help="development only: try the quality changes with --fast")
    ap.add_argument("--form-limit", type=int, help="integrated form output limit in tokens, default 65536")
    ap.add_argument("--model")
    ap.add_argument("--thinking")
    ap.add_argument("--keys", type=Path, default=data / "MANIFEST.json",
                    help="MANIFEST.json whose role 'estimate' files are answer keys the guard refuses")
    ap.add_argument("--runs", type=Path, default=data / "runs")
    a = ap.parse_args(argv)
    if a.fast and not a.integrated:
        ap.error("--fast needs --integrated")
    a.fast = a.fast or (a.integrated and os.environ.get("ESTIM_FAST_READING") == "1")
    if a.quality and not a.fast:
        ap.error("--quality needs --integrated --fast")
    a.quality = a.quality or (a.fast and os.environ.get("ESTIM_QUALITY_READING") == "1")
    tender = a.tender.expanduser().resolve()
    source = a.source.expanduser().resolve() if a.source else None
    if a.integrated and a.mask_amounts:
        ap.error("--integrated cannot use --mask-amounts")
    if a.stored:
        if not (source or a.run_id) or a.fresh:
            ap.error("--stored needs a finished --run-id or --from and cannot use --fresh")
        folder = source or a.runs / a.slug / a.run_id
        try:
            rebuilt = rebuild(folder)
        except (Stop, FileNotFoundError) as error:
            raise SystemExit(f"cannot rebuild: {error}") from None
        print(f"{folder}: rebuilt {len(rebuilt)} files in memory from stored records")
        return folder
    maximum = FAST_OUT if a.fast else MAX_OUT
    if a.form_limit is not None and (not a.integrated or not 1 <= a.form_limit <= maximum):
        ap.error(f"--form-limit needs --integrated and a token count from 1 to {maximum}")
    if a.fast:
        if a.model not in (None, FAST_MODEL) or a.thinking not in (None, "low"):
            ap.error(f"--fast uses {FAST_MODEL} with low thinking")
        a.model, a.thinking = FAST_MODEL, "low"
    elif a.integrated and (a.model not in (None, CALCULATION["model"]) or a.thinking not in (None, "medium")):
        ap.error("--integrated uses gemini-4-hydrogen with low extraction and medium calculation")
    a.model = a.model or (CALCULATION["model"] if a.integrated else "gemini-4-neon")
    a.thinking = a.thinking or ("medium" if a.integrated else "high")
    settings = {"tender": str(tender), "model": a.model, "thinking": a.thinking, "mask_amounts": a.mask_amounts}
    if a.integrated:
        settings["integrated"] = {"experiment": EXPERIMENT, "form_limit": a.form_limit or 65536,
                                  "extract_thinking": "low", "mask_amounts": a.mask_amounts}
        if a.fast:
            settings["integrated"]["fast"] = True
            if a.quality:
                settings["integrated"]["quality"] = True
    if (a.plan or a.only) and not (source or a.run_id):
        raise SystemExit(f"--{'plan' if a.plan else 'only'} needs a stored run: pass --run-id or --from")
    run_id = a.run_id or datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    run = a.runs / a.slug / run_id
    pending = None if a.plan and source else copy_intent(run)
    if pending is not None:
        if (settings != pending["settings"] or (source and str(source) != pending["source"])
                or (a.only and a.only != pending["only"]) or (a.fresh and not pending["fresh"])):
            raise SystemExit(f"refused: {run} has an unfinished copy. Resume with its original settings and source")
        source = Path(pending["source"])
        a.only, a.fresh = pending["only"], pending["fresh"]
    if source and (source / COPY).exists():
        raise SystemExit(f"refused: {source} has an unfinished copy. Resume it before copying")
    if source and not (source / "run.json").is_file():
        raise SystemExit(f"refused: {source} is not a run folder (it has no run.json)")
    if source and (made := load(source / "run.json")["settings"]) != settings:
        raise SystemExit(f"refused: {source} was made with {made}; pass the same flags")
    if a.plan:
        guard(tender, a.keys.expanduser())
        return plan(source or a.runs / a.slug / a.run_id, settings, a.fresh)
    if source and run.exists() and not pending:
        raise SystemExit(f"refused: {run} exists; --from starts a new run")
    try:
        with ExitStack() as stack:
            with copying(source) if source and a.integrated else nullcontext():
                if source and a.integrated and not pending:
                    pending = reserve_copy(source, run, settings, a.only, a.fresh)
                stack.enter_context(reading(run, a.integrated))
                # Another process may have completed or reserved the destination while we waited.
                if copy_intent(run) != pending:
                    raise SystemExit(f"refused: {run} changed. Resume with --run-id {run_id}")
                t0 = time.time()
                with step_events(run, "guard"):
                    guard(tender, a.keys.expanduser())
                if source:
                    copy_run(source, run, pending)
            with workers() as pool:
                return read_run(run, tender, settings, pool, t0, fresh=a.fresh, only=a.only)
    except Only:
        return run
    except Stop as e:
        raise SystemExit(f"stopped: {e}\nrerun with --run-id {run_id} to continue") from None


@contextmanager
def reading(run: Path, integrated: bool = False, *, signals: bool = True) -> Iterator[None]:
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

        if integrated:
            # An interrupted reader from before the marker lock may have moved the old bundle aside.
            retired, bundle = run / ".retiring", run / "bundle.json"
            if retired.is_file() and not bundle.exists():
                retired.replace(bundle)
            # Only a new ID gets permission. The app can withdraw it permanently, even before a pin.
            if not (run / "run.json").exists() and not bundle.exists():
                (run / ".replaceable").touch(mode=0o600)

        def cancel(signum, frame):
            preview.clear(run)
            event(run, "run", "end", outcome="cancelled")
            os._exit(128 + signum)

        if signals:
            before = signal.signal(signal.SIGTERM, cancel)
        preview.clear(run)
        event(run, "run", "start")
        try:
            yield
        except BaseException as e:
            event(run, "run", "end", outcome=outcome(e), **why(e))
            raise
        else:
            event(run, "run", "end", outcome="done")
        finally:
            preview.clear(run)
            if signals:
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


@contextmanager
def copying(source: Path) -> Iterator[None]:
    """Hold the source still until the intake, answers and inherited ledger have all been copied."""
    lock = source / "lock"
    with lock.open("rb") if lock.is_file() else nullcontext() as held:
        if held:
            try:
                fcntl.flock(held, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                raise SystemExit(f"refused: {source} is being read; wait before copying") from None
        if (source / REFRESH).exists():
            raise SystemExit(f"refused: {source} has an unfinished refresh; resume it before copying")
        if (source / COPY).exists():
            raise SystemExit(f"refused: {source} has an unfinished copy. Resume it before copying")
        yield


def copy_intent(run: Path) -> dict | None:
    try:
        return load(run / COPY)
    except FileNotFoundError:
        return None


def copy_digest(folder: Path, ledger: str | None = None) -> str:
    """The replay inputs, with the original dispatch ledger at its name in the destination."""
    files = {path.relative_to(folder).as_posix(): path for pattern in
             ("intake.json", "calls/*.json", "splits/*.json", "inherited/*.jsonl", "b/lines/*.json")
             for path in folder.glob(pattern)}
    if ledger and (folder / "attempts.jsonl").is_file():
        files[f"inherited/{ledger}"] = folder / "attempts.jsonl"
    hashes = {}
    for name, path in sorted(files.items()):
        with path.open("rb") as stream:
            hashes[name] = hashlib.file_digest(stream, "sha256").hexdigest()
    if ledger and (folder / "bundle.json").is_file():
        calls = {name.removeprefix("calls/"): sha for name, sha in hashes.items()
                 if name.startswith("calls/") and not name.endswith(".incomplete.json")}
        report = folder / "report.json"
        if not report.is_file() or load(report).get("calls") != calls:
            raise SystemExit(f"refused: {folder} is missing the records for its published result")
    return hashlib.sha256(dump(hashes)).hexdigest()


def reserve_copy(source: Path, run: Path, settings: dict, only: str | None, fresh: bool) -> dict:
    """The very first visible destination contains the instruction to finish this copy before reading it."""
    if source in run.resolve().parents:
        raise SystemExit(f"refused: {run} cannot be inside its source")
    stamp = time.time_ns()
    while (source / "inherited" / f"{stamp}.jsonl").exists():
        stamp += 1
    pending = {"source": str(source), "only": only, "fresh": fresh, "settings": settings, "stamp": stamp}
    run.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".copy-", dir=run.parent.parent) as tmp:
        save(Path(tmp) / COPY, pending)
        try:
            Path(tmp).rename(run)
        except OSError:
            if run.exists():
                raise SystemExit(f"refused: {run} exists; --from starts a new run") from None
            raise
    return pending


def copy_run(source: Path, run: Path, pending: dict | None) -> None:
    """While intent remains, a retry recopies the same generation and overwrites the same inherited ledger."""
    if (run / "bundle.json").exists() or (run / "attempts.jsonl").exists() or (
            not pending and (run / "run.json").exists()):
        raise SystemExit(f"refused: {run} exists; --from starts a new run")
    if not pending:
        shutil.copytree(source, run, dirs_exist_ok=True, ignore=shutil.ignore_patterns(*INVOCATION_FILES))
    elif not pending["fresh"]:
        from pipeline.operations import verify_dispatches

        ledger = f"{pending['stamp']:d}.jsonl"
        digest = copy_digest(source, ledger)
        if "digest" not in pending:
            verify_dispatches(source)
            pending["digest"] = digest
            save(run / COPY, pending)
        elif digest != pending["digest"]:
            raise SystemExit(f"refused: the records in {source} changed during the copy. Start again with --from")
        # Invocation files at the root belong to this reader. Keep nested ledgers in earlier archives.
        ignored = {*INVOCATION_FILES, "bundle.json", "run.json", ".retiring"}
        shutil.copytree(source, run, dirs_exist_ok=True,
                        ignore=lambda folder, names: ignored.intersection(names) if Path(folder) == source else set())
        if (source / "attempts.jsonl").is_file():
            inherited = run / "inherited"
            inherited.mkdir(exist_ok=True)
            shutil.copyfile(source / "attempts.jsonl", inherited / ledger)
        if copy_digest(run) != pending["digest"]:
            raise SystemExit(f"refused: incomplete copy in {run}. Resume with --run-id {run.name}")
    meta = load(source / "run.json")
    save(run / "run.json", {**meta, "run_id": run.name, "from": str(source)})
    if pending:
        (run / COPY).unlink()
    print(f"copied {source} to {run}", flush=True)


def archive_records(run: Path, archive: Path) -> None:
    if (run / "calls").is_dir():
        shutil.move(run / "calls", archive)
    for name in ("attempts.jsonl", "inherited", "splits"):
        if (run / name).exists():
            archive.mkdir(exist_ok=True)
            shutil.move(run / name, archive)


def refresh(run: Path) -> None:
    """Finish the same archive after cancellation, even if calls/ and the ledger already moved.

    The pending directory is the intent. Nothing writes new inputs or dispatches until it is gone.
    Moving the staged records out is one rename. A cut after that rename just leaves an empty intent.
    """
    from pipeline.operations import replacement

    pending = run / REFRESH
    if not pending.exists():
        replacement(run)
    pending.mkdir(exist_ok=True)
    try:
        replacement(run, unpublish=True)
    except Refused:
        # The app opened the published run between the two checks. No files have moved yet.
        pending.rmdir()
        raise
    archive = pending / "calls"
    archive_records(run, archive)
    # Keep the prior inputs apart from call records. The API must never serve an old page as a new document.
    for name in ("intake.json", "intake", "files.json", "report.json", "b", "cuts", "unzipped"):
        if (run / name).exists():
            previous = archive / "previous"
            previous.mkdir(parents=True, exist_ok=True)
            (run / name).rename(previous / name)
    if archive.exists():
        archive.rename(aside(run))
    pending.rmdir()


def read_run(run: Path, tender: Path, settings: dict, pool: Executor, t0: float, direct: Direct | None = None,
             *, fresh: bool = False, only: str | None = None) -> Path:
    """Intake, read and check, in a run whose lock this process holds, with the workers of pool. The pictures
    of PDF pages that intake leaves, or that a cut left undrawn, are handed to the workers once the model can be asked,
    and the check waits for them before it builds the result. A run that stops or fails ends once the worker
    processes have drawn what they were handed."""
    integrated, masked = settings.get("integrated"), settings["mask_amounts"]
    if (run / "run.json").is_file():
        meta = load(run / "run.json")
        if meta["settings"] != settings:
            raise Refused("settings", f"refused: run {run.name} was made with {meta['settings']}; pass the same "
                          "flags, or omit --run-id for a new run")
    else:
        meta = {"slug": run.parent.name, "run_id": run.name, "created": now(), "settings": settings, "invocations": []}
        save(run / "run.json", meta)
    if integrated:
        from pipeline.operations import replacement
        if fresh or (run / REFRESH).exists():
            refresh(run)
        elif not (run / "intake.json").is_file():
            replacement(run, unpublish=True)
    elif fresh:
        archive_records(run, aside(run))
        shutil.rmtree(run / "intake", ignore_errors=True)
    did_intake = fresh or not (run / "intake.json").is_file()
    if did_intake:
        with step_events(run, "intake"):
            data = intake(tender, run, masked, pool, integrated=bool(integrated))
        print(summary(data), flush=True)
    else:
        data = load(run / "intake.json")
    reader = Reader(run, data, settings["model"], settings["thinking"], only=only, integrated=integrated)
    reader.direct = direct
    progress = None
    if not (integrated or only or masked or data.get("masked") is not False
            or (run / "bundle.json").exists()):
        progress = preview.Ordinary(run, data)
    if direct:
        direct.checkpoint()
        drawing = pictures(pool, run, data, cited=reader.draw)
    else:
        drawing = pictures(pool, run, data, progress.deferred if progress else None)

    def log_invocation(outcome):
        meta["invocations"].append({"started": datetime.fromtimestamp(t0, UTC).isoformat(timespec="seconds"),
                                    "seconds": round(time.time() - t0, 1), "intake": did_intake,
                                    "requests": reader.live, "outcome": outcome})
        save(run / "run.json", meta)

    try:
        draft = read(reader, progress=progress)
    except Only as e:
        log_invocation(f"only {e}")
        print(f"only {e}" + (f"\nno result was built: continue with --run-id {run.name} to ask the steps that take "
                             "its answer" if reader.live else ""), flush=True)
        raise
    except Stop as e:
        log_invocation(f"stopped: {e}")
        raise
    if only:
        log_invocation(f"only {only}: no such step")
        raise SystemExit(f"--only {only}: this reading has no such step; its steps are "
                         + ", ".join(step_of(name) for name in records(run)))
    if integrated and (run / "bundle.json").is_file() and any(
            run / "calls" / name not in reader.used for name in records(run)):
        replacement(run, unpublish=True)
    reader.put_aside_unused()
    with step_events(run, "check"):
        for part in drawing:
            part.result()
        files, checked = result(run, data, draft, meta["created"])
        if direct:
            review_sources(run, files, checked)
    bundle = files.pop("bundle.json")
    log_invocation("done")
    told = report(run, meta, checked)
    files.update({"report.json": told, "bundle.json": bundle})
    # Leave the committed generation visible on a no-op, including when it is pinned.
    if not integrated or not all((run / name).is_file() and (run / name).read_bytes() == dump(value)
                                   for name, value in files.items()):
        if integrated:
            replacement(run, unpublish=True)
        for path, value in files.items():
            save(run / path, value)
    q = told["quotes"]
    print(f"done: {run}\n  this invocation: {reader.live} requests, {time.time() - t0:.0f} s"
          f"\n  run: {told['requests']} requests, wall {told['wall_seconds']:.0f} s; "
          f"quotes verified {q['verified']}, moved {q['moved']}, dropped {q['dropped']}; "
          f"{told['posts']} posts, {told['hours']} h", flush=True)
    return run


def review_sources(run: Path, files: dict, checked: dict) -> None:
    """A managed delivery must reproduce its final evidence as well as the calculation."""
    audit = checked["integrated"]
    gaps = ("unmapped", "unsourced")
    issues = ("missing_materials", "duplicate_purchases", "undocumented_purchases", "unresolved_tallies")
    sources = preview.final_sources(run, files["bundle.json"])
    closing = audit["closing"]
    intact = not checked["dropped"] and not any(audit[k] for k in gaps) and not any(closing[k] for k in issues)
    missing = audit["missing_quantities"]
    sources["complete"] = intact and not missing and not audit["unresolved"]
    if intact and missing:
        checklist = {c["id"]: [n for n in c["posts"] if n in closing["unavailable"]]
                     for c in files["bundle.json"]["checklist"] if closing["checklist"].get(c["id"]) == "saknas"}
        sources["quantityGaps"] = {"posts": missing, "checklist": checklist}
    files["sources.json"] = sources
    checked["sources_sha256"] = hashlib.sha256(dump(sources)).hexdigest()


def quality_review(bundle: dict, audit: dict) -> dict:
    """Keep reading-time review decisions separate from the estimator's later edits and sign-offs."""
    closing = audit["closing"]
    unresolved = set(audit["unresolved"])
    reasons = {k["id"]: closing["unavailable"][k["posts"][0]] if k["posts"] else "unassigned"
               for k in bundle["krav"] if k["id"] in unresolved}
    return {"unresolved": reasons, "missingMaterials": closing["missing_materials"],
            **({"calculations": closing["calculations"]} if "calculations" in closing else {}),
            "unresolvedTallies": len(closing["unresolved_tallies"]),
            "assumedPurchases": len(closing["assumed_purchases"]),
            "undocumentedAssumptions": len(closing["assumptions"])}


def result(run: Path, data: dict, draft: dict, created: str) -> tuple[dict, dict]:
    """The files of the run's result but report.json, by their paths in the run, built by check from its intake and
    the model's draft, bundle.json last; and what check counted, for the report."""
    lines = tender_lines(run, data)
    audit = draft.pop("_audit", None)
    quality = audit is not None and "missing_materials" in audit["closing"]
    index = labels(data, quality_lines=lines) if quality else labels(data)
    overlap = overlaps(data, index)
    inputs = draft, data, lines, run.parent.name, created, index, overlap
    if audit is None:
        bundle, checked, guided = build(*inputs)
    else:
        from pipeline import calculations, drawings
        from pipeline.closing import review_assumptions, review_quality
        from pipeline.integrated import dispositions

        def sums(posts, tallies, rows, visible, index, dup):
            routes = audit["tally_plan"]["observations"]
            reviewed = calculations.review(posts, tallies, rows, visible, index, dup, routes)
            if reviewed:
                audit["closing"]["calculations"] = reviewed
            # Unannotated groups get a breakdown but retain the ordinary source checks. So does one stated number.
            annotated = {nr for t in tallies if "part" in t for nr in t["posts"]}
            return {p["nr"]: reviewed[p["nr"]] for p in posts if p["nr"] in annotated
                    and not calculations.one_number(p, reviewed[p["nr"]]["parts"], routes)}

        def review(bundle):
            review_assumptions(bundle, audit["closing"]["assumptions"])
            if quality:
                review_quality(bundle, audit)

        bundle, checked, guided = build(*inputs, review_posts=review, review_counts=sums if quality else None)
        checked["integrated"] = {**audit, **dispositions(bundle, quality=quality)}
        if quality:
            bundle["qualityReview"] = quality_review(bundle, checked["integrated"])
            scope = draft.get("pages", {}).get("sections", {})     # a reading that gave up its plan has none
            if counted := drawings.table(bundle, data, index, overlap, lines, scope):
                bundle["tables"].append(counted)
    return {"b/labels.json": index,     # code's label index: the app draws a count's marks from it
            "b/overlaps.json": overlap,     # and counts a shared place once
            "b/guides.json": guided,     # the counts and posts the app shows as "ca", with the tender's line
            "b/files.json": file_check(data),     # the result's file check: see pipeline/README.md
            "bundle.json": bundle}, checked


def attempt_totals(run: Path) -> dict:
    """Known tokens over all dispatches, including failed answers and retries. Unknown charges stay unknown."""
    path = run / "attempts.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines()] if path.is_file() else []
    ends = [r for r in rows if r["event"] == "end"]
    started = sum(r["event"] == "start" for r in rows)
    tokens = {k: sum(u[k] for r in ends if (u := r.get("usage")) and type(u.get(k)) is int)
              for k in ("prompt", "cached", "output", "thoughts")}
    return {"started": started, "finished": len(ends), "without_usage": started - sum("usage" in r for r in ends),
            "known_tokens": tokens, "experiment": [r for r in rows if r["event"] == "experiment"]}


def report(run: Path, meta: dict, checked: dict, *, legacy: bool = False) -> dict:
    """report.json of a result built from every record in the run's calls/ (see pipeline/README.md), and, when there
    are any, the answers beside them that were not whole, whose steps were asked again."""
    if "integrated" in checked:
        checked["integrated"]["attempts"] = attempt_totals(run)
    calls = [load(run / "calls" / name) for name in records(run)]
    # Before list batches the report counted only complete answers, even after a cut and successful retry.
    again = [] if legacy else [load(p) for p in sorted((run / "calls").glob("*.incomplete.json"))]
    if "integrated" in checked:
        checked["integrated"]["failed_dropped"] = [
            {"step": a["step"], "attempt_ids": a["attempt_ids"], "dropped": a["dropped"]}
            for a in again if a.get("dropped")]
    return {"slug": run.parent.name, "run_id": run.name, "model": meta["settings"]["model"],
            "thinking": meta["settings"]["thinking"],
            "wall_seconds": round(sum(i["seconds"] for i in meta["invocations"] if i["intake"] or i["requests"]), 1),
            "requests": len(calls), "calls": records(run),
            "tokens": {k: sum(c["usage"][k] for c in calls) for k in ("prompt", "cached", "output", "thoughts")},
            **({"asked_again": [{k: a[k] for k in ("step", "finish", "seconds", "usage") if k in a} for a in again]}
               if again else {}),
            **checked}


def rebuild(run: Path) -> dict[str, bytes]:
    """The result of a finished run as this code builds it from the run's intake and the answers its records hold,
    each file by its path in the run, report.json and then bundle.json last. It asks nothing, also when a step's
    request differs from its record, and writes nothing. Raises Stop when the records now in calls/ are not the ones
    the stored result was built from, a step has none, or a record belongs to a different reading layout.
    Raises Refused when a PDF is no longer where intake.json says."""
    meta, data = load(run / "run.json"), load(run / "intake.json")
    if "integrated" in meta["settings"] and not (run / "bundle.json").is_file():
        raise Stop("record", "this reading has no completed bundle")
    original = load(run / "report.json")
    if original.get("calls") != records(run):
        raise Stop("record", "the records in calls/ are not the ones its result was built from")
    reader = Reader(run, data, meta["settings"]["model"], meta["settings"]["thinking"], stored=True,
                    integrated=meta["settings"].get("integrated"))
    draft = read(reader)
    if unused := [step_of(name) for name in records(run) if run / "calls" / name not in reader.used]:
        raise Stop("record", f"the records of {', '.join(unused)} answer no step this code asks")
    files, checked = result(run, data, draft, meta["created"])
    if "sources_sha256" in original:
        review_sources(run, files, checked)
    bundle = files.pop("bundle.json")
    files |= {"report.json": report(run, meta, checked, legacy=reader.legacy), "bundle.json": bundle}
    return {path: dump(value) for path, value in files.items()}


def plan(run: Path, settings: dict, fresh: bool) -> Path:
    """Print each step a continued run would ask and why, from its stored intake and records; write nothing."""
    if not (run / "run.json").is_file():
        raise SystemExit(f"--plan: {run} is not a run folder (it has no run.json)")
    if (made := load(run / "run.json")["settings"]) != settings:
        raise SystemExit(f"refused: {run} was made with {made}; pass the same flags")
    if fresh or (run / REFRESH).exists() or not (run / "intake.json").is_file():
        why = "--fresh" if fresh or (run / REFRESH).exists() else "it has no intake.json"
        print(f"{run}: intake and every step are asked: " + why)
        return run
    reader = Reader(run, load(run / "intake.json"), settings["model"], settings["thinking"], plan=True,
                    integrated=settings.get("integrated"))
    read(reader)
    lines = [line for _, line in sorted(reader.planned)]
    print("\n".join([f"{run}: {len(lines)} steps would be asked", *lines]) if lines else
          f"{run}: nothing is asked; every step's request is the one its record holds", flush=True)
    return run


if __name__ == "__main__":
    main()
