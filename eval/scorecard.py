"""One table over the latest finished run of each job in $ESTIM_DATA/eval/jobs.json. Besides what the run reports, it
measures the result against two files in $ESTIM_DATA/eval/ that only eval/ reads:

misses.json, the known misses: [{"id", "slug", "kind", "where": [{"file", "p", "q"}], ...}], each place a file of the
tender, a 1-based page and a quote from one printed line. A place is cited when a checked quote of the result covers
that line, other than the quote of an open entry (an entry of the list that no post takes and that was not set aside),
open when only the quote of an open entry covers it, and silent otherwise. A miss is cited when one of its places is,
silent when all are, and open otherwise. A miss without a place is counted apart. It also counts the misses of each
kind.

false_flags.json, the known false flags: [{"id", "slug", "what", "where": [{"file", "p", "q"}]}], each a contradiction
that the tender does not contain, with the places its two sides quote. The result holds one when the checked quotes of
one of its flags of kind motstrid cover a line of each place. With --check, "known false flags held" fails above its
baseline.

holds.json, the known holds, in the shape of misses.json: each a place in a tender where today's results do what an
estimator relies on and no other check sees. Its kind names what of the result holds it, as HOLDS gives it: a post of
a count, not in h, m or %, marked A, whose estimate is a range (range), a contradiction flag that names a post (stated
total), or a flag of what is missing (missing sheet). A case is held when a checked quote of one such item covers one
of its places. A post is one count, so each range case needs a post of its own: two cases at the same lines are held
by two posts. One flag may hold several cases. It counts the held cases of each kind.

A new reading may write the work of a range case another way, as a length, as hours or merged into another post, and
an estimator loses nothing. What misleads is a range shown as a firm count. So on a run built from other records than
its baseline, a range case not held fails only when it is shown firm: among the posts whose quotes cover the most of
its places, and more than half of them, one is a count marked B, a count the reading took as stated. A count marked A
still shows as assumed, and one marked R has a count code got on a drawing. Measured on 16 Dec 2026 on 43 distinct
stored results of the test tenders: 17 held fewer range cases than today's, and none showed one firm.

keys/<slug>.json, the answer key made from the firm's offer: {"rows": [{"id", "what", "count"?, "unit"?, "group"?,
"overhead"?, ...}]}. A row with "overhead": true is the firm's general cost, such as its total labour, travel or fixing
material, which a result has no post for: it is left out of every count. eval/label.py asks two trials of a fresh
Claude session which posts cover each other row and writes labels/<slug>/<run id>.json with the sha256 of the rows and
posts it sent; labels whose sha256 differs from what it would send now are stale. A row is matched when both trials
name a post and missing when both name none. A matched row is compared by count when its own unit is st, both trials
give it the same posts, and each is a post in st with a quantity. Every other matched row is left out of the
comparison, so a length is never compared: an estimator's cable length is an estimate. Rows compared
with the same posts all agree when their sum equals the sum of the posts; otherwise each agrees alone when its count
equals the sum of the posts or the quantity of every one of them. A row that does not agree counts in "offer counts
off", but for one where one of its posts rests on a guide count, as b/guides.json names it, and whose count is above
both the sum of its posts and what code counts for them on the drawings they quote: that counts in "offer counts above
a guide count". The count it rests on was taken from a drawing the tender calls a guide, which the contractor verifies,
and code sees fewer on that drawing than the offer has, so the offer's higher count need not be a miss. Where code has
no count, or counts as many as the offer, the row stays off. Code counts only what the posts quote, so a reading that
leaves out a sheet can still move a miss here: it is listed under the table and compared with the baseline like "offer
counts off". A result built before that file shows none. Rows of different groups
(alternatives the offer prices) are never added together, and the group with the fewest missing rows is the one
scored.

It prints how many E-nummer the tender prints and how many of them no product's enr carries, and under the table
those numbers. An E-nummer is a number of seven digits, grouped as 1234567 or 12 345 67, after an E-nr or E-nummer label
on its printed line, or on the next line when the label's line has none.

From the check step's join in report.json it prints how many entries of the list of what the tender asks a post
takes, how many were set aside with a reason, and how many are open; these rows are not compared with the baseline.

A second reading of the same tender gives another result, so it also compares the newest three finished runs of each
job, fewer when fewer exist: how many printed lines the entries of all of them cite, of those the entries of any of
them cite. A line is a doc, a page, the line's place on the page and its text, and a quote on a duplicate page cites
the lines of its original; the quotes are found again from each run's bundle and its own lines as for the known
misses. With one run this row says 1 run. It is not compared with the baseline either.

For each line whose quantity quotes a page of a drawing, code counts the labels its quotes name, with the label index
the run's result was built with and the pages it was built with as overlapping, by pipeline.check.drawing_counts. It
prints how many such lines there are, on how many code counts every page, and on how many of those its count differs
from the line's quantity; after the table it lists those lines, and for each offer row whose count is off the count code
gets for its posts. None of these is compared with the baseline.

It counts the answers of the run's records that repeat an example value of the result format, and lists each repeat
under the table. The examples are read from the format the record's request sent, so an old answer is judged by the
format it was given and a new example needs no new code: each value in quotes in a comment, by the field the comment
stands on, each key: value of an object written in a comment, and each number after "e.g.". A repeat is a value of the
answer, under that field's name, equal to one of its examples, which the tender text the request sent does not print,
case and runs of white space aside: nothing but the format gives it. On 16 Dec 2026 every stored frame answer, 100 of
100, set the project's status to an example the format offered, and no tender prints it. Short page batches omit
the contract. Structured requests can also carry examples in their response schema. Decisions and embeddings count
towards tokens but have neither a generated answer to check for examples nor a generation limit. Unknown formats fail.

Last it prints the tokens of each job's run from the records its result was built from: per step the input, the cached
part of it and its share, the thinking, the answer, and the output, which is the thinking and the answer together, also
as a share of the output limit the step's request names; then their sums, which are the sums in report.json. A report
made before it summed the thinking lacks that sum, so the lines come from the records.

A run is finished when its result was built from the records now in its calls/: report.json lists each record it was
built from by its sha256, and pipeline/run.py builds a result only when each record's request carries the answers of
the records before it. A run whose newest result is not built so, because a step was asked again after it with --only
or a record was changed by hand, is not judged.

--check fails a step whose output is above NEAR_LIMIT of its limit: an answer cut at the limit stops the reading. It
also compares each job with its entry in $ESTIM_DATA/eval/baseline.json. A count where higher is worse fails above its
baseline: "quotes dropped", "known misses silent", and for a job with a key "offer rows missing", "offer counts off" and
"offer counts above a guide count". A count of known holds held, "known holds: <kind>", fails below its baseline, on a
run built from other records a range case only when it is shown firm. The numbers in SIZES fail when they move either
way. They are what an estimator sees of the result at a glance: the hours, the hours of posts marked A and of posts
marked R, the posts, the flags, the entries of the list and its contract terms, the checklist, the products and the rows
of the counts table. The baseline's "calls" are the records its numbers were built from, as report.json lists them. A
run built from the same records gives the same result, so there each number in SIZES must equal its baseline, and so
must each top-level part of bundle.json: the baseline's "parts" holds the sha256 of each, of its JSON with keys sorted
and of meta without addedAt, the time the run was made. A changed, new or missing part fails and is named. A run built
from other records is another reading. It fails when one of the numbers in SIZES is at most half or at least double its
baseline, and a baseline of 0 wants 0; its parts are not compared. No other reading moved a number that far: in 17
groups of whole readings of one request, 43 readings, the most was the flags, by 1.75 times. The hours marked B moved by
up to 3.5 times, so they are not a number of their own. On the same records the hours, A and R fix them.

It exits 1 when a job has no finished run, its newest run with a report is not finished, it has a key and no labels
for it as it is now, a step's output is above NEAR_LIMIT of its limit, a number has no baseline or fails as above, a
part fails as above, the baseline holds a number this run did not produce, the baseline has no calls, or no parts for a
run built from its records, an answer its run was built from repeats an example value of the result format, or
misses.json, false_flags.json or holds.json holds cases of a tender that jobs.json does not list.

jobs.json is a list of {"slug", "tender", "args"}, with paths relative to $ESTIM_DATA (default ~/estim-os-data), and
so is the default --runs. These files name real tenders, so they stay out of git.

--require-fresh implies --check and also requires a new integrated reading per job. It checks the newest
folder including stopped runs, the invocation and event clocks, the HTTP attempts and charges behind every
answer, coverage of the required stages and exact offline reconstruction of the saved result.
Keep --check for the existing saved baseline.

Run: .venv/bin/python -I eval/scorecard.py [--check] [--require-fresh] [--runs DIR] [--jobs FILE] [--baseline FILE]
"""
import argparse
import hashlib
import json
import math
import os
import re
import shlex
import sys
import unicodedata
from collections import Counter
from importlib import import_module
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline.check import (  # noqa: E402
    cited_lines,
    code_count,
    digits,
    drawing_counts,
    is_open,
    label_index,
    quote_span,
    verify_refs,
)
from pipeline.read import FORMAT, records, step_of  # noqa: E402

