"""One rule engine for text layers and page images.

Private config: $ESTIM_PRIVATE/redact.<pid>.json
  rules: [{match, replace, docs?, pages?}]      regex on line text; docs are fnmatch patterns
  dates: [{match, replace, docs?, pages?}]      same engine, applied after rules
  boxes: {docPattern: {"*"|"<page>": [entry]}}  manual paint boxes for raster/outlined content
         entry = [x,y,w,h] in % of the page, or {"r":[x,y,w,h]} / {"pt":[x0,y0,x1,y1]} with
         optional "text" (drawn in Arial), "fill" ("#rrggbb"), "bold", "align" ("l"|"c")
  rules with "cut": true delete the matched text by shifting the rest of the line's own pixels
  left (no redraw, so the original font is kept); replace must be "".
Personal fields are replaced by "" (painted to background, nothing drawn)."""
import re, difflib
from functools import lru_cache
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from common import deny, matches_doc, FONT_REG, FONT_BOLD


def _cut_spec(words, spans, hs, he):
    """Char range [hs,he) of a line -> (start, end) specs on word indexes: ('x0', i), ('x1', i),
    ('run', i, k) = start of the k-th ink run (glyph) of word i (negative k counts from the end),
    ('end', i) = end of the last ink run of word i. Resolved against the page image in _apply_cut."""
    def at(p, end):
        for i, (a, b) in enumerate(spans):
            if p == a: return ('x0', i)
            if a < p < b:
                k = p - a
                return ('run', i, k if k <= 2 else k - (b - a))
            if p == b:
                if end and i + 1 < len(words) and spans[i + 1][0] == b + 1 and hs <= a:
                    return ('x0', i + 1)  # whole words deleted: eat the following space
                return ('end', i) if end else ('x1', i)
        return ('x1', len(words) - 1)
    return [at(hs, False), at(he, True)]


