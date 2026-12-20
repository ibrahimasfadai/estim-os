"""Local isolation of a single defect on invented inputs. Use only the HTTP fixture and recorded replies."""
import hashlib
import json

import pytest
import test_fast_scheduler as scheduler
from test_integrated import assert_rebuilt, check_dispatches, load, read, ref, reply, run
from test_integrated_recovery import calls

from pipeline import integrated, save

pilot = scheduler.pilot
fast = scheduler.fast


def original(step, body):
    a = reply(step, body)
    if step.startswith("posts-"):
        a["products"][0]["materialIds"] = []
    return a


def test_planner_selects_exact_checked_occurrences_without_copying_quotes(tmp_path):
    from test_evidence import page

    text = "Kabel\u00a023 m"
    first = dict(ref(1), q=text)
    last = dict(first, line=3, endLine=3)
    amount = dict(ref(2), q="Pris [belopp maskerat] kr")
    lines = {"D1": [page(text, "Rubrik", text)], "D2": [page("Pris 7854 kr")]}
    docs = [{"id": d, "kind": kind, "pages": [{"p": 1}]} for d, kind in zip(lines, ("pdf", "xlsx"), strict=True)]
    reader = read.Reader(tmp_path, {"files": docs}, "test", "low", stored=True,
                         integrated={"fast": True, "quality": True})
    rows = [dict(id="K1", cat="arbete", text="Dra kabel", refs=[first], rowContext=dict(first, endLine=2)),
            dict(id="K2", cat="material", text="Kabel", refs=[amount])]
    raw = reply("frame", {})
    table = dict(id="rad", cells=[], lvl="B", refs=[], posts=["1.1"])
    raw["tables"] = [dict(id="shared", title="Längd", cols=[], rows=[table])]
    raw["fill"] = [dict(k="x", label="Pris", value="", src=2)]

    class Planner(integrated.Operations):
        def operation(self, index, step, model, request, takes, check, *args):
            parts = request["contents"][0]["parts"]
            krav, antal = (json.loads(parts[i]["text"].partition("\n")[2]) for i in (1, 3))
            assert "7854" not in str(parts) and "cite" not in krav[0]["rowContext"]
            assert krav[0]["refs"] == [dict(first, cite=1)] and krav[1]["refs"] == [dict(amount, cite=2)]
            assert antal[0]["src"] == dict(last, cite=3)
            for bad in (True, dict(first, q="Kabel 23 m"), dict(first, endLine=3)):
                table["refs"] = [bad]
                with pytest.raises(ValueError):
                    check(raw)
            table["refs"] = [3, 1]
            return check(raw)

    plan = integrated.plan_frame(Planner(reader, lines), rows, {}, [{"refs": [], "src": last}], [],
                                 frozenset(reader.pages))
    assert plan["tables"][0]["rows"][0]["refs"] == [last, first] and table["refs"] == [3, 1]
    assert plan["fill"][0]["src"] == amount and raw["fill"][0]["src"] == 2
    assert rows[0]["refs"] == [first]


def conflict(step, body):
    a = original(step, body)
    if step == "list-1":
        a["krav"].append({"cat": "arbete", "text": "Besiktiga", "refs": [ref(1)]})
    if step == "frame":
        a["outline"][0]["krav"].append("K3")
        a["aside"].append({"id": "K3", "why": "Oklart ansvar"})
    if step == "posts-2":
        a["posts"][0]["pctOf"] = {"label": "Montage"}
    return a


def test_plan_defers_an_old_frame_after_its_numbered_sources_change(fast, monkeypatch, capsys):
    from pipeline import fast_extract

    def reorder(step, body):
        answer = original(step, body)
        if step == "frame":
            answer["fill"] = [dict(k="hus", label="Hus", value="1", src=1)]
        if step == "list-1" and fast["sent"].count(step) == 2:
            answer["krav"].reverse()
        return answer

    fast["args"].append("--quality")
    fast["reply"] = reorder
    run.main(fast["args"])
    monkeypatch.setattr(fast_extract, "LINE_MARKERS", fast_extract.LINE_MARKERS + " Kontrollera igen.")
    run.main([*fast["args"], "--only", "list-1"])
    fast["sent"].clear()
    capsys.readouterr()
    run.main([*fast["args"], "--plan"])
    plan = capsys.readouterr().out
    assert "frame: asked" in plan and "remaining steps depend" in plan
    with pytest.raises(SystemExit, match="planner inputs changed"):
        run.main([*fast["args"], "--only", "posts-1"])
    assert not fast["sent"]


def test_one_conflict_and_one_unused_label_keep_other_work_and_rebuild_from_untouched_replies(fast, monkeypatch):
    fast["args"].append("--quality")
    fast["reply"] = conflict
    folder = run.main(fast["args"])
    assert load(folder / "run.json")["settings"]["integrated"]["quality"] is True
    saved = calls(folder)
    receipts = {r["id"]: r for r in check_dispatches(folder) if r["event"] == "end"}
    for step in ("frame", "posts-2"):
        record = saved[step]
        assert fast["sent"].count(step) == 1
        assert json.loads(record["answer"]) == conflict(step, {})
        assert hashlib.sha256(record["answer"].encode()).hexdigest() == receipts[record["attempt_ids"][-1]][
            "answer_sha256"]
    ram = json.loads(scheduler.parts(fast, "posts-1")[-2]["text"].partition("\n")[2])
    assert ram["outline"][0]["krav"] == ["K1"] and ram["aside"] == []
    assert [r["id"] for r in ram["krav"]] == ["K1"]
    report = load(folder / "report.json")
    audit = report["integrated"]
    assert audit["corrections"] == {"frame": {"conflict": "K3"}, "posts-2": {"unused_pct": "2.1"}}
    assert audit["unmapped"] == audit["unresolved"] == ["K3"]
    assert audit["quantified"] == ["K1", "K2"]
    bundle = load(folder / "bundle.json")
    assert bundle["krav"][2]["status"] == "fraga" and not bundle["krav"][2]["posts"]
    assert "pctOf" not in bundle["posts"][1]
    assert [p["q"] for p in bundle["products"]] == [1, 2]
    flags = {f["id"]: f for f in bundle["flags"] if f.get("internal")}
    assert flags["review-frame"]["refs"] == [ref(1)] and flags["review-posts-2"]["refs"] == [ref(2)]
    assert [f["id"] for f in flags.values() if "K3" in f["title"]] == ["review-frame"]
    fast["sent"].clear()
    monkeypatch.setenv("ESTIM_QUALITY_READING", "1")
    run.main(fast["args"][:-1])
    assert not fast["sent"]
    assert_rebuilt(folder)
    audit["corrections"].clear()
    save(folder / "report.json", report)
    with pytest.raises(read.Stop) as exc:
        run.rebuild(folder)
    assert exc.value.reason == "record"


