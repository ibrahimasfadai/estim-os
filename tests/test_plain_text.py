"""tools/plain_text.py, the check of form for an issue's text: for each rule a text that breaks it and the nearest
text that keeps it."""
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools.plain_text import check  # noqa: E402

TOOL = ROOT / "tools" / "plain_text.py"


def sentence(n: int) -> str:
    return " ".join(["Word"] + ["word"] * (n - 1)) + "."


CASES = [    # rule, a text that breaks it, the nearest that keeps it
    ("P1", sentence(26), sentence(25)),
    ("P2", "One part; another part.", 'He wrote "a; b" there, and `c; d` in code.'),
    ("P3", "This — that.", "A well-known fact."),
    ("P3", "This - that.", "Pages 3-4."),
    ("P4", "We leverage the tool.", 'The word "leverage" is quoted.'),
    ("P5", "- **Name** One. Two. Three. Four.", "- **Name** One. Two. Three."),
    ("P5", "- " + " ".join([sentence(17)] * 3), "- " + " ".join([sentence(17)] * 2 + [sentence(16)])),
    ("P6", f"It works ({sentence(13)[:-1]}).", f"It works ({sentence(12)[:-1]})."),
]


@pytest.mark.parametrize(("rule", "bad", "good"), CASES, ids=[f"{c[0]}-{n}" for n, c in enumerate(CASES)])
def test_each_rule_finds_what_breaks_it_and_nothing_else(rule, bad, good):
    assert {f.rule for f in check(bad)} == {rule}
    assert check(good) == []


def test_code_tables_and_headings_are_not_prose():
    text = f"# A heading of; any length\n\n```\n{sentence(40)}; and —\n```\n\n| a; b | c — d |\n\n### Sub; head\n"
    assert check(text) == []


def test_a_finding_names_its_line():
    assert [(f.line, f.rule) for f in check("Fine.\n\nOne; two.\n")] == [(3, "P2")]


def test_the_program_prints_each_finding_and_exits_1(tmp_path):
    (tmp_path / "bad.md").write_text("Fine.\n\nOne; two.\n")
    (tmp_path / "good.md").write_text("Fine.\n")
    run = subprocess.run([sys.executable, "-I", TOOL, "bad.md"], cwd=tmp_path, capture_output=True, text=True,
                         check=False)
    assert (run.returncode, run.stdout) == (1, "bad.md:3: P2 a semicolon\n")
    run = subprocess.run([sys.executable, "-I", TOOL, "good.md"], cwd=tmp_path, capture_output=True, text=True,
                         check=False)
    assert (run.returncode, run.stdout) == (0, "")

