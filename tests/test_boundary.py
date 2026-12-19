"""The boundary: pipeline/ writes run folders and api/ serves them. No file under api/ imports pipeline, and no file
under pipeline/ imports api."""
import ast
import json
import subprocess
import sys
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


def test_standalone_bundle_contract_accepts_old_and_quality_results(tmp_path):
    original = ROOT / "app/e2e-live/runs/brf-lonnen/20260101-120000/bundle.json"
    bundle = json.loads(original.read_text())
    row = bundle["krav"][0]
    row["rowContext"] = row["refs"][0]
    bundle["products"][0].update(materialIds=[row["id"]], lvl="A", estimate=dict(q=6, lo=5, hi=7, basis="Plan"))
    bundle["qualityReview"] = dict(unresolved={}, missingMaterials={}, unresolvedTallies=0,
                                   undocumentedAssumptions=0, assumedPurchases=1)
    quality = tmp_path / "bundle.json"
    quality.write_text(json.dumps(bundle))
    subprocess.run([sys.executable, "-I", ROOT / "eval/typecheck.py", original, quality], check=True)