DATA = Path(os.environ.get("ESTIM_DATA") or "~/estim-os-data").expanduser()
EVAL = DATA / "eval"
ENR_LABEL = re.compile(r"\bE[\s.-]*(?:nr|nummer)\b", re.I)
ENR = re.compile(r"(?<!\d)\d{2}\s?\d{3}\s?\d{2}(?!\d)")
FIELD = re.compile(r"\s*(\w+)\??\s*:")
QUOTED = re.compile(r"\"([^\"\n]+)\"|'([^'\n]+)'")
OBJECT = re.compile(r"\{[^{}]*\}")
PAIR = re.compile(r"(\w+)\s*:\s*(?:'([^'\n]*)'|\"([^\"\n]*)\"|(-?\d+(?:\.\d+)?))")
EG_NUMBER = re.compile(r"\be\.g\.\s*(-?\d+(?:\.\d+)?)")
OFFER = ("offer rows", "offer rows matched", "offer rows missing", "offer rows trials disagree", "offer counts off",
         "offer counts above a guide count")
SIZES = ("hours", "hours A", "hours R", "posts", "flags", "entries", "contract terms", "checklist", "products",
         "counted rows")
HOLDS = {    # per kind of known hold: the items of a result whose checked quote holds a case, whether an item holds one
             # case at most, and the items that show a case not held firm, or None where every case not held fails
    "range": (lambda b: [p for p in b["posts"] if p.get("lvl") == "A" and p.get("unit") not in ("h", "m", "%")
                         and isinstance(e := p.get("estimate"), dict) and isinstance(e.get("lo"), int | float)
                         and isinstance(e.get("hi"), int | float) and e["lo"] < e["hi"]], True,
              lambda b: [p for p in b["posts"] if p.get("lvl") == "B" and p.get("unit") not in ("h", "m", "%")]),
    "stated total": (lambda b: [f for f in b["flags"] if f["kind"] == "motstrid" and f.get("posts")], False, None),
    "missing sheet": (lambda b: [f for f in b["flags"] if f["kind"] == "saknas"], False, None),
}
HELD = tuple(f"known holds: {k}" for k in HOLDS)
FAST_MODEL = "gemini-3.8-flash"
NEAR_LIMIT = 0.9    # a step's output above this share of its limit fails: the newest stored readings of the test
                    # tenders reached 85 % at most on 16 Dec 2026, and the two answers that were cut stopped at 100 %


def at_a_glance(report: dict, bundle: dict) -> dict:
    """The numbers named in SIZES: what an estimator sees of the result at a glance. The hours and the posts are the
    report's, as the project list shows them."""
    lvl = report["hours_by_lvl"]
    counted = next((t["rows"] for t in bundle["tables"] if t.get("id") == "counts"), [])
    return {"hours": report["hours"], "hours A": lvl.get("A", 0), "hours R": lvl.get("R", 0),
            "posts": report["posts"], "flags": len(bundle["flags"]), "entries": len(bundle["krav"]),
            "contract terms": sum(k.get("cat") == "villkor" for k in bundle["krav"]),
            "checklist": len(bundle["checklist"]), "products": len(bundle["products"]), "counted rows": len(counted)}


def digests(bundle: dict) -> dict:
    """{each top-level part of the bundle: the sha256 of its JSON with keys sorted}, of meta without addedAt."""
    meta = {k: v for k, v in bundle["meta"].items() if k != "addedAt"}
    return {k: hashlib.sha256(json.dumps(meta if k == "meta" else v, ensure_ascii=False, sort_keys=True).encode())
            .hexdigest() for k, v in bundle.items()}


def examples(fmt: str) -> dict:
    """{field: its example values} in the result format fmt: each value in quotes in a comment, by the field of the line
    the comment ends or, for a comment of its own, of the line after it; each key: value of an object written in a
    comment, by (that field, its key); and each number after "e.g."."""
    found, comment, block = {}, None, []
    for line in fmt.splitlines():
        if block or line.lstrip().startswith("/*"):
            block.append(line)
            if "*/" in line:
                comment, block = " ".join(block), []
            continue
        code, _, tail = line.partition("//")
        field, texts, comment = FIELD.match(code), [t for t in (comment, tail) if t], None
        if not field:
            continue
        for text in texts:
            for m in QUOTED.finditer(text):
                found.setdefault(field.group(1), set()).add(m.group(1) or m.group(2))
            for m in EG_NUMBER.finditer(text):
                found.setdefault(field.group(1), set()).add(float(m.group(1)))
            for obj in OBJECT.findall(text):
                for key, single, double, number in PAIR.findall(obj):
                    found.setdefault((field.group(1), key), set()).add(float(number) if number else single or double)
    return found


