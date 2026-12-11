"""eval/label.py asks two trials which posts cover each row of the key, and two whether the tender asks for each post
with quotes, and writes the answers. Driven through the command line with --answers, canned output of `claude -p`, or
with a stand-in `claude` on PATH, on the invented run of test_scorecard; no model is asked."""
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
YES = [{"nr": "1.1", "asked": True, "reason": "Entreprenören ska montera dem."}]
NO = [{**YES[0], "asked": False}]


def printed(entries, field="rows") -> str:
    """What `claude -p --output-format json --json-schema ...` prints for an answer."""
    return json.dumps({"type": "result", "is_error": False, "result": "", "structured_output": {field: entries},
                       "modelUsage": {"claude-test-1": {"outputTokens": 10}}})


ASKED = (printed(YES, "posts"),) * 2     # both trials say the tender asks for post 1.1


def label(tmp: Path, answers: list, key=KEY, asked=ASKED):
    """eval/label.py given the answers on the offer rows, then those on whether the tender asks for post 1.1."""
    make_run(tmp / "test runs")
    if key is not None:
        (tmp / "eval" / "keys").mkdir(parents=True, exist_ok=True)
        (tmp / "eval" / "keys" / "brf-test.json").write_text(json.dumps(key))
    (tmp / "answers.json").write_text(json.dumps([*answers, *asked]))
    return subprocess.run([sys.executable, "-I", str(ROOT / "eval" / "label.py"), "brf-test",
                           "--runs", str(tmp / "test runs"), "--answers", str(tmp / "answers.json")],
                          capture_output=True, text=True, env={**os.environ, "ESTIM_DATA": str(tmp)})


def labels(tmp: Path, question="") -> Path:
    return tmp / "eval" / "labels" / "brf-test" / f"20260101-000000{question}.json"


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


# ---- does the tender ask for the posts ----

def test_only_posts_with_quotes_are_sent_each_quote_with_its_passage_and_no_quantity_quotes(tmp_path):
    """A stand-in `claude` on PATH keeps what it is sent and says yes. The job has no key, so only the posts are asked
    about."""
    make_run(tmp_path / "test runs")
    stand_in = tmp_path / "bin" / "claude"
    stand_in.parent.mkdir()
    (tmp_path / "answer.json").write_text(printed(YES, "posts"))
    stand_in.write_text(f'#!/bin/sh\ncat >> "{tmp_path / "sent.txt"}"\ncat "{tmp_path / "answer.json"}"\n')
    stand_in.chmod(0o755)
    out = subprocess.run([sys.executable, "-I", str(ROOT / "eval" / "label.py"), "brf-test",
                          "--runs", str(tmp_path / "test runs")], capture_output=True, text=True,
                         env={**os.environ, "ESTIM_DATA": str(tmp_path),
                              "PATH": f"{stand_in.parent}{os.pathsep}{os.environ['PATH']}"})
    assert out.returncode == 0, out.stdout + out.stderr
    sent = (tmp_path / "sent.txt").read_text()
    assert [json.loads(x) for x in sent.splitlines() if x.startswith('{"nr"')] == [
        {"nr": "1.1", "name": "Laddbox", "ingar": "Laddbox med fäste",
         "quotes": [{"q": "ska montera sex laddboxar", "passage": "Entreprenören ska montera sex laddboxar."}]}] * 2
    assert "Plan 2" not in sent and "Arbetet omfattar" not in sent


def test_the_answers_on_the_posts_are_written_and_the_scorecard_reads_them(tmp_path):
    out = label(tmp_path, [], key=None, asked=(printed(YES, "posts"), printed(NO, "posts")))
    assert out.returncode == 0, out.stdout + out.stderr
    assert json.loads(labels(tmp_path, ".asked").read_text())["trials"] == [YES, NO]
    assert cell(scorecard(tmp_path, {}, asked=None), "posts trials disagree") == "1"


def test_one_run_answers_both_questions_and_the_next_asks_only_what_changed(tmp_path):
    assert label(tmp_path, [printed(A), printed(B)]).returncode == 0
    key = {"rows": [{**KEY["rows"][0], "what": "Laddbox 22 kW"}, *KEY["rows"][1:]]}
    out = label(tmp_path, [printed(B), printed(A)], key=key, asked=())         # no answers left for the posts
    assert out.returncode == 0, out.stdout + out.stderr
    assert f"{labels(tmp_path, '.asked')} holds answers for the run as it is now; not asked again" in out.stdout
    assert json.loads(labels(tmp_path).read_text())["trials"] == [B, A]
    card = scorecard(tmp_path, {"brf-test": {**BASE, "offer rows missing": 2, "offer counts off": 0}}, "--check",
                     key=key, asked=None)
    assert card.returncode == 0, card.stdout + card.stderr


@pytest.mark.parametrize("bad", [
    pytest.param(printed([], "posts"), id="a post left out"),
    pytest.param(printed([{**YES[0], "asked": "yes"}], "posts"), id="not true or false"),
    pytest.param(printed([*YES, {**YES[0], "nr": "1.2"}], "posts"), id="a post that was not sent"),
])
def test_a_malformed_answer_on_the_posts_is_asked_again(tmp_path, bad):
    out = label(tmp_path, [], key=None, asked=(bad, printed(YES, "posts"), printed(NO, "posts")))
    assert out.returncode == 0, out.stdout + out.stderr
    assert ("trial 1: the answer is not one entry per post with quotes, with asked true or false, asking again"
            in out.stderr)
    assert json.loads(labels(tmp_path, ".asked").read_text())["trials"] == [YES, NO]
