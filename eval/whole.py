"""Offline measurements for one original reading, three repeats, or a separate scan.

    .venv/bin/python -I eval/whole.py RUN [RUN ...] --manifest FILE --commit SHA --observations FILE [--per-request]
    .venv/bin/python -I eval/whole.py --scan RUN --manifest FILE --commit SHA --observations FILE

Pass actual run directories in comparison order. Output uses their 1-based positions, never tender text,
paths, labels or section names. A null check means unknown. Exit 1 for a miss or missing proof of a measured
target, including fewer than three independent native runs. The separate reviews listed in "unverified" are
outside these checks. No exit code certifies tender quality.

For a verdict, --manifest names the frozen JSON list of {d, native, scan, pages} including both input
SHA-256 hashes for each document. --commit is the frozen candidate's full Git SHA.
The JSON observations file maps each run folder name to {commit, upload_started, upload_finished,
preview_opened, result_opened}. Use the frozen commit and ISO timestamps with offsets from the upload and
the browser opening the source-linked list and final result. Server time alone cannot establish either clock.

Evaluate with the same integrated producer revision that wrote the run. The offline rebuild checks the
saved bundle, report and sidecars. Keep the numbered lines, page images and cut PDFs. The writer also
needs the original drawing PDFs to recount labels. An unavailable rebuild cannot establish freshness.

Only the difference between settled experiment balances bracketing the attempts measures gateway spend.
Fast trials retain the existing experiment balance and use its $15.50 ceiling. Earlier runs use $10.
Per-request figures reprice the attempt ledger using the gateway price table. A held reservation isn't spend.
A successful call file may combine segments and omit failed tries, so never add it to or substitute it for
the ledger. A gateway-invalid 502 is a rejected model answer. It contributes exactly its trusted receipt,
if present, even when the run stops. --per-request includes the ledger start line for local investigation.
"""
import argparse
import hashlib
import json
import math
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime
from decimal import Decimal
from importlib import import_module
from itertools import pairwise
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ai_gateway.serve import ZONE, price  # noqa: E402
from eval.scorecard import (  # noqa: E402
    FAST_MODEL,
    NEAR_LIMIT,
    fast_generation,
    fast_reading,
    operation,
    quality_reading,
    read_record,
    repeats,
    strict_json,
    token_row,
    usage,
)
from pipeline import check, workbook  # noqa: E402
from pipeline.check import PRICED, hours  # noqa: E402
from pipeline.intake import whole_cells  # noqa: E402
from pipeline.read import TRIES, Choice, records, spans, tender_parts  # noqa: E402


def load(path):
    return strict_json(path.read_text())


PRICES = load(ROOT / "ai_gateway" / "model_prices.json")["prices"]
BAD_DATA = (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, OverflowError)
UNVERIFIED = [
    "Independent form_acceptance.py comparison against the frozen inventory including all 72 price cells "
    "and individual missing, extra, duplicate or misclassified positions",
    "106/108 core obligations, partial and unpriced matches, 111 contract terms and 30 sampled pages",
    "Duplicate pricing, supply responsibility, disposition reasons and held-out decision labels",
    "100 matched highlights, altered digits, 50-page picture audit and scan placement controls",
    "Browser source checks and preview parity, five fresh scorecards and estimator review",
    "Separate closing time and uncached cost (180 s, $1.50) overlap extraction and posts",
]


def numeric(n) -> bool:
    return type(n) in (float, int) and math.isfinite(n)


def measure_number(value):
    """Only numeric measurements from the input files may be echoed."""
    if not numeric(value) or value < 0:
        raise ValueError("invalid measurement")
    return value


def timestamp(row: dict) -> float:
    at = datetime.fromisoformat(row["at"])
    if at.tzinfo is None:
        raise ValueError("timestamp needs offset")
    return at.timestamp()


def stage(step: str) -> str:
    """Only fixed stage names leave the evaluator."""
    name = step.partition("-")[0]
    known = {"guard", "intake", "list", "advice", "embed", "decision", "form", "frame", "posts", "review",
             "reconcile", "check"}
    return name if name in known else "other"


def lines(path: Path, gaps: list) -> list:
    """Keep earlier evidence even if the last write was interrupted."""
    rows = []
    if not path.is_file():
        gaps.append(f"missing {path.name}")
        return rows
    for i, line in enumerate(path.read_text().splitlines(), 1):
        try:
            row = strict_json(line)
            timestamp(row)
            if not isinstance(row["event"], str):
                raise ValueError
            rows.append(row)
        except BAD_DATA:
            gaps.append(f"invalid {path.name} line {i}")
    return rows


TOKEN_KEYS = ("prompt", "cached", "output", "thoughts")
FAST_LIMIT = 15.50
PRIOR_SPEND = 5.5001464975  # settled on the same experiment before the additional development trial


def gateway_invalid(end):
    return end.get("status") == 502 and end.get("gateway") == "invalid"


def receipt(end):
    """The pilot gateway normalizes trusted invalid-answer receipts to the same units as successful calls."""
    u = usage(end)
    if gateway_invalid(end) and (u.keys() != set(TOKEN_KEYS) or not u["prompt"]
                                 or (end["kind"] != "generate" and (u["cached"] or u["output"]))):
        raise ValueError("invalid gateway receipt")
    return u


def reprice(start, end):
    """USD at cached and regular prices. The recorded output already includes thinking."""
    u = receipt(end) if end.get("usage") else None
    p = price(PRICES, start["model"], datetime.fromisoformat(start["at"]).astimezone(ZONE).date().isoformat())
    if not p or not u:
        return None, None
    # Where writes aren't distinguished, the gateway charges the cache-write upper bound for
    # every non-cached input token. The reservation and the paid receipt are still separate.
    rate = p.get("cache_write", p["input"])
    regular = u["prompt"] * rate + u["output"] * p["output"]
    saving = u["cached"] * (rate - p["cached_input"])
    return (regular - saving) / 1e6, regular / 1e6


def balances(rows: list, fast=False) -> dict:
    limit = FAST_LIMIT if fast else 10
    snapshots = [r for r in rows if r["event"] == "experiment"]
    valid = [s for s in snapshots if s.get("experiment") == "reading-200-v1" and s.get("limit_usd") == limit
             and all(numeric(v) and v >= 0 for v in (s.get("spent_usd"), s.get("held_usd")))]
    last = valid[-1] if valid else {}
    spent, held = last.get("spent_usd"), last.get("held_usd")
    change = None
    if (len(valid) == len(snapshots) == 2 and rows[0] == valid[0] and rows[-1] == last
            and all(timestamp(rows[0]) <= timestamp(r) <= timestamp(rows[-1]) for r in rows)
            and timestamp(rows[-1]) > timestamp(rows[0]) and valid[0]["phase"] == "before"
            and last["phase"] == "after" and spent >= valid[0]["spent_usd"]):
        # The gateway stores the pilot meter in ten-billionths of a dollar.
        change = round(spent - valid[0]["spent_usd"], 10)
    reset = fast and any(s["spent_usd"] < PRIOR_SPEND for s in valid)
    within = False if reset or any(round(s["spent_usd"] + s["held_usd"], 10) > limit for s in valid) else (
        True if change is not None else None)
    return {"last_experiment_spent_usd": spent, "last_experiment_held_usd": held,
            **({"pilot_limit_usd": limit, "pilot_with_holds_within_limit": within} if fast else
               {"pilot_with_holds_within_10_usd": within}),
            "observed_spend_change_usd": change,
            "gateway_usd": change if change is not None and not reset and not held and not valid[0]["held_usd"]
            else None}


TRACE = ("step", "kind", "model", "retry", "segment", "post_try")


def totals(items):
    counts = [usage(item) for item in items]
    return {k: sum(u[k] for u in counts) for k in TOKEN_KEYS}


def traced_answer(call, starts, ends, waits):
    """Match this particular answer to all its HTTP tries, including file handover and held waits."""
    ids = call["attempt_ids"]
    if not ids or not isinstance(ids, list):
        return False
    if type(call["retry"]) is not int or call["retry"] not in (0, 1):
        return False
    segment, post_try, paid = 1, 1, []
    began = timestamp({"at": call["started"]})
    seconds = measure_number(call["seconds"])
    # The integrated writer records subsecond start times and HTTP durations.
    first, last = timestamp(starts[ids[0]]), timestamp(ends[ids[-1]])
    if not began <= first <= last <= began + seconds + 0.001:
        return False
    digest = hashlib.sha256(json.dumps([call["request"], call["takes"]], sort_keys=True).encode()).hexdigest()
    held = 0
    for key in ids:
        start, end = starts[key], ends[key]
        if (any(start[k] != call[k] for k in ("step", "kind", "model", "retry"))
                or start["segment"] != segment or start["post_try"] != post_try or post_try > TRIES):
            return False
        if start.get("inputs_sha256", digest) != digest:
            return False
        reason = waits.get(key, {}).get("reason")
        if reason == "held":
            delay = measure_number(waits[key]["seconds"])
            held += delay
            if delay < 1 or held > 180:
                return False
        else:
            held = 0
        if end.get("gateway") == "invalid":
            # A rejected model answer ends this structured try. It is never a transport retry,
            # a valid continuation, or a retained answer. A missing receipt is terminal.
            if (not gateway_invalid(end) or not end.get("usage") or key != ids[-1] or call["retry"] != 0
                    or reason != "invalid" or waits[key]["seconds"] != 0 or call["invalid"] != "gateway"
                    or call["finish"] != "INVALID" or call["split"] is not False
                    or strict_json(call["answer"]) != {"error": "invalid"}):
                return False
            receipt(end)
            paid.append(end)
        elif end["status"] == 200:
            if end.get("gateway"):
                return False
            if reason == "invalid" and (key != ids[-1] or waits[key]["seconds"] != 0):
                return False
            u = usage(end)
            if (not u["prompt"] or (call["kind"] == "generate" and not u["output"])
                    or (reason and reason != "invalid")):
                return False
            paid.append(end)
            post_try, segment = 1, segment + 1
        elif reason == "held":
            if end["status"] != 429 or end.get("held") is not True:
                return False
        else:
            if end.get("gateway") == "refused" or end.get("held") or end["status"] == 422:
                return False
            if reason == "retry":
                if end["status"] not in (429, 500, 502, 503, 504):
                    return False
            elif reason == "no-answer":
                if end["status"] != 0:
                    return False
            elif end.get("gateway") != "missing" and end["status"] != 401:
                return False
            post_try += 1
    segments = call["segments"] if call["kind"] == "generate" else call.get("segments", 1)
    return (bool(paid) and paid[-1] is ends[ids[-1]] and type(segments) is int and len(paid) == segments
            and (call["kind"] == "generate" or segments == 1)
            and totals(paid) == usage(call))


def form_barriers(intake, answers):
    """Fast forms can start once all preceding documents and the candidate have complete page decisions."""
    steps = defaultdict(set)
    candidates = set()
    for step, answer in answers.items():
        for page in answer.get("sidor", []):
            steps[page["d"]].add(step)
            if page["form"]:
                candidates.add(page["d"])
    prefix, barriers = set(), {}
    for doc in intake["files"]:
        prefix.update(steps[doc.get("id")])
        if doc.get("id") in candidates:
            barriers[f"form-{len(barriers) + 1}"] = (doc["id"], prefix.copy())
    return barriers


