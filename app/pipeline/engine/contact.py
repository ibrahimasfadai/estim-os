"""Step 7: contact sheets for human review (written outside the repo).
   python -I pipeline/engine/contact.py [--out DIR]
1. masks-<pid>-NN.png: every masked region (from $ESTIM_PRIVATE/cache/ops) cropped with context
   from the published page image; red outline = painted region, caption = page and drawn text.
2. sym-serviceverkstad.png: E-63F-01-1100 Serviceverkstad from the max-level tiles with every
   symbol box (solid = Räknad, dashed = Förslag) in its legend colour.
3. plan-p6.png / plan-p8.png: Ekorren type plans with their text-layer lines drawn on top."""
import sys, os, json, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from common import PRIVATE, REPO, FONT_REG, FONT_BOLD

Image.MAX_IMAGE_PIXELS = None
OUT = Path('/private/tmp/claude-501/s/897359175604/scratchpad/review')
B = REPO / 'public' / 'b'
TW, TH, CAP = 380, 150, 30


def font(n, bold=False):
    return ImageFont.truetype(FONT_BOLD if bold else FONT_REG, n)


def clusters(ops):
    """Merge ops whose context boxes overlap into one crop."""
    boxes = []
    for o in ops:
        x, y, w, h = o[:4]
        cx, cy = max(2.5, w * 0.35), max(1.6, h * 2.5)
        boxes.append([x - cx, y - cy, x + w + cx, y + h + cy, [o]])
    merged = True
    while merged:
        merged = False
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                a, b = boxes[i], boxes[j]
                if a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]:
                    boxes[i] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]), a[4] + b[4]]
                    del boxes[j]; merged = True; break
            if merged: break
    return boxes


