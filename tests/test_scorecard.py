"""The scorecard's table and --check, driven through the command line on an invented runs folder. Its one finished run
of brf-test is written by the check step, which drops 2 quotes."""
import copy
import json
import os
import re
import shlex
import subprocess
import sys
import unicodedata
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from eval.scorecard import HELD, digests, to_label  # noqa: E402
from pipeline.check import build  # noqa: E402
from pipeline.read import FORMAT, records  # noqa: E402

NAME = "Beskrivning Ålgården.pdf"
PAGES = [["Arbetet omfattar laddplatser i garaget.",
          "Entreprenören ska montera sex laddboxar.",
          "Lastbalansering ingår för samtliga laddplatser.",
          "Skyltning sker enligt beställarens anvisning."],
         ["Plan 2, källare.",
          "Lastbalansering ingår för samtliga laddplatser."]]
LINES = [[[10, 10 + 3 * i, 70, 2, t] for i, t in enumerate(page)] for page in PAGES]
INTAKE = {"files": [{"id": "D1", "name": NAME, "sha256": "a", "kind": "pdf",
                     "pages": [{"p": n, "text": "\n".join(page)} for n, page in enumerate(PAGES, 1)]}]}
KEY = {"slug": "brf-test", "rows": [{"id": "r1", "what": "Laddbox", "count": 6, "unit": "st", "p": 1},
                                    {"id": "r2", "what": "Lastbalansering", "count": 2, "unit": "st", "p": 1},
                                    {"id": "r3", "what": "Skyltning", "count": 1, "unit": "st", "p": 1},
                                    {"id": "r4", "what": "Kabelstege", "count": 40, "unit": "m", "p": 2}]}
ONE = [(1, "ska montera sex laddboxar")]                      # page 1 line 1
BOTH = [*ONE, (1, "Lastbalansering ingår")]                   # page 1 lines 1 and 2
TAKEN, OPEN = ONE, [(1, "Lastbalansering ingår")]
ENTRIES = (("arbete", True, TAKEN), ("arbete", False, OPEN))  # (kind, post 1.1 takes it, its places) per entry


def result(unit="st", q=1, cites=ONE, entries=ENTRIES, aside=(), qty="Plan 2, källare", labels=None, edit=None):
    """(bundle, report, guides, label index) of the invented tender, 19 h in 2 posts, as the check step builds them.
    Post 1.1, 6 st, cites the (page, quote) places in cites, by default page 1 line 1, and takes its quantity from the
    quote qty on page 2, by default line 0. Page 2 is a drawing when labels is its label index, in b/labels.json. The
    list has an entry K1, K2 ... per item of entries; by default K1 cites page 1 line 1 and the outline row of post 1.1
    takes it, and K2 cites page 1 line 2 and is open. Page 1 line 3 and page 2 line 1, which prints the text of page 1
    line 2 again, are cited by nothing. The frame sets aside the entries whose ids are in aside. Post 1.2, q in unit,
    has two quotes the check step drops, so it has only the one for its quantity, on page 1 line 0. edit, when given, is
    called with the draft before the check step builds the result."""
    missing = [{"d": "D1", "p": 1, "q": "Detta står inte i handlingen"}, {"d": "D1", "p": 1, "q": "Inte heller detta"}]
    krav = [{"id": f"K{n}", "text": "", "cat": cat, "refs": [{"d": "D1", "p": p, "q": c} for p, c in places]}
            for n, (cat, _, places) in enumerate(entries, 1)]
    draft = {"sections": [{"k": "1", "name": "Laddning"}], "krav": krav,
             "aside": [{"id": k, "why": "test"} for k in aside],
             "outline": [{"nr": "1.1", "krav": [f"K{n}" for n, (_, taken, _) in enumerate(entries, 1) if taken]}],
             "posts": [{"nr": "1.1", "sec": "1", "name": "Laddbox", "q": 6, "unit": "st", "t": 2.5, "lvl": "B",
                        "ingar": "Laddbox med fäste", "refs": [{"d": "D1", "p": p, "q": c} for p, c in cites],
                        "qtyRefs": [{"d": "D1", "p": 2, "q": qty}]},
                       {"nr": "1.2", "sec": "1", "name": "Lastbalansering", "q": q, "unit": unit, "t": 4, "lvl": "B",
                        "refs": missing, "qtyRefs": [{"d": "D1", "p": 1, "q": "Arbetet omfattar laddplatser"}]}]}
    if edit:
        edit(draft)
    index = {} if labels is None else {"D1": {"2": labels}}
    return *build(draft, INTAKE, {"D1": LINES}, "brf-test", "2026-01-01T00:00:00+00:00", index, {}), index


# result's run, built from no record: 2 quotes dropped, 19 h all marked B in 2 posts, 2 entries and nothing else
BASE = {"calls": {}, "parts": digests(result()[0]), "quotes dropped": 2, "hours": 19, "hours A": 0, "hours R": 0,
        "posts": 2, "flags": 0, "entries": 2, "contract terms": 0, "checklist": 0, "products": 0, "counted rows": 0}


def make_run(runs: Path, run_id="20260101-000000", **kw) -> Path:
    """A finished run of result(**kw), built from no call record."""
    bundle, checked, guided, index = result(**kw)
    run = runs / "brf-test" / run_id
    (run / "b" / "lines").mkdir(parents=True, exist_ok=True)
    (run / "b" / "labels.json").write_text(json.dumps(index))
    (run / "b" / "guides.json").write_text(json.dumps(guided))
    (run / "intake.json").write_text(json.dumps(INTAKE))
    (run / "b" / "lines" / "D1.json").write_text(json.dumps(LINES))
    (run / "bundle.json").write_text(json.dumps(bundle))
    (run / "report.json").write_text(json.dumps({**checked, "calls": records(run)}))
    return run


def scorecard(tmp: Path, baseline: dict, *flags: str, jobs=("brf-test",), misses=None, false_flags=None,
              holds=None, key=None, labels=None, unit="st", q=1, cites=ONE, entries=ENTRIES, aside=(),
              qty="Plan 2, källare", index=None, change=None, edit=None):
    """The scorecard's output on make_run's run, which change, when given, is called with first."""
    run = make_run(tmp / "test runs", unit=unit, q=q, cites=cites, entries=entries, aside=aside, qty=qty,
                   labels=index, edit=edit)
    if change:
        change(run)
    bundle = json.loads((run / "bundle.json").read_text())
    if key is not None and labels is not None:   # as eval/label.py writes them for this key and run
        labels = {"sent_sha256": to_label(key, bundle)[2], "trials": labels}
    for path, value in ((tmp / "eval" / "misses.json", misses), (tmp / "eval" / "false_flags.json", false_flags),
                        (tmp / "eval" / "holds.json", holds),
                        (tmp / "eval" / "keys" / "brf-test.json", key),
                        (tmp / "eval" / "labels" / "brf-test" / f"{run.name}.json", labels)):
        if value is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(value))
    (tmp / "jobs.json").write_text(json.dumps([{"slug": s, "tender": f"projects/{s}/the tender", "args": []}
                                               for s in jobs]))
    (tmp / "baseline.json").write_text(json.dumps(baseline))
    return subprocess.run([sys.executable, "-I", str(ROOT / "eval" / "scorecard.py"), *flags,
                           "--runs", str(tmp / "test runs"), "--jobs", str(tmp / "jobs.json"),
                           "--baseline", str(tmp / "baseline.json")],
                          capture_output=True, text=True, env={**os.environ, "ESTIM_DATA": str(tmp)})


def cell(out, label: str) -> str:
    """The first job's value in the table row named label."""
    m = re.search(rf"^{re.escape(label)} {{2,}}(.*)$", out.stdout, re.M)
    assert m, f"no row {label!r} in\n{out.stdout}"
    return m.group(1).split("  ")[0].strip()


def test_equal_to_baseline_passes(tmp_path):
    out = scorecard(tmp_path, {"brf-test": BASE}, "--check")
    assert out.returncode == 0, out.stdout + out.stderr
    assert "FAIL" not in out.stdout


def test_the_newest_finished_run_is_the_one_scored(tmp_path):
    old = make_run(tmp_path / "test runs", "20250101-000000")
    report = json.loads((old / "report.json").read_text())
    (old / "report.json").write_text(json.dumps({**report, "quotes": {**report["quotes"], "dropped": 9}}))
    out = scorecard(tmp_path, {"brf-test": BASE}, "--check")
    assert out.returncode == 0, out.stdout + out.stderr


def test_worse_count_fails_and_names_the_job_and_the_number(tmp_path):
    out = scorecard(tmp_path, {"brf-test": {"quotes dropped": 1}}, "--check")
    assert out.returncode == 1
    assert "FAIL brf-test: quotes dropped 2, baseline 1." in out.stdout


def test_better_count_passes_and_says_to_lower_the_baseline(tmp_path):
    out = scorecard(tmp_path, {"brf-test": {**BASE, "quotes dropped": 3}}, "--check")
    assert out.returncode == 0, out.stdout + out.stderr
    assert "brf-test: quotes dropped 2, baseline 3. Better than the baseline: lower it to 2" in out.stdout


def test_job_without_baseline_fails(tmp_path):
    out = scorecard(tmp_path, {}, "--check")
    assert out.returncode == 1
    assert "FAIL brf-test: quotes dropped 2 has no baseline." in out.stdout