def chronological(rows, calls, incomplete, barriers=None):
    """The first try needs each input's last successful reply. Split children need the overflow first."""
    spans_by_step = defaultdict(list)
    for call in [*calls.values(), *incomplete]:
        spans_by_step[call["step"]].append(call)
    starts, ends = {}, {}
    for i, row in enumerate(rows):
        if row["event"] == "start":
            starts.setdefault(row["step"], i)
        if row["event"] == "end":
            ends[row["step"]] = (i, timestamp(row))
    finished = {}
    groups = defaultdict(set)
    for step, tries in spans_by_step.items():
        groups[stage(step)].add(step)
        last = max(tries, key=lambda c: c["retry"])
        # Call durations are rounded to four places. Never subtract this allowance from a receipt time.
        finished[step] = max(ends[step][1], timestamp({"at": last["started"]}) + last["seconds"] - 0.001)
    for step, tries in spans_by_step.items():
        first = min(timestamp({"at": c["started"]}) for c in tries)
        needed = set(tries[0]["takes"])
        parent, _, suffix = step.rpartition("-")
        if stage(step) == "list" and suffix in ("a", "b"):
            needed.add(parent)
            if suffix == "b":
                needed.update(s for s in groups["list"] if s == parent + "-a" or s.startswith(parent + "-a-"))
        elif stage(step) == "embed":
            # The streaming advisor submits each complete, contiguous group as it becomes available.
            batch = int(tries[0]["takes"][0].split("-")[1])
            needed.update(s for s in groups["list"] if int(s.split("-")[1]) <= batch)
        elif stage(step) == "decision":
            needed.update(groups["embed"])
        elif stage(step) == "form":
            needed.update(groups["list"] if barriers is None else barriers[step][1])
        if any(s not in finished or ends[s][0] >= starts[step] or finished[s] > first for s in needed):
            return False
    return bool(finished)


def trace_matches(rows, calls, incomplete, meta, report, events):
    """Every dispatch belongs to exactly one recorded answer. No extra successes may replace a lost retry."""
    if (not rows or not calls or not rows[0].get("invocation") or not isinstance(rows[0]["invocation"], str)
            or rows[0]["event"] != "experiment" or rows[-1]["event"] != "experiment"):
        return False
    identity = {"run": f"{meta['slug']}/{meta['run_id']}", "run_id": meta["run_id"],
                "invocation": rows[0]["invocation"]}
    starts, ends, waits, steps = {}, {}, {}, defaultdict(list)
    if list(map(timestamp, rows)) != sorted(map(timestamp, rows)):
        return False
    fast = fast_reading(meta["settings"])
    bound = fast or any("inputs_sha256" in row for row in rows)
    for row in rows:
        event = row["event"]
        if event == "experiment":
            continue
        key = row["id"]
        if not isinstance(key, str) or not key or any(type(row[k]) is not int for k in TRACE[3:]):
            return False
        if bound and ("inputs_sha256" not in row or (key in starts and
                                                       row["inputs_sha256"] != starts[key]["inputs_sha256"])):
            return False
        if event == "start" and key not in starts:
            starts[key] = row
            steps[row["step"]].append(key)
        elif key not in starts or any(row[k] != starts[key][k] for k in TRACE):
            return False
        elif event == "end" and key not in ends:
            ends[key] = row
        elif event == "wait" and key in ends and key not in waits:
            waits[key] = row
        else:
            return False
    if starts.keys() != ends.keys() or not starts:
        return False
    if any(any(r[k] != v for k, v in identity.items()) for r in [*rows, *calls.values(), *incomplete]):
        return False
    if (meta["invocations"][0]["requests"] != len(calls) + len(incomplete)
            or report["requests"] != len(calls) or report["tokens"] != totals(calls.values())):
        return False
    meter = {"started": len(starts), "finished": len(ends),
             "without_usage": sum("usage" not in e for e in ends.values()),
             "known_tokens": totals(e for e in ends.values() if "usage" in e),
             "experiment": [r for r in rows if r["event"] == "experiment"]}
    if report["integrated"]["attempts"] != meter:
        return False
    again = [{k: v for k, v in c.items() if k in ("step", "finish", "seconds", "usage")} for c in incomplete]
    if report.get("asked_again", []) != again:
        return False
    grouped = defaultdict(list)
    for bad in incomplete:
        if "invalid" not in bad or bad.get("interrupted") or not bad.get("usage"):
            return False
        grouped[bad["step"]].append(bad)
    if set(steps) != calls.keys() | grouped.keys():
        return False
    for step, ids in steps.items():
        answers = sorted(grouped[step], key=lambda c: c["retry"])
        if step in calls:
            answers.append(calls[step])
        elif not (answers[-1].get("split") and stage(step) == "list"
                  and answers[-1]["finish"] in ("MAX_TOKENS", "CONTINUATION")
                  and step + "-a" in steps and step + "-b" in steps):
            return False
        if (len(answers) > 2 or [c["retry"] for c in answers] != list(range(len(answers)))
                or [key for c in answers for key in c["attempt_ids"]] != ids):
            return False
        for i, answer in enumerate(answers):
            begin = timestamp({"at": answer["started"]})
            limit = timestamp(rows[-1] if i + 1 == len(answers) else {"at": answers[i + 1]["started"]})
            if (begin < timestamp(rows[0]) or begin + answer["seconds"] > limit + 0.001
                    or not traced_answer(answer, starts, ends, waits)):
                return False
            last = answer["attempt_ids"][-1]
            if (fast and ends[last]["status"] == 200
                    and ends[last].get("answer_sha256") != hashlib.sha256(answer["answer"].encode()).hexdigest()):
                return False
            retry = waits.get(last, {}).get("reason") == "invalid"
            if retry != (i < len(answers) - 1):
                return False
            if retry:
                if answer.get("split") or any(answer[k] != answers[-1][k]
                                              for k in ("request", "model", "kind", "takes")):
                    return False
                if not gateway_invalid(ends[last]) and (answer["invalid"] == "gateway"
                                                       or not answer["finish"].startswith("STOP")):
                    return False
    for event in events:
        if event["event"] == "wait":
            cause = waits.get(event.get("attempt_id"), {})
            reason = "retry" if cause.get("reason") == "invalid" else cause.get("reason")
            if cause.get("step") != event["step"] or reason != event["reason"]:
                return False
    return True


def attempts(rows: list, calls: dict, out: dict, detail: bool, events=(), *, fast=False):
    """Price paired current HTTP attempts, even if a terminal error prevented the report from being written."""
    costs = out["cost"] = balances(rows, fast)
    starts, ends, waits = {}, {}, {}
    gaps, checks = out["gaps"], out["checks"]
    active = peak = 0
    for i, row in enumerate(rows, 1):
        match row["event"]:
            case "start":
                if row["id"] in starts:
                    gaps.append("duplicate attempt")
                starts[row["id"]] = (i, row)
                active += 1
                peak = max(active, peak)
            case "end":
                key = row["id"]
                if type(row["status"]) is not int or not numeric(row["seconds"]) or row["seconds"] < 0:
                    raise ValueError("invalid attempt outcome")
                if key not in starts or key in ends:
                    gaps.append("unpaired attempt end")
                ends[key] = row
                active -= 1
            case "wait":
                key = row.get("id")
                if key not in ends or key in waits or ends[key]["step"] != row["step"]:
                    gaps.append("unpaired attempt wait")
                    continue
                waits[key] = row
            case "experiment":
                pass
            case _:
                gaps.append("unknown attempt event")
    if not starts or starts.keys() != ends.keys():
        gaps.append("empty or incomplete attempt ledger")
    by_step = defaultdict(list)
    for i, start in starts.values():
        by_step[start["step"]].append((i, start))
    details, delays = [], []
    provider = sum(e.get("reason") == "provider" for e in events)
    invalid_tokens = Counter()
    held = refused = invalid = unmetered = succeeded = blocked = known_invalid = 0
    for step, group in by_step.items():
        for j, (i, start) in enumerate(group):
            end = ends.get(start["id"], {})
            status = end.get("status")
            if end and (timestamp(end) < timestamp(start) or not start["id"]
                        or any(start[k] != end[k] for k in ("kind", "model", "step"))):
                gaps.append(f"inconsistent attempt at line {i}")
            next_at = timestamp(group[j + 1][1]) if j + 1 < len(group) else math.inf
            wait = waits.get(start["id"])
            reason = wait.get("reason") if wait else None
            rejected = gateway_invalid(end)
            if (end.get("gateway") == "invalid" and not rejected) or (
                    rejected and wait and (reason != "invalid" or wait["seconds"] != 0 or not end.get("usage"))):
                gaps.append(f"inconsistent invalid answer at line {i}")
            if wait and (not timestamp(end) <= timestamp(wait) <= next_at
                         or timestamp(wait) + measure_number(wait["seconds"]) > next_at + 0.01
                         or reason not in ("held", "invalid", "retry", "no-answer")
                         or (reason == "held" and status != 429)
                         or (reason == "invalid" and status != 200 and not rejected)):
                gaps.append(f"inconsistent wait at line {i}")
            if end and (abs(timestamp(end) - timestamp(start) - end["seconds"]) > 0.1
                        or timestamp(end) > next_at):
                gaps.append(f"inconsistent attempt clock at line {i}")
            hold = status == 429 and end.get("gateway") != "refused" and end.get("held") is True
            if wait and (reason == "held") != hold:
                gaps.append(f"contradictory hold at line {i}")
            blocked += status == 422
            provider += status in (401, 403, 422)
            held += hold
            refused += end.get("gateway") == "refused"
            if status in (429, 503) and not hold and not end.get("gateway"):
                delays.append(next_at - timestamp(end) if math.isfinite(next_at) else None)
            try:
                tokens = receipt(end) if end.get("usage") else None
                if rejected and tokens:
                    invalid_tokens.update(tokens)
                    known_invalid += 1
                billed, full = reprice(start, end)
            except BAD_DATA:
                billed, full = None, None
                gaps.append(f"invalid usage at line {i}")
            if rejected:
                invalid += 1
                unmetered += billed is None
            elif status == 200 and not end.get("gateway"):
                succeeded += 1
            elif (status == 429 or end.get("gateway") in ("missing", "refused")) and "usage" not in end:
                billed = full = 0
            details.append({"line": i, "stage": stage(step), "status": status, "seconds": end.get("seconds"),
                            "gateway_invalid": rejected, "usage_usd": billed, "uncached_usd": full})
    details.sort(key=lambda d: d["line"])
    unknown = sum(d["usage_usd"] is None for d in details)
    costs.update(known_usage_usd=math.fsum(d["usage_usd"] or 0 for d in details),
                 known_uncached_usd=math.fsum(d["uncached_usd"] or 0 for d in details), unpriced_attempts=unknown)
    if detail:
        out["requests"] = details
    gateway = costs["gateway_usd"]
    matches = (gateway > 0 and gateway == round(costs["known_usage_usd"], 10)
               if gateway is not None and not unknown and starts else None)
    costs["reconciled"] = matches
    extra = succeeded - sum(c.get("segments", 1) for c in calls.values())
    if extra + invalid < out.get("records", {}).get("incomplete", 0):
        gaps.append("missing attempts for incomplete answers")
    out["attempts"] = {"started": len(starts), "ended": len(ends), "peak": peak, "held_waits": held,
                       "retry_waits": sum(w["reason"] != "held" for w in waits.values()),
                       "extra_successes": max(0, extra), "terminal_422": blocked,
                       "gateway_invalid_tokens": invalid_tokens if known_invalid else None,
                       "gateway_invalid_without_usage": invalid - known_invalid,
                       "gateway_invalid": invalid, "gateway_invalid_unpriced": unmetered,
                       "wait_seconds_requested": sum(w["seconds"] for w in waits.values()),
                       "gateway_refusals": refused, "provider_failure": bool(provider),
                       "provider_429_or_503": len(delays),
                       "retry_seconds": delays, "all_retried_within_60s": all(t is not None and 0 <= t <= 60
                                                                            for t in delays) if delays else None,
                       "failed_or_interrupted": sum(d["status"] != 200 for d in details) - held}
    complete = (checks["finished"] and not gaps and bool(calls) and checks.get("attempt_links", True)
                and checks.get("server_timing", True))
    refused += provider
    checks["no_refusals"] = not (refused or delays) if complete or refused or delays else None
    checks["charges_reconciled"] = matches if complete or matches is False else None
    checks["pilot_within_cap"] = costs["pilot_with_holds_within_limit" if fast else "pilot_with_holds_within_10_usd"]
    checks["gateway_within_5_usd"] = (gateway <= 5 if gateway is not None and ((complete and matches) or gateway > 5)
                                      else None)
    costs["uncached_within_5_usd"] = (costs["known_uncached_usd"] <= 5 if complete and matches
                                     else False if costs["known_uncached_usd"] > 5 else None)
    costs["cache_dependent"] = (checks["gateway_within_5_usd"] and not costs["uncached_within_5_usd"]
                                if complete and matches else None)
    out["stages"] = {}
    for key, names, targets in (("list_and_frame", {"list", "embed", "decision", "frame"}, (461, 3.41)),
                                ("frame_and_posts", {"frame", "posts"}, (180, 3)),
                                ("closing_only", {"review", "form", "reconcile"}, (180, 1.50))):
        selected = [d for d in details if d["stage"] in names]
        times = [timestamp(r) for r in rows if r.get("step") and stage(r["step"]) in names]
        out["stages"][key] = {
            "attempts": len(selected), "span_s": max(times) - min(times) if times else None,
            "known_uncached_usd": math.fsum(d["uncached_usd"] or 0 for d in selected),
            "unpriced": sum(d["uncached_usd"] is None for d in selected),
            "historical_targets_s_usd": targets,
            "within_historical_targets": (max(times) - min(times) <= targets[0]
                                          and math.fsum(d["uncached_usd"] for d in selected) <= targets[1]
                                          if complete and matches and times and key != "closing_only" else None),
        }


