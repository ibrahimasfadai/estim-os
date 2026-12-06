"""Step 3b: Deep Zoom tiles for the Kolven E sheets (view 'deepzoom').
   python -I pipeline/engine/tiles.py [--docs a,b] [--force]
Each sheet is rendered once at 200 dpi (A0+ 5669x2384 pt -> 15747x6622 px), masked, then cut into a DZI
pyramid (TileSize 512, Overlap 1, webp q70). The same master gives pages/<doc>-1.webp (2400 px) and the thumb."""
import sys, os, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from concurrent.futures import ProcessPoolExecutor
from PIL import Image
from common import registry, out_dir, log
from pdfpages import sizes
from render import masked_page, save_page
from text import page_dicts

Image.MAX_IMAGE_PIXELS = None
PID = 'kolven'
DPI = 200
TILE, OVERLAP, Q = 512, 1, 70


def write_dzi(img, doc):
    root = out_dir(PID, 'tiles')
    files = root / f'{doc}_files'
    W, H = img.size
    maxl = math.ceil(math.log2(max(W, H)))
    level_img = img
    n = 0
    for lvl in range(maxl, -1, -1):
        d = files / str(lvl)
        d.mkdir(parents=True, exist_ok=True)
        w, h = level_img.size
        for c in range(math.ceil(w / TILE)):
            for r in range(math.ceil(h / TILE)):
                x0 = max(0, c * TILE - OVERLAP); y0 = max(0, r * TILE - OVERLAP)
                x1 = min(w, (c + 1) * TILE + OVERLAP); y1 = min(h, (r + 1) * TILE + OVERLAP)
                level_img.crop((x0, y0, x1, y1)).save(d / f'{c}_{r}.webp', 'WEBP', quality=Q, method=4)
                n += 1
        if lvl:
            level_img = level_img.resize((max(1, math.ceil(w / 2)), max(1, math.ceil(h / 2))), Image.LANCZOS)
    (root / f'{doc}.dzi').write_text(
        f'<?xml version="1.0" encoding="UTF-8"?><Image xmlns="http://schemas.microsoft.com/deepzoom/2008" '
        f'Format="webp" Overlap="{OVERLAP}" TileSize="{TILE}"><Size Height="{H}" Width="{W}"/></Image>')
    return n


def job(a):
    doc, force = a
    if (out_dir(PID, 'tiles') / f'{doc}.dzi').exists() and not force:
        return doc, 0
    w, h = sizes(PID, doc)[0]
    img, _ = masked_page(PID, doc, 1, DPI / 72, page_dicts(PID, doc))
    save_page(PID, doc, 1, img, 2400, 78)
    n = write_dzi(img, doc)
    return doc, n


def main(docs=None, force=False):
    order = ['e-63f-01-1100', 'e-63-01-1100']
    all_ = [d['id'] for d in registry(PID)['docs'] if d['view'] == 'deepzoom']
    jobs = [d for d in order if d in all_] + [d for d in all_ if d not in order]
    if docs: jobs = [d for d in jobs if d in docs]
    with ProcessPoolExecutor(4) as ex:
        for doc, n in ex.map(job, [(d, force) for d in jobs]):
            log(f'tiles {doc}: {n}')


if __name__ == '__main__':
    docs = sys.argv[sys.argv.index('--docs') + 1].split(',') if '--docs' in sys.argv else None
    main(docs, '--force' in sys.argv)
