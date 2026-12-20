"""A refresh retires the prior intake and attempts together and cannot leave the app with a dangling pin."""
import fcntl
import json
import urllib.request
from pathlib import Path
from uuid import uuid4

import pytest
from test_integrated import assert_rebuilt, load, pdf, rebuilt_after_replacements, reply, run
from test_integrated import pilot as pilot

from api.store import Store
from pipeline import integrated, operations


def open_store(folder, state="state"):
    return Store(folder.parents[1], folder.parents[2] / state)


def committed(folder):
    return {name: (folder / name).read_bytes() for name in
            ("bundle.json", "report.json", "intake.json", "b/labels.json", "b/lines/D1.json")}


def change_extraction(monkeypatch):
    monkeypatch.setattr(integrated, "EXTRACT", integrated.EXTRACT + "!")


@pytest.mark.parametrize("mode", ["only", "fresh", "ordinary"])
def test_refresh_does_not_unpublish_a_pinned_estimate_or_change_any_project(pilot, monkeypatch, mode):
    args = pilot["args"]
    folder = run.main(args)
    store = open_store(folder)
    assert store.pinned("hus") == "r1"
    store.add("hus", "r1", {"id": str(uuid4()), "run_id": "r1", "kind": "override", "key": "1.1",
                             "value": {"q": 17}}, "reader")
    run.main([*args[:-1], "r2", "--from", str(folder)])
    run.main([args[0], "annat", *args[2:], "--from", str(folder)])
    snapshot, edits, projects = committed(folder), store.changes(), store.projects()
    assert len(projects) == 2 and store.finished("hus") == ["r1", "r2"]
    store.db.parent.rename(store.db.parent.with_name("relocated"))
    pilot["sent"].clear()
    change_extraction(monkeypatch)
    if mode == "ordinary":
        pilot["balance"] = {**pilot["balance"], "spent_usd": 10}
    extra = {"only": ["--only", "list-1"], "fresh": ["--fresh"], "ordinary": []}[mode]
    with pytest.raises(SystemExit, match=r"pinned.*--from"):
        run.main([*args, *extra])
    assert not pilot["sent"]
    store = open_store(folder, "relocated")
    assert store.projects() == projects and store.changes() == edits
    assert store.pinned("hus") == "r1" and store.finished("hus") == ["r1", "r2"]
    assert committed(folder) == snapshot and not (folder / run.REFRESH).exists()
    assert_rebuilt(folder)


def test_older_finished_run_without_permission_stays_protected_before_the_app_starts(pilot):
    folder = run.main(pilot["args"])
    (folder / ".replaceable").unlink(missing_ok=True)
    original = committed(folder)
    pilot["sent"].clear()
    with pytest.raises(SystemExit, match="--from"):
        run.main([*pilot["args"], "--fresh"])
    assert not pilot["sent"] and committed(folder) == original


def test_first_pin_cannot_choose_a_copy_retired_during_listing(pilot, monkeypatch):
    args = pilot["args"]
    source = run.main(args)
    store = open_store(source)
    assert store.finished("hus") == ["r1"]
    copy = run.main([*args[:-1], "r2", "--from", str(source)])
    flock, unlink = fcntl.flock, Path.unlink

    def retire_first(lock, mode):
        # The listing saw the copy, but the writer wins the race for it.
        monkeypatch.setattr(fcntl, "flock", lambda fd, flags: flock(fd, flags | fcntl.LOCK_NB))
        operations.replacement(copy, unpublish=True)
        return flock(lock, mode)

    def during_retirement(path, *a, **kw):
        if path == copy / "bundle.json":
            # A second listing must wait. A pin here would lose its bundle at the next instruction.
            with pytest.raises(BlockingIOError):
                store.pinned("hus")
        return unlink(path, *a, **kw)

    monkeypatch.setattr(fcntl, "flock", retire_first)
    monkeypatch.setattr(Path, "unlink", during_retirement)
    assert store.pinned("hus") == "r1"
    assert not (copy / "bundle.json").exists()
    assert (copy / ".replaceable").is_file()


