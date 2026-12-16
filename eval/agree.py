"""How two readings of the same tender differ on the list of what the tender asks. For each job in
$ESTIM_DATA/eval/jobs.json it takes the stored answers of the krav step under runs/ and slices/ to one request, byte for
byte, each distinct answer once: the request of the newest record under runs/<slug>/ among those with two or more
distinct answers. With --runs DIR it takes the answers under DIR alone, to the request of the newest of them by the
time each was asked, as a trial keeps its answers outside runs/. Every two of them are a pair.

A fresh Claude session sees both lists of a pair and names, for every row, each row of the other reading that asks
any of what it asks, copies their texts, and says whether together they ask all of it; a copy that is not the named
row's text is no answer, and the row counts as not judged. Each row gets the first kind that fits: in one reading only
when it names none; a part in one reading only when the rows it names do not ask all of it; another party in one, or
priced in one and info in the other, when no row it names has its status (pipeline/check.py PRICED: priced, another
party's, or info); the same row when it and the one row it names name only each other and each ask all of the other,
quoted alike when the checked quotes of both cover a common printed line, found again as the check step finds them, a
duplicate page counting as its original, and with other quotes otherwise; split or joined differently otherwise.

The answers are kept in $ESTIM_DATA/eval/agree/<slug>/<answer>-<answer>.json with the sha256 of what was sent and the
model; a pair whose file holds the model's answer to what would be sent now, judging every row, is not asked again, so
a second run counts the same. A pair whose answer leaves a row not judged is asked again, up to twice a run.

It prints per job and in all the rows of each kind and their share of all rows of the pairs, for a part or a row in
one reading only also those of work or material, the rows that change what an estimator prices (another party in one,
priced in one and info in the other, and work or material with a part or the whole in one reading only), and the
printed lines that the rows of both answers cite, of those either cites. With --out it writes one file per job with
the rows of every pair side by side and their quotes.

Run: .venv/bin/python -I eval/agree.py [--runs DIR] [--out DIR] [--model MODEL] [--answers FILE]
"""
import argparse
import hashlib
import itertools
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "eval"))
from label import ask_claude  # noqa: E402
from scorecard import DATA, EVAL, duplicates  # noqa: E402

from pipeline.check import PRICED, cited_lines, verify_refs  # noqa: E402

KINDS = {"same": "same row, quoted alike", "quotes": "same row, other quotes",
         "split": "split or joined differently", "party": "another party in one",
         "priced": "priced in one, info in the other", "part": "a part in one reading only",
         "only": "in one reading only", "unjudged": "not judged"}
PRICED_TOO = ("part", "only")    # the kinds whose rows of work or material are also counted alone
SCHEMA = {"type": "object", "required": ["rows"], "additionalProperties": False,
          "properties": {"rows": {"type": "array", "items": {
              "type": "object", "required": ["id", "match", "text", "whole", "reason"], "additionalProperties": False,
              "properties": {"id": {"type": "string"}, "match": {"type": "array", "items": {"type": "string"}},
                             "text": {"type": "array", "items": {"type": "string"}}, "whole": {"type": "boolean"},
                             "reason": {"type": "string"}}}}}}


def status(cat) -> str:
    """Priced, another party's than the electrician's (annans or the main contractor's), or info."""
    return "priced" if cat in PRICED else "party" if cat in ("annans", "huvudentreprenör") else "info"


