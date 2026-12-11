"""One table over the latest run of each job in jobs.json. For a job with an "offer" (the firm's own offer, an answer
key), the luminaire counts per designation are compared with the offer's rows "FM L<n>... <count>", parsed from the
PDF now; nothing from it is stored. Only this script reads an answer key; the pipeline never does.

A post counts for a designation when its unit is "st", it is not outside the total, its name holds a designation base
(L1, L4, ...; L4T and L4V both count for the offer's L4T/V) anywhere, and the name says "armatur" or starts with
the designation. A post that names two designations is compared with the sum of their offer rows.

Paths in jobs.json are relative to $ESTIM_DATA (default ~/estim-os-data), and so is the default --runs.

Run: .venv/bin/python -I eval/scorecard.py [--runs DIR]
"""
import json
import os
import re
import sys
from pathlib import Path

import pypdfium2

HERE = Path(__file__).resolve().parent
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


def main():
    runs = Path(sys.argv[sys.argv.index("--runs") + 1]) if "--runs" in sys.argv else DATA / "runs"
    jobs = json.loads((HERE / "jobs.json").read_text())
    cols, rows = [], {}

    def put(label, j, value):
        rows.setdefault(label, [""] * len(jobs))[j] = value

    for j, job in enumerate(jobs):
        cols.append(job["slug"])
        run = latest(runs, job["slug"])
        if run is None:
            put("run", j, "no finished run")
            continue
        r = json.loads((run / "report.json").read_text())
        q, tok = r["quotes"], r["tokens"]
        for label, value in (("run", run.name), ("wall s", f"{r['wall_seconds']:.0f}"), ("usd", f"{r['usd']:.2f}"),
                             ("requests", r["requests"]), ("cached input %", f"{100 * tok['cached'] / max(1, tok['prompt']):.0f}"),
                             ("quotes verified", q["verified"] + q["moved"]), ("quotes dropped", q["dropped"]),
                             ("posts", r["posts"]), ("hours", f"{r['hours']:.0f}")):
            put(label, j, str(value))
        if job.get("offer"):
            key = offer_luminaires(DATA / job["offer"])
            got = bundle_luminaires(json.loads((run / "bundle.json").read_text())["posts"])
            base = lambda d: re.match(r"L\d+", d).group(0)
            exact = 0
            for d, n in key.items():
                group = next((g for g in got if base(d) in g), (base(d),))
                mine = got.get(group, 0)
                want = sum(m for e, m in key.items() if base(e) in group)   # a post naming two designations: their sum
                exact += mine == want
                where = "" if len(group) == 1 else f" for {'+'.join(group)}, offer {want:g}"
                put(f"{d} (offer {n:.0f})", j, f"{mine:g}{where}" + ("" if mine == want else f"  ({mine - want:+g})"))
            put("luminaires exact", j, f"{exact} of {len(key)}")
            put("luminaires total", j, f"{sum(got.values()):g} vs offer {sum(key.values()):g}")
    width = max(len(k) for k in rows)
    cw = [max(len(c), *(len(v[j]) for v in rows.values())) for j, c in enumerate(cols)]
    print(" " * width + "  " + "  ".join(c.ljust(w) for c, w in zip(cols, cw)))
    for label, values in rows.items():
        print(label.ljust(width) + "  " + "  ".join(v.ljust(w) for v, w in zip(values, cw)))


if __name__ == "__main__":
    main()
