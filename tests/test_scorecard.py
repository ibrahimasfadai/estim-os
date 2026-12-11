"""The scorecard's --check compares each job's counts with a baseline; a higher count is worse. Driven through the
command line on an invented runs folder with one finished run of brf-test, which dropped 2 quotes, and for the
luminaire cases an invented offer PDF."""
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

from test_rerun import pdf

ROOT = Path(__file__).resolve().parents[1]
REPORT = {"wall_seconds": 600, "usd": 1.25, "requests": 4, "tokens": {"prompt": 1000, "cached": 400, "output": 50},
          "quotes": {"verified": 10, "moved": 1, "dropped": 2}, "posts": 1, "hours": 35.0}
BUNDLE = {"posts": [{"nr": "1.1", "sec": "1", "name": "Laddbox", "q": 14, "unit": "st", "t": 2.5, "lvl": "B"}]}
OFFER = ["Offert 1", "FM L1 10,00", "FM L2 4,00", "FM L21 2,00", "FM L22 1,00", "Summa 17,00"]
LAMPS = {"L1 Downlight armatur": 10, "L2 Pendel armatur": 4, "L21/L22 Spotlight armatur": 3}


def scorecard(tmp: Path, baseline: dict, *flags: str, jobs=("brf-test",), offer=None, lamps=None):
    run = tmp / "test runs" / "brf-test" / "20260101-000000"
    run.mkdir(parents=True)
    (run / "report.json").write_text(json.dumps(REPORT))
    posts = [{"name": n, "q": q, "unit": "st"} for n, q in lamps.items()] if lamps else BUNDLE["posts"]
    (run / "bundle.json").write_text(json.dumps({"posts": posts}))
    if offer is not None:
        (tmp / "offer.pdf").write_bytes(pdf(offer))
    (tmp / "jobs.json").write_text(json.dumps([{"slug": s, "tender": f"projects/{s}/the tender", "args": [],
                                                **({"offer": "offer.pdf"} if offer is not None else {})}
                                               for s in jobs]))
    (tmp / "baseline.json").write_text(json.dumps(baseline))
    return subprocess.run([sys.executable, "-I", str(ROOT / "eval" / "scorecard.py"), *flags,
                           "--runs", str(tmp / "test runs"), "--jobs", str(tmp / "jobs.json"),
                           "--baseline", str(tmp / "baseline.json")],
                          capture_output=True, text=True, env={**os.environ, "ESTIM_DATA": str(tmp)})


def test_equal_to_baseline_passes(tmp_path):
    out = scorecard(tmp_path, {"brf-test": {"quotes dropped": 2}}, "--check")
    assert out.returncode == 0, out.stdout + out.stderr
    assert "FAIL" not in out.stdout


def test_the_newest_finished_run_is_the_one_scored(tmp_path):
    old = tmp_path / "test runs" / "brf-test" / "20250101-000000"
    old.mkdir(parents=True)
    (old / "report.json").write_text(json.dumps({**REPORT, "quotes": {"verified": 1, "moved": 0, "dropped": 9}}))
    (old / "bundle.json").write_text(json.dumps(BUNDLE))
    out = scorecard(tmp_path, {"brf-test": {"quotes dropped": 2}}, "--check")
    assert out.returncode == 0, out.stdout + out.stderr


def test_worse_count_fails_and_names_the_job_and_the_number(tmp_path):
    out = scorecard(tmp_path, {"brf-test": {"quotes dropped": 1}}, "--check")
    assert out.returncode == 1
    assert "FAIL brf-test: quotes dropped 2, baseline 1." in out.stdout


def test_better_count_passes_and_says_to_lower_the_baseline(tmp_path):
    out = scorecard(tmp_path, {"brf-test": {"quotes dropped": 3}}, "--check")
    assert out.returncode == 0, out.stdout + out.stderr
    assert "brf-test: quotes dropped 2, baseline 3. Better than the baseline: lower it to 2" in out.stdout


