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
ROAD = """**Done:** The check stands before every post.

## The road

1. **Now** The hook runs before each command.

## Weak spots right now

The lead ranks these, and the first comes first.

- **No mail** Nobody is told when the app is down. *Handled in #81*
"""


def sentence(n: int) -> str:
    return " ".join(["Word"] + ["word"] * (n - 1)) + "."


def done(n: int) -> str:
    """The road with a state block of n words, **Done:** among them, in sentences of ten words."""
    return ROAD.replace("**Done:** The check stands before every post.",
                        " ".join(["**Done:**"] + [sentence(10)] * ((n - 1) // 10) + [sentence((n - 1) % 10)] * bool(
                            (n - 1) % 10)))


def long(n: int) -> str:
    """The road padded to n words at its end."""
    pad = n - len(ROAD.split())
    return ROAD + "\n".join([sentence(10)] * (pad // 10) + [sentence(pad % 10)] * bool(pad % 10)) + "\n"


CASES = [    # rule, a text that breaks it, the nearest that keeps it, whether the text is the road
    ("P1", sentence(26), sentence(25), False),
    ("P2", "One part; another part.", 'He wrote "a; b" there, and `c; d` in code.', False),
    ("P3", "This — that.", "A well-known fact.", False),
    ("P3", "This - that.", "Pages 3-4.", False),
    ("P4", "We leverage the tool.", 'The word "leverage" is quoted.', False),
    ("P5", "- **Name** One. Two. Three. Four.", "- **Name** One. Two. Three.", False),
    ("P5", "- " + " ".join([sentence(17)] * 3), "- " + " ".join([sentence(17)] * 2 + [sentence(16)]), False),
    ("P6", f"It works ({sentence(13)[:-1]}).", f"It works ({sentence(12)[:-1]}).", False),
    ("R1", done(151), done(150), True),
    ("R2", ROAD.replace("## The road", "## Road"), ROAD, True),
    ("R2", ROAD.replace("## Weak spots right now", "## Weak spots"), ROAD, True),
    ("R3", ROAD.replace("The lead ranks these, and", "These are open, and"),
     ROAD.replace("The lead ranks these", "The owner ranked these"), True),
    ("R3", ROAD.replace("The lead ranks these, and the first comes first.\n", ""), ROAD, True),
    ("R3", ROAD.replace("The lead ranks these, and the first comes first.\n\n- **No mail** Nobody",
                        "- **No mail** The lead ranks this first. Nobody"), ROAD, True),
    ("R4", ROAD.replace("Nobody is told when the app is down. *Handled", "One. Two. Three. *handled"),
     ROAD.replace("Nobody is told when the app is down. *Handled", "One. Two. *handled"), True),
    ("R5", ROAD.replace("The hook runs", "Slice K4 runs"),
     ROAD.replace("The hook runs", 'Slice "K4" runs on A4'), True),
    ("R6", ROAD.replace(" *Handled in #81*", ""), ROAD, True),
    ("R6", ROAD.replace("- **No mail** Nobody", "- Nobody"), ROAD, True),
    ("R6", ROAD.replace("- **No mail** Nobody", "- *No mail* Nobody"), ROAD, True),
    ("R7", long(2001), long(2000), True),
]


@pytest.mark.parametrize(("rule", "bad", "good", "road"), CASES, ids=[f"{c[0]}-{n}" for n, c in enumerate(CASES)])
def test_each_rule_finds_what_breaks_it_and_nothing_else(rule, bad, good, road):
    assert {f.rule for f in check(bad, road)} == {rule}
    assert check(good, road) == []


def test_the_road_rules_hold_only_for_the_road():
    assert check(ROAD.replace("The hook runs", "Slice K4 runs").replace("## The road", "## Road")) == []


def test_code_tables_and_headings_are_not_prose():
    text = f"# A heading of; any length\n\n```\n{sentence(40)}; and —\n```\n\n| a; b | c — d |\n\n### Sub; head\n"
    assert check(text) == []


def test_a_folded_block_ends_the_weak_spots():
    assert check(ROAD + "\n<details><summary>Done</summary>\n\n- An old spot.\n\n</details>\n", road=True) == []


def test_a_finding_names_its_line():
    assert [(f.line, f.rule) for f in check("Fine.\n\nOne; two.\n")] == [(3, "P2")]


def test_the_program_prints_each_finding_and_exits_1(tmp_path):
    (tmp_path / "bad.md").write_text("Fine.\n\nOne; two.\n")
    (tmp_path / "road.md").write_text(ROAD.replace("## The road", "## Road"))
    (tmp_path / "good.md").write_text(ROAD)
    run = subprocess.run([sys.executable, "-I", TOOL, "bad.md"], cwd=tmp_path, capture_output=True, text=True,
                         check=False)
    assert (run.returncode, run.stdout) == (1, "bad.md:3: P2 a semicolon\n")
    run = subprocess.run([sys.executable, "-I", TOOL, "road.md", "--road"], cwd=tmp_path, capture_output=True,
                         text=True, check=False)
    assert (run.returncode, run.stdout) == (1, "road.md: R2 the heading '## The road' is missing\n")
    run = subprocess.run([sys.executable, "-I", TOOL, "--road", "good.md"], cwd=tmp_path, capture_output=True,
                         text=True, check=False)
    assert (run.returncode, run.stdout) == (0, "")


def test_reader_prints_the_questions_for_a_fresh_reader():
    run = subprocess.run([sys.executable, "-I", TOOL, "--reader"], capture_output=True, text=True, check=True)
    assert run.stdout.splitlines()[0] == "What is being worked on now?"
    assert all(line.endswith("?") for line in run.stdout.splitlines())