def mask_sheets():
    for pd in sorted((PRIVATE / 'cache' / 'ops').iterdir()):
        pid = pd.name
        tiles = []
        for f in sorted(pd.glob('*.json')):
            doc = f.stem
            data = json.loads(f.read_text())
            for pg in sorted(data, key=int):
                ops = data[pg]
                if not ops: continue
                img_p = B / pid / 'pages' / f'{doc}-{pg}.webp'
                if not img_p.exists(): continue
                im = Image.open(img_p).convert('RGB')
                W, H = im.size
                for x0, y0, x1, y1, group in clusters(ops):
                    X0, Y0 = max(0, int(x0 / 100 * W)), max(0, int(y0 / 100 * H))
                    X1, Y1 = min(W, int(x1 / 100 * W) + 1), min(H, int(y1 / 100 * H) + 1)
                    if X1 - X0 < 4 or Y1 - Y0 < 4: continue
                    c = im.crop((X0, Y0, X1, Y1))
                    d = ImageDraw.Draw(c)
                    for o in group:
                        bx, by = o[0] / 100 * W - X0, o[1] / 100 * H - Y0
                        d.rectangle([bx - 1, by - 1, bx + o[2] / 100 * W + 1, by + o[3] / 100 * H + 1], outline=(230, 30, 30), width=1)
                    k = min(TW / c.width, TH / c.height, 3.0)
                    c = c.resize((max(1, int(c.width * k)), max(1, int(c.height * k))), Image.LANCZOS)
                    drawn = ' · '.join(sorted({o[4] for o in group if o[4]}))[:70]
                    tiles.append((c, f'{doc} s.{pg}  ({len(group)})', drawn or '(painted to background)'))
        cols, rows = 5, 9
        per = cols * rows
        for s in range(0, len(tiles), per):
            chunk = tiles[s:s + per]
            G = Image.new('RGB', (cols * (TW + 8) + 8, math.ceil(len(chunk) / cols) * (TH + CAP + 8) + 8), (236, 236, 236))
            d = ImageDraw.Draw(G)
            for i, (c, cap, drawn) in enumerate(chunk):
                x, y = 8 + (i % cols) * (TW + 8), 8 + (i // cols) * (TH + CAP + 8)
                d.rectangle([x, y, x + TW, y + TH], fill='white')
                G.paste(c, (x + (TW - c.width) // 2, y + (TH - c.height) // 2))
                d.text((x, y + TH + 2), cap, fill=(40, 40, 40), font=font(12, True))
                d.text((x, y + TH + 16), drawn, fill=(90, 90, 90), font=font(11))
            G.save(OUT / f'masks-{pid}-{s // per + 1:02d}.png')
        print(f'{pid}: {len(tiles)} mask crops, {math.ceil(len(tiles) / per)} sheets')


def sym_sheet():
    doc = 'e-63f-01-1100'
    meta = (B / 'kolven' / 'tiles' / f'{doc}.dzi').read_text()
    import re
    W, H = int(re.search(r'Width="(\d+)"', meta).group(1)), int(re.search(r'Height="(\d+)"', meta).group(1))
    sym = json.loads((B / 'kolven' / 'sym' / f'{doc}.json').read_text())
    pre = next(p for p in sym['presets'] if p['id'] == 'serviceverkstad')
    rx, ry, rw, rh = pre['rect']
    X0, Y0, X1, Y1 = int(rx / 100 * W), int(ry / 100 * H), int((rx + rw) / 100 * W), int((ry + rh) / 100 * H)
    top = math.ceil(math.log2(max(W, H)))
    td = B / 'kolven' / 'tiles' / f'{doc}_files' / str(top)
    canvas = Image.new('RGB', (X1 - X0, Y1 - Y0), 'white')
    for c in range(X0 // 512, X1 // 512 + 1):
        for r in range(Y0 // 512, Y1 // 512 + 1):
            f = td / f'{c}_{r}.webp'
            if not f.exists(): continue
            t = Image.open(f).convert('RGB')
            canvas.paste(t, (c * 512 - (1 if c else 0) - X0, r * 512 - (1 if r else 0) - Y0))
    d = ImageDraw.Draw(canvas)
    n = {}
    for x, y, w, h, li, st in sym['boxes']:
        bx0, by0, bx1, by1 = x / 100 * W - X0, y / 100 * H - Y0, (x + w) / 100 * W - X0, (y + h) / 100 * H - Y0
        if bx1 < 0 or by1 < 0 or bx0 > canvas.width or by0 > canvas.height: continue
        lg = sym['legend'][li]
        col = tuple(int(lg.get('color', '#e01e1e')[i:i + 2], 16) for i in (1, 3, 5))
        n[lg['code']] = n.get(lg['code'], 0) + 1
        if st == 0:
            d.rectangle([bx0, by0, bx1, by1], outline=col, width=3)
        else:
            for (ax, ay, bx, by) in ((bx0, by0, bx1, by0), (bx1, by0, bx1, by1), (bx0, by1, bx1, by1), (bx0, by0, bx0, by1)):
                L = math.hypot(bx - ax, by - ay); k = int(L // 10) + 1
                for i in range(0, k, 2):
                    d.line([ax + (bx - ax) * i / k, ay + (by - ay) * i / k, ax + (bx - ax) * min(k, i + 1) / k, ay + (by - ay) * min(k, i + 1) / k], fill=col, width=3)
    k = min(1.0, 4200 / canvas.width)
    canvas = canvas.resize((int(canvas.width * k), int(canvas.height * k)), Image.LANCZOS)
    leg = Image.new('RGB', (canvas.width, 40 + 22 * math.ceil(len(n) / 4)), 'white')
    d = ImageDraw.Draw(leg)
    d.text((10, 8), f'E-63F-01-1100 · {pre["label"]} · {sum(n.values())} boxes (solid = Räknad, dashed = Förslag)', fill='black', font=font(20, True))
    for i, (code, cnt) in enumerate(sorted(n.items(), key=lambda kv: -kv[1])):
        lg = next(l for l in sym['legend'] if l['code'] == code)
        x, y = 10 + (i % 4) * (canvas.width // 4), 38 + (i // 4) * 22
        d.rectangle([x, y + 3, x + 14, y + 17], fill=lg.get('color', '#e01e1e'))
        d.text((x + 20, y), f'{code}  {cnt}  {lg["label"][:48]}', fill='black', font=font(15))
    G = Image.new('RGB', (canvas.width, canvas.height + leg.height), 'white')
    G.paste(leg, (0, 0)); G.paste(canvas, (0, leg.height))
    G.save(OUT / 'sym-serviceverkstad.png')
    print('sym-serviceverkstad:', sum(n.values()), 'boxes', n)


def plan_sheets():
    lines = json.loads((B / 'ekorren' / 'lines' / 'plan.json').read_text())
    for p in (6, 8):
        im = Image.open(B / 'ekorren' / 'pages' / f'plan-{p}.webp').convert('RGB')
        im = im.resize((im.width * 2, im.height * 2), Image.LANCZOS)
        W, H = im.size
        ov = Image.new('RGBA', im.size, (0, 0, 0, 0))
        d = ImageDraw.Draw(ov)
        for x, y, w, h, t in lines[p - 1]:
            X0, Y0, X1, Y1 = x / 100 * W, y / 100 * H, (x + w) / 100 * W, (y + h) / 100 * H
            d.rectangle([X0, Y0, X1, Y1], outline=(20, 110, 220, 255), fill=(20, 110, 220, 40), width=1)
            d.text((X0, Y1 + 1), t[:40], fill=(200, 20, 20, 255), font=font(11))
        Image.alpha_composite(im.convert('RGBA'), ov).convert('RGB').save(OUT / f'plan-p{p}.png')
        print(f'plan-p{p}: {len(lines[p - 1])} lines')


if __name__ == '__main__':
    a = sys.argv[1:]
    if '--out' in a: OUT = Path(a[a.index('--out') + 1])
    OUT.mkdir(parents=True, exist_ok=True)
    for f in OUT.glob('masks-*.png'): f.unlink()
    mask_sheets()
    sym_sheet()
    plan_sheets()
