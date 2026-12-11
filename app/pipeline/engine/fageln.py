"""Fågeln specifics. The docx has no renderer here, so its two pages come from the prototype's page
images (same layout the prototype's krav boxes were measured on) with the prototype's line data."""
import sys, os, json, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pathlib import Path
from PIL import Image, ImageFont
from common import REPO, FONT_REG
from redact import Redactor

PROTO = REPO / 'docs' / 'prototype' / 'Main.dc.html'
ASSETS = Path('/Users/ibrahimasfadai/Downloads/estim Anbud – Dashboard-project/assets')
BESK_IMG = ['447d4523a65d4d62f29ed9d6e8e39e84.jpg', '042357c3283d528eeee6ee325c846eeb.jpg']
IMG_W, IMG_H = 1241, 1754


def proto_data():
    for line in PROTO.read_text().split('\n'):
        if '"docs":[{"id":"besk"' in line:
            s = line[line.index('{'):line.rstrip().rindex('}') + 1]
            return json.loads(s)
    raise RuntimeError('Fågeln dataset not found in prototype')


def besk_page_dicts():
    """Prototype lines (%), with word boxes estimated from Arial advance widths, in image px."""
    f = ImageFont.truetype(FONT_REG, 40)
    pages = []
    for pl in proto_data()['lines']['besk']:
        lines = []
        for x, y, w, h, t in pl:
            X0, Y0, X1, Y1 = x / 100 * IMG_W, y / 100 * IMG_H, (x + w) / 100 * IMG_W, (y + h) / 100 * IMG_H
            toks = t.split(' ')
            total = f.getlength(t) or 1
            words, cx = [], 0
            for i, tk in enumerate(toks):
                a = f.getlength(' '.join(toks[:i]) + (' ' if i else ''))
                b = a + f.getlength(tk)
                words.append([X0 + a / total * (X1 - X0), Y0, X0 + b / total * (X1 - X0), Y1, tk])
            lines.append([X0, Y0, X1, Y1, words])
        pages.append({'w': IMG_W, 'h': IMG_H, 'lines': lines})
    return pages


def besk_lines():
    R = Redactor('fageln')
    return [R.page('besk', i + 1, pg)[1] for i, pg in enumerate(besk_page_dicts())]


def besk_image(page: int):
    """Masked page image (PIL) for docx page `page` (1-based)."""
    from redact import apply_ops
    R = Redactor('fageln')
    pg = besk_page_dicts()[page - 1]
    img = Image.open(ASSETS / BESK_IMG[page - 1]).convert('RGB')
    ops, _ = R.page('besk', page, pg)
    ops += R.manual('besk', page, IMG_W, IMG_H)
    from render import record_ops
    record_ops('fageln', 'besk', page, ops, IMG_W, IMG_H)
    return apply_ops(img, ops, 1.0)