def test_pinned_unchanged_run_and_copy_are_free_and_leave_original_in_place(pilot):
    args = pilot["args"]
    folder = run.main(args)
    store = open_store(folder)
    assert store.pinned("hus") == "r1"
    snapshot = committed(folder)
    inode = (folder / "bundle.json").stat().st_ino
    pilot["sent"].clear()
    for extra in ([], ["--stored"], ["--plan"], ["--only", "list-1"]):
        run.main([*args, *extra])
    copy = run.main([*args[:-1], "r2", "--from", str(folder)])
    assert not pilot["sent"]
    assert (folder / "bundle.json").stat().st_ino == inode
    assert committed(folder) == snapshot and (copy / "bundle.json").read_bytes() == snapshot["bundle.json"]
    assert store.pinned("hus") == "r1" and store.finished("hus") == ["r1", "r2"]


def test_from_cannot_copy_half_a_generation_or_overwrite_a_concurrently_finished_run(pilot, monkeypatch):
    args = pilot["args"]
    source = run.main(args)
    dest = source.with_name("r2")
    copy = [*args[:-1], dest.name, "--from", str(source)]
    with (source / "lock").open() as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with pytest.raises(SystemExit, match="being read"):
            run.main(copy)
    assert not dest.exists()
    before = committed(source)
    guard = run.guard

    def finish(*a):
        guard(*a)
        # The competing reader won the destination after --from's initial existence check.
        (dest / "bundle.json").write_bytes(b"concurrent publication")

    monkeypatch.setattr(run, "guard", finish)
    with pytest.raises(SystemExit, match="--from starts a new run"):
        run.main(copy)
    assert (dest / "bundle.json").read_bytes() == b"concurrent publication" and committed(source) == before


def expect_requests_to(monkeypatch, name):
    fetch = urllib.request.urlopen

    def request(req, timeout):
        if req.has_header("X-run"):
            assert req.get_header("X-run") == f"hus/{name}"
            req.add_header("X-run", "hus/r1")  # the common stand-in accepts r1 only
        return fetch(req, timeout)

    monkeypatch.setattr(urllib.request, "urlopen", request)


def test_new_id_can_start_fresh_from_a_pinned_estimate(pilot, monkeypatch):
    args = pilot["args"]
    folder = run.main(args)
    store = open_store(folder)
    assert store.pinned("hus") == "r1"
    original = committed(folder)
    (Path(args[0]) / "Hus 3.pdf").write_bytes(pdf(["Installera 3 uttag", "Angebud", "Pris kr"]))
    pilot["sent"].clear()
    expect_requests_to(monkeypatch, "r2")
    copy = run.main([*args[:-1], "r2", "--from", str(folder), "--fresh"])
    assert len(pilot["sent"]) == 11 and not (copy / "inherited").exists()
    assert len(load(copy / "report.json")["integrated"]["pages"]) == 3
    assert store.pinned("hus") == "r1" and store.finished("hus") == ["r1", "r2"]
    assert committed(folder) == original
    assert_rebuilt(copy)


def test_cancel_new_copy_at_publication_can_resume_without_rebilling_or_disturbing_pin(pilot, monkeypatch):
    args = pilot["args"]
    source = run.main(args)
    store = open_store(source)
    previous = store.projects()
    dest = source.with_name("r2")
    save = run.save
    pilot["sent"].clear()

    def interrupt(path, value):
        if path == dest / "bundle.json":
            raise KeyboardInterrupt
        save(path, value)

    with monkeypatch.context() as m:
        m.setattr(run, "save", interrupt)
        with pytest.raises(KeyboardInterrupt):
            run.main([*args[:-1], dest.name, "--from", str(source)])
    assert store.finished("hus") == ["r1"] and store.projects() == previous
    run.main([*args[:-1], dest.name])
    assert not pilot["sent"] and store.finished("hus") == ["r1", "r2"] and store.projects() == previous
    assert_rebuilt(dest)


def test_first_pin_while_answer_is_in_flight_wins_before_replacement(pilot, monkeypatch):
    args = pilot["args"]
    folder = run.main(args)
    run.main([*args[:-1], "r2", "--from", str(folder)])
    original = committed(folder)
    pilot["sent"].clear()
    change_extraction(monkeypatch)

    def pin(step, request):
        assert step == "list-1"
        open_store(folder).pin("hus", "r1")
        return reply(step, request)

    pilot["reply"] = pin
    with pytest.raises(SystemExit, match="pinned"):
        run.main(args)
    store = open_store(folder)
    assert pilot["sent"] == ["list-1"]
    assert store.projects()[0]["run_id"] == "r1" and not store.changes()
    assert committed(folder) == original
    attempts = rebuilt_after_replacements(folder, billed=1)["integrated"]["attempts"]
    assert attempts["started"] == attempts["finished"] == 11


