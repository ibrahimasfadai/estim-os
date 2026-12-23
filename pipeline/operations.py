"""Recorded operations. One path for generation and decisions."""
import hashlib
import json
import math
import time
from collections.abc import Callable
from contextlib import nullcontext
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pipeline import evidence, fast_extract, load, save, step_events
from pipeline.check import WORKBOOK_AMOUNT
from pipeline.intake import MASK
from pipeline.read import (
    MODEL,
    OUT,
    ROUTES,
    THINKING,
    Gateway,
    Page,
    Reader,
    SiblingStopped,
    Stop,
    distinct_keys,
    step_of,
    valid_usage,
)


class Split(Exception):
    """A saved overflow asks for the two halves instead, including on resume."""


class UnverifiedForm(ValueError):
    """The form has the required shape, but at least one source failed."""


def prior_form(call, rejected):
    """Only an earlier response to this exact request, never a failed answer from an earlier invocation."""
    first, = [c for c in rejected if c["attempt_ids"] == call["prior_form"]]
    require(0 <= first["retry"] < call["retry"] and first["finish"] == "STOP" and first.get("dropped")
            and all(first[k] == call[k] for k in ("run", "invocation", "model", "step", "request", "takes")),
            "mismatched form retry")
    answer = json.loads(first["answer"], object_pairs_hook=distinct_keys)
    shape(answer, evidence.SCHEMAS["form"])
    return answer


def require(condition, why: str) -> None:
    if not condition:
        raise ValueError(why)


def shape(value: Any, schema: dict) -> None:
    """Check even a stored reply against the small provider schema. JSON booleans are not numbers."""
    if value is None:
        require(schema.get("nullable"), "unexpected null")
        return
    match schema["type"]:
        case "OBJECT":
            fields = schema["properties"]
            require(isinstance(value, dict) and set(schema["required"]) <= value.keys() <= fields.keys(),
                    "wrong object fields")
            for key, child in value.items():
                shape(child, fields[key])
        case "ARRAY":
            require(isinstance(value, list), "expected list")
            for child in value:
                shape(child, schema["items"])
        case "STRING":
            require(isinstance(value, str) and ("enum" not in schema or value in schema["enum"]), "invalid string")
        case "INTEGER":
            require(type(value) is int, "expected integer")
        case "NUMBER":
            require(type(value) in (float, int) and math.isfinite(value), "invalid number")
        case "BOOLEAN":
            require(type(value) is bool, "expected boolean")
        case _:
            raise ValueError("unknown schema type")


def decision(body: dict, answer: dict) -> dict:
    require(valid_usage(answer.get("usage")), "missing usage")
    ps = answer.get("probabilities")
    require(isinstance(ps, dict) and ps.keys() == body["questions"].keys()
            and all(type(n) in (float, int) and 0 <= n <= 1 for n in ps.values()), "invalid decision IDs or values")
    return answer


def masked_quote(doc, q: str, workbooks) -> str:
    """Checked XLSX citations already use the masked boxes, even when clipped to a bare address like KR5."""
    return q if doc in workbooks else masked(q)


def planner_refs(rows, tallies, workbooks) -> dict[int, dict]:
    """Label the planner's copies only. Never offer a rowContext, field or page summary as a citation."""
    numbers, sources = {}, {}

    def label(ref):
        shown = dict(ref, q=masked_quote(ref["d"], ref["q"], workbooks))
        key = tuple(shown[k] for k in ("d", "p", "line", "endLine", "q"))
        index = numbers.setdefault(key, len(numbers) + 1)
        sources[index] = shown
        return dict(ref, cite=index)

    for entry in (*rows, *tallies):
        entry["refs"] = [label(ref) for ref in entry["refs"]]
        for key in ("src", "guide"):
            if entry.get(key):
                entry[key] = label(entry[key])
    return sources