def references(value):
    """Only source slots. Page assignments and picture decisions also have d and p."""
    if isinstance(value, list):
        for item in value:
            yield from references(item)
    elif isinstance(value, dict):
        for key, child in value.items():
            if key in ("refs", "qtyRefs"):
                if child is not None:
                    yield from child if isinstance(child, list) else [child]
            elif key in ("src", "guide", "valueSrc", "columnSrc"):
                if child is not None:
                    yield child
            elif key != "cells":
                yield from references(child)


def checked_ref(ref, boxes, pages=None, *, redacted=(), keep_mask=False, views=None):
    """Return only the printed occurrence within the assigned, numbered lines."""
    if not isinstance(ref, dict) or not isinstance(ref.get("q"), str):
        return None
    d, p, first, last = (ref.get(k) for k in ("d", "p", "line", "endLine"))
    if (type(p) is not int or type(first) is not int or type(last) is not int or not 1 <= p <= len(boxes.get(d, []))
            or not 1 <= first <= last <= len(boxes[d][p - 1]) or (pages is not None and (d, p) not in pages)):
        return None
    place = getattr(check, "place", None)
    if not place:
        return None
    # Workbook answers saw masked lines. A guessed bare amount cannot match them. Both the final
    # source inventory and the field itself contain the occurrence restored at the final check.
    anchored = getattr(check, "anchored", None)
    if d in redacted and anchored and hasattr(check, "WORKBOOK_AMOUNT"):
        located = anchored(ref, boxes[d], keep_mask=keep_mask, redact=True, views=views)
    else:
        located = place(ref, boxes)
    if located and located[0] == p:
        return {"d": d, "p": p, "line": first, "endLine": last, "q": located[1]}
    return None


def line_boxes(run, bundle):
    boxes = {}
    files = {f["id"]: f for f in load(run / "intake.json")["files"] if "id" in f}
    for doc in bundle["docs"]:
        key = doc["id"]
        if not key.isalnum() or key in boxes:
            raise ValueError("invalid document id")
        boxes[key] = workbook.indexed_lines(files[key], load(run / "b" / "lines" / f"{key}.json"))
        if len(boxes[key]) != len(doc["pages"]):
            raise ValueError("incomplete line inventory")
    return boxes


def missing_slots(kind, value, boxes):
    """Count absent required citations separately from supplied citations which did not resolve."""
    if isinstance(value, list):
        return sum(missing_slots(kind, child, boxes) for child in value)
    if not isinstance(value, dict):
        return 0
    refs = value.get("refs", [])
    needed = 0
    if kind in ("krav", "form", "checklist", "flags"):
        needed = 1
    if kind == "flags" and value.get("kind") == "motstrid":
        kept = [v for ref in refs if (v := checked_ref(ref, boxes))]
        needed = 2 + len(kept) - len({tuple(v.values()) for v in kept})
    if kind == "tallies" and "what" in value and value.get("src") is None:
        needed = 1
    if kind in ("posts", "products") and value.get("lvl") in ("B", "R", "SM", "EXT"):
        needed = 0 if kind == "posts" and value.get("qtyRefs") else 1
    if kind == "tables" and value.get("lvl") in ("B", "R"):
        needed = 1
    return max(0, needed - (len(refs) if isinstance(refs, list) else 1)) + sum(
        missing_slots(kind, child, boxes) for key, child in value.items()
        if key not in ("refs", "qtyRefs", "src", "guide", "cells"))


def sources(run, answers, bundle, report, out, boxes=None, incomplete=(), proof=None):
    if not hasattr(check, "place"):
        out["gaps"].append("anchored source checker unavailable")
    if boxes is None:
        boxes = line_boxes(run, bundle)
    # Count missing slots before filtering. A row left empty by a rejected quote is counted once.
    counts, missing, invalid, dropped = Counter(), Counter(), Counter(), Counter()
    groups = {"krav": "list", "posts": "calculation", "tables": "calculation", "fill": "calculation"}

    inferred, reported = Counter(), Counter()
    verified = 0
    for step, answer in answers.items() if isinstance(answers, dict) else enumerate(answers):
        for kind, value in answer.items():
            group = groups.get(kind, "closing")
            for ref in references(value):
                counts[group] += 1
                # List tallies are planning inputs. Only the section and reconciliation counts
                # reach the final checker, which verifies src and refs before merging them.
                if not (kind == "tallies" and isinstance(step, str) and stage(step) == "list"):
                    verified += 1
                if not checked_ref(ref, boxes):
                    invalid[group, step, kind, json.dumps(ref, sort_keys=True)] += 1
            inferred[step, kind] += missing_slots(kind, value, boxes)
    for item in report["dropped"]:
        kind, step, ref = item["kind"], item.get("item", 0), item["ref"]
        if ref is None:
            reported[step, kind] += 1
        else:
            dropped[groups.get(kind, "closing"), step, kind, json.dumps(ref, sort_keys=True)] += 1
            if not (kind == "tallies" and isinstance(step, str) and stage(step) == "list"):
                verified -= 1
    for (_, kind), count in (inferred | reported).items():
        missing[groups.get(kind, "closing")] += count
    result = out["sources"] = {}
    failures = invalid | dropped
    for name in ("list", "calculation", "closing"):
        failed = sum(n for (g, *_), n in failures.items() if g == name) + missing[name]
        n = counts[name] + missing[name]
        result[name] = {"raw": counts[name], "missing": missing[name], "failed_including_missing": failed,
                        "within_1_in_200": failed * 200 <= n if n else None,
                        "dropped": sum(n for (g, *_), n in dropped.items() if g == name)
                        + sum(n for (_, k), n in reported.items() if groups.get(k, "closing") == name)}
    total, failed = counts.total() + missing.total(), failures.total() + missing.total()
    final = list(references(bundle))
    unplaced = sum(not checked_ref(r, boxes) for r in final)
    without = [{"kind": kind, "item": it.get("nr") or it.get("id"),
                "name": it.get("name") or it.get("title") or it.get("label")}
               for kind in ("posts", "flags", "krav", "checklist", "products") for it in bundle[kind]
               if not (it.get("refs") or it.get("qtyRefs"))]
    # Count each failed slot once, separately from the retained answers. A refreshed report cannot
    # conceal a deleted drop, since the rejected answer itself has been checked against the same inputs.
    proof = proof or {}
    replayed = proof.get("retry_sources", {})
    rejected = [{k: c[k] for k in ("step", "attempt_ids", "dropped")} for c in incomplete if c.get("dropped")]
    consistent = rejected == report.get("integrated", {}).get("failed_dropped", [])
    discarded, unknown, attempts = [], 0, 0
    for call in incomplete:
        stored = call.get("dropped", [])
        drops = [] if call.get("split") else replayed.get(call["step"], stored)
        if drops is None or ("retry_sources" not in proof and call.get("finish") == "STOP"
                             and out["checks"].get("producer_replay") is not True):
            unknown += 1
            drops = stored
        consistent &= drops == stored
        discarded.extend(drops)
        attempts += bool(drops)
    out["checks"]["failed_source_inventory"] = False if not consistent else None if unknown else True
    if not consistent:
        out["gaps"].append("inconsistent failed answer source inventory")
    if unknown:
        out["gaps"].append("unverified rejected answer sources")
        result["unverified_attempts"] = unknown
    result["failed_answers"] = {"attempts": attempts, "dropped": len(discarded),
                                "missing": sum(d["ref"] is None for d in discarded)}
    total += len(discarded)
    failed += len(discarded)
    if unknown:
        result.update(known_total=total, known_failed=failed)
    result.update(total=None if unknown else total, failed=None if unknown else failed,
                  final=len(final), final_unplaced=unplaced,
                  final_without_source=len(without), moved=measure_number(report["quotes"]["moved"]))
    # Include early closing and workbook review flags. A checkbox question reuses a raw form citation.
    if "closing_flags" in proof:
        supplied = sum(len(a.get("flags", [])) for a in answers.values())
        verified += sum(len(f["refs"]) for f in proof["checked"]["flags"][supplied:proof["closing_flags"]])
        verified -= proof.get("checkbox_refs", 0)
        # Derived register rows are checked before placement, like closing flags. They are
        # never additional model evidence in the raw denominator above.
        verified += proof.get("observation_refs", 0)
    out["checks"]["verified_sources"] = (verified == report["quotes"].get("verified") and not result["moved"])
    if (len(report["dropped"]) != report["quotes"]["dropped"] or failures.total() > counts.total()
            or report["without_source"] != without):
        out["gaps"].append("inconsistent source totals")
    out["checks"]["sources_within_1_in_200"] = None if unknown else consistent and total > 0 and failed * 200 <= total
    out["checks"]["final_locations"] = bool(final) and not unplaced and not result["moved"]


def list_order(steps):
    """IDs follow the original group number, then left and right split leaves, regardless of completion order."""
    return sorted((s for s in steps if stage(s) == "list"), key=lambda s: (int(s.split("-")[1]), s))