def readings(slug: str, root: Path | None = None) -> list[dict]:
    """The distinct answers to the request of slug's newest record under runs/ among requests with two or more
    distinct answers, oldest first, each {sha, path, started, krav, run}. With root, of the answers under root alone,
    the newest by the time it was asked."""
    answers: dict[str, dict[str, dict]] = {}
    newest: dict[str, str] = {}
    paths = root.glob(f"**/{slug}/*/calls*/*-krav.json") if root else [
        *DATA.glob(f"runs/{slug}/*/calls*/*-krav.json"), *DATA.glob(f"slices/**/{slug}/*/calls*/*-krav.json")]
    for path in sorted(paths):
        run = path.parent.parent
        if not (run / "b" / "lines").is_dir():
            continue
        record = json.loads(path.read_text())
        request = hashlib.sha256(json.dumps([record.get("model"), record["request"]], sort_keys=True).encode())
        request = request.hexdigest()
        if root or path.is_relative_to(DATA / "runs"):
            newest[request] = max(newest.get(request, ""), record.get("started", "") if root else run.name)
        sha = hashlib.sha256(record["answer"].encode()).hexdigest()[:12]
        answers.setdefault(request, {}).setdefault(sha, {
            "sha": sha, "path": path, "started": record.get("started", ""), "run": run,
            "krav": [k for k in json.loads(record["answer"]).get("krav") or [] if isinstance(k, dict)]})
    kept = sorted((newest[r], r) for r in newest if len(answers[r]) > 1)
    return sorted(answers[kept[-1][1]].values(), key=lambda x: (x["started"], x["sha"])) if kept else []


def place(krav: list[dict], run: Path) -> list[set]:
    """The printed lines each row's checked quotes cover, as (doc, page, line index)."""
    lines = {p.stem: json.loads(p.read_text()) for p in (run / "b" / "lines").glob("*.json")}
    dup = duplicates(json.loads((run / "bundle.json").read_text())) if (run / "bundle.json").is_file() else {}
    out = []
    for k in krav:
        cited = []
        verify_refs(json.loads(json.dumps(k)), lines, {"verified": 0, "moved": 0}, [], cited, "krav")
        out.append({(d, p, i) for (d, p), ix in cited_lines(lines, cited, dup)[0].items() for i in ix})
    return out


def rows_of(krav: list[dict], side: str) -> list[dict]:
    return [{"id": f"{side}{n}", "cat": k.get("cat"), "text": k.get("text"),
             "q": [f'{r.get("d")} s{r.get("p")}: {r.get("q")}' for r in k.get("refs") or [] if isinstance(r, dict)]}
            for n, k in enumerate(krav, 1)]


def prompt(a: list[dict], b: list[dict]) -> str:
    def jsonl(xs):
        return "\n".join(json.dumps(x, ensure_ascii=False) for x in xs)

    return f"""Two readings of the same Swedish electrical tender each wrote a list of what the tender asks: one row per
obligation, with its kind (cat) and verbatim quotes (q) from the tender. Reading A's rows have ids A1, A2 ..., reading
B's B1, B2 ....

For every row of both readings, list in match the id of each row of the other reading that asks any of what this row
asks, even if it words it differently, asks more besides, or quotes another place, the best fit first, and copy the
text of each of them exactly into text, in the same order. Set whole to true when those rows together ask all of what
this row asks, and false when some of it is in none of them. When the other reading asks none of it, or you are not
sure, give match [], text [] and whole false. Judge what is asked, not the kind. Give a reason of a few words per row.

Answer with JSON only: {{"rows": [{{"id": "<row id>", "match": ["<id of a row of the other reading>", ...], "text":
["<that row's text>", ...], "whole": true or false, "reason": "..."}}]}}, one entry per row of A and of B.

Reading A:
{jsonl(a)}

Reading B:
{jsonl(b)}
"""


def answered(printed: str, ids: list[str]) -> list[dict] | None:
    """The entries from what `claude -p --output-format json` printed, or None unless it is one entry per id."""
    try:
        out = json.loads(printed)
        got = (out.get("structured_output") or json.loads(out["result"]))["rows"]
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    if out.get("is_error") or not isinstance(got, list) or not all(isinstance(x, dict) for x in got):
        return None
    return got if sorted(str(x.get("id")) for x in got) == sorted(ids) else None