def _masked_json(value, workbooks) -> str:
    """Mask before JSON escaping can separate a number from the currency following a line break."""
    def clean(node, source=False):
        if isinstance(node, dict):
            return {masked(k): masked_quote(node["d"], v, workbooks) if source and k == "q"
                    else clean(v, k in ("refs", "qtyRefs", "src", "guide")) for k, v in node.items()}
        if isinstance(node, list):
            return [clean(v, source) for v in node]
        return masked(node) if isinstance(node, str) else node

    return json.dumps(clean(value), ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def part(name: str, value, workbooks=()) -> dict:
    # form_layout emits only machine-generated metadata. A cell or range like KR5:KR15 is never a price.
    payload = (json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
               if name == "ARBETSBOK" else _masked_json(value, workbooks))
    return {"text": name + "\n" + payload}


def citations(value) -> frozenset[tuple]:
    """Only sources checked by evidence.resolve can be forwarded. Table cell keys are user data."""
    found = set()

    def collect(node):
        if isinstance(node, list):
            for item in node:
                collect(item)
        elif isinstance(node, dict):
            for name, child in node.items():
                if name in ("refs", "qtyRefs", "src", "guide"):
                    for ref in (child if isinstance(child, list) else [child]):
                        if ref:
                            found.add(tuple(ref[k] for k in ("d", "p", "line", "endLine", "q")))
                elif name not in ("cells", "pages"):
                    # Cell and section keys in these maps can themselves be named refs or src.
                    collect(child)

    collect(value)
    return frozenset(found)


def masked(text: str) -> str:
    return WORKBOOK_AMOUNT.sub(MASK, text)


def input_digest(request: dict, takes) -> str:
    """Bind the paid request to its original inputs. Current dependencies can later be different."""
    return hashlib.sha256(json.dumps([request, takes], sort_keys=True).encode()).hexdigest()


def verify_dispatches(run: Path) -> None:
    """Bind each saved answer to its ordered attempts, before reuse and again before publication.

    A cancelled invocation can leave starts, or even finished requests without a saved answer. They still
    count towards spend. No saved answer may claim a different worker's receipt or omit one of its retries.
    """
    starts, ends, groups = {}, {}, {}
    who = ("run", "run_id", "invocation", "step", "kind", "model", "retry")
    identity = (*who, "segment")
    history = run / "attempts.jsonl"
    try:
        if history.is_file():
            with history.open() as ledger:
                for line in ledger:
                    row = json.loads(line, object_pairs_hook=distinct_keys)
                    require(row["run"] == f"{run.parent.name}/{run.name}", "wrong attempt run")
                    require(row["run_id"] == run.name, "wrong attempt run ID")
                    if row["event"] == "experiment":
                        continue
                    key = row["id"]
                    if row["event"] == "start":
                        require(key and key not in starts, "duplicate attempt")
                        starts[key] = row
                        groups.setdefault(tuple(row[k] for k in who), []).append(key)
                        continue
                    require(all(row[k] == starts[key][k] for k in identity)
                            and row.get("inputs_sha256") == starts[key].get("inputs_sha256"), "mismatched attempt")
                    if row["event"] == "end":
                        require(key not in ends, "duplicate receipt")
                        ends[key] = row
                    else:
                        require(row["event"] == "wait" and key in ends, "unmatched wait")

        used = set()
        for path in sorted((run / "calls").glob("*.json")):
            call = load(path)
            ids = call["attempt_ids"]
            require(ids and ids == groups[tuple(call[k] for k in who)] and not used.intersection(ids),
                    "wrong attempt IDs")
            used.update(ids)
            require(call["kind"] == ROUTES.get(call["model"], "generate") and type(call["retry"]) is int
                    and call["retry"] >= 0, "wrong attempt route")
            digest = input_digest(call["request"], call["takes"])
            segment, paid = 1, []
            for key in ids:
                end = ends[key]
                require(end.get("inputs_sha256", digest) == digest, "wrong attempt inputs")
                require(end["segment"] == segment, "wrong attempt order")
                if end["status"] == 200:
                    paid.append(end)
                    segment += 1
            if end["status"] == 200:
                require(end.get("answer_sha256") == hashlib.sha256(call["answer"].encode()).hexdigest(),
                        "saved answer differs from receipt")
            require(len(paid) == call.get("segments", 1), "wrong segment count")
            if not path.name.endswith(".incomplete.json"):
                require(call["step"] == step_of(path.name) and call["finish"] == "STOP" and end["status"] == 200,
                        "wrong successful attempt")
            require(valid_usage(call["usage"]) and all(valid_usage(r.get("usage")) for r in paid)
                    and all(sum(r["usage"][k] for r in paid) == n for k, n in call["usage"].items()),
                    "wrong attempt usage")
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as error:
        raise Stop("record", f"invalid dispatch history: {error}") from None


def split_record(run: Path, step: str, marker: dict) -> dict:
    try:
        name = marker["file"]
        path = run / "calls" / name
        require(name == path.name and name.endswith(".incomplete.json")
                and hashlib.sha256(path.read_bytes()).hexdigest() == marker["sha256"], "wrong overflow digest")
        record = load(path)
        require(record["step"] == step and record["split"] and record["finish"] in ("CONTINUATION", "MAX_TOKENS"),
                "wrong overflow record")
        return record
    except (ValueError, KeyError, TypeError, OSError) as error:
        raise Stop("record", f"{step}: invalid split: {error}") from None


class Operations:
    def __init__(self, reader: Reader, lines: dict):
        self.reader, self.lines = reader, lines
        verify_dispatches(reader.run)
        self.corrections: dict[str, dict] = {}
        self.drawing_reviews: dict[Page, list] = {}
        self.dependencies: dict[str, list] = {}
        self.splits: dict[str, dict] = {}
        self.dropped: dict[str, list] = {}
        self.missing: dict[str, str] = {}
        self.failed: BaseException | None = None
        self.lists: tuple = ()
        self.decisions: set[str] = set()
        self.workbooks = {f["id"]: f for f in reader.intake["files"] if f["kind"] == "xlsx"}

    def stop(self, error: BaseException) -> None:
        with self.reader.lock:
            gateway = self.reader.gateway
            if self.failed is None or isinstance(self.failed, SiblingStopped):
                self.failed = error
            if gateway:
                gateway.stopped.set()

    def gateway(self) -> Gateway:
        r = self.reader
        with r.lock:
            if self.failed:
                raise self.failed
            assert r.direct
            if not r.gateway:
                r.gateway = Gateway(r.run, r.files, r.direct)
            return r.gateway

    def ask(self, step: str, model: str, body: dict) -> dict:
        """The question and row IDs in the request are part of the cache key."""
        kind, _, number = step.rpartition("-")
        base = {"decision-price": 2_000_000, "decision-pair": 3_000_000}[kind]
        with self.reader.lock:
            self.decisions.add(step)
        body = {**body, "text": _masked_json(json.loads(body["text"]), self.workbooks)}
        return self.operation(base + int(number), step, model, body, self.lists, lambda a: decision(body, a))

    def generate(self, index: int, step: str, task: str, head: str, instruction: str, pages: frozenset[Page],
                 extra: list, takes: tuple, validate: Callable[[dict], None], *, reused: frozenset[tuple] = frozenset(),
                 selections: dict[int, dict] | None = None,
                 correct: Callable[[dict], dict | None] | None = None,
                 table: list[tuple[str, dict]] | None = None,
                 section: str | None = None, limit: int = OUT, split: bool = False) -> dict:
        r = self.reader
        spec = evidence.SCHEMAS[task]
        stored = load(r.found[step])["request"] if r.stored and step in r.found else None
        if stored and stored["generationConfig"]["responseSchema"] != spec:
            raise Stop("record", f"{step}: mismatched response schema")
        rules = evidence.SOURCE_RULES if selections is None else evidence.CELL_RULES
        parts = [{"text": head + "\n" + rules}]
        if not r.stored:
            parts.extend(r.chosen(pages))
        # A checked reference can contain the printed amount again. Mask it before forwarding the text.
        forwarded = frozenset((*where, masked_quote(where[0], q, self.workbooks)) for *where, q in reused)
        parts.extend(extra)
        parts.append({"text": instruction})
        request = {"contents": [{"role": "user", "parts": parts}],
                   "generationConfig": {"responseMimeType": "application/json", "responseSchema": spec,
                                        "maxOutputTokens": limit, "thinkingConfig": {"thinkingLevel": THINKING}}}
        # A stored number must still identify the same source.
        if selections is not None and stored and stored["contents"][0]["parts"][1:-1] != extra:
            raise Stop("record", f"{step}: planner inputs changed")

        def checked(answer):
            # Resolve form slots first so the failed attempt retains every missing or unverifiable source,
            # even if a required refs property is absent. Validate the original answer before accepting it.
            if task != "form":
                shape(answer, spec)
            if task in ("drawing", "extract_fast"):
                answer = fast_extract.expand(task, answer)
                fast_extract.restore_markers(answer, self.lines, pages, self.workbooks)
            result, dropped = evidence.resolve(answer, self.lines, pages, step, reused=forwarded, selections=selections,
                                               redacted=frozenset(self.workbooks))
            if task == "frame" and any(d["ref"] is not None for d in dropped):
                raise evidence.ChangedCitation(dropped)
            with r.lock:
                self.dropped[step] = dropped
            if task == "form":
                shape(answer, spec)
                # The first ref names the row, the second the column. Losing the first cannot promote the second.
                if not all(len(raw["refs"]) == len(field["refs"]) > 0
                           and (not raw["answer"] or len(raw["answer"]["refs"]) == len(field["answer"]["refs"]) > 0)
                           for raw, field in zip(answer["form"], result["form"], strict=True)):
                    error = UnverifiedForm if extra else ValueError
                    raise error("missing or unverified form label or answer")
            # Only the checked copy can change. Keep the provider reply intact for replay, including failed attempts.
            change = correct(result) if correct else None
            validate(result)
            if table and not any(p["form"] for p in result["sidor"]):
                # Never replace a failed citation. A rejection on another row cannot erase this one's context.
                for raw, row in zip(answer["krav"], result["krav"], strict=True):
                    if len(raw["refs"]) == len(row["refs"]) and (context := fast_extract.row_context(row, table)):
                        row["rowContext"] = context
            if change:
                with r.lock:
                    self.corrections[step] = change
            return result

        return self.operation(index, step, MODEL, request, takes, checked, section, split)

    def operation(self, index: int, step: str, model: str, request: dict, takes: tuple, check: Callable[[dict], dict],
                  section: str | None = None, split: bool = False) -> dict:
        r = self.reader
        old = r.found.get(step)
        record = load(old) if old else None
        path = r.run / "calls" / f"{index:07d}-{step}.json"
        marker = r.run / "splits" / f"{step}.json"
        if split and not record and marker.is_file():
            committed = load(marker)
            previous = split_record(r.run, step, committed)
            if r.stored or (previous["request"] == request and previous["model"] == model):
                with r.lock:
                    self.splits[step] = committed
                raise Split
        if r.stored and not record:
            missing = load(r.run / "report.json")["integrated"].get("missing", {})
            if step in missing:
                with r.lock:
                    self.missing[step] = missing[step]
                return {}
        with r.lock:
            self.dependencies[step] = list(takes)
        same = record and record["request"] == request and record["model"] == model
        if r.stored or same:
            if not record or not old:
                raise Stop("record", f"step {step} has no record to give its answer")
            if record["step"] != step or record["finish"] != "STOP" or record["model"] != model:
                raise Stop("record", f"{step}: mismatched record")
            with r.lock:
                r.used.add(old)
            try:
                answer = check(json.loads(record["answer"], object_pairs_hook=distinct_keys))
                if "prior_form" in record:
                    prior = (load(p) for p in old.parent.glob(f"*-{step}.*incomplete.json"))
                    answer["prior_form"] = prior_form(record, prior)
                return answer
            except (ValueError, KeyError, TypeError, OverflowError) as error:
                raise Stop("record", f"{step}: invalid stored answer") from error

        # The app shows a single step for the hundreds of advice operations. The ledger records every attempt.
        label = {"section": section} if section else {}
        context = nullcontext({}) if model in ROUTES else step_events(r.run, step, **label)
        try:
            with context as end:
                try:
                    answer = self.live(path, old, step, model, request, takes, check, split)
                except Split:
                    end["split"] = True
                    answer = {"krav": []}
                end["found"] = {k: len(v) for k, v in answer.items() if isinstance(v, list)}
                if step in self.dropped:
                    end["found"]["dropped"] = len(self.dropped[step])
        except BaseException as error:
            self.stop(error)
            raise
        if end.get("split"):
            with r.lock:
                del self.dependencies[step]
            raise Split
        return answer

    def live(self, path: Path, old: Path | None, step: str, model: str, request: dict, takes: tuple,
             check: Callable[[dict], dict], split: bool) -> dict:
        """The checked answer, of two at most, or more where a reading was put back after our check refused them. The
        plan, a section or the conflicts whose two answers our own check refused have none: the reading goes on without
        it, and missing holds the check's words."""
        r, gateway = self.reader, self.gateway()
        bad = path.with_suffix(".incomplete.json")

        def keep(record: dict) -> Path:
            # Never move an overflow record out from under a completed split.
            target = path.with_suffix(f".{time.time_ns()}.incomplete.json") if bad.exists() else bad
            with r.lock:
                if dropped := self.dropped.pop(step, None):
                    record["dropped"] = dropped
            save(target, record)
            return target

        digest = input_digest(request, takes)
        first_form = None
        refused = 0
        last = 1 + gateway.direct.extra.get(step, 0)
        for attempt in range(last + 1):
            trace = gateway.begin(attempt, digest)
            trace.update(kind=ROUTES.get(model, "generate"), takes=list(takes))
            # Use the same instant for both fields, even if a worker pauses while formatting it.
            t0 = datetime.now(UTC)
            started = t0.isoformat()
            try:
                if model in ROUTES:
                    with r.lock:
                        r.live += 1
                    raw = gateway.post(request, step, model)
                    record = {"step": step, "model": model, "started": started,
                              "seconds": round((datetime.now(UTC) - t0).total_seconds(), 4), "request": request,
                              "answer": json.dumps(raw), "usage": raw.get("usage"), "finish": "STOP"}
                else:
                    record, raw = r.answer(gateway, step, request, model)
            except Stop as stopped:
                if stopped.partial:
                    keep({**stopped.partial, **trace, "interrupted": stopped.reason, "split": False})
                raise
            else:
                record.update(trace)
                cut = record["finish"] in ("MAX_TOKENS", "CONTINUATION")
                try:
                    if not isinstance(raw, dict):
                        raise ValueError("incomplete response")
                    answer = check(raw)
                except (ValueError, KeyError, TypeError, OverflowError) as error:
                    divide = cut and split
                    if isinstance(error, evidence.ChangedCitation):
                        record["dropped"] = error.dropped
                    record.update(split=divide, invalid=str(error))
                    kept = keep(record)
                    if isinstance(error, UnverifiedForm) and record.get("dropped"):
                        first_form = record
                    if divide:
                        self.commit_split(step, kept, old)
                        raise Split from None
                    refused += record["finish"].startswith("STOP")
                    if refused == 2 and (step in ("frame", "reconcile") or step.startswith("posts-")):
                        with r.lock:
                            self.missing[step] = str(error)
                            del self.dependencies[step]
                        return {}
                    if attempt == last or not record["finish"].startswith("STOP"):
                        raise Stop("cut" if cut else "incomplete", f"{step}: {error}, raw reply in {kept}") from None
                else:
                    if first_form:
                        record["prior_form"] = first_form["attempt_ids"]
                        answer["prior_form"] = prior_form(record, [first_form])
                    if old:
                        r.put_aside(old)
                    save(path, record)
                    (r.run / "splits" / f"{step}.json").unlink(missing_ok=True)
                    with r.lock:
                        r.used.add(path)
                    return answer
            gateway.waits(step, "retry", f"{step}: invalid reply, asking once more")
            gateway.ledger("wait", step=step, reason="invalid", seconds=0)
        raise AssertionError("unreachable")

    def commit_split(self, step: str, kept: Path, old: Path | None) -> None:
        marker = {"file": kept.name, "sha256": hashlib.sha256(kept.read_bytes()).hexdigest()}
        save(self.reader.run / "splits" / f"{step}.json", marker)
        if old:
            self.reader.put_aside(old)
        with self.reader.lock:
            self.splits[step] = marker

    def provenance(self) -> dict:
        """Current dependencies can change while the paid request and its original inputs remain identical."""
        r = self.reader
        verify_dispatches(r.run)
        if set(self.dependencies) != {step_of(p.name) for p in r.used} or any(
                not set(steps) <= self.dependencies.keys() for steps in self.dependencies.values()):
            raise Stop("record", "unresolved dependencies")
        manifest = {"dependencies": dict(sorted(self.dependencies.items())),
                    "splits": dict(sorted(self.splits.items())), "corrections": dict(sorted(self.corrections.items()))}
        if self.missing:
            manifest["missing"] = dict(sorted(self.missing.items()))
        if r.stored:
            audit = load(r.run / "report.json")["integrated"]
            if any(audit.get(k) != v for k, v in manifest.items()):
                raise Stop("record", "changed dependency or split history or local corrections")
        else:
            for path in (r.run / "splits").glob("*.json"):
                if path.stem not in self.splits:
                    path.unlink()
        return manifest