def plain(text: str) -> str:
    """text without case and with each run of white space as one space, as composed characters."""
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def prints(text: str, value: str) -> bool:
    """text holds value whole, not as a part of a longer word or number. A number goes on past a decimal point or comma
    that a digit follows, so 82 is not whole in 1,82 or in a drawing label's place 82.0,40.3."""
    def goes_on(edge: str, beyond: str) -> bool:
        """beyond, the two characters past value's edge character edge, go on with it as one word or number."""
        return edge.isalnum() and (beyond[:1].isalnum()
                                   or (edge.isdigit() and beyond[:1] in ".," and beyond[1:2].isdigit()))

    at = text.find(value)
    while at >= 0:
        end = at + len(value)
        if not (goes_on(value[:1], text[max(at - 2, 0):at][::-1]) or goes_on(value[-1:], text[end:end + 2])):
            return True
        at = text.find(value, at + 1)
    return False


def strict_json(text: str):
    """A repeated answer or question ID is lost by the default last-key-wins decoder."""
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("duplicate key")
        return obj

    def invalid(_):
        raise ValueError("nonfinite value")

    return json.loads(text, object_pairs_hook=unique, parse_constant=invalid)


def read_record(run: Path, name: str, seen: set) -> dict:
    record = strict_json((run / "calls" / name).read_text())
    prefix, _, suffix = name.partition("-")
    step = record["step"]
    if not prefix.isdecimal() or not step or suffix != step + ".json" or step in seen:
        raise ValueError("duplicate or misnamed step")
    seen.add(step)
    return record


def fast_reading(settings: dict) -> bool:
    integrated = settings.get("integrated")
    return isinstance(integrated, dict) and integrated.get("fast") is True


def quality_reading(settings: dict) -> bool:
    integrated = settings.get("integrated")
    if not isinstance(integrated, dict) or "quality" not in integrated:
        return False
    if not fast_reading(settings) or integrated["quality"] is not True:
        raise ValueError("quality changes require the fast reader")
    return True


def fast_generation(record: dict, intake: dict, *, quality=False) -> tuple[str, dict]:
    """Validate the saved provider shape before deriving any sources or rows. A split can change task."""
    from pipeline import evidence, integrated, operations

    config = record["request"]["generationConfig"]
    limit = config["maxOutputTokens"]
    if (record["model"] != FAST_MODEL or record.get("thinking") != "low"
            or config["thinkingConfig"]["thinkingLevel"] != "low" or type(limit) is not int or not 1 <= limit <= 65536):
        raise ValueError("invalid fast generation settings")
    task, *suffix = record["step"].split("-")
    extract = None
    if task == "list":
        extract = import_module("pipeline.fast_extract")
        number, *branches = suffix
        if not number.isdecimal() or int(number) < 1:
            raise ValueError("invalid extraction group")
        batch = integrated.groups(intake)[int(number) - 1]
        for branch in branches:
            if branch not in ("a", "b") or len(batch) < 2:
                raise ValueError("invalid extraction split")
            middle = len(batch) // 2
            batch = batch[:middle] if branch == "a" else batch[middle:]
        task = extract.task(batch, intake)
    schema = config["responseSchema"]
    frame = quality and task == "frame"
    legacy = frame and schema == evidence.schema("frame", quality=True, legacy_frame=True)
    if not legacy and schema != (evidence.schema(task, quality=True) if quality else evidence.schema(task)):
        raise ValueError("unexpected response schema")
    answer = strict_json(record["answer"])
    operations.shape(answer, schema)
    if extract is not None:
        answer = extract.expand(task, answer)
        operations.shape(answer, evidence.schema("extract"))
        if quality and Counter((p["d"], p["p"]) for p in answer["sidor"]) != Counter(batch):
            raise ValueError("unexpected extraction scope")
    if frame and not legacy:
        # Independently recover the actual quotes seen by the planner. fast_inputs checks them against extraction.
        parts = record["request"]["contents"][0]["parts"]
        refs = {}
        for i, label in ((1, "KRAV"), (3, "ANTAL")):
            name, _, payload = parts[i]["text"].partition("\n")
            if name != label:
                raise ValueError("unexpected planner scope")
            for entry in strict_json(payload):
                sources = entry["refs"]
                if label == "ANTAL":
                    sources.extend(entry[k] for k in ("src", "guide") if entry.get(k))
                for ref in sources:
                    index = ref.pop("cite")
                    if type(index) is not int or index < 1 or refs.setdefault(index, ref) != ref:
                        raise ValueError("ambiguous planner citation")
        for table in answer["tables"]:
            for row in table["rows"]:
                row["refs"] = [refs[i] for i in row["refs"]]
        for field in answer["fill"]:
            if "src" in field:
                field["src"] = refs[field["src"]]
        operations.shape(answer, evidence.schema(task, quality=True, legacy_frame=True))
    return task, answer


def operation(record: dict) -> str:
    """Recognise the saved request itself. A step name alone cannot exempt it from generation checks."""
    request, model = record.get("request"), record.get("model", "")
    if not isinstance(request, dict):
        raise ValueError("missing request")
    expected = {"gemini-decision-2": "decisions", "gemini-embedding-2": "embed"}.get(model, "generate")
    if record.get("kind", expected) != expected or record.get("finish", "STOP") != "STOP":
        raise ValueError("wrong operation or incomplete answer")
    step = record.get("step", "")
    role = step.partition("-")[0]
    if expected != {"embed": "embed", "decision": "decisions"}.get(role, "generate"):
        raise ValueError("step and model disagree")
    if expected != "generate":
        answer = strict_json(record["answer"])
        if not isinstance(request.get("text"), str) or not request["text"] or not isinstance(answer, dict):
            raise ValueError("invalid text operation")
        u = usage(record)
        if (usage(answer) != u or u.keys() != {"prompt", "cached", "output", "thoughts"}
                or not u["prompt"] or u["output"] or u["cached"]
                or not step.rpartition("-")[2].isdecimal()):
            raise ValueError("invalid auxiliary usage or step")
        if model == "gemini-decision-2":
            questions, probs = request.get("questions"), answer.get("probabilities")
            if (answer.keys() != {"probabilities", "usage"}
                    or step.rpartition("-")[0] not in ("decision-pair", "decision-price")
                    or request.keys() != {"text", "questions"} or not isinstance(questions, dict) or not questions
                    or not all(k and isinstance(v, str) and v for k, v in questions.items())
                    or not isinstance(probs, dict) or probs.keys() != questions.keys()
                    or not all(type(v) in (int, float) and 0 <= v <= 1 for v in probs.values())):
                raise ValueError("invalid decision")
            return "decision"
        vector = answer.get("vector")
        if (answer.keys() != {"vector", "usage"} or step.rpartition("-")[0] != "embed" or request.keys() != {"text"}
                or not isinstance(vector, list) or not vector
                or not all(type(v) in (int, float) for v in vector) or not 0 < math.hypot(*vector) < math.inf):
            raise ValueError("invalid embedding")
        return "embed"
    match request.get("contents"):
        case [{"parts": [{"text": str(head)}, *rest]}]:
            schema = request.get("generationConfig", {}).get("responseSchema")
            if schema is not None:
                if not isinstance(schema, dict) or not (schema.get("properties") or schema.get("items")):
                    raise ValueError("invalid response schema")
            elif not rest or not isinstance(rest[0].get("text"), str) or not (
                FORMAT in head or head.startswith("Du är en erfaren svensk elkalkylator. Nedan finns sidor ur ett "
                                                  "förfrågningsunderlag, text per sida: ")
            ):
                raise ValueError("unknown generation format")
            return "generate"
        case _:
            raise ValueError("unknown request")


