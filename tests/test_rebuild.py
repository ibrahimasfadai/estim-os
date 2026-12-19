"""A finished result built again by the code that runs, from the intake and the answers its run holds
(deploy/rebuild.py, README Deploy), on the invented tender of tests/test_rerun.py. After the run is made, the model
refuses every request and notes it: a rebuild asks nothing, also when a step's request differs from its record. A
merged fix to check is a wrapper of the build that run.py calls."""
import fcntl
import json
import shutil
import sys
import threading
import time
import urllib.request
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import test_rerun  # noqa: E402

from api import reading  # noqa: E402
from api.store import Invalid, Store  # noqa: E402
from deploy import rebuild as rebuilding  # noqa: E402
from pipeline import read, run, save  # noqa: E402

world = test_rerun.world
COUNTS = "{} rebuilt, {} the same, {} cannot be built, {} kept for a stored change, {} being read, {} failed\n"


@pytest.fixture
def made(world, monkeypatch) -> dict:
    """A finished run of the invented tender, the store of its changes with the run pinned, and from then on a model
    that refuses every request, each noted in `asked`."""
    first = run.main(world["args"])
    asked = []

    def refuse(req, timeout):
        asked.append(req.full_url)
        raise test_rerun.http_error(429, test_rerun.REFUSED, **{"X-AI-Gateway": "refused"})

    monkeypatch.setattr(urllib.request, "urlopen", refuse)
    runs, state = world["data"] / "runs", world["data"] / "state"
    store = Store(runs, state)
    assert store.pinned("brf-test") == first.name
    return {"run": first, "runs": runs, "state": state, "store": store, "asked": asked, "args": world["args"]}


def rebuilt(m: dict) -> list[str]:
    """With no folders given, as the unit on the machine runs it: runs/ and state/ of $ESTIM_DATA, the world's."""
    assert m["runs"].parent == m["state"].parent == rebuilding.data_dir()
    return rebuilding.main([])


def otherwise(monkeypatch, change) -> None:
    """From now on check builds each result otherwise, as after a merged fix: change takes the bundle and changes it."""
    built = run.build

    def build(*args):
        bundle, checked, guided = built(*args)
        change(bundle)
        return bundle, checked, guided

    monkeypatch.setattr(run, "build", build)


def files(folder: Path) -> dict[str, bytes]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


def change(m: dict, kind: str, key: str, value) -> dict:
    """An estimator's change of the run, stored as the app sends it."""
    body = {"id": str(uuid.uuid4()), "run_id": m["run"].name, "kind": kind, "key": key, "value": value}
    return m["store"].add("brf-test", m["run"].name, body, "estimator@example.com")[0]


def edit(path: Path, change) -> None:
    """A stored JSON file of the result, changed in place by change, which takes its value."""
    value = json.loads(path.read_bytes())
    change(value)
    save(path, value)


def test_a_rebuild_asks_nothing_also_when_a_request_differs_and_builds_from_the_records(made, monkeypatch, capsys):
    """After a merge that changes the wording of the section request and how check builds, a continued run would ask
    that step again. A rebuild asks nothing: the new result carries the record's answers and the new check, the file
    it replaced is kept byte for byte, and nothing else of the run changes, its records, events and run.json too."""
    r = made["run"]
    monkeypatch.setattr(read, "POSTS", (read.POSTS[0], read.POSTS[1] + " Skriv kort."))
    otherwise(monkeypatch, lambda b: b["meta"].update(name="Byggd av den nya koden"))
    run.main([*made["args"], "--run-id", r.name, "--plan"])
    assert "posts-1: asked, the closing instruction" in capsys.readouterr().out
    before = files(r)
    assert rebuilt(made) == ["rebuilt"]
    assert made["asked"] == []
    assert capsys.readouterr().out == COUNTS.format(1, 0, 0, 0, 0, 0)
    bundle = json.loads((r / "bundle.json").read_bytes())
    assert bundle["meta"]["name"] == "Byggd av den nya koden"
    assert [(p["nr"], p["name"], p["q"]) for p in bundle["posts"]] == [("1.1", "Laddbox Witty Pro", 14)]
    kept, = r.glob("replaced-*")
    assert files(kept) == {"bundle.json": before["bundle.json"]}
    assert {k: v for k, v in files(r).items() if not k.startswith(kept.name)} == {
        **before, "bundle.json": (r / "bundle.json").read_bytes()}


