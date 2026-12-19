"""Section routing is advisory, never an estimator's decision or an escape from exact reconciliation."""
import json
from copy import deepcopy

import pytest
import test_fast_scheduler as scheduler
from test_fast_corrections import original
from test_integrated import load, ref, reply, run

from pipeline import evidence, operations, routing

pilot = scheduler.pilot
fast = scheduler.fast


def tally(i=1):
    return {**reply(f"posts-{i}", {})["tallies"][0], "posts": []}


def target(*indices, posts=("2.1",), why=""):
    return {"indices": list(indices), "posts": list(posts), "why": why}


def frame(*groups):
    return {**reply("frame", {}), "tallyPlan": list(groups)}


def part(fast, step, name):
    return json.loads(next(p["text"].partition("\n")[2] for p in scheduler.parts(fast, step)
                           if p.get("text", "").startswith(name + "\n")))


@pytest.mark.parametrize(("uses", "status"), [
    ([], "missing"), (["2.1"], "matched"), (["1.1"], "conflict"), (["2.1", "1.1"], "ambiguous"),
])
def test_target_crosses_sections_without_extra_page_or_automatic_delivery(fast, uses, status):
    def answer(step, body):
        result = original(step, body)
        if step == "list-1":
            result["tallies"] = [tally()]
        elif step == "frame":
            return frame(target(1))
        elif step.startswith("posts-"):
            nr = result["posts"][0]["nr"]
            result["tallies"] = [dict(tally(), posts=[nr])] if nr in uses else []
        return result

    fast["args"].append("--quality")
    fast["reply"] = answer
    folder = run.main(fast["args"])
    assert part(fast, "frame", "ANTAL") == [dict(tally(), index=1)]
    for step, targets in (("posts-1", []), ("posts-2", ["2.1"])):
        ram = part(fast, step, "RAM")
        assert "tallyPlan" not in ram
        assert ram["tallies"] == [dict(tally(), index=1, targets=targets)]
        assert sum("inline_data" in p for p in scheduler.parts(fast, step)) == 1
    report = load(folder / "report.json")
    audit = report["integrated"]
    assert audit["tally_plan"] == {"invalid": [], "observations": [
        {"index": 1, "posts": ["2.1"], "why": "", "status": status, "context": ["1"], "delivered": sorted(uses)}]}
    # Even delivery to the intended post is not reconciliation here. The observation says one, the post says two.
    assert audit["closing"]["unresolved_tallies"] == [1]
    assert not report["dropped"]
    bundle = load(folder / "bundle.json")
    assert "tallyPlan" not in bundle
    assert [p["q"] for p in bundle["posts"]] == [1, 2]
    flag, = [f for f in bundle["flags"] if f["id"] == "tally-1"]
    assert flag["refs"] == [ref(1)] and "2.1" in flag["posts"] and "2.1" in flag["desc"]
    assert "Kontrollera" in flag["desc"]
    if status == "matched":
        assert "mängden 2" in flag["desc"]
    assert all((folder / k).read_bytes() == v for k, v in run.rebuild(folder).items())


@pytest.mark.parametrize("case", ["direct", "assumption", "outside", "other count", "other source",
                                  "unknown contribution", "post demotion", "count demotion", "shared", "guide"])
def test_direct_observation_requires_single_supported_quantity_after_final_checks(fast, case):
    observed = tally(2)
    if case == "post demotion":
        observed["n"] = 7  # The exact quote survives, but it does not state 7.
    if case == "count demotion":
        observed["src"] = None
    if case == "guide":
        observed["guide"] = ref(2)

    def answer(step, body):
        a = original(step, body)
        if step == "list-1":
            a["tallies"] = [observed]
        elif step == "frame":
            a["tallyPlan"] = [target(1)]
            if case == "shared":
                a["outline"].append({"nr": "2.2", "sec": "2", "name": "Prov", "krav": []})
                a["tallyPlan"][0]["posts"].append("2.2")
        elif step == "posts-2":
            post = a["posts"][0]
            post["q"] = observed["n"]
            uses: list[dict] = [dict(observed, posts=["2.1"])]
            a["tallies"] = uses
            match case:
                case "assumption":
                    post["lvl"] = "A"
                case "outside":
                    post.update(option="Tillval", outside=True)
                case "other count":
                    uses.append(dict(observed, what="Andra", posts=["2.1"]))
                case "unknown contribution":
                    uses.append(dict(observed, what="Andra", n=None, posts=["2.1"]))
                case "other source":
                    post["qtyRefs"] = [dict(ref(2), q="2 uttag")]
                case "count demotion":
                    post["lvl"] = "R"
                case "shared":
                    a["posts"].append(dict(post, nr="2.2", name="Prov", krav=[]))
                    a["tallies"][0]["posts"].append("2.2")
        return a

    fast["args"].append("--quality")
    fast["reply"] = answer
    folder = run.main(fast["args"])
    report, bundle = load(folder / "report.json"), load(folder / "bundle.json")
    audit = report["integrated"]
    assert audit["tally_plan"]["observations"][0]["status"] == "matched"
    assert audit["closing"]["unresolved_tallies"] == ([] if case == "direct" else [1])
    assert bundle["qualityReview"]["unresolvedTallies"] == int(case != "direct")
    flags = [f for f in bundle["flags"] if f["id"] == "tally-1"]
    assert bundle["posts"][1]["q"] == observed["n"]
    if case == "direct":
        assert not flags and bundle["posts"][1]["lvl"] == "B"
    else:
        flag, = flags
        assert flag["internal"] and "2.1" in flag["posts"] and flag["refs"] == [ref(2)]
        if case in ("post demotion", "count demotion"):
            assert bundle["posts"][1]["lvl"] == "A" and "Källkontrollen" in flag["desc"]
    assert all((folder / k).read_bytes() == v for k, v in run.rebuild(folder).items())