def schema_examples(schema: dict, found: dict, path: tuple = ()) -> None:
    """Keep the entire schema path. An example in products.name says nothing about posts.name."""
    def add(key, value):
        if isinstance(value, dict):
            for name, child in value.items():
                add((*key, name), child)
        elif isinstance(value, list):
            for child in value:
                add(key, child)
        elif type(value) in (str, int, float):
            found.setdefault(key, set()).add(value)

    add(path, schema.get("example"))
    add(path, schema.get("examples"))
    if path and schema.get("description"):
        for key, values in examples(f"{path[-1]}: // {schema['description']}").items():
            target = (*path, key[1]) if isinstance(key, tuple) else path
            found.setdefault(target, set()).update(values)
    if "items" in schema:
        schema_examples(schema["items"], found, path)
    for key, child in schema.get("properties", {}).items():
        schema_examples(child, found, (*path, key))


def repeats(record: dict) -> set:
    """(field, value) of each value of the record's answer that equals an example value of that field, or of the field
    whose object holds it, in the result format its request sent, and that the tender text its request sent does not
    print whole, case and runs of white space aside, a number with a decimal point or a decimal comma: a value nothing
    but the format gives."""
    if operation(record) != "generate":
        return set()
    request = record["request"]
    parts = request["contents"][0]["parts"]
    head = parts[0]["text"]
    found = examples(head.partition(FORMAT)[2] if FORMAT in head else head)
    schema = request.get("generationConfig", {}).get("responseSchema", {})
    scoped = {}
    schema_examples(schema, scoped)
    tender = plain(parts[1].get("text", "")) if len(parts) > 1 else ""
    if FORMAT not in head and len(parts) > 2:
        for key, values in examples(parts[-1].get("text", "")).items():
            found.setdefault(key, set()).update(values)
    out = set()

    def walk(value, path: tuple, spec):
        if spec.get("required") and not ((isinstance(value, dict) and set(spec["required"]) <= value.keys())
                                         or (value is None and spec.get("nullable"))):
            raise ValueError("missing required schema fields")
        holder, key = ("", "", *path)[-2:]
        if isinstance(value, dict):
            for k, v in value.items():
                walk(v, (*path, k), spec.get("properties", {}).get(k, {}))
        elif isinstance(value, list):
            for v in value:
                walk(v, path, spec.get("items", {}))
        elif not isinstance(value, bool) and (value in scoped.get(path, ()) or any(
                value in found.get(k, ()) for k in (key, holder, (holder, key)))):
            spelled = [value] if isinstance(value, str) else [f"{value:g}", f"{value:g}".replace(".", ",")]
            if not any(prints(tender, plain(s)) for s in spelled):
                out.add((key, value))

    answer = strict_json(record["answer"]) if schema or FORMAT not in head else json.loads(record["answer"])
    if not isinstance(answer, dict | list):
        raise ValueError("invalid generation answer")
    walk(answer, (), schema)
    return out


def usage(record: dict) -> dict:
    """A missing or inconsistent token count cannot be counted as zero."""
    u = record["usage"]
    if (any(type(u[k]) is not int or u[k] < 0 for k in ("prompt", "cached", "output", "thoughts"))
            or u["cached"] > u["prompt"] or u["thoughts"] > u["output"]):
        raise ValueError("invalid usage")
    return u


def token_row(record: dict) -> dict:
    u, limit = usage(record), None
    if operation(record) == "generate":
        limit = record["request"]["generationConfig"]["maxOutputTokens"]
        if type(limit) is not int or limit <= 0:
            raise ValueError("invalid generation limit")
    return {"step": record["step"], "input": u["prompt"], "cached": u["cached"], "thinking": u["thoughts"],
            "answer": u["output"] - u["thoughts"], "output": u["output"], "limit": limit}


def step_tokens(run: Path, names) -> list[dict]:
    """Per record of names in run's calls/, in that order: its step, input, cached input, thinking, answer, output and
    the output limit its request names."""
    seen = set()
    return [token_row(read_record(run, name, seen)) for name in names]


def token_lines(slug: str, steps: list[dict]) -> list[str]:
    """The token table of slug's run: a line per step and a line of their sums."""
    def share(part, whole) -> str:
        return f"{100 * part / whole:.0f} %" if whole else "-"

    def row(s: dict, limit: str) -> list:
        return [s["step"], s["input"], s["cached"], share(s["cached"], s["input"]), s["thinking"], s["answer"],
                s["output"], limit]

    def line(cells: list[str]) -> str:
        return "  ".join([cells[0].ljust(width[0]), *(c.rjust(w) for c, w in zip(cells[1:], width[1:], strict=True))])

    total = {k: sum(s[k] for s in steps) for k in ("input", "cached", "thinking", "answer", "output")} | {"step": "all"}
    rows = [[str(v) for v in r] for r in [["step", "input", "cached", "", "thinking", "answer", "output", "of limit"],
                                          *(row(s, share(s["output"], s["limit"])) for s in steps), row(total, "")]]
    width = [max(len(r[i]) for r in rows) for i in range(len(rows[0]))]
    limits = ", ".join(str(n) for n in sorted({s["limit"] for s in steps if s["limit"] is not None}))
    return [f"{slug}: tokens by step, the output also as a share of the output limit its request names ({limits})",
            *("  " + line(r).rstrip() for r in rows)]


def reported(runs: Path, slug: str) -> list:
    """The run folders of slug that have a report.json, oldest first."""
    return sorted(d for d in (runs / slug).glob("*") if (d / "report.json").is_file()) if (runs / slug).is_dir() else []


def mixed(run: Path) -> str | None:
    """Why the result of run is not built from the records now in its calls/, naming the step, or None when it is."""
    built = json.loads((run / "report.json").read_text()).get("calls")
    if built is None:
        return "its report.json lists no records, so what its result was built from is unknown"
    now = records(run)
    name = next((n for n in sorted(built.keys() | now.keys()) if built.get(n) != now.get(n)), None)
    return None if name is None else (
        f"step {step_of(name)} has a record in calls/ that its result was not built from" if name not in built else
        f"step {step_of(name)} lacks the record its result was built from" if name not in now else
        f"step {step_of(name)} was asked again after its result was built")


