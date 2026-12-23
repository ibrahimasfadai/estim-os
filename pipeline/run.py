"""One tender, end to end: intake, read, check -> runs/<slug>/<run_id>/ (see pipeline/README.md). read_tender is the
way in. While it reads a run, the process holds the run's lock and writes its events."""
import fcntl
import hashlib
import json
import os
import shutil
import time
import traceback
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from ai_gateway.serve import MANAGED
from pipeline import Refused, calculations, drawings, dump, event, load, preview, save, step_events, why, workbook
from pipeline.check import build, overlaps
from pipeline.closing import review_assumptions, review_quality
from pipeline.intake import file_check, intake, labels, pictures, summary
from pipeline.integrated import dispositions, read
from pipeline.read import MODEL, OUT, THINKING, Direct, Reader, Stop, records, step_of, tender_lines

# The reader's settings, as run.json keeps them beside the tender folder's path.
LIVE = {"model": MODEL, "thinking": THINKING, "mask_amounts": False,
        "integrated": {"experiment": MANAGED, "form_limit": OUT, "extract_thinking": THINKING, "mask_amounts": False,
                       "fast": True, "quality": True}}


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def read_tender(tender: Path, run: Path, direct: Direct) -> None:
    """Read a tender folder. The result, its answers and its events go to the run folder run, whose
    last two names are the tender's id and the run's. The model is asked through direct alone, and no setting of the
    machine changes the result. The same call again goes on where a reading stopped and asks only for what run lacks.
    Raises Stop when the reading cannot go on. A reading that stops or fails says so in the run's events."""
    tender, run = tender.resolve(), run.resolve()
    with reading(run):
        read_run(run, tender, direct)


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


@contextmanager
def reading(run: Path) -> Iterator[None]:
    """Hold the run's lock while this process reads it, with its pid in the lock file, and write to the run's events
    when the invocation starts and how it ends. A second process on the same run waits here until the first ends."""
    run.mkdir(parents=True, exist_ok=True)
    with (run / "lock").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        lock.truncate(0)
        lock.write(str(os.getpid()))
        lock.flush()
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
            lock.truncate(0)


def outcome(e: BaseException) -> str:
    """How an invocation ended, by what ended it."""
    match e:
        case Stop():
            return "stopped"
        case SystemExit():
            return "refused"
        case KeyboardInterrupt():
            return "cancelled"
        case _:
            return "failed"


def read_run(run: Path, tender: Path, direct: Direct) -> None:
    """Intake, read and check, in a run whose lock this process holds. A result already there is taken away first, so
    none stands beside answers it was not built from."""
    t0 = time.time()
    settings = {"tender": str(tender), **LIVE}
    if (run / "run.json").is_file():
        meta = load(run / "run.json")
        if meta["settings"] != settings:
            raise Refused("settings", f"refused: run {run.name} was made with {meta['settings']}; use a new run")
    else:
        meta = {"slug": run.parent.name, "run_id": run.name, "created": now(), "settings": settings, "invocations": []}
        save(run / "run.json", meta)
    (run / "bundle.json").unlink(missing_ok=True)
    did_intake = not (run / "intake.json").is_file()
    if did_intake:
        with step_events(run, "intake"):
            data = intake(tender, run)
        print(summary(data), flush=True)
    else:
        data = load(run / "intake.json")
        if not workbook.current_intake(data):
            raise Refused("settings", f"refused: the intake of run {run.name} lacks what the reader needs of a "
                          "spreadsheet; use a new run")
    reader = Reader(run, data, direct)
    direct.checkpoint()

    def log_invocation(outcome):
        meta["invocations"].append({"started": datetime.fromtimestamp(t0, UTC).isoformat(timespec="seconds"),
                                    "seconds": round(time.time() - t0, 1), "intake": did_intake,
                                    "requests": reader.live, "outcome": outcome})
        save(run / "run.json", meta)

    try:
        draft = read(reader)
    except Stop as e:
        log_invocation(f"stopped: {e}")
        raise
    reader.put_aside_unused()
    with step_events(run, "check"):
        pictures(run / "b", data["files"])
        files, checked = result(run, data, draft, meta["created"])
        review_sources(run, files, checked)
    bundle = files.pop("bundle.json")
    log_invocation("done")
    told = report(run, meta, checked)
    for name, value in {**files, "report.json": told, "bundle.json": bundle}.items():
        save(run / name, value)
    q = told["quotes"]
    print(f"done: {run}\n  this invocation: {reader.live} requests, {time.time() - t0:.0f} s"
          f"\n  run: {told['requests']} requests, wall {told['wall_seconds']:.0f} s; "
          f"quotes verified {q['verified']}, moved {q['moved']}, dropped {q['dropped']}; "
          f"{told['posts']} posts, {told['hours']} h", flush=True)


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
    audit = draft.pop("_audit")
    index = labels(data, lines)
    overlap = overlaps(data, index)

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
        review_quality(bundle, audit)

    bundle, checked, guided = build(draft, data, lines, run.parent.name, created, index, overlap, review, sums)
    checked["integrated"] = {**audit, **dispositions(bundle)}
    bundle["qualityReview"] = quality_review(bundle, checked["integrated"])
    scope = draft.get("pages", {}).get("sections", {})     # a reading that gave up its plan has none
    if counted := drawings.table(bundle, data, index, overlap, lines, scope):
        bundle["tables"].append(counted)
    return {"b/labels.json": index,     # code's label index, which counts are checked by
            "b/overlaps.json": overlap,     # the places two sheets share, counted once
            "b/guides.json": guided,     # the counts and posts the tender calls only a guide, with its line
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


def report(run: Path, meta: dict, checked: dict) -> dict:
    """report.json of a result built from every record in the run's calls/ (see pipeline/README.md), and, when there
    are any, the answers beside them that were not whole, whose steps were asked again."""
    checked["integrated"]["attempts"] = attempt_totals(run)
    calls = [load(run / "calls" / name) for name in records(run)]
    again = [load(p) for p in sorted((run / "calls").glob("*.incomplete.json"))]
    checked["integrated"]["failed_dropped"] = [
        {k: a[k] for k in ("step", "attempt_ids", "dropped")} for a in again if a.get("dropped")]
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
    request differs from its record, and writes nothing. Raises Stop when another reader made the run, the records now
    in calls/ are not the ones the stored result was built from, or a step has none. Raises Refused when a PDF is no
    longer where intake.json says."""
    meta, data = load(run / "run.json"), load(run / "intake.json")
    if meta["settings"].get("integrated") != LIVE["integrated"]:
        raise Stop("record", "another reader made this run, and its answers do not fit the questions of this one")
    if not (run / "bundle.json").is_file():
        raise Stop("record", "this reading has no completed bundle")
    if load(run / "report.json").get("calls") != records(run):
        raise Stop("record", "the records in calls/ are not the ones its result was built from")
    reader = Reader(run, data)
    draft = read(reader)
    if unused := [step_of(name) for name in records(run) if run / "calls" / name not in reader.used]:
        raise Stop("record", f"the records of {', '.join(unused)} answer no step this code asks")
    files, checked = result(run, data, draft, meta["created"])
    review_sources(run, files, checked)
    bundle = files.pop("bundle.json")
    files |= {"report.json": report(run, meta, checked), "bundle.json": bundle}
    return {path: dump(value) for path, value in files.items()}
