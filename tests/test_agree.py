"""eval/agree.py counts how two readings of one request differ on the list of what the tender asks. Driven through the
command line with --answers, canned output of `claude -p`, on invented stored answers of an invented tender, and on runs
of the invented tender of tests/test_rerun.py through its stand-in AI gateway; no model is asked."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import test_rerun  # noqa: E402

from pipeline import run  # noqa: E402

world = test_rerun.world
PAGE = ["Elentreprenören monterar sex laddboxar.", "Laddboxarna ska vara typ X.", "Beställaren gräver för kabel.",
        "Entreprenören ska följa AMA EL.", "Skyltning utförs och dokumenteras.", "Lastbalansering ingår.",
        "Elentreprenören ansvarar för laddboxarna."]
LINES = [[[10, 10 + 3 * i, 70, 2, t] for i, t in enumerate(PAGE)]]


def row(text, cat, *lines):
    return {"text": text, "cat": cat, "refs": [{"d": "D1", "p": 1, "q": PAGE[i]} for i in lines]}


ONE = [row("Montera sex laddboxar", "arbete", 0), row("Laddboxar typ X", "material", 1),
       row("Beställaren gräver", "annans", 2), row("Följa AMA EL", "villkor", 3),
       row("Skylta och dokumentera", "arbete", 4), row("Lastbalansering", "material", 5),
       row("Ansvara för laddboxarna och lastbalansering", "villkor", 6)]
TWO = [row("Montera 6 laddboxar", "arbete", 0), row("Leverera laddbox typ X", "material", 6),
       row("Gräva för kabel", "arbete", 2), row("Arbeta enligt AMA EL", "arbete", 3),
       row("Skylta", "arbete", 4), row("Dokumentera skyltning", "arbete", 4),
       row("Ansvara för laddboxarna", "villkor", 6)]


def entry(own, *named, whole=True):
    texts = {f"A{n}": r["text"] for n, r in enumerate(ONE, 1)} | {f"B{n}": r["text"] for n, r in enumerate(TWO, 1)}
    return {"id": own, "match": list(named), "text": [texts[n] for n in named], "whole": bool(named) and whole,
            "reason": "Samma sak." if named else "Saknas."}


# A1 and B1 the same, quoted alike; A2 and B2 the same, with other quotes; A3 another party's, B3 ours; A4 info, B4
# priced; B5 and B6 split A5; A6 in A only; A7 has a part B7 lacks, and B7 is joined into A7.
ANSWER = [entry("A1", "B1"), entry("A2", "B2"), entry("A3", "B3"), entry("A4", "B4"), entry("A5", "B5", "B6"),
          entry("A6"), entry("A7", "B7", whole=False),
          entry("B1", "A1"), entry("B2", "A2"), entry("B3", "A3"), entry("B4", "A4"), entry("B5", "A5"),
          entry("B6", "A5"), entry("B7", "A7")]


def printed(entries) -> str:
    """What `claude -p --output-format json --json-schema ...` prints for an answer."""
    return json.dumps({"type": "result", "is_error": False, "result": "", "structured_output": {"rows": entries}})


def store(data: Path, where: str, krav: list, request="the request") -> None:
    """A stored answer of the krav step, in a run folder with the tender's lines."""
    run = data / where
    (run / "calls").mkdir(parents=True)
    (run / "b" / "lines").mkdir(parents=True)
    (run / "b" / "lines" / "D1.json").write_text(json.dumps(LINES))
    (run / "calls" / "01-krav.json").write_text(json.dumps({
        "model": "m", "started": run.name, "request": {"contents": request},
        "answer": json.dumps({"krav": krav}, ensure_ascii=False)}, ensure_ascii=False))


def tender(data: Path) -> None:
    """Two distinct answers to one request, a copy of one of them in a slice, and an answer to an older request."""
    (data / "eval").mkdir(parents=True)
    (data / "eval" / "jobs.json").write_text(json.dumps([{"slug": "brf-test"}]))
    store(data, "runs/brf-test/20260101-000000", ONE)
    store(data, "slices/x/runs/brf-test/20260101-000001", TWO)
    store(data, "slices/y/brf-test/20260101-000002", TWO)
    store(data, "runs/brf-test/20251201-000000", TWO[:2], request="an older request")


def agree(data: Path, answers: list, *flags: str):
    (data / "answers.json").write_text(json.dumps(answers))
    return subprocess.run([sys.executable, "-I", str(ROOT / "eval" / "agree.py"), "--answers",
                           str(data / "answers.json"), *flags],
                          capture_output=True, text=True, env={**os.environ, "ESTIM_DATA": str(data)})


def cells(out: str) -> dict:
    """{row name: the first job's cell} of the printed table."""
    rows = {}
    for line in out.splitlines()[1:]:
        name, *rest = [c.strip() for c in line.split("  ") if c.strip()]
        rows[name] = rest[0]
    return rows