@pytest.mark.parametrize("mode", ["exhausted", "failed-only"])
def test_unpaid_preflight_or_failed_step_keeps_previous_generation(pilot, monkeypatch, mode):
    args = pilot["args"]
    folder = run.main(args)
    before = committed(folder)
    pilot["sent"].clear()
    change_extraction(monkeypatch)
    extra = []
    if mode == "exhausted":
        pilot["balance"] = {**pilot["balance"], "spent_usd": 10}
    if mode == "failed-only":
        extra = ["--only", "list-1"]
        pilot["reply"] = lambda *_: {}
    with pytest.raises(SystemExit):
        run.main([*args, *extra])
    if mode == "exhausted":
        assert not pilot["sent"]
    assert committed(folder) == before
    assert open_store(folder).projects()[0]["run_id"] == "r1"
    report = rebuilt_after_replacements(folder, billed=2 if mode == "failed-only" else 0)
    attempts = report["integrated"]["attempts"]
    assert attempts["started"] == 10 + len(pilot["sent"])
    assert attempts["without_usage"] == 0


@pytest.mark.parametrize("boundary", ["calls", "archive"])
def test_fresh_archiving_survives_interruption_without_old_pages_or_charges(pilot, monkeypatch, boundary, capsys):
    args = pilot["args"]
    folder = run.main(args)
    previous = (folder / "attempts.jsonl").read_bytes()
    (Path(args[0]) / "Hus 3.pdf").write_bytes(pdf(["Installera 3 uttag", "Angebud", "Pris kr"]))
    real_move, real_rename = run.shutil.move, Path.rename

    def stop_after_move(src, dst, *a, **kw):
        moved = real_move(src, dst, *a, **kw)
        if src == folder / boundary:
            raise KeyboardInterrupt
        return moved

    def stop_after_rename(src, dst):
        moved = real_rename(src, dst)
        if src == folder / boundary or (boundary == "archive" and src == folder / run.REFRESH / "calls"):
            raise KeyboardInterrupt
        return moved

    with monkeypatch.context() as m:
        m.setattr(run.shutil, "move", stop_after_move)
        m.setattr(Path, "rename", stop_after_rename)
        with pytest.raises(KeyboardInterrupt):
            run.main([*args, "--fresh"])
    assert (folder / run.REFRESH).is_dir() and not (folder / "bundle.json").exists()
    assert json.loads((folder / "events.jsonl").read_text().splitlines()[-1])["outcome"] == "cancelled"
    pilot["sent"].clear()
    run.main([*args, "--plan"])
    assert "--fresh" in capsys.readouterr().out and not pilot["sent"]
    with pytest.raises(SystemExit, match="unfinished refresh"):
        run.main([*args[:-1], "copy", "--from", str(folder)])
    assert not folder.with_name("copy").exists()
    run.main(args)
    assert not (folder / run.REFRESH).exists()
    audit = load(folder / "report.json")["integrated"]
    assert [s["d"] for s in audit["pages"]] == ["D1", "D2", "D3"]
    assert audit["attempts"]["started"] == len(pilot["sent"]) == 11
    [archive] = folder.glob("calls-*")
    assert (archive / "attempts.jsonl").read_bytes() == previous
    assert len(load(archive / "previous/intake.json")["files"]) == 2
    assert_rebuilt(folder)


def interrupt_copy(monkeypatch, source, where):
    copytree, copyfile = run.shutil.copytree, run.shutil.copyfile

    def before_records(src, dst, *args, **kwargs):
        if where == "calls" and Path(src) == source / "calls":
            raise KeyboardInterrupt
        return copytree(src, dst, *args, **kwargs)

    def at_ledger(src, dst, *args, **kwargs):
        if where == "ledger" and src == source / "attempts.jsonl":
            Path(dst).write_bytes(b'{"event":')
            raise KeyboardInterrupt
        return copyfile(src, dst, *args, **kwargs)

    monkeypatch.setattr(run.shutil, "copytree", before_records)
    monkeypatch.setattr(run.shutil, "copyfile", at_ledger)