def test_job_without_baseline_fails(tmp_path):
    out = scorecard(tmp_path, {}, "--check")
    assert out.returncode == 1
    assert "FAIL brf-test: quotes dropped 2 has no baseline." in out.stdout


def test_job_without_finished_run_fails(tmp_path):
    out = scorecard(tmp_path, {"brf-test": {"quotes dropped": 2}, "kv-test": {"quotes dropped": 0}}, "--check",
                    jobs=("brf-test", "kv-test"))
    assert out.returncode == 1
    assert "FAIL kv-test: no finished run" in out.stdout
    cmd = out.stdout.split("check again: ")[1].splitlines()[0]
    assert shlex.split(cmd) == [".venv/bin/python", "-I", "pipeline/run.py",
                                str(tmp_path / "projects" / "kv-test" / "the tender"), "kv-test",
                                "--runs", str(tmp_path / "test runs")]


def test_without_check_exits_0_whatever_the_numbers(tmp_path):
    out = scorecard(tmp_path, {"brf-test": {"quotes dropped": 0}}, jobs=("brf-test", "kv-test"))
    assert out.returncode == 0, out.stdout + out.stderr
    assert "quotes dropped" in out.stdout
    assert "FAIL" not in out.stdout


def test_missing_jobs_file_says_where_and_what_without_a_traceback(tmp_path):
    out = subprocess.run([sys.executable, "-I", str(ROOT / "eval" / "scorecard.py")], capture_output=True, text=True,
                         env={**os.environ, "ESTIM_DATA": str(tmp_path)})
    assert out.returncode == 1
    assert out.stderr.startswith(f"No jobs file at {tmp_path / 'eval' / 'jobs.json'}. It lists the test tenders")
    assert len(out.stderr.splitlines()) == 1


def test_luminaires_equal_to_the_offer_pass(tmp_path):
    out = scorecard(tmp_path, {"brf-test": {"quotes dropped": 2, "luminaires off": 0}}, "--check",
                    offer=OFFER, lamps=LAMPS)
    assert out.returncode == 0, out.stdout + out.stderr
    assert "4 of 4" in out.stdout
    assert "FAIL" not in out.stdout


def test_luminaires_off_by_3_fail_and_name_the_job_and_the_number(tmp_path):
    out = scorecard(tmp_path, {"brf-test": {"quotes dropped": 2, "luminaires off": 0}}, "--check",
                    offer=OFFER, lamps={**LAMPS, "L2 Pendel armatur": 7})
    assert out.returncode == 1
    assert "FAIL brf-test: luminaires off 3, baseline 0." in out.stdout


def test_a_post_naming_two_designations_is_off_once(tmp_path):
    out = scorecard(tmp_path, {"brf-test": {"quotes dropped": 2, "luminaires off": 0}}, "--check",
                    offer=OFFER, lamps={**LAMPS, "L21/L22 Spotlight armatur": 5})
    assert out.returncode == 1
    assert "FAIL brf-test: luminaires off 2, baseline 0." in out.stdout


def test_offer_without_a_luminaire_row_fails(tmp_path):
    out = scorecard(tmp_path, {"brf-test": {"quotes dropped": 2}}, "--check", offer=["Offert 1", "Summa 17,00"],
                    lamps=LAMPS)
    assert out.returncode == 1
    assert "no FM L<n> row in the offer" in out.stdout
    assert 'FAIL brf-test: no row "FM L<n> ... <count>" in the offer offer.pdf. Remove "offer"' in out.stdout


def test_baseline_count_this_run_did_not_produce_fails(tmp_path):
    out = scorecard(tmp_path, {"brf-test": {"quotes dropped": 2, "luminaires off": 0}}, "--check")
    assert out.returncode == 1
    assert "FAIL brf-test: luminaires off is in the baseline but this run did not produce it." in out.stdout
