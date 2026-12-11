"""One tender, end to end: answer-key guard, intake, read, check -> runs/<slug>/<run_id>/ (see pipeline/README.md).

Run: .venv/bin/python -I pipeline/run.py <tender dir> <slug> [--run-id ID] [--fresh] [--mask-amounts]
Without --run-id a new run starts. With it, the run continues where it stopped: intake and every step whose call
record exists are reused, so rerunning a finished run makes no model request and writes the same bundle.json.
"""
import argparse
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pipeline import data_dir, load, save  # noqa: E402
from pipeline.check import build  # noqa: E402
from pipeline.intake import guard, intake, summary  # noqa: E402
from pipeline.read import Reader, Stop, read  # noqa: E402


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def main(argv=None) -> Path:
    data = data_dir()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("tender", type=Path, help="the tender folder as received")
    ap.add_argument("slug", help="the project slug; the bundle's meta.id")
    ap.add_argument("--run-id", help="continue or rerun this run instead of starting a new one")
    ap.add_argument("--fresh", action="store_true", help="redo intake and ask every step again (old records are "
                    "moved to calls-<time>/)")
    ap.add_argument("--mask-amounts", action="store_true",
                    help="evaluation only, for brf-karolinagarden: its input document carries the firm's own "
                         "prices, so amounts in kronor are masked in the text the model reads")
    ap.add_argument("--model", default="gemini-4-neon")
    ap.add_argument("--thinking", default="high")
    ap.add_argument("--keys", type=Path, default=data / "MANIFEST.json",
                    help="MANIFEST.json whose role 'estimate' files are answer keys the guard refuses")
    ap.add_argument("--runs", type=Path, default=data / "runs")
    ap.add_argument("--budget-usd", type=float, default=float("inf"),
                    help="optional cap: no new request once the ledger <runs>/spend.jsonl holds this much")
    a = ap.parse_args(argv)
    t0 = time.time()
    tender = a.tender.expanduser().resolve()
    guard(tender, a.keys.expanduser())
    run_id = a.run_id or datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    run = a.runs / a.slug / run_id
    settings = {"tender": str(tender), "model": a.model, "thinking": a.thinking, "mask_amounts": a.mask_amounts}
    if (run / "run.json").is_file():
        meta = load(run / "run.json")
        if meta["settings"] != settings:
            raise SystemExit(f"refused: run {run_id} was made with {meta['settings']}; pass the same flags, or "
                             "omit --run-id for a new run")
    else:
        meta = {"slug": a.slug, "run_id": run_id, "created": now(), "settings": settings, "invocations": []}
        save(run / "run.json", meta)
    if a.fresh and (run / "calls").is_dir():
        shutil.move(run / "calls", run / f"calls-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}")
    did_intake = a.fresh or not (run / "intake.json").is_file()
    data = intake(tender, run, a.mask_amounts) if did_intake else load(run / "intake.json")
    if did_intake:
        print(summary(data), flush=True)
    reader = Reader(run, data, a.model, a.thinking, a.fresh, a.runs / "spend.jsonl", a.budget_usd)

    def log_invocation(outcome):
        meta["invocations"].append({"started": datetime.fromtimestamp(t0, timezone.utc).isoformat(timespec="seconds"),
                                    "seconds": round(time.time() - t0, 1), "intake": did_intake,
                                    "requests": reader.live, "outcome": outcome})
        save(run / "run.json", meta)

    try:
        draft = read(reader)
    except Stop as e:
        log_invocation(f"stopped: {e}")
        raise SystemExit(f"stopped: {e}\nrerun with --run-id {run_id} to continue")
    lines = {f["id"]: load(run / "b" / "lines" / f"{f['id']}.json") for f in data["files"] if f["kind"] in ("pdf", "docx")}
    bundle, checked = build(draft, data, lines, a.slug, meta["created"])
    save(run / "bundle.json", bundle)
    log_invocation("done")
    calls = [load(p) for p in sorted((run / "calls").glob("*.json"))]
    report = {"slug": a.slug, "run_id": run_id, "model": a.model, "thinking": a.thinking,
              "wall_seconds": round(sum(i["seconds"] for i in meta["invocations"] if i["intake"] or i["requests"]), 1),
              "requests": len(calls), "usd": round(sum(c["usd"] for c in calls), 4),
              "tokens": {k: sum(c["usage"][k] for c in calls) for k in ("prompt", "cached", "output")}, **checked}
    save(run / "report.json", report)
    q = report["quotes"]
    print(f"done: {run}\n  this invocation: {reader.live} requests, {time.time() - t0:.0f} s"
          f"\n  run: {report['requests']} requests, {report['usd']:.2f} USD, wall {report['wall_seconds']:.0f} s; "
          f"quotes verified {q['verified']}, moved {q['moved']}, dropped {q['dropped']}; "
          f"{report['posts']} posts, {report['hours']} h", flush=True)
    return run


if __name__ == "__main__":
    main()
