"""README commands: every command in a README could start. A code block whose fence names no language or a shell holds
commands, one per line, with an optional `$ ` prompt; a line that ends in a backslash or the next line that is
indented continues it. A block fenced as json holds data, and any other fence fails. An inline code span is a command
when, after any VAR=value words, it starts with .venv/bin/, or with `bun run` or one of our scripts followed by more
words; a span that only names a file, an option or `bun run` is not.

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
SHELLS = {"", "sh", "bash", "shell", "console"}    # fences whose block holds commands
DATA = {"json"}    # fences whose block holds data
SCRIPTS = {".py", ".sh"}
SEPARATORS = {"&&", "||", ";", "|", "&"}
TAKE_A_VALUE = {None, "store", "append", "extend"}    # the add_argument actions whose option takes a value

Block = tuple[int, str, list[tuple[int, str]]]


def parse(readme: Path) -> tuple[list[Block], str]:
    """The README's code blocks, each as the line of its fence, its language and its lines (line number, line) with
    continued lines joined; and its prose: the text with every line of a block made empty."""
    blocks: list[Block] = []
    prose, inside = [], False
    for n, line in enumerate(readme.read_text().splitlines(), 1):
        if line.startswith("```"):
            inside = not inside
            if inside:
                blocks.append((n, line[3:].strip(), []))
        elif inside and (lines := blocks[-1][2]) and (lines[-1][1].endswith("\\") or line[:1].isspace()):
            lines[-1] = (lines[-1][0], lines[-1][1].removesuffix("\\") + " " + line)
        elif inside and line.strip():
            blocks[-1][2].append((n, line.removeprefix("$ ")))
        prose.append("" if inside or line.startswith("```") else line)
    return blocks, "\n".join(prose)


def spans(prose: str) -> Iterator[tuple[int, str]]:
    """Each inline code span of the prose, as (line number, text), with a line break in it made a space."""
    at = 0
    for i, part in enumerate(prose.split("`")):
        if i % 2:
            yield prose.count("\n", 0, at) + 1, part.replace("\n", " ")
        at += len(part) + 1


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


def without_variables(words: list[str]) -> list[str]:
    """The words after any VAR=value words that set the program's environment."""
    while words and "=" in words[0] and words[0].partition("=")[0].isidentifier():
        words = words[1:]
    return words


def ours(path: str) -> bool:
    """Whether the word is a path in the repository, not one under ~, a variable, or /."""
    return "/" in path and path[0] not in "~$/"


def starts_a_command(span: str) -> bool:
    words = without_variables(span.split())
    return bool(words) and (words[0].startswith(".venv/bin/") or (words[:2] == ["bun", "run"] and len(words) > 2)
                            or (ours(words[0]) and Path(words[0]).suffix in SCRIPTS and len(words) > 1))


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


def command_problems(root: Path, cwd: Path, readme: str, lines: list[tuple[int, str]]) -> list[str]:
    """What fails in the lines, run in order from cwd: a cd moves the ones after it."""
    out, clones = [], set()
    for n, line in lines:
        where = f"{readme}:{n}"
        for argv in commands(line):
            argv = without_variables(argv)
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
            elif not ours(program):
                continue
            elif not (cwd / program).exists():
                out.append(f"{where} names {program}, which does not exist")
            elif Path(program).suffix == ".py":
                out += script_problems(where, program, cwd / program, args)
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


def problems(root: Path, readme: str, start: str) -> list[str]:
    blocks, prose = parse(root / readme)
    out = []
    for n, language, lines in blocks:
        if language in SHELLS:
            out += command_problems(root, root / start, readme, lines)
        elif language not in DATA:
            out.append(f"{readme}:{n} fences a block as {language}, which {Path(__file__).name} does not know: fence "
                       f"a command as sh, or add {language} to DATA there if the block holds data")
    for n, span in spans(prose):
        if starts_a_command(span):
            out += command_problems(root, root / start, readme, [(n, span)])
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
        "```\n\n```json\n{\"not\": \"a command\"}\n```\n\n"
        "Then `tool/run.py routes --plan`, or\n`PORT=1 .venv/bin/python -I tool/run.py user add <an email>`. "
        "`tool/gone.py`, `--nope` and `bun run` are only named.\n")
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
                                               "README.md:6 names tool/run.py, which does not exist",
                                               "README.md:14 names tool/run.py, which does not exist",
                                               "README.md:15 names tool/run.py, which does not exist"]


def test_a_bun_script_the_package_lacks_fails(tree):
    edit(tree, "app/package.json", '"test"', '"unit"')
    assert problems(tree, "README.md", "") == ["README.md:6 runs `bun run test`, which app/package.json does not have"]


def test_an_option_the_script_does_not_take_fails(tree):
    edit(tree, "README.md", "--plan routes", "--dry-run routes")
    assert problems(tree, "README.md", "") == ["README.md:4 gives tool/run.py the option --dry-run, which it does "
                                               "not take"]


def test_a_command_the_script_does_not_have_fails(tree):
    edit(tree, "README.md", "user add <an email> &&", "user delete <an email> &&")
    assert problems(tree, "README.md", "") == ["README.md:6 gives tool/run.py the command user delete <>, which it "
                                               "does not have"]


def test_a_folder_that_does_not_exist_fails(tree):
    edit(tree, "README.md", "cd app", "cd web")
    assert problems(tree, "README.md", "") == ["README.md:6 goes to the folder web, which does not exist",
                                               "README.md:6 runs `bun run test`, which web/package.json does not have"]


@pytest.mark.parametrize("fence", ["sh", "bash", "shell", "console"])
def test_a_block_fenced_as_a_shell_holds_commands(tree, fence):
    edit(tree, "README.md", "Run it:\n", f"Run it:\n```{fence}\n$ .venv/bin/python -I tool/gone.py\n```\n")
    assert problems(tree, "README.md", "") == ["README.md:3 names tool/gone.py, which does not exist"]


def test_a_block_fenced_as_another_language_fails(tree):
    edit(tree, "README.md", "```json", "```yaml")
    assert problems(tree, "README.md", "") == ["README.md:10 fences a block as yaml, which test_readme.py does not "
                                               "know: fence a command as sh, or add yaml to DATA there if the block "
                                               "holds data"]


def test_an_inline_command_is_checked_and_a_span_that_only_names_a_file_is_not(tree):
    edit(tree, "README.md", "`tool/run.py routes --plan`", "`tool/run.py routes --plann`")
    edit(tree, "README.md", "user add <an email>`", "user remove <an email>`")
    assert problems(tree, "README.md", "") == ["README.md:14 gives tool/run.py the option --plann, which it does not "
                                               "take",
                                               "README.md:15 gives tool/run.py the command user remove <>, which it "
                                               "does not have"]