def test_a_rebuild_puts_bundle_json_in_place_after_every_other_file_of_the_result(made):
    """The API serves a run by its bundle.json, so the new one goes in once the rest of the result is there."""
    assert list(run.rebuild(made["run"]))[-2:] == ["report.json", "bundle.json"]


def test_a_result_the_code_builds_the_same_is_not_written_again(made, monkeypatch, capsys):
    """By the folders given, as by hand."""
    r = made["run"]
    seen = {p: p.stat().st_mtime_ns for p in r.rglob("*")}
    monkeypatch.setenv("ESTIM_DATA", str(made["runs"].parent / "elsewhere"))
    assert rebuilding.main(["--runs", str(made["runs"]), "--state", str(made["state"])]) == ["same"]
    assert {p: p.stat().st_mtime_ns for p in r.rglob("*")} == seen
    assert capsys.readouterr() == (COUNTS.format(0, 1, 0, 0, 0, 0), f"brf-test/{r.name}: the same\n")


@pytest.mark.parametrize(("kind", "key", "value", "drop", "lacks"), [
    ("override", "1.1", {"q": 20}, lambda b: b.update(posts=[]), "overrides 1.1, notes 1.1"),
    ("signoff", "K1", {"ok": True}, lambda b: b.update(krav=[k for k in b["krav"] if k["id"] != "K1"]), "signoff K1"),
    ("reviewed", "1", "2026-12-16T10:00:00Z", lambda b: b.update(sections=[]), "reviewed 1"),
], ids=["post", "requirement", "section"])
def test_a_change_whose_key_the_new_result_lacks_keeps_the_old_result(made, monkeypatch, capsys, kind, key, value,
                                                                       drop, lacks):
    """A note on post 1.1 too, which only the new result without posts lacks."""
    r = made["run"]
    change(made, kind, key, value)
    change(made, "note", "1.1", "Kolla antalet")
    otherwise(monkeypatch, drop)
    before = files(r)
    assert rebuilt(made) == ["kept"]
    assert files(r) == before and not list(r.glob("replaced-*"))
    assert capsys.readouterr() == (COUNTS.format(0, 0, 0, 1, 0, 0),
                                   f"brf-test/{r.name}: kept for a stored change: the new result lacks {lacks}\n")


@pytest.mark.parametrize(("kind", "key", "value", "path", "plant"), [
    ("checklist", "C1", "2026-12-16T10:00:00Z", "bundle.json", lambda b: b.update(checklist=[{"id": "C1"}])),
    ("settings", "S1", 2, "bundle.json", lambda b: b.update(settings=[{"items": [{"id": "S1"}]}])),
    ("anbud", "F1", "Ja", "bundle.json", lambda b: b.update(anbud={"sections": [{"fields": [{"id": "F1"}]}]})),
    ("accepted", "D1:LB9", "2026-12-16T10:00:00Z", "b/labels.json", lambda d: d.update(D1={"1": {"LB9": []}})),
], ids=["checklist-item", "setting", "form-field", "drawing-label"])
def test_a_change_whose_key_only_the_stored_result_offers_keeps_it(made, capsys, kind, key, value, path, plant):
    """The stored result offers a key that this code's build of it lacks, as after a fix that drops it, and a stored
    change points to it. The invented tender has no checklist, setting, form field or drawing label of its own."""
    r = made["run"]
    edit(r / path, plant)
    change(made, kind, key, value)
    before = files(r)
    assert rebuilt(made) == ["kept"]
    assert files(r) == before
    said = capsys.readouterr().err
    assert said == f"brf-test/{r.name}: kept for a stored change: the new result lacks {kind} {key}\n"


