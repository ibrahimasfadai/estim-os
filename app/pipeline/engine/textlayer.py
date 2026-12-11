"""Text layer extraction (pdftotext -bbox-layout), cached outside the repo because it holds real names.
Cache: $ESTIM_PRIVATE/cache/<pid>/<doc>.json = [{"w":pt,"h":pt,"lines":[[x0,y0,x1,y1,[[x0,y0,x1,y1,text],...]],...]}]"""
import html, json, re, subprocess
from pathlib import Path
from common import PRIVATE, registry, src_path

_page = re.compile(r'<page width="([\d.]+)" height="([\d.]+)">(.*?)</page>', re.S)
_line = re.compile(r'<line xMin="([\d.-]+)" yMin="([\d.-]+)" xMax="([\d.-]+)" yMax="([\d.-]+)">(.*?)</line>', re.S)
_word = re.compile(r'<word xMin="([\d.-]+)" yMin="([\d.-]+)" xMax="([\d.-]+)" yMax="([\d.-]+)">(.*?)</word>', re.S)

def cache_path(pid: str, doc: str) -> Path:
    p = PRIVATE / 'cache' / pid
    p.mkdir(parents=True, exist_ok=True)
    return p / f'{doc}.json'

def extract(pdf: Path) -> list[dict]:
    out = subprocess.run(['pdftotext', '-bbox-layout', str(pdf), '-'], capture_output=True).stdout.decode('utf-8', 'replace')
    pages = []
    for pm in _page.finditer(out):
        w, h, body = float(pm.group(1)), float(pm.group(2)), pm.group(3)
        lines = []
        for lm in _line.finditer(body):
            words = [[round(float(a), 2), round(float(b), 2), round(float(c), 2), round(float(d), 2), html.unescape(t)]
                     for a, b, c, d, t in _word.findall(lm.group(5))]
            if words:
                lines.append([round(float(lm.group(1)), 2), round(float(lm.group(2)), 2), round(float(lm.group(3)), 2), round(float(lm.group(4)), 2), words])
        pages.append({'w': w, 'h': h, 'lines': lines})
    return pages

def words(pid: str, doc: str, force: bool = False) -> list[dict]:
    """Cached text layer of a registry doc (pdf only)."""
    cp = cache_path(pid, doc)
    if cp.exists() and not force:
        return json.loads(cp.read_text())
    d = next(x for x in registry(pid)['docs'] if x['id'] == doc)
    pages = extract(src_path(pid, d))
    cp.write_text(json.dumps(pages, ensure_ascii=False))
    return pages