class Redactor:
    def __init__(self, pid: str):
        cfg = deny(pid)
        self.pid = pid
        self.rules = []
        for r in cfg.get('rules', []) + cfg.get('dates', []):
            self.rules.append((re.compile(r['match']), r['replace'], r.get('docs'), r.get('pages')))
        self.cuts = [(re.compile(r['match']), r.get('docs'), r.get('pages')) for r in cfg.get('rules', []) if r.get('cut')]
        self.boxes = cfg.get('boxes', {})
        self.cfg = cfg

    def image_ops(self, doc: str, page: int, W: float, H: float, imgs: list):
        """Paint raster images that sit in the header/footer band (logos), plus every image on pages
        listed in cfg.paint_images {docPattern: [pages] | "*"}. cfg.keep_images lists docs to leave alone."""
        if any(matches_doc(p, doc) for p in self.cfg.get('keep_images', [])): return []
        allp = any(matches_doc(p, doc) and (v == '*' or page in v) for p, v in self.cfg.get('paint_images', {}).items())
        ops = []
        for x0, y0, x1, y1 in imgs:
            area = (x1 - x0) * (y1 - y0) / (W * H)
            band = y1 < 0.19 * H or y0 > 0.88 * H
            if allp or (band and area < 0.16):
                ops.append({'box': [x0, y0, x1, y1], 'text': '', 'manual': True, 'pad': 1.5})
        return ops

    def active(self, doc, page):
        return [(rx, rep) for rx, rep, docs, pages in self.rules
                if (docs is None or matches_doc(docs, doc)) and (pages is None or page in pages)]

    def text(self, s: str, doc: str, page: int | None = None) -> str:
        for rx, rep in self.active(doc, page):
            s = rx.sub(rep, s)
        return s

    def page(self, doc: str, page: int, pg: dict):
        """pg = {'w','h','lines':[[x0,y0,x1,y1,[[x0,y0,x1,y1,t],...]],...]} in pt (rotation applied).
        Returns (ops, lines) where ops are paint/draw operations in pt and lines are LinesFile rows."""
        act = self.active(doc, page)
        mono = any(matches_doc(p, doc) for p in self.cfg.get('mono', []))
        W, H = pg['w'], pg['h']
        ops, out = [], []
        allw = [w for l in pg['lines'] for w in l[4]]

        def right_clip(box):
            c = [w[0] for w in allw if w[0] > box[2] + 0.5 and w[1] < box[3] and w[3] > box[1]]
            return (min(c) - 2.0) if c else W * 0.985
        lab = self.cfg.get('logo_cell')
        if lab and matches_doc(lab['docs'], doc):
            for w in allw:
                if w[4] != lab['label']: continue
                h = w[3] - w[1]
                right = [v[0] for v in allw if v[0] > w[2] and v[1] < w[3] - 0.3 * h and v[3] > w[1] + 0.3 * h]
                x1 = min(right) - 1.0 if right else W * 0.99
                below = [v[1] for v in allw if v[1] > w[3] + 0.5 and v[0] < x1 and v[2] > w[0]]
                y1 = min(below) - 1.0 if below else min(w[3] + lab.get('cell_h', 9) * h, H * 0.995)
                if x1 > w[0] and y1 > w[3]:
                    ops.append({'box': [w[0] - 0.5, w[3] + 0.6, x1, y1], 'text': '', 'manual': True, 'pad': 0})
        for lx0, ly0, lx1, ly1, words in pg['lines']:
            s, spans, pos = '', [], 0
            for w in words:
                if s: s += ' '
                spans.append((len(s), len(s) + len(w[4])))
                s += w[4]
            hits, cuts = [], []
            for rx, docs, pages in self.cuts:
                if (docs is None or matches_doc(docs, doc)) and (pages is None or page in pages):
                    cuts += [(m.start(), m.end()) for m in rx.finditer(s) if m.end() > m.start()]
            for rx, rep in act:
                hits += [(m.start(), m.end()) for m in rx.finditer(s) if m.end() > m.start()
                         and not any(cs <= m.start() and m.end() <= ce for cs, ce in cuts)]
            if cuts:
                ops.append({'box': [lx0, ly0, lx1, ly1], 'text': '', 'manual': True, 'pad': 0,
                            'cut': [_cut_spec(words, spans, hs, he) for hs, he in sorted(cuts)],
                            'words': [w[:4] for w in words],
                            'orig': ' | '.join(s[a:b] for a, b in cuts)})
            new = s
            for rx, rep in act:
                new = rx.sub(rep, new)
            new = re.sub(r'\s{2,}', ' ', new).strip(' ,;/|')
            if hits:
                touched = [i for i, (a, b) in enumerate(spans) if any(a < he and hs < b for hs, he in hits)]
                groups, cur = [], []
                for i in touched:
                    if cur and i != cur[-1] + 1:
                        groups.append(cur); cur = []
                    cur.append(i)
                if cur: groups.append(cur)
                full = s
                for rx, r in act:
                    full = rx.sub(r, full)
                ops_ = difflib.SequenceMatcher(None, s, full, autojunk=False).get_opcodes()

                def mp(p, end):
                    c = []
                    for tag, i1, i2, j1, j2 in ops_:
                        if i1 <= p <= i2:
                            c.append(j1 + (p - i1) if tag == 'equal' else (j2 if end else j1))
                    return (max(c) if end else min(c)) if c else (len(full) if end else 0)
                for g in groups:
                    a, b = spans[g[0]][0], spans[g[-1]][1]
                    rep = full[mp(a, False):mp(b, True)]
                    rep = re.sub(r'\s{2,}', ' ', rep).strip(' ,;/|')
                    ws = [words[i] for i in g]
                    box = [min(w[0] for w in ws), min(w[1] for w in ws), max(w[2] for w in ws), max(w[3] for w in ws)]
                    clip = right_clip(box)
                    bh = box[3] - box[1]
                    ov = [w for w in allw if w[0] < box[2] and w[2] > box[0] and w not in ws]
                    lo = [w[1] for w in ov if box[1] + 0.5 * bh < w[1] < box[3] + 0.5 * bh]
                    hi = [w[3] for w in ov if box[1] - 0.5 * bh < w[3] < box[3] - 0.5 * bh]
                    ylim = [max(hi) + 0.3 if hi else None, min(lo) - 0.3 if lo else None]
                    if ylim[1] is not None: box[3] = min(box[3], max(box[1] + 0.6 * bh, ylim[1]))
                    if ylim[0] is not None: box[1] = max(box[1], min(box[3] - 0.6 * bh, ylim[0]))
                    ops.append({'box': box, 'text': rep, 'clip': clip, 'mono': mono, 'orig': s[a:b], 'ylim': ylim})
            if new:
                out.append([round(lx0 / W * 100, 2), round(ly0 / H * 100, 2), round((lx1 - lx0) / W * 100, 2),
                            round((ly1 - ly0) / H * 100, 2), new])
        return ops, out

    def manual(self, doc: str, page: int, W: float, H: float):
        ops = []
        for pat, pages in self.boxes.items():
            if not matches_doc(pat, doc): continue
            for key in ('*', str(page)):
                for e in pages.get(key, []):
                    if isinstance(e, list): e = {'r': e}
                    if 'r' in e:
                        x, y, w, h = e['r']
                        box = [x / 100 * W, y / 100 * H, (x + w) / 100 * W, (y + h) / 100 * H]
                    else:
                        box = list(e['pt'])
                    ops.append({'box': box, 'text': e.get('text', ''), 'fill': e.get('fill'), 'bold': e.get('bold'),
                                'align': e.get('align', 'l'), 'manual': True, 'pad': e.get('pad', 0), 'fs': e.get('fs', 0.7), 'blur': e.get('blur', False)})
        return ops