def test_each_row_gets_its_kind_and_a_second_run_counts_the_same_without_asking(tmp_path):
    tender(tmp_path)
    first = agree(tmp_path, [printed(ANSWER)], "--out", str(tmp_path / "out"))
    assert first.returncode == 0, first.stdout + first.stderr
    got = cells(first.stdout)
    assert got["pairs"] == "1"
    assert {k: v for k, v in got.items() if k not in ("pairs", "lines both cite, of either")} == {
        "same row, quoted alike": "2 (14.3 %)", "same row, other quotes": "2 (14.3 %)",
        "split or joined differently": "4 (28.6 %)", "another party in one": "2 (14.3 %)",
        "priced in one, info in the other": "2 (14.3 %)", "a part in one reading only": "1 (7.1 %)",
        "a part in one reading only, work or material": "0 (0.0 %)", "in one reading only": "1 (7.1 %)",
        "in one reading only, work or material": "1 (7.1 %)", "not judged": "0 (0.0 %)",
        "changes what is priced": "5 (35.7 %)"}
    assert got["lines both cite, of either"] == "5 of 7"
    sheet = (tmp_path / "out" / "brf-test.md").read_text()
    assert "Beställaren gräver för kabel." in sheet and "- names **A5**" in sheet
    again = agree(tmp_path, [])
    assert again.returncode == 0, again.stdout + again.stderr
    assert again.stdout == first.stdout


def test_a_copy_that_is_not_the_named_rows_text_is_asked_again_and_twice_leaves_that_row_not_judged(tmp_path):
    tender(tmp_path)
    wrong = printed([{**e, "text": ["Montera sex laddboxar"]} if e["id"] == "A1" else e for e in ANSWER])
    out = agree(tmp_path, [wrong, wrong])
    assert out.returncode == 1
    assert cells(out.stdout)["not judged"] == "1 (7.1 %)"
    again = agree(tmp_path, [wrong, printed(ANSWER)])
    assert again.returncode == 0, again.stdout + again.stderr
    assert cells(again.stdout)["not judged"] == "0 (0.0 %)"


def test_an_answer_of_another_model_is_not_used(tmp_path):
    tender(tmp_path)
    assert agree(tmp_path, [printed(ANSWER)]).returncode == 0
    out = agree(tmp_path, [printed([e if e["id"] != "A6" else entry("A6", "B7") for e in ANSWER])], "--model", "sonnet")
    assert out.returncode == 0, out.stdout + out.stderr
    assert cells(out.stdout)["in one reading only"] == "0 (0.0 %)"


def test_an_answer_without_every_row_is_asked_again(tmp_path):
    tender(tmp_path)
    out = agree(tmp_path, [printed(ANSWER[1:]), printed(ANSWER)])
    assert out.returncode == 0, out.stdout + out.stderr
    assert cells(out.stdout)["in one reading only"] == "1 (7.1 %)"


def test_the_main_contractors_kind_has_the_status_check_gives_it(tmp_path):
    """check.py shows the main contractor's kind as info, like a condition: against another party's or work it counts as
    a change, against a condition it does not."""
    one = [row("Huvudentreprenören gräver", "huvudentreprenör", 2), row("Montera sex laddboxar", "huvudentreprenör", 0),
           row("Följa AMA EL", "huvudentreprenör", 3)]
    two = [row("Beställaren gräver", "annans", 2), row("Montera 6 laddboxar", "arbete", 0),
           row("Arbeta enligt AMA EL", "villkor", 3)]
    (tmp_path / "eval").mkdir(parents=True)
    (tmp_path / "eval" / "jobs.json").write_text(json.dumps([{"slug": "brf-test"}]))
    store(tmp_path, "runs/brf-test/20260101-000000", one)
    store(tmp_path, "runs/brf-test/20260101-000001", two)
    texts = {f"A{n}": r["text"] for n, r in enumerate(one, 1)} | {f"B{n}": r["text"] for n, r in enumerate(two, 1)}
    answer = [{"id": a, "match": [b], "text": [texts[b]], "whole": True, "reason": "Samma sak."}
              for a, b in [("A1", "B1"), ("A2", "B2"), ("A3", "B3"), ("B1", "A1"), ("B2", "A2"), ("B3", "A3")]]
    got = agree(tmp_path, [printed(answer)])
    assert got.returncode == 0, got.stdout + got.stderr
    rows = cells(got.stdout)
    assert rows["another party in one"] == "2 (33.3 %)"                # against another party's
    assert rows["priced in one, info in the other"] == "2 (33.3 %)"    # against work
    assert rows["same row, quoted alike"] == "2 (33.3 %)"              # against a condition


