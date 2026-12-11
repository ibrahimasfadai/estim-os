"""Ask a fresh Claude Code session which posts of a job's latest finished run cover each row of the job's answer key,
in two independent trials, and write both to $ESTIM_DATA/eval/labels/<slug>/<run id>.json for eval/scorecard.py.

The key, $ESTIM_DATA/eval/keys/<slug>.json, holds one row per thing the firm counted or priced in its offer. Matching a
row with the posts takes judgement, and whoever built a result must not grade it, so a session that sees only the rows
and the posts does it, without tools. Rows marked "overhead" are not sent. The labels file keeps the sha256 of the rows
and posts sent, so the scorecard sees when they changed. A trial whose answer is not one entry per row, naming only
posts of the run and giving a reason, is asked once more; a second such answer exits 1 and writes nothing.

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
from scorecard import DATA, EVAL, latest, to_label

SCHEMA = {"type": "object", "required": ["rows"], "additionalProperties": False,
          "properties": {"rows": {"type": "array", "items": {
              "type": "object", "required": ["id", "posts", "reason"], "additionalProperties": False,
              "properties": {"id": {"type": "string"}, "posts": {"type": "array", "items": {"type": "string"}},
                             "reason": {"type": "string"}}}}}}


def prompt(rows: list, posts: list) -> str:
    def lines(xs):
        return "\n".join(json.dumps(x, ensure_ascii=False) for x in xs)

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
{lines(rows)}

Posts:
{lines(posts)}
"""


def ask_claude(text: str, model: str) -> str:
    """What `claude -p` prints for the prompt: a session in an empty folder, without tools, MCP servers or settings."""
    with tempfile.TemporaryDirectory() as tmp:
        try:
            return subprocess.run(["claude", "-p", "--safe-mode", "--tools", "", "--strict-mcp-config",
                                   "--no-session-persistence", "--output-format", "json", "--model", model,
                                   "--json-schema", json.dumps(SCHEMA)],
                                  input=text, capture_output=True, text=True, cwd=tmp, timeout=1800).stdout
        except subprocess.TimeoutExpired:
            return ""


def parse(printed: str, ids: list, nrs: set):
    """(the rows in key order, the models that answered) from what `claude -p --output-format json` printed, or None
    unless the answer has every id of the key once, each with posts of the run and a reason."""
    try:
        out = json.loads(printed)
        answer = out.get("structured_output")
        rows = (json.loads(out["result"]) if answer is None else answer)["rows"]
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    if out.get("is_error") or not isinstance(rows, list):
        return None
    good = [r for r in rows if isinstance(r, dict) and set(r) == {"id", "posts", "reason"} and r["id"] in ids
            and isinstance(r["posts"], list) and all(isinstance(p, str) and p in nrs for p in r["posts"])
            and isinstance(r["reason"], str) and r["reason"].strip()]
    by_id = {r["id"]: r for r in good}
    if not len(rows) == len(good) == len(by_id) == len(ids):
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
    key_file, run = EVAL / "keys" / f"{a.slug}.json", latest(a.runs, a.slug)
    if not key_file.is_file() or run is None:
        sys.exit(f"Nothing to label: it takes a key at {key_file} and a finished run in {a.runs / a.slug}.")
    rows, posts, sha = to_label(json.loads(key_file.read_text()), json.loads((run / "bundle.json").read_text()))
    text, ids, nrs = prompt(rows, posts), [r["id"] for r in rows], {p["nr"] for p in posts}
    canned = iter(json.loads(a.answers.read_text())) if a.answers else None
    trials, models = [], set()
    for n in (1, 2):
        for attempt in (1, 2):
            got = parse(next(canned) if canned else ask_claude(text, a.model), ids, nrs)
            if got:
                break
            print(f"trial {n}: the answer is not one entry per offer row with posts of the run"
                  + (", asking again" if attempt == 1 else ""), file=sys.stderr)
        else:
            sys.exit(f"trial {n} gave no usable answer twice; nothing was written")
        trials.append(got[0])
        models.update(got[1])
    path = EVAL / "labels" / a.slug / f"{run.name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"slug": a.slug, "run": run.name, "model": ", ".join(sorted(models)) or a.model,
                                "made": datetime.now(UTC).isoformat(timespec="seconds"), "sent_sha256": sha,
                                "trials": trials},
                               ensure_ascii=False, indent=1))
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