# ---------------------------------------------------------------- painting
MONO = '/System/Library/Fonts/Supplemental/Courier New.ttf'
MONO_BOLD = '/System/Library/Fonts/Supplemental/Courier New Bold.ttf'


@lru_cache(maxsize=128)
def font(size: int, bold: bool, mono: bool = False):
    f = (MONO_BOLD if bold else MONO) if mono else (FONT_BOLD if bold else FONT_REG)
    return ImageFont.truetype(f, max(4, size))


def _bg(img, x0, y0, x1, y1):
    W, H = img.size
    t = 3
    px = []
    for bx in ((x0 - t, y0 - t, x1 + t, y0), (x0 - t, y1, x1 + t, y1 + t), (x0 - t, y0, x0, y1), (x1, y0, x1 + t, y1)):
        bx = (max(0, bx[0]), max(0, bx[1]), min(W, bx[2]), min(H, bx[3]))
        if bx[2] > bx[0] and bx[3] > bx[1]:
            px += list(img.crop(bx).getdata())
    if not px: return (255, 255, 255)
    buckets = {}
    for p in px:
        k = (p[0] >> 4, p[1] >> 4, p[2] >> 4)
        buckets.setdefault(k, []).append(p)
    best = max(buckets.values(), key=len)
    n = len(best)
    return tuple(sum(p[i] for p in best) // n for i in range(3))


def _fg(img, x0, y0, x1, y1, bg):
    crop = img.crop((x0, y0, x1, y1))
    px = list(crop.getdata())
    if not px: return (0, 0, 0), False
    lum = lambda p: 0.3 * p[0] + 0.59 * p[1] + 0.11 * p[2]
    bl = lum(bg)
    dark = sorted(px, key=lum)
    k = max(1, len(dark) // 12)
    sel = dark[:k]
    fg = tuple(sum(p[i] for p in sel) // len(sel) for i in range(3))
    if abs(lum(fg) - bl) < 40:
        fg = (0, 0, 0) if bl > 128 else (255, 255, 255)
    mid = (lum(fg) + bl) / 2
    ink = sum(1 for p in px if (lum(p) < mid) == (lum(fg) < bl)) / len(px)
    return fg, ink


def _text_img(text, size, bold, color, mono=False):
    f = font(size, bold, mono)
    l, t, r, b = f.getbbox(text)
    asc, desc = f.getmetrics()
    im = Image.new('RGBA', (max(1, r + 2), asc + desc + 2), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((0, 0), text, font=f, fill=color + (255,))
    return im, asc


def _ink(img, x0, y0, x1, y1, bg, fg):
    """Rows holding ink inside the box: (top, bottom, ink ratio within those rows) in px, or None."""
    crop = img.crop((x0, y0, x1, y1)).convert('L')
    w, h = crop.size
    if w < 1 or h < 1: return None
    lb = 0.3 * bg[0] + 0.59 * bg[1] + 0.11 * bg[2]
    lf = 0.3 * fg[0] + 0.59 * fg[1] + 0.11 * fg[2]
    thr = (lb + lf) / 2
    dark = lf < lb
    m = crop.point(lambda v: 255 if ((v < thr) if dark else (v > thr)) else 0)
    bb = m.getbbox()
    if not bb: return None
    rows = m.crop((0, bb[1], w, bb[3]))
    hist = rows.histogram()
    ratio = hist[255] / max(1, rows.width * rows.height)
    return y0 + bb[1], y0 + bb[3], ratio


@lru_cache(maxsize=4096)
def _ref(text, mono):
    """Arial (or Courier) metrics of `text` at size 100: (ink top, ink bottom rel. baseline, ink ratio)."""
    f = font(100, False, mono)
    l, t, r, b = f.getbbox(text, anchor='ls')
    im = Image.new('L', (max(1, r - l), max(1, b - t)), 0)
    ImageDraw.Draw(im).text((-l, -t), text, font=f, fill=255, anchor='ls')
    return t, b, im.histogram()[255] / max(1, im.width * im.height)


def _lines_through(img, X0, Y0, X1, Y1, bg):
    """Rule lines that cross the paint rect (dark on both sides for 3 px): [(kind, pos, color)]."""
    W, H = img.size
    lb = 0.3 * bg[0] + 0.59 * bg[1] + 0.11 * bg[2]
    px = img.load()
    dark = lambda x, y: 0 <= x < W and 0 <= y < H and (lb - (0.3 * px[x, y][0] + 0.59 * px[x, y][1] + 0.11 * px[x, y][2])) > 90
    out = []
    for y in range(Y0, Y1):
        if all(dark(X0 - k, y) for k in (1, 2, 3)) and all(dark(X1 - 1 + k, y) for k in (1, 2, 3)):
            out.append(('h', y, px[X0 - 2, y]))
    for x in range(X0, X1):
        if all(dark(x, Y0 - k) for k in (1, 2, 3)) and all(dark(x, Y1 - 1 + k) for k in (1, 2, 3)):
            out.append(('v', x, px[x, Y0 - 2]))
    return out


def _runs(img, X0, Y0, X1, Y1, bg):
    """Column ink runs [(start,end)] inside a box."""
    px = img.load()
    ink = []
    for x in range(X0, X1):
        ink.append(any(sum(abs(a - b) for a, b in zip(px[x, y][:3], bg)) > 120 for y in range(Y0, Y1)))
    runs, st = [], None
    for i, v in enumerate(ink + [False]):
        if v and st is None: st = i
        if not v and st is not None: runs.append((X0 + st, X0 + i)); st = None
    return runs


def _apply_cut(img, op, sx, sy):
    x0, y0, x1, y1 = op['box']
    h = (y1 - y0) * sy
    Y0, Y1 = max(0, int(y0 * sy - 0.12 * h)), min(img.height, int(y1 * sy + 0.12 * h + 1))
    X1 = min(img.width, int(x1 * sx + 4))
    bg = _bg(img, int(x0 * sx), Y0, X1, Y1)

    # word extents from the image itself: cluster ink runs of the line by word gaps; fall back to
    # the text-layer boxes when the cluster count does not match the word count
    ws = op['words']
    runs = _runs(img, max(0, int(ws[0][0] * sx) - 2), int(y0 * sy), X1, int(y1 * sy) + 1, bg)
    gap = 0.18 * h
    cl = []
    for r in runs:
        if cl and r[0] - cl[-1][-1][1] < gap: cl[-1].append(r)
        else: cl.append([r])
    if len(cl) != len(ws):
        cl = [_runs(img, int(w[0] * sx) - 1, int(w[1] * sy), int(w[2] * sx) + 2, int(w[3] * sy) + 1, bg)
              or [(int(w[0] * sx), int(w[2] * sx))] for w in ws]

    def pos(spec):
        r = cl[spec[1]]
        if spec[0] == 'x0': return r[0][0] - 1
        if spec[0] == 'x1': return r[-1][1] + 1
        if spec[0] == 'end': return r[-1][1] + 1
        k = max(-len(r), min(len(r) - 1, spec[2]))
        return r[k][0] - 1
    cuts = sorted((pos(a), pos(b)) for a, b in op['cut'])
    if not cuts: return
    start = cuts[0][0]
    segs, cur = [], start
    for a, b in cuts:
        if a > cur: segs.append((cur, a))
        cur = max(cur, b)
    segs.append((cur, X1))
    pieces = [img.crop((a, Y0, b, Y1)) for a, b in segs if b > a]
    ImageDraw.Draw(img).rectangle([start, Y0, X1 - 1, Y1 - 1], fill=bg)
    x = start
    for p in pieces:
        img.paste(p, (x, Y0)); x += p.width


def apply_ops(img: Image.Image, ops: list, sx: float, sy: float | None = None):
    """Paint ops (pt coordinates) onto img rendered at sx px/pt."""
    sy = sy or sx
    W, H = img.size
    d = ImageDraw.Draw(img)
    orig = img.copy() if ops else img
    for op in ops:
        x0, y0, x1, y1 = op['box']
        bw, bh = (x1 - x0) * sx, (y1 - y0) * sy
        vertical = bh > 2.2 * bw and len(op.get('text') or 'xxx') >= 3 and not op.get('manual')
        pad = op.get('pad', 0) * sx
        padx = pady = pad
        if not op.get('manual'):
            pad = max(1.0, 0.14 * (bw if vertical else bh))
            padx, pady = (pad, 1.0) if vertical else (1.0, pad)
        X0, Y0 = max(0, int(x0 * sx - padx)), max(0, int(y0 * sy - pady))
        X1, Y1 = min(W, int(x1 * sx + padx + 0.999)), min(H, int(y1 * sy + pady + 0.999))
        yl = op.get('ylim') or [None, None]
        if yl[0] is not None: Y0 = max(Y0, min(int(y0 * sy), int(yl[0] * sy + 0.999)))
        if yl[1] is not None: Y1 = min(Y1, max(int(y1 * sy + 0.999), int(yl[1] * sy)))
        if X1 <= X0 or Y1 <= Y0: continue
        if op.get('cut'):
            _apply_cut(img, op, sx, sy)
            continue
        if op.get('blur'):
            reg = img.crop((X0, Y0, X1, Y1)).resize((max(1, (X1 - X0) // 24), max(1, (Y1 - Y0) // 24)), Image.BILINEAR)
            img.paste(reg.resize((X1 - X0, Y1 - Y0), Image.BILINEAR).filter(ImageFilter.GaussianBlur(6)), (X0, Y0))
            continue
        bg = tuple(int(op['fill'][i:i + 2], 16) for i in (1, 3, 5)) if op.get('fill') else _bg(img, X0, Y0, X1, Y1)
        fg, ink = _fg(img, int(x0 * sx), int(y0 * sy), int(x1 * sx) + 1, int(y1 * sy) + 1, bg)
        bold = ink > (0.17 if op.get('mono') else 0.27)
        fit = None
        if op.get('orig') and op.get('text') and not vertical and op['orig'].strip():
            ie = _ink(img, int(x0 * sx), int(y0 * sy), int(x1 * sx) + 1, int(y1 * sy) + 1, bg, fg)
            if ie and ie[1] - ie[0] >= 3:
                t, b, rr = _ref(op['orig'], op.get('mono', False))
                sz = 100 * (ie[1] - ie[0]) / max(1, b - t)
                sz = max(0.55 * 0.86 * bh, min(1.35 * 0.86 * bh, sz))
                fit = (sz, ie[1] - b * sz / 100)
                bold = ie[2] > 1.2 * rr
        if op.get('bold') is not None: bold = op['bold']
        rules = _lines_through(orig, X0, Y0, X1, Y1, bg)
        d.rectangle((X0, Y0, X1 - 1, Y1 - 1), fill=bg)
        for kind, pos, col in rules:
            d.line((X0, pos, X1 - 1, pos) if kind == 'h' else (pos, Y0, pos, Y1 - 1), fill=col)
        text = op.get('text') or ''
        if not text: continue
        th = bw if vertical else bh
        size = int(round(fit[0] if fit else th * 0.86))
        if op.get('manual'): size = int(round(bh * op.get('fs', 0.7)))
        avail = (bh if vertical else bw)
        if op.get('clip') is not None and not vertical:
            avail = max(avail, (op['clip'] - x0) * sx)
        timg, asc = _text_img(text, size, bold, fg, op.get('mono', False))
        if timg.width > avail:
            shrink = max(0.62, min(1.0, (avail / timg.width) ** 0.5))
            if shrink < 0.999:
                size = int(round(size * shrink))
                timg, asc = _text_img(text, size, bold, fg, op.get('mono', False))
            if timg.width > avail:
                timg = timg.resize((max(1, int(avail)), timg.height), Image.LANCZOS)
        if not vertical and timg.width > bw:
            # widen the painted area to cover the drawn text
            d.rectangle((X1 - 1, Y0, min(W, int(x0 * sx + timg.width + 1)), Y1 - 1), fill=bg)
        if vertical:
            timg = timg.rotate(90, expand=True)
            px_ = int(x0 * sx + (bw - timg.width) / 2)
            py_ = int(y1 * sy - timg.height) if timg.height <= bh else int(y0 * sy)
        else:
            baseline = fit[1] if fit else y0 * sy + bh * 0.80
            al = op.get('align', 'l')
            px_ = int(x0 * sx) if al == 'l' else int(x0 * sx + (bw - timg.width) / 2) if al == 'c' else int(x1 * sx - timg.width)
            py_ = int(baseline - asc)
        img.paste(timg, (px_, py_), timg)
    return img
