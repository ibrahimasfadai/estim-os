"""The boundary: pipeline/ writes run folders and api/ serves them. No file under api/ imports pipeline, and no file
under pipeline/ imports api."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def imports(folder: str):
    """(file, top-level module) for every absolute import in the .py files under folder."""
    for path in sorted((ROOT / folder).rglob("*.py")):
        for node in ast.walk(ast.parse(path.read_text(), str(path))):
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            else:
                continue
            yield from ((str(path.relative_to(ROOT)), n.split(".")[0]) for n in names)


def test_api_and_pipeline_do_not_import_each_other():
    assert [i for i in imports("api") if i[1] == "pipeline"] == []
    assert [i for i in imports("pipeline") if i[1] == "api"] == []