@pytest.mark.parametrize("defect", ["repeated", "bad_source", "other_error", "missing", "operand", "bad_post_source"])
def test_rejected_answer_never_contributes_to_corrections(fast, defect):
    which = "posts-2" if defect in ("operand", "bad_post_source") else "frame"

    def answer(step, body):
        if step != which or fast["sent"].count(step) != 1:
            return original(step, body)
        a = original(step, body)
        if step == "frame":
            a["outline"][0]["krav"].append("K2")
            a["outline"][1]["krav"] = []
            a["aside"] = [{"id": "K2", "why": "Oklart ansvar"}]
        match defect:
            case "repeated":
                a["aside"].append(a["aside"][0])
            case "bad_source":
                a["fill"] = [{"k": "x", "label": "", "value": "", "src": {**ref(1), "q": "9"}}]
            case "other_error":
                a["pages"]["sections"][0]["k"] = "9"
            case "missing":
                a["outline"][0]["krav"] = ["K2"]
            case "operand":
                a["posts"][0]["pctOf"] = {"label": "Montage", "posts": ["1.1"]}
            case "bad_post_source":
                a["posts"][0]["pctOf"] = {"label": "Montage"}
                a["products"][0]["refs"] = [{**ref(2), "q": "9"}]
        return a

    fast["args"].append("--quality")
    fast["reply"] = answer
    folder = run.main(fast["args"])
    assert fast["sent"].count(which) == 2
    assert not load(folder / "report.json")["integrated"]["corrections"]
    assert len(list((folder / "calls").glob(f"*-{which}.incomplete.json"))) == 1
    check_dispatches(folder)


def test_receipt_must_still_match_ignored_label(fast):
    fast["args"].append("--quality")
    fast["reply"] = conflict
    folder = run.main(fast["args"])
    path = next((folder / "calls").glob("*-posts-2.json"))
    record = load(path)
    record["answer"] = record["answer"].replace("Montage", "Leverans")
    save(path, record)
    report = load(folder / "report.json")
    report["calls"] = read.records(folder)
    save(folder / "report.json", report)
    with pytest.raises(read.Stop) as exc:
        run.rebuild(folder)
    assert exc.value.reason == "record"


def test_no_isolation_for_orphan_nonpriced_or_missing_source():
    rows = [{"id": "K1", "cat": "arbete", "refs": [ref(1)]}, {"id": "K2", "cat": "arbete", "refs": [ref(2)]}]
    frame = reply("frame", {})
    frame["aside"] = [{"id": "K2", "why": "Oklart ansvar"}]
    assert integrated.local_correction("frame", frame, rows) is None
    frame["outline"][0]["krav"] = ["K1", "K2"]
    frame["outline"][1]["krav"] = []
    assert integrated.local_correction("frame", frame, rows) == {"conflict": "K2"}
    for changed in ({"cat": "annans"}, {"refs": []}):
        assert integrated.local_correction("frame", frame, [rows[0], rows[1] | changed]) is None
    frame["aside"][0]["why"] = "  "
    assert integrated.local_correction("frame", frame, rows) is None


@pytest.mark.parametrize("patch", [{"q": None}, {"unit": "%"}, {"unit": " % "}, {"outside": True}, {"lvl": "SM"},
                                   {"t": 0}, {"refs": []}, {"pctOf": {"label": "x", "secs": []}}])
def test_only_isolate_a_label_on_a_sourced_regular_post(patch):
    a = original("posts-1", {})
    a["posts"][0].update({"pctOf": {"label": "x"}}, **patch)
    assert integrated.local_correction("posts", a, []) is None


def test_historical_fast_does_not_normalize_or_change_settings(fast):
    def label(step, body):
        a = reply(step, body)
        if step == "posts-2" and fast["sent"].count(step) == 1:
            a["posts"][0]["pctOf"] = {"label": "Montage"}
        return a

    fast["reply"] = label
    folder = run.main(fast["args"])
    assert fast["sent"].count("posts-2") == 2
    assert "corrections" not in load(folder / "report.json")["integrated"]
    assert "quality" not in load(folder / "run.json")["settings"]["integrated"]
    with pytest.raises(SystemExit, match="same flags"):
        run.main([*fast["args"], "--quality"])


def test_quality_requires_fast(pilot, monkeypatch):
    with pytest.raises(SystemExit) as exc:
        run.main([*pilot["args"], "--quality"])
    assert exc.value.code == 2
    monkeypatch.setenv("ESTIM_QUALITY_READING", "1")
    folder = run.main(pilot["args"])
    assert "quality" not in load(folder / "run.json")["settings"]["integrated"]
