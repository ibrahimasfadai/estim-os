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
from datetime import datetime
from itertools import pairwise
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ai_gateway.serve import ZONE, price  # noqa: E402
from eval.quantities import calculation_evidence as calculation_evidence  # noqa: E402
from eval.quantities import quantities, tally_routes  # noqa: E402
from eval.replay import OUTPUT as OUTPUT  # noqa: E402
from eval.replay import (  # noqa: E402
    coverage,
    delivered,
    dependencies,
    producer_matches,
    read_calls,
    requests_match,
    split_evidence,
    timing,
)
from eval.replay import fast_inputs as fast_inputs  # noqa: E402
from eval.scorecard import (  # noqa: E402
    FAST_MODEL,
    fast_reading,
    quality_reading,
    strict_json,
    usage,
)
from eval.scorecard import fast_generation as fast_generation  # noqa: E402
from eval.sources import (  # noqa: E402
    BAD_DATA,
    corrected_answers,
    fields,
    line_boxes,
    load,
    measure_number,
    numeric,
    origins,
    page_breaks,
    sources,
    stage,
    timestamp,
)
from eval.sources import checked_ref as checked_ref  # noqa: E402
from eval.sources import workbook_cell as workbook_cell  # noqa: E402
from pipeline import check as check  # noqa: E402
from pipeline import workbook  # noqa: E402
from pipeline.read import TRIES, records  # noqa: E402

PRICES = load(ROOT / "ai_gateway" / "model_prices.json")["prices"]
UNVERIFIED = [
    "Independent form_acceptance.py comparison against the frozen inventory including all 72 price cells "
    "and individual missing, extra, duplicate or misclassified positions",
    "106/108 core obligations, partial and unpriced matches, 111 contract terms and 30 sampled pages",
    "Duplicate pricing, supply responsibility, disposition reasons and held-out decision labels",
    "100 matched highlights, altered digits, 50-page picture audit and scan placement controls",
    "Browser source checks and preview parity, five fresh scorecards and estimator review",
    "Separate closing time and uncached cost (180 s, $1.50) overlap extraction and posts",
]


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
                checks["tally_routes"] = tally_routes(calls, effective["frame"], proof, report["integrated"],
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
                                                         quality=quality, incomplete=incomplete)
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