def test_job_without_finished_run_fails(tmp_path):
    out = scorecard(tmp_path, {"brf-test": BASE, "kv-test": {"quotes dropped": 0}}, "--check",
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


def test_baseline_count_this_run_did_not_produce_fails(tmp_path):
    out = scorecard(tmp_path, {"brf-test": {**BASE, "offer rows missing": 0}}, "--check")
    assert out.returncode == 1
    assert "FAIL brf-test: offer rows missing is in the baseline but this run did not produce it." in out.stdout



def fails(out) -> list:
    return [x for x in out.stdout.splitlines() if x.startswith("FAIL")]


@pytest.mark.parametrize("name", ["misses", "false_flags", "holds"])
def test_known_cases_of_a_tender_no_job_lists_fail_and_name_it(tmp_path, name):
    count = {"known misses silent": 0, "known false flags held": 0, **dict.fromkeys(HELD, 0)}
    cases = [{**miss(id=i), "slug": "kv-test", "kind": "range"} for i in "ab"]
    out = scorecard(tmp_path, {"brf-test": {**BASE, **count}}, "--check",
                    **{"misses": [], "false_flags": [], "holds": [], name: cases})
    assert out.returncode == 1
    assert fails(out) == [f"FAIL kv-test: {tmp_path / 'eval' / f'{name}.json'} holds 2 cases of it, but "
                          f"{tmp_path / 'jobs.json'} does not list it, so they are never judged. Add it to "
                          f"{tmp_path / 'jobs.json'}."]


# ---- what an estimator sees at a glance ----

OTHER = {"01-krav.json": "the sha256 of a record the baseline was not built from"}
FLAG = {"id": "F1", "kind": "saknas", "title": "Ritning saknas", "desc": "", "refs": [], "posts": []}
ITEM = {"id": "C1", "label": "Skyltning", "state": "med"}
PRODUCT = {"id": "P1", "code": "", "name": "Laddbox", "q": 6, "unit": "st", "lvl": "B", "refs": [], "posts": []}
TALLY = {"what": "Laddplatser", "n": 6, "how": "test"}


@pytest.mark.parametrize(("edit", "moved"), [
    pytest.param(lambda d: [p.update(t=p["t"] / 2) for p in d["posts"]], "hours 9.5, baseline 19",
                 id="every post's hours halved"),
    pytest.param(lambda d: d["posts"][1].update(q=2), "hours 23, baseline 19", id="one post's quantity"),
    pytest.param(lambda d: d["posts"][1].update(lvl="A"), "hours A 4, baseline 0", id="a post marked A"),
    pytest.param(lambda d: d["posts"][1].update(lvl="SM"), "hours 15, baseline 19", id="a post without quantity"),
    pytest.param(lambda d: d.update(posts=[*d["posts"], {**d["posts"][1], "nr": "1.3", "t": 0}]),
                 "posts 3, baseline 2", id="a post of no hours"),
    pytest.param(lambda d: d.update(flags=[FLAG]), "flags 1, baseline 0", id="a flag"),
    pytest.param(lambda d: d["krav"].pop(), "entries 1, baseline 2", id="an entry dropped"),
    pytest.param(lambda d: d["krav"][1].update(cat="villkor"), "contract terms 1, baseline 0",
                 id="an entry made a contract term"),
    pytest.param(lambda d: d.update(checklist=[ITEM]), "checklist 1, baseline 0", id="a checklist item"),
    pytest.param(lambda d: d.update(products=[PRODUCT]), "products 1, baseline 0", id="a product"),
    pytest.param(lambda d: d.update(tallies=[TALLY, {**TALLY, "what": "Garage"}]), "counted rows 2, baseline 0",
                 id="two counted rows"),
])
def test_a_result_built_from_the_baseline_records_fails_when_a_number_moves(tmp_path, edit, moved):
    out = scorecard(tmp_path, {"brf-test": BASE}, "--check", edit=edit)
    assert out.returncode == 1
    assert f"FAIL brf-test: {moved}. Its run was built from the records the baseline was" in out.stdout


def test_a_post_marked_counted_moves_hours_r(tmp_path):
    """Post 1.1, 6 st, quotes a label that code counts 6 times on the drawing, so its mark R holds."""
    out = scorecard(tmp_path, {"brf-test": BASE}, "--check", qty="källare", index={"källare": SPOTS * 2},
                    edit=lambda d: d["posts"][0].update(lvl="R"))
    assert out.returncode == 1
    assert "FAIL brf-test: hours R 15, baseline 0. Its run was built from the records the baseline was" in out.stdout


@pytest.mark.parametrize(("name", "was", "fails"), [
    pytest.param("hours", 38, True, id="half"), pytest.param("hours", 37.9, False, id="above half"),
    pytest.param("hours", 9.5, True, id="double"), pytest.param("hours", 9.6, False, id="below double"),
    pytest.param("flags", 1, True, id="none of 1"), pytest.param("posts", 0, True, id="some of 0"),
])
def test_a_result_built_from_other_records_fails_at_half_or_double_its_baseline(tmp_path, name, was, fails):
    out = scorecard(tmp_path, {"brf-test": {**BASE, "calls": OTHER, name: was}}, "--check")
    assert out.returncode == int(fails), out.stdout
    assert (f"FAIL brf-test: {name} {BASE[name]}, baseline {was:g}. That is half or less" in out.stdout) == fails


def test_a_result_built_from_other_records_says_how_to_compare_it_exactly(tmp_path):
    out = scorecard(tmp_path, {"brf-test": {**BASE, "calls": OTHER, "hours": 25}}, "--check")
    assert out.returncode == 0, out.stdout
    line = next(x for x in out.stdout.splitlines() if x.startswith("brf-test: its run was built from other records"))
    assert "(steps krav)" in line
    entry = json.loads(line[line.index(" to {") + 4:])
    assert entry == BASE
    again = scorecard(tmp_path, {"brf-test": entry}, "--check")
    assert again.returncode == 0 and "other records" not in again.stdout, again.stdout


def test_a_result_built_from_other_records_that_fails_gives_no_entry_to_copy(tmp_path):
    out = scorecard(tmp_path, {"brf-test": {**BASE, "calls": OTHER, "hours": 38, "quotes dropped": 1}}, "--check")
    assert out.returncode == 1
    line = next(x for x in out.stdout.splitlines() if x.startswith("brf-test: its run was built from other records"))
    assert "within half to double" in line and " to {" not in line, line


def rewrite(change):
    """A change for scorecard() that applies change to the run's bundle.json and keeps its report and records, as code
    that builds another result from the same records would."""
    def apply(run: Path):
        bundle = json.loads((run / "bundle.json").read_text())
        change(bundle)
        (run / "bundle.json").write_text(json.dumps(bundle))
    return apply


def reversed_keys(value):
    return ({k: reversed_keys(value[k]) for k in reversed(value)} if isinstance(value, dict) else
            [reversed_keys(v) for v in value] if isinstance(value, list) else value)


def follow(out, parts: dict) -> dict:
    """parts with what each failing line of a part says to set or remove."""
    parts, advice = dict(parts), r'(?:set "([^"]+)": "([0-9a-f]{64})"|remove "([^"]+)") under "parts"'
    for set_, sha, gone in re.findall(advice, out.stdout):
        if gone:
            del parts[gone]
        else:
            parts[set_] = sha
    return parts


@pytest.mark.parametrize(("change", "part", "state"), [
    pytest.param(lambda b: b["meta"].update(deadline="2026-02-01"), "meta", "changed", id="the deadline"),
    pytest.param(lambda b: b["krav"][0].update(text="Laddbox"), "krav", "changed", id="an entry's text"),
    pytest.param(lambda b: b["posts"][0]["refs"].clear(), "posts", "changed", id="a post's sources"),
    pytest.param(lambda b: b.pop("search"), "search", "is gone", id="a part gone"),
    pytest.param(lambda b: b.update(unrendered=[{"label": "DWG"}]), "unrendered", "is new", id="a part new"),
])
def test_a_result_built_from_the_baseline_records_fails_when_a_part_changes_and_names_it(tmp_path, change, part,
                                                                                        state):
    out = scorecard(tmp_path, {"brf-test": BASE}, "--check", change=rewrite(change))
    assert out.returncode == 1
    assert len(fails(out)) == 1 and fails(out)[0].startswith(
        f'FAIL brf-test: the part "{part}" of the result {state}. Its run was built from the records the baseline was'
    ), out.stdout
    again = scorecard(tmp_path, {"brf-test": {**BASE, "parts": follow(out, BASE["parts"])}}, "--check",
                      change=rewrite(change))
    assert again.returncode == 0, again.stdout


def test_a_post_renamed_by_the_check_step_fails_and_names_its_part(tmp_path):
    edit = lambda d: d["posts"][1].update(name="Lastbalans")  # noqa: E731
    out = scorecard(tmp_path, {"brf-test": BASE}, "--check", edit=edit)
    assert out.returncode == 1
    assert 'FAIL brf-test: the part "posts" of the result changed.' in out.stdout
    assert scorecard(tmp_path, {"brf-test": {**BASE, "parts": follow(out, BASE["parts"])}}, "--check",
                     edit=edit).returncode == 0


def test_the_posts_the_project_list_shows_are_compared(tmp_path):
    def report_posts_plus_one(run: Path):
        report = json.loads((run / "report.json").read_text())
        (run / "report.json").write_text(json.dumps({**report, "posts": report["posts"] + 1}))
    out = scorecard(tmp_path, {"brf-test": BASE}, "--check", change=report_posts_plus_one)
    assert out.returncode == 1
    assert "FAIL brf-test: posts 3, baseline 2. Its run was built from the records the baseline was" in out.stdout


RESULT = result()[0]


@pytest.mark.parametrize("place", [(k,) for k in sorted(RESULT)] + [("meta", k) for k in sorted(RESULT["meta"])
                                                                     if k != "addedAt"], ids="/".join)
def test_a_change_anywhere_in_the_result_moves_the_digest_of_its_part_alone(place):
    changed = copy.deepcopy(RESULT)
    holder = changed["meta"] if len(place) == 2 else changed
    holder[place[-1]] = {"was": holder[place[-1]]}
    was, now = digests(RESULT), digests(changed)
    assert {k for k in was.keys() | now.keys() if was.get(k) != now.get(k)} == {place[0]}


@pytest.mark.parametrize("change", [
    pytest.param(lambda b: b["meta"].update(addedAt="2026-02-01T00:00:00+00:00"), id="the time the run was made"),
    pytest.param(lambda b: b.update(reversed_keys(b)), id="the order of keys"),
])
def test_a_result_built_from_the_baseline_records_passes_when_only_its_time_or_key_order_differs(tmp_path, change):
    out = scorecard(tmp_path, {"brf-test": BASE}, "--check", change=rewrite(change))
    assert out.returncode == 0, out.stdout


@pytest.mark.parametrize("parts", [pytest.param({"posts": "0" * 64}, id="other parts"), pytest.param(None, id="none")])
def test_a_result_built_from_other_records_does_not_compare_its_parts(tmp_path, parts):
    base = {k: v for k, v in {**BASE, "calls": OTHER, "parts": parts}.items() if v is not None}
    out = scorecard(tmp_path, {"brf-test": base}, "--check")
    assert out.returncode == 0, out.stdout


def test_the_digest_of_a_part_stays_what_baselines_hold():
    """The baselines in $ESTIM_DATA/eval hold these digests; a change to how they are made fails every one of them."""
    assert digests({"meta": {"addedAt": "2026-01-01", "name": "Å"}, "posts": [{"b": 1, "a": 2}]}) == {
        "meta": "1d8136dc52b2e30ea1a9e522c5c828d2329dcf7aad1465f14545af707086e85b",    # sha256 of {"name": "Å"}
        "posts": "cd12743c81e70e9b362e2f6a4211814bc8477f97a28cc9ee4fe7d45c24880887"}   # of [{"a": 2, "b": 1}]


def test_a_baseline_without_parts_fails_and_asks_only_for_them(tmp_path):
    base = {k: v for k, v in BASE.items() if k != "parts"}
    out = scorecard(tmp_path, {"brf-test": base}, "--check")
    assert out.returncode == 1 and len(fails(out)) == 1, out.stdout
    line = fails(out)[0]
    assert line.startswith('FAIL brf-test: the baseline has no "parts", the sha256 of each part of the result built '
                           'from its records. Add "parts": ')
    parts = json.loads(line[line.index('"parts": ') + 9:line.index(' under "brf-test"')])
    assert scorecard(tmp_path, {"brf-test": {**base, "parts": parts}}, "--check").returncode == 0


def test_a_baseline_without_calls_fails_and_asks_only_for_them(tmp_path):
    base = {k: v for k, v in BASE.items() if k != "calls"}
    out = scorecard(tmp_path, {"brf-test": base}, "--check")
    assert out.returncode == 1
    assert (f'FAIL brf-test: the baseline has no "calls", the records its numbers were built from. Add "calls": {{}} '
            f'under "brf-test" in {tmp_path / "baseline.json"}.') in out.stdout
    worse = scorecard(tmp_path, {"brf-test": {**base, "quotes dropped": 1}}, "--check")     # the run drops 2
    assert '"quotes dropped": 2' not in worse.stdout, worse.stdout


# ---- known misses ----

def miss(*where, id="m1"):
    """A known miss at these (page, quote) places. Its file name is in the other Unicode normal form than the run's."""
    return {"id": id, "slug": "brf-test", "kind": "small obligation", "what": "", "status": "missed", "caught": "test",
            "where": [{"file": unicodedata.normalize("NFD", NAME), "p": p, "q": q} for p, q in where]}


@pytest.mark.parametrize(("where", "state"), [
    pytest.param([(1, "ska montera sex")], "cited", id="a quote covers the line"),
    pytest.param([(1, "Lastbalansering ingår")], "open", id="only the quote of an open entry covers the line"),
    pytest.param([(2, "Lastbalansering ingår")], "silent", id="the same text on a page no quote covers"),
    pytest.param([(1, "Skyltning sker")], "silent", id="no quote covers the line"),
    pytest.param([(1, "Skyltning sker"), (1, "Lastbalansering ingår")], "open", id="silent and open places"),
    pytest.param([(1, "Lastbalansering ingår"), (1, "ska montera sex")], "cited", id="open and cited places"),
])
def test_a_known_miss_is_cited_open_or_silent(tmp_path, where, state):
    out = scorecard(tmp_path, {}, misses=[miss(*where), {**miss(id="other"), "slug": "kv-test"}])
    assert out.returncode == 0, out.stdout + out.stderr
    assert {s: cell(out, f"known misses {s}") for s in ("cited", "open", "silent", "no place")} == {
        s: str(int(s == state)) for s in ("cited", "open", "silent", "no place")}
    assert cell(out, "known misses") == "1"


@pytest.mark.parametrize(("aside", "state"), [pytest.param((), "open", id="an entry no post takes"),
                                               pytest.param(("K3",), "cited", id="an entry set aside")])
def test_the_quote_of_an_entry_set_aside_cites_its_line(tmp_path, aside, state):
    out = scorecard(tmp_path, {}, misses=[miss((1, "Skyltning sker"))], aside=aside,
                    entries=(*ENTRIES, ("material", False, [(1, "Skyltning sker")])))
    assert cell(out, f"known misses {state}") == "1"


def test_a_known_miss_without_a_place_is_counted_apart(tmp_path):
    out = scorecard(tmp_path, {"brf-test": {**BASE, "known misses silent": 1}}, "--check",
                    misses=[miss(), miss((1, "Skyltning sker"), id="m2")])
    assert out.returncode == 0, out.stdout + out.stderr
    assert (cell(out, "known misses"), cell(out, "known misses no place"), cell(out, "known misses silent")) == (
        "2", "1", "1")


def test_the_known_misses_are_counted_per_kind(tmp_path):
    misses = [miss(), miss(id="m2"), {**miss(id="m3"), "kind": "count error", "slug": "kv-test"}]
    out = scorecard(tmp_path, {}, misses=misses)
    assert (cell(out, "known misses: small obligation"), cell(out, "known misses: count error")) == ("2", "0")


def test_a_silent_known_miss_more_than_the_baseline_fails(tmp_path):
    out = scorecard(tmp_path, {"brf-test": {**BASE, "known misses silent": 0}}, "--check",
                    misses=[miss((1, "Skyltning sker"))])
    assert out.returncode == 1
    assert "FAIL brf-test: known misses silent 1, baseline 0." in out.stdout


# ---- known false flags ----

FALSE = {"id": "f1", "slug": "brf-test", "what": "", "where": [{"file": NAME, "p": 1, "q": "sex laddboxar"},
                                                               {"file": NAME, "p": 1, "q": "Skyltning sker"}]}


@pytest.mark.parametrize(("kind", "quotes", "held"), [
    pytest.param("motstrid", ["montera sex laddboxar", "Skyltning sker enligt"], "1", id="both sides"),
    pytest.param("motstrid", ["montera sex laddboxar"], "0", id="one side"),
    pytest.param("motstrid", ["montera sex laddboxar", "Lastbalansering ingår"], "0", id="one side and another line"),
    pytest.param("saknas", ["montera sex laddboxar", "Skyltning sker enligt"], "0", id="another kind"),
])
def test_a_known_false_flag_is_held_by_a_contradiction_that_quotes_both_its_sides(tmp_path, kind, quotes, held):
    out = scorecard(tmp_path, {}, false_flags=[FALSE, {**FALSE, "slug": "kv-test"}], edit=flagged(kind, *quotes))
    assert out.returncode == 0, out.stdout + out.stderr
    assert (cell(out, "known false flags"), cell(out, "known false flags held")) == ("1", held)


def test_a_known_false_flag_without_a_place_is_never_held(tmp_path):
    out = scorecard(tmp_path, {}, false_flags=[{**FALSE, "where": []}],
                    edit=flagged("motstrid", "montera sex laddboxar", "Skyltning sker enligt"))
    assert (cell(out, "known false flags"), cell(out, "known false flags held")) == ("1", "0")


def test_a_known_false_flag_held_more_than_the_baseline_fails_and_is_named(tmp_path):
    edit = flagged("motstrid", "montera sex laddboxar", "Skyltning sker enligt")
    base = {**BASE, "flags": 1, "parts": digests(result(edit=edit)[0]), "known false flags held": 0}
    out = scorecard(tmp_path, {"brf-test": base}, "--check", false_flags=[FALSE], edit=edit)
    assert out.returncode == 1
    assert "FAIL brf-test: known false flags held 1, baseline 0." in out.stdout
    assert "brf-test: the result holds the known false flags f1" in out.stdout


def test_a_known_false_flag_whose_place_the_run_does_not_print_names_its_file(tmp_path):
    wrong = {**FALSE, "where": [{"file": NAME, "p": 2, "q": "sex laddboxar"}]}
    out = scorecard(tmp_path, {}, false_flags=[wrong])
    assert out.returncode == 1
    assert f"f1 in {tmp_path / 'eval' / 'false_flags.json'}: run " in out.stderr


# ---- known holds ----

def hold(kind, *where, id="h1"):
    """A known hold of kind at these (page, quote) places."""
    return {**miss(*where, id=id), "kind": kind}


def ranged(*posts):
    """An edit that marks these posts A with a range of 4 to 8 and has them quote page 1 line 1."""
    def edit(d):
        for p in d["posts"]:
            if p["nr"] in posts:
                p.update(lvl="A", estimate={"q": 6, "lo": 4, "hi": 8, "basis": ""},
                         refs=[{"d": "D1", "p": 1, "q": "ska montera sex laddboxar"}])
    return edit


def flagged(kind, *quotes, posts=("1.1",)):
    """An edit that adds a flag of kind that names posts and quotes these lines of page 1."""
    return lambda d: d.update(flags=[{**FLAG, "kind": kind, "posts": list(posts),
                                      "refs": [{"d": "D1", "p": 1, "q": q} for q in quotes]}])


@pytest.mark.parametrize(("kind", "place", "holder"), [
    pytest.param("range", "ska montera sex", ranged("1.1"), id="a post marked A with a range"),
    pytest.param("stated total", "Lastbalansering ingår", flagged("motstrid", "Lastbalansering ingår"),
                 id="a contradiction flag that names a post"),
    pytest.param("missing sheet", "Skyltning sker", flagged("saknas", "Skyltning sker"),
                 id="a flag of what is missing"),
])
def test_a_known_hold_counts_while_its_item_quotes_it_and_falls_when_the_item_is_taken_out(tmp_path, kind, place,
                                                                                           holder):
    holds = [hold(kind, (1, place)), {**hold(kind, id="other"), "slug": "kv-test"}]
    assert cell(scorecard(tmp_path, {}, holds=holds, edit=holder), f"known holds: {kind}") == "1 of 1"
    out = scorecard(tmp_path, {}, holds=holds)
    assert (cell(out, f"known holds: {kind}"), f"brf-test: known holds not held: h1 ({kind}" in out.stdout) == (
        "0 of 1", True)


@pytest.mark.parametrize(("holder", "kind"), [
    pytest.param(lambda d: (ranged("1.1")(d), d["posts"][0].update(lvl="B")), "range", id="a post marked B"),
    pytest.param(lambda d: (ranged("1.1")(d), d["posts"][0]["estimate"].update(lo=6, hi=6)), "range",
                 id="an estimate that is no range"),
    pytest.param(lambda d: (ranged("1.1")(d), d["posts"][0].update(unit="m")), "range", id="a length"),
    pytest.param(flagged("motstrid", "Lastbalansering ingår", posts=()), "stated total",
                 id="a contradiction flag that names no post"),
    pytest.param(flagged("notering", "Lastbalansering ingår"), "stated total", id="a note"),
])
def test_an_item_of_another_shape_holds_no_case(tmp_path, holder, kind):
    place = "ska montera sex" if kind == "range" else "Lastbalansering ingår"
    out = scorecard(tmp_path, {}, holds=[hold(kind, (1, place))], edit=holder)
    assert cell(out, f"known holds: {kind}") == "0 of 1"


def holding(**numbers):
    """A baseline for brf-test that holds one range case, from runs built from other records than result()'s."""
    return {"brf-test": {**BASE, "calls": OTHER, **dict.fromkeys(HELD, 0), "known holds: range": 1, **numbers}}


def as_unit(unit):
    """An edit that writes post 1.1, marked A with a range, in unit."""
    return lambda d: (ranged("1.1")(d), d["posts"][0].update(unit=unit))


@pytest.mark.parametrize("unit", ["m", "h"])
def test_on_a_new_reading_a_range_case_written_as_a_length_or_hours_adds_no_failure(tmp_path, unit):
    out = scorecard(tmp_path, holding(), "--check", holds=[hold("range", (1, "ska montera sex"))], edit=as_unit(unit))
    assert cell(out, "known holds: range") == "0 of 1"
    assert [f for f in fails(out) if "known holds" in f] == []


def test_on_a_new_reading_a_range_shown_as_a_firm_count_fails(tmp_path):
    """Post 1.1 quotes the case's line as a count marked B, with no range."""
    out = scorecard(tmp_path, holding(), "--check", holds=[hold("range", (1, "ska montera sex"))])
    assert out.returncode == 1
    assert "FAIL brf-test: known holds: range, 1 shown as a firm count." in out.stdout
    assert "brf-test: known holds not held: h1 (range, shown firm)" in out.stdout


def test_on_a_new_reading_a_range_shown_firm_fails_when_the_baseline_holds_fewer_than_listed(tmp_path):
    """The baseline holds 1 of 2 range cases. Post 1.1 shows one as a count marked B, and no post quotes the other."""
    holds = [hold("range", (1, "ska montera sex")), hold("range", (1, "Skyltning sker"), id="h2")]
    out = scorecard(tmp_path, holding(), "--check", holds=holds)
    assert "FAIL brf-test: known holds: range, 1 shown as a firm count." in out.stdout


def test_on_the_same_records_a_range_case_written_as_a_length_fails(tmp_path):
    base = {"brf-test": {**BASE, **dict.fromkeys(HELD, 0), "known holds: range": 1}}
    out = scorecard(tmp_path, base, "--check", holds=[hold("range", (1, "ska montera sex"))], edit=as_unit("m"))
    assert "FAIL brf-test: known holds: range 0, baseline 1. A case the results held is lost." in out.stdout


def test_a_count_marked_b_at_half_of_a_range_case_s_lines_does_not_show_it_firm(tmp_path):
    holds = [hold("range", (1, "ska montera sex"), (1, "Skyltning sker"))]
    out = scorecard(tmp_path, holding(), "--check", holds=holds)
    assert [f for f in fails(out) if "known holds" in f] == []


def test_two_range_cases_at_the_same_line_need_a_post_each(tmp_path):
    holds = [hold("range", (1, "ska montera sex")), hold("range", (1, "montera sex laddboxar"), id="h2")]
    assert cell(scorecard(tmp_path, {}, holds=holds, edit=ranged("1.1", "1.2")), "known holds: range") == "2 of 2"
    assert cell(scorecard(tmp_path, {}, holds=holds, edit=ranged("1.1")), "known holds: range") == "1 of 2"


def test_one_flag_holds_every_missing_sheet_it_quotes(tmp_path):
    holds = [hold("missing sheet", (1, "Skyltning sker")), hold("missing sheet", (1, "Arbetet omfattar"), id="h2")]
    out = scorecard(tmp_path, {}, holds=holds, edit=flagged("saknas", "Skyltning sker", "Arbetet omfattar"))
    assert cell(out, "known holds: missing sheet") == "2 of 2"


def test_a_known_hold_lost_fails_and_one_kept_passes(tmp_path):
    holds = [hold("missing sheet", (1, "Skyltning sker"))]
    kept = {"brf-test": {**BASE, **dict.fromkeys(HELD, 0)}}
    assert scorecard(tmp_path, kept, "--check", holds=holds).returncode == 0
    out = scorecard(tmp_path, {"brf-test": {**kept["brf-test"], "known holds: missing sheet": 1}}, "--check",
                    holds=holds)
    assert out.returncode == 1
    assert fails(out) == ["FAIL brf-test: known holds: missing sheet 0, baseline 1. A case the results held is lost. "
                          "Fix the change that lost it, or lower the baseline and write the reason in a Measured "
                          "comment."]


def test_two_known_holds_of_one_id_say_so(tmp_path):
    out = scorecard(tmp_path, {}, holds=[hold("range", (1, "ska montera sex")), hold("missing sheet")])
    assert out.returncode == 1
    assert out.stderr.strip() == (f"h1 in {tmp_path / 'eval' / 'holds.json'}: more than one case has this id. Give "
                                  "each its own.")


def test_a_known_hold_of_no_kind_says_so(tmp_path):
    out = scorecard(tmp_path, {}, holds=[hold("count error", (1, "Skyltning sker"))])
    assert out.returncode == 1
    assert out.stderr.strip() == (f"h1 in {tmp_path / 'eval' / 'holds.json'}: the kind is none of range, stated total, "
                                  "missing sheet. Correct it.")


# ---- the firm's offer, row by row ----

def trial(**posts):
    return [{"id": r, "posts": p, "reason": "test"} for r, p in posts.items()]


def test_offer_rows_count_what_both_trials_say(tmp_path):
    labels = [trial(r1=["1.1"], r2=["1.2"], r3=[], r4=["1.1"]), trial(r1=["1.1"], r2=["1.2"], r3=[], r4=[])]
    out = scorecard(tmp_path, {"brf-test": {**BASE, "offer rows missing": 1, "offer counts off": 1,
                                          "offer counts above a guide count": 0}},
                    "--check", key=KEY, labels=labels)
    assert out.returncode == 0, out.stdout + out.stderr
    assert [cell(out, f"offer {k}") for k in ("rows", "rows matched", "rows missing", "rows trials disagree")] == [
        "4", "2", "1", "1"]


def test_a_count_that_differs_from_its_single_post_fails(tmp_path):
    labels = [trial(r1=["1.1"], r2=["1.2"], r3=[], r4=[])] * 2      # r1: 6 and 6; r2: 2, but post 1.2 says 1
    out = scorecard(tmp_path, {"brf-test": {**BASE, "offer rows missing": 2, "offer counts off": 0,
                                          "offer counts above a guide count": 0}},
                    "--check", key=KEY, labels=labels)
    assert out.returncode == 1
    assert [line for line in out.stdout.splitlines() if line.startswith("FAIL")] == [
        "FAIL brf-test: offer counts off 1, baseline 0. Fix the change that made it worse, or raise the baseline and "
        "write the reason in a Measured comment."]
    assert cell(out, "offer counts off") == "1"
    assert "FAIL brf-test: offer counts off 1, baseline 0." in out.stdout


@pytest.mark.parametrize(("counts", "posts", "q", "off"), [
    pytest.param([4, 2], ["1.1"], 1, "0", id="two rows whose sum equals one post agree"),
    pytest.param([7], ["1.1", "1.2"], 1, "0", id="one row equal to the sum of two posts agrees"),
    pytest.param([6], ["1.1", "1.2"], 6, "0", id="one row equal to each of two posts agrees"),
    pytest.param([7, 7], ["1.1", "1.2"], 1, "0", id="rows that each equal the posts' sum agree"),
    pytest.param([7, 5], ["1.1", "1.2"], 1, "1", id="only the row that fits no reading is off"),
    pytest.param([6], ["1.1", "1.2"], 1, "1", id="a row equal to one of two posts is off"),
])
def test_rows_given_the_same_posts_agree_by_their_sum_or_one_by_one(tmp_path, counts, posts, q, off):
    """Post 1.1 is 6 st and post 1.2 is q st. The second trial names the posts in the other order."""
    key = {"rows": [{"id": f"r{n}", "what": "Laddbox", "count": c, "unit": "st"} for n, c in enumerate(counts, 1)]}
    labels = [trial(**{r["id"]: posts for r in key["rows"]}), trial(**{r["id"]: posts[::-1] for r in key["rows"]})]
    out = scorecard(tmp_path, {}, key=key, labels=labels, q=q)
    assert cell(out, "offer counts off") == off


@pytest.mark.parametrize("unit", [pytest.param({"unit": "m"}, id="a row in m"),
                                  pytest.param({}, id="a row without a unit")])
def test_a_row_not_in_st_is_not_compared(tmp_path, unit):
    key = {"rows": [{"id": "r1", "what": "Matarkabel", "count": 40, **unit}]}      # post 1.1 is 6 st
    out = scorecard(tmp_path, {}, key=key, labels=[trial(r1=["1.1"])] * 2)
    assert (cell(out, "offer rows matched"), cell(out, "offer counts off")) == ("1", "0")


def test_a_row_matched_to_a_post_in_hours_is_not_compared(tmp_path):
    labels = [trial(r1=["1.1"], r2=["1.2"], r3=[], r4=[])] * 2      # r2: 2, and post 1.2 is 1 h
    out = scorecard(tmp_path, {}, key=KEY, labels=labels, unit="h")
    assert (cell(out, "offer rows matched"), cell(out, "offer counts off")) == ("2", "0")


def test_an_overhead_row_is_left_out_of_every_count(tmp_path):
    key = {"rows": [*KEY["rows"], {"id": "r5", "what": "Servicebil", "count": 1, "p": 1, "overhead": True}]}
    labels = [trial(r1=["1.1"], r2=["1.2"], r3=[], r4=["1.1"]), trial(r1=["1.1"], r2=["1.2"], r3=[], r4=[])]
    out = scorecard(tmp_path, {}, key=key, labels=labels)
    assert [cell(out, f"offer {k}") for k in ("rows", "rows matched", "rows missing", "rows trials disagree",
                                              "counts off")] == ["4", "2", "1", "1", "1"]


def test_groups_are_never_added_together(tmp_path):
    key = {"rows": [{"id": "r1", "what": "Laddbox vägg", "count": 4, "unit": "st", "group": "A"},
                    {"id": "r2", "what": "Laddbox stolpe", "count": 2, "unit": "st", "group": "B"},
                    {"id": "r3", "what": "Skyltning", "count": 1, "group": "A"},
                    {"id": "r4", "what": "Kabelstege", "count": 40, "group": "B"},
                    {"id": "r5", "what": "Grävning", "count": 1, "group": "B"}]}
    out = scorecard(tmp_path, {"brf-test": {**BASE, "offer rows missing": 1, "offer counts off": 1,
                                          "offer counts above a guide count": 0}},
                    "--check", key=key, labels=[trial(r1=["1.1"], r2=["1.1"], r3=[], r4=[], r5=[])] * 2)
    assert out.returncode == 0, out.stdout + out.stderr
    assert [cell(out, k) for k in ("offer rows", "offer rows missing", "offer counts off")] == [
        "2 (A)", "1 (A)", "1 (A)"]


def test_a_key_whose_run_is_not_labelled_fails_with_the_command(tmp_path):
    out = scorecard(tmp_path, {"brf-test": BASE}, "--check", key=KEY)
    assert out.returncode == 1
    assert cell(out, "offer rows") == "4, not labelled"
    line = next(x for x in out.stdout.splitlines() if x.startswith("FAIL brf-test: run 20260101-000000 has no labels"))
    assert shlex.split(line.split("check again: ")[1]) == [".venv/bin/python", "-I", "eval/label.py", "brf-test",
                                                           "--runs", str(tmp_path / "test runs")]


# ---- the list of what the tender asks ----

def test_the_entries_are_counted_as_the_check_step_joined_them(tmp_path):
    out = scorecard(tmp_path, {}, entries=(*ENTRIES, ("villkor", False, ONE)))
    assert [cell(out, k) for k in ("entries", "entries taken", "entries set aside", "entries open")] == [
        "3", "1", "0", "1"]


def test_a_run_made_before_the_list_says_not_counted(tmp_path):
    run = make_run(tmp_path / "test runs", "20270101-000000")
    report = json.loads((run / "report.json").read_text())
    (run / "report.json").write_text(json.dumps({k: v for k, v in report.items() if k != "requirements"}))
    out = scorecard(tmp_path, {})
    assert (cell(out, "run"), cell(out, "entries open")) == ("20270101-000000", "not counted")


# ---- the newest three runs of a job, compared ----

ALL = "entry lines all runs cite, of any"


def one(places):
    """A list of one entry, taken by post 1.1, that cites places."""
    return (("arbete", True, places),)


def older(tmp: Path, *places) -> None:
    """A finished run before the one scorecard() makes, per item of places, oldest first, whose one entry cites those
    places."""
    for n, c in enumerate(places):
        make_run(tmp / "test runs", f"2025010{n + 1}-000000", entries=one(c))


def test_runs_whose_entries_cite_the_same_lines_all_cite_all_of_them(tmp_path):
    older(tmp_path, BOTH, BOTH)
    out = scorecard(tmp_path, {}, entries=one(BOTH))
    assert (cell(out, "runs compared"), cell(out, ALL)) == ("3", "2 of 2")


def test_a_run_that_cites_one_line_less_lowers_what_all_cite_but_not_what_any_cites(tmp_path):
    older(tmp_path, BOTH, BOTH)
    out = scorecard(tmp_path, {}, entries=one(ONE))
    assert cell(out, ALL) == "1 of 2"


def test_the_same_text_on_another_page_is_another_line(tmp_path):
    older(tmp_path, [*ONE, (2, "Lastbalansering ingår")])
    out = scorecard(tmp_path, {}, entries=one(BOTH))
    assert cell(out, ALL) == "1 of 3"


def test_only_the_lines_entries_cite_are_compared(tmp_path):
    older(tmp_path, ONE)
    out = scorecard(tmp_path, {}, cites=BOTH, entries=one(ONE))      # post 1.1 cites a line no entry cites
    assert cell(out, ALL) == "1 of 1"


def test_only_the_newest_three_finished_runs_are_compared(tmp_path):
    older(tmp_path, BOTH, ONE, ONE)
    out = scorecard(tmp_path, {}, entries=one(ONE))
    assert (cell(out, "runs compared"), cell(out, ALL)) == ("3", "1 of 1")


def test_a_run_without_a_report_is_not_compared(tmp_path):
    (make_run(tmp_path / "test runs", "20270101-000000", entries=one(BOTH)) / "report.json").unlink()
    older(tmp_path, ONE)
    out = scorecard(tmp_path, {}, entries=one(ONE))
    assert (cell(out, "run"), cell(out, "runs compared"), cell(out, ALL)) == ("20260101-000000", "2", "1 of 1")


def test_one_run_says_1_run(tmp_path):
    out = scorecard(tmp_path, {})
    assert [cell(out, k) for k in ("runs compared", ALL)] == ["1", "1 run"]



def test_it_counts_the_e_nummer_the_tender_prints_and_those_no_product_carries(tmp_path):
    """Page 1 prints one E-nummer beside its label and one on the line after a label of its own; a number of seven
    digits without a label is not one. The one product carries the first."""
    run = make_run(tmp_path / "test runs", "20260102-000000")
    lines = json.loads((run / "b" / "lines" / "D1.json").read_text())
    lines[0] += [[10, 30, 70, 2, t] for t in ("Laddbox Volta Home, E-nr 18 422 07", "E-nummer:", "18 422 11",
                                                "Enligt SS 4364000")]
    (run / "b" / "lines" / "D1.json").write_text(json.dumps(lines))
    bundle = json.loads((run / "bundle.json").read_text())
    bundle["products"] = [{"id": "P1", "code": "", "name": "Laddbox", "enr": "18 422 07", "q": 6, "unit": "st",
                           "lvl": "B", "refs": [], "posts": []}]
    (run / "bundle.json").write_text(json.dumps(bundle))
    out = scorecard(tmp_path, {"brf-test": BASE})
    assert (cell(out, "E-nummer printed"), cell(out, "E-nummer the list lacks")) == ("2", "1")
    assert "brf-test: the list lacks the E-nummer 1842211" in out.stdout


# ---- what code counts on a drawing ----

SPOTS = [[10, 20], [30, 20], [50, 20]]


@pytest.mark.parametrize(("qty", "index", "row"), [
    pytest.param("Plan 2, källare", None, ("0", "0", "0"), id="a page that is no drawing"),
    pytest.param("källare", {}, ("1", "0", "0"), id="a drawing without labels has no count"),
    pytest.param("källare", {"källare": SPOTS}, ("1", "1", "1"), id="a quote that is one label counts its hits"),
    pytest.param("källare", {"källare": SPOTS * 2}, ("1", "1", "0"), id="hits equal to the quantity agree"),
    pytest.param("Plan 2, källare", {"källare": SPOTS}, ("1", "0", "0"), id="a quote of more than a label"),
])
def test_code_counts_the_label_a_drawing_line_quotes(tmp_path, qty, index, row):
    """Post 1.1 is 6 st and takes its quantity from page 2."""
    out = scorecard(tmp_path, {}, qty=qty, index=index)
    assert out.returncode == 0, out.stdout + out.stderr
    assert (cell(out, "drawing lines"), cell(out, "drawing lines code counts"),
            cell(out, "drawing lines code differs")) == row
    listed = "1.1 code 3, result 6" if row[2] == "1" else "none"
    assert f"brf-test: drawing lines where code's count differs from the result's: {listed}" in out.stdout


def test_a_result_built_before_its_label_index_was_kept_counts_with_the_labels_intake_stored(tmp_path):
    def before(run):
        (run / "b" / "labels.json").unlink()
        intake = json.loads((run / "intake.json").read_text())
        intake["files"][0]["pages"][1].update(drawing=True, labels={"källare": SPOTS})
        (run / "intake.json").write_text(json.dumps(intake))
    out = scorecard(tmp_path, {}, qty="källare", index={}, change=before)
    assert (cell(out, "drawing lines code counts"), cell(out, "drawing lines code differs")) == ("1", "1")


@pytest.mark.parametrize(("overlap", "differs"), [
    pytest.param(None, "0", id="two pages count all their places"),
    pytest.param({"D1": {"2": {"d": "D1", "p": 1, "at": {"källare": SPOTS[:1]}}}}, "1",
                 id="a place on two overlapping pages once"),
])
def test_code_counts_a_place_that_overlapping_pages_share_once_as_the_result_was_built(tmp_path, overlap, differs):
    """Post 1.1 is 6 st and quotes a label printed 3 times on page 1 and 3 times on page 2."""
    def both_pages(run):
        (run / "b" / "labels.json").write_text(json.dumps({"D1": {"1": {"källare": SPOTS}, "2": {"källare": SPOTS}}}))
        bundle = json.loads((run / "bundle.json").read_text())
        bundle["posts"][0]["qtyRefs"].append({"d": "D1", "p": 1, "q": "källare"})
        (run / "bundle.json").write_text(json.dumps(bundle))
        if overlap:
            (run / "b" / "overlaps.json").write_text(json.dumps(overlap))
    out = scorecard(tmp_path, {}, qty="källare", index={"källare": SPOTS}, change=both_pages)
    assert (cell(out, "drawing lines code counts"), cell(out, "drawing lines code differs")) == ("1", differs)


@pytest.mark.parametrize(("count", "index", "says"), [
    pytest.param(3, {"källare": SPOTS}, "code 3 agrees with the offer", id="offer"),
    pytest.param(4, {"källare": SPOTS * 2}, "code 6 agrees with the result", id="result"),
    pytest.param(4, {"källare": SPOTS}, "code 3 agrees with neither", id="neither"),
    pytest.param(4, {}, "code has no count", id="no count"),
])
def test_an_offer_row_that_is_off_shows_what_code_counts(tmp_path, count, index, says):
    key = {"rows": [{"id": "r1", "what": "Laddbox", "count": count, "unit": "st"}]}     # post 1.1 is 6 st
    out = scorecard(tmp_path, {}, key=key, labels=[trial(r1=["1.1"])] * 2, qty="källare", index=index)
    assert f"brf-test: offer row r1 off: offer {count}, result 6 (1.1), {says}" in out.stdout


GUIDE = {"d": "D1", "p": 1, "q": "Skyltning sker enligt beställarens anvisning."}    # code checks only that it is there


def guided(draft):
    """Post 1.1's 6 st as a count taken from the drawing on page 2, with a guide quote that checks."""
    draft["tallies"] = [{"what": "Laddboxar", "n": 6, "refs": [{"d": "D1", "p": 2, "q": "källare"}], "posts": ["1.1"],
                         "guide": dict(GUIDE)}]


SIX, NINE = {"källare": SPOTS * 2}, {"källare": SPOTS * 3}     # what code counts on the drawing


@pytest.mark.parametrize(("count", "index", "change", "above", "says"), [
    pytest.param(8, SIX, None, True, "code 6 agrees with the result", id="an offer above a guide count is apart"),
    pytest.param(4, SIX, None, False, "code 6 agrees with the result", id="an offer below a guide count is off"),
    pytest.param(8, SIX, lambda run: (run / "b" / "guides.json").unlink(), False, "code 6 agrees with the result",
                 id="a result built before guide counts has none"),
    pytest.param(9, NINE, None, False, "code 9 agrees with the offer", id="an offer code counts on the drawing is off"),
    pytest.param(8, {}, None, False, "code has no count", id="an offer code cannot count on the drawing is off"),
    pytest.param(12, NINE, None, True, "code 9 agrees with neither", id="an offer above code's count is apart"),
])
def test_an_offer_row_above_a_post_on_a_guide_count_is_counted_apart_from_counts_off(tmp_path, count, index, change,
                                                                                     above, says):
    """Post 1.1 is 6 st and rests on a count from the drawing that the tender calls a guide. A row is above a guide
    count only where the offer is above both the result and what code counts on the drawing."""
    key = {"rows": [{"id": "r1", "what": "Laddbox", "count": count, "unit": "st"}]}
    out = scorecard(tmp_path, {}, key=key, labels=[trial(r1=["1.1"])] * 2, qty="källare",
                    index=index, edit=guided, change=change)
    assert (cell(out, "offer counts off"), cell(out, "offer counts above a guide count")) == (str(1 - above),
                                                                                             str(+above))
    listed = "above a guide count" if above else "off"
    assert f"brf-test: offer row r1 {listed}: offer {count}, result 6 (1.1), {says}" in out.stdout


@pytest.mark.parametrize(("was", "code"), [
    pytest.param(1, 0, id="as many as the baseline pass"),
    pytest.param(0, 1, id="more than the baseline fail"),
])
def test_offer_counts_above_a_guide_count_fails_above_its_baseline(tmp_path, was, code):
    """Code counts only what a post quotes, so a reading that leaves out a sheet can move a miss there."""
    key = {"rows": [{"id": "r1", "what": "Laddbox", "count": 8, "unit": "st"}]}
    bundle = result(qty="källare", labels={"källare": SPOTS * 2}, edit=guided)[0]
    base = {**BASE, "parts": digests(bundle), "counted rows": 1, "offer rows missing": 0, "offer counts off": 0,
            "offer counts above a guide count": was}
    out = scorecard(tmp_path, {"brf-test": base}, "--check", key=key, labels=[trial(r1=["1.1"])] * 2, qty="källare",
                    index={"källare": SPOTS * 2}, edit=guided)
    assert out.returncode == code, out.stdout + out.stderr
    assert ("FAIL brf-test: offer counts above a guide count 1, baseline 0." in out.stdout) == bool(code)


def built_from_a_frame(run: Path) -> Path:
    """Give run a record of the frame and a report that lists it, as pipeline/run.py writes them."""
    record = run / "calls" / "03-frame.json"
    record.parent.mkdir()
    record.write_text(json.dumps({"step": "frame", "answer": "{}"}))
    report = json.loads((run / "report.json").read_text())
    (run / "report.json").write_text(json.dumps({**report, "calls": records(run)}))
    return record


@pytest.mark.parametrize(("change", "says"), [
    (lambda run, record: record.write_text(json.dumps({"step": "frame", "answer": '{"aside": []}'})),
     "step frame was asked again after its result was built"),
    (lambda run, record: record.unlink(), "step frame lacks the record its result was built from"),
    (lambda run, record: (run / "calls" / "04-posts-1.json").write_text("{}"),
     "step posts-1 has a record in calls/ that its result was not built from"),
    (lambda run, record: (run / "report.json").write_text(json.dumps(
        {k: v for k, v in json.loads((run / "report.json").read_text()).items() if k != "calls"})),
     "its report.json lists no records, so what its result was built from is unknown"),
], ids=["a step asked again", "a record taken away", "a record added", "a report from before"])
def test_the_scorecard_does_not_judge_a_run_whose_result_does_not_come_from_its_records(tmp_path, change, says):
    """A run whose records changed after its result was built, or whose report does not say what it was built from,
    is not judged: --check fails with a line that names the run and the step, and says how to continue it."""
    out = scorecard(tmp_path, {"brf-test": BASE}, "--check", change=lambda run: change(run, built_from_a_frame(run)))
    assert out.returncode == 1 and cell(out, "run") == "no finished run"
    assert f"FAIL brf-test: run 20260101-000000 is not judged: {says}. Continue it" in out.stdout
    assert "--run-id 20260101-000000" in out.stdout and "no finished run in" not in out.stdout


# An invented result format: an example by a field, two on one, an object and a number, one in a comment of its own,
# one of a field whose value is an object, and a list of the values a field takes, which is written without quotes.
CONTRACT = """export interface Meta {
  status: string           // "Under kalkyl" | "Klar att skicka"
  name: string
  kpi: { label: string; count: number }  // e.g. {label:'lägenheter', count:82}
  t: number                // hours per unit, e.g. 0.10
  /** The E-nummer as the documents print it, e.g. "24 803 65", when they print one */
  enr?: string
  unit: string             // st, m, h ...
  formula?: { expr: string; label: string }  // e.g. "lgh*2"
}
"""


def asked(*usages, limit=65536, answer=None, tender="Arbetet omfattar laddplatser i garaget."):
    """A change that gives make_run's run a record per (step, input, cached, output, thinking) in usages, each request
    naming the output limit limit and sending CONTRACT and the tender text tender, each answer answer ({} when None),
    and a report that lists them, as pipeline/run.py writes them."""
    def change(run):
        (run / "calls").mkdir()
        parts = [{"text": "Instruktioner" + FORMAT + CONTRACT}, {"text": "FÖRFRÅGNINGSUNDERLAG\n" + tender}]
        for n, (step, prompt, cached, output, thoughts) in enumerate(usages, 1):
            (run / "calls" / f"{n:02d}-{step}.json").write_text(json.dumps(
                {"step": step, "usage": {"prompt": prompt, "cached": cached, "output": output, "thoughts": thoughts},
                 "answer": json.dumps(answer or {}, ensure_ascii=False),
                 "request": {"contents": [{"role": "user", "parts": parts}],
                             "generationConfig": {"maxOutputTokens": limit}}}))
        report = json.loads((run / "report.json").read_text())
        (run / "report.json").write_text(json.dumps({**report, "calls": records(run)}))
    return change


def token_line(out, step: str) -> list[str]:
    """The words of the token line of step, after its name."""
    m = re.search(rf"^  {re.escape(step)} +(.*)$", out.stdout, re.M)
    assert m, f"no token line of {step!r} in\n{out.stdout}"
    return m.group(1).split()


def test_each_step_s_tokens_and_their_sums_are_printed_from_the_records(tmp_path):
    """Under the table, a line per record the result was built from: the input, the cached part and its share, the
    thinking, the answer, and the output, also as a share of the limit the request names; then their sums."""
    out = scorecard(tmp_path, {"brf-test": BASE}, "--check",
                    change=asked(("krav", 80000, 60000, 32768, 20000), ("villkor", 100000, 0, 6554, 6000)))
    assert out.returncode == 0, out.stdout + out.stderr
    assert "brf-test: tokens by step, the output also as a share of the output limit its request names (65536)" \
        in out.stdout
    assert token_line(out, "krav") == ["80000", "60000", "75", "%", "20000", "12768", "32768", "50", "%"]
    assert token_line(out, "villkor") == ["100000", "0", "0", "%", "6000", "554", "6554", "10", "%"]
    assert token_line(out, "all") == ["180000", "60000", "33", "%", "26000", "13322", "39322"]


@pytest.mark.parametrize("output", [9000, 9001], ids=["at 90 %", "one token above"])
def test_a_step_whose_output_is_above_90_percent_of_its_limit_fails(tmp_path, output):
    """An answer cut at the output limit stops the reading, so a step that wrote more than 90 % of its limit fails
    --check, and the line names the step, its output and how much of it was thinking."""
    out = scorecard(tmp_path, {"brf-test": BASE}, "--check",
                    change=asked(("frame", 90000, 0, output, 3000), limit=10000))
    fail = f"FAIL brf-test: step frame wrote {output} output tokens, 3000 of them thinking, 90 % of its limit 10000"
    assert (out.returncode, fail in out.stdout) == ((1, True) if output > 9000 else (0, False)), out.stdout


# ---- values only the result format gives ----

def frame(tmp_path, answer, tender="Arbetet omfattar laddplatser i garaget."):
    return scorecard(tmp_path, {"brf-test": BASE}, "--check", change=asked(("frame", 1, 0, 1, 0), answer=answer,
                                                                           tender=tender))


@pytest.mark.parametrize("answer, repeat, tender", [
    ({"meta": {"status": "Under kalkyl"}}, 'status "Under kalkyl"', "Arbetet omfattar laddplatser i garaget."),
    ({"meta": {"kpi": {"label": "lokaler", "count": 82}}}, "count 82", "Arbetet omfattar laddplatser i garaget."),
    ({"posts": [{"t": 0.1}]}, "t 0.1", "Arbetet omfattar laddplatser i garaget."),
    ({"products": [{"enr": "24 803 65"}]}, 'enr "24 803 65"', "Arbetet omfattar laddplatser i garaget."),
    ({"posts": [{"formula": {"expr": "lgh*2", "label": "uttag"}}]}, 'expr "lgh*2"', "Två uttag per lägenhet."),
    ({"meta": {"kpi": {"label": "lokaler", "count": 82}}}, "count 82", "Huset byggdes 1982, med 820 m kabel."),
    ({"meta": {"kpi": {"label": "lokaler", "count": 82}}}, "count 82", "Kabeln är 1,82 m lång."),
    ({"meta": {"kpi": {"label": "lokaler", "count": 82}}}, "count 82", "[etikettlista D2 sida 1]\nE1: 1 st @ 82.0,4.3"),
], ids=["by its field", "in an object", "a number", "in a comment of its own", "in the object of its field",
        "inside a longer number", "inside a decimal", "in a drawing label's place"])
def test_an_answer_that_repeats_an_example_the_tender_does_not_print_fails(tmp_path, answer, repeat, tender):
    """The examples come from the result format the record's request sent: a value of the answer that equals an
    example of its field, and that the tender does not print as a whole word or number, can only come from the
    format."""
    out = frame(tmp_path, answer, tender)
    assert out.returncode == 1, out.stdout
    assert fails(out) == [f"FAIL brf-test: 1 answers repeat an example value of the result format that the tender does "
                          f"not print: frame {repeat}. Take the value out of app/src/types/bundle.ts, or say in words "
                          "what goes there, and ask the steps again."]
    assert cell(out, "answers repeating a format example") == "1 of 1"


@pytest.mark.parametrize("answer, tender", [
    ({"meta": {"status": "Under kalkyl"}}, "Projektet är UNDER\n KALKYL hos beställaren."),
    ({"meta": {"name": "Under kalkyl"}}, "Arbetet omfattar laddplatser i garaget."),
    ({"posts": [{"unit": "st"}]}, "Arbetet omfattar laddplatser i garaget."),
    ({"meta": {"status": "Klar"}}, "Arbetet omfattar laddplatser i garaget."),
    ({"legend": [{"count": 82}]}, "Arbetet omfattar laddplatser i garaget."),
    ({"posts": [{"t": 0.1}]}, "Tiden är 0,1 h per uttag."),
    ({"meta": {"kpi": {"label": "lokaler", "count": 82}}}, "Huset har 82 lägenheter, 3,5 rum i snitt."),
    ({"meta": {"kpi": {"label": "lokaler", "count": 82}}}, "Antalet lägenheter är 82."),
], ids=["the tender prints it", "another field", "a list of values without quotes", "not an example",
        "an object's key in another object", "a decimal comma", "a number before a comma",
        "a number at the end of a sentence"])
def test_an_answer_that_takes_a_value_elsewhere_passes(tmp_path, answer, tender):
    """A value the tender prints, case and line breaks aside and a number with a decimal comma, may come from the
    tender; an example counts only under its own field, and a key of an object only in that field's object; and a
    value in a list written without quotes is no example."""
    out = frame(tmp_path, answer, tender)
    assert out.returncode == 0, out.stdout
    assert cell(out, "answers repeating a format example") == "0 of 1"


def integrated_calls(*calls):
    def write(run):
        (run / "calls").mkdir()
        for i, record in enumerate(calls, 1):
            values = {"usage": {"prompt": 20, "cached": 0, "output": 2, "thoughts": 0}, **record}
            (run / "calls" / f"{i:03d}-{record['step']}.json").write_text(json.dumps(values))
        report = json.loads((run / "report.json").read_text())
        (run / "report.json").write_text(json.dumps({**report, "calls": records(run)}))
    return write


# dd59dbf's batch_head omits FORMAT even with a variable number of list steps.
BATCH_HEAD = ("Du är en erfaren svensk elkalkylator. Nedan finns sidor ur ett förfrågningsunderlag, text per "
              "sida: D1 sida 1. Övriga sidor och dokument läses parallellt av andra. Svara med ett enda "
              "JSON-objekt. All text på svenska.\n\nRegler:")
AUX_USAGE = {"prompt": 20, "cached": 0, "output": 0, "thoughts": 0}
DECISION = {"step": "decision-price-001", "model": "gemini-decision-2", "kind": "decisions",
            "request": {"text": "Montera uttag", "questions": {"K1": "Är K1 ett arbete?"}},
            "answer": json.dumps({"probabilities": {"K1": 0.95}, "usage": AUX_USAGE}), "usage": AUX_USAGE}
EMBED = {"step": "embed-0001", "model": "gemini-embedding-2", "kind": "embed",
         "request": {"text": "Montera uttag"},
         "answer": json.dumps({"vector": [0.4, -0.6], "usage": AUX_USAGE | {"prompt": 3}}),
         "usage": {"prompt": 3, "cached": 0, "output": 0, "thoughts": 0}}


def generated(step="list-142", head=BATCH_HEAD, answer=None, **config):
    parts = [{"text": head}, {"text": "--- D1 sida 1 ---"}, {"text": 'Svara med "krav" och "sidor"'}]
    return {"step": step, "answer": json.dumps(answer or {"krav": [], "sidor": []}),
            "request": {"contents": [{"parts": parts}], "generationConfig": {"maxOutputTokens": 10, **config}}}


def test_variable_list_batches_and_text_operations_count_tokens_but_only_generation_has_a_limit(tmp_path):
    out = scorecard(tmp_path, {"brf-test": BASE}, "--check", change=integrated_calls(
        generated("list-1"), EMBED, generated(), DECISION, generated("frame", "Äldre" + FORMAT + CONTRACT)))
    assert out.returncode == 0, out.stdout + out.stderr
    assert cell(out, "answers repeating a format example") == "0 of 3"
    assert token_line(out, "list-142")[-2:] == ["20", "%"]
    assert token_line(out, "embed-0001") == ["3", "0", "0", "%", "0", "0", "0", "-"]
    assert token_line(out, "decision-price-001") == ["20", "0", "0", "%", "0", "0", "0", "-"]
    assert token_line(out, "all") == ["83", "0", "0", "%", "0", "6", "6"]


@pytest.mark.parametrize("fault", [None, "embed", "schema", "type", "thinking", "limit", "model"])
def test_fast_scorecard_checks_provider_fields_and_forbids_remote_embeddings(tmp_path, fault):
    from pipeline import evidence

    schema = evidence.schema("review")
    answer: dict = {"flags": [], "checklist": []}
    if fault == "schema":
        schema["required"].remove("flags")
    if fault == "type":
        answer["checklist"] = False
    record = generated("review", "Läs", answer, responseSchema=schema,
                       thinkingConfig={"thinkingLevel": "medium" if fault == "thinking" else "low"})
    record.update(model="gemini-4-hydrogen" if fault == "model" else "gemini-3.8-flash", thinking="low")
    if fault == "limit":
        record["request"]["generationConfig"]["maxOutputTokens"] = 65537

    def fast(run):
        (run / "run.json").write_text(json.dumps({"settings": {"integrated": {"fast": True}}}))
        extra = EMBED if fault == "embed" else DECISION
        integrated_calls(record, extra)(run)

    out = scorecard(tmp_path, {"brf-test": BASE}, "--check", change=fast)
    if fault:
        assert out.returncode == 1 and "invalid request record" in out.stderr
    else:
        assert out.returncode == 0, out.stdout + out.stderr
        assert cell(out, "answers repeating a format example") == "0 of 1"


@pytest.mark.parametrize("head,field", [
    ("Schema", {"example": "Aktiv"}),
    ("Schema", {"examples": ["Aktiv"]}),
    ("Schema", {"description": 'e.g. "Aktiv"'}),
    ("Instruktion" + FORMAT + 'status: string // "Aktiv"', {"enum": ["Aktiv"]}),
])
def test_examples_in_a_schema_or_accompanying_contract_fail_unless_the_tender_prints_them(tmp_path, head, field):
    schema = {"type": "OBJECT", "properties": {"rows": {"type": "ARRAY", "items": {
        "type": "OBJECT", "properties": {"status": {"type": "STRING", **field}}}}}}
    record = generated("review", head, {"rows": [{"status": "Aktiv"}]}, responseSchema=schema)
    bad = scorecard(tmp_path / "bad", {"brf-test": BASE}, "--check", change=integrated_calls(record))
    assert bad.returncode == 1 and 'review status "Aktiv"' in bad.stdout
    record["request"]["contents"][0]["parts"][1]["text"] = "Status AKTIV"
    good = scorecard(tmp_path / "good", {"brf-test": BASE}, "--check", change=integrated_calls(record))
    assert good.returncode == 0, good.stdout + good.stderr


@pytest.mark.parametrize("record", [
    generated(head="unknown"), generated(maxOutputTokens=0), generated(responseSchema={}),
    EMBED | {"request": {"contents": []}}, EMBED | {"answer": '{"vector":[false]}'},
    DECISION | {"answer": '{"probabilities":{"K2":0.95}}'}, DECISION | {"answer": '{"probabilities":{"K1":1.1}}'},
    DECISION | {"model": "unknown"}, EMBED | {"usage": {}},
])
def test_unrecognised_requests_and_malformed_text_operations_cannot_pass(tmp_path, record):
    out = scorecard(tmp_path, {"brf-test": BASE}, "--check", change=integrated_calls(record))
    assert out.returncode == 1
    assert "unknown or invalid request record" in out.stderr and "Traceback" not in out.stderr


@pytest.mark.parametrize("extra", [
    [EMBED, EMBED],
    [generated("posts-1", "Schema", {"posts": [{}]}, responseSchema={
        "properties": {"posts": {"items": {"required": ["nr"]}}}, "required": ["posts"]})],
    [DECISION | {"answer": json.dumps({"probabilities": {"K1": 0.9}, "vector": [1], "usage": AUX_USAGE})}],
    [EMBED | {"step": "frame"}],
    [DECISION | {"answer": DECISION["answer"].replace('"K1":', '"K1": 0.2, "K1":')}],
    [DECISION | {"usage": AUX_USAGE | {"prompt": 21}}],
    [EMBED | {"usage": AUX_USAGE | {"cached": 2}}],
    [generated("embed-0002")],
])
def test_bad_operation_cannot_hide_beside_a_valid_answer(tmp_path, extra):
    result = scorecard(tmp_path, {"brf-test": BASE}, "--check", change=integrated_calls(generated(), *extra))
    assert result.returncode == 1 and "invalid request record" in result.stderr


def test_file_identity_must_match_the_step_even_if_report_hashes_match(tmp_path):
    def wrong(run):
        integrated_calls(generated(), EMBED)(run)
        (run / "calls/002-embed-0001.json").rename(run / "calls/002-frame.json")
        report = json.loads((run / "report.json").read_text())
        (run / "report.json").write_text(json.dumps({**report, "calls": records(run)}))

    result = scorecard(tmp_path, {"brf-test": BASE}, "--check", change=wrong)
    assert result.returncode == 1 and "invalid request record" in result.stderr


def test_schema_examples_match_only_the_named_path():
    from eval.scorecard import repeats

    product = {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
        "name": {"type": "STRING", "example": "Aktiv"}}}}
    schema = {"type": "OBJECT", "properties": {"products": product, "posts": {"type": "ARRAY"}}}
    assert not repeats(generated("posts-1", "Schema", {"posts": [{"name": "Aktiv"}]}, responseSchema=schema))
    assert repeats(generated("posts-1", "Schema", {"products": [{"name": "Aktiv"}]}, responseSchema=schema))


@pytest.mark.parametrize("new_folder", [False, True])
def test_separate_trial_requirement_rejects_stale_report_and_preserves_legacy_check(tmp_path, new_folder):
    def stopped(run):
        folder = run.parent / "20261218-000000" if new_folder else run
        (folder / "calls").mkdir(parents=True, exist_ok=True)
        (folder / "calls/001-frame.incomplete.json").write_text("{}")
        (folder / "run.json").write_text(json.dumps({"invocations": [{"outcome": "done"}, {"outcome": "stopped"}]}))

    baseline = {"brf-test": {**BASE, "calls": OTHER}}
    assert scorecard(tmp_path, baseline, "--check", change=stopped).returncode == 0
    strict = scorecard(tmp_path, baseline, "--require-fresh", change=stopped)
    assert strict.returncode == 1 and "lacks proof of a new" in strict.stdout
