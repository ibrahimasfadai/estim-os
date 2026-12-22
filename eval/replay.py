"""Reconstruct the reading from saved requests and verify the delivered result and timing."""
import hashlib
import json
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from importlib import import_module

from eval.scorecard import (
    NEAR_LIMIT,
    fast_generation,
    operation,
    quality_reading,
    read_record,
    repeats,
    strict_json,
    token_row,
)
from eval.sources import (
    BAD_DATA,
    checked_ref,
    encoded,
    list_order,
    load,
    measure_number,
    missing_slots,
    numeric,
    references,
    stage,
    timestamp,
)
from pipeline.integrated import align_sections
from pipeline.read import Choice, spans, tender_parts


def coverage(intake, bundle, answers, audit, out):
    expected = Counter((f["id"], p["p"]) for f in intake["files"] for p in f["pages"])
    outcomes = [dict(p, step=step) for step, a in answers.items() for p in a.get("sidor", [])]
    seen = Counter((p["d"], p["p"]) for p in outcomes)
    pages = [(d["id"], i, p) for d in bundle["docs"] for i, p in enumerate(d["pages"], 1)]
    delivered = Counter((d, i) for d, i, _ in pages)
    summaries = sum(bool(p.get("summary", "").strip()) for _, _, p in pages)
    out["pages"] = {"input": expected.total(), "outcomes": seen.total(), "missing": (expected - seen).total(),
                    "extra": (seen - expected).total(), "final": len(pages), "summaries": summaries}
    out["checks"]["page_coverage"] = (
        len(expected) == expected.total() > 0 and expected == seen == delivered
                              and summaries == len(pages) and all(type(p.get("bild")) is bool
                                                                  and type(p.get("form")) is bool for p in outcomes))
    out["checks"]["pages"] = out["checks"]["page_coverage"] and len(expected) == 402
    summaries_by_page = Counter((d["id"], p["p"], p["summary"]) for a in answers.values()
                                for d in a.get("docs", []) for p in d["pages"])
    out["checks"]["summaries"] = (summaries_by_page == Counter((d, i, p["summary"]) for d, i, p in pages)
                                  and all(p["summary"].strip() for p in outcomes))
    out["checks"]["page_assignments"] = (Counter(json.dumps(p, sort_keys=True) for p in outcomes) ==
                                         Counter(json.dumps(p, sort_keys=True) for p in audit["pages"]))
    out["closing"] = {k: len(bundle[k]) for k in ("flags", "checklist", "products")}
    out["closing"]["counts"] = sum(len(t["rows"]) for t in bundle["tables"] if t.get("id") == "counts")
    out["checks"]["closing"] = all(out["closing"].values())
    out["closing"]["internal_flags"] = sum(f.get("internal") is True for f in bundle["flags"])
    return sorted((f.get("id", ""), f["sha256"], len(f["pages"])) for f in intake["files"])


