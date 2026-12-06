"""Shared helpers for the data pipeline. Run with the estim-os venv:
   /Users/ibrahimasfadai/Documents/estim-v2/workspace/estim-os/.venv/bin/python -I pipeline/engine/<script>.py <project>
Inputs are read-only (estim-os-data). Outputs go to public/b/<project>/ and src/projects/<project>/gen/.
Real names live only in $ESTIM_PRIVATE (default ~/estim-demo-private), never in this repo."""
import json, os, re, subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PRIVATE = Path(os.environ.get('ESTIM_PRIVATE', Path.home() / 'estim-demo-private'))
PROJECTS = ('kolven', 'ekorren', 'fageln')

def registry(pid: str) -> dict:
    """pipeline/projects/<pid>.json: {id, root, docs:[{id, src, name, short, group, view, pages, relevant}]}"""
    return json.loads((REPO / 'pipeline' / 'projects' / f'{pid}.json').read_text())

def src_path(pid: str, doc: dict) -> Path:
    return Path(registry(pid)['root']) / doc['src']

def out_dir(pid: str, *sub: str) -> Path:
    p = REPO / 'public' / 'b' / pid
    for s in sub: p = p / s
    p.mkdir(parents=True, exist_ok=True)
    return p

def deny(pid: str) -> dict:
    """Private redaction rules: {"rules":[{"match": regex, "replace": str, "docs"?: [...], "pages"?: [...]}],
    "boxes": {doc: {page: [[x,y,w,h], ...]}} for raster/outlined pages, "dates": [{"match","replace"}]}"""
    f = PRIVATE / f'redact.{pid}.json'
    return json.loads(f.read_text()) if f.exists() else {'rules': [], 'boxes': {}, 'dates': []}

def run(cmd: list[str]) -> str:
    return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout

def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':')))

def apply_rules(text: str, rules: list[dict], doc: str | None = None, page: int | None = None) -> str:
    for r in rules:
        if r.get('docs') and doc not in r['docs']: continue
        if r.get('pages') and page not in r['pages']: continue
        text = re.sub(r['match'], r['replace'], text)
    return text

# ---- added by the pipeline agent -------------------------------------------------------------
import fnmatch, sys
PY = '/Users/ibrahimasfadai/Documents/estim-v2/workspace/estim-os/.venv/bin/python'
WORKERS = int(os.environ.get('ESTIM_WORKERS', '5'))
FONT_REG = '/System/Library/Fonts/Supplemental/Arial.ttf'
FONT_BOLD = '/System/Library/Fonts/Supplemental/Arial Bold.ttf'
GEN = lambda pid: REPO / 'src' / 'projects' / pid / 'gen'

def doc_entry(pid: str, doc: str) -> dict:
    return next(d for d in registry(pid)['docs'] if d['id'] == doc)

def is_pdf(d: dict) -> bool:
    return d['src'].lower().endswith('.pdf')

def matches_doc(pattern_or_list, doc: str) -> bool:
    if pattern_or_list is None: return True
    pats = pattern_or_list if isinstance(pattern_or_list, list) else [pattern_or_list]
    return any(fnmatch.fnmatch(doc, p) for p in pats)

def log(*a):
    print(*a, file=sys.stderr, flush=True)
