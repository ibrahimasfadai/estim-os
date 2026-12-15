"""eval/label.py asks two trials which posts cover each row of the key and writes the answers. Driven through the
command line with --answers, canned output of `claude -p`, or with a stand-in `claude` on PATH, on the invented run of
test_scorecard; no model is asked."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from test_scorecard import BASE, KEY, cell, make_run, scorecard

ROOT = Path(__file__).resolve().parents[1]
A = [{"id": "r1", "posts": ["1.1"], "reason": "Samma laddbox."}, {"id": "r2", "posts": ["1.2"], "reason": "Samma."},
     {"id": "r3", "posts": [], "reason": "Ingen post om skyltning."}, {"id": "r4", "posts": [], "reason": "Saknas."}]
B = [{**r, "posts": []} if r["id"] == "r2" else r for r in A]


def printed(entries) -> str:
    """What `claude -p --output-format json --json-schema ...` prints for an answer."""
    return json.dumps({"type": "result", "is_error": False, "result": "", "structured_output": {"rows": entries},
                       "modelUsage": {"claude-test-1": {"outputTokens": 10}}})


def label(tmp: Path, answers: list, key=KEY, change=None):
    """eval/label.py given these answers, in order, on the offer rows of key, on make_run's run, which change, when
    given, is called with first."""
    run = make_run(tmp / "test runs")
    if change:
        change(run)
    (tmp / "eval" / "keys").mkdir(parents=True, exist_ok=True)
    (tmp / "eval" / "keys" / "brf-test.json").write_text(json.dumps(key))
    (tmp / "answers.json").write_text(json.dumps(answers))
    return subprocess.run([sys.executable, "-I", str(ROOT / "eval" / "label.py"), "brf-test",
                           "--runs", str(tmp / "test runs"), "--answers", str(tmp / "answers.json")],
                          capture_output=True, text=True, env={**os.environ, "ESTIM_DATA": str(tmp)})


def labels(tmp: Path) -> Path:
    return tmp / "eval" / "labels" / "brf-test" / "20260101-000000.json"


def test_both_trials_are_written_with_the_model_and_the_date_and_the_scorecard_reads_them(tmp_path):
    as_text = json.dumps({"type": "result", "is_error": False, "result": json.dumps({"rows": B})})
    out = label(tmp_path, [printed(A), as_text])
    assert out.returncode == 0, out.stdout + out.stderr
    written = json.loads(labels(tmp_path).read_text())
    assert (written["trials"], written["model"], written["made"][:2]) == ([A, B], "claude-test-1", "20")
    card = scorecard(tmp_path, {}, key=KEY)
    assert [cell(card, f"offer {k}") for k in ("rows", "rows matched", "rows missing", "rows trials disagree")] == [
        "4", "1", "2", "1"]


def test_an_overhead_row_is_not_sent(tmp_path):
    key = {"rows": [*KEY["rows"], {"id": "r5", "what": "Servicebil", "count": 1, "p": 1, "overhead": True}]}
    out = label(tmp_path, [printed(A), printed(B)], key=key)        # answers for r1 to r4 only
    assert out.returncode == 0, out.stdout + out.stderr
    assert json.loads(labels(tmp_path).read_text())["trials"] == [A, B]
    assert cell(scorecard(tmp_path, {}, key=key), "offer rows") == "4"


@pytest.mark.parametrize(("key", "unit"), [
    pytest.param({"rows": [{**KEY["rows"][0], "what": "Laddbox 22 kW"}, *KEY["rows"][1:]]}, "st", id="a row's text"),
    pytest.param({"rows": [*KEY["rows"][:3], {**KEY["rows"][3], "overhead": True}]}, "st", id="the overhead mark"),
    pytest.param(KEY, "h", id="a post"),
])
def test_labels_go_stale_when_what_was_sent_changes(tmp_path, key, unit):
    assert label(tmp_path, [printed(A), printed(B)]).returncode == 0
    out = scorecard(tmp_path, {"brf-test": {"quotes dropped": 2}}, "--check", key=key, unit=unit)
    assert out.returncode == 1
    assert cell(out, "offer rows").endswith(", not labelled")


@pytest.mark.parametrize("bad", [
    pytest.param("Here are the rows: ...", id="not json"),
    pytest.param(printed(A[:3]), id="a row left out"),
    pytest.param(printed([*A, A[0]]), id="a row twice"),
    pytest.param(printed([{**A[0], "posts": ["9.9"]}, *A[1:]]), id="a post the run does not have"),
    pytest.param(printed([{**A[0], "reason": " "}, *A[1:]]), id="no reason"),
    pytest.param(json.dumps({"type": "result", "is_error": True, "result": "overloaded"}), id="an error"),
])
def test_a_malformed_trial_is_asked_again(tmp_path, bad):
    out = label(tmp_path, [bad, printed(A), printed(B)])
    assert out.returncode == 0, out.stdout + out.stderr
    assert "trial 1: the answer is not one entry per offer row with posts of the run, asking again" in out.stderr
    assert json.loads(labels(tmp_path).read_text())["trials"] == [A, B]


def test_a_trial_malformed_twice_exits_1_and_writes_nothing(tmp_path):
    out = label(tmp_path, [printed(A), "no", printed(A[:1])])
    assert out.returncode == 1
    assert out.stderr.splitlines()[-1] == f"trial 2 gave no usable answer twice; {labels(tmp_path)} was not written"
    assert not labels(tmp_path).exists()


def test_a_stand_in_claude_on_path_is_sent_each_row_once_per_trial(tmp_path):
    """A stand-in `claude` on PATH keeps what it is sent and answers A."""
    stand_in = tmp_path / "bin" / "claude"
    stand_in.parent.mkdir()
    (tmp_path / "answer.json").write_text(printed(A))
    stand_in.write_text(f'#!/bin/sh\ncat >> "{tmp_path / "sent.txt"}"\ncat "{tmp_path / "answer.json"}"\n')
    stand_in.chmod(0o755)
    make_run(tmp_path / "test runs")
    (tmp_path / "eval" / "keys").mkdir(parents=True)
    (tmp_path / "eval" / "keys" / "brf-test.json").write_text(json.dumps(KEY))
    out = subprocess.run([sys.executable, "-I", str(ROOT / "eval" / "label.py"), "brf-test",
                          "--runs", str(tmp_path / "test runs")], capture_output=True, text=True,
                         env={**os.environ, "ESTIM_DATA": str(tmp_path),
                              "PATH": f"{stand_in.parent}{os.pathsep}{os.environ['PATH']}"})
    assert out.returncode == 0, out.stdout + out.stderr
    sent = (tmp_path / "sent.txt").read_text().splitlines()
    assert [json.loads(x)["id"] for x in sent if x.startswith('{"id"')] == ["r1", "r2", "r3", "r4"] * 2
    assert json.loads(labels(tmp_path).read_text())["trials"] == [A, A]


def test_a_second_run_asks_again_only_when_what_is_sent_changed(tmp_path):
    assert label(tmp_path, [printed(A), printed(B)]).returncode == 0
    out = label(tmp_path, [])                                                   # no answers left
    assert out.returncode == 0, out.stdout + out.stderr
    assert f"{labels(tmp_path)} holds answers for the run as it is now; not asked again" in out.stdout
    key = {"rows": [{**KEY["rows"][0], "what": "Laddbox 22 kW"}, *KEY["rows"][1:]]}
    assert label(tmp_path, [printed(B), printed(A)], key=key).returncode == 0
    assert json.loads(labels(tmp_path).read_text())["trials"] == [B, A]
    card = scorecard(tmp_path, {"brf-test": {**BASE, "offer rows missing": 2, "offer counts off": 0,
                                             "offer counts above a guide count": 0}}, "--check", key=key)
    assert card.returncode == 0, card.stdout + card.stderr


def test_a_run_whose_result_does_not_come_from_its_records_is_not_labelled(tmp_path):
    """label.py labels no run that the scorecard would not judge, and names the run and the step."""
    def asked_after(run):
        (run / "calls").mkdir()
        (run / "calls" / "03-frame.json").write_text("{}")

    out = label(tmp_path, [printed(A), printed(A)], change=asked_after)
    assert out.returncode == 1 and not labels(tmp_path).exists()
    assert ("Nothing labelled: run 20260101-000000 is not judged: step frame has a record in calls/ that its result "
            "was not built from.") in out.stderr
