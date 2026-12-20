"""Offline evaluation of an invented integrated reading. All evidence, including the meter, lives under tmp_path."""
import hashlib
import json
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from eval import whole  # noqa: E402
from pipeline import load, save  # noqa: E402
from pipeline.read import records  # noqa: E402

GENERATE = "gemini-4-hydrogen"
EMBED = "gemini-embedding-2"
DECIDE = "gemini-decision-2"
TEST_RATES = [{"model": model, "starts_on": "2026-12-01", "input": rate, "cached_input": cache, "output": output}
              for model, rate, cache, output in [(GENERATE, 1.65, 0.0825, 8.25), (DECIDE, 0.11, 0, 0),
                                                 (EMBED, 0.20, 0, 0)]]
REF = {"d": "D1", "p": 1, "line": 2, "endLine": 2, "q": "Lampor 12"}
USAGE = {"prompt": 1000, "cached": 500, "output": 20, "thoughts": 10}


def at(t):
    return (datetime(2026, 12, 18, tzinfo=UTC) + timedelta(seconds=t)).isoformat()


def event(t, what, **data):
    return {"at": at(t), "event": what, **data}


def meter(phase, spent, held: float = 0):
    return event(1 if phase == "before" else 450, "experiment", phase=phase, experiment="reading-200-v1",
                 spent_usd=spent, held_usd=held, limit_usd=10)


def pair(step, key, t, status=200, u=USAGE, model=GENERATE, kind="generate", **kw):
    tags = {"step": step, "id": key, "kind": kind, "model": model}
    return [event(t, "start", **tags), event(t + 1, "end", **tags, status=status, seconds=1, **kw,
                                             **({"usage": u} if u else {}))]


def write_lines(path, rows):
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))


MANIFEST = [{"d": "D1", "native": "b" * 64, "scan": "c" * 64, "pages": 402}]
COMMIT = "a" * 40


def obs(opened=600, n=1):
    start = (n - 1) * 1000
    return {"upload_started": at(start - 5), "upload_finished": at(start - 1), "result_opened": at(start + opened - 5),
            "preview_opened": at(start + 100), "commit": COMMIT}