def finished(runs: Path, slug: str) -> list:
    """The run folders of slug whose result was built from the records now in their calls/, oldest first."""
    return [d for d in reported(runs, slug) if not mixed(d)]


def refused(runs: Path, slug: str) -> str | None:
    """Why the newest run of slug with a report is not finished, naming the run and the step, or None."""
    newest = reported(runs, slug)[-1:]
    why = mixed(newest[0]) if newest else None
    return f"run {newest[0].name} is not judged: {why}" if why else None


def page_lines(run: Path, bundle: dict) -> dict:
    """{doc id: the run's LinesFile of the doc}."""
    return {d["id"]: json.loads((run / "b" / "lines" / f"{d['id']}.json").read_text()) for d in bundle["docs"]}


def built_labels(run: Path) -> dict:
    """The label index the run's result was built with, as b/labels.json holds it; a result built before that file
    existed was built with the labels intake stored for each drawing page."""
    if (run / "b" / "labels.json").is_file():
        return json.loads((run / "b" / "labels.json").read_text())
    return {f["id"]: {str(pg["p"]): pg.get("labels") or {} for pg in f["pages"] if pg.get("drawing")}
            for f in json.loads((run / "intake.json").read_text())["files"] if f.get("id")}


def duplicates(bundle: dict) -> dict:
    """The run's duplicate pages, {(doc, page): (doc, page) of the original}."""
    return {(d["id"], n): (pg["duplicateOf"]["d"], pg["duplicateOf"]["p"])
            for d in bundle["docs"] for n, pg in enumerate(d["pages"], 1) if "duplicateOf" in pg}


def built_overlaps(run: Path) -> dict:
    """The pages that overlap that the run's result was built with, as b/overlaps.json holds them; a result built
    before that file existed counted every place of each page."""
    return json.loads((run / "b" / "overlaps.json").read_text()) if (run / "b" / "overlaps.json").is_file() else {}


def built_guides(run: Path) -> set:
    """The posts of the run's result that rest on a guide count, as b/guides.json names them; a result built before that
    file has none."""
    path = run / "b" / "guides.json"
    return set(json.loads(path.read_text())["posts"]) if path.is_file() else set()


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


def tender_enr(lines: dict) -> set:
    """The E-nummer the tender prints, as digits: each seven-digit number after an E-nr label on its printed line, or
    on the next line when the label's line has none."""
    found = set()
    for pages in lines.values():
        for page in pages:
            texts = [line[4] for line in page]
            for i, text in enumerate(texts):
                label = ENR_LABEL.search(text)
                if label:
                    after = ENR.findall(text[label.end():]) or ENR.findall(texts[i + 1] if i + 1 < len(texts) else "")
                    found.update(digits(n) for n in after)
    return found


def places(run: Path, bundle: dict, lines: dict, dup: dict, misses: list, source=EVAL / "misses.json") -> list:
    """Per miss, or per case of source, (doc, page, line indexes) of each of its places in the run's lines, a duplicate
    page as its original. Exits when a place names no one file of the run or its page does not print its quote."""
    by_file = {}
    for d in bundle["docs"]:
        by_file.setdefault(unicodedata.normalize("NFC", d["file"]), []).append(d["id"])

    def place(miss, w) -> tuple:
        found = by_file.get(unicodedata.normalize("NFC", w["file"]), [])
        d, p = dup.get((found[0], w["p"]), (found[0], w["p"])) if len(found) == 1 else (None, 0)
        span = quote_span(lines[d], p, w["q"]) if d else None
        if span is None:
            sys.exit(f'{miss["id"]} in {source}: run {run} has no one file "{w["file"]}" whose page '
                     f'{w["p"]} prints its quote. Correct the place.')
        return d, p, span

    return [[place(miss, w) for w in miss["where"]] for miss in misses]


def known_misses(run: Path, bundle: dict, misses: list) -> list:
    """The state of each miss on the run: cited, open, silent or no place."""
    lines, dup = page_lines(run, bundle), duplicates(bundle)
    rest = [v for k, v in bundle.items() if k != "krav"] + [k for k in bundle["krav"] if not is_open(k)]
    used, listed = covered(lines, dup, rest), covered(lines, dup, [k for k in bundle["krav"] if is_open(k)])

    def state(d, p, span) -> str:
        if not used.get((d, p), set()).isdisjoint(span):
            return "cited"
        return "open" if not listed.get((d, p), set()).isdisjoint(span) else "silent"

    out = []
    for where in places(run, bundle, lines, dup, misses):
        states = [state(*w) for w in where]
        out.append("no place" if not states else "cited" if "cited" in states else
                   "silent" if set(states) == {"silent"} else "open")
    return out


def false_flags(run: Path, bundle: dict, known: list) -> list:
    """Per known false flag, whether the run's result holds it; one without a place is never held."""
    lines, dup = page_lines(run, bundle), duplicates(bundle)
    quoted = [covered(lines, dup, f) for f in bundle["flags"] if f["kind"] == "motstrid"]
    return [bool(where) and any(all(not used.get((d, p), set()).isdisjoint(span) for d, p, span in where)
                                for used in quoted)
            for where in places(run, bundle, lines, dup, known, EVAL / "false_flags.json")]


def known_holds(run: Path, bundle: dict, holds: list) -> tuple[set, set]:
    """The ids of the cases the run holds, and of those it shows firm. An item HOLDS gives for a case's kind holds it
    when one of the item's checked quotes covers one of the case's places. Where an item holds one case at most, the
    most cases that items hold so. A case not held is shown firm when its kind has items that show it so and one of
    them is among the posts whose quotes cover the most of its places, more than half of them."""
    lines, dup = page_lines(run, bundle), duplicates(bundle)
    where = places(run, bundle, lines, dup, holds, EVAL / "holds.json")
    posts = [(p, covered(lines, dup, p)) for p in bundle["posts"]]

    def hits(used: dict, w: list) -> int:
        return sum(not used.get((d, p), set()).isdisjoint(span) for d, p, span in w)

    held, firm = set(), set()
    for kind, (items, one, shows) in HOLDS.items():
        used = [covered(lines, dup, item) for item in items(bundle)]
        mine = [(h, w) for h, w in zip(holds, where, strict=True) if h["kind"] == kind]
        by = {h["id"]: {i for i, u in enumerate(used) if hits(u, w)} for h, w in mine}
        held |= one_each(by) if one else {c for c, b in by.items() if b}
        if shows is None:
            continue
        shown = {id(p) for p in shows(bundle)}
        for h, w in mine:
            most = max((hits(u, w) for _, u in posts), default=0)
            if h["id"] not in held and 2 * most > len(w) and any(
                    hits(u, w) == most and id(p) in shown for p, u in posts):
                firm.add(h["id"])
    return held, firm


