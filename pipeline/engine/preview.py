"""Quick grid of generated page images for visual review.
   python -I preview.py out.png kolven:af:1,2,3 ekorren:el:1 ... [--w 600] [--crop x0,y0,x1,y1 (fractions)]"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image, ImageDraw
from common import out_dir

def grid(out, specs, w=600, cols=3, crop=None):
    ims = []
    for s in specs:
        pid, doc, pages = s.split(':')
        for p in pages.split(','):
            im = Image.open(out_dir(pid, 'pages') / f'{doc}-{p}.webp').convert('RGB')
            if crop:
                x0, y0, x1, y1 = crop
                im = im.crop((int(x0 * im.width), int(y0 * im.height), int(x1 * im.width), int(y1 * im.height)))
            im = im.resize((w, round(im.height * w / im.width)), Image.LANCZOS)
            ImageDraw.Draw(im).text((4, 4), f'{pid}/{doc}-{p}', fill=(255, 0, 0))
            ims.append(im)
    rows = [ims[i:i + cols] for i in range(0, len(ims), cols)]
    H = sum(max(i.height for i in r) for r in rows)
    G = Image.new('RGB', (w * cols + 4 * cols, H + 4 * len(rows)), (120, 120, 120))
    y = 0
    for r in rows:
        for k, im in enumerate(r):
            G.paste(im, (k * (w + 4), y))
        y += max(i.height for i in r) + 4
    G.save(out)

if __name__ == '__main__':
    a = sys.argv[1:]
    w = int(a[a.index('--w') + 1]) if '--w' in a else 600
    cols = int(a[a.index('--cols') + 1]) if '--cols' in a else 3
    crop = tuple(float(v) for v in a[a.index('--crop') + 1].split(',')) if '--crop' in a else None
    specs = [x for i, x in enumerate(a[1:]) if not x.startswith('--') and (i == 0 or not a[i].startswith('--'))]
    grid(a[0], specs, w, cols, crop)
