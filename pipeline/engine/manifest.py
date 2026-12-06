"""Writes public/b/<id>/manifest.json from the registry and whatever outputs exist.
   python -I pipeline/engine/manifest.py [pids]"""
import sys, os, re, json
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import PROJECTS, registry, out_dir, write_json, is_pdf, log
from pdfpages import sizes

FAGELN_DOCX_AR = 1754 / 1241


def build(pid):
    root = out_dir(pid)
    docs = {}
    for d in registry(pid)['docs']:
        did = d['id']
        e = {}
        if d['view'] == 'table':
            e = {'pages': 1, 'ar': [1.0], 'lines': False}
        elif is_pdf(d):
            sz = sizes(pid, did)
            e = {'pages': len(sz), 'ar': [round(h / w, 4) for w, h in sz]}
        else:  # Fågeln docx: page images from the prototype
            e = {'pages': d['pages'], 'ar': [round(FAGELN_DOCX_AR, 4)] * d['pages']}
        e['lines'] = (root / 'lines' / f'{did}.json').exists()
        dzi = root / 'tiles' / f'{did}.dzi'
        if dzi.exists():
            e['dzi'] = f'tiles/{did}.dzi'
            t = dzi.read_text()
            e['px'] = [int(re.search(r'Width="(\d+)"', t).group(1)), int(re.search(r'Height="(\d+)"', t).group(1))]
        if (root / 'sym' / f'{did}.json').exists(): e['sym'] = f'sym/{did}.json'
        if (root / 'tables' / f'{did}.json').exists(): e['table'] = f'tables/{did}.json'
        docs[did] = e
    write_json(root / 'manifest.json', {'id': pid, 'docs': docs})
    return docs


if __name__ == '__main__':
    for pid in [a for a in sys.argv[1:] if not a.startswith('--')] or PROJECTS:
        d = build(pid)
        log(f'manifest {pid}: {len(d)} docs')