def matches(entries: list[dict], a: list[dict], b: list[dict]) -> dict[str, list | None]:
    """{row id: the ids it names, or None when its entry is no answer}: a reason, whole true or false, and as match the
    rows of the other reading, each once, whose texts text copies in the same order."""
    text = {r["id"]: " ".join(str(r["text"]).split()) for r in a + b}
    out: dict[str, list | None] = {}
    for x in entries:
        own, named, copied = str(x["id"]), x.get("match"), x.get("text")
        good = isinstance(x.get("reason"), str) and x["reason"].strip() and isinstance(x.get("whole"), bool) and \
            isinstance(named, list) and isinstance(copied, list) and len(named) == len(set(named)) == len(copied) and \
            all(isinstance(n, str) and n[:1] == ("B" if own[:1] == "A" else "A") and n in text and
                " ".join(str(c).split()) == text[n] for n, c in zip(named, copied, strict=True))
        out[own] = named if good else None
    return out


def pair(slug: str, one: dict, two: dict, ask, model: str) -> dict:
    """The kind of every row of the pair, keyed by row id, the row each names, and the line counts. A stored answer of
    model to what is sent now is used when it judges every row; otherwise the pair is asked again, up to twice, and
    each answer with an entry per row is stored."""
    la, lb = place(one["krav"], one["run"]), place(two["krav"], one["run"])
    a, b = rows_of(one["krav"], "A"), rows_of(two["krav"], "B")
    ids = [r["id"] for r in a + b]
    text = prompt(a, b)
    sha = hashlib.sha256(text.encode()).hexdigest()
    path = EVAL / "agree" / slug / f'{one["sha"]}-{two["sha"]}.json'
    kept = json.loads(path.read_text()) if path.is_file() else {}
    entries = kept.get("rows") if (kept.get("sent_sha256"), kept.get("model")) == (sha, model) else None
    for _ in range(0 if entries and None not in matches(entries, a, b).values() else 2):
        got = answered(ask(text), ids)
        if got:
            entries = got
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"sent_sha256": sha, "model": model, "rows": got}, ensure_ascii=False,
                                       indent=1))
            if None not in matches(got, a, b).values():
                break
    named = matches(entries or [], a, b)
    whole = {str(x["id"]): x.get("whole") is True for x in entries or []}
    cats = {r["id"]: r["cat"] for r in a + b}
    lines = dict(zip(ids, la + lb, strict=True))
    kind = {}
    for i in ids:
        ms, mine = named.get(i), status(cats[i])
        theirs = {status(cats[m]) for m in ms or []}
        if ms is None:
            kind[i] = "unjudged"
        elif not ms:
            kind[i] = "only"
        elif not whole[i]:
            kind[i] = "part"
        elif mine not in theirs:
            kind[i] = "party" if "party" in theirs | {mine} else "priced"
        elif len(ms) == 1 and named.get(ms[0]) == [i] and whole[ms[0]]:
            kind[i] = "same" if lines[i] & lines[ms[0]] else "quotes"
        else:
            kind[i] = "split"
    both, either = set().union(*la) & set().union(*lb), set().union(*la) | set().union(*lb)
    return {"one": one, "two": two, "a": a, "b": b, "kind": kind, "named": named, "lines": (len(both), len(either)),
            "priced": {i for i in ids if status(cats[i]) == "priced"}}


