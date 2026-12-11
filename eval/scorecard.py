"""One table over the latest finished run of each job in $ESTIM_DATA/eval/jobs.json. Besides what the run reports, it
measures the result against two files in $ESTIM_DATA/eval/ that only eval/ reads:

misses.json, the known misses: [{"id", "slug", "where": [{"file", "p", "q"}], ...}], each place a file of the tender,
a 1-based page and a quote from one printed line. A place is cited when a checked quote of the result covers that
line, listed when the line is in a requirement passage that the receipt lists as cited nowhere (passages compared by
their text, as the check step compares them), and silent otherwise. A miss is cited when one of its places is, silent
when all are, and listed otherwise. A miss without a place is counted apart.

keys/<slug>.json, the answer key made from the firm's offer: {"rows": [{"id", "what", "count"?, "unit"?, "group"?,
"overhead"?, ...}]}. A row with "overhead": true is the firm's general cost, such as its total labour, travel or fixing
material, which a result has no post for: it is counted apart and left out of every other count. eval/label.py asks two
trials of a fresh Claude session which posts cover each other row and writes labels/<slug>/<run id>.json with the
sha256 of the rows and posts it sent; labels whose sha256 differs from what it would send now are stale. A row is
matched when both trials name a post and missing when both name none. A matched row is compared by count when its own
unit is st, both trials give it the same posts, and each is a post in st with a quantity. Every other matched row is
counted as not comparable, so a length is never compared: an estimator's cable length is an estimate. Rows compared
with the same posts all agree when their sum equals the sum of the posts; otherwise each agrees alone when its count
equals the sum of the posts or the quantity of every one of them. A row that does not agree counts in "offer counts
off". Rows of different groups (alternatives the offer prices) are never added together, and the group with the fewest
missing rows is the one scored.

From the check step's coverage in report.json it prints the requirement passages and how many no checked quote
touches; those two rows are not compared with the baseline.

--check compares the counts of each job, where higher is worse, with $ESTIM_DATA/eval/baseline.json: "quotes
dropped", "known misses silent", and for a job with a key "offer rows missing" and "offer counts off". It exits 1 when
a job has no finished run, has a key and an unlabelled or stale run, a count has no baseline or is above it, or the
baseline holds a count that this run did not produce.

jobs.json is a list of {"slug", "tender", "args"}, with paths relative to $ESTIM_DATA (default ~/estim-os-data), and
so is the default --runs. These files name real tenders, so they stay out of git.

Run: .venv/bin/python -I eval/scorecard.py [--check] [--runs DIR] [--jobs FILE] [--baseline FILE]
"""
import argparse
import hashlib
import json
import os
import shlex
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline.check import cited_lines, quote_span, requirement_passages, same_text, verify_refs  # noqa: E402

DATA = Path(os.environ.get("ESTIM_DATA") or "~/estim-os-data").expanduser()
EVAL = DATA / "eval"
OFFER = ("offer rows", "offer rows matched", "offer rows missing", "offer rows trials disagree", "offer counts off",
         "offer counts not comparable", "offer overhead rows left out")


def latest(runs: Path, slug: str):
    done = sorted(d for d in (runs / slug).glob("*") if (d / "report.json").is_file()) if (runs / slug).is_dir() else []
    return done[-1] if done else None


