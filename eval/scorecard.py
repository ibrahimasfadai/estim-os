"""One table over the latest finished run of each job in $ESTIM_DATA/eval/jobs.json. Besides what the run reports, it
measures the result against two files in $ESTIM_DATA/eval/ that only eval/ reads:

misses.json, the known misses: [{"id", "slug", "kind", "where": [{"file", "p", "q"}], ...}], each place a file of the
tender, a 1-based page and a quote from one printed line. A place is cited when a checked quote of the result covers
that line, other than the quote of an open entry (an entry of the list that no post takes and that was not set aside),
open when only the quote of an open entry covers it, and silent otherwise. A miss is cited when one of its places is,
silent when all are, and open otherwise. A miss without a place is counted apart. It also counts the misses of each
kind.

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

A post with quotes under refs builds on the tender; one without is the model's own addition, by the reading's rule.
eval/label.py asks two trials of a fresh Claude session whether the quoted text asks for each post with quotes and
writes labels/<slug>/<run id>.asked.json with the sha256 of what it sent. A post is asked when both trials say yes and
not asked when both say no.

From the check step's join in report.json it prints the entries of the list of what the tender asks, how many a post
takes, how many were set aside with a reason, how many are open, and the entries by kind; these rows are not compared
with the baseline.

A second reading of the same tender gives another result, so it also compares the newest three finished runs of each
job, fewer when fewer exist: how many printed lines the entries of all of them cite, of those the entries of any of
them cite, and their lowest and highest posts and hours. A line is a doc, a page, the line's place on the page and its
text, and a quote on a duplicate page cites the lines of its original; the quotes are found again from each run's
bundle and its own lines as for the known misses. With one run these rows say 1 run. They are not compared with the
baseline either.

--check compares the counts of each job, where higher is worse, with $ESTIM_DATA/eval/baseline.json: "quotes
dropped", "posts not asked", "known misses silent", and for a job with a key "offer rows missing" and "offer counts
off". It exits 1 when a job has no finished run, has posts with quotes or a key and no labels for them as they are now,
a count has no baseline or is above it, or the baseline holds a count that this run did not produce.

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
from pipeline.check import cited_lines, is_open, passages, quote_span, verify_refs  # noqa: E402

DATA = Path(os.environ.get("ESTIM_DATA") or "~/estim-os-data").expanduser()
EVAL = DATA / "eval"
OFFER = ("offer rows", "offer rows matched", "offer rows missing", "offer rows trials disagree", "offer counts off",
         "offer counts not comparable", "offer overhead rows left out")


def finished(runs: Path, slug: str) -> list:
    """The run folders of slug that have a report.json, oldest first."""
    return sorted(d for d in (runs / slug).glob("*") if (d / "report.json").is_file()) if (runs / slug).is_dir() else []


def page_lines(run: Path, bundle: dict) -> dict:
    """{doc id: the run's LinesFile of the doc}."""
    return {d["id"]: json.loads((run / "b" / "lines" / f"{d['id']}.json").read_text()) for d in bundle["docs"]}


def duplicates(bundle: dict) -> dict:
    """The run's duplicate pages, {(doc, page): (doc, page) of the original}."""
    return {(d["id"], n): (pg["duplicateOf"]["d"], pg["duplicateOf"]["p"])
            for d in bundle["docs"] for n, pg in enumerate(d["pages"], 1) if "duplicateOf" in pg}


def covered(lines: dict, dup: dict, value) -> dict:
    """The lines that the quotes under value cover, {(doc, page): {line index}}, with the quotes found again as the
    check step found them."""
    cited = []
    verify_refs(value, lines, {"verified": 0, "moved": 0}, [], cited, "")
    return cited_lines(lines, cited, dup)[0]


def entry_lines(run: Path) -> set:
    """(doc, page, line index, text) of each printed line that a quote of an entry of the run's list covers."""
    bundle = json.loads((run / "bundle.json").read_text())
    lines = page_lines(run, bundle)
    used = covered(lines, duplicates(bundle), bundle["krav"])
    return {(d, p, i, lines[d][p - 1][i][4]) for (d, p), u in used.items() for i in u}


def known_misses(run: Path, bundle: dict, misses: list) -> list:
    """The state of each miss on the run: cited, open, silent or no place."""
    docs = bundle["docs"]
    lines, dup = page_lines(run, bundle), duplicates(bundle)
    rest = [v for k, v in bundle.items() if k != "krav"] + [k for k in bundle["krav"] if not is_open(k)]
    used, listed = covered(lines, dup, rest), covered(lines, dup, [k for k in bundle["krav"] if is_open(k)])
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
        return "open" if not listed.get((d, p), set()).isdisjoint(span) else "silent"

    out = []
    for miss in misses:
        states = [state(miss, w) for w in miss["where"]]
        out.append("no place" if not states else "cited" if "cited" in states else
                   "silent" if set(states) == {"silent"} else "open")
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


def to_ask(run: Path, bundle: dict) -> tuple[list, str]:
    """What eval/label.py sends to ask whether the tender asks for each post, every post with quotes under refs, each
    quote with the passages of its page that its lines are in, and the sha256 of it that it keeps in the answers file.
    qtyRefs are not sent: they say where a quantity comes from, not that the work is asked for."""
    lines = page_lines(run, bundle)

    def passage(ref) -> str:
        page, span = lines[ref["d"]][ref["p"] - 1], quote_span(lines[ref["d"]], ref["p"], ref["q"]) or {}
        return " ".join(line[4] for a, b in passages(page) if not span.keys().isdisjoint(range(a, b + 1))
                        for line in page[a:b + 1])

    posts = [{"nr": p["nr"], "name": p["name"], **({"ingar": p["ingar"]} if p.get("ingar") else {}),
              "quotes": [{"q": r["q"], "passage": passage(r)} for r in p["refs"]]}
             for p in bundle["posts"] if p.get("refs")]
    return posts, hashlib.sha256(json.dumps(posts, ensure_ascii=False).encode()).hexdigest()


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
    """Print a line per failure and per count below its baseline. False when a job has no finished run, its run has no
    labels for what label.py sends now (unlabelled: {slug: [(run id, what)]}), a count has no baseline or is above it,
    or the baseline holds a count this run did not produce."""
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
        for run, what in unlabelled.get(slug, []):
            ok = False
            cmd = shlex.join([".venv/bin/python", "-I", "eval/label.py", slug, *runs])
            print(f"FAIL {slug}: run {run} has no labels for {what} as they are now. Label it, then check again: {cmd}")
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
        done = finished(a.runs, slug)
        if not done:
            put("run", j, "no finished run")
            continue
        run, compared = done[-1], done[-3:]
        r = json.loads((run / "report.json").read_text())
        bundle = json.loads((run / "bundle.json").read_text())
        q, tok = r["quotes"], r["tokens"]
        for label, value in (("run", run.name), ("wall s", f"{r['wall_seconds']:.0f}"), ("usd", f"{r['usd']:.2f}"),
                             ("requests", r["requests"]),
                             ("cached input %", f"{100 * tok['cached'] / max(1, tok['prompt']):.0f}"),
                             ("quotes verified", q["verified"] + q["moved"]), ("quotes dropped", q["dropped"]),
                             ("posts", r["posts"]), ("hours", f"{r['hours']:.0f}")):
            put(label, j, str(value))
        req = r.get("requirements")
        for label, k in (("entries", "entries"), ("entries taken", "taken"), ("entries set aside", "set_aside"),
                         ("entries open", "open")):
            put(label, j, str(req[k]) if req else "not counted")
        put("entries by kind", j, ", ".join(f"{k or '-'} {n}" for k, n in sorted(req["kinds"].items()))
            if req else "not counted")
        put("runs compared", j, str(len(compared)))
        if len(compared) == 1:
            for label in ("entry lines all runs cite, of any", "posts across runs", "hours across runs"):
                put(label, j, "1 run")
        else:
            cites = [entry_lines(x) for x in compared]
            reports = [json.loads((x / "report.json").read_text()) for x in compared]
            posts, hours = [x["posts"] for x in reports], [x["hours"] for x in reports]
            put("entry lines all runs cite, of any", j,
                f"{len(set.intersection(*cites))} of {len(set.union(*cites))}")
            put("posts across runs", j, f"{min(posts)} to {max(posts)}")
            put("hours across runs", j, f"{min(hours):.0f} to {max(hours):.0f}")
        counts[slug] = {"quotes dropped": q["dropped"]}
        sent, sha = to_ask(run, bundle)
        put("posts with sources", j, str(len(sent)))
        path = EVAL / "labels" / slug / f"{run.name}.asked.json"
        answers = json.loads(path.read_text()) if path.is_file() else {}
        if sent and answers.get("sent_sha256") != sha:
            put("posts asked", j, "not labelled")
            unlabelled.setdefault(slug, []).append((run.name, "the posts and their quotes"))
        else:
            says = [{x["nr"]: x["asked"] for x in t} for t in answers.get("trials", [])]
            votes = [[s[p["nr"]] for s in says] for p in sent]
            asked, not_asked = sum(all(v) for v in votes), sum(not any(v) for v in votes)
            put("posts asked", j, str(asked))
            put("posts not asked", j, str(not_asked))
            put("posts trials disagree", j, str(len(votes) - asked - not_asked))
            counts[slug]["posts not asked"] = not_asked
        put("posts without sources", j, str(len(bundle["posts"]) - len(sent)))
        if misses is not None:
            mine = [m for m in misses if m["slug"] == slug]
            states = known_misses(run, bundle, mine)
            put("known misses", j, str(len(states)))
            for s in ("cited", "open", "silent", "no place"):
                put(f"known misses {s}", j, str(states.count(s)))
            for kind in sorted({m["kind"] for m in misses}):
                put(f"known misses: {kind}", j, str(sum(m["kind"] == kind for m in mine)))
            counts[slug]["known misses silent"] = states.count("silent")
        if not (EVAL / "keys" / f"{slug}.json").is_file():
            continue
        key = json.loads((EVAL / "keys" / f"{slug}.json").read_text())
        sent, _, sha = to_label(key, bundle)
        path = EVAL / "labels" / slug / f"{run.name}.json"
        labels = json.loads(path.read_text()) if path.is_file() else {}
        if labels.get("sent_sha256") != sha:
            put("offer rows", j, f"{len(sent)}, not labelled")
            unlabelled.setdefault(slug, []).append((run.name, "the offer rows and posts"))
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
