"""Ask a fresh Claude Code session, in two independent trials, which posts of the latest finished run of a job cover
each row of the job's answer key, $ESTIM_DATA/eval/keys/<slug>.json, which holds one row per thing the firm counted or
priced in its offer. Rows marked "overhead" are not sent. The answers go to $ESTIM_DATA/eval/labels/<slug>/<run id>.json
for eval/scorecard.py.

Judging a result takes judgement, and whoever built a result must not grade it, so a session that sees only what is sent
answers, without tools. The file keeps the sha256 of what was sent, so the scorecard sees when it changed. When the file
holds answers for what would be sent now, nothing is asked; remove it to ask again. A trial whose answer is not one
entry per row, each valid and with a reason, is asked once more; a second such answer exits 1 and writes nothing.

Run: .venv/bin/python -I eval/label.py <slug> [--runs DIR] [--model MODEL] [--answers FILE]
"""
import argparse
import json
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scorecard import DATA, EVAL, finished, refused, to_label

SCHEMA = {"type": "object", "required": ["rows"], "additionalProperties": False,
          "properties": {"rows": {"type": "array", "items": {
              "type": "object", "required": ["id", "posts", "reason"], "additionalProperties": False,
              "properties": {"id": {"type": "string"}, "posts": {"type": "array", "items": {"type": "string"}},
                             "reason": {"type": "string"}}}}}}


def jsonl(xs: list) -> str:
    return "\n".join(json.dumps(x, ensure_ascii=False) for x in xs)


def prompt(rows: list, posts: list) -> str:
    return f"""Two lists describe the same electrical contract.

Offer rows: what a contractor counted or priced in its offer for the job, one row each, with its count where it has
one. Rows with a group belong to one of several alternatives that the offer prices separately.

Posts: the posts of a calculation drafted from the tender documents of the same job: nr, name, quantity q, unit, the
section it is in, and outside: true when the post is shown but not in the total, such as an option.

For every offer row, give the nr of each post that covers the same work or the same items. A post covers a row when
it is about the same thing, even if the words, the count or the unit differ. One post may cover several rows, and a
row may need several posts. When no post covers the row, or you are not sure, give no posts. Give one short reason per
row.

Answer with JSON only: {{"rows": [{{"id": "<offer row id>", "posts": ["<post nr>", ...], "reason": "..."}}]}}, one entry
per offer row.

Offer rows:
{jsonl(rows)}

Posts:
{jsonl(posts)}
"""


def ask_claude(text: str, schema: dict, model: str, wait: int = 1800) -> str:
    """What `claude -p` prints for the prompt: a session in an empty folder, without tools, MCP servers or settings.
    A session with no answer in wait seconds is ended, and what it gives is an error whose result says so, with what
    the session printed by then."""
    with tempfile.TemporaryDirectory() as tmp:
        try:
            return subprocess.run(["claude", "-p", "--safe-mode", "--tools", "", "--strict-mcp-config",
                                   "--no-session-persistence", "--output-format", "json", "--model", model,
                                   "--json-schema", json.dumps(schema)],
                                  input=text, capture_output=True, text=True, cwd=tmp, timeout=wait).stdout
        except subprocess.TimeoutExpired as e:
            got = {k: v.decode(errors="replace") if isinstance(v, bytes) else v or ""
                   for k, v in (("stdout", e.stdout), ("stderr", e.stderr))}
            return json.dumps({"is_error": True, "result": f"no answer in {wait} s, so the session was ended", **got},
                              ensure_ascii=False)


def parse(printed: str, schema: dict, ids: list, fits):
    """(the entries in the order of ids, the models that answered) from what `claude -p --output-format json` printed,
    or None unless the answer's list has one entry per id, the id in the schema's first property of an entry, each that
    fits and has a reason."""
    (field,) = schema["required"]
    keys = schema["properties"][field]["items"]["required"]
    try:
        out = json.loads(printed)
        answer = out.get("structured_output")
        got = (json.loads(out["result"]) if answer is None else answer)[field]
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    if out.get("is_error") or not isinstance(got, list):
        return None
    good = [x for x in got if isinstance(x, dict) and set(x) == set(keys) and x[keys[0]] in ids and fits(x)
            and isinstance(x["reason"], str) and x["reason"].strip()]
    by_id = {x[keys[0]]: x for x in good}
    if not len(got) == len(good) == len(by_id) == len(ids):
        return None
    return [by_id[i] for i in ids], sorted(out.get("modelUsage") or {})


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("slug")
    ap.add_argument("--runs", type=Path, default=DATA / "runs")
    ap.add_argument("--model", default="opus", help="the model the session runs on (default: opus)")
    ap.add_argument("--answers", type=Path, help="for the tests: a JSON list of what `claude -p` printed, used in "
                                                 "order instead of asking")
    a = ap.parse_args(argv)
    if why := refused(a.runs, a.slug):
        sys.exit(f"Nothing labelled: {why}. First put a newer reading of the tender beside it, or put back any record "
                 "that was changed since.")
    done = finished(a.runs, a.slug)
    if not done:
        sys.exit(f"Nothing to label: no finished run in {a.runs / a.slug}.")
    run = done[-1]
    bundle = json.loads((run / "bundle.json").read_text())
    canned = iter(json.loads(a.answers.read_text())) if a.answers else None
    key_file = EVAL / "keys" / f"{a.slug}.json"
    if not key_file.is_file():
        sys.exit(f"Nothing to label: no answer key at {key_file}.")
    rows, posts, sha = to_label(json.loads(key_file.read_text()), bundle)
    nrs = {p["nr"] for p in posts}
    ids, text = [r["id"] for r in rows], prompt(rows, posts)

    def fits(x) -> bool:
        return isinstance(x["posts"], list) and all(isinstance(p, str) and p in nrs for p in x["posts"])

    path = EVAL / "labels" / a.slug / f"{run.name}.json"
    if path.is_file() and json.loads(path.read_text()).get("sent_sha256") == sha:
        print(f"{path} holds answers for the run as it is now; not asked again")
        return
    trials, models = [], set()
    for n in (1, 2):
        for attempt in (1, 2):
            got = parse(next(canned) if canned else ask_claude(text, SCHEMA, a.model), SCHEMA, ids, fits)
            if got:
                break
            print(f"trial {n}: the answer is not one entry per offer row with posts of the run"
                  + (", asking again" if attempt == 1 else ""), file=sys.stderr)
        else:
            sys.exit(f"trial {n} gave no usable answer twice; {path} was not written")
        trials.append(got[0])
        models.update(got[1])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"slug": a.slug, "run": run.name, "model": ", ".join(sorted(models)) or a.model,
                                "made": datetime.now(UTC).isoformat(timespec="seconds"), "sent_sha256": sha,
                                "trials": trials},
                               ensure_ascii=False, indent=1))
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