def timing(events, ledger, meta, report, obs, scan, out, calls, incomplete, bundle):
    """The precise ledger is inside the server clock. Event timestamps are truncated to whole seconds."""
    def interval(step):
        pair = [e for e in events if e["step"] == step]
        if [e["event"] for e in pair] == ["start", "end"] and timestamp(pair[0]) <= timestamp(pair[1]):
            return timestamp(pair[1]) - timestamp(pair[0])
        return None

    wall = measure_number(report["wall_seconds"]) if "wall_seconds" in report else None
    times = out["timing"] = {"server_s": interval("run"), "report_wall_s": wall,
                             "intake_s": interval("intake"), "check_s": interval("check"),
                             "target_s": 900 if scan else 600, "upload_s": None,
                             "to_preview_s": None, "to_open_s": None}
    checks = out["checks"]
    checks["server_timing"] = checks["upload_to_open"] = checks["preview_observed"] = None
    if times["server_s"] is not None and times["server_s"] > times["target_s"]:
        checks["upload_to_open"] = False
    if (not ledger or not meta.get("invocations") or not events or wall is None
            or any(times[k] is None for k in ("server_s", "intake_s", "check_s", "report_wall_s"))):
        return
    inv = meta["invocations"][0]
    start = timestamp({"at": inv["started"]})
    first, last = timestamp(events[0]), timestamp(events[-1])
    bounds = [timestamp(e) for e in events if e["step"] in ("run", "intake", "check")]
    before, after = timestamp(ledger[0]), timestamp(ledger[-1])
    # Generation steps emit their own events. The asynchronous advice helper shares one progress event.
    attempts_by_step, intervals = defaultdict(list), defaultdict(list)
    for r in ledger:
        if r.get("kind") == "generate":
            attempts_by_step[r["step"]].append(timestamp(r))
    for e in events:
        if stage(e["step"]) in OUTPUT and e["event"] != "wait":
            intervals[e["step"]].append(e)
    step_times = (intervals.keys() == attempts_by_step.keys() and all(
        [e["event"] for e in pair] == ["start", "end"]
        and timestamp(pair[0]) <= min(attempts_by_step[step]) <= max(attempts_by_step[step]) < timestamp(pair[1]) + 1
        and timestamp(pair[0]) <= timestamp(pair[1]) for step, pair in intervals.items()))
    for call in [*calls.values(), *incomplete]:
        if call["kind"] == "generate" and step_times:
            begin, end = intervals[call["step"]]
            started = timestamp({"at": call["started"]})
            step_times = (timestamp(begin) <= started and
                          started + measure_number(call["seconds"]) < timestamp(end) + 1.001)
    checks["server_timing"] = (
        step_times and events[0]["step"] == events[-1]["step"] == "run" and bounds == sorted(bounds)
        and all(first <= timestamp(e) <= last for e in events)
        and first <= start <= bounds[1] and wall == inv["seconds"]
        and bounds[2] <= before <= after < bounds[3] + 1 and bounds[4] <= start + wall + 1.06
        and after <= start + wall + 1.06 and start + wall <= last + 1.06
        and all(before <= timestamp(r) <= after for r in ledger))
    if not obs:
        return
    keys = ("upload_started", "upload_finished", "result_opened")
    upload, uploaded, opened = (timestamp({"at": obs[k]}) for k in keys)
    if not (upload <= uploaded <= first + 1 and uploaded <= before and max(last, after, start + wall - 0.06) <= opened):
        raise ValueError("inconsistent observation")
    times.update(upload_s=uploaded - upload, to_open_s=opened - upload)
    if obs.get("preview_opened"):
        preview = timestamp({"at": obs["preview_opened"]})
        # The writer publishes a group only when all its split children have returned. Empty,
        # unsourced and retried answers cannot make a source-linked preview available earlier.
        ends = {r["id"]: timestamp(r) for r in ledger if r["event"] == "end" and r["status"] == 200}
        ready = defaultdict(float)
        for step, call in calls.items():
            if stage(step) == "list":
                batch = step.split("-")[1]
                ready[batch] = max(ready[batch], ends[call["attempt_ids"][-1]],
                                   timestamp({"at": call["started"]}) + call["seconds"] - 0.001)
        origins = report["integrated"]["origins"]
        useful = [ready[origins[row["id"]]["step"].split("-")[1]] for row in bundle["krav"] if row["refs"]]
        if not useful or not 0 < min(useful) <= preview <= opened:
            raise ValueError("inconsistent preview")
        checks["preview_observed"] = True
        times["to_preview_s"] = preview - upload
        times["preview_within_120s"] = preview - upload <= 120
    if checks["finished"] and checks["server_timing"] and checks.get("causal_order"):
        checks["upload_to_open"] = opened - upload <= times["target_s"]


