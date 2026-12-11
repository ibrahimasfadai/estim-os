"""Patterns: no regular expression or word list may decide what tender text means, in pipeline/, eval/ or app/src,
when a wrong guess would make the screen say something false or change a number. Every pattern there must be on the
list in tests/patterns.toml with a reason, and every entry on the list must still match a pattern.

A pattern is a call to a function of Python's re that takes a pattern, a regex literal or RegExp call in TypeScript,
or a list of two or more string literals whose items go to a string search while the code iterates over it.
app/scripts/patterns.ts lists the TypeScript ones; it skips test files."""
import ast
import json
import re
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LIST = "tests/patterns.toml"
RE_FUNCTIONS = {"compile", "search", "match", "fullmatch", "split", "findall", "finditer", "sub", "subn"}
SEARCHES = {"startswith", "endswith", "find", "rfind", "index", "rindex", "count", "replace", "split", "partition",
            "rpartition"}


def word_list(node: ast.expr) -> ast.expr | None:
    """A tuple, list or set of two or more string literals, also inside set() or frozenset()."""
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in ("set", "frozenset") \
            and node.args:
        node = node.args[0]
    if isinstance(node, ast.Tuple | ast.List | ast.Set) and len(node.elts) >= 2 \
            and all(isinstance(e, ast.Constant) and isinstance(e.value, str) for e in node.elts):
        return node
    return None


def python_patterns(root: Path, path: Path) -> list[tuple[str, int, str]]:
    source = path.read_text()
    tree = ast.parse(source, str(path))
    nodes = list(ast.walk(tree))
    modules = {a.asname or a.name for n in nodes if isinstance(n, ast.Import) for a in n.names if a.name == "re"}
    functions = {a.asname or a.name for n in nodes if isinstance(n, ast.ImportFrom) and n.module == "re"
                 for a in n.names if a.name in RE_FUNCTIONS}
    named = {n.targets[0].id: words for n in nodes if isinstance(n, ast.Assign) and len(n.targets) == 1
             and isinstance(n.targets[0], ast.Name) and (words := word_list(n.value))}
    called = {id(n.func) for n in nodes if isinstance(n, ast.Call)}

    def is_re(node: ast.AST) -> bool:
        return (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in modules
                and node.attr in RE_FUNCTIONS) or (isinstance(node, ast.Name) and node.id in functions)

    def list_of(node: ast.expr) -> ast.expr | None:
        return named.get(node.id) if isinstance(node, ast.Name) else word_list(node)

    def searches(scope: ast.AST, item: str) -> bool:
        """item stands left of `in`, or in the arguments of a string search or a re call, somewhere in scope."""
        for n in ast.walk(scope):
            if isinstance(n, ast.Compare) and isinstance(n.ops[0], ast.In | ast.NotIn):
                used = [n.left]
            elif isinstance(n, ast.Call) and (is_re(n.func) or (isinstance(n.func, ast.Attribute)
                                                                and n.func.attr in SEARCHES)):
                used = n.args
            else:
                continue
            if any(isinstance(u, ast.Name) and u.id == item for a in used for u in ast.walk(a)):
                return True
        return False

    def at(node: ast.expr | ast.stmt, text: ast.expr) -> tuple[str, int, str]:
        segment = ast.get_source_segment(source, text) or ""
        return path.relative_to(root).as_posix(), node.lineno, re.sub(r"[ \t\r\n]+", " ", segment)

    out = []
    for n in nodes:
        if isinstance(n, ast.Call) and is_re(n.func):
            out.append(at(n, n.args[0] if n.args else next((k.value for k in n.keywords if k.arg == "pattern"), n)))
        elif isinstance(n, ast.expr) and is_re(n) and id(n) not in called:
            out.append(at(n, n))
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("startswith",
                                                                                               "endswith") \
                and n.args and (words := list_of(n.args[0])):
            out.append(at(n, words))
        elif isinstance(n, ast.ListComp | ast.SetComp | ast.GeneratorExp | ast.DictComp):
            out += [at(n, words) for g in n.generators if isinstance(g.target, ast.Name)
                    and (words := list_of(g.iter)) and searches(n, g.target.id)]
        elif isinstance(n, ast.For) and isinstance(n.target, ast.Name) and (words := list_of(n.iter)) \
                and searches(n, n.target.id):
            out.append(at(n, words))
    return out


def patterns(root: Path) -> list[tuple[str, int, str]]:
    """(file, line, text) for every pattern in pipeline/, eval/ and app/src under root. The text is the pattern as the
    code writes it, with runs of spaces and line breaks made one space."""
    found = [p for d in ("pipeline", "eval") for path in sorted((root / d).rglob("*.py"))
             for p in python_patterns(root, path)]
    app = subprocess.run(["bun", str(ROOT / "app" / "scripts" / "patterns.ts"), str(root)], capture_output=True,
                         text=True)
    if app.returncode:
        raise RuntimeError(app.stderr)
    return sorted(found + [(file, line, text) for file, line, text in json.loads(app.stdout)])


