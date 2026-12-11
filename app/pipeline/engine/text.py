"""Step 1: lines JSON for every relevant doc (and the A-set, cheap), anonymised and date-shifted.
   python -I pipeline/engine/text.py [kolven|ekorren|fageln ...] [--all] [--force]"""
import sys, os, json, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from concurrent.futures import ProcessPoolExecutor
from common import PROJECTS, registry, out_dir, write_json, is_pdf, log, WORKERS
from textlayer import words
from pdfpages import sizes
from redact import Redactor


def page_dicts(pid, doc):
    """Text layer per page with the rotated page size."""
    pages = words(pid, doc)
    sz = sizes(pid, doc)
    for pg, (w, h) in zip(pages, sz):
        pg['w'], pg['h'] = w, h
    return pages


# Contact labels whose values were removed by redaction carry nothing; drop them from the text layer.
ORPHAN = re.compile(r'^\s*(postadress|besöksadress|tel|telefon|e-post|epost|mobil|email|hemsida|växel|fax)\s*:?\s*$', re.I)


def lines_for(pid, doc):
    R = Redactor(pid)
    out = []
    for i, pg in enumerate(page_dicts(pid, doc)):
        _, lines = R.page(doc, i + 1, pg)
        out.append([l for l in lines if not ORPHAN.match(l[4])])
    return out


def job(a):
    pid, doc, force = a
    f = out_dir(pid, 'lines') / f'{doc}.json'
    if f.exists() and not force: return doc, 'skip'
    if pid == 'fageln' and doc == 'besk':
        import fageln
        write_json(f, fageln.besk_lines())
        return doc, 'ok'
    if pid == 'ekorren' and doc == 'e301':
        write_json(f, [[] for _ in sizes(pid, doc)])  # raster scan: no text layer
        return doc, 'ok'
    write_json(f, lines_for(pid, doc))
    return doc, 'ok'


def main(pids, all_docs=False, force=False):
    jobs = []
    for pid in pids:
        for d in registry(pid)['docs']:
            if d['view'] == 'table': continue
            if not d['relevant'] and not all_docs: continue
            if not is_pdf(d) and not (pid == 'fageln' and d['id'] == 'besk'): continue
            jobs.append((pid, d['id'], force))
    with ProcessPoolExecutor(WORKERS) as ex:
        for doc, st in ex.map(job, jobs):
            pass
    log(f'lines: {len(jobs)} docs')


if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    main(args or PROJECTS, '--all' in sys.argv, '--force' in sys.argv)
