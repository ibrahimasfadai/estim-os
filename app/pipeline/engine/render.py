"""Step 2/4: masked page images + thumbnails.
   python -I pipeline/engine/render.py [pids] [--docs a,b] [--all] [--force]
Relevant docs: 1400 px wide, webp q78. Non-relevant (Kolven A-set): 1240 px, q70. Thumbs 180 px.
Rendered at 2x and downsampled after masking so drawn replacements stay crisp.
Deepzoom docs are handled by tiles.py (their page image comes from the 200 dpi master)."""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from concurrent.futures import ProcessPoolExecutor
from PIL import Image
from common import PROJECTS, registry, out_dir, is_pdf, log, WORKERS
from pdfpages import sizes, render, image_boxes
from redact import Redactor, apply_ops
from text import page_dicts

THUMB_W = 180


def save_page(pid, doc, n, img, width, q):
    h = round(img.height * width / img.width)
    page = img.resize((width, h), Image.LANCZOS) if img.width != width else img
    page.save(out_dir(pid, 'pages') / f'{doc}-{n}.webp', 'WEBP', quality=q, method=5)
    th = page.resize((THUMB_W, round(page.height * THUMB_W / page.width)), Image.LANCZOS)
    th.save(out_dir(pid, 'thumbs') / f'{doc}-{n}.webp', 'WEBP', quality=70, method=5)


def masked_page(pid, doc, n, scale, pages=None):
    """Render page n (1-based) at scale px/pt with all masks applied."""
    R = Redactor(pid)
    img = render(pid, doc, n, scale)
    w, h = sizes(pid, doc)[n - 1]
    ops = []
    if pages is not None:
        ops, _ = R.page(doc, n, pages[n - 1])
    ops += R.manual(doc, n, w, h)
    ops += R.image_ops(doc, n, w, h, image_boxes(pid, doc, n))
    sx, sy = img.width / w, img.height / h
    record_ops(pid, doc, n, ops, w, h)
    return apply_ops(img, ops, sx, sy), ops


def record_ops(pid, doc, n, ops, w, h):
    """Mask log for contact sheets (private: holds the original strings)."""
    import json
    from common import PRIVATE
    d = PRIVATE / 'cache' / 'ops' / pid
    d.mkdir(parents=True, exist_ok=True)
    f = d / f'{doc}.json'
    data = json.loads(f.read_text()) if f.exists() else {}
    data[str(n)] = [[round(o['box'][0] / w * 100, 3), round(o['box'][1] / h * 100, 3), round((o['box'][2] - o['box'][0]) / w * 100, 3),
                     round((o['box'][3] - o['box'][1]) / h * 100, 3), o.get('text') or '', o.get('orig', '')] for o in ops]
    f.write_text(json.dumps(data, ensure_ascii=False))


def job(a):
    pid, doc, relevant, force = a
    width, q = (1400, 78) if relevant else (1240, 70)
    if pid == 'fageln' and doc == 'besk':
        import fageln
        for n in (1, 2):
            if force or not (out_dir(pid, 'pages') / f'{doc}-{n}.webp').exists():
                save_page(pid, doc, n, fageln.besk_image(n), 1241, q)
        return doc, 2
    sz = sizes(pid, doc)
    todo = [n for n in range(1, len(sz) + 1) if force or not (out_dir(pid, 'pages') / f'{doc}-{n}.webp').exists()]
    if not todo: return doc, 0
    pages = page_dicts(pid, doc)
    for n in todo:
        w, h = sz[n - 1]
        scale = min(2 * width / w, 6000 / max(w, h) if max(w, h) > 3000 else 99)
        img, _ = masked_page(pid, doc, n, scale, pages)
        save_page(pid, doc, n, img, width, q)
    return doc, len(todo)


def main(pids, docs=None, all_docs=False, force=False):
    jobs = []
    for pid in pids:
        for d in registry(pid)['docs']:
            if d['view'] in ('table', 'deepzoom'): continue
            if docs and d['id'] not in docs: continue
            if not d['relevant'] and not all_docs and not docs: continue
            if not is_pdf(d) and not (pid == 'fageln' and d['id'] == 'besk'): continue
            jobs.append((pid, d['id'], d['relevant'], force))
    # big docs first so the pool stays busy
    jobs.sort(key=lambda j: -(registry(j[0]) and next(x for x in registry(j[0])['docs'] if x['id'] == j[1])['pages'] or 1))
    n = 0
    with ProcessPoolExecutor(WORKERS) as ex:
        for doc, k in ex.map(job, jobs):
            n += k
    log(f'render: {len(jobs)} docs, {n} pages written')


if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    docs = None
    if '--docs' in sys.argv:
        docs = sys.argv[sys.argv.index('--docs') + 1].split(',')
        args = [a for a in args if a != sys.argv[sys.argv.index('--docs') + 1]]
    main(args or PROJECTS, docs, '--all' in sys.argv, '--force' in sys.argv)