def page_breaks(calls, answers, intake, boxes):
    """A continuation can reuse just the supplied excerpt, tied to evidence on the next page of the same PDF."""
    from pipeline import fast_extract, operations

    pages = {(f["id"], p["p"]) for f in intake["files"] for p in f.get("pages", [])}
    extras = {}
    for step in list_order(answers):
        answer = answers[step]
        batch = tuple(sorted((p["d"], p["p"]) for p in answer["sidor"]))
        if not batch or not set(batch) <= pages:
            raise ValueError("invalid extraction pages")
        ref = fast_extract.page_break(batch, intake, boxes)
        parts = calls[step]["request"]["contents"][0]["parts"]
        actual = [p for p in parts if p.get("text", "").startswith("SIDBYTE\n")]
        if actual != ([operations.part("SIDBYTE", {"refs": [ref]})] if ref else []):
            raise ValueError("unexpected page context")
        if not ref:
            continue
        previous = ref["d"], ref["p"]
        if ((ref["d"], ref["p"] + 1) != batch[0] or not checked_ref(ref, boxes)
                or any((r["d"], r["p"]) == previous for r in references(answer["tallies"]))):
            raise ValueError("invalid page context")
        for row in answer["krav"]:
            prior = [r for r in row["refs"] if (r["d"], r["p"]) == previous]
            if prior and (prior != [ref] or not any(checked_ref(r, boxes, {batch[0]}) for r in row["refs"])):
                raise ValueError("unverified continuation")
        extras[step] = ref
    return extras


def origins(bundle, answers, report, boxes, out, redacted, *, fast=False, extras=None):
    """Rebuild the row, including its exact checked sources, from its original answer and position."""
    audit = report["integrated"]
    raw, rejected = {}, Counter()
    try:
        # New readers mask amounts in requirement text before assigning row IDs.
        mask = getattr(import_module("pipeline.operations"), "masked", None)
    except ImportError:
        mask = None
    for step, a in answers.items():
        if stage(step) != "list":
            continue
        pages = {(p["d"], p["p"]) for p in a["sidor"]}
        continuation = (extras or {}).get(step)
        for i, row in enumerate(a["krav"], 1):
            refs = []
            for ref in row["refs"] or [None]:
                scope = pages
                if continuation and ref == continuation:
                    scope = pages | {(continuation["d"], continuation["p"])}
                if src := checked_ref(ref, boxes, scope, redacted=redacted):
                    refs.append(src)
                else:
                    rejected[step, json.dumps(ref, sort_keys=True)] += 1
            raw[step, i] = (mask(row["text"]) if mask else row["text"], row["cat"], refs)
    dropped = Counter((r["item"], json.dumps(r["ref"], sort_keys=True)) for r in report["dropped"]
                      if r["kind"] == "krav")
    index = {k: (v["step"], v["position"]) for k, v in audit["origins"].items()}
    rows = bundle["krav"]
    out["checks"]["row_origins"] = (
        len(raw) == len(rows) == len(index) and set(raw) == set(index.values())
        and set(index) == {r["id"] for r in rows} and rejected == dropped
        and [r["id"] for r in rows if not r["refs"]] == audit["unsourced"]
        and all(r["text"].strip() and raw[index[r["id"]]] == (r["text"], r["cat"], r["refs"]) for r in rows))
    if fast:
        expected = [(step, i) for step in list_order(answers) for i in range(1, len(answers[step]["krav"]) + 1)]
        out["checks"]["row_origins"] &= (
            [r["id"] for r in rows] == [f"K{i}" for i in range(1, len(expected) + 1)]
            and all(type(pos) is int for _, pos in index.values()) and [index[r["id"]] for r in rows] == expected)


def workbook_cell(value):
    sheet, _, address = value.partition("!")
    column = address.rstrip("0123456789")
    row = address[len(column):]
    return (sheet.isascii() and sheet.isdecimal() and not sheet.startswith("0") and column.isascii()
            and column.isalpha() and column.isupper() and row.isdecimal() and not row.startswith("0"))


def questions_delivered(questions, reported, flags, boxes, doc, views):
    """Prove each exception from the raw row and its original numbered line, including the internal-only flag."""
    if len(questions) != len(reported):
        return False
    for question, entry in zip(questions, reported, strict=True):
        [ref] = question["refs"]
        source = checked_ref(ref, boxes, redacted={doc}, views=views)
        key = entry["flag"]
        expected = {**question, "flag": key, "refs": [source]}
        if not source or not key.startswith("checkbox-") or encoded(expected) != encoded(entry):
            return False
        flag = import_module("pipeline.integrated").checkbox_flag(expected)
        if encoded([f for f in flags if f["id"] == key]) != encoded([flag]):
            return False
    return True


def reviews_delivered(reviews, form, flags, boxes, views):
    """Every automatic flag must keep its sheet, anchor and complete verified label without a new field."""
    reported, doc = form.get("review", []), form["doc"]
    if len(reported) != len(reviews):
        return False
    for i, (review, entry) in enumerate(zip(reviews, reported, strict=True), 1):
        key = entry["flag"]
        if key.rstrip("-") != f"form-review-{form['step'].removeprefix('form-')}-{i}":
            return False
        if encoded(entry) != encoded(dict(review, flag=key)) or not review["refs"]:
            return False
        [ref] = review["refs"]
        if ref["d"] != doc or checked_ref(ref, boxes, redacted={doc}, views=views) != ref:
            return False
        expected = import_module("pipeline.integrated").form_review_flag(entry)
        if encoded([f for f in flags if f["id"] == key]) != encoded([expected]):
            return False
    return True


def fields(bundle, report, answers, out, boxes, intake, calls, *, quality=False):
    """Replay the checker on the retained field order. Never infer identity from label counts alone."""
    labels, cells, destinations = Counter(), Counter(), set()
    positions, views = [], {}
    audit = report["integrated"]
    candidates = Counter((p["d"], p["p"]) for p in audit["pages"] if p["form"])
    inventory = audit["forms"]
    accounted = Counter((f["doc"], p) for f in inventory for p in f["pages"])
    files = {f["id"]: f for f in intake["files"] if f.get("id")}
    valid = (candidates == accounted and len({f["doc"] for f in inventory}) == len(inventory)
             and Counter(f["step"] for f in inventory) == Counter(s for s in answers if stage(s) == "form"))
    items, valid_cells, excluded, internal, unresolved = [], True, 0, 0, 0
    for form in inventory:
        d, step = form["doc"], form["step"]
        raw = answers[step]["form"]
        sheet = files[d]["kind"] == "xlsx"
        retained, questions, reviews = raw, [], []
        if sheet:
            parts = calls[step]["request"]["contents"][0]["parts"]
            layouts = [strict_json(p["text"].partition("\n")[2]) for p in parts
                       if p.get("text", "").startswith("ARBETSBOK\n")]
            same = bool(form["layout"]) and encoded(layouts) == encoded([form["layout"]])
            valid_cells &= same
            valid &= same
            # Like the reader, compare the label with the checked, still masked excerpt.
            # Raw quotations can have different spacing from the printed occurrence.
            candidates_in_order = list(raw)
            for i, field in enumerate(raw):
                if "cell" not in field:
                    [ref] = field["refs"]
                    source = checked_ref(ref, boxes, redacted={d}, keep_mask=True, views=views)
                    if not source or source["d"] != d:
                        raise ValueError("unverified checkbox source")
                    candidates_in_order[i] = {**field, "refs": [source]}
            visible = views[d][0] if d in views else boxes[d]
            origins = whole_cells(files[d], boxes[d]) if any("cell" not in f for f in raw) else []
            retained, questions = workbook.split_fields(layouts[0], candidates_in_order, d, visible, origins)
            if quality:
                reviews = workbook.form_reviews(layouts[0], retained, questions, files[d], boxes[d])
        valid &= questions_delivered(questions, form.get("questions", []), bundle["flags"], boxes, d, views)
        valid &= reviews_delivered(reviews, form, bundle["flags"], boxes, views)
        internal += len(questions) + len(reviews)
        unresolved += sum(not r["refs"] for r in reviews)
        checked = []
        for field in retained:
            redacted = {d} if sheet else set()
            refs = [checked_ref(r, boxes, redacted=redacted, views=views) for r in field["refs"]]
            # With positional row/column evidence a column must never replace a missing label.
            if sheet or hasattr(check, "checked_list"):
                valid &= bool(refs) and all(bool(r) and r["d"] == d for r in refs)
            kept = [r for r in refs if r]
            answer = field.get("answer") or {}
            items.append({**field, "refs": kept, "answer": {**answer, "refs": [
                v for r in answer.get("refs", [])
                if (v := checked_ref(r, boxes, redacted=redacted, keep_mask=True, views=views))]}})
            checked.append(kept)
            if not kept or kept[0]["d"] != d:
                valid = False
                continue
            label = (d, kept[0]["p"], field["label"].strip())
            labels[label] += 1
            cell = field.get("cell")
            if isinstance(cell, str) and cell.strip():
                valid_cells &= (d, cell) not in destinations and (not sheet or workbook_cell(cell))
                destinations.add((d, cell))
                title = (field.get("section") or "").strip() or "Anbudsformulär"
                positions.append(((*label, title, field["kind"], (field.get("unit") or "").strip(), cell,
                                   json.dumps(kept, sort_keys=True)), (d, cell)))
        if not raw:
            excluded += 1
            why = answers[step].get("noForm")
            valid &= isinstance(why, str) and bool(why.strip()) and form.get("noForm") == why
        elif "noForm" in form:
            valid = False
        valid &= (form["fields"] == len(retained) and form["cells"] == [a.get("cell") for a in retained]
                  and form["sources"] == checked)
    # Check values in the same context the reader saw. Only the supporting occurrence selected
    # by the checker belongs in a locked field, even when it came after another citation.
    visible = {**boxes, **{d: pages for d, (pages, _) in views.items()}}
    expected, info = check.form(items, visible)
    filled = {}
    for section in expected["sections"]:
        for field in section["fields"]:
            if source := field.get("valueSrc"):
                if source["d"] in views:
                    field["valueSrc"] = checked_ref(source, boxes, redacted=views, views=views)
                filled[field["src"]["d"], field.get("cell")] = (field["value"], json.dumps(
                    field["valueSrc"], sort_keys=True))
    for identity, address in positions:
        cells[(*identity, filled.get(address))] += 1
    actual = bundle["anbud"]["sections"]
    count = sum(len(s["fields"]) for s in actual)
    out["form"] = {"fields": count, "distinct_labels_by_page": len(labels), "cells": cells.total(),
                   "candidates_excluded": excluded, "questions": internal,
                   "dropped": measure_number(info["dropped"]), "unmatched_raw": max(0, len(items) - count)}
    if quality:
        out["form"]["unverified_reviews"] = unresolved
    out["checks"]["form_candidates"] = valid
    out["checks"]["form_delivered"] = (valid and not info["dropped"] and info == report["form"]
                                       and expected["sections"] == actual)
    out["checks"]["form_retained"] = out["checks"]["form_delivered"] and count > 0
    out["checks"]["cell_addresses"] = valid_cells if count == cells.total() > 0 else None
    return labels, cells


