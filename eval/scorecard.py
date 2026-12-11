"""One table over the latest run of each job in $ESTIM_DATA/eval/jobs.json. For a job with an "offer" (the firm's own
offer, an answer key), the luminaire counts per designation are compared with the offer's rows "FM L<n>... <count>",
parsed from the PDF now; nothing from it is stored. Only this script reads an answer key; the pipeline never does.

A post counts for a designation when its unit is "st", it is not outside the total, its name holds a designation base
(L1, L4, ...; L4T and L4V both count for the offer's L4T/V) anywhere, and the name says "armatur" or starts with
the designation. A post that names two designations is compared with the sum of their offer rows.

From the check step's coverage in report.json it prints the requirement passages (sentences with a requirement word,
each text once) and how many of them no checked quote touches. Those two rows are not compared with the baseline.

--check then compares the counts of each job, where higher is worse, with $ESTIM_DATA/eval/baseline.json: "quotes
dropped", and for a job with an offer "luminaires off", the sum of how far each count is from the offer. It exits 1
when a job has no finished run, its offer has no such row, a count has no baseline or is above it, or the baseline
holds a count that this run did not produce.

jobs.json is a list of {"slug", "tender", "args", optional "offer"}, with paths relative to $ESTIM_DATA (default
~/estim-os-data), and so is the default --runs. Both files name real tenders, so they stay out of git.

Run: .venv/bin/python -I eval/scorecard.py [--check] [--runs DIR] [--jobs FILE] [--baseline FILE]
"""
import argparse
import json
import os
import re
import shlex
import sys
from pathlib import Path

import pypdfium2

DATA = Path(os.environ.get("ESTIM_DATA") or "~/estim-os-data").expanduser()
DESIG = re.compile(r"\bL(\d{1,2})(?:[A-Za-z]{1,2}(?:/[A-Za-z])?)?\b")


def offer_luminaires(path: Path) -> dict:
    pdf = pypdfium2.PdfDocument(str(path))
    text = "\n".join(pdf[i].get_textpage().get_text_range() for i in range(len(pdf)))
    rows = {}
    for line in text.splitlines():
        m = re.match(r"^FM\s+(L\d{1,2}\S*)\s+(\d[\d ]*,\d\d)\s*$", line.strip())
        if m:
            rows[m.group(1)] = float(m.group(2).replace(" ", "").replace(",", "."))
    return rows


def base(d: str) -> str:
    """The designation base of an offer row: L4T/V -> L4."""
    return re.sub(r"(L\d+).*", r"\1", d)


def bundle_luminaires(posts) -> dict:
    """Counted luminaires per group of designation bases: {("L1",): 105, ("L21", "L22"): 5}."""
    got = {}
    for p in posts:
        name = p.get("name") or ""
        if p.get("outside") or p.get("unit") != "st" or not p.get("q"):
            continue
        bases = tuple(sorted({f"L{m.group(1)}" for m in DESIG.finditer(name)}, key=lambda b: int(b[1:])))
        if not bases or not (re.search("armatur", name, re.I) or re.match(r"\s*L\d", name)):
            continue
        got[bases] = got.get(bases, 0) + p["q"]
    return got


def latest(runs: Path, slug: str):
    done = sorted(d for d in (runs / slug).glob("*") if (d / "report.json").is_file()) if (runs / slug).is_dir() else []
    return done[-1] if done else None