def one_each(by: dict) -> set:
    """The most cases of by, {case: the items that can hold it}, that hold an item each, no item holding two."""
    owner = {}

    def take(case, seen) -> bool:
        for i in by[case] - seen:
            seen.add(i)
            if i not in owner or take(owner[i], seen):
                owner[i] = case
                return True
        return False

    for c in by:
        take(c, set())
    return set(owner.values())


def to_label(key: dict, bundle: dict) -> tuple[list, list, str]:
    """What eval/label.py sends the labelling session, the key's rows that are not overhead and the run's posts, and the
    sha256 of both that it keeps in the labels file."""
    sections = {s["k"]: s["name"] for s in bundle["sections"]}
    rows = [{k: r[k] for k in ("id", "what", "count", "unit", "code", "group") if k in r}
            for r in key["rows"] if not r.get("overhead")]
    posts = [{"nr": p["nr"], "name": p["name"], "q": p["q"], "unit": p["unit"], "section": sections.get(p["sec"], ""),
              "outside": bool(p.get("outside"))} for p in bundle["posts"]]
    return rows, posts, hashlib.sha256(json.dumps([rows, posts], ensure_ascii=False).encode()).hexdigest()


def offer_rows(key: dict, trials: list, posts: list, guided: set, code: dict) -> tuple[dict, list]:
    """Per group of the key's rows that are not overhead (None when it has none), in key order: the counts named in
    OFFER. And the rows that do not agree, as (group, row, the post numbers both trials give it, whether its count is
    above a guide count: guided, the posts that rest on a guide count, holds one of them, and the count is above their
    sum and above what code, {post nr: code's count or None}, counts for each of them)."""
    named = [{r["id"]: sorted(r["posts"]) for r in t} for t in trials]
    by_nr = {p["nr"]: p for p in posts}
    groups, same = {}, {}
    for row in key["rows"]:
        if row.get("overhead"):
            continue
        g = groups.setdefault(row.get("group"), dict.fromkeys(OFFER, 0))
        found = [t[row["id"]] for t in named]
        g["offer rows"] += 1
        g["offer rows matched" if all(found) else "offer rows trials disagree" if any(found) else
          "offer rows missing"] += 1
        if not all(found):
            continue
        if ("count" in row and row.get("unit") == "st" and all(f == found[0] for f in found)
                and all(by_nr[nr]["unit"] == "st" and by_nr[nr]["q"] is not None for nr in found[0])):
            same.setdefault((row.get("group"), tuple(found[0])), []).append(row)
    off = []
    for (g, nrs), rows in same.items():
        qs = [by_nr[nr]["q"] for nr in nrs]
        if sum(r["count"] for r in rows) != sum(qs):
            drawn = [n for nr in nrs if (n := code.get(nr)) is not None]
            floor = max(sum(qs), sum(drawn)) if len(drawn) == len(nrs) and not guided.isdisjoint(nrs) else None
            off += [(g, r, nrs, floor is not None and r["count"] > floor) for r in rows
                    if r["count"] != sum(qs) and any(q != r["count"] for q in qs)]
    for g, _, _, above in off:
        groups[g]["offer counts above a guide count" if above else "offer counts off"] += 1
    return groups, off