def test_a_result_made_before_the_label_index_or_with_another_one_is_rebuilt_and_the_old_index_kept(made, capsys):
    """One stored result has no b/labels.json, as before the label index, and one has an index this code no longer
    builds, with a label no change points to: each is rebuilt, and the replaced index is kept at its path."""
    r = made["run"]
    other = shutil.copytree(r, r.parent / "20990101-000001")
    (r / "b" / "labels.json").unlink()
    edit(other / "b" / "labels.json", lambda d: d.update(D1={"1": {"LB9": []}}))
    planted = (other / "b" / "labels.json").read_bytes()
    assert rebuilt(made) == ["rebuilt", "rebuilt"]
    assert (r / "b" / "labels.json").read_bytes() == (other / "b" / "labels.json").read_bytes() == b"{}"
    assert not list(r.glob("replaced-*"))
    kept, = other.glob("replaced-*")
    assert files(kept) == {"b/labels.json": planted, "report.json": files(r)["report.json"]}
    assert capsys.readouterr().err == (f"brf-test/{r.name}: rebuilt: b/labels.json\nbrf-test/{other.name}: rebuilt: "
                                       f"b/labels.json, report.json; the files it replaced are in {kept.name}\n")


def test_a_change_whose_key_the_new_result_keeps_or_the_old_one_lacked_too_does_not_hold_it_back(made, monkeypatch):
    change(made, "override", "1.1", {"q": 20})
    change(made, "accepted", "D1:LB1", "2026-12-16T10:00:00Z")     # no drawing label of the old result
    otherwise(monkeypatch, lambda b: b["meta"].update(name="Byggd av den nya koden"))
    assert rebuilt(made) == ["rebuilt"]


def test_a_change_sent_while_the_rebuild_checks_and_renames_waits_and_is_checked_against_the_new_result(made):
    """The rebuild holds the log's write lock from its check of the keys to its last rename. A change sent meanwhile
    waits, and is then checked against the bundle.json the rebuild left: a post the new result lacks is refused, so no
    change lands between the check and the rename."""
    r, got = made["run"], {}

    def send():
        try:
            got["stored"] = change(made, "override", "1.1", {"q": 3})
        except Invalid as e:
            got["refused"] = str(e)

    with made["store"].closed("brf-test", r.name):
        sender = threading.Thread(target=send)
        sender.start()
        time.sleep(0.5)
        assert sender.is_alive() and got == {}
        save(r / "bundle.json", {**json.loads((r / "bundle.json").read_bytes()), "posts": []})
    sender.join(10)
    assert got == {"refused": f"no post 1.1 in brf-test/{r.name}"}


def test_a_run_a_reading_holds_is_not_touched_and_the_api_sees_a_rebuild_hold_its_run_as_a_reading_starting(
        made, monkeypatch, capsys):
    """A reading holds its run's lock, with its pid in it: the rebuild leaves that run as it is. The rebuild holds the
    lock too, while it builds and renames, so a reading of the run waits for it; it writes no pid, so the API's cancel
    sends it no signal, and a retry or a removal of the run is refused while it runs."""
    r = made["run"]
    otherwise(monkeypatch, lambda b: b["meta"].update(name="Byggd av den nya koden"))
    before = files(r)
    with (r / "lock").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        lock.write("4242")
        lock.flush()
        assert rebuilt(made) == ["busy"]
        assert capsys.readouterr() == (COUNTS.format(0, 0, 0, 0, 1, 0),
                                       f"brf-test/{r.name}: being read: a reading holds its lock\n")
        assert files(r) == {**before, "lock": b"4242"}
        lock.truncate(0)
    seen, built = [], rebuilding.rebuild

    def watched(run_folder: Path) -> dict:
        seen.append(reading.holder(run_folder))
        for refused in (reading.cancel, lambda f: reading.retry(made["runs"].parent / "projects", made["runs"], f)):
            with pytest.raises(reading.Refused) as e:
                refused(run_folder)
            seen.append(e.value.status)
        return built(run_folder)

    monkeypatch.setattr(rebuilding, "rebuild", watched)
    assert rebuilt(made) == ["rebuilt"] and seen == [0, 409, 409]