def check(jobs: list, counts: dict, a: argparse.Namespace) -> bool:
    """Print a line per failure and per count below its baseline. False when a job has no finished run, its offer has
    no luminaire row, a count has no baseline or is above it, or the baseline holds a count this run did not produce."""
    path, ok = a.baseline, True
    baseline = json.loads(path.read_text()) if path.is_file() else {}
    for job in jobs:
        slug = job["slug"]
        if slug not in counts:
            ok = False
            runs = ["--runs", str(a.runs)] if a.runs != DATA / "runs" else []
            cmd = shlex.join([".venv/bin/python", "-I", "pipeline/run.py", str(DATA / job["tender"]), slug,
                              *job["args"], *runs])
            print(f"FAIL {slug}: no finished run in {a.runs / slug}. Run the tender, then check again: {cmd}")
            continue
        if job.get("offer") and "luminaires off" not in counts[slug]:
            ok = False
            print(f'FAIL {slug}: no row "FM L<n> ... <count>" in the offer {job["offer"]}. Remove "offer" from the '
                  f"job in {a.jobs}, or the offer's layout is not understood: teach offer_luminaires to read it.")
        for name in baseline.get(slug, {}):
            if name not in counts[slug]:
                ok = False
                print(f'FAIL {slug}: {name} is in the baseline but this run did not produce it. Find out why, or '
                      f'remove "{name}" under "{slug}" in {path}.')
        for name, n in counts[slug].items():
            was = baseline.get(slug, {}).get(name)
            if was is None:
                ok = False
                print(f'FAIL {slug}: {name} {n:g} has no baseline. Add "{name}": {n:g} under "{slug}" in {path}.')
            elif n > was:
                ok = False
                print(f"FAIL {slug}: {name} {n:g}, baseline {was}. Fix the change that made it worse, or ask the owner "
                      "before raising the baseline.")
            elif n < was:
                print(f"{slug}: {name} {n:g}, baseline {was}. Better than the baseline: lower it to {n:g} in {path}.")
    return ok


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="compare with the baseline and exit 1 when a count is worse")
    ap.add_argument("--runs", type=Path, default=DATA / "runs")
    ap.add_argument("--jobs", type=Path, default=DATA / "eval" / "jobs.json")
    ap.add_argument("--baseline", type=Path, default=DATA / "eval" / "baseline.json")
    a = ap.parse_args(argv)
    if not a.jobs.is_file():
        sys.exit(f'No jobs file at {a.jobs}. It lists the test tenders: a JSON list of {{"slug", "tender", "args", '
                 f'optional "offer"}}, with paths relative to {DATA}.')
    jobs = json.loads(a.jobs.read_text())
    cols, rows, counts = [], {}, {}

    def put(label, j, value):
        rows.setdefault(label, [""] * len(jobs))[j] = value

    for j, job in enumerate(jobs):
        cols.append(job["slug"])
        run = latest(a.runs, job["slug"])
        if run is None:
            put("run", j, "no finished run")
            continue
        r = json.loads((run / "report.json").read_text())
        q, tok = r["quotes"], r["tokens"]
        for label, value in (("run", run.name), ("wall s", f"{r['wall_seconds']:.0f}"), ("usd", f"{r['usd']:.2f}"),
                             ("requests", r["requests"]),
                             ("cached input %", f"{100 * tok['cached'] / max(1, tok['prompt']):.0f}"),
                             ("quotes verified", q["verified"] + q["moved"]), ("quotes dropped", q["dropped"]),
                             ("posts", r["posts"]), ("hours", f"{r['hours']:.0f}")):
            put(label, j, str(value))
        cov = r.get("coverage") or {}
        put("requirement passages", j, str(cov.get("passages", "not counted")))
        put("passages nothing cites", j, str(cov.get("passages_open", "not counted")))
        counts[job["slug"]] = {"quotes dropped": q["dropped"]}
        key = offer_luminaires(DATA / job["offer"]) if job.get("offer") else {}
        if job.get("offer") and not key:
            put("luminaires exact", j, "no FM L<n> row in the offer")
        if key:
            got = bundle_luminaires(json.loads((run / "bundle.json").read_text())["posts"])
            exact, off = 0, {}
            for d, n in key.items():
                group = next((g for g in got if base(d) in g), (base(d),))
                mine = got.get(group, 0)
                want = sum(m for e, m in key.items() if base(e) in group)   # a post naming two designations: their sum
                exact += mine == want
                off[group] = abs(mine - want)
                where = "" if len(group) == 1 else f" for {'+'.join(group)}, offer {want:g}"
                put(f"{d} (offer {n:.0f})", j, f"{mine:g}{where}" + ("" if mine == want else f"  ({mine - want:+g})"))
            put("luminaires exact", j, f"{exact} of {len(key)}")
            put("luminaires total", j, f"{sum(got.values()):g} vs offer {sum(key.values()):g}")
            counts[job["slug"]]["luminaires off"] = sum(off.values())
    width = max(len(k) for k in rows)
    cw = [max(len(c), *(len(v[j]) for v in rows.values())) for j, c in enumerate(cols)]
    print(" " * width + "  " + "  ".join(c.ljust(w) for c, w in zip(cols, cw, strict=True)))
    for label, values in rows.items():
        print(label.ljust(width) + "  " + "  ".join(v.ljust(w) for v, w in zip(values, cw, strict=True)))
    if a.check and not check(jobs, counts, a):
        sys.exit(1)


if __name__ == "__main__":
    main()