OUTPUT = {"list": ("krav", "sidor", "docs", "tallies"), "form": ("form",),
          "frame": ("meta", "overview", "sections", "tables", "crew", "fill", "outline", "aside", "pages"),
          "posts": ("posts", "products", "tallies"), "review": ("flags", "checklist"),
          "reconcile": ("flags", "checklist", "products", "tallies")}


def structured(step, record, answer=None, *, quality=False):
    group = stage(step)
    if answer is None:
        answer = strict_json(record["answer"])
    schema = record["request"]["generationConfig"]["responseSchema"]
    required = set(OUTPUT[group])
    allowed = required | ({"noForm"} if group == "form" else set())
    if quality and group == "frame":
        allowed.add("tallyPlan")
    if quality and group == "review":
        allowed.add("tallyReview")
    if (not schema or not required <= set(schema["required"]) <= answer.keys() <= schema["properties"].keys() <= allowed
            or (group == "form" and bool(answer["form"]) == ("noForm" in answer))
            or any(not isinstance(answer[k], dict if k in ("meta", "overview", "crew", "pages") else list)
                   for k in required)
            or any(not v for k, v in answer.items() if k in ("sidor", "sections", "outline", "posts"))):
        raise ValueError("missing stage output")
    return answer


def read_calls(run, names, out, fast_intake=None, *, quality=False):
    calls, answers, configs, seen = {}, {}, {}, set()
    copied = near = questions = 0
    for i, name in enumerate(names, 1):
        try:
            record = read_record(run, name, seen)
            step, op = record["step"], operation(record)
            row = token_row(record)
            if ("invalid" in record or not record["kind"] or record["finish"] != "STOP" or not record["model"]
                    or op != (stage(step) if stage(step) in ("embed", "decision") else "generate")):
                raise ValueError
            if op == "generate":
                config = record["request"]["generationConfig"]
                task, answer = (fast_generation(record, fast_intake, quality=quality)
                                if fast_intake is not None else (stage(step), None))
                answers[step] = structured(step, record, answer, quality=quality)
                near += row["output"] > NEAR_LIMIT * row["limit"]
                copied += bool(repeats(record))
                value = (record["model"], json.dumps(config, sort_keys=True))
                if configs.setdefault(task, value) != value:
                    raise ValueError
            elif op == "decision":
                questions += len(record["request"]["questions"])
            calls[step] = record
        except (*BAD_DATA, ImportError):
            out["gaps"].append(f"unsupported or invalid integrated record {i}")
    paths = sorted((run / "calls").glob("*.incomplete.json"))
    incomplete, splits = [], {}
    for path in paths:
        try:
            record = load(path)
            prefix, _, suffix = path.name.removesuffix(".incomplete.json").partition("-")
            if not prefix.isdecimal() or not (suffix == record["step"] or (
                    suffix.rpartition(".")[0] == record["step"] and suffix.rpartition(".")[2].isdecimal())):
                raise ValueError
            if record.get("split"):
                if record["step"] in splits:
                    raise ValueError
                splits[record["step"]] = {"file": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
            incomplete.append(record)
        except BAD_DATA:
            out["gaps"].append("invalid incomplete answer")
    kinds = Counter(stage(s) for s in calls)
    out["records"] = {"by_stage": kinds, "questions": questions, "examples_copied": copied,
                      "near_limit": near, "incomplete": len(paths)}
    frame = deepcopy(answers.get("frame", {}))
    if quality and frame:
        align_sections(frame)
    # A list, so that two sections whose names become the same still need two answers.
    sections = sorted("posts-" + s["k"] for s in frame.get("sections", []))
    out["checks"]["stage_coverage"] = (
        {"list", "frame", "posts", "review"} <= kinds.keys() and bool(sections)
        and "frame" in calls and "review" in calls and kinds["frame"] == kinds["review"] == 1
        and sections == sorted(s for s in calls if stage(s) == "posts")
        and not copied and not near and len(calls) == len(names))
    advice = {"form", "decision"}
    if fast_intake is None:
        advice.add("embed")
    else:
        out["checks"]["stage_coverage"] &= not kinds["embed"]
    out["checks"]["integrated_calls"] = out["checks"]["stage_coverage"] and advice <= kinds.keys()
    return calls, answers, configs, incomplete, splits


def split_evidence(calls, splits, markers, audit):
    """Match both committed indices to the actual retained bytes. Never open a path from the report."""
    if markers != splits or audit.get("splits", None if "closing" in audit else {}) != splits:
        return False
    steps = calls.keys() | splits.keys()
    for step in splits:
        if step in calls or stage(step) != "list" or not {step + "-a", step + "-b"} <= steps:
            return False
    return all(step.rpartition("-")[0] in splits for step in steps
               if stage(step) == "list" and step.rpartition("-")[2] in ("a", "b"))


def dependencies(calls, audit, barriers=None):
    """Every fresh answer must have been requested with the current inputs, including split children."""
    graph = audit.get("dependencies")
    if "dependencies" not in audit and "splits" not in audit and "closing" not in audit:
        graph = {step: c["takes"] for step, c in calls.items()}
    if graph is None or graph.keys() != calls.keys():
        return False
    groups = defaultdict(set)
    for step in calls:
        groups[stage(step)].add(step)
    lists = groups["list"]
    forms = {f["step"]: f["doc"] for f in audit["forms"]}
    if barriers is not None:
        if ("dependencies" not in audit or groups["embed"] or forms != {s: doc for s, (doc, _) in barriers.items()}
                or forms.keys() != groups["form"]):
            return False
        ordered = list_order(lists)
        if (any(graph[s] != ordered for s in groups["decision"])
                or graph.get("frame") != [*ordered, *sorted(groups["decision"])]):
            return False
    for step, inputs in graph.items():
        if not isinstance(inputs, list) or inputs != calls[step]["takes"] or len(inputs) != len(set(inputs)):
            return False
        match stage(step):
            case "list":
                expected = set()
            case "embed":
                if len(inputs) != 1 or inputs[0] not in lists:
                    return False
                continue
            case "decision":
                expected = lists | groups["embed"] if step.startswith("decision-pair-") else lists
            case "form":
                expected = {p["step"] for p in audit["pages"] if p["form"] and p["d"] == forms[step]}
            case "frame":
                expected = lists | groups["decision"]
            case "review" | "posts":
                expected = lists | {"frame"}
            case "reconcile":
                expected = groups["posts"] | {"frame", "review"}
            case _:
                return False
        if not set(inputs) == expected <= calls.keys():
            return False
    return True


def page_parts(run, numbered, pages):
    """Reconstruct tender text and ordered attachments from intake and the retained cuts."""
    parts, _ = tender_parts(numbered, run, Choice(pages, frozenset()), keep=False)
    for doc in numbered["files"]:
        if doc["kind"] not in ("pdf", "image"):
            continue
        key = doc["id"]
        selected = [p["p"] for p in doc["pages"] if (key, p["p"]) in pages]
        if not selected:
            continue
        if not key.isalnum():
            raise ValueError("invalid document id")
        pdf = doc["kind"] == "pdf"
        sha, label = doc["sha256"], f"{key} | {doc['name']}"
        if not pdf:
            sha = hashlib.sha256((run / "b/pages" / f"{key}-1.webp").read_bytes()).hexdigest()
        elif len(selected) != len(doc["pages"]):
            suffix = hashlib.sha256(f"{sha} {selected}".encode()).hexdigest()[:16]
            sha = hashlib.sha256((run / "cuts" / f"{key}-{suffix}.pdf").read_bytes()).hexdigest()
            label += f" | sidorna {spans(selected)} av {len(doc['pages'])}"
        parts.append({"text": f"[bifogad {'PDF' if pdf else 'bild'}: {label}]"})
        parts.append({"inline_data": {"mime_type": "application/pdf" if pdf else "image/webp", "sha256": sha}})
    return parts


def retry_sources(ops, rejected, validate):
    """Replay the failed structured answer through its own checked scope, before the retained answer."""
    step = rejected["step"]
    finish = rejected["finish"]
    if not finish.startswith("STOP") or rejected["kind"] != "generate":
        return []
    try:
        raw = strict_json(rejected["answer"])
    except ValueError:
        # A failed JSON parse has no structured source slots. Check the writer's
        # designation against the answer so relabeling a valid object cannot hide drops.
        return [] if finish.endswith("is not JSON") else None
    if finish != "STOP":
        return None
    if not isinstance(raw, dict):
        return []
    try:
        checked = validate(raw)
        if stage(step) == "form" and checked.get("questions"):
            # The old writer rejected the first missing cell after verifying every source. Keep that
            # rejection in its own attempt, even though today's reader can account for those controls.
            first = checked["questions"][0]["position"]
            if rejected.get("invalid") == f"workbook field {first} needs an editable cell in worksheet!A1 format":
                return ops.dropped.pop(step)
    except (ValueError, KeyError, TypeError, OverflowError) as error:
        # A changed forwarded quote raises before normal resolution returns. Older writers
        # lost the inventory here. A missing inventory with citations cannot prove zero failures.
        discarded = getattr(error, "dropped", ops.dropped.pop(step, None))
        if discarded is not None:
            return discarded
        if not any(True for _ in references(raw)) and not any(
                missing_slots(k, v, ops.lines) for k, v in raw.items()):
            return []
    return None


def replay_inputs(run, intake, boxes, calls, incomplete, proof):
    """Use the writer's actual request builder in stored mode without global hooks or transport."""
    integrated = import_module("pipeline.integrated")
    operations = import_module("pipeline.operations")
    settings = load(run / "run.json")["settings"]
    quality = quality_reading(settings)
    reader = integrated.Reader(run, intake, settings["model"], settings["thinking"],
                               stored=True, integrated=settings["integrated"])
    retained = {**calls, **{c["step"]: c for c in incomplete if c.get("split")}}
    rejected = {c["step"]: c for c in incomplete if not c.get("split")}
    pages_by_step, matches, drops = {}, {}, {}
    tallies, checked_posts = {}, {}

    class Audit(operations.Operations):
        def generate(self, index, step, task, head, instruction, pages, *args, **kwargs):
            pages_by_step[step] = pages
            return super().generate(index, step, task, head, instruction, pages, *args, **kwargs)

        def operation(self, index, step, model, request, takes, check, *args, **kwargs):
            # Stored replay omits tender parts. Restore them in their exact position. Everything
            # downstream, including masked advice, RAM, KALKYL and KONFLIKTER, comes from the writer.
            if step in pages_by_step:
                parts = request["contents"][0]["parts"]
                parts[1:1] = page_parts(run, reader.intake, pages_by_step[step])
            call = retained[step]
            matches[step] = (call["model"] == model and list(takes) == call["takes"]
                             and encoded(request) == encoded(call["request"]))
            if step in rejected:
                drops[step] = retry_sources(self, rejected[step], check)
            answer = super().operation(index, step, model, request, takes, check, *args, **kwargs)
            if quality and stage(step) in ("list", "posts"):
                tallies[step] = deepcopy(answer["tallies"])
                checked_posts.update({p["nr"]: deepcopy(p) for p in answer.get("posts", [])})
            return answer

    ops = Audit(reader, boxes)
    reader.intake = integrated.numbered_intake(intake, boxes, False, quality=quality)
    with ThreadPoolExecutor(integrated.CONCURRENT) as pool:
        draft = integrated.run_groups(ops, settings["integrated"], pool, None)
    proof["scope"] = matches.keys() == retained.keys() and all(matches.values())
    proof["retry_sources"] = drops
    if quality:
        proof["tallies"], proof["pages"] = tallies, pages_by_step
        proof["checked_posts"] = checked_posts
        original = strict_json(calls["frame"]["answer"])["tables"]
        proof["observation_refs"] = sum(1 for _ in references(draft["tables"][len(original):]))
    proof["closing_flags"] = len(draft["flags"])
    proof["checkbox_refs"] = sum(len(f.get("questions", [])) for f in draft["_audit"]["forms"])


def producer_matches(run, bundle, report, intake, boxes, calls, incomplete, proof):
    """Check all six offline artifacts and also the request bodies omitted by the ordinary stored replay."""
    producer = import_module("pipeline.run")
    files = producer.rebuild(run)
    checked = proof["checked"] = strict_json(files.pop("bundle.json").decode())
    expected = strict_json(files.pop("report.json").decode())
    # Older integrated writers omitted empty retry information and the dependency index. Accept
    # either representation only where the corresponding records prove the entire extension.
    audit = report["integrated"]
    old = expected["integrated"]
    proof["assumptions"] = old.get("closing", {}).get("assumptions", [])
    if "asked_again" not in expected and report.get("asked_again") == []:
        expected["asked_again"] = []
    if "dependencies" not in old and "dependencies" in audit:
        old["dependencies"] = {step: c["takes"] for step, c in calls.items()}
    if "failed_dropped" not in old and audit.get("failed_dropped") == []:
        old["failed_dropped"] = []
    replay_inputs(run, intake, boxes, calls, incomplete, proof)
    sidecars = ("b/labels.json", "b/overlaps.json", "b/guides.json", "b/files.json")
    return (proof["scope"] and encoded(checked) == encoded(bundle) and encoded(expected) == encoded(report)
            and files == {name: (run / name).read_bytes() for name in sidecars})


def fast_inputs(calls, answers, advice, boxes, workbooks, pairs, *, quality=False, extras=None, intake=None, final=()):
    """Recreate the checked, still masked evidence available before planning or final source restoration."""
    from pipeline import evidence, operations

    rows, tallies, pages = [], [], []
    for step in list_order(answers):
        answer = answers[step]
        allowed = frozenset((p["d"], p["p"]) for p in answer["sidor"])
        reused = operations.citations({"refs": [extras[step]]}) if extras and step in extras else frozenset()
        options: dict = {"quality": True} if quality else {}
        checked, _ = evidence.resolve(answer, boxes, allowed, step, reused=reused, redacted=frozenset(workbooks),
                                      **options)
        table = []
        if quality and intake and not any(p["form"] for p in checked["sidor"]):
            from pipeline import fast_extract
            table = fast_extract.table_rows(tuple(sorted(allowed)), intake, boxes)
        for raw, row in zip(answer["krav"], checked["krav"], strict=True):
            rows.append({"id": f"K{len(rows) + 1}", "cat": row["cat"], "text": operations.masked(row["text"]),
                         "refs": row["refs"]})
            if table and len(raw["refs"]) == len(row["refs"]) and (ref := fast_extract.row_context(rows[-1], table)):
                # Extra context must be a complete, exact span. Keep it out of the model's source totals.
                if ref["d"] in workbooks or checked_ref(ref, boxes, allowed) != ref:
                    return False
                rows[-1]["rowContext"] = ref
        tallies.extend(checked["tallies"])
        pages.extend(checked["sidor"])

    if quality and (encoded([(r["id"], r["rowContext"]) for r in final if "rowContext" in r])
                    != encoded([(r["id"], r["rowContext"]) for r in rows if "rowContext" in r])):
        return False
    # Stored replay below checks the grouped question text, evidence, parameters and answers. Also require
    # exactly the independently recomputed candidates, including pairs with a low returned probability.
    decisions = import_module("pipeline.decisions")
    if pairs != set(decisions.fast_pairs(rows)):
        return False
    parts = calls["frame"]["request"]["contents"][0]["parts"]
    if quality:
        from pipeline import measurements
        tallies = [dict(t, index=i) for i, t in enumerate(measurements.fields(tallies, intake, boxes), 1)]
        if calls["frame"]["request"]["generationConfig"]["responseSchema"] == evidence.schema("frame", quality=True):
            operations.planner_refs(rows, tallies, workbooks)
    expected = [("KRAV", rows), ("RÅD", advice), ("ANTAL", tallies), ("SIDOR", pages)]
    if len(parts) != len(expected) + 2 or any(p.keys() != {"text"} for p in parts):
        return False
    forwarded = []
    for (name, value), part in zip(expected, parts[1:-1], strict=True):
        tag, _, payload = part["text"].partition("\n")
        sent = strict_json(payload)
        masked = operations.part(name, value, workbooks)["text"].partition("\n")[2]
        if tag != name or encoded(sent) != encoded(strict_json(masked)):
            return False
        if name in ("KRAV", "ANTAL"):
            forwarded.append(sent)
    return operations.citations(answers["frame"]) <= operations.citations(forwarded)


def requests_match(calls, answers, bundle, audit, *, fast=False, boxes=None, workbooks=(), quality=False, extras=None,
                   intake=None):
    """A complete set of stage names is insufficient if the requests omit pages or price unrelated IDs."""
    for step, answer in answers.items():
        if stage(step) == "list":
            parts = calls[step]["request"]["contents"][0]["parts"]
            if len(parts) < 2:
                return False
            text = parts[1]["text"].splitlines()
            if not text or text[0] != "FÖRFRÅGNINGSUNDERLAG":
                return False
            pages = Counter((p["d"], p["p"]) for p in answer["sidor"])
            if pages != Counter((d["id"], p["p"]) for d in answer["docs"] for p in d["pages"]):
                return False
            markers = Counter(line for line in text if line.startswith("--- ") and line.endswith(" ---"))
            if len(pages) != markers.total() or any(
                    markers[f"--- {d} sida {p} ---"] + markers[f"--- {d} sida {p} (ritning) ---"] != 1
                    for d, p in pages):
                return False
    ids = {row["id"] for row in bundle["krav"]}
    prices, pairs = {}, set()
    for step, call in calls.items():
        if stage(step) != "decision":
            continue
        probs = strict_json(call["answer"])["probabilities"]
        for key in call["request"]["questions"]:
            if step.startswith("decision-price-") and key in ids and key not in prices:
                prices[key] = round(probs[key], 3)
            elif step.startswith("decision-pair-"):
                a, _, b = key.partition("_")
                if a == b or a not in ids or b not in ids or (a, b) in pairs or (b, a) in pairs:
                    return False
                pairs.add((a, b))
            else:
                return False
    advice = audit["advice"]
    embeds = any(stage(s) == "embed" for s in calls)
    if fast and (embeds or not fast_inputs(calls, answers, advice, boxes, workbooks, pairs,
                                         quality=quality, extras=extras, intake=intake, final=bundle["krav"])):
        return False
    return (len(ids) == len(bundle["krav"]) and ids == prices.keys() and prices == advice["priceProbability"]
            and len(pairs) == advice["pairsChecked"] and (fast or not ids or embeds)
            and {s for s in calls if stage(s) == "reconcile"} == ({"reconcile"} if audit["conflicts"] else set()))


def delivered(bundle, answers, report, boxes, redacted, checks, proof, *, quality=False):
    """Match complete multisets back to the checked answers. Equal counts or valid locations alone do not suffice."""
    drops = Counter((d["item"], d["kind"], encoded(d["ref"])) for d in report["dropped"] if d["ref"] is not None)
    raw = defaultdict(Counter)
    levels = {}
    checked = proof.get("checked", {})
    quantity_refs = {p["nr"]: p["qtyRefs"] for p in checked.get("posts", []) if p.get("qtyRefs")}
    # A cropped drawing label remains a checked occurrence, but the writer marks it as
    # ineligible for counting. Restore that annotation only for independently rebuilt sources.
    partial = {encoded({k: v for k, v in r.items() if k != "partialLabel"})
               for kind in ("posts", "products", "tables") for r in references(checked.get(kind, []))
               if r.get("partialLabel")}

    def source(step, kind, ref):
        key = (step, kind, encoded(ref))
        if drops[key]:
            drops[key] -= 1
            return None
        found = checked_ref(ref, boxes, redacted=redacted)
        if found and kind in ("posts", "products", "tallies") and partial and encoded(found) in partial:
            found["partialLabel"] = True
        return found

    def identity(kind, item):
        if kind == "posts":
            return [item["nr"], item.get("refs", []), item.get("qtyRefs", [])]
        if kind == "products":
            fields = ("id", "code", "name", "q", "unit", "posts", "refs")
            return [item.get(k) for k in fields] + ([item["materialIds"], item.get("estimate")] if quality else [])
        return [item.get(k) for k in ("id", "posts", "refs")]

    for step, answer in answers.items():
        if stage(step) not in ("posts", "review", "reconcile"):
            continue
        for kind, entries in answer.items():
            for item in entries:
                row = dict(item)
                for key, refs in item.items():
                    if key in ("refs", "qtyRefs"):
                        row[key] = [r for ref in refs if (r := source(step, kind, ref))]
                if kind == "tallies":
                    src = source(step, kind, item["src"]) if item.get("src") else None
                    refs = ([src] if src else []) + [r for r in row.get("refs", []) if r != src]
                    if quality and item.get("part") and item.get("guide"):
                        guide = source(step, kind, item["guide"])
                        if guide and guide not in refs:
                            refs.append(guide)
                    cells = {"what": item["what"].strip(), "how": (item.get("how") or "").strip()}
                    if numeric(item.get("n")):
                        cells["n"] = item["n"]
                    raw[kind][encoded([cells, refs, item.get("posts") or []])] += 1
                    continue
                if kind == "products" and stage(step) == "posts":
                    row["id"] = step.removeprefix("posts-") + "/" + item["id"]
                if kind == "posts":
                    levels[item["nr"]] = item["lvl"]
                    # post_marks promotes a scope quote to a quantity quote only when it actually
                    # counted labels. Require the exact same occurrences in the independently rebuilt post.
                    if (not row.get("qtyRefs") and item["lvl"] in ("B", "R")
                            and quantity_refs.get(item["nr"]) == row.get("refs")):
                        row["qtyRefs"] = row["refs"]
                raw[kind][encoded(identity(kind, row))] += 1
    # Closing, drawing checks and final level changes append flags. Credit only the exact additions
    # from the offline reconstruction, never an ID prefix.
    supplied = raw["flags"].total()
    for flag in checked.get("flags", [])[supplied:]:
        raw["flags"][encoded(identity("flags", flag))] += 1
    for kind in ("products", "posts", "flags", "checklist"):
        final = Counter(encoded(identity(kind, item)) for item in bundle[kind])
        checks[kind + "_delivered"] = raw[kind] == final
    if "flags" in checked:
        checks["flags_delivered"] &= checked["flags"] == bundle["flags"]
    checks["support_levels"] = all(p["lvl"] == levels.get(p["nr"]) or
                                   (p["lvl"] == "A" and levels.get(p["nr"]) in ("B", "R"))
                                   for p in bundle["posts"])
    counts = [row for table in bundle["tables"] if table["id"] == "counts" for row in table["rows"]]
    tally = Counter(encoded([{k: v for k, v in row["cells"].items() if k != "drawn"},
                             row["refs"], row.get("posts", [])]) for row in counts)
    checks["tallies_delivered"] = raw["tallies"] == tally
