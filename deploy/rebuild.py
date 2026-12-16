"""Each finished result in runs/ built again by this code from the intake and the answers its run holds, as
deploy/machine.sh and estim-rollback do each time a version starts (README, Deploy). It asks the model nothing, also
when a step's request differs from its record. A result built the same is not written. One built otherwise is put in
place a file at a time, each in one rename, bundle.json last, and each file it replaces is kept in the run's
replaced-<time>/. A result stays as it is when this code cannot build it, when it would lose a key that an estimator's
stored change points to, while a reading holds its run, and when anything else fails, a full disk or a broken file:
then each file already put in place is taken back, and the other runs go on. What it does to each run goes to stderr,
by the run's name; the last line, on stdout, is the counts alone.

Run: .venv/bin/python -I deploy/rebuild.py [--runs runs] [--state state]
"""
import argparse
import fcntl
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from api.store import Store, lost  # noqa: E402
from pipeline import Refused, data_dir  # noqa: E402
from pipeline.run import put, rebuild  # noqa: E402

# what came of a run -> its words in the line of counts, which deploy/ship.sh and deploy/rollback.sh pass on
OUTCOMES = {"rebuilt": "rebuilt", "same": "the same", "unbuilt": "cannot be built", "kept": "kept for a stored change",
            "busy": "being read", "failed": "failed"}


def counts(outcomes: list[str]) -> str:
    return ", ".join(f"{outcomes.count(k)} {words}" for k, words in OUTCOMES.items())


def finished(runs: Path) -> list[Path]:
    """Each run folder in runs/<slug>/ that has a result, bundle.json and report.json, as the API serves it."""
    return sorted(r for r in runs.glob("[!.]*/[!.]*")
                  if (r / "bundle.json").is_file() and (r / "report.json").is_file())


def one(store: Store, run: Path) -> tuple[str, str]:
    """What came of the run's result, and why. The run's lock is held throughout, as a reading holds it, so a reading
    of the run waits until it is done; the lock holds no pid, so the API cannot cancel it as a reading."""
    with (run / "lock").open("a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return "busy", "a reading holds its lock"
        try:
            new = rebuild(run)
        except (Exception, Refused) as e:
            return "unbuilt", f"{type(e).__name__}: {e}"
        changed = {path: data for path, data in new.items()
                   if not (run / path).is_file() or (run / path).read_bytes() != data}
        if not changed:
            return "same", ""
        old = (load(run / "bundle.json"), load(run / "b" / "labels.json"))
        with store.closed(run.parent.name, run.name) as state:
            if gone := lost(state, old, (json.loads(new["bundle.json"]), json.loads(new["b/labels.json"]))):
                return "kept", f"the new result lacks {', '.join(gone)}"
            kept = put(run, changed)
        return "rebuilt", ", ".join(changed) + (f"; the files it replaced are in {kept.name}" if kept.is_dir() else "")


def load(path: Path) -> dict:
    """A JSON file, or {} when there is none: a result made before the label index has none."""
    return json.loads(path.read_bytes()) if path.is_file() else {}


def main(argv=None) -> list[str]:
    data = data_dir()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", type=Path, default=data / "runs")
    ap.add_argument("--state", type=Path, default=data / "state", help="holds estim.db, the estimators' changes")
    a = ap.parse_args(argv)
    store, outcomes = Store(a.runs, a.state), []
    for run in finished(a.runs):
        try:
            outcome, why = one(store, run)
        except Exception as e:     # put took back what it had put in place, so the result is as it was
            outcome, why = "failed", f"{type(e).__name__}: {e}"
        print(f"{run.parent.name}/{run.name}: {OUTCOMES[outcome]}" + (f": {why}" if why else ""), file=sys.stderr)
        outcomes.append(outcome)
    print(counts(outcomes), flush=True)
    return outcomes


if __name__ == "__main__":
    main()