def test_a_result_this_code_cannot_build_stays_as_it_is(made, tmp_path, capsys):
    """Keep the original results when there are no records, a batch was renamed to krav and villkor without a
    separate form, or the records disagree with the report. A bundle without a report is unfinished and uncounted."""
    runs, r = made["runs"], made["run"]
    half = shutil.copytree(r, runs / "brf-test" / "20990101-000003")
    (half / "report.json").unlink()
    half_before = files(half)
    shutil.copytree(ROOT / "app" / "e2e-live" / "runs" / "kv-asken", runs / "kv-asken")
    older, moved = (shutil.copytree(r, runs / "brf-test" / name) for name in ("20990101-000001", "20990101-000002"))
    (older / "calls" / "001-list-1.json").rename(older / "calls" / "01-krav.json")
    shutil.copy(older / "calls" / "01-krav.json", older / "calls" / "02-villkor.json")
    save(older / "report.json", {**json.loads((older / "report.json").read_bytes()), "calls": read.records(older)})
    (moved / "calls" / "007-antal.json").rename(tmp_path / "antal-2.json")
    folders = (runs / "kv-asken" / "20260101-120000", older, moved)
    before = [files(p) for p in folders]
    assert rebuilt(made) == ["same", "unbuilt", "unbuilt", "unbuilt"]
    assert [files(p) for p in folders] == [{**f, "lock": b""} for f in before]     # the lock it held, empty
    assert files(half) == half_before
    said = capsys.readouterr()
    assert said.out == COUNTS.format(0, 1, 3, 0, 0, 0)
    assert "brf-test/20990101-000001: cannot be built: Stop: step list-1 has no record to give its answer" in said.err
    assert "brf-test/20990101-000002: cannot be built: Stop: the records in calls/ are not the ones its result was " \
        "built from" in said.err
    assert "kv-asken/20260101-120000: cannot be built: FileNotFoundError" in said.err


def test_a_result_with_the_record_of_a_step_this_code_does_not_ask_stays_as_it_is(made, capsys):
    """A separate form record added to a batched reading is a mix of two layouts. A rebuild must refuse it
    instead of losing the form."""
    r = made["run"]
    record = json.loads(next((r / "calls").glob("*-docs-1.json")).read_bytes())
    field = {"section": "Anbud", "label": "Anbudssumma", "kind": "price", "unit": "kr", "answer": None,
             "refs": [{"d": "D1", "p": 1, "q": "Laddplatserna skyltas."}]}
    save(r / "calls" / "09-form.json", {**record, "step": "form", "answer": json.dumps({"form": [field]})})
    save(r / "report.json", {**json.loads((r / "report.json").read_bytes()), "calls": read.records(r)})
    before = files(r)
    assert rebuilt(made) == ["unbuilt"]
    assert files(r) == {**before, "lock": b""}
    said = capsys.readouterr()
    assert said.out == COUNTS.format(0, 0, 1, 0, 0, 0)
    assert f"brf-test/{r.name}: cannot be built: Stop: the records of form answer no step this code asks" in said.err


@pytest.mark.parametrize("at", ["bundle.json", "b/overlaps.json"], ids=["a-replaced-file", "a-new-file"])
def test_a_result_that_fails_to_go_in_place_is_taken_back_and_the_other_runs_go_on(made, monkeypatch, capsys, at):
    """The disk is full as a file goes in: bundle.json, the last, or b/overlaps.json, which the run did not have. The
    files put before it, a b/labels.json and a report.json it replaced and that b/overlaps.json, are taken back, so the
    result is as it was with no replaced-<time>/ left, and the next run is rebuilt."""
    r = made["run"]
    (r / "b" / "overlaps.json").unlink()
    edit(r / "b" / "labels.json", lambda d: d.update(D1={"1": {"LB9": []}}))
    edit(r / "report.json", lambda t: t.update(hours=t["hours"] + 1))
    otherwise(monkeypatch, lambda b: b["meta"].update(name="Byggd av den nya koden"))
    later = shutil.copytree(r, r.parent / "20990101-000001")
    before = files(r)
    saved = run.save

    def full(path: Path, data) -> None:
        if path.as_posix().endswith(f"/{r.name}/{at}"):
            raise OSError(28, "No space left on device")
        saved(path, data)

    monkeypatch.setattr(run, "save", full)
    assert rebuilt(made) == ["failed", "rebuilt"]
    assert files(r) == before and not list(r.glob("replaced-*"))
    said = capsys.readouterr()
    assert said.out == COUNTS.format(1, 0, 0, 0, 0, 1)
    assert f"brf-test/{r.name}: failed: OSError: [Errno 28] No space left on device" in said.err
    assert json.loads((later / "bundle.json").read_bytes())["meta"]["name"] == "Byggd av den nya koden"