def known_misses(run: Path, bundle: dict, misses: list) -> list:
    """The state of each miss on the run: cited, listed, silent or no place."""
    docs = bundle["docs"]
    lines = {d["id"]: json.loads((run / "b" / "lines" / f"{d['id']}.json").read_text()) for d in docs}
    cited = []   # the result's quotes, found again as the check step found them
    for kind, value in bundle.items():
        verify_refs(value, lines, {"verified": 0, "moved": 0}, [], cited, kind)
    dup = {(d["id"], n): (pg["duplicateOf"]["d"], pg["duplicateOf"]["p"])
           for d in docs for n, pg in enumerate(d["pages"], 1) if "duplicateOf" in pg}
    used, _ = cited_lines(lines, cited, dup)
    listed = {same_text(x["text"]) for d in docs for pg in d["pages"] for x in pg.get("open", [])}
    by_file = {}
    for d in docs:
        by_file.setdefault(unicodedata.normalize("NFC", d["file"]), []).append(d["id"])

    def state(miss, w) -> str:
        found = by_file.get(unicodedata.normalize("NFC", w["file"]), [])
        d, p = dup.get((found[0], w["p"]), (found[0], w["p"])) if len(found) == 1 else (None, 0)
        span = quote_span(lines[d], p, w["q"]) if d else None
        if span is None:
            sys.exit(f'{miss["id"]} in {EVAL / "misses.json"}: run {run} has no one file "{w["file"]}" whose page '
                     f'{w["p"]} prints its quote. Correct the place.')
        if not used.get((d, p), set()).isdisjoint(span):
            return "cited"
        passages = requirement_passages(lines[d][p - 1])
        if any(same_text(x["text"]) in listed for x in passages if any(x["l"][0] <= i <= x["l"][1] for i in span)):
            return "listed"
        return "silent"

    out = []
    for miss in misses:
        states = [state(miss, w) for w in miss["where"]]
        out.append("no place" if not states else "cited" if "cited" in states else
                   "silent" if set(states) == {"silent"} else "listed")
    return out


def to_label(key: dict, bundle: dict) -> tuple[list, list, str]:
    """What eval/label.py sends the labelling session, the key's rows that are not overhead and the run's posts, and the
    sha256 of both that it keeps in the labels file."""
    sections = {s["k"]: s["name"] for s in bundle["sections"]}
    rows = [{k: r[k] for k in ("id", "what", "count", "unit", "code", "group") if k in r}
            for r in key["rows"] if not r.get("overhead")]
    posts = [{"nr": p["nr"], "name": p["name"], "q": p["q"], "unit": p["unit"], "section": sections.get(p["sec"], ""),
              "outside": bool(p.get("outside"))} for p in bundle["posts"]]
    return rows, posts, hashlib.sha256(json.dumps([rows, posts], ensure_ascii=False).encode()).hexdigest()


def offer_rows(key: dict, trials: list, posts: list) -> dict:
    """Per group of the key's rows (None when it has none), in key order: the counts named in OFFER."""
    named = [{r["id"]: sorted(r["posts"]) for r in t} for t in trials]
    by_nr = {p["nr"]: p for p in posts}
    groups, same = {}, {}
    for row in key["rows"]:
        g = groups.setdefault(row.get("group"), dict.fromkeys(OFFER, 0))
        if row.get("overhead"):
            g["offer overhead rows left out"] += 1
            continue
        found = [t[row["id"]] for t in named]
        g["offer rows"] += 1
        g["offer rows matched" if all(found) else "offer rows trials disagree" if any(found) else
          "offer rows missing"] += 1
        if not all(found):
            continue
        if ("count" in row and row.get("unit") == "st" and all(f == found[0] for f in found)
                and all(by_nr[nr]["unit"] == "st" and by_nr[nr]["q"] is not None for nr in found[0])):
            same.setdefault((row.get("group"), tuple(found[0])), []).append(row["count"])
        else:
            g["offer counts not comparable"] += 1
    for (g, nrs), counts in same.items():
        qs = [by_nr[nr]["q"] for nr in nrs]
        if sum(counts) != sum(qs):
            groups[g]["offer counts off"] += sum(c != sum(qs) and any(q != c for q in qs) for c in counts)
    return groups


