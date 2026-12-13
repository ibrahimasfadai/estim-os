"""README commands: every command in a code block of a README could start. A code block whose fence names no language
holds commands, one per line; a line that ends in a backslash or the next line that is indented continues it.

A command fails when it names a file that does not exist, a `bun run` script that its package.json does not have, or,
for one of our Python scripts, an option that no add_argument of the script defines or a command that no case of its
match statements takes. Nothing is run: the scripts are read with ast. A <placeholder> is one word, the brackets of
an optional part are dropped, and programs that are not in the repository (git, curl, gcloud) are not checked."""
import ast
import importlib.util
import json
import shlex
from collections.abc import Iterator
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
READMES = {"README.md": "", "pipeline/README.md": "", "api/README.md": "", "ai_gateway/README.md": "",
           "app/README.md": "app"}    # the folder each README's commands run in
SEPARATORS = {"&&", "||", ";", "|", "&"}
TAKE_A_VALUE = {None, "store", "append", "extend"}    # the add_argument actions whose option takes a value


def blocks(readme: Path) -> Iterator[list[tuple[int, str]]]:
    """Each code block without a language, as (line number, line) with continued lines joined."""
    fence, block = None, []
    for n, line in enumerate(readme.read_text().splitlines(), 1):
        if line.startswith("```"):
            if fence == "":
                yield block
            fence, block = (line[3:] if fence is None else None), []
        elif fence == "" and block and (block[-1][1].endswith("\\") or line[:1].isspace()):
            block[-1] = (block[-1][0], block[-1][1].removesuffix("\\") + " " + line)
        elif fence == "" and line.strip():
            block.append((n, line))


def commands(line: str) -> list[list[str]]:
    """The line's commands, each as the shell splits its words, with a <placeholder> as the word <>."""
    out = ""
    while ">" in line.partition("<")[2]:
        head, _, rest = line.partition("<")
        out, line = out + head + "<>", rest.partition(">")[2]
    found = [[]]
    for word in shlex.split(out + line, comments=True):
        if word in SEPARATORS:
            found.append([])
        elif word.strip("[]"):
            found[-1].append(word.strip("[]"))
    return [c for c in found if c]


def script_takes(script: Path) -> tuple[dict[str, bool], list[list[str | None]]]:
    """The script's options, each with whether it takes a value, and the commands its match statements take: each
    a list of words, None where any word goes."""
    options, cases = {}, []
    for node in ast.walk(ast.parse(script.read_text())):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "add_argument":
            action = next((k.value.value for k in node.keywords if k.arg == "action"
                           and isinstance(k.value, ast.Constant)), None)
            options |= {a.value: action in TAKE_A_VALUE for a in node.args
                        if isinstance(a, ast.Constant) and str(a.value).startswith("-")}
        elif isinstance(node, ast.match_case) and isinstance(node.pattern, ast.MatchSequence):
            words = [p.value.value if isinstance(p, ast.MatchValue) and isinstance(p.value, ast.Constant) else None
                     for p in node.pattern.patterns]
            if any(words) and not any(isinstance(p, ast.MatchStar) for p in node.pattern.patterns):
                cases.append(words)
    return options, cases


def script_problems(where: str, name: str, script: Path, args: list[str]) -> list[str]:
    options, cases = script_takes(script)
    out, words = [], []
    while args:
        word, args = args[0], args[1:]
        if not word.startswith("-"):
            words.append(word)
        elif (option := word.partition("=")[0]) not in options:
            out.append(f"{where} gives {name} the option {option}, which it does not take")
        elif options[option] and "=" not in word:
            args = args[1:]
    if cases and words and not any(len(c) == len(words) and all(w in (None, v) for w, v in zip(c, words, strict=True))
                                   for c in cases):
        out.append(f"{where} gives {name} the command {' '.join(words)}, which it does not have")
    return out