@pytest.mark.parametrize("step", ["mkdir", "hardlink_to"])
def test_a_full_disk_as_a_replaced_file_is_kept_leaves_that_file_in_the_run(made, monkeypatch, capsys, step):
    """The disk is full as the first file the rebuild replaces, b/labels.json, is kept in replaced-<time>/, at the
    making of its folder or of its link: the run still holds that file, and its result is as it was."""
    r = made["run"]
    edit(r / "b" / "labels.json", lambda d: d.update(D1={"1": {"LB9": []}}))
    before = files(r)
    real = getattr(Path, step)

    def full(self: Path, *args, **kwargs):
        if any(part.startswith("replaced-") for part in self.parts):
            raise OSError(28, "No space left on device")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, step, full)
    assert rebuilt(made) == ["failed"]
    assert files(r) == before and not list(r.glob("replaced-*"))
    assert capsys.readouterr().err == f"brf-test/{r.name}: failed: OSError: [Errno 28] No space left on device\n"


@pytest.fixture
def legacy(tmp_path, monkeypatch):
    """The ordinary records before batching, including a cut answer kept beside the complete one."""
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **kw: pytest.fail("unexpected network request"))
    monkeypatch.setenv("ESTIM_DATA", str(tmp_path))
    r = tmp_path / "runs" / "hus" / "first"
    settings = {"model": "gemini-4-neon", "thinking": "high", "tender": str(tmp_path), "mask_amounts": False}
    save(r / "run.json", {"settings": settings, "created": "2026-12-17T12:00:00+00:00", "invocations": []})
    docs = []
    for doc, pages in (("D1", 1), ("D2", 100)):
        docs.append({"id": doc, "sha256": doc, "kind": "docx", "name": f"{doc}.docx", "bytes": 100,
                     "pages": [{"p": i, "text": "Anbudssumma", "w": 612, "h": 792} for i in range(1, pages + 1)]})
        save(r / f"b/lines/{doc}.json", [[[0, 0, 10, 4, "Anbudssumma"]]] * pages)
    save(r / "intake.json", {"files": docs})
    ref = {"d": "D1", "p": 1, "q": "Anbudssumma"}
    answers = [
        ("krav", [{"text": "Montera", "cat": "arbete", "refs": []}]),
        ("villkor", {"villkor": [{"text": "Garanti", "cat": "villkor", "refs": []}]}),
        ("frame", {"meta": {"name": "Hus"}, "sections": [{"k": "Z / 2"}, {"k": "A"}],
                   "outline": [{"nr": "2.1", "krav": ["K1"]}]}),
        ("posts-Z_2", {"posts": [{"nr": "2.1", "sec": "Z / 2", "q": 2, "t": 3}]}),
        ("posts-A", [{"nr": "1.1", "sec": "A", "q": 1, "t": 2}]),
        ("review-a", {"flags": [{"id": "F1"}]}),
        ("review-b", {"checklist": [{"id": "C1"}], "products": [{"id": "P1"}]}),
        ("form", {"form": [{"label": "Anbudssumma", "kind": "price", "refs": [ref]}]}),
        ("docs-1", {"docs": [{"id": "D1", "pages": [{"p": 1, "summary": "Formulär"}]},
                             {"id": "D2", "pages": [{"p": 99, "summary": "Slut på första delen"}]}]}),
        ("docs-2", [{"id": "D2", "pages": [{"p": 100, "summary": "Sista sidan"}]}]),
        ("antal", {"tallies": [{"what": "Uttag", "n": 2}]}),
    ]
    for n, (step, answer) in enumerate(answers, 1):
        save(r / "calls" / f"{n:02d}-{step}.json", {"step": step, "answer": json.dumps(answer), "finish": "STOP",
                                                    "usage": {"prompt": 4, "cached": 0, "output": 2, "thoughts": 1}})
    save(r / "calls/01-krav.incomplete.json", {"step": "krav", "finish": "MAX_TOKENS"})
    save(r / "report.json", {"calls": read.records(r)})
    save(r / "bundle.json", {"meta": {"name": "Must be rebuilt from answers"}})
    return r


