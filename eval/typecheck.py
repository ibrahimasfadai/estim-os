"""Type-check bundle.json files against the contract with the demo's tsc --strict. Each bundle is checked as an object
literal typed ProjectBundle, so literal unions (Lvl, FlagKind ...) and excess properties are checked too. The contract
is estim_pipeline/bundle.ts: estim-demo's bundle.ts with ProjectId = string.

Run: .venv/bin/python -I eval/typecheck.py <bundle.json> ...
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TSC = ROOT.parent / "estim-demo" / "node_modules" / ".bin" / "tsc"

failed = 0
for path in sys.argv[1:]:
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copy(ROOT / "estim_pipeline" / "bundle.ts", Path(tmp) / "bundle.ts")
        (Path(tmp) / "check.ts").write_text("import type { ProjectBundle } from './bundle'\nexport const b: "
                                            "ProjectBundle = " + Path(path).read_text() + "\n")
        out = subprocess.run([str(TSC), "--strict", "--noEmit", "--target", "es2022", "--module", "esnext",
                              "--moduleResolution", "bundler", "check.ts"], cwd=tmp, capture_output=True, text=True)
    print(f"{path}: {'ok' if out.returncode == 0 else 'FAILED'}")
    if out.returncode:
        failed += 1
        print(out.stdout[:4000])
sys.exit(1 if failed else 0)