def corrected_answers(answers, bundle, report):
    """Derive the two permitted local edits from the original replies, never from their declared corrections."""
    audit = report["integrated"]
    expected, result = {}, dict(answers)
    frame = answers["frame"]
    assigned = Counter(k for p in frame["outline"] for k in p["krav"])
    aside = Counter(r["id"] for r in frame["aside"])
    if assigned & aside:
        key, = assigned & aside
        due = {r["id"]: r for r in bundle["krav"] if r["cat"] in PRICED}
        if (max(assigned.values()) != 1 or max(aside.values()) != 1 or not due.keys() <= (assigned | aside).keys()
                or not due[key]["refs"] or due[key]["status"] != "fraga" or due[key]["posts"]
                or key not in audit["unresolved"] or key not in audit["unmapped"]
                or any(not r["why"].strip() for r in frame["aside"])):
            raise ValueError("unverified conflict")
        result["frame"] = fixed = deepcopy(frame)
        for item in fixed["outline"]:
            if key in item["krav"]:
                item["krav"].remove(key)
                if not item["krav"]:
                    raise ValueError("correction emptied a post")
        fixed["aside"] = [r for r in fixed["aside"] if r["id"] != key]
        expected["frame"] = {"conflict": key}

    for step, answer in answers.items():
        if stage(step) != "posts":
            continue
        for i, p in enumerate(answer["posts"]):
            if "pctOf" not in p or p["unit"] == "%":
                continue
            if (step in expected or p["pctOf"].keys() != {"label"} or "%" in p["unit"] or p.get("outside")
                    or p["lvl"] not in ("A", "B", "R") or not (p["refs"] or p.get("qtyRefs"))
                    or not numeric(p["q"]) or p["q"] <= 0 or p["t"] <= 0):
                raise ValueError("unsafe percentage correction")
            expected[step] = {"unused_pct": p["nr"]}
            result[step] = deepcopy(answer)
            del result[step]["posts"][i]["pctOf"]
    if audit["corrections"] != expected or any(d["item"] in expected for d in report["dropped"]):
        raise ValueError("correction or source inventory mismatch")
    return result


def same_quantity(post, raw):
    """Source checks may demote a claim. They cannot change its value, scope or terms."""
    return all(encoded(post.get(k)) == encoded(raw.get(k))
               for k in ("name", "unit", "q", "t", "outside", "option", "estimate"))


def calculation_evidence(inputs, routes, delivered, checked_posts, bundle, boxes, intake, identity):
    """Prove each proposed group from the original observations, checked section replies and final count rows.

    Share the printed-line format checks with the reader. Never use its reported arithmetic or decisions as inputs.
    """
    from pipeline import calculations
    from pipeline.intake import INDEX_FROM_PT

    excluded = {(f["id"], p["p"]) for f in intake["files"] for p in f.get("pages", [])
                if p.get("duplicate_of") or max(p["w"], p["h"]) >= INDEX_FROM_PT}
    posts = {p["nr"]: p for p in bundle["posts"]}
    rows = {r["id"]: r for table in bundle["tables"] if table["id"] == "counts" for r in table["rows"]}
    planned, groups = defaultdict(list), defaultdict(list)
    for route in routes:
        for nr in route["posts"]:
            planned[nr].append(route["index"])

    def line(ref):
        return ref["d"], ref["p"], ref["line"]

    def scope(part):
        location = part["location"].casefold().split()
        if location and location[-1][-1].isdecimal():
            name, cut = location[-1], len(location[-1])
            while cut and name[cut - 1].isdecimal():
                cut -= 1
            location[-1] = name[:cut] + str(Decimal(name[cut:]))
        return (*(" ".join(part[k].casefold().split()) for k in ("action", "item", "spec")), " ".join(location))

    sources, additions = Counter(), Counter()
    charges = Counter()
    for nr, post in posts.items():
        # A cropped or spanning quote on a second charge cannot be hidden by deleting its quantity links.
        used = set()
        for version in (checked_posts[nr], post):
            for ref in version.get("qtyRefs") or version["refs"]:
                d, p, first, last = (*line(ref), ref["endLine"])
                if not 1 <= p <= len(boxes[d]) or not 1 <= first <= last <= len(boxes[d][p - 1]):
                    raise ValueError("invalid post source")
                used.update((d, p, i) for i in range(first, last + 1))
        charges.update(used)
    origins = {identity(t): r["index"] for t, r in zip(inputs, routes, strict=True)
               if r["status"] in ("matched", "contextual") and not t.get("quantityReason")}
    empty = dict(item="", unit="", spec="", action="", location="", role="open")
    i = 0
    for t in delivered:
        part = dict(t.get("part", dict(empty, index=origins.get(identity(t), 0))), n=t["n"], what=t["what"])
        if t["what"].strip():
            i += 1
            part["row"] = f"n{i}"
        if t.get("src"):
            sources[line(t["src"])] += 1
        if part["role"] == "add":
            additions[scope(part)] += 1
        for nr in t["posts"]:
            groups[nr].append((t, part))

    def matches(nr, t, i):
        return ("part" in t and 1 <= i <= len(inputs) and routes[i - 1]["status"] == "matched" and t["posts"] == [nr]
                and routes[i - 1]["delivered"] == [nr] and origins.get(identity(t)) == i)

    def stated(t, part):
        src, row = t.get("src"), rows.get(part.get("row"))
        original = inputs[part["index"] - 1]
        return (src and not any(a.get("guide") or a.get("quantityReason") or any(r != src for r in a["refs"])
                                for a in (t, original))
                and (src["d"], src["p"]) not in excluded and numeric(t["n"]) and t["n"] > 0
                and row and row["lvl"] == "B" and row["posts"] == t["posts"]
                and row["cells"].get("n") == t["n"] and row["cells"]["what"] == t["what"].strip()
                and row["refs"] == [src] and check._stated([src], t["n"], boxes)
                and calculations.statement(part, src, boxes))

    def result(nr, entries, parts, post, raw):
        if (sorted(p["index"] for p in parts) != planned[nr]
                or not all(matches(nr, t, p["index"]) for t, p in entries)):
            return "partial", None
        if not {"add"} <= {p["role"] for p in parts} <= {"check", "add"}:
            return "role", None
        if (not all(stated(t, p) for t, p in entries)
                or any(Counter(map(encoded, r.get("qtyRefs", []))) != Counter(encoded(t["src"]) for t, _ in entries)
                       for r in (post, raw))):
            return "source", None
        labels = [scope(p)[-1] for p in parts if p["role"] == "add"]
        if len(set(labels)) != len(labels) or not calculations.same_scope(post, parts):
            return "scope", None
        if (any(sources[line(t["src"])] > 1 or charges[line(t["src"])] > 1 for t, _ in entries)
                or any(additions[scope(p)] > 1 for p in parts if p["role"] == "add")):
            return "overlap", None
        if (not same_quantity(post, raw) or raw["lvl"] != "R" or raw.get("quantityReason")
                or post.get("outside") or post.get("option")
                or not numeric(post["q"]) or post.get("estimate") or "%" in post["unit"] or post["t"] <= 0):
            return "post", None
        total = sum(Decimal(str(p["n"])) for p in parts if p["role"] == "add")
        if any(Decimal(str(p["n"])) != total for p in parts if p["role"] == "check"):
            return "conflict", total
        if Decimal(str(post["q"])) != total:
            return "delta", total
        if post["lvl"] != "R" or post.get("quantityReason"):
            return "post", None
        return "supported", total

    expected = {}
    for nr, entries in groups.items():
        if len(entries) > 1 or any("part" in t for t, _ in entries):
            parts = [p for _, p in entries]
            post = posts[nr]
            code, total = result(nr, entries, parts, post, checked_posts[nr])
            expected[nr] = {"parts": parts, "status": "supported" if code == "supported" else "open",
                            "code": code, "reason": calculations.REASONS[code], "unit": post["unit"],
                            "proposed": post["q"], "total": float(total) if total is not None else None,
                            "delta": float(Decimal(str(post["q"])) - total) if total is not None else None}
    return expected


def unreconciled(inputs, routes, delivered, checked_posts, bundle, calculations, boxes):
    """A contextual measure needs the separate source and decision checks in tally_routes."""
    planned, received, counts = defaultdict(set), defaultdict(list), defaultdict(list)
    for route in routes:
        for nr in route["posts"]:
            planned[nr].add(route["index"])
    for t in delivered:
        for nr in t["posts"]:
            received[nr].append(t)
    for table in bundle["tables"]:
        if table["id"] == "counts":
            for row in table["rows"]:
                for nr in row.get("posts", []):
                    counts[nr].append(row)
    posts = {p["nr"]: p for p in bundle["posts"]}

    def direct(t, route):
        if route["status"] == "reference":
            return True
        if route["status"] not in ("matched", "contextual") or len(route["delivered"]) != 1:
            return False
        nr, = route["delivered"]
        if nr in calculations:
            return calculations[nr]["status"] == "supported" and any(
                p["index"] == route["index"] for p in calculations[nr]["parts"])
        if planned[nr] - {route["index"]} or len(received[nr]) != 1 or len(counts[nr]) != 1:
            return False
        post, raw, row = posts[nr], checked_posts[nr], counts[nr][0]
        level = "B" if t.get("src") else "R"
        if (not same_quantity(post, raw) or not numeric(t["n"]) or t["n"] <= 0
                or t["n"] != post["q"] or t["n"] != row["cells"].get("n")
                or post["t"] <= 0 or "%" in post["unit"] or post.get("outside") or post.get("option")
                or post.get("estimate") or t.get("guide") or t.get("quantityReason")
                or received[nr][0].get("quantityReason") or raw["lvl"] != level
                or post["lvl"] != level or row["lvl"] != level):
            return False
        evidence = [t["src"]] if t.get("src") else t["refs"]
        for other in checked_posts.values():
            if other["nr"] != nr and any(
                    (a["d"], a["p"]) == (b["d"], b["p"])
                    and max(a["line"], b["line"]) <= min(a["endLine"], b["endLine"])
                    for a in evidence for b in other.get("qtyRefs") or other["refs"]):
                return False
        return (any(ref in (raw.get("qtyRefs") or raw["refs"]) for ref in evidence)
                and (level != "B" or check._stated(evidence, t["n"], boxes)))

    return [route["index"] for t, route in zip(inputs, routes, strict=True) if not direct(t, route)]


def review_measures(call, inputs, routes, delivered, bundle, boxes, workbooks):
    """Rebuild the second reading and source conflicts independently of the reported dispositions."""
    from pipeline import measurements, operations

    pending = [dict(t, index=r["index"]) for t, r in zip(inputs, routes, strict=True)
               if not r["posts"] and (t.get("src") or t["refs"])]
    parts = call["request"]["contents"][0]["parts"]
    sent = strict_json(parts[-2]["text"].removeprefix("KALKYL\n"))
    expected = strict_json(operations.part("KALKYL", pending, workbooks)["text"].partition("\n")[2])
    if encoded(sent.get("unassigned", [])) != encoded(expected):
        return False
    reviews = strict_json(call["answer"]).get("tallyReview", [])
    counts = Counter(i for g in reviews for i in g["indices"])
    votes = {i: g for g in reviews if all(1 <= j <= len(inputs) and counts[j] == 1 and not routes[j - 1]["posts"]
                                         for j in g["indices"]) for i in g["indices"]}
    priced = [r for r in bundle["krav"] if r["cat"] in check.PRICED or r["posts"]]
    charges = [*bundle["products"], *bundle["posts"]]
    linked = [x for x in [*bundle["flags"], *bundle["checklist"]] if x.get("posts")]
    used = {(r["d"], r["p"]) for r in references([priced, linked, charges, delivered, sent["tables"]])}
    table_id = "observations"
    while any(t["id"] == table_id for t in sent["tables"]):
        table_id += "-"
    rows = {r["id"]: r for table in bundle["tables"] if table["id"] == table_id for r in table["rows"]}
    for t, r in zip(inputs, routes, strict=True):
        if r["status"] not in ("aside", "unplanned"):
            continue
        i = r["index"]
        vote = votes.get(i, {})
        reason = operations.masked(vote.get("why", "")).strip()
        if reason:
            r["review"] = reason
        if vote.get("use"):
            r["reviewUse"] = vote["use"]
        row = rows.pop(f"t{i}")
        if row.get("posts") or row["cells"]["what"] != t["what"] or row["cells"]["how"] != t["how"]:
            return False
        if row["cells"]["value"] != str(t["n"]).replace(".", ","):
            return False
        if field := t.get("field"):
            original = t["src"]
            if (checked_ref(field, boxes) != field or field not in row["refs"] or original not in row["refs"]
                    or not check._stated([original], t["n"], boxes)):
                return False
            page = field["d"], field["p"]
            label = field["q"].splitlines()[0].strip()
            symbol = measurements.field_unit(label)
            overlap = any((s["d"], s["p"]) == page
                          and max(s["line"], ref["line"]) <= min(s["endLine"], ref["endLine"])
                          for j, q in enumerate(inputs, 1) if i != j
                          for s in references([q, {"src": q.get("field")}]) for ref in [field, *t["refs"]])
            first, second = measurements.reason_words(r["why"]), measurements.reason_words(reason)
            if (r.get("use") == vote.get("use") == "background" and symbol
                    and all(symbol not in measurements.unit(p["unit"]) and p["q"] != t["n"] for p in charges)
                    and page not in used and not overlap and all((s["d"], s["p"]) == page for s in t["refs"])
                    and r.get("referenceOnly") == label == vote.get("referenceOnly")
                    and min(len(first), len(second)) >= 4
                    and first - second and second - first):
                r["status"] = "reference"
        if (row["cells"]["use"] != ("Bakgrundsmått" if r["status"] == "reference" else "Kontrollera")
                or row["cells"]["why"] != " ".join(filter(None, (r["why"], reason)))):
            return False
    return not rows