def check(jobs: list, counts: dict, unlabelled: dict, a: argparse.Namespace) -> bool:
    """Print a line per failure and per count below its baseline. False when a job has no finished run, has a key and
    an unlabelled or stale run, a count has no baseline or is above it, or the baseline holds a count this run did not
    produce."""
    path, ok = a.baseline, True
    baseline = json.loads(path.read_text()) if path.is_file() else {}
    runs = ["--runs", str(a.runs)] if a.runs != DATA / "runs" else []
    for job in jobs:
        slug = job["slug"]
        if slug not in counts:
            ok = False
            cmd = shlex.join([".venv/bin/python", "-I", "pipeline/run.py", str(DATA / job["tender"]), slug,
                              *job["args"], *runs])
            print(f"FAIL {slug}: no finished run in {a.runs / slug}. Run the tender, then check again: {cmd}")
            continue
        if slug in unlabelled:
            ok = False
            cmd = shlex.join([".venv/bin/python", "-I", "eval/label.py", slug, *runs])
            print(f"FAIL {slug}: run {unlabelled[slug]} has no labels for the offer rows and posts as they are now. "
                  f"Label it, then check again: {cmd}")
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
    ap.add_argument("--jobs", type=Path, default=EVAL / "jobs.json")
    ap.add_argument("--baseline", type=Path, default=EVAL / "baseline.json")
    a = ap.parse_args(argv)
    if not a.jobs.is_file():
        sys.exit(f'No jobs file at {a.jobs}. It lists the test tenders: a JSON list of {{"slug", "tender", "args"}}, '
                 f"with paths relative to {DATA}.")
    jobs = json.loads(a.jobs.read_text())
    misses = json.loads((EVAL / "misses.json").read_text()) if (EVAL / "misses.json").is_file() else None
    cols, rows, counts, unlabelled = [], {}, {}, {}

    def put(label, j, value):
        rows.setdefault(label, [""] * len(jobs))[j] = value

    for j, job in enumerate(jobs):
        slug = job["slug"]
        cols.append(slug)
        run = latest(a.runs, slug)
        if run is None:
            put("run", j, "no finished run")
            continue
        r = json.loads((run / "report.json").read_text())
        bundle = json.loads((run / "bundle.json").read_text())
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
        counts[slug] = {"quotes dropped": q["dropped"]}
        if misses is not None and cov:
            states = known_misses(run, bundle, [m for m in misses if m["slug"] == slug])
            put("known misses", j, str(len(states)))
            for s in ("cited", "listed", "silent", "no place"):
                put(f"known misses {s}", j, str(states.count(s)))
            counts[slug]["known misses silent"] = states.count("silent")
        if not (EVAL / "keys" / f"{slug}.json").is_file():
            continue
        key = json.loads((EVAL / "keys" / f"{slug}.json").read_text())
        sent, _, sha = to_label(key, bundle)
        path = EVAL / "labels" / slug / f"{run.name}.json"
        labels = json.loads(path.read_text()) if path.is_file() else {}
        if labels.get("sent_sha256") != sha:
            put("offer rows", j, f"{len(sent)}, not labelled")
            unlabelled[slug] = run.name
            continue
        groups = offer_rows(key, labels["trials"], bundle["posts"])
        group, best = min(groups.items(), key=lambda g: g[1]["offer rows missing"])
        for name, n in best.items():
            put(name, j, str(n) if group is None else f"{n} ({group})")
        if group is not None:
            for g, c in groups.items():
                put(f"offer: {g}", j, f"{c['offer rows']} rows, {c['offer rows matched']} matched, "
                                      f"{c['offer rows missing']} missing, {c['offer rows trials disagree']} disagree, "
                                      f"{c['offer counts off']} counts off, {c['offer counts not comparable']} not "
                                      f"comparable, {c['offer overhead rows left out']} overhead left out")
        counts[slug]["offer rows missing"] = best["offer rows missing"]
        counts[slug]["offer counts off"] = best["offer counts off"]
    width = max(len(k) for k in rows)
    cw = [max(len(c), *(len(v[j]) for v in rows.values())) for j, c in enumerate(cols)]
    print(" " * width + "  " + "  ".join(c.ljust(w) for c, w in zip(cols, cw, strict=True)))
    for label, values in rows.items():
        print(label.ljust(width) + "  " + "  ".join(v.ljust(w) for v, w in zip(values, cw, strict=True)))
    if a.check and not check(jobs, counts, unlabelled, a):
        sys.exit(1)


if __name__ == "__main__":
    main()
