"""Old against new for one step of a run: the answer its record held before pipeline/run.py --only asked the step
again, and the new answer. For each known miss of the run's tender in $ESTIM_DATA/eval/misses.json it says whether
each answer has a quote that covers one of the miss's lines, and for each answer how many of its quotes fail the quote
check of pipeline/check.py. The old answer is the step's record moved aside last, to calls-<time>/; the new one is its
record in calls/.

Run: .venv/bin/python -I eval/compare.py <run folder> <step>
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from eval.scorecard import EVAL, duplicates, fast_generation, page_lines, places, quality_reading  # noqa: E402
from pipeline.check import cited_lines, verify_refs  # noqa: E402
from pipeline.read import records, step_of  # noqa: E402


def quotes(record: Path, lines: dict, dup: dict, intake=None) -> tuple[dict, int]:
    """The lines the checked quotes of the record's answer cover, {(doc, page): {line index}}, and how many of its
    quotes fail the check."""
    cited, dropped = [], []
    call = json.loads(record.read_text())
    step = call.get("step", "")
    schema = call.get("request", {}).get("generationConfig", {}).get("responseSchema", {})
    if step == "frame" and (intake is not None or "tallyPlan" in schema.get("properties", {})):
        _, answer = fast_generation(call, {}, quality=True)
    elif intake is not None and step.startswith("list-"):
        from eval.sources import page_breaks
        from pipeline import evidence, operations
        _, answer = fast_generation(call, intake, quality=True)
        edge = page_breaks({step: call}, {step: answer}, intake, lines)
        allowed = frozenset((p["d"], p["p"]) for p in answer["sidor"])
        books = frozenset(f["id"] for f in intake["files"] if f["kind"] == "xlsx")
        answer, rejected = evidence.resolve(answer, lines, allowed, step, redacted=books, quality=True,
                                            reused=operations.citations({"refs": list(edge.values())}))
        dropped.extend(d for d in rejected if d["ref"] is not None)
    else:
        answer = json.loads(call["answer"])
    verify_refs(answer, lines, {"verified": 0, "moved": 0}, dropped, cited, "")
    return cited_lines(lines, cited, dup)[0], len(dropped)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run", type=Path, help="the run folder")
    ap.add_argument("step", help="the step, as its record's file name gives it: list-1, frame, posts-1 ...")
    a = ap.parse_args(argv)
    run = a.run.expanduser().resolve()
    new = next((run / "calls" / name for name in records(run) if step_of(name) == a.step), None)
    old = sorted((p for p in run.glob("calls-*/*.json") if step_of(p.name) == a.step), key=lambda p: p.parent.name)
    if new is None or not old:
        sys.exit(f"Nothing to compare: {run} has no record of {a.step} in calls/" if new is None else
                 f"Nothing to compare: no record of {a.step} was moved aside in {run}. Ask it again first: "
                 f"pipeline/run.py <tender> <slug> --run-id {run.name} --only {a.step}")
    meta = json.loads((run / "run.json").read_text())
    slug, intake = meta["slug"], None
    if quality_reading(meta.get("settings", {})):
        from eval.sources import line_boxes
        # Replacing one integrated answer withdraws the stale bundle. Intake still identifies every original.
        intake = json.loads((run / "intake.json").read_text())
        docs = [dict(f, file=Path(f["name"]).name) for f in intake["files"] if f.get("id") and f.get("pages")]
        bundle = {"docs": docs}
        lines = line_boxes(run, bundle)
        dup = {(d["id"], pg["p"]): (key, int(p)) for d in docs for pg in d["pages"] if pg.get("duplicate_of")
               for key, _, p in [pg["duplicate_of"].rpartition(" p")]}
    else:
        bundle = json.loads((run / "bundle.json").read_text())
        lines, dup = page_lines(run, bundle), duplicates(bundle)
    every = json.loads((EVAL / "misses.json").read_text()) if (EVAL / "misses.json").is_file() else []
    misses = [m for m in every if m["slug"] == slug]
    got = {"old": quotes(old[-1], lines, dup, intake), "new": quotes(new, lines, dup, intake)}
    print(f"{a.step} of {run}\n  old: {old[-1].relative_to(run)}\n  new: {new.relative_to(run)}")
    quoted = []
    for miss, where in zip(misses, places(run, bundle, lines, dup, misses), strict=True):
        says = {k: any(not used.get((d, p), set()).isdisjoint(span) for d, p, span in where)
                for k, (used, _) in got.items()}
        quoted.append(says)
        print(f"  {miss['id']} ({miss['kind']}): " + ("no place" if not where else ", ".join(
            f"{k} {'quotes' if v else 'does not quote'} its line" for k, v in says.items())))
    print(f"  quotes that fail the check: old {got['old'][1]}, new {got['new'][1]}")
    lost, gained = sum(q["old"] and not q["new"] for q in quoted), sum(q["new"] and not q["old"] for q in quoted)
    print(f"  of {len(misses)} known misses of {slug} the new answer loses {lost} and gains {gained}")


if __name__ == "__main__":
    main()