def tally_routes(calls, frame, proof, audit, workbooks, bundle, boxes, intake):
    """Reconstruct dispatch and exact coverage from checked replies. An explanation alone earns no credit."""
    from pipeline import measurements, operations

    def key(t):
        return (t["what"], t["n"], encoded(t.get("src")), encoded(t.get("guide")), frozenset(map(encoded, t["refs"])))

    replies = proof["tallies"]
    inputs = measurements.fields([t for step in list_order(replies) for t in replies[step]], intake, boxes)
    counts = Counter(map(key, inputs))
    sections = {p["nr"]: p["sec"] for p in frame["outline"]}
    section_keys = [s["k"] for s in frame["sections"]]
    uses = defaultdict(list)
    delivered = [t for sec in section_keys for t in replies["posts-" + sec]]
    for t in delivered:
        if t["posts"] and t["what"].strip() and t["n"] is not None and (t.get("src") or t["refs"]):
            uses[key(t)].append(t["posts"])

    groups = frame.get("tallyPlan", [])
    purposes = {i: g.get("use") for g in groups for i in g["indices"]}
    assigned = Counter(i for g in groups for i in g["indices"])
    valid, invalid, disputed = {}, [], set()
    for pos, group in enumerate(groups, 1):
        indices, posts, why = group["indices"], group["posts"], operations.masked(group["why"]).strip()
        if (not indices or any(i < 1 or i > len(inputs) or assigned[i] > 1 for i in indices)
                or set(posts) - sections.keys() or len(set(posts)) != len(posts) or bool(posts) == bool(why)):
            invalid.append(pos)
            disputed.update(indices)
        else:
            valid.update(dict.fromkeys(indices, (posts, why, group.get("referenceOnly"))))

    scoped, expected = defaultdict(list), []
    for i, t in enumerate(inputs, 1):
        sourced = bool(t.get("src") or t["refs"])
        targets, why, field = valid.get(i, ([], "", None)) if sourced else ([], "", None)
        context = []
        for sec in section_keys:
            own = [nr for nr in targets if sections[nr] == sec]
            pages = proof["pages"]["posts-" + sec]
            if any((ref["d"], ref["p"]) in pages for ref in references(t)):
                context.append(sec)
            if own or sec in context:
                scoped[sec].append(dict(t, index=i, targets=own))
        identity = key(t)
        matches = uses[identity]
        if not sourced:
            status = "unsourced"
        elif t["n"] is None:
            status = "unknown"
        elif counts[identity] > 1 or len(matches) > 1:
            status = "ambiguous"
        elif i in disputed:
            status = "invalid"
        elif not matches:
            status = "aside" if why else "missing" if targets else "unplanned"
        elif not targets and not why:
            status = "contextual"
        else:
            status = "matched" if set(targets) == set(matches[0]) else "conflict"
        expected.append(dict(index=i, posts=targets, why=why, context=sorted(context), status=status,
                             delivered=[nr for match in matches for nr in match]))
        if why and field:
            expected[-1]["referenceOnly"] = field
        if why and purposes.get(i):
            expected[-1]["use"] = purposes[i]
    for sec in section_keys:
        parts = calls["posts-" + sec]["request"]["contents"][0]["parts"]
        ram = strict_json(parts[-2]["text"].removeprefix("RAM\n"))
        sent = operations.part("RAM", scoped[sec], workbooks)["text"].partition("\n")[2]
        if encoded(strict_json(sent)) != encoded(ram["tallies"]):
            return False
    if not review_measures(calls["review"], inputs, expected, delivered, bundle, boxes, workbooks):
        return False
    calculations = calculation_evidence(inputs, expected, delivered, proof["checked_posts"], bundle, boxes, intake, key)
    proof["calculations"] = calculations
    proof["unresolved_tallies"] = unreconciled(
        inputs, expected, delivered, proof["checked_posts"], bundle, calculations, boxes)
    return encoded(audit["tally_plan"]) == encoded({"observations": expected, "invalid": invalid})


def supply_reviews(bundle, calculations):
    """A verified installation quantity cannot settle who supplies the material. Require a separate internal flag."""
    posts = {p["nr"]: p for p in bundle["posts"] if p["nr"] in calculations}
    for item in bundle["products"]:
        linked = [posts[n] for n in item["posts"] if n in posts]
        if not linked:
            continue
        prefix = f"supply-{item['id']}"
        refs = item["refs"] + [r for p in linked for r in p.get("qtyRefs") or p["refs"]]
        expected = list(dict.fromkeys(map(encoded, refs)))
        if not any(f["id"].startswith(prefix) and not f["id"][len(prefix):].strip("-")
                   and f.get("internal") is True and f["kind"] == "notering" and f["posts"] == item["posts"]
                   and list(map(encoded, f["refs"])) == expected for f in bundle["flags"]):
            return False
    return True


def purchase_evidence(bundle):
    """Rebuild the final assumption and exact-repeat inventories after product quantity checks."""
    posts = {p["nr"]: p for p in bundle["posts"]}
    groups, assumed, undocumented = defaultdict(list), [], []

    def sources(refs):
        return sorted(tuple(r[k] for k in ("d", "p", "line", "endLine", "q")) for r in refs)

    def documented(item):
        if not item["refs"] or not numeric(item["q"]):
            return False
        estimate = item.get("estimate")
        if estimate is None and len(item["posts"]) == 1:
            p = posts[item["posts"][0]]
            if (p["lvl"] == "A" and not p.get("option") and not p.get("outside") and "%" not in p["unit"]
                    and p["unit"] == item["unit"] and p["q"] == item["q"]
                    and set(sources(item["refs"])).intersection(sources(p.get("qtyRefs") or p["refs"]))):
                estimate = p.get("estimate")
        return (estimate and estimate["basis"].strip() and estimate["q"] == item["q"]
                and 0 <= estimate["lo"] <= item["q"] <= estimate["hi"] and estimate["lo"] < estimate["hi"])

    for product in bundle["products"]:
        identity = (tuple(sorted(product["posts"])), tuple(sorted(product["materialIds"])),
                    product["name"], product["q"], product["unit"], tuple(sources(product["refs"])))
        groups[identity].append(product["id"])
        if product["lvl"] == "A":
            assumed.append(product["id"])
            if not documented(product):
                undocumented.append(product["id"])
    duplicates = sorted(k for keys in groups.values() if len(keys) > 1 for k in keys)
    return {"assumed_purchases": sorted(assumed), "undocumented_purchases": sorted(undocumented),
            "duplicate_purchases": duplicates}


def missing_materials(bundle, duplicates=()):
    """A positive line for one material cannot discharge its neighbours on the same post."""
    due = {r["id"]: r for r in bundle["krav"] if r["cat"] == "material"}
    covered = set()
    for item in bundle["products"]:
        links = item["materialIds"]
        if len(set(links)) != len(links):
            raise ValueError("repeated material")
        for key in links:
            numbers = set(due[key]["posts"]).intersection(item["posts"])
            if not numbers:
                raise ValueError("unrelated material")
            if (item["id"] not in duplicates and numeric(item.get("q")) and item["q"] > 0
                    and item["lvl"] != "SM" and item["refs"]
                    and due[key]["refs"]):
                covered.update((nr, key) for nr in numbers)
    included = {p["nr"] for p in bundle["posts"] if not p.get("outside") and p["lvl"] != "EXT"}
    missing = defaultdict(list)
    for key, row in due.items():
        for nr in row["posts"]:
            if nr in included and (nr, key) not in covered:
                missing[nr].append(key)
    return {nr: sorted(keys) for nr, keys in missing.items()}


def unavailable_posts(bundle, *, missing=None):
    """Independently follow delivered quantities, purchases and earlier percentage bases in calculation order."""
    material = {nr for r in bundle["krav"] if r["cat"] == "material" for nr in r["posts"]}
    bought = {nr for p in bundle["products"] if numeric(p.get("q")) and p["q"] > 0 for nr in p["posts"]}
    unpurchased = material - bought if missing is None else set(missing)
    sections, unavailable = defaultdict(list), {}
    for post in bundle["posts"]:
        nr, qty, time = post["nr"], post["q"], post["t"]
        if post.get("outside") or post["lvl"] == "EXT":
            unavailable[nr] = "outside"
            continue
        if post["lvl"] in ("SM", "SP") or not numeric(time) or (post["unit"] != "%" and not numeric(qty)):
            unavailable[nr] = "missing"
        elif time <= 0 or (numeric(qty) and qty <= 0):
            unavailable[nr] = "zero"
        elif nr in unpurchased:
            unavailable[nr] = "purchase"
        elif post["unit"] == "%":
            base = post.get("pctOf") or {}
            previous = {n for numbers in sections.values() for n in numbers}
            named, groups = base.get("posts", []), base.get("secs", [])
            if (not (named or groups) or any(n not in previous or n in unavailable for n in named)
                    or any(not sections[s] or any(n in unavailable for n in sections[s]) for s in groups)):
                unavailable[nr] = "base"
        sections[post["sec"]].append(nr)
    return unavailable


