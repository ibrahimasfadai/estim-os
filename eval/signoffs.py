"""The estimator's sign-offs on the requirement list, counted by the kind of row, for every run that has one.

It folds the change log that api/serve.py writes ($ESTIM_DATA/state/estim.db) the way the API does, takes each row's
kind from the run's bundle.json, and prints counts only, never tender text: per kind the rows on the list, the rows
signed, and of those the rows marked wrong ("Stämmer inte").

Run: .venv/bin/python -I eval/signoffs.py [slug [run_id]] [--runs DIR] [--state DIR]
"""
import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from api.store import Store, fold, load  # noqa: E402

DATA = Path(os.environ.get("ESTIM_DATA") or "~/estim-os-data").expanduser()


def counts(krav: list[dict], signoff: dict) -> list[tuple[str, int, int, int]]:
    """(kind, rows, signed, wrong) for each kind in the order it first appears on the list, then "all"."""
    def row(kind: str, ks: list[dict]) -> tuple[str, int, int, int]:
        s = [signoff[k["id"]] for k in ks if k["id"] in signoff]
        return kind, len(ks), len(s), sum(not v["ok"] for v in s)
    kinds = dict.fromkeys(str(k.get("cat") or "") for k in krav)
    return [row(c, [k for k in krav if str(k.get("cat") or "") == c]) for c in kinds] + [row("all", krav)]


def report(runs: Path, state: Path, slug: str | None = None, run_id: str | None = None) -> str:
    if not (state / "estim.db").is_file():
        return f"no change log in {state}"
    store = Store(runs, state)
    signed = dict.fromkeys((c["slug"], c["run_id"]) for c in store.changes(slug, run_id) if c["kind"] == "signoff")
    out = []
    for s, r in signed:
        krav = load(runs / s / r / "bundle.json").get("krav") or []
        rows = counts(krav, fold(store.changes(s, r))["signoff"])
        out += [f"{s} {r}", f"{'kind':<14}{'rows':>6}{'signed':>8}{'wrong':>7}"]
        out += [f"{kind:<14}{n:>6}{ok:>8}{bad:>7}" for kind, n, ok, bad in rows]
        out.append("")
    return "\n".join(out).rstrip() or "no sign-offs"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("slug", nargs="?")
    ap.add_argument("run_id", nargs="?")
    ap.add_argument("--runs", type=Path, default=DATA / "runs")
    ap.add_argument("--state", type=Path, default=DATA / "state")
    a = ap.parse_args(argv)
    print(report(a.runs, a.state, a.slug, a.run_id))


if __name__ == "__main__":
    main()