def test_stored_before_batches_replays_sections_terms_form_and_cross_document_chunks(legacy):
    before = files(legacy)
    result = run.rebuild(legacy)
    assert list(result) == ["b/labels.json", "b/overlaps.json", "b/guides.json", "b/files.json",
                            "report.json", "bundle.json"]
    bundle, report = json.loads(result["bundle.json"]), json.loads(result["report.json"])
    assert list(bundle)[:8] == ["krav", "meta", "sections", "posts", "docs", "flags", "checklist", "products"]
    assert bundle["meta"]["name"] == "Hus" and report["hours"] == 8
    assert [(k["id"], k["text"]) for k in bundle["krav"]] == [("K1", "Montera"), ("K2", "Garanti")]
    assert bundle["krav"][0]["posts"] == ["2.1"] and [p["nr"] for p in bundle["posts"]] == ["2.1", "1.1"]
    assert [bundle[k][0]["id"] for k in ("flags", "checklist", "products", "tables")] == ["F1", "C1", "P1", "counts"]
    assert bundle["anbud"]["sections"][0]["fields"][0]["id"] == "A1"
    assert [p["summary"] for p in bundle["docs"][1]["pages"][-2:]] == ["Slut på första delen", "Sista sidan"]
    assert report["calls"] == read.records(legacy) and report["requests"] == 11 and "asked_again" not in report
    assert run.main([".", "hus", "--run-id", "first", "--stored"]) == legacy
    assert run.main([".", "hus", "--from", str(legacy), "--stored"]) == legacy
    assert files(legacy) == before


@pytest.mark.parametrize("prefix", ["06", "09", "14"])
def test_reused_form_keeps_its_number_when_a_later_frame_changes_section_count(legacy, prefix):
    original = run.rebuild(legacy)
    calls = legacy / "calls"
    (calls / "08-form.json").rename(calls / f"{prefix}-form.json")
    save(legacy / "report.json", {"calls": read.records(legacy)})
    before = files(legacy)
    result = run.rebuild(legacy)
    assert result["bundle.json"] == original["bundle.json"]
    assert json.loads(result["report.json"])["calls"] == read.records(legacy)
    assert files(legacy) == before


@pytest.mark.parametrize("damage", ["hash", "missing", "extra", "mixed", "incomplete", "wrong-step", "wrong-number",
                                    "zero", "same-step", "unreadable", "wrong-answer"])
def test_stored_before_batches_rejects_a_broken_set_of_records(legacy, damage):
    calls = legacy / "calls"
    path = calls / "10-docs-2.json"
    if damage == "hash":
        path.write_bytes(path.read_bytes() + b" ")
    elif damage == "missing":
        path.unlink()
    elif damage in ("extra", "mixed"):
        shutil.copy(path, calls / ("12-docs-3.json" if damage == "extra" else "001-list-1.json"))
    elif damage == "incomplete":
        edit(path, lambda record: record.update(finish="MAX_TOKENS"))
    elif damage == "wrong-step":
        edit(path, lambda record: record.update(step="form"))
    elif damage in ("unreadable", "wrong-answer"):
        edit(path, lambda record: record.update(answer="[" if damage == "unreadable" else '{"form": []}'))
    elif damage == "zero":
        path.rename(calls / "00-docs-2.json")
    elif damage == "same-step":
        shutil.copy(path, calls / "12-docs-2.json")
    else:
        path.rename(calls / "010-docs-2.json")
    if damage != "hash":
        save(legacy / "report.json", {"calls": read.records(legacy)})
    before = files(legacy)
    with pytest.raises(read.Stop) as exc:
        run.rebuild(legacy)
    assert exc.value.reason == "record"
    with pytest.raises(SystemExit, match="cannot rebuild"):
        run.main([".", "hus", "--run-id", "first", "--stored"])
    assert files(legacy) == before