def toml_string(text: str) -> str:
    return f"'{text}'" if "'" not in text else f"'''{text}'''" if "'''" not in text else json.dumps(text)


def problems(root: Path) -> list[str]:
    """One line per pattern that is not on the list, per entry that matches nothing, and per entry without its
    reason or, for debt, without what removes it."""
    entries = [(kind, e) for kind, es in tomllib.loads((root / LIST).read_text()).items() for e in es]
    whole = {e["file"] for _, e in entries if e["patterns"] == "all"}
    listed = {(e["file"], text) for _, e in entries if e["file"] not in whole for text in e["patterns"]}
    found = patterns(root)
    out = [f"{file}:{line} uses a pattern that is not in {LIST}, and no pattern may decide what tender text means: "
           f"{toml_string(text)}. Ask the model and check its quote instead, or, if a wrong match cannot change a "
           "number or make the screen say something false, add it to a [[format]] entry with a reason."
           for file, line, text in found if file not in whole and (file, text) not in listed]
    seen = {(file, text) for file, _, text in found}
    for kind, e in entries:
        if kind not in ("format", "debt") or not e.get("reason") or (kind == "debt" and not e.get("removed_by")):
            out.append(f"{LIST} has a {kind} entry for {e['file']}; an entry is format or debt, has a reason, and a "
                       "debt entry also has removed_by.")
        if e["file"] in whole:
            out += [] if any(file == e["file"] for file, _ in seen) else [
                f"{LIST} lists every pattern in {e['file']}, which has none: remove the entry."]
        else:
            out += [f"{LIST} lists {toml_string(text)} in {e['file']}, which no longer has it: remove it from the "
                    "list, or update the entry if the pattern changed or moved." for text in e["patterns"]
                    if (e["file"], text) not in seen]
    return out


def test_every_pattern_is_on_the_list():
    out = problems(ROOT)
    assert not out, "\n".join(out)


def write(root: Path, files: dict[str, str]):
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)


@pytest.fixture
def tree(tmp_path):
    """An invented tree with one date pattern on each side, both on the list."""
    write(tmp_path, {
        LIST: '[[format]]\nfile = "pipeline/dates.py"\nreason = "reads an ISO date"\n'
              'patterns = [\'r"\\d{4}-\\d{2}-\\d{2}"\']\n\n'
              '[[format]]\nfile = "app/src/lib/dates.ts"\nreason = "reads an ISO date"\n'
              'patterns = [\'/^\\d{4}-\\d{2}-\\d{2}$/\']\n',
        "pipeline/dates.py": 'import re\nDATE = re.compile(r"\\d{4}-\\d{2}-\\d{2}")\n',
        "app/src/lib/dates.ts": "export const date = /^\\d{4}-\\d{2}-\\d{2}$/\n",
    })
    return tmp_path


def test_a_tree_whose_patterns_are_listed_passes(tree):
    assert problems(tree) == []


def test_a_new_regex_fails_and_names_its_file_and_line(tree):
    write(tree, {"pipeline/meaning.py": 'import re\n\n\ndef demand(s):\n    return re.search(r"\\bska\\b", s)\n',
                 "app/src/lib/meaning.ts": "export const demand = (s: string) => /\\bska\\b/i.test(s)\n"})
    assert [p.split(" uses ")[0] for p in problems(tree)] == ["app/src/lib/meaning.ts:1", "pipeline/meaning.py:5"]


def test_a_word_list_searched_in_text_fails_and_a_membership_test_does_not(tree):
    write(tree, {"pipeline/meaning.py": 'WORDS = ("ska", "skall")\nKINDS = ("pdf", "docx")\n\n\ndef demand(s, kind):\n'
                                        "    return kind in KINDS and any(w in s for w in WORDS)\n",
                 "app/src/lib/meaning.ts": "const WORDS = ['ska', 'skall']\nconst KINDS = ['pdf', 'docx']\n"
                                           "export const demand = (s: string, k: string) => "
                                           "KINDS.includes(k) && WORDS.some((w) => s.includes(w))\n"})
    assert [p.split(" uses ")[0] for p in problems(tree)] == ["app/src/lib/meaning.ts:3", "pipeline/meaning.py:6"]


def test_an_entry_whose_pattern_is_gone_fails(tree):
    write(tree, {"pipeline/dates.py": "DATE = None\n"})
    assert problems(tree) == [f"{LIST} lists 'r\"\\d{{4}}-\\d{{2}}-\\d{{2}}\"' in pipeline/dates.py, which no "
                              "longer has it: remove it from the list, or update the entry if the pattern changed "
                              "or moved."]


def test_a_debt_entry_without_what_removes_it_fails(tree):
    write(tree, {LIST: (tree / LIST).read_text().replace("[[format]]", "[[debt]]", 1)})
    assert problems(tree) == [f"{LIST} has a debt entry for pipeline/dates.py; an entry is format or debt, has a "
                              "reason, and a debt entry also has removed_by."]