def check(jobs: list, counts: dict, built: dict, unlabelled: dict, unjudged: Counter, tokens: dict, repeated: dict,
          shown: dict, a: argparse.Namespace) -> bool:
    """Print a line per failure, per count below its baseline and per run built from other records than its baseline;
    that line gives the run's entry for the baseline only when the job fails nothing. False when a tender has known
    misses, false flags or holds and no job (unjudged: {(file name, slug): cases}), a job has no finished run, its
    newest run with a report is not finished, its run has no labels for what label.py sends now (unlabelled: {slug: run
    id}), a step of its run (tokens: {slug: step_tokens of its run}) wrote more than NEAR_LIMIT of its output limit, the
    baseline has no calls, or no parts for a run built from its records, a number or a part fails as the module says, a
    number has no baseline, the baseline holds a number this run did not produce, or an answer its run was built from
    repeats an example value of the result format (repeated: {slug: a line per such answer}). built is {slug: {"calls":
    the records its run was built from, "parts": digests of its bundle}}. shown is {slug: {name in HELD: its cases shown
    firm}}: on a run built from other records such a count fails above 0 in place of the count held."""
    path, ok = a.baseline, True
    baseline = json.loads(path.read_text()) if path.is_file() else {}
    runs = ["--runs", str(a.runs)] if a.runs != DATA / "runs" else []
    for (name, slug), n in sorted(unjudged.items()):
        ok = False
        print(f"FAIL {slug}: {EVAL / name} holds {n} cases of it, but {a.jobs} does not list it, so they are never "
              f"judged. Add it to {a.jobs}.")
    failed = set()
    for job in jobs:
        slug = job["slug"]
        if why := refused(a.runs, slug):
            failed.add(slug)
            cmd = shlex.join([".venv/bin/python", "-I", "pipeline/run.py", str(DATA / job["tender"]), slug,
                              *job["args"], *runs, "--run-id", reported(a.runs, slug)[-1].name])
            print(f"FAIL {slug}: {why}. Continue it, which asks each step whose request changed (add --plan to "
                  f"see which) and builds its result, then check again: {cmd}")
            if slug not in counts:
                continue
        if slug not in counts:
            failed.add(slug)
            cmd = shlex.join([".venv/bin/python", "-I", "pipeline/run.py", str(DATA / job["tender"]), slug,
                              *job["args"], *runs])
            print(f"FAIL {slug}: no finished run in {a.runs / slug}. Run the tender, then check again: {cmd}")
            continue
        if slug in unlabelled:
            failed.add(slug)
            cmd = shlex.join([".venv/bin/python", "-I", "eval/label.py", slug, *runs])
            print(f"FAIL {slug}: run {unlabelled[slug]} has no labels for the offer rows and posts as they are now. "
                  f"Label it, then check again: {cmd}")
        for s in tokens[slug]:
            if s["limit"] is not None and s["output"] > NEAR_LIMIT * s["limit"]:
                failed.add(slug)
                print(f"FAIL {slug}: step {s['step']} wrote {s['output']} output tokens, {s['thinking']} of them "
                      f"thinking, {100 * s['output'] / s['limit']:.0f} % of its limit {s['limit']} and more than "
                      f"{100 * NEAR_LIMIT:.0f} %. An answer cut at the limit stops the reading. Make the step write "
                      "less, or raise NEAR_LIMIT in eval/scorecard.py and write the reason in a Measured comment.")
        if repeated[slug]:
            failed.add(slug)
            print(f"FAIL {slug}: {len(repeated[slug])} answers repeat an example value of the result format that the "
                  f"tender does not print: {'; '.join(repeated[slug])}. Take the value out of app/src/types/bundle.ts, "
                  "or say in words what goes there, and ask the steps again.")
        mine, now, parts = baseline.get(slug, {}), built[slug]["calls"], built[slug]["parts"]
        same = mine.get("calls") == now
        if a.require_fresh:
            from eval.whole import fresh_trial
            latest = max(p for p in (a.runs / slug).iterdir() if p.is_dir())
            if same or finished(a.runs, slug)[-1] != latest or not fresh_trial(latest):
                failed.add(slug)
                print(f"FAIL {slug}: the latest folder lacks proof of a new, completed integrated reading")
        if "calls" not in mine:
            failed.add(slug)
            print(f'FAIL {slug}: the baseline has no "calls", the records its numbers were built from. Add "calls": '
                  f'{json.dumps(now)} under "{slug}" in {path}.')
        for name in mine:
            if name not in built[slug] and name not in counts[slug]:
                failed.add(slug)
                print(f'FAIL {slug}: {name} is in the baseline but this run did not produce it. Find out why, or '
                      f'remove "{name}" under "{slug}" in {path}.')
        for name, n in counts[slug].items():
            was = mine.get(name)
            if was is None:
                failed.add(slug)
                print(f'FAIL {slug}: {name} {n:g} has no baseline. Add "{name}": {n:g} under "{slug}" in {path}.')
            elif name in SIZES:
                if n != was and (same or not was / 2 < n < was * 2):
                    failed.add(slug)
                    print(f"FAIL {slug}: {name} {n:g}, baseline {was:g}. " + (
                        "Its run was built from the records the baseline was, so code changed it. Fix the change, or "
                        "set it in the baseline and write the reason in a Measured comment." if same else
                        "That is half or less, or double or more, and no other reading of one request moved it that "
                        "far. Find out why."))
            elif name in HELD and not same and name in shown.get(slug, {}):
                if shown[slug][name]:
                    failed.add(slug)
                    print(f"FAIL {slug}: {name}, {shown[slug][name]:g} shown as a firm count. Its run was built from "
                          "other records, and a post marked B covers most of the case's places, so a range now shows "
                          "as stated. Fix the change that lost the range, or take the case out of holds.json when the "
                          "tender states the count, and write the reason in a Measured comment.")
            elif name in HELD:
                if n < was:
                    failed.add(slug)
                    print(f"FAIL {slug}: {name} {n:g}, baseline {was}. A case the results held is lost. Fix the change "
                          "that lost it, or lower the baseline and write the reason in a Measured comment.")
                elif n > was:
                    print(f"{slug}: {name} {n:g}, baseline {was}. More than the baseline: raise it to {n:g} in {path}.")
            elif n > was:
                failed.add(slug)
                print(f"FAIL {slug}: {name} {n:g}, baseline {was}. Fix the change that made it worse, or raise the "
                      "baseline and write the reason in a Measured comment.")
            elif n < was:
                print(f"{slug}: {name} {n:g}, baseline {was}. Better than the baseline: lower it to {n:g} in {path}.")
        if same and "parts" not in mine:
            failed.add(slug)
            print(f'FAIL {slug}: the baseline has no "parts", the sha256 of each part of the result built from its '
                  f'records. Add "parts": {json.dumps(parts)} under "{slug}" in {path}.')
        elif same:
            was = mine["parts"]
            for part in sorted(was.keys() | parts.keys()):
                if was.get(part) != parts.get(part):
                    failed.add(slug)
                    fix = f'set "{part}": "{parts[part]}"' if part in parts else f'remove "{part}"'
                    print(f'FAIL {slug}: the part "{part}" of the result '
                          + ("is new" if part not in was else "is gone" if part not in parts else "changed")
                          + ". Its run was built from the records the baseline was, so code changed it. Fix the "
                          f'change, or {fix} under "parts" of "{slug}" in {path} and write the reason in a Measured '
                          "comment.")
        if "calls" in mine and not same:
            old, entry = mine["calls"], json.dumps({**counts[slug], **built[slug]}, ensure_ascii=False)
            steps = sorted({step_of(r) for r in old.keys() | now.keys() if old.get(r) != now.get(r)})
            print(f"{slug}: its run was built from other records than the baseline (steps {', '.join(steps)}), so "
                  f"{', '.join(SIZES)} are compared within half to double of the baseline, not exactly."
                  + ("" if slug in failed else f' To compare exactly from now on, set "{slug}" in {path} to {entry}'))
    return ok and not failed


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="compare with the baseline and exit 1 when a count is worse")
    ap.add_argument("--require-fresh", action="store_true", help="also require new, complete integrated readings")
    ap.add_argument("--runs", type=Path, default=DATA / "runs")
    ap.add_argument("--jobs", type=Path, default=EVAL / "jobs.json")
    ap.add_argument("--baseline", type=Path, default=EVAL / "baseline.json")
    a = ap.parse_args(argv)
    a.check |= a.require_fresh
    if not a.jobs.is_file():
        sys.exit(f'No jobs file at {a.jobs}. It lists the test tenders: a JSON list of {{"slug", "tender", "args"}}, '
                 f"with paths relative to {DATA}.")
    jobs = json.loads(a.jobs.read_text())
    misses = json.loads((EVAL / "misses.json").read_text()) if (EVAL / "misses.json").is_file() else None
    falses = json.loads((EVAL / "false_flags.json").read_text()) if (EVAL / "false_flags.json").is_file() else None
    holds = json.loads((EVAL / "holds.json").read_text()) if (EVAL / "holds.json").is_file() else None
    if odd := sorted({h["id"] for h in holds or [] if h["kind"] not in HOLDS}):
        sys.exit(f"{', '.join(odd)} in {EVAL / 'holds.json'}: the kind is none of {', '.join(HOLDS)}. Correct it.")
    if twice := sorted(i for i, n in Counter(h["id"] for h in holds or []).items() if n > 1):
        sys.exit(f"{', '.join(twice)} in {EVAL / 'holds.json'}: more than one case has this id. Give each its own.")
    cols, rows, counts, built, unlabelled, lists, tokens, repeated, shown = [], {}, {}, {}, {}, [], {}, {}, {}
    listed = {job["slug"] for job in jobs}
    unjudged = Counter((name, m["slug"]) for name, cases in (("misses.json", misses), ("false_flags.json", falses),
                                                                  ("holds.json", holds))
                       for m in cases or [] if m["slug"] not in listed)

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
        put("run", j, run.name)
        put("quotes dropped", j, str(r["quotes"]["dropped"]))
        sizes = at_a_glance(r, bundle)
        for name, n in sizes.items():
            put(name, j, f"{n:g}")
        req = r.get("requirements")
        for label, k in (("entries taken", "taken"), ("entries set aside", "set_aside"), ("entries open", "open")):
            put(label, j, str(req[k]) if req else "not counted")
        put("runs compared", j, str(len(compared)))
        if len(compared) == 1:
            put("entry lines all runs cite, of any", j, "1 run")
        else:
            cites = [entry_lines(x) for x in compared]
            put("entry lines all runs cite, of any", j,
                f"{len(set.intersection(*cites))} of {len(set.union(*cites))}")
        printed = tender_enr(page_lines(run, bundle))
        carried = [digits(p.get("enr", "")) for p in bundle["products"]]
        lacking = sorted(n for n in printed if not any(n in c for c in carried))
        put("E-nummer printed", j, str(len(printed)))
        put("E-nummer the list lacks", j, str(len(lacking)))
        if lacking:
            lists.append(f"{slug}: the list lacks the E-nummer {', '.join(lacking)}")
        counts[slug] = {"quotes dropped": r["quotes"]["dropped"], **sizes}
        built[slug] = {"calls": r["calls"], "parts": digests(bundle)}
        tokens[slug], repeated[slug], seen = [], [], set()
        try:
            meta = run / "run.json"
            settings = strict_json(meta.read_text()).get("settings", {}) if meta.is_file() else {}
            fast, quality = fast_reading(settings), quality_reading(settings)
            intake = strict_json((run / "intake.json").read_text()) if fast else None
        except (OSError, ValueError, AttributeError):
            sys.exit(f"FAIL {slug}: invalid reading settings or intake")
        for name in r["calls"]:
            try:
                record = read_record(run, name, seen)
                tokens[slug].append(token_row(record))
                if intake is not None:
                    if record.get("kind") == "embed" or record["step"].startswith("embed-"):
                        raise ValueError("remote embedding in fast reading")
                    if tokens[slug][-1]["limit"] is not None:
                        fast_generation(record, intake, quality=quality)
                found = repeats(record)
            except (ValueError, KeyError, IndexError, TypeError, AttributeError, OverflowError, ImportError):
                sys.exit(f"FAIL {slug}: unknown or invalid request record for step {name.partition('-')[2][:-5]}")
            if found:
                values = sorted(f"{f} {json.dumps(v, ensure_ascii=False)}" for f, v in found)
                repeated[slug].append(f"{step_of(name)} " + ", ".join(values))
        generated = sum(s["limit"] is not None for s in tokens[slug])
        if tokens[slug] and not generated:
            sys.exit(f"FAIL {slug}: no generation records")
        put("answers repeating a format example", j, f"{len(repeated[slug])} of {generated}")
        lists.append(f"{slug}: answers repeating an example of the result format that the tender does not print: "
                     + ("; ".join(repeated[slug]) or "none"))
        index, dup, overlap = label_index(built_labels(run)), duplicates(bundle), built_overlaps(run)
        drawn = {p["nr"]: (p, s) for p in bundle["posts"]
                 if (s := drawing_counts(p.get("qtyRefs") or [], index, dup, overlap))}
        code = {nr: code_count(s) for nr, (_, s) in drawn.items()}
        differ = [f"{nr} code {code[nr]}, result {p['q']}" for nr, (p, _) in drawn.items()
                  if code[nr] is not None and code[nr] != p["q"]]
        put("drawing lines", j, str(len(drawn)))
        put("drawing lines code counts", j, str(sum(c is not None for c in code.values())))
        put("drawing lines code differs", j, str(len(differ)))
        lists.append(f"{slug}: drawing lines where code's count differs from the result's: "
                     + ("; ".join(differ) or "none"))
        if misses is not None:
            mine = [m for m in misses if m["slug"] == slug]
            states = known_misses(run, bundle, mine)
            put("known misses", j, str(len(states)))
            for s in ("cited", "open", "silent", "no place"):
                put(f"known misses {s}", j, str(states.count(s)))
            for kind in sorted({m["kind"] for m in misses}):
                put(f"known misses: {kind}", j, str(sum(m["kind"] == kind for m in mine)))
            counts[slug]["known misses silent"] = states.count("silent")
        if falses is not None:
            mine = [f for f in falses if f["slug"] == slug]
            held = false_flags(run, bundle, mine)
            put("known false flags", j, str(len(mine)))
            put("known false flags held", j, str(sum(held)))
            counts[slug]["known false flags held"] = sum(held)
            if any(held):
                lists.append(f"{slug}: the result holds the known false flags "
                             + ", ".join(f["id"] for f, h in zip(mine, held, strict=True) if h))
        if holds is not None:
            mine = [h for h in holds if h["slug"] == slug]
            held, firm = known_holds(run, bundle, mine)
            for kind, name in zip(HOLDS, HELD, strict=True):
                of = [h for h in mine if h["kind"] == kind]
                put(name, j, f"{sum(h['id'] in held for h in of)} of {len(of)}")
                counts[slug][name] = sum(h["id"] in held for h in of)
                if HOLDS[kind][2] is not None:
                    shown.setdefault(slug, {})[name] = sum(h["id"] in firm for h in of)
            lists.append(f"{slug}: known holds not held: " + ("; ".join(
                f"{h['id']} ({h['kind']}{', shown firm' if h['id'] in firm else ''})" for h in mine
                if h["id"] not in held) or "none"))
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
        groups, off = offer_rows(key, labels["trials"], bundle["posts"], built_guides(run), code)
        group, best = min(groups.items(), key=lambda g: g[1]["offer rows missing"])
        q = {p["nr"]: p["q"] for p in bundle["posts"]}
        for _, row, nrs, above in (o for o in off if o[0] == group):
            got = [n for nr in nrs if (n := code.get(nr)) is not None]
            c, result = sum(got) if len(got) == len(nrs) else None, sum(q[nr] for nr in nrs)
            says = ("code has no count" if c is None else f"code {c} agrees with the offer" if c == row["count"] else
                    f"code {c} agrees with the result" if c == result else f"code {c} agrees with neither")
            lists.append(f"{slug}: offer row {row['id']} {'above a guide count' if above else 'off'}: offer "
                         f"{row['count']}, result {result} ({', '.join(nrs)}), {says}")
        for name, n in best.items():
            put(name, j, str(n) if group is None else f"{n} ({group})")
        counts[slug]["offer rows missing"] = best["offer rows missing"]
        counts[slug]["offer counts off"] = best["offer counts off"]
        counts[slug]["offer counts above a guide count"] = best["offer counts above a guide count"]
    width = max(len(k) for k in rows)
    cw = [max(len(c), *(len(v[j]) for v in rows.values())) for j, c in enumerate(cols)]
    print(" " * width + "  " + "  ".join(c.ljust(w) for c, w in zip(cols, cw, strict=True)))
    for label, values in rows.items():
        print(label.ljust(width) + "  " + "  ".join(v.ljust(w) for v, w in zip(values, cw, strict=True)))
    print("", *lists, *(line for slug, steps in tokens.items() for line in ["", *token_lines(slug, steps)]), sep="\n")
    if a.check and not check(jobs, counts, built, unlabelled, unjudged, tokens, repeated, shown, a):
        sys.exit(1)


if __name__ == "__main__":
    main()