def test_suggested_exclusion_reaches_estimator_with_original_reference_and_remains_unresolved(fast):
    def answer(step, body):
        a = original(step, body)
        if step == "list-1":
            a["tallies"] = [tally()]
        elif step == "frame":
            a["tallyPlan"] = [target(1, posts=(), why="Annan leverantör")]
        elif step.startswith("posts-"):
            a["tallies"] = []
        return a

    fast["args"].append("--quality")
    fast["reply"] = answer
    folder = run.main(fast["args"])
    assert load(folder / "report.json")["integrated"]["closing"]["unresolved_tallies"] == [1]
    flag = next(f for f in load(folder / "bundle.json")["flags"] if f["id"] == "tally-1")
    assert flag["internal"] and flag["refs"] == [ref(1)] and not flag["posts"]
    assert "Annan leverantör" in flag["desc"] and "Kontrollera mot källan" in flag["desc"]


@pytest.mark.parametrize("bad", [
    target(), target(0), target(True), target(-1), target(2), target(1, 1),
    target(1, posts=("3.1",)), target(1, posts=("2.1", "2.1")), target(1, why="Osäker"), target(1, posts=()),
])
def test_invalid_hints_keep_context_and_never_add_a_target(bad):
    t = [tally()]
    routes = routing.plan(frame(bad), t)
    assert routes["invalid"] == [1]
    assert routing.for_section(routes, t, "2", {"2.1"}, frozenset()) == []
    assert routing.for_section(routes, t, "1", {"1.1"}, frozenset({("D1", 1)})) == [dict(t[0], index=1, targets=[])]
    if bad == target(True) and type(bad["indices"][0]) is bool:
        with pytest.raises(ValueError, match="expected integer"):
            operations.shape(frame(bad), evidence.schema("frame", quality=True))


def test_duplicate_assignments_do_not_prefer_one_or_block_unrelated_groups():
    t = [tally(), tally(2)]
    routes = routing.plan(frame(target(1), target(1, posts=("1.1",)), target(2)), t)
    assert routes["invalid"] == [1, 2]
    assert routing.for_section(routes, t, "2", {"2.1"}, frozenset()) == [dict(t[1], index=2, targets=["2.1"])]
    trace = routing.audit(routes, t, [dict(t[0], posts=["2.1"])])
    assert [row["status"] for row in trace["observations"]] == ["invalid", "missing"]


def test_one_record_per_input_including_unknowns_unverified_exclusions_and_reused_pages():
    t = [tally(), tally(2), dict(tally(), src=None, refs=[], guide=ref(1)), dict(tally(), n=None)]
    before = deepcopy(t)
    routes = routing.plan(frame(target(1, 3, 4), target(2, posts=(), why="Annan leverantör")), t)
    assert routing.for_section(routes, t, "2", {"2.1"}, frozenset({("D1", 1)})) == [
        dict(v, index=i, targets=[] if i == 3 else ["2.1"]) for i, v in enumerate(t, 1) if i != 2]
    observed = routing.audit(routes, t, [dict(t[0], posts=["2.1"], n=99)])["observations"]
    assert [row["status"] for row in observed] == ["missing", "aside", "unsourced", "unknown"]
    assert t == before


def test_exact_contextual_match_is_distinct_from_guessing_a_duplicate():
    delivered = [dict(tally(), posts=["1.1"])]
    for count, status in ((1, "contextual"), (2, "ambiguous")):
        t = [tally()] * count
        result = routing.audit(routing.plan(frame(), t), t, delivered)
        assert [row["status"] for row in result["observations"]] == [status] * count


def test_direct_observation_cannot_verify_two_separate_charges_for_the_same_line(fast):
    def answer(step, body):
        result = original(step, body)
        if step == "list-1":
            result["tallies"] = [tally(2)]
        if step == "frame":
            result["tallyPlan"] = [target(1)]
            result["outline"].append({"nr": "2.2", "sec": "2", "name": "Extra", "krav": []})
        if step == "posts-2":
            post = result["posts"][0]
            broader = dict(ref(2), endLine=2, q=ref(2)["q"] + "\nAngebud")
            result["posts"].append(dict(post, nr="2.2", name="Extra", krav=[], refs=[broader]))
        return result

    fast["args"].append("--quality")
    fast["reply"] = answer
    folder = run.main(fast["args"])
    bundle = load(folder / "bundle.json")
    assert [p["q"] for p in bundle["posts"]] == [1, 2, 2]
    assert bundle["qualityReview"]["unresolvedTallies"] == 1
    flag, = [f for f in bundle["flags"] if f["id"] == "tally-1"]
    assert "dubbelräkning" in flag["desc"] and flag["refs"] == [ref(2)]