def quantities(bundle, report, out, answers, proof, *, quality=False):
    posts = bundle["posts"]
    total, levels, sections = hours(posts)
    checks = out["checks"]
    checks["hours_match_report"] = (round(total, 1) == report["hours"] and len(posts) == report["posts"]
                                    and {k: round(h, 1) for k, h in levels.items()} == report["hours_by_lvl"]
                                    and {k: round(h, 1) for k, h in sections.items()} == report["hours_by_section"])
    rows = [k for k in bundle["krav"] if k["cat"] in PRICED]
    nrs = {p["nr"] for p in posts}
    unmapped = sum(not (k.get("posts") or k.get("why", "").strip()) or not set(k.get("posts") or []) <= nrs
                   for k in rows)
    products = sum(not p.get("posts") or not set(p["posts"]) <= nrs for p in bundle["products"])
    checks["linked"] = (not unmapped and not products and not report["integrated"]["unmapped"]
                        and not report["requirements"]["unknown_ids_named"]
                        and not report["requirements"]["open"] and len(nrs) == len(posts))
    missing = [p["nr"] for p in posts if p["lvl"] == "SM" or (p["q"] is None and p["unit"] != "%")]
    purchases = purchase_evidence(bundle) if quality else {}
    purchase_gaps = missing_materials(bundle, purchases["duplicate_purchases"]) if quality else None
    unavailable = unavailable_posts(bundle, missing=purchase_gaps)
    closing = report["integrated"].get("closing", {})
    quantified = nrs - unavailable.keys()
    checks["availability"] = (closing["unavailable"] == unavailable if "unavailable" in closing else
                              not any(reason in ("purchase", "base", "zero") for reason in unavailable.values()))
    if quality:
        # A supplied bundle could promote an unsupported purchase and change both its counts and review flags.
        # Compare final levels with the independent rebuild, including after the last source downgrade.
        levels_checked = {p["id"]: p["lvl"] for p in proof.get("checked", {}).get("products", [])}
        checks["purchase_evidence"] = (
            all(closing.get(k) == v for k, v in purchases.items())
            and levels_checked == {p["id"]: p["lvl"] for p in bundle["products"]})
        checks["supply_review"] = supply_reviews(bundle, proof.get("calculations", {}))
        checks["availability"] &= closing["missing_materials"] == purchase_gaps
        checks["availability"] &= checks["purchase_evidence"] and checks["supply_review"]
    extraction = sum(len(a["tallies"]) for step, a in answers.items() if stage(step) == "list")
    frame = answers["frame"]
    raw = [p for a in answers.values() for p in a.get("posts", [])]
    # The last source check can downgrade a stated quantity. Count those late flags even
    # if the file lost their inventory. Older writers only have the original post evidence.
    shared = {r["id"]: r for table in bundle["tables"] if table["id"] == "shared" for r in table["rows"]}
    assumptions = set(closing.get("assumptions", [])) | set(proof.get("assumptions", []))
    for p in [*raw, *posts]:
        basis = (p.get("basis") or "").strip()
        estimate = p.get("estimate") or {}
        if p["lvl"] != "A":
            continue
        if basis in shared:
            row = shared[basis]
            cells = row["cells"]
            low, high, value = (cells.get(k) for k in ("lo", "hi", "value"))
            if not (row["lvl"] == "A" and p["nr"] in row["posts"] and (cells.get("basis") or "").strip()
                    and all(numeric(n) for n in (low, high, value)) and 0 <= low <= value <= high and low < high
                    and (p["q"], p["unit"]) == (value, cells.get("unit"))):
                assumptions.add(p["nr"])
            continue
        if (not (basis or (estimate.get("basis") or "").strip())
                or (p["unit"] != "%" and not (estimate and estimate["lo"] < estimate["hi"]))):
            assumptions.add(p["nr"])
    omissions = closing.get("unresolved_tallies")
    checks["assumptions_documented"] = not assumptions
    checks["extracted_tallies_resolved"] = (omissions == [] if omissions is not None else None if extraction else True)
    if quality:
        checks["assumptions_documented"] &= checks["purchase_evidence"] and not purchases["undocumented_purchases"]
        checks["tally_reconciliation"] = ("unresolved_tallies" in proof
                                          and encoded(omissions) == encoded(proof["unresolved_tallies"])
                                          and encoded(closing.get("calculations")) == encoded(
                                              proof.get("calculations") or None))
        checks["extracted_tallies_resolved"] = (
            checks["tally_routes"] and checks["tally_reconciliation"] and not omissions)
    priced = [r["id"] for r in rows if quantified.intersection(r["posts"])]
    aside = [r["id"] for r in rows if r["status"] == "ej" and r.get("why", "").strip() and not r["posts"]]
    unresolved = [r["id"] for r in rows if r["id"] not in aside and r["id"] not in priced]
    dispositions = {"missing_quantities": missing, "quantified": priced, "set_aside": aside, "unresolved": unresolved}
    expected = [{k: r[k] for k in ("id", "cat")} for r in bundle["krav"]]
    summary = check.take(expected, [dict(p) for p in posts], frame["outline"], frame["aside"])
    checks["requirement_totals"] = summary == report["requirements"]
    checks["quantities_resolved"] = not purchase_gaps and all(reason == "outside" for reason in unavailable.values())
    checks["dispositions"] = (not unresolved and all(report["integrated"][k] == v for k, v in dispositions.items())
                              and all(all(r.get(k) == e.get(k) for k in ("posts", "status", "why"))
                                      for r, e in zip(bundle["krav"], expected, strict=True)))
    if quality:
        checks["quantities_resolved"] &= not purchases["duplicate_purchases"]
        reasons = {r["id"]: unavailable[r["posts"][0]] if r["posts"] else "unassigned"
                   for r in rows if r["id"] in unresolved}
        review = {"unresolved": reasons, "missingMaterials": purchase_gaps,
                  "unresolvedTallies": len(proof.get("unresolved_tallies", closing["unresolved_tallies"])),
                  "assumedPurchases": len(purchases["assumed_purchases"]),
                  "undocumentedAssumptions": len(assumptions)}
        if proof.get("calculations"):
            review["calculations"] = proof["calculations"]
        checks["quality_review"] = encoded(bundle.get("qualityReview")) == encoded(review)
        checks["extracted_tallies_resolved"] &= checks["quality_review"]
        checks["dispositions"] &= checks["quality_review"]
    checks["pricing_delivered"] = not rows or bool(priced)
    checks["nonempty"] = total > 0 and bool(priced) and bool(posts)
    assigned = {o["nr"]: sorted(o["krav"]) for o in frame["outline"]}
    checks["post_assignments"] = all(isinstance(p.get("krav"), list) and sorted(p["krav"]) == assigned.get(p["nr"])
                                     for p in raw)
    # The source checker can lower the support level. It cannot change the measured quantity or unit time.
    keys = ("nr", "sec", "name", "q", "unit", "t", "outside", "pctOf")
    checks["post_quantities"] = (
        Counter(p["nr"] for p in frame["outline"]) == Counter(p["nr"] for p in posts)
        and Counter(json.dumps([p.get(k) for k in keys], sort_keys=True) for p in raw)
        == Counter(json.dumps([p.get(k) for k in keys], sort_keys=True) for p in posts))
    proxy = sum(numeric(p.get("q")) and p["q"] != 1 and bool(p.get("unit")) and p["unit"] != "h" for p in posts)
    timed = sum(numeric(p.get("q")) and numeric(p.get("t")) for p in posts)
    checks["proxy_198"] = bool(posts) and proxy * 81 >= len(posts) * 63
    checks["quantity_and_time_208"] = bool(posts) and timed * 100 >= len(posts) * 78
    out["estimate"] = {"priced_rows": len(rows), "unmapped": unmapped, "unlinked_products": products,
                       "contract_terms": sum(k["cat"] == "villkor" for k in bundle["krav"]),
                       "hours": measure_number(total), "assumed_hours": round(levels.get("A", 0), 1),
                       "supported_hours": round(levels.get("B", 0) + levels.get("R", 0), 1),
                       "missing_quantities": len(missing), "actually_priced": len(priced),
                       "unavailable": Counter(unavailable.values()), "extracted_tallies": extraction,
                       "unsupported_assumptions": len(assumptions),
                       "unresolved_tallies": (len(proof["unresolved_tallies"]) if "unresolved_tallies" in proof
                                              else len(omissions) if omissions is not None else None),
                       "set_aside": len(aside), "unresolved": len(unresolved),
                       "outside": sum(bool(p.get("outside")) for p in posts), "posts": len(posts),
                       "proxy_198": proxy, "quantity_and_time_208": timed}
    out["estimate"].update({k: len(v) for k, v in purchases.items()})
    # A section number may be reused for unrelated work in another reading.
    by_name = {(s["name"], s.get("group"), s.get("scope")): sections.get(s["k"], 0) for s in bundle["sections"]}
    keys = {s["k"] for s in bundle["sections"]}
    checks["sections_identified"] = (len(by_name) == len(keys) == len(bundle["sections"])
                                      and set(sections) <= keys and bool(keys))
    return by_name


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
    sections = {s["k"] for s in answers.get("frame", {}).get("sections", [])}
    out["checks"]["stage_coverage"] = (
        {"list", "frame", "posts", "review"} <= kinds.keys() and bool(sections)
        and "frame" in calls and "review" in calls and kinds["frame"] == kinds["review"] == 1
        and {"posts-" + k for k in sections} == {s for s in calls if stage(s) == "posts"}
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


def encoded(value):
    """JSON identity distinguishes a count of one from a boolean and preserves duplicate occurrences."""
    return json.dumps(value, sort_keys=True, allow_nan=False)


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
        checked, _ = evidence.resolve(answer, boxes, allowed, step, reused=reused, redacted=frozenset(workbooks),
                                      **({"quality": True} if quality else {}))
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


def digest(value, length):
    return isinstance(value, str) and len(value) == length and set(value) <= set("0123456789abcdef")


def frozen_manifest(files, scan):
    which = "scan" if scan else "native"
    if (not files or len({f["d"] for f in files}) != len(files) or sum(f["pages"] for f in files) != 402
            or any(type(f["pages"]) is not int or f["pages"] < 0 or not digest(f[which], 64) for f in files)):
        raise ValueError("invalid frozen manifest")
    return sorted((f["d"], f[which], f["pages"]) for f in files)


def measure(run: Path, obs: dict, scan: bool, detail: bool, manifest=None, commit=None):
    out = {"checks": {}, "gaps": []}
    gaps, checks = out["gaps"], out["checks"]

    def read(name):
        try:
            data = load(run / name)
            if not isinstance(data, dict):
                raise ValueError
            return data
        except BAD_DATA:
            gaps.append(f"missing or invalid {name}")
            return {}

    report, meta, intake, bundle = (read(name) for name in ("report.json", "run.json", "intake.json", "bundle.json"))
    events = lines(run / "events.jsonl", gaps)
    ledger = lines(run / "attempts.jsonl", gaps)
    names = records(run)
    settings, invocations = meta.get("settings", {}), meta.get("invocations") or []
    fast = fast_reading(settings)
    try:
        quality = quality_reading(settings)
    except ValueError:
        quality = False
        gaps.append("invalid quality reading settings")
    calls, answers, configs, incomplete, splits = read_calls(run, names, out, intake if fast else None, quality=quality)
    inherited = len(list((run / "inherited").glob("*.jsonl")))
    out["records"]["inherited_ledgers"] = inherited
    checks["producer_replay"] = checks["request_inputs"] = None
    checks["dependencies"] = checks["committed_splits"] = None
    barriers = None
    if report.get("integrated"):
        try:
            audit = report["integrated"]
            if fast:
                barriers = form_barriers(intake, answers)
            checks["dependencies"] = dependencies(calls, audit, barriers)
            markers = {p.stem: load(p) for p in (run / "splits").glob("*.json")}
            checks["committed_splits"] = split_evidence(calls, splits, markers, audit)
        except BAD_DATA:
            gaps.append("invalid dependencies or split evidence")
    runs = [e for e in events if e.get("step") == "run"]
    checks["finished"] = bool(report and bundle and names and report.get("calls") == names and runs
                              and runs[-1]["event"] == "end" and runs[-1].get("outcome") == "done"
                              and invocations and invocations[-1]["outcome"] == "done")
    checks["fresh"] = bool(not inherited and not meta.get("from") and len(invocations) == 1 and len(runs) == 2
                           and runs[0]["event"] == "start" and invocations[0]["intake"]
                           and invocations[0]["requests"] >= len(calls) > 0
                           and settings.get("integrated") and report.get("integrated")
                           and run.name == meta.get("run_id") == report.get("run_id")
                           and run.parent.name == meta.get("slug") == report.get("slug")
                           and not intake.get("masked") and not settings.get("mask_amounts")
                           and workbook.current_intake(intake))
    if fast:
        pilot = settings["integrated"]
        checks["fresh"] &= (pilot.get("experiment") == "reading-200-v1" and settings.get("model") == FAST_MODEL
                            and settings.get("thinking") == pilot.get("extract_thinking") == "low"
                            and not any(r.get("kind") == "embed" or r.get("model") == "gemini-embedding-2"
                                        for r in ledger))
    first_fail = next((e for e in events if e["event"] == "fail"), None)
    if first_fail:
        checks["finished"] = False
        out["first_failed_stage"] = stage(first_fail["step"])
    private = {"settings": {k: v for k, v in settings.items() if k != "tender"}, "commit": obs.get("commit"),
               "configs": configs, "calls": set(names.values()), "id": run.name}
    checks["candidate_commit"] = (digest(commit, 40) and obs.get("commit") == commit
                                  if commit is not None and obs.get("commit") else None)
    checks["frozen_manifest"] = checks["attempt_links"] = checks["causal_order"] = None
    if ledger and report:
        try:
            checks["attempt_links"] = trace_matches(ledger, calls, incomplete, meta, report, events)
            if checks["attempt_links"]:
                checks["causal_order"] = chronological(ledger, calls, incomplete, barriers)
                private["invocation"] = ledger[0]["invocation"]
                private["ids"] = {r["id"] for r in ledger if r["event"] == "start"}
                private["clock"] = (timestamp(ledger[0]), timestamp(ledger[-1]))
                private["meter"] = (ledger[0].get("spent_usd"), ledger[-1].get("spent_usd"))
        except BAD_DATA:
            gaps.append("missing or inconsistent answer traces")
    try:
        timing(events, ledger, meta, report, obs, scan, out, calls, incomplete, bundle)
    except BAD_DATA:
        gaps.append("invalid timing evidence")
    try:
        attempts(ledger, calls, out, detail, events, fast=fast)
    except BAD_DATA:
        gaps.append("invalid attempt ledger or usage")
    if report and bundle:
        try:
            private["manifest"] = coverage(intake, bundle, answers, report["integrated"], out)
            if manifest is not None:
                checks["frozen_manifest"] = private["manifest"] == frozen_manifest(manifest, scan)
        except BAD_DATA:
            gaps.append("invalid or missing page or row assignments")
        try:
            boxes = line_boxes(run, bundle)
        except BAD_DATA:
            gaps.append("invalid or missing numbered line inventory")
            boxes = {}
        redacted, extras = set(), {}
        try:
            redacted = {f["id"] for f in intake["files"] if f["kind"] == "xlsx"}
            if quality:
                extras = page_breaks(calls, answers, intake, boxes)
            origins(bundle, answers, report, boxes, out, redacted, fast=fast, extras=extras)
        except (*BAD_DATA, ImportError):
            checks["row_origins"] = False
            gaps.append("invalid row evidence")
        try:
            checks["request_inputs"] = requests_match(calls, answers, bundle, report["integrated"],
                                                       fast=fast, boxes=boxes, workbooks=redacted, quality=quality,
                                                       extras=extras, intake=intake)
        except (*BAD_DATA, ImportError):
            gaps.append("missing or invalid request inputs")
        proof = {}
        if checks["finished"] and settings.get("integrated") and boxes:
            try:
                checks["producer_replay"] = producer_matches(
                    run, bundle, report, intake, boxes, calls, incomplete, proof)
            except Exception:
                # The reader can stop on incompatible records, missing artifacts or invalid answers.
                # Its exceptions contain private paths and tender text. No partial replay is evidence.
                gaps.append("offline producer replay unavailable or incomplete")
        if checks["request_inputs"]:
            checks["request_inputs"] = proof.get("scope", checks["producer_replay"])
        effective = answers
        if quality:
            try:
                effective = corrected_answers(answers, bundle, report)
                checks["local_corrections"] = True
            except BAD_DATA:
                checks["local_corrections"] = False
                gaps.append("unverified local correction")
            try:
                checks["tally_routes"] = tally_routes(calls, answers["frame"], proof, report["integrated"],
                                                      redacted, bundle, boxes, intake)
            except (*BAD_DATA, ImportError):
                checks["tally_routes"] = False
            if not checks["tally_routes"]:
                gaps.append("unverified quantity routing")
        try:
            private["sections"] = quantities(bundle, report, out, effective, proof, quality=quality)
        except BAD_DATA:
            gaps.append("invalid or missing estimate")
        try:
            delivered(bundle, effective, report, boxes, redacted, checks, proof, quality=quality)
        except BAD_DATA:
            gaps.append("missing or invalid delivery evidence")
        try:
            private["labels"], private["cells"] = fields(bundle, report, answers, out, boxes, intake, calls,
                                                         quality=quality)
        except (*BAD_DATA, ImportError):
            gaps.append("invalid or missing form inventory")
        try:
            sources(run, answers, bundle, report, out, boxes, incomplete, proof)
        except BAD_DATA:
            gaps.append("invalid or missing source evidence")
    return out, private


EVIDENCE = (
    "finished", "fresh", "attempt_links", "causal_order", "server_timing", "dependencies", "committed_splits",
    "stage_coverage", "page_coverage", "page_assignments", "summaries", "request_inputs", "producer_replay",
    "charges_reconciled", "pilot_within_cap", "hours_match_report", "requirement_totals", "row_origins",
    "post_quantities", "post_assignments", "support_levels", "dispositions", "form_candidates",
    "pricing_delivered", "form_delivered", "linked", "verified_sources", "failed_source_inventory",
    "availability", "quantities_resolved", "assumptions_documented", "extracted_tallies_resolved",
    "posts_delivered", "products_delivered", "tallies_delivered", "flags_delivered", "checklist_delivered",
)


def fresh_trial(run):
    """The five release scorecards have their own scope and sizes. Require fresh evidence for each."""
    try:
        out, data = measure(run, {}, False, False)
        required = EVIDENCE
        if fast_reading(data["settings"]):
            # A scorecard has no browser observation. The server alone can already disprove the time target.
            if out["checks"]["upload_to_open"] is False:
                return False
            required = (*EVIDENCE, "gateway_within_5_usd", "sources_within_1_in_200")
        return not out["gaps"] and all(out["checks"].get(k) for k in required)
    except BAD_DATA:
        return False


def spread(values, *, allow_zero=False):
    if not values or max(values) <= 0 or (not allow_zero and min(values) <= 0):
        return None
    difference = max(values) - min(values)
    return {"by_mean": difference * len(values) / sum(values), "by_max": difference / max(values)}


def compare(results):
    runs, data = zip(*results, strict=True)
    first, checks = data[0], {}
    out: dict = {"checks": checks}
    distinct = len(set.union(*(d["calls"] for d in data))) == sum(len(d["calls"]) for d in data)
    checks["three_fresh_runs"] = (len(runs) == 3 and distinct and len({d["id"] for d in data}) == 3
                                  and all(r["checks"].get("fresh") and r["checks"].get("finished") for r in runs))
    checks["independent_attempts"] = None
    if len(runs) == 3 and all(d.get("ids") and all(numeric(v) for v in d["meter"]) for d in data):
        checks["independent_attempts"] = (
            len({d["invocation"] for d in data}) == 3
            and len(set.union(*(d["ids"] for d in data))) == sum(len(d["ids"]) for d in data)
            and all(a["clock"][1] < b["clock"][0] and a["meter"][1] <= b["meter"][0]
                    for a, b in pairwise(data)))
    if checks["three_fresh_runs"]:
        checks["three_fresh_runs"] = checks["independent_attempts"]
    for key in ("commit", "manifest", "settings"):
        checks[f"same_{key}"] = (all(d[key] == first[key] for d in data)
                                 if len(runs) >= 2 and all(d.get(key) for d in data) else None)
    shared = {}
    checks["same_configs"] = (all(shared.setdefault(k, v) == v for d in data for k, v in d["configs"].items())
                              if len(runs) >= 2 and all(d["configs"] for d in data) else None)
    comparable = all(checks.values()) and all(not r["gaps"] and all(r["checks"].get(k) for k in (
        *EVIDENCE, "candidate_commit", "frozen_manifest", "integrated_calls")) for r in runs)
    for key, rule in (("priced_rows", "by_mean"), ("actually_priced", "by_mean"), ("hours", "by_max")):
        values = [r["estimate"][key] for r in runs if "estimate" in r]
        stats = out[key] = (spread(values, allow_zero=key == "actually_priced")
                            if len(values) == len(runs) >= 2 else None)
        checks[f"{key}_within_10_percent"] = stats[rule] <= 0.1 if stats and comparable else None
        if key == "actually_priced" and 0 in values:
            checks["actually_priced_within_10_percent"] = False
    for kind in ("labels", "cells"):
        checks[f"same_{kind}"] = None
        if len(runs) >= 2 and all(d.get(kind) for d in data):
            baseline = first[kind]
            out[kind] = [{"missing": (baseline - d[kind]).total(), "added": (d[kind] - baseline).total()}
                         for d in data[1:]]
            if (all(r["checks"].get("form_retained") for r in runs)
                    and (kind == "labels" or all(r["checks"].get("cell_addresses") for r in runs))):
                checks[f"same_{kind}"] = all(d[kind] == baseline for d in data)
    checks["sections_within_20_percent"] = None
    if len(runs) >= 2 and all(d.get("sections") for d in data):
        groups = [d["sections"] for d in data]
        common = set.intersection(*(set(g) for g in groups))
        large = [[g[k] for g in groups] for k in sorted(common, key=str) if max(g[k] for g in groups) > 150]
        unmatched = [len(g.keys() - common) for g in groups]
        out["sections"] = {"unmatched": unmatched, "unmatched_hours": [sum(g[k] for k in g.keys() - common)
                                                                      for g in groups], "above_150": large}
        if not any(unmatched) and comparable and all(r["checks"]["sections_identified"] for r in runs):
            checks["sections_within_20_percent"] = all(min(v) > 0 and max(v) - min(v) <= max(v) * 0.2 for v in large)
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("runs", type=Path, nargs="+")
    parser.add_argument("--scan", action="store_true")
    parser.add_argument("--per-request", action="store_true")
    parser.add_argument("--observations", type=Path)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--commit")
    args = parser.parse_args(argv)
    if args.scan and len(args.runs) != 1:
        parser.error("measure one scan separately")
    try:
        obs = load(args.observations) if args.observations else {}
        manifest = load(args.manifest) if args.manifest else None
        results = [measure(path, obs.get(path.name, {}), args.scan, args.per_request, manifest, args.commit)
                   for path in args.runs]
        report = {"input": "scan" if args.scan else "native", "runs": [r for r, _ in results],
                  "unverified": UNVERIFIED, "quality_verified": None, "release_verified": None}
        groups = list(report["runs"])
        if not args.scan:
            report["comparison"] = compare(results)
            groups.append(report["comparison"])
        print(json.dumps(report, indent=2, allow_nan=False))
        return int(any(g.get("gaps") or not all(g["checks"].values()) for g in groups))
    except BAD_DATA:
        sys.exit("Invalid run or observation data. Check file formats and numeric values.")


if __name__ == "__main__":
    sys.exit(main())