def problems(root: Path, readme: str, start: str) -> list[str]:
    out = []
    for block in blocks(root / readme):
        cwd, clones = root / start, set()
        for n, line in block:
            where = f"{readme}:{n}"
            for argv in commands(line):
                while argv and argv[0].partition("=")[0].isidentifier() and "=" in argv[0]:
                    argv = argv[1:]    # VAR=value before the program
                if not argv:
                    continue
                program, *args = argv
                if program == "cd":
                    cwd = root if args[0] in clones else cwd / args[0]
                    out += [] if cwd.is_dir() else [f"{where} goes to the folder {args[0]}, which does not exist"]
                elif argv[:2] == ["git", "clone"]:
                    clones.add(Path(args[-1]).stem)    # a cd into the clone is a cd to the repository's root
                elif argv[:2] == ["bun", "run"]:
                    package = cwd / "package.json"
                    scripts = json.loads(package.read_text())["scripts"] if package.is_file() else {}
                    if args[1] not in scripts:
                        out.append(f"{where} runs `bun run {args[1]}`, which {package.relative_to(root)} does not have")
                elif "/" in program and program[0] not in "~$/":
                    if not (cwd / program).exists():
                        out.append(f"{where} names {program}, which does not exist")
                    elif Path(program).name == "python":
                        while args and args[0].startswith("-") and args[0] != "-m":
                            args = args[1:]    # the interpreter's own options
                        if args[:1] == ["-m"]:
                            out += [] if importlib.util.find_spec(args[1]) else [
                                f"{where} runs the module {args[1]}, which is not installed"]
                        elif not (cwd / args[0]).is_file():
                            out.append(f"{where} names {args[0]}, which does not exist")
                        else:
                            out += script_problems(where, args[0], cwd / args[0], args[1:])
    return out


@pytest.mark.parametrize("readme", READMES)
def test_every_command_of_the_readme_could_start(readme):
    out = problems(ROOT, readme, READMES[readme])
    assert not out, "\n".join(out)


@pytest.fixture
def tree(tmp_path):
    """An invented repository: a script with an option and two commands, an app with one script, and a README."""
    (tmp_path / "tool").mkdir()
    (tmp_path / "tool" / "run.py").write_text(
        "import argparse\nap = argparse.ArgumentParser()\nap.add_argument('cmd', nargs='*')\n"
        "ap.add_argument('--port', type=int)\nap.add_argument('--plan', action='store_true')\n"
        "match ap.parse_args().cmd:\n    case ['user', 'add', email]:\n        pass\n    case ['routes']:\n"
        "        pass\n    case [_, *_]:\n        ap.error('no such command')\n")
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "package.json").write_text('{"scripts": {"test": "bun test src"}}')
    (tmp_path / "README.md").write_text(
        "Run it:\n\n```\n.venv/bin/python -I tool/run.py [--port 8787] \\\n  --plan routes    # list them\n"
        "PORT=1 .venv/bin/python -I tool/run.py user add <an email> && cd app && bun run test\ncurl -s x | jq .\n"
        "```\n\n```json\n{\"not\": \"a command\"}\n```\n")
    (tmp_path / ".venv" / "bin").mkdir(parents=True)
    (tmp_path / ".venv" / "bin" / "python").write_text("")
    return tmp_path


def edit(tree: Path, name: str, old: str, new: str):
    text = (tree / name).read_text()
    assert old in text
    (tree / name).write_text(text.replace(old, new))


def test_a_readme_whose_commands_exist_passes(tree):
    assert problems(tree, "README.md", "") == []


def test_a_renamed_script_fails(tree):
    (tree / "tool" / "run.py").rename(tree / "tool" / "start.py")
    assert problems(tree, "README.md", "") == ["README.md:4 names tool/run.py, which does not exist",
                                               "README.md:6 names tool/run.py, which does not exist"]


def test_a_bun_script_the_package_lacks_fails(tree):
    edit(tree, "app/package.json", '"test"', '"unit"')
    assert problems(tree, "README.md", "") == ["README.md:6 runs `bun run test`, which app/package.json does not have"]


def test_an_option_the_script_does_not_take_fails(tree):
    edit(tree, "README.md", "--plan", "--dry-run")
    assert problems(tree, "README.md", "") == ["README.md:4 gives tool/run.py the option --dry-run, which it does "
                                               "not take"]


def test_a_command_the_script_does_not_have_fails(tree):
    edit(tree, "README.md", "user add", "user delete")
    assert problems(tree, "README.md", "") == ["README.md:6 gives tool/run.py the command user delete <>, which it "
                                               "does not have"]


def test_a_folder_that_does_not_exist_fails(tree):
    edit(tree, "README.md", "cd app", "cd web")
    assert problems(tree, "README.md", "") == ["README.md:6 goes to the folder web, which does not exist",
                                               "README.md:6 runs `bun run test`, which web/package.json does not have"]