def test_with_runs_the_answers_of_that_folder_count_alone_to_the_request_last_asked(tmp_path):
    """A trial keeps its answers outside runs/, each copy with the records of the reading it was copied from: an
    older request's answers moved aside in the same run folder, asked before."""
    tender(tmp_path)
    for n, krav in enumerate([ONE, TWO]):
        store(tmp_path, f"trial/{n}/brf-test/20250101-00000{n}", krav, request="the new request")
        aside = tmp_path / "trial" / str(n) / "brf-test" / f"20250101-00000{n}" / "calls-20241201-000000"
        aside.mkdir()
        (aside / "01-krav.json").write_text(json.dumps({
            "model": "m", "started": "20241201-00000" + str(n), "request": {"contents": "an old request"},
            "answer": json.dumps({"krav": [ONE, TWO][1 - n][:2]}, ensure_ascii=False)}, ensure_ascii=False))
    mine = agree(tmp_path, [printed(ANSWER)], "--runs", str(tmp_path / "trial"))
    assert mine.returncode == 0, mine.stdout + mine.stderr
    assert cells(mine.stdout)["pairs"] == "1"
    assert cells(mine.stdout)["changes what is priced"] == "5 (35.7 %)"


def frame_got(folder: Path) -> list[dict]:
    """The list that the frame's request in the run folder carried, without the numbers the frame gave its rows."""
    record = json.loads(next((folder / "calls").glob("*-frame.json")).read_text())
    krav = json.loads(record["request"]["contents"][0]["parts"][-2]["text"].removeprefix("KRAV\n"))
    return [{k: v for k, v in row.items() if k != "id"} for row in krav]


def listed(folder: Path) -> list[dict]:
    """The rows eval/agree.py reads as the run folder's list, by its function listed, as a proof script calls it."""
    code = ("import json, sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); import agree; "
            "print(json.dumps(agree.listed(Path(sys.argv[2]))[1]['krav']))")
    out = subprocess.run([sys.executable, "-I", "-c", code, str(ROOT / "eval"), str(folder)], capture_output=True,
                         text=True)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_a_run_whose_list_was_asked_in_requests_side_by_side_is_read_as_the_rows_the_frame_got(world, monkeypatch):
    """A run's list is read from its list-1, list-2 ... records as the frame got it: each request's rows in the
    requests' order, a quote that is on no page of its document removed. Two runs of the same requests whose answers
    differ are a pair, and the session judges those rows in that order."""
    first = run.main([*world["args"], "--run-id", "20260101-000000"])
    key, batch = test_rerun.ANSWERS["list"]

    def another(parts):     # the second run's list quotes a line that its page does not have
        got = batch(parts)
        return {**got, "krav": [{**k, "refs": [*k["refs"], {"d": "D1", "p": 1, "q": "Laddplatserna målas."}]}
                                if k["text"] == "Skylta laddplatserna" else k for k in got["krav"]]}

    monkeypatch.setitem(test_rerun.ANSWERS, "list", (key, another))
    second = run.main([*world["args"], "--run-id", "20260101-000001"])
    rows = frame_got(first)
    assert len(rows) == 5 and frame_got(second) == rows
    assert listed(first) == rows and listed(second) == rows
    (world["data"] / "eval").mkdir()
    (world["data"] / "eval" / "jobs.json").write_text(json.dumps([{"slug": "brf-test"}]))
    answer = [{"id": f"{own}{n}", "match": [f"{other}{n}"], "text": [r["text"]], "whole": True, "reason": "Samma sak."}
              for own, other in (("A", "B"), ("B", "A")) for n, r in enumerate(rows, 1)]
    got = agree(world["data"], [printed(answer)])
    assert got.returncode == 0, got.stdout + got.stderr
    assert cells(got.stdout)["pairs"] == "1"
    assert cells(got.stdout)["same row, quoted alike"] == "10 (100.0 %)"


def test_a_session_that_runs_out_of_time_says_so_and_what_it_printed_is_kept(tmp_path):
    """A session with no answer within its wait is ended. Each try of the pair says so on stderr, what the session
    printed by then is kept beside the answers, and the rows count as not judged."""
    claude = tmp_path / "bin" / "claude"
    claude.parent.mkdir()
    claude.write_text("#!/bin/sh\necho half an answer\nexec sleep 30\n")
    claude.chmod(0o755)
    code = ("import sys; sys.path.insert(0, sys.argv[1]); from label import ask_claude; "
            "print(ask_claude('Döm paret.', {}, 'opus', 1), end='')")
    printed_by = subprocess.run([sys.executable, "-I", "-c", code, str(ROOT / "eval")], capture_output=True, text=True,
                                env={**os.environ, "PATH": f"{claude.parent}:{os.environ['PATH']}"})
    tender(tmp_path)
    out = agree(tmp_path, [printed_by.stdout, printed_by.stdout])
    assert out.returncode == 1
    assert cells(out.stdout)["not judged"] == "14 (100.0 %)"
    assert out.stderr.count("no answer in 1 s, so the session was ended; what the session printed is in ") == 2
    [kept] = (tmp_path / "eval" / "agree" / "brf-test").glob("*.no-answer.json")
    assert json.loads(json.loads(kept.read_text())["printed"])["stdout"] == "half an answer\n"