def read_lines(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def refresh(run):
    """Update the producer totals and hashes so a mutation must fail on the actual evidence."""
    report = load(run / "report.json")
    ledger = read_lines(run / "attempts.jsonl")
    names = records(run)
    calls = [load(run / "calls" / name) for name in names]
    bad = [load(f) for f in sorted((run / "calls").glob("*.incomplete.json"))]
    report["asked_again"] = [{k: c[k] for k in ("step", "finish", "seconds", "usage") if k in c} for c in bad]
    report["integrated"]["dependencies"] = {c["step"]: c["takes"] for c in calls}
    report["integrated"]["failed_dropped"] = [
        {k: c[k] for k in ("step", "attempt_ids", "dropped")} for c in bad if c.get("dropped")]
    ends = [r for r in ledger if r["event"] == "end"]
    report["integrated"]["attempts"] = {
        "started": sum(r["event"] == "start" for r in ledger), "finished": len(ends),
        "without_usage": sum("usage" not in r for r in ends),
        "known_tokens": {k: sum(r.get("usage", {}).get(k, 0) for r in ends) for k in USAGE},
        "experiment": [r for r in ledger if r["event"] == "experiment"]}
    report.update(calls=names, requests=len(calls), tokens={k: sum(r["usage"][k] for r in calls) for k in USAGE})
    save(run / "report.json", report)
    meta = load(run / "run.json")
    meta["invocations"][0]["requests"] = len(calls) + len(bad)
    save(run / "run.json", meta)


def sync_step_events(run):
    events = read_lines(run / "events.jsonl")
    attempts = read_lines(run / "attempts.jsonl")
    events = [r for r in events if whole.stage(r["step"]) not in whole.OUTPUT]
    for step in sorted({r["step"] for r in attempts if r.get("kind") == "generate"}):
        rows = [r for r in attempts if r.get("step") == step]
        events.extend([{"at": rows[0]["at"], "step": step, "event": "start"},
                       {"at": rows[-1]["at"], "step": step, "event": "end"}])
    write_lines(run / "events.jsonl", sorted(events, key=lambda e: e["at"]))


def test_all_token_categories_are_summed_from_a_single_pass_over_the_ledger():
    assert whole.totals({"usage": USAGE} for _ in range(3)) == {k: 3 * v for k, v in USAGE.items()}


@pytest.fixture(autouse=True)
def candidate(monkeypatch, request):
    # The small test writer below has no real intake, PDF, schemas, or sidecars. Isolate the
    # independent evaluator checks from producer reconstruction. A separate test exercises failure
    # without this double, and the integrated producer fixture exercises genuine reconstruction.
    if "pilot" not in request.fixturenames:
        monkeypatch.setattr(whole, "producer_matches", lambda *args: True)
    monkeypatch.setattr(whole, "PRICES", TEST_RATES)
    # This checkout also runs before the independent anchored checker lands.
    if not hasattr(whole.check, "place"):
        def place(ref, boxes):
            page = boxes[ref["d"]][ref["p"] - 1]
            return (ref["p"], ref["q"]) if ref["q"] == page[ref["line"] - 1][-1] else None
        monkeypatch.setattr(whole.check, "place", place, raising=False)


def reading(folder, n=1, labels=("Pris", "Pris", "Belopp"), cells=("A1", "A2", "B1"), rows=10,
            hours: float = 200, section="Ljus"):
    run = folder / f"private-{n}"
    shift = (n - 1) * 1000
    identity = {"run_id": run.name, "run": f"{run.parent.name}/{run.name}", "invocation": f"job{n}"}
    pages = [{"d": "D1", "p": p, "summary": "Privat", "bild": True, "form": p == 1} for p in range(1, 403)]
    save(run / "intake.json", {"files": [{"id": "D1", "kind": "pdf", "sha256": "b" * 64, "pages": pages}]})
    save(run / "b/lines/D1.json", [[[0, 0, 1, 1, "Lampor 13"], [0, 1, 1, 1, "Lampor 12"]]] + [[]] * 401)
    items = [{"id": f"K{i + 1}", "text": f"Krav {i + 1}", "cat": "arbete", "refs": [REF],
              "status": "kalkyl", "posts": ["1.1"]} for i in range(rows)]
    posts = [{"nr": "1.1", "sec": "1", "q": 2, "unit": "st", "t": hours / 2, "lvl": "A", "refs": [REF],
              "estimate": {"lo": 1, "q": 2, "hi": 3, "basis": "Erfarenhet"}}]
    form = [{"section": "Privat", "label": k, "kind": "price", "refs": [REF], "cell": c}
            for k, c in zip(labels, cells, strict=True)]
    checked, _ = whole.check.form(form)
    review = {"flags": [{"refs": [REF]}], "checklist": [{"refs": [REF]}]}
    articles = [{"id": "P1", "name": "Lampa", "refs": [REF], "posts": ["1.1"]}]
    tally = {"what": "Lampor", "n": 2, "how": "Angivet"}
    scores = {k["id"]: 0.8 for k in items} or {"K1": 0.8}
    frame = {"sections": [{"k": "1", "name": section}], "meta": {}, "overview": {}, "crew": {}, "pages": {},
             "outline": [{"nr": "1.1", "krav": [k["id"] for k in items]}], "tables": [], "fill": [], "aside": []}
    save(run / "bundle.json", {**review, **frame, "krav": items, "posts": posts,
                               "products": [dict(articles[0], id="1/P1")], "anbud": checked,
                               "tables": [{"id": "counts", "rows": [{"refs": [REF], "cells": tally}]}],
                               "docs": [{"id": "D1", "pages": pages}]})
    answers: dict = {f"list-{1 + i // 7}": {"sidor": pages[i:i + 7], "krav": items if i == 0 else [],
                                                        "docs": [{"id": "D1", "pages": pages[i:i + 7]}],
                                                        "tallies": []}
                     for i in range(0, 402, 7)}
    answers.update({"frame": frame, "form-1": {"form": form}, "review": review,
                    "posts-1": {"posts": [dict(posts[0], krav=frame["outline"][0]["krav"])],
                                "products": articles, "tallies": [dict(tally, refs=[REF])]},
                    "embed-0001": {"vector": [1.0, 0.0]}, "decision-price-001": {"probabilities": scores}})
    before = 0.25 + 0.1 * n
    ledger, bill = [meter("before", before) | identity], 0.0
    lists = [step for step in answers if step.startswith("list-")]
    inputs = {"frame": [*lists, "decision-price-001"], "posts-1": [*lists, "frame"], "review": [*lists, "frame"],
              "embed-0001": ["list-1"], "decision-price-001": lists, "form-1": ["list-1"]}
    for i, (step, answer) in enumerate(answers.items(), 1):
        schema = {"type": "OBJECT", "properties": {k: {} for k in answer}, "required": list(answer)}
        config = {"maxOutputTokens": 1000, "responseSchema": schema}
        request = {"contents": [{"parts": [{"text": "Läs"}, {"text": "Privat underlag"}]}], "generationConfig": config}
        model, kind, u = GENERATE, "generate", USAGE
        if step.startswith("list-"):
            request["contents"][0]["parts"][1]["text"] = "FÖRFRÅGNINGSUNDERLAG\n" + "\n".join(
                f"--- D1 sida {p['p']} ---" for p in answer["sidor"])
        if step.startswith("embed"):
            model, kind, request = EMBED, "embed", {"text": "Privat"}
        if step.startswith("decision"):
            model, kind, request = DECIDE, "decisions", {"text": "Privat", "questions": dict.fromkeys(scores, "El?")}
        if model != GENERATE:
            u = {"prompt": 1000, "cached": 0, "output": 0, "thoughts": 0}
            answer["usage"] = u
        key = f"{n}-{i}"
        # Leave time for structured retries and finish advice before the frame consumes it.
        t = {"embed-0001": 113, "decision-price-001": 115}.get(step, min(i, 55) * 2 + 1
                                                             if step in lists else i * 2 + 1)
        save(run / "calls" / f"{i:03d}-{step}.json", {**identity, "request": request, "model": model, "kind": kind,
             "step": step, "answer": json.dumps(answer), "usage": u, "started": at(shift + t), "finish": "STOP",
             "seconds": 1, "attempt_ids": [key], "retry": 0, "segments": 1, "takes": inputs.get(step, [])})
        ledger.extend({**r, **identity, "retry": 0, "segment": 1, "post_try": 1}
                      for r in pair(step, key, t, u=u, model=model, kind=kind))
        bill += {GENERATE: 0.00103125, DECIDE: 0.00011, EMBED: 0.00020}[model]
    ledger[0]["at"] = at(2)
    ledger.sort(key=lambda r: r["at"])
    ledger.append(meter("after", before + bill) | identity)
    events = [event(0, "start", step="run"), event(1, "start", step="intake"), event(2, "end", step="intake"),
              event(451, "start", step="check"), event(452, "end", step="check"),
              event(453, "end", step="run", outcome="done")]
    for r in ledger + events:
        r["at"] = (datetime.fromisoformat(r["at"]) + timedelta(seconds=shift)).isoformat()
    write_lines(run / "attempts.jsonl", ledger)
    write_lines(run / "events.jsonl", events)
    save(run / "run.json", {"settings": {"integrated": {"experiment": "reading-200-v1"}}, "run_id": run.name,
                            "slug": run.parent.name, "invocations": [{"intake": True, "started": at(shift),
                            "seconds": 452, "requests": len(answers), "outcome": "done"}]})
    audit = {"pages": [dict(p, step=f"list-{1 + i // 7}") for i, p in enumerate(pages)], "unmapped": [],
             "advice": {"priceProbability": scores, "pairsChecked": 0}, "conflicts": 0,
             "closing": {"unavailable": {}, "assumptions": [], "unresolved_tallies": []},
             "origins": {k["id"]: {"step": "list-1", "position": i} for i, k in enumerate(items, 1)},
             "unsourced": [], "missing_quantities": [], "unresolved": [], "set_aside": [], "splits": {},
             "quantified": [k["id"] for k in items],
             "forms": [{"doc": "D1", "step": "form-1", "pages": [1], "fields": len(form), "cells": cells,
                        "sources": [f["refs"] for f in form]}]}
    save(run / "report.json", {"run_id": run.name, "slug": run.parent.name, "posts": 1, "integrated": audit,
                               "hours": hours, "hours_by_lvl": {"A": hours}, "hours_by_section": {"1": hours},
                               "requirements": {"entries": rows, "taken": rows, "set_aside": 0, "open": 0,
                                                "unknown_ids_named": 0, "kinds": {"arbete": rows} if rows else {}},
                               "wall_seconds": 452,
                               "form": {"fields": len(labels), "dropped": 0, "filled": 0}, "dropped": [],
                               "without_source": [], "quotes": {"dropped": 0, "moved": 0, "verified": rows + 8}})
    refresh(run)
    sync_step_events(run)
    return run


def measured(run, observation=None):
    clock = obs(n=int(run.name.split("-")[-1])) if observation is None else observation
    return whole.measure(run, clock, False, False, MANIFEST, COMMIT)


def test_three_fresh_native_readings_and_both_spread_conventions(tmp_path, capsys):
    runs = [reading(tmp_path, i, rows=rows, hours=h) for i, (rows, h) in enumerate(((19, 180), (20, 190), (21, 200)))]
    clock = tmp_path / "clock.json"
    save(clock, {run.name: obs(n=i) for i, run in enumerate(runs)})
    manifest = tmp_path / "manifest.json"
    save(manifest, MANIFEST)
    assert whole.main([*map(str, runs), "--observations", str(clock), "--per-request", "--commit", COMMIT,
                       "--manifest", str(manifest)]) == 0
    text = capsys.readouterr().out
    assert all(s not in text for s in ("Privat", "private-", "Lampor", str(tmp_path), "Ljus", "Pris", "A1"))
    result = json.loads(text)
    first, comparison = result["runs"][0], result["comparison"]
    assert result["unverified"] and all(first["checks"].values()) and all(comparison["checks"].values())
    assert first["estimate"]["assumed_hours"] == 180 and first["estimate"]["supported_hours"] == 0
    assert first["records"]["by_stage"]["list"] == 58 and first["records"]["questions"] == 19
    assert first["timing"]["to_open_s"] == 600 and first["timing"]["to_preview_s"] == 105
    assert first["timing"]["check_s"] == 1 and first["timing"]["server_s"] == 453
    assert next(r["usage_usd"] for r in first["requests"] if r["stage"] == "decision") == pytest.approx(0.00011)
    assert comparison["priced_rows"] == {"by_mean": 0.1, "by_max": 2 / 21}
    assert comparison["hours"] == {"by_mean": 20 / 190, "by_max": 0.1}


def test_label_multiplicities_and_the_cells_use_the_first_run_even_with_unchanged_counts(tmp_path):
    runs = [reading(tmp_path), reading(tmp_path, 2, labels=("Pris", "Belopp", "Belopp")),
            reading(tmp_path, 3, cells=("A1", "A3", "B1"))]
    result = whole.compare([measured(run) for run in runs])
    assert result["labels"] == [{"missing": 1, "added": 1}, {"missing": 0, "added": 0}]
    assert result["cells"] == [{"missing": 1, "added": 1}, {"missing": 1, "added": 1}]
    assert result["checks"]["same_cells"] is False and result["checks"]["same_labels"] is False


def test_repeated_folders_unmatched_sections_missing_addresses_and_empty_output_cannot_pass(tmp_path):
    first = measured(reading(tmp_path))
    second = measured(reading(tmp_path, 2, section="Annan", cells=("A1", "A2", None)))
    empty = measured(reading(tmp_path, 3, rows=0, hours=0))
    assert whole.compare([first, first, first])["checks"]["three_fresh_runs"] is False
    result = whole.compare([first, second, empty])
    assert result["checks"]["same_cells"] is None and result["checks"]["sections_within_20_percent"] is None
    assert result["sections"]["unmatched_hours"] == [200, 200, 0]
    assert not empty[0]["checks"]["nonempty"] and result["hours"] is result["priced_rows"] is None


def test_missing_clocks_scan_threshold_and_stale_records(tmp_path, capsys):
    run = reading(tmp_path)
    assert measured(run, {})[0]["checks"]["upload_to_open"] is None
    assert measured(run, obs(601))[0]["checks"]["upload_to_open"] is False
    assert whole.measure(run, obs(900), True, False)[0]["checks"]["upload_to_open"] is True
    assert whole.measure(run, obs(901), True, False)[0]["checks"]["upload_to_open"] is False
    assert whole.main([str(run)]) == 1
    assert not json.loads(capsys.readouterr().out)["comparison"]["checks"]["three_fresh_runs"]
    (run / "calls/001-list-1.json").write_text("{}")
    result, _ = measured(run)
    assert not result["checks"]["finished"] and result["checks"]["gateway_within_5_usd"] is None


def test_terminal_failure_still_reports_spend_and_no_paths(tmp_path):
    run = reading(tmp_path)
    (run / "report.json").unlink()
    (run / "bundle.json").unlink()
    write_lines(run / "events.jsonl", [event(0, "start", step="run"), event(3, "fail", step="list-1", why="Privat"),
                                        event(4, "end", step="run", outcome="stopped")])
    proc = subprocess.run([sys.executable, "-I", ROOT / "eval/whole.py", run], text=True, capture_output=True)
    assert proc.returncode == 1 and not proc.stderr and "private-" not in proc.stdout and "Privat" not in proc.stdout
    result = json.loads(proc.stdout)["runs"][0]
    assert result["first_failed_stage"] == "list" and result["cost"]["gateway_usd"] > 0
    assert result["checks"]["gateway_within_5_usd"] is None and not result["checks"]["finished"]


def audit_attempts(rows, u=USAGE, segments=1):
    out = {"gaps": [], "checks": {"finished": True}}
    calls = {"frame": {"usage": u, "model": GENERATE, "kind": "generate", "segments": segments}}
    whole.attempts(rows, calls, out, True)
    return out


def test_parallel_segments_and_invalid_answer_retries_are_charged_once_and_cache_dependence_is_visible():
    u = {"prompt": 2_000_000, "cached": 1_000_000, "output": 0, "thoughts": 0}
    bad = pair("frame", "bad", 10)
    other = pair("list-1", "other", 10)
    final = [*pair("frame", "1", 15, u=u), *pair("frame", "2", 16, u=u)]
    rows = [meter("before", 1.25), bad[0], other[0], other[1], bad[1], *final, meter("after", 1.25 + 3.4670625)]
    result = audit_attempts(rows, {k: v * 2 for k, v in u.items()}, 2)
    assert not result["gaps"] and result["attempts"]["peak"] == 2 and result["attempts"]["extra_successes"] == 2
    assert result["checks"]["gateway_within_5_usd"] and result["cost"]["cache_dependent"]
    assert result["cost"]["known_usage_usd"] == pytest.approx(3.4670625)
    assert result["cost"]["known_uncached_usd"] == pytest.approx(6.60363)
    assert result["cost"]["uncached_within_5_usd"] is False
    assert result["stages"]["list_and_frame"]["span_s"] == 7
    assert result["stages"]["list_and_frame"]["within_historical_targets"] is False
    assert result["stages"]["closing_only"]["within_historical_targets"] is None


@pytest.mark.parametrize("delay", [60, 61])
def test_gateway_holds_are_neither_refusals_nor_billed_attempts_but_503_is_a_refusal(delay):
    rows = [meter("before", 0), *pair("frame", "held", 10, 429, None, held=True),
            event(11, "wait", id="held", step="frame", reason="held", seconds=5), *pair("frame", "error", 16, 503),
            event(17, "wait", id="error", step="frame", reason="retry", seconds=delay),
            *pair("frame", "again", 17 + delay), meter("after", 0.0020625)]
    result = audit_attempts(rows)
    assert result["checks"]["charges_reconciled"] and not result["checks"]["no_refusals"]
    assert result["requests"][0]["usage_usd"] == 0
    assert result["attempts"]["held_waits"] == result["attempts"]["provider_429_or_503"] == 1
    assert result["attempts"]["all_retried_within_60s"] is (delay <= 60)


@pytest.mark.parametrize("last", [meter("after", 1.0, 0.8), event(450, "experiment", phase="after", unavailable=True),
                                  meter("after", 1.01), meter("after", 1.00001)])
def test_holds_unavailable_snapshots_and_mismatches_cannot_prove_cost(last):
    result = audit_attempts([meter("before", 1), *pair("frame", "a", 5), last])
    assert not result["checks"]["charges_reconciled"]
    assert result["checks"]["gateway_within_5_usd"] is None and result["cost"]["cache_dependent"] is None
    if last.get("held_usd"):
        assert result["cost"]["observed_spend_change_usd"] == 0 and result["cost"]["gateway_usd"] is None


def test_failed_calls_and_interrupted_writes_preserve_the_observed_bill_and_mark_uncached_unknown(tmp_path):
    run = reading(tmp_path)
    rows = [meter("before", 1), *pair("frame", "a", 5, status=0, u=None), pair("frame", "b", 7)[0],
            *pair("list-1", "c", 30, 429, None, gateway="refused"), meter("after", 6.00001)]
    write_lines(run / "attempts.jsonl", rows)
    with (run / "attempts.jsonl").open("a") as f:
        f.write('{"at":')
    result, _ = measured(run)
    assert result["cost"]["gateway_usd"] == pytest.approx(5.00001)
    assert result["checks"]["gateway_within_5_usd"] is False and result["cost"]["uncached_within_5_usd"] is None
    assert result["attempts"]["gateway_refusals"] == 1 and result["cost"]["unpriced_attempts"] == 2
    assert "empty or incomplete attempt ledger" in result["gaps"] and "invalid attempts.jsonl line 8" in result["gaps"]


def test_report_without_the_attempt_ledger_does_not_claim_zero_spend_or_no_failures(tmp_path):
    run = reading(tmp_path)
    (run / "attempts.jsonl").unlink()
    result, _ = measured(run)
    assert result["cost"]["gateway_usd"] is result["cost"]["uncached_within_5_usd"] is None
    assert result["checks"]["no_refusals"] is result["checks"]["gateway_within_5_usd"] is None


@pytest.mark.parametrize(("listed", "calculated", "closed", "overall"), [
    (199, 200, 201, True), (200, 199, 200, False), (200, 200, 199, False),
])
def test_missing_and_rejected_sources_count_once_per_stage_and_overall(tmp_path, listed, calculated, closed, overall):
    run = reading(tmp_path)
    bad = REF | {"q": "Lampor 13"}  # right page, wrong occurrence
    answers = [{"krav": [{"refs": [REF] * (listed - 1)}, {"refs": [bad]}]},
               {"posts": [{"lvl": "B", "refs": []}, {"refs": [REF] * (calculated - 1)}]},
               {"flags": [{"refs": []}, {"refs": [REF] * (closed - 1)}]}]
    report = {"quotes": {"dropped": 1, "moved": 0}, "dropped": [{"kind": "krav", "ref": bad}],
              "without_source": []}
    out = {"checks": {}, "gaps": []}
    whole.sources(run, answers, load(run / "bundle.json"), report, out)
    sources = out["sources"]
    assert not out["gaps"] and sources["failed"] == 3 and sources["total"] == listed + calculated + closed
    assert sources["list"]["dropped"] == sources["calculation"]["missing"] == sources["closing"]["missing"] == 1
    assert sources["list"]["within_1_in_200"] is (listed >= 200)
    assert sources["calculation"]["within_1_in_200"] is (calculated >= 200)
    assert sources["closing"]["within_1_in_200"] is (closed >= 200)
    assert out["checks"]["sources_within_1_in_200"] is overall


def test_checks_use_final_marks_not_model_levels_and_keep_the_two_quantity_tests_separate(tmp_path):
    run = reading(tmp_path)
    bundle, report = load(run / "bundle.json"), load(run / "report.json")
    bundle["posts"][0].update(q=1, t=200, lvl="B")
    report["hours_by_lvl"] = {"B": 200}
    save(run / "bundle.json", bundle)
    save(run / "report.json", report)
    result, _ = measured(run)
    assert result["estimate"]["supported_hours"] == 200 and result["estimate"]["assumed_hours"] == 0
    assert not result["checks"]["proxy_198"] and result["checks"]["quantity_and_time_208"]


def test_equal_page_totals_with_a_lost_page_and_a_missing_form_disposition_fail(tmp_path):
    run = reading(tmp_path)
    report = load(run / "report.json")
    pages = report["integrated"]["pages"]
    pages[-1] = pages[-2]
    report["integrated"]["forms"] = []
    save(run / "report.json", report)
    result, _ = measured(run)
    assert not result["checks"]["page_assignments"] and not result["checks"]["form_candidates"]


def test_mixed_versions_and_different_inputs_are_identified_and_do_not_establish_repeatability(tmp_path):
    a, b, c = (reading(tmp_path, i) for i in range(3))
    intake = load(c / "intake.json")
    intake["files"][0]["sha256"] = "c" * 64
    save(c / "intake.json", intake)
    runs = [measured(a), measured(b, obs() | {"commit": "b" * 40}), measured(c)]
    checks = whole.compare(runs)["checks"]
    assert not checks["same_commit"] and not checks["same_manifest"] and checks["same_settings"]
    assert checks["priced_rows_within_10_percent"] is checks["hours_within_10_percent"] is None


def test_changed_sections_and_rows_or_hours_over_the_limit_are_flagged(tmp_path):
    runs = [measured(reading(tmp_path, i, rows=rows, hours=h))
            for i, (rows, h) in enumerate(((20, 200), (21, 200), (23, 159)))]
    checks = whole.compare(runs)["checks"]
    assert not checks["sections_within_20_percent"] and not checks["hours_within_10_percent"]
    assert not checks["priced_rows_within_10_percent"]


def test_missing_row_or_dropped_cells_cannot_be_hidden_by_other_matching_counts(tmp_path):
    run = reading(tmp_path)
    bundle = load(run / "bundle.json")
    bundle["krav"].pop()
    bundle["anbud"]["sections"][0]["fields"].pop()
    save(run / "bundle.json", bundle)
    result, _ = measured(run)
    assert not result["checks"]["row_origins"] and not result["checks"]["form_retained"]


def test_incomplete_answer_not_charged_in_the_ledger_blocks_a_cost_pass(tmp_path):
    run = reading(tmp_path)
    save(run / "calls/001-list-1.incomplete.json", {"usage": USAGE})
    result, _ = measured(run)
    assert "missing attempts for incomplete answers" in result["gaps"]
    assert result["checks"]["gateway_within_5_usd"] is None


@pytest.mark.parametrize("loss", ["text", "missing", "occurrence", "position"])
def test_row_proof_requires_the_exact_claim_and_checked_occurrence_for_each_origin(tmp_path, loss):
    run = reading(tmp_path)
    bundle = load(run / "bundle.json")
    rows = bundle["krav"]
    if loss == "text":
        for row in rows:
            row["text"] = rows[0]["text"]
    if loss == "missing":
        for row in rows:
            row["refs"] = []
    if loss == "occurrence":
        boxes = load(run / "b/lines/D1.json")
        boxes[0][0][-1] = REF["q"]
        save(run / "b/lines/D1.json", boxes)
        rows[0]["refs"] = [dict(REF, line=1, endLine=1)]
    if loss == "position":
        report = load(run / "report.json")
        index = report["integrated"]["origins"]
        index["K1"], index["K2"] = index["K2"], index["K1"]
        save(run / "report.json", report)
    save(run / "bundle.json", bundle)
    out, _ = measured(run)
    assert not out["checks"]["row_origins"]
    if loss == "occurrence":
        assert out["checks"]["final_locations"]


def test_a_rejected_quote_requires_its_own_drop_record_and_missing_is_only_counted_once(tmp_path):
    run = reading(tmp_path)
    path = run / "calls/001-list-1.json"
    call = load(path)
    answer = json.loads(call["answer"])
    answer["krav"][0]["refs"] = []
    save(path, dict(call, answer=json.dumps(answer)))
    bundle = load(run / "bundle.json")
    bundle["krav"][0]["refs"] = []
    save(run / "bundle.json", bundle)
    report = load(run / "report.json")
    report["integrated"]["unsourced"] = ["K1"]
    report["without_source"] = [{"kind": "krav", "item": "K1", "name": None}]
    save(run / "report.json", report)
    refresh(run)
    assert not measured(run)[0]["checks"]["row_origins"]
    report = load(run / "report.json")
    report["quotes"]["dropped"] = 1
    report["dropped"] = [{"kind": "krav", "item": "list-1", "ref": None}]
    save(run / "report.json", report)
    out, _ = measured(run)
    assert out["checks"]["row_origins"] and out["sources"]["failed"] == 1
    assert not out["checks"]["sources_within_1_in_200"]


@pytest.mark.parametrize("step", ["frame", "posts-1", "review"])
def test_empty_answers_do_not_pass_with_updated_hashes(tmp_path, step):
    run = reading(tmp_path)
    path = next((run / "calls").glob(f"*-{step}.json"))
    save(path, dict(load(path), answer="{}"))
    refresh(run)
    out, _ = measured(run)
    assert out["checks"]["finished"] and not out["checks"]["integrated_calls"]
    assert out["gaps"] and not out["checks"]["attempt_links"]


def add_answer(run, step, t, *, invalid=False, gateway=False):
    """Insert a paid structured answer with its own attempt and update the producer report."""
    source = next((run / "calls").glob(f"*-{step if invalid else 'frame'}.json"))
    call = load(source)
    key = f"extra-{t}"
    ledger = read_lines(run / "attempts.jsonl")
    first = ledger[1]
    trace = {k: first[k] for k in ("run", "run_id", "invocation", "segment", "post_try", "retry")}
    status = 502 if gateway else 200
    extra = [dict(r, **trace) for r in pair(step, key, t, status, call["usage"], call["model"], call["kind"])]
    if gateway:
        extra[-1]["gateway"] = "invalid"
    record = dict(call, step=step, started=at(t), attempt_ids=[key])
    if invalid:
        index = next(i for i, r in enumerate(ledger) if r.get("step") == step)
        extra.append({**extra[0], **event(t + 1, "wait", reason="invalid", seconds=0)})
        for r in ledger[index:index + 2]:
            r["retry"] = 1
        save(source, dict(call, retry=1))
        if gateway:
            record.update(finish="INVALID", invalid="gateway", split=False, answer='{"error":"invalid"}')
        else:
            record.update(invalid="invalid shape", answer="{}")
        save(source.with_suffix(f".{t}.incomplete.json"), record)
    else:
        index = -1
        record["takes"] = ["frame", "review", "posts-1"]
        answer = {"products": [], "tallies": [], "flags": [], "checklist": []}
        record["request"]["generationConfig"]["responseSchema"].update(
            properties={k: {} for k in answer}, required=list(answer))
        save(run / "calls" / f"090-{step}.json", dict(record, answer=json.dumps(answer)))
    ledger[index:index] = extra
    ledger[-1]["spent_usd"] += {GENERATE: 0.00103125, DECIDE: 0.00011, EMBED: 0.0002}[call["model"]]
    write_lines(run / "attempts.jsonl", ledger)
    refresh(run)
    sync_step_events(run)


def test_one_bounded_invalid_attempt_is_billed_and_five_cannot_pass(tmp_path):
    run = reading(tmp_path)
    add_answer(run, "frame", 118, invalid=True)
    out, _ = measured(run)
    assert out["checks"]["attempt_links"] and out["checks"]["charges_reconciled"] and whole.fresh_trial(run)
    for i in range(4):
        add_answer(run, "frame", 116 - 2 * i, invalid=True)
    out, _ = measured(run)
    assert not out["checks"]["attempt_links"] and not whole.fresh_trial(run)
    assert out["checks"]["gateway_within_5_usd"] is None


@pytest.mark.parametrize("change", ["different_step", "segments", "usage", "unpaired", "duration"])
def test_incomplete_answer_cannot_borrow_a_dispatch_or_misstate_its_cost(tmp_path, change):
    run = reading(tmp_path)
    add_answer(run, "frame", 118, invalid=True)
    path = next((run / "calls").glob("*.incomplete.json"))
    bad = load(path)
    if change == "different_step":
        ledger = read_lines(run / "attempts.jsonl")
        for r in ledger:
            if r.get("id") == "extra-118":
                r["step"] = "posts-x"
        write_lines(run / "attempts.jsonl", ledger)
    elif change == "segments":
        bad["segments"] = 9
    elif change == "usage":
        bad["usage"]["prompt"] = 8_000_000
    elif change == "unpaired":
        bad["attempt_ids"] = ["1-1"]
    else:
        bad["seconds"] = 0
    save(path, bad)
    refresh(run)
    out, _ = measured(run)
    assert not out["checks"]["attempt_links"] and out["checks"]["charges_reconciled"] is None
    assert out["checks"]["gateway_within_5_usd"] is None


@pytest.mark.parametrize("change", ["reversed", "after_open", "wall", "short", "outside", "missing_meter"])
def test_inconsistent_clocks_or_missing_meter_cannot_prove_cost_and_speed(tmp_path, change):
    run = reading(tmp_path)
    ledger = read_lines(run / "attempts.jsonl")
    report = load(run / "report.json")
    if change == "reversed":
        ledger[0]["at"], ledger[-1]["at"] = ledger[-1]["at"], ledger[0]["at"]
    elif change == "after_open":
        ledger[-2]["at"] = at(751)
        ledger[-1]["at"] = at(752)
    elif change == "outside":
        ledger[0]["at"] = at(-100)
    elif change == "missing_meter":
        ledger[-1].pop("spent_usd")
    else:
        report["wall_seconds"] = 1500 if change == "wall" else 4
        meta = load(run / "run.json")
        meta["invocations"][0]["seconds"] = report["wall_seconds"]
        save(run / "run.json", meta)
    save(run / "report.json", report)
    write_lines(run / "attempts.jsonl", ledger)
    refresh(run)
    out, _ = measured(run)
    assert out["checks"]["gateway_within_5_usd"] is None
    if change == "missing_meter":
        assert out["checks"]["pilot_within_cap"] is None
    else:
        assert not out["checks"]["server_timing"] and not out["checks"]["upload_to_open"]


def test_optional_reconciliation_still_establishes_a_spread_but_replayed_evidence_does_not(tmp_path):
    a, b, c = [reading(tmp_path, i) for i in (1, 2, 3)]
    add_answer(a, "reconcile", 200)
    report = load(a / "report.json")
    report["integrated"]["conflicts"] = 1
    save(a / "report.json", report)
    runs = [measured(d) for d in (a, b, c)]
    ok = whole.compare(runs)["checks"]
    assert ok["same_configs"] and ok["independent_attempts"] and ok["hours_within_10_percent"]
    for key in ("ids", "meter", "clock", "invocation"):
        replay = [runs[0], (runs[1][0], {**runs[1][1], key: runs[0][1][key]}), runs[2]]
        checks = whole.compare(replay)["checks"]
        assert not checks["independent_attempts"] and checks["hours_within_10_percent"] is None
    for name in records(c):
        path = c / "calls" / name
        call = load(path)
        save(path, dict(call, seconds=call["seconds"] + 0.1))
    write_lines(c / "attempts.jsonl", read_lines(b / "attempts.jsonl"))
    refresh(c)
    assert not whole.compare([*runs[:2], measured(c)])["checks"]["independent_attempts"]


@pytest.mark.parametrize("change", ["id", "offer", "value", "type", "section", "location"])
def test_form_check_retains_ids_blank_offers_and_exact_locations(tmp_path, change):
    run = reading(tmp_path)
    bundle = load(run / "bundle.json")
    section = bundle["anbud"]["sections"][0]
    first = section["fields"][0]
    if change == "id":
        first["id"] = section["fields"][1]["id"]
    elif change == "offer":
        first.update(kind="readonly", value="500", valueSrc=REF)
    elif change == "value":
        first.update(value="500")
    elif change == "type":
        first["kind"] = "pct"
    elif change == "section":
        section["id"] = "s2"
    else:
        first["src"] = dict(REF, line=1, endLine=1, q="Lampor 13")
    save(run / "bundle.json", bundle)
    out, _ = measured(run)
    assert not out["checks"]["form_retained"]


def test_legacy_first_surviving_form_ref_and_default_title_but_positional_labels_must_check(tmp_path, monkeypatch):
    run = reading(tmp_path)
    path = next((run / "calls").glob("*-form-1.json"))
    call = load(path)
    answer = json.loads(call["answer"])
    for item in answer["form"]:
        item.update(section="   ", refs=[dict(REF, q="Lampor 99"), REF])
    save(path, dict(call, answer=json.dumps(answer)))
    bundle = load(run / "bundle.json")
    bundle["anbud"]["sections"][0]["title"] = "Anbudsformulär"
    save(run / "bundle.json", bundle)
    refresh(run)
    monkeypatch.delattr(whole.check, "checked_list", raising=False)
    assert measured(run)[0]["checks"]["form_retained"]
    monkeypatch.setattr(whole.check, "checked_list", object(), raising=False)
    assert not measured(run)[0]["checks"]["form_retained"]


@pytest.mark.parametrize("value", ["C7", "2!c7", "02!C7", "2!C07", "2!C0", "0!B5", "2!C7!C7", "2!7C"])
def test_workbook_addresses_include_the_original_sheet_index(value):
    assert whole.workbook_cell("2!C7") and not whole.workbook_cell(value)


def test_provider_403_and_provider_event_override_apparent_success(tmp_path):
    run = reading(tmp_path)
    events = read_lines(run / "events.jsonl")
    events.insert(-1, event(452, "fail", step="frame", reason="provider"))
    write_lines(run / "events.jsonl", events)
    out, _ = measured(run)
    assert not out["checks"]["no_refusals"] and not out["checks"]["finished"] and not whole.fresh_trial(run)
    result = audit_attempts([meter("before", 0), *pair("frame", "blocked", 2, 403, None), meter("after", 0)])
    assert not result["checks"]["no_refusals"] and result["attempts"]["provider_failure"]


def test_a_later_held_wait_at_the_next_timestamp_cannot_hide_a_provider_429():
    held = pair("frame", "held", 3, 429, None, held=True)
    held[1].update(at=at(3), seconds=0)
    rows = [meter("before", 0), *pair("frame", "provider", 2, 429, None, held=False), *held,
            event(3, "wait", id="held", step="frame", reason="held", seconds=1),
            *pair("frame", "ok", 4), meter("after", 0.00103125)]
    out = audit_attempts(rows)
    assert not out["gaps"] and not out["checks"]["no_refusals"]
    assert out["attempts"]["held_waits"] == out["attempts"]["provider_429_or_503"] == 1


def test_a_missing_quantity_is_unresolved_even_with_a_post_link_and_consistent_audit(tmp_path):
    run = reading(tmp_path)
    bundle = load(run / "bundle.json")
    bundle["posts"][0].update(q=None, lvl="SM")
    save(run / "bundle.json", bundle)
    report = load(run / "report.json")
    report.update(hours=0, hours_by_lvl={"SM": 0}, hours_by_section={"1": 0})
    report["integrated"].update(quantified=[], unresolved=[r["id"] for r in bundle["krav"]],
                                missing_quantities=["1.1"])
    save(run / "report.json", report)
    out, _ = measured(run)
    assert out["estimate"]["priced_rows"] == out["estimate"]["unresolved"] == 10
    assert out["estimate"]["actually_priced"] == out["estimate"]["set_aside"] == 0
    assert out["checks"]["hours_match_report"] and not out["checks"]["dispositions"]
    assert not out["checks"]["quantities_resolved"] and not out["checks"]["post_quantities"]


def test_scan_verdict_requires_the_frozen_scan_hash_and_candidate_commit(tmp_path, capsys):
    run = reading(tmp_path)
    manifest, clock = tmp_path / "manifest.json", tmp_path / "clock.json"
    save(manifest, MANIFEST)
    save(clock, {run.name: obs(899)})
    args = ["--scan", str(run), "--manifest", str(manifest), "--observations", str(clock)]
    assert whole.main(args) == 1
    checks = json.loads(capsys.readouterr().out)["runs"][0]["checks"]
    assert checks["candidate_commit"] is None and not checks["frozen_manifest"]
    intake = load(run / "intake.json")
    intake["files"][0]["sha256"] = MANIFEST[0]["scan"]
    save(run / "intake.json", intake)
    assert whole.main([*args, "--commit", "d" * 40]) == 1
    capsys.readouterr()
    assert whole.main([*args, "--commit", COMMIT]) == 0
    proof = json.loads(capsys.readouterr().out)
    assert proof["quality_verified"] is proof["release_verified"] is None
    assert any("form_acceptance.py" in claim for claim in proof["unverified"])
    report = load(run / "report.json")
    report["quotes"]["dropped"] += 1
    save(run / "report.json", report)
    assert whole.main([*args, "--commit", COMMIT]) == 1
    result = json.loads(capsys.readouterr().out)["runs"][0]
    assert result["gaps"] and all(result["checks"].values())


def test_a_recorded_generation_must_have_finished_before_its_step_end(tmp_path):
    run = reading(tmp_path)
    events = read_lines(run / "events.jsonl")
    next(e for e in events if e["step"] == "frame" and e["event"] == "end")["at"] = at(118)
    write_lines(run / "events.jsonl", events)
    checks = measured(run)[0]["checks"]
    assert not checks["server_timing"] and checks["upload_to_open"] is None


def test_drawing_trace_counts_stated_quantities_and_decodes_only_numbered_requests():
    from eval.sources import drawing_trace
    from pipeline.fast_extract import LINE_MARKERS

    boxes = {"D1": [[[10, 5, 2, 1, "Lampor 12"], [90, 2, 5, 1, "Monteras"], [90, 3, 5, 1, "i tak"]]]}
    count = dict(REF, line=1, endLine=1)
    note = dict(REF, endLine=3, q="Monteras\n[3] i tak")
    raw = {"krav": [{"cat": "arbete", "refs": [count, note]}],
           "tallies": [{"src": count, "refs": [], "guide": None}]}

    def trace(text):
        request = {"contents": [{"parts": [{"text": text}]}]}
        return drawing_trace(raw, boxes, "D1", 1, [(1, 1)], [(2, 3)], request=request)

    assert trace(LINE_MARKERS) == {"work": [1], "count": [1], "partial": [], "rejected": [], "other": []}
    assert trace("Äldre läsning") == {"work": [], "count": [1], "partial": [1], "rejected": [2], "other": []}


def test_a_form_quote_must_be_visible_in_masked_lines_and_matches_the_restored_inventory(monkeypatch):
    restored = dict(REF, q="Post 48500 kr")
    quoted = dict(REF, q="Post [belopp maskerat] kr")
    boxes = {"D1": [[[0, 0, 1, 1, ""], [0, 0, 1, 1, restored["q"]]]]}

    def anchor(ref, pages, *, keep_mask, redact, views=None):
        assert redact
        if ref == quoted:
            return 1, quoted["q"] if keep_mask else pages[0][1][-1]
        return None

    monkeypatch.setattr(whole.check, "anchored", anchor, raising=False)
    monkeypatch.setattr(whole.check, "WORKBOOK_AMOUNT", object(), raising=False)
    assert whole.checked_ref(quoted, boxes, redacted={"D1"}) == restored
    assert whole.checked_ref(quoted, boxes, redacted={"D1"}, keep_mask=True) == quoted
    assert whole.checked_ref(restored, boxes, redacted={"D1"}) is None


@pytest.mark.parametrize("kind,model,prompt,cached,output,thoughts,charge,uncached", [
    ("decisions", DECIDE, 1000, 0, 0, 0, 0.00011, 0.00011),
    ("embed", EMBED, 1000, 0, 0, 0, 0.0002, 0.0002),
    ("generate", GENERATE, 1000, 500, 20, 10, 0.00103125, 0.001815),
])
def test_invalid_receipt_counts_once_including_cached_input_on_stopped_reading(
        kind, model, prompt, cached, output, thoughts, charge, uncached):
    u = {"prompt": prompt, "cached": cached, "output": output, "thoughts": thoughts}
    rows = [meter("before", 1), *pair("frame", "bad", 10, 502, u, model, kind, gateway="invalid"),
            meter("after", 1 + charge)]
    out = {"gaps": [], "checks": {"finished": False}, "records": {"incomplete": 1}}
    whole.attempts(rows, {}, out, True)
    attempt = out["attempts"]
    assert not out["gaps"] and attempt["gateway_invalid"] == attempt["failed_or_interrupted"] == 1
    assert attempt["gateway_invalid_tokens"] == u
    assert attempt["extra_successes"] == attempt["gateway_invalid_unpriced"] == 0
    assert out["requests"][0]["gateway_invalid"] and out["requests"][0]["usage_usd"] == pytest.approx(charge)
    assert out["cost"]["known_usage_usd"] == pytest.approx(charge)
    assert out["cost"]["known_uncached_usd"] == pytest.approx(uncached)
    assert out["cost"]["reconciled"] and out["checks"]["gateway_within_5_usd"] is None


@pytest.mark.parametrize("u", [None, {}, USAGE, USAGE | {"prompt": -1}, USAGE | {"cached": 1200}])
def test_invalid_decision_without_trustworthy_receipt_stays_unpriced(u):
    rows = [meter("before", 0), *pair("decision-price-001", "bad", 10, 502, u, DECIDE, "decisions", gateway="invalid"),
            *pair("frame", "ok", 13), meter("after", 0.00103125)]
    out = audit_attempts(rows)
    assert out["attempts"]["gateway_invalid_unpriced"] == out["cost"]["unpriced_attempts"] == 1
    assert out["attempts"]["gateway_invalid_tokens"] is None
    assert out["attempts"]["gateway_invalid_without_usage"] == 1
    assert out["requests"][0]["usage_usd"] is None
    assert out["cost"]["reconciled"] is out["checks"]["gateway_within_5_usd"] is None


def test_transport_502_and_terminal_422_are_distinct_from_rejected_model_output():
    rows = [meter("before", 0), *pair("frame", "lost", 10, 502, None),
            event(11, "wait", id="lost", step="frame", reason="retry", seconds=15),
            *pair("frame", "blocked", 26, 422, None), meter("after", 0)]
    out = audit_attempts(rows)
    assert not out["attempts"]["gateway_invalid"] and out["attempts"]["terminal_422"] == 1
    assert out["cost"]["unpriced_attempts"] == 2 and not out["checks"]["no_refusals"]
    assert not any(row["gateway_invalid"] for row in out["requests"])

@pytest.mark.parametrize("step,t,charge", [
    ("frame", 118, 0.00103125), ("embed-0001", 112, 0.0002), ("decision-price-001", 114, 0.00011),
])
def test_one_gateway_invalid_and_one_valid_answer_reconcile_exactly_once(tmp_path, step, t, charge):
    run = reading(tmp_path)
    before = measured(run)[0]["cost"]["gateway_usd"]
    add_answer(run, step, t, invalid=True, gateway=True)
    out, _ = measured(run)
    assert not out["gaps"] and all(out["checks"].values()) and whole.fresh_trial(run)
    assert out["attempts"]["gateway_invalid"] == out["attempts"]["retry_waits"] == 1
    assert out["attempts"]["extra_successes"] == out["attempts"]["wait_seconds_requested"] == 0
    assert out["cost"]["known_usage_usd"] == pytest.approx(before + charge)
    assert out["cost"]["reconciled"]


@pytest.mark.parametrize("change", ["unknown", "transport", "delay", "status", "receipt", "answer", "step_retry"])
def test_invalid_signal_cannot_be_a_transport_retry_or_a_forged_incomplete_answer(tmp_path, change):
    run = reading(tmp_path)
    add_answer(run, "decision-price-001", 114, invalid=True, gateway=True)
    path = next((run / "calls").glob("*.incomplete.json"))
    bad = load(path)
    ledger = read_lines(run / "attempts.jsonl")
    end, wait = [r for r in ledger if r.get("id") == "extra-114" and r["event"] != "start"]
    if change == "unknown":
        end.pop("usage")
        bad.pop("usage")
    elif change == "transport":
        wait.update(reason="retry", seconds=15)
    elif change == "delay":
        wait["seconds"] = 1
    elif change == "status":
        end["status"] = 200
    elif change == "receipt":
        bad["usage"]["prompt"] += 1
    elif change == "answer":
        bad["answer"] = '{"probabilities":{"K1":0.95}}'
    else:
        bad["retry"] = 1
    save(path, bad)
    write_lines(run / "attempts.jsonl", ledger)
    refresh(run)
    out, _ = measured(run)
    assert not out["checks"]["attempt_links"] and out["checks"]["gateway_within_5_usd"] is None
    if change == "unknown":
        assert out["attempts"]["gateway_invalid_unpriced"] == 1 and out["cost"]["reconciled"] is None


def test_gateway_invalid_after_continuation_includes_prior_segments_once(tmp_path):
    run = reading(tmp_path)
    before = measured(run)[0]["cost"]["gateway_usd"]
    add_answer(run, "frame", 118, invalid=True, gateway=True)
    ledger = read_lines(run / "attempts.jsonl")
    start = next(i for i, r in enumerate(ledger) if r.get("id") == "extra-118")
    for r in ledger[start:start + 3]:
        r["segment"] = 2
    earlier = [dict(r, id="segment-1", at=at(117 + i), segment=1) for i, r in enumerate(ledger[start:start + 2])]
    earlier[-1].pop("gateway")
    earlier[-1]["status"] = 200
    ledger[start:start] = earlier
    ledger.sort(key=lambda r: r["at"])
    ledger[-1]["spent_usd"] += 0.00103125
    write_lines(run / "attempts.jsonl", ledger)
    path = next((run / "calls").glob("*.incomplete.json"))
    save(path, dict(load(path), started=at(117), seconds=2, attempt_ids=["segment-1", "extra-118"],
                    segments=2, usage={k: 2 * v for k, v in USAGE.items()}))
    refresh(run)
    sync_step_events(run)
    out, _ = measured(run)
    assert out["checks"]["attempt_links"] and out["checks"]["charges_reconciled"]
    assert out["cost"]["known_usage_usd"] == pytest.approx(before + 2 * 0.00103125)
    assert out["attempts"]["gateway_invalid_tokens"] == USAGE
    assert out["attempts"]["gateway_invalid"] == 1


def test_inherited_dispatches_do_not_count_towards_a_new_run(tmp_path):
    run = reading(tmp_path)
    before = measured(run)[0]["cost"]
    (run / "inherited").mkdir()
    write_lines(run / "inherited/source.jsonl", read_lines(run / "attempts.jsonl"))
    out, _ = measured(run)
    assert out["cost"]["known_usage_usd"] == before["known_usage_usd"]
    assert out["records"]["inherited_ledgers"] == 1 and not out["checks"]["fresh"] and not whole.fresh_trial(run)


@pytest.mark.parametrize("stale", ["takes", "current", "both"])
def test_fresh_inputs_cannot_reference_a_stale_parent_or_omit_a_group(tmp_path, stale):
    run = reading(tmp_path)
    path = next((run / "calls").glob("*-frame.json"))
    original = load(path)
    if stale != "current":
        save(path, dict(original, takes=original["takes"][1:]))
        refresh(run)
    report = load(run / "report.json")
    if stale == "current":
        report["integrated"]["dependencies"]["frame"].append("list-9-a")
    elif stale == "takes":
        report["integrated"]["dependencies"]["frame"] = original["takes"]
    save(run / "report.json", report)
    assert not measured(run)[0]["checks"]["dependencies"] and not whole.fresh_trial(run)


def test_split_marker_file_hash_and_both_children_are_required():
    calls = {"list-1-a": {}, "list-1-b": {}}
    marker = {"list-1": {"file": "017-list-1.incomplete.json", "sha256": "a" * 64}}
    assert whole.split_evidence(calls, marker, marker, {"splits": marker})
    assert not whole.split_evidence(calls, marker, {}, {"splits": marker})
    assert not whole.split_evidence(calls, marker, marker, {"splits": {}})
    assert not whole.split_evidence(calls, {}, {}, {"splits": {}})
    assert not whole.split_evidence({"list-1-a": {}}, marker, marker, {"splits": marker})


def test_failed_quote_drops_have_their_own_ids_and_are_not_assigned_to_the_retained_form(tmp_path):
    run = reading(tmp_path)
    add_answer(run, "form-1", 120, invalid=True)
    bad = next((run / "calls").glob("*.incomplete.json"))
    record = load(bad)
    record["dropped"] = [{"kind": "form", "item": "form-1", "ref": None, "why": "no quote"}]
    save(bad, record)
    refresh(run)
    out, _ = measured(run)
    assert not out["gaps"] and out["checks"]["form_retained"]
    assert out["sources"]["failed_answers"] == {"attempts": 1, "dropped": 1, "missing": 1}
    assert out["sources"]["closing"]["dropped"] == 0 and out["sources"]["failed"] == 1
    assert not out["checks"]["sources_within_1_in_200"]
    report = load(run / "report.json")
    report["integrated"]["failed_dropped"][0]["attempt_ids"] = ["other"]
    save(run / "report.json", report)
    assert "inconsistent failed answer source inventory" in measured(run)[0]["gaps"]


@pytest.mark.parametrize("reason,audit,valid", [("N/A", "N/A", True), (" ", " ", False), ("N/A", "Other", False)])
def test_excluded_form_requires_a_matching_reason_and_never_replaces_real_fields(tmp_path, reason, audit, valid):
    run = reading(tmp_path)
    path = next((run / "calls").glob("*-form-1.json"))
    call = load(path)
    call["request"]["generationConfig"]["responseSchema"]["properties"]["noForm"] = {"type": "STRING"}
    save(path, dict(call, answer=json.dumps({"form": [], "noForm": reason})))
    report = load(run / "report.json")
    report["integrated"]["forms"][0].update(noForm=audit, fields=0, sources=[], cells=[])
    report["form"]["fields"] = 0
    save(run / "report.json", report)
    bundle = load(run / "bundle.json")
    bundle["anbud"]["sections"] = []
    save(run / "bundle.json", bundle)
    refresh(run)
    out, _ = measured(run)
    assert out["checks"]["form_candidates"] is valid and out["form"]["candidates_excluded"] == 1
    assert not out["checks"]["form_retained"]


def test_a_successful_call_cannot_use_an_invalid_terminal_end_even_when_billed(tmp_path):
    run = reading(tmp_path)
    ledger = read_lines(run / "attempts.jsonl")
    ledger[-2].update(status=502, gateway="invalid")
    write_lines(run / "attempts.jsonl", ledger)
    refresh(run)
    out, _ = measured(run)
    assert out["cost"]["reconciled"] and out["attempts"]["gateway_invalid"] == 1
    assert not out["checks"]["attempt_links"] and out["checks"]["gateway_within_5_usd"] is None


def test_unknown_second_invalid_keeps_only_the_first_receipt_and_blocks_a_pass():
    rows = [meter("before", 0), *pair("frame", "known", 10, 502, USAGE, gateway="invalid"),
            event(11, "wait", id="known", step="frame", reason="invalid", seconds=0),
            *pair("frame", "unknown", 12, 502, None, gateway="invalid"), meter("after", 0.00103125)]
    out = {"gaps": [], "checks": {"finished": False}, "records": {"incomplete": 2}}
    whole.attempts(rows, {}, out, True)
    assert not out["gaps"] and out["attempts"]["gateway_invalid"] == 2
    assert out["attempts"]["gateway_invalid_tokens"] == USAGE
    assert out["attempts"]["gateway_invalid_without_usage"] == out["cost"]["unpriced_attempts"] == 1
    assert out["cost"]["known_usage_usd"] == pytest.approx(0.00103125)
    assert out["cost"]["reconciled"] is out["checks"]["gateway_within_5_usd"] is None


def test_unavailable_producer_is_unknown_and_cannot_verify_a_trial(tmp_path, monkeypatch):
    def unavailable(*args):
        raise RuntimeError("private details")

    monkeypatch.setattr(whole, "producer_matches", unavailable)
    run = reading(tmp_path)
    out, _ = measured(run)
    assert out["checks"]["producer_replay"] is None and not whole.fresh_trial(run)
    assert out["checks"]["request_inputs"] is None
    assert out["gaps"] and "private" not in json.dumps(out)


@pytest.mark.parametrize("target", ["price-id", "missing-pages", "empty-review", "duration", "verified"])
def test_complete_hashes_do_not_prove_stage_inputs_delivery_or_elapsed_time(tmp_path, target):
    run = reading(tmp_path)
    step = {"price-id": "decision-price-001", "missing-pages": "list-1", "empty-review": "review"}.get(target, "frame")
    path = next((run / "calls").glob(f"*-{step}.json"))
    call = load(path)
    check = "request_inputs"
    if target == "price-id":
        call["request"]["questions"] = {"K999": "El?"}
        call["answer"] = json.dumps(dict(json.loads(call["answer"]), probabilities={"K999": 1.0}))
    elif target == "missing-pages":
        call["request"]["contents"][0]["parts"].pop()
    elif target == "empty-review":
        call["answer"] = json.dumps({"flags": [], "checklist": []})
        check = "checklist_delivered"
    elif target == "duration":
        call["seconds"] = 300
        check = "server_timing"
    else:
        report = load(run / "report.json")
        report["quotes"]["verified"] -= 1
        save(run / "report.json", report)
        check = "verified_sources"
    save(path, call)
    refresh(run)
    out, _ = measured(run)
    assert out["checks"]["finished"] and not out["checks"][check] and not whole.fresh_trial(run)


def test_partial_deliveries_and_promoted_hours_fail_with_valid_surviving_evidence(tmp_path):
    run = reading(tmp_path)
    other = dict(REF, q="Lampor 13", line=1, endLine=1)
    bundle = load(run / "bundle.json")
    bundle["posts"][0].update(lvl="B", refs=[other])
    bundle["tables"][0]["rows"][0]["refs"] = []
    bundle["products"].clear()
    save(run / "bundle.json", bundle)
    report = load(run / "report.json")
    report.update(hours_by_lvl={"B": 200})
    save(run / "report.json", report)
    checks = measured(run)[0]["checks"]
    assert checks["final_locations"] and checks["hours_match_report"]
    assert not any(checks[k] for k in ("support_levels", "posts_delivered", "tallies_delivered", "products_delivered"))


def test_preview_needs_a_sourced_list_result_not_an_earlier_empty_batch(tmp_path):
    run = reading(tmp_path)
    paths = [next((run / "calls").glob(f"*-list-{n}.json")) for n in (1, 2)]
    calls = [load(p) for p in paths]
    a, b = [json.loads(c["answer"]) for c in calls]
    a["krav"], b["krav"] = [], a["krav"]
    for row in b["krav"]:
        row["refs"][0]["p"] = 8
    for p, call, answer in zip(paths, calls, (a, b), strict=True):
        save(p, dict(call, answer=json.dumps(answer)))
    boxes = load(run / "b/lines/D1.json")
    boxes[7] = boxes[0]
    save(run / "b/lines/D1.json", boxes)
    save(run / "bundle.json", dict(load(run / "bundle.json"), krav=b["krav"]))
    report = load(run / "report.json")
    for item in report["integrated"]["origins"].values():
        item["step"] = "list-2"
    save(run / "report.json", report)
    refresh(run)
    assert measured(run)[0]["checks"]["preview_observed"]
    out, _ = measured(run, dict(obs(), preview_opened=at(4)))
    assert not out["checks"]["preview_observed"] and "invalid timing evidence" in out["gaps"]


def test_cumulative_holds_cannot_exceed_the_producer_limit():
    starts, ends, waits = {}, {}, {}
    for key, delay in (("x", 90), ("y", 90), ("ok", 0)):
        start, end = pair("frame", key, len(starts) * 91, status=429 if delay else 200, held=bool(delay))
        starts[key] = dict(start, retry=0, segment=1, post_try=1)
        ends[key] = end
        if delay:
            waits[key] = {"reason": "held", "seconds": delay}
    call = dict(starts["ok"], started=at(0), seconds=183, segments=1, attempt_ids=list(starts),
                request={}, takes=[], usage=USAGE)
    assert whole.traced_answer(call, starts, ends, waits)
    waits["x"]["seconds"] += 1
    assert not whole.traced_answer(call, starts, ends, waits)


@pytest.mark.parametrize(("before", "after", "limit", "held", "cap", "charge"), [
    (5.5001464975, 10.5001464975, 15.50, 0, True, 5),
    (10.50, 15.50, 15.50, 0, True, 5),
    (10.50, 15.5000000001, 15.50, 0, False, 5.0000000001),
    (10.50, 15.49, 15.50, 0.02, False, None),
    (5.5001464974, 6, 15.50, 0, False, None),
    (6, 6.01, 10, 0, None, None),
    (6, 6.01, 15.51, 0, None, None),
])
def test_fast_billing_preserves_prior_spend_and_requires_the_new_ceiling(before, after, limit, held, cap, charge):
    rows = [dict(meter("before", before), limit_usd=limit), dict(meter("after", after, held), limit_usd=limit)]
    result = whole.balances(rows, fast=True)
    assert result["pilot_limit_usd"] == 15.5 and result["pilot_with_holds_within_limit"] is cap
    assert result["gateway_usd"] == charge
    if limit != 10:
        assert whole.balances(rows)["gateway_usd"] is None


def test_fast_order_assigns_even_identical_rows_to_their_own_expanded_positions():
    item = {"cat": "arbete", "text": "Montera uttag", "refs": [REF]}
    boxes = {"D1": [[[0, 0, 1, 1, "Lampor 13"], [0, 1, 1, 1, "Lampor 12"]]]}
    answers = {step: {"sidor": [{"d": "D1", "p": 1}], "krav": [item] * count}
               for step, count in (("list-10", 1), ("list-2-b", 2))}
    bundle = {"krav": [dict(item, id=f"K{i}") for i in range(1, 4)]}
    origins = {f"K{i}": {"step": step, "position": pos}
               for i, (step, pos) in enumerate([("list-2-b", 1), ("list-2-b", 2), ("list-10", 1)], 1)}
    report = {"integrated": {"origins": origins, "unsourced": []}, "dropped": []}
    out = {"checks": {}}
    whole.origins(bundle, answers, report, boxes, out, set(), fast=True)
    assert out["checks"]["row_origins"]
    origins["K2"], origins["K3"] = origins["K3"], origins["K2"]
    whole.origins(bundle, answers, report, boxes, out, set(), fast=True)
    assert not out["checks"]["row_origins"]


def test_fast_form_uses_only_positive_leaves_but_must_wait_for_the_whole_intake_prefix():
    intake = {"files": [{"id": d} for d in ("D1", "D2", "D3")]}
    answers = {f"list-{n}": {"sidor": [{"d": d, "p": n, "form": n in (1, 3)}]}
               for n, d in enumerate(("D2", "D2", "D3", "D1"), 1)}
    barriers = whole.form_barriers(intake, answers)
    assert barriers == {"form-1": ("D2", {"list-1", "list-2", "list-4"}), "form-2": ("D3", set(answers))}
    graph = {step: [] for step in answers}
    graph.update({"form-1": ["list-1"], "form-2": ["list-3"], "decision-price-001": list(answers),
                  "frame": [*answers, "decision-price-001"]})
    audit = {"dependencies": graph, "forms": [{"doc": d, "step": step} for step, (d, _) in barriers.items()],
             "pages": [dict(a["sidor"][0], step=s) for s, a in answers.items()]}
    calls = {step: {"step": step, "takes": deps, "retry": 0, "seconds": 1} for step, deps in graph.items()}
    assert whole.dependencies(calls, audit, barriers)
    for step, extra in (("form-1", "list-2"), ("decision-price-001", "form-1"), ("frame", "form-1")):
        graph[step].append(extra)
        assert not whole.dependencies(calls, audit, barriers)
        graph[step].pop()

    def timeline(first):
        order = ["list-1", "list-2", "list-4", "list-3", "form-2", "decision-price-001", "frame"]
        order.insert(first, "form-1")
        rows = []
        for i, step in enumerate(order):
            calls[step]["started"] = at(2 * i)
            rows.extend(pair(step, step, 2 * i))
        return rows

    assert whole.chronological(timeline(3), calls, [], barriers)
    assert not whole.chronological(timeline(2), calls, [], barriers)
    assert not whole.chronological(timeline(1), calls, [], barriers)
    assert not whole.chronological(timeline(3), calls, [])
    assert whole.chronological(timeline(4), calls, [])


def test_raw_hours_and_actual_pricing_spread_cannot_be_hidden_by_rounding_or_categories(tmp_path):
    runs = []
    for i, hours in enumerate([200.04, 190, 179.96], 1):
        run = reading(tmp_path, i, hours=hours)
        h = round(hours, 1)
        report = load(run / "report.json")
        save(run / "report.json", dict(report, hours=h, hours_by_lvl={"A": h}, hours_by_section={"1": h}))
        runs.append(measured(run))
    result = whole.compare(runs)
    assert result["checks"]["hours_within_10_percent"] is False
    assert result["hours"]["by_max"] > 0.1 and result["checks"]["actually_priced_within_10_percent"]
    runs[0][0]["estimate"]["actually_priced"] = 0
    result = whole.compare(runs)
    assert result["checks"]["priced_rows_within_10_percent"]
    assert result["checks"]["actually_priced_within_10_percent"] is False
    assert result["actually_priced"]["by_mean"] == 1.5


@pytest.mark.parametrize("change", ["value", "occurrence"])
def test_readonly_form_value_and_answer_location_are_both_part_of_repeatability(tmp_path, change):
    runs = []
    for i in (1, 2, 3):
        run = reading(tmp_path, i)
        path = next((run / "calls").glob("*-form-1.json"))
        call = load(path)
        fields = json.loads(call["answer"])["form"]
        value = "13" if change == "value" and i == 2 else "12"
        ref = dict(REF, q=f"Lampor {value}", line=1, endLine=1) if i == 2 else REF
        if change == "occurrence" and i == 2:
            lines = load(run / "b/lines/D1.json")
            lines[0][0][4] = ref["q"]
            save(run / "b/lines/D1.json", lines)
        fields[0].update(kind="number", answer={"value": value, "refs": [ref]})
        form, summary = whole.check.form(fields)
        assert form["sections"][0]["fields"][0]["kind"] == "readonly"
        save(path, dict(call, answer=json.dumps({"form": fields})))
        save(run / "bundle.json", dict(load(run / "bundle.json"), anbud=form))
        report = load(run / "report.json")
        report["quotes"]["verified"] += 1
        save(run / "report.json", dict(report, form=summary))
        refresh(run)
        runs.append(measured(run))
    result = whole.compare(runs)
    assert result["checks"]["same_labels"] and result["checks"]["same_cells"] is False


def test_optional_dispatch_digest_binds_the_original_request_and_inputs(tmp_path):
    run = reading(tmp_path)
    ledger = read_lines(run / "attempts.jsonl")
    digests = {}
    for name in records(run):
        record = load(run / "calls" / name)
        data = json.dumps([record["request"], record["takes"]], sort_keys=True).encode()
        digests[record["step"]] = hashlib.sha256(data).hexdigest()
    for row in ledger:
        if row.get("step"):
            row["inputs_sha256"] = digests[row["step"]]
    write_lines(run / "attempts.jsonl", ledger)
    assert measured(run)[0]["checks"]["attempt_links"]
    path = next((run / "calls").glob("*-frame.json"))
    call = load(path)
    call["request"]["contents"][0]["parts"][0]["text"] += "?"
    save(path, call)
    refresh(run)
    assert not measured(run)[0]["checks"]["attempt_links"] and not whole.fresh_trial(run)