def sheet(slug: str, done: list[dict]) -> str:
    """The rows of every pair of slug side by side, with their quotes: each row that is not the same row with the row
    it names, then the same rows."""
    out = [f"# {slug}: the list of what the tender asks, two readings of one request side by side\n"]

    def show(r, lead="- "):
        return [f'{lead}**{r["id"]}** [{r["cat"]}] {r["text"]}', *(f"    - {q}" for q in r["q"])]

    for n, p in enumerate(done, 1):
        rows = {r["id"]: r for r in p["a"] + p["b"]}
        out.append(f'## Pair {n}: A = {p["one"]["path"].relative_to(DATA)}, B = {p["two"]["path"].relative_to(DATA)}\n')
        out.append(f'{len(p["a"])} and {len(p["b"])} rows; lines both cite {p["lines"][0]} of {p["lines"][1]}.\n')
        for k in KINDS:
            ids = [i for i in rows if p["kind"][i] == k]
            if k == "same" or not ids:
                continue
            out.append(f"### {KINDS[k]} ({len(ids)} rows)\n")
            for i in ids:
                out += show(rows[i])
                for m in p["named"].get(i) or []:
                    out += show(rows[m], "  - names ")
            out.append("")
        same = [i for i in rows if p["kind"][i] == "same" and i.startswith("A")]
        out.append(f"### {KINDS['same']} ({len(same)} pairs of rows)\n")
        for i in same:
            o = rows[p["named"][i][0]]
            out.append(f'- {i} [{rows[i]["cat"]}] {rows[i]["text"]}  \n  {o["id"]} [{o["cat"]}] {o["text"]}')
        out.append("")
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", type=Path, help="count the answers under this folder alone, as a trial keeps them")
    ap.add_argument("--out", type=Path, help="the folder for one file per job with the rows side by side")
    ap.add_argument("--model", default="opus", help="the model the session runs on (default: opus)")
    ap.add_argument("--answers", type=Path, help="for the tests: a JSON list of what `claude -p` printed, used in "
                                                 "order instead of asking")
    a = ap.parse_args(argv)
    canned = iter(json.loads(a.answers.read_text())) if a.answers else None

    def ask(text: str) -> str:
        return next(canned) if canned else ask_claude(text, SCHEMA, a.model)

    table, lines, priced = {}, {}, {}
    for job in json.loads((EVAL / "jobs.json").read_text()):
        slug = job["slug"]
        with ThreadPoolExecutor(1 if canned else 4) as pool:
            done = list(pool.map(lambda p, s=slug: pair(s, p[0], p[1], ask, a.model),
                                 itertools.combinations(readings(slug, a.runs), 2)))
        table[slug] = {k: sum(list(p["kind"].values()).count(k) for p in done) for k in KINDS}
        priced[slug] = {k: sum(p["kind"][i] == k for p in done for i in p["priced"]) for k in PRICED_TOO}
        lines[slug] = (sum(p["lines"][0] for p in done), sum(p["lines"][1] for p in done), len(done))
        if a.out and done:
            a.out.mkdir(parents=True, exist_ok=True)
            (a.out / f"{slug}.md").write_text(sheet(slug, done))
    cols = [*table, "all"]
    table["all"] = {k: sum(t[k] for t in table.values()) for k in KINDS}
    priced["all"] = {k: sum(t[k] for t in priced.values()) for k in PRICED_TOO}
    lines["all"] = tuple(sum(x[i] for x in lines.values()) for i in range(3))
    width = max(len(f"{n}, work or material") for n in KINDS.values())
    print(f'{"":{width}}  ' + "  ".join(f"{c:>22}" for c in cols))
    print(f'{"pairs":{width}}  ' + "  ".join(f"{lines[c][2]:>22}" for c in cols))
    def show(name: str, counts: dict, k: str):
        cells = []
        for c in cols:
            rows = sum(table[c].values())
            cells.append(f"{counts[c][k]} ({100 * counts[c][k] / rows:.1f} %)" if rows else "-")
        print(f"{name:{width}}  " + "  ".join(f"{x:>22}" for x in cells))

    for k, name in KINDS.items():
        show(name, table, k)
        if k in PRICED_TOO:
            show(f"{name}, work or material", priced, k)
    for c in cols:
        priced[c]["moves"] = table[c]["party"] + table[c]["priced"] + priced[c]["part"] + priced[c]["only"]
    show("changes what is priced", priced, "moves")
    print(f'{"lines both cite, of either":{width}}  ' + "  ".join(
        f"{lines[c][0]} of {lines[c][1]}".rjust(22) for c in cols))
    if table["all"]["unjudged"]:
        sys.exit(f'{table["all"]["unjudged"]} rows were not judged; run it again to ask their pairs again')


if __name__ == "__main__":
    main()