@pytest.mark.parametrize("where", ["calls", "ledger"])
def test_cut_copy_resumes_with_every_paid_record_and_one_complete_ledger(pilot, monkeypatch, where):
    args = pilot["args"]
    source = run.main(args)
    store = open_store(source)
    previous, original = store.projects(), committed(source)
    dest = source.with_name("r2")
    again = [*args[:-1], dest.name]
    copy = [*again, "--from", str(source)]
    pilot["sent"].clear()
    with monkeypatch.context() as m:
        interrupt_copy(m, source, where)
        with pytest.raises(KeyboardInterrupt):
            run.main(copy)
    assert (dest / run.COPY).is_file() and not (dest / "bundle.json").exists()
    assert not (dest / "attempts.jsonl").exists()
    with pytest.raises(SystemExit, match="unfinished copy"):
        run.main([*args[:-1], "r3", "--from", str(dest)])
    with pytest.raises(SystemExit, match="unfinished copy"):
        run.main([*again, "--fresh"])
    assert not dest.with_name("r3").exists()
    run.main(copy if where == "ledger" else again)
    assert not pilot["sent"] and not (dest / run.COPY).exists()
    assert load(dest / "run.json")["run_id"] == dest.name
    assert run.records(dest) == run.records(source) and len(run.records(dest)) == 10
    [ledger] = (dest / "inherited").glob("*.jsonl")
    assert ledger.read_bytes() == (source / "attempts.jsonl").read_bytes()
    assert_rebuilt(dest)
    assert committed(source) == original and store.projects() == previous


def test_cut_copy_cannot_switch_sources_or_mix_generations(pilot, monkeypatch):
    args = pilot["args"]
    source = run.main(args)
    other = run.main([*args[:-1], "other", "--from", str(source)])
    again = [*args[:-1], "r2"]
    pilot["sent"].clear()
    with monkeypatch.context() as m:
        interrupt_copy(m, source, "ledger")
        with pytest.raises(KeyboardInterrupt):
            run.main([*again, "--from", str(source)])
    with pytest.raises(SystemExit, match="unfinished copy"):
        run.main([*again, "--from", str(other)])
    missing = source.rename(source.with_name("away"))
    with pytest.raises(SystemExit, match=r"no run\.json"):
        run.main(again)
    missing.rename(source)
    with (source / "lock").open() as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with pytest.raises(SystemExit, match="being read"):
            run.main(again)
    saved = (source / "attempts.jsonl").read_bytes()
    (source / "attempts.jsonl").write_bytes(saved + b"\n")
    with pytest.raises(SystemExit, match="changed during the copy"):
        run.main(again)
    (source / "attempts.jsonl").write_bytes(saved)
    dest = run.main(again)
    assert not pilot["sent"] and run.records(dest) == run.records(source)


def test_copy_finishes_unanswered_work_and_a_second_copy_inherits_both_ledgers(pilot, monkeypatch):
    args = pilot["args"]

    def stop(step, request):
        if step == "frame":
            raise KeyboardInterrupt
        return reply(step, request)

    pilot["reply"] = stop
    with pytest.raises(KeyboardInterrupt):
        run.main(args)
    source = pilot["folder"]
    saved = {run.step_of(name) for name in run.records(source)}
    assert "list-1" in saved and "frame" not in saved
    pilot["sent"].clear()
    pilot["reply"] = reply
    expect_requests_to(monkeypatch, "r2")
    dest = run.main([*args[:-1], "r2", "--from", str(source)])
    assert saved.isdisjoint(pilot["sent"]) and "frame" in pilot["sent"]
    assert not (source / "bundle.json").exists()
    assert_rebuilt(dest)
    pilot["sent"].clear()
    third = run.main([*args[:-1], "r3", "--from", str(dest)])
    assert not pilot["sent"] and load(third / "report.json")["integrated"]["attempts"]["started"] == 0
    assert {p.read_bytes() for p in (third / "inherited").glob("*.jsonl")} == {
        (folder / "attempts.jsonl").read_bytes() for folder in (source, dest)}
    assert_rebuilt(third)


@pytest.mark.parametrize("missing", ["answer", "ledger"])
def test_a_damaged_publication_cannot_be_recopied_as_new_billable_work(pilot, missing):
    args = pilot["args"]
    source = run.main(args)
    pilot["sent"].clear()
    before = next((source / "calls").glob("*-list-1.json")) if missing == "answer" else source / "attempts.jsonl"
    held = before.rename(source / "held")
    copy = [*args[:-1], "r2", "--from", str(source)]
    with pytest.raises(SystemExit, match=r"missing the records|invalid dispatch history"):
        run.main(copy)
    assert not pilot["sent"] and (source.with_name("r2") / run.COPY).is_file()
    held.rename(before)
    dest = run.main(copy)
    assert not pilot["sent"] and run.records(dest) == run.records(source)
