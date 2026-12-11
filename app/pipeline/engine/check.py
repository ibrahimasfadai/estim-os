"""Scans generated text (lines, sym, tables, manifest, gen/files.json) for deny-list terms from
$ESTIM_PRIVATE/terms.json. Exit 1 on any hit. Does not print the term itself in the repo."""
import sys, os, json, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import REPO, PRIVATE, PROJECTS

def main():
    cfg = json.loads((PRIVATE / 'terms.json').read_text())
    pats = [re.compile(re.escape(t)) for t in cfg['terms']] + [re.compile(r) for r in cfg['regex']]
    files = []
    for pid in PROJECTS:
        files += list((REPO / 'public' / 'b' / pid).rglob('*.json'))
        files += list((REPO / 'src' / 'projects' / pid / 'gen').rglob('*.json'))
    files += list((REPO / 'public' / 'b').rglob('*.dzi'))
    hits = 0
    for f in files:
        t = f.read_text()
        for p in pats:
            for m in p.finditer(t):
                hits += 1
                if hits <= 60:
                    print(f'{f.relative_to(REPO)}: ...{t[max(0, m.start() - 40):m.end() + 40]!r}...')
    print(f'{len(files)} files scanned, {hits} hits')
    return 1 if hits else 0

if __name__ == '__main__':
    sys.exit(main())
