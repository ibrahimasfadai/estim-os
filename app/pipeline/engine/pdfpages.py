"""Page geometry (rotation applied) and rendering via pypdfium2. pdftotext reports coordinates in the
rotated frame, so text-layer pages get their w/h from here."""
import json
from functools import lru_cache
import pypdfium2 as pdfium
from common import PRIVATE, src_path, doc_entry


@lru_cache(maxsize=None)
def sizes(pid: str, doc: str) -> list[tuple[float, float]]:
    pdf = pdfium.PdfDocument(str(src_path(pid, doc_entry(pid, doc))))
    out = [tuple(round(v, 2) for v in pdf[i].get_size()) for i in range(len(pdf))]
    pdf.close()
    return out


def _rgba(o, fn):
    import ctypes
    v = [ctypes.c_uint() for _ in range(4)]
    fn(o.raw, *v)
    return tuple(x.value for x in v)


def scrub(p, regions):
    """Delete vector artwork (a painted logo) inside regions [x0,y0,x1,y1] (PDF pt, bottom-up):
    every grey/black object lying fully inside goes. Vertical hatch lines (facade cladding) that the
    artwork interrupted are redrawn across the gap with the stroke of the line they continue."""
    import ctypes
    import pypdfium2.raw as raw
    objs = [(o, o.get_bounds()) for o in p.get_objects(max_depth=1)]
    M = 2.0
    inside = lambda bd, R: bd[0] >= R[0] - M and bd[2] <= R[2] + M and bd[1] >= R[1] - M and bd[3] <= R[3] + M
    vert = lambda o, bd: o.type == 2 and bd[2] - bd[0] < 0.8 and bd[3] - bd[1] > 0.5
    gone = set()
    for R in regions:
        # hatch columns: x of vertical lines that leave the region (they continue the facade pattern)
        def sig(o, bd):
            w = ctypes.c_float(); raw.FPDFPageObj_GetStrokeWidth(o.raw, w)
            return (round((bd[0] + bd[2]) / 2, 2), round(w.value, 3), _rgba(o, raw.FPDFPageObj_GetStrokeColor))
        grid = {sig(o, bd) for o, bd in objs if vert(o, bd) and R[0] <= bd[0] <= R[2]
                and not inside(bd, R) and bd[1] < R[3] + 40 and bd[3] > R[1] - 40}
        for i, (o, bd) in enumerate(objs):
            if i in gone or not inside(bd, R): continue
            if vert(o, bd):
                x, w, c = sig(o, bd)
                if any(abs(x - g[0]) <= 0.02 and w == g[1] and c == g[2] for g in grid): continue
            c = _rgba(o, raw.FPDFPageObj_GetStrokeColor) if o.type == 2 else (0, 0, 0, 255)
            if c[0] == c[1] == c[2]:
                gone.add(i)
    for i in sorted(gone, reverse=True):
        p.remove_obj(objs[i][0])
    keep = [(o, bd) for i, (o, bd) in enumerate(objs) if i not in gone]
    for x0, y0, x1, y1 in regions:
        cols = {}
        for o, (l, b, r, t) in keep:
            if o.type == 2 and r - l < 0.8 and t - b > 0.5 and x0 <= l <= x1:
                cols.setdefault(round((l + r) / 2, 1), []).append((b, t, o))
        for x, segs in cols.items():
            segs.sort(key=lambda s: s[0])
            for lo, hi in zip(segs, segs[1:]):
                if not (y0 - 3 <= lo[1] <= y1 + 3 and y0 - 3 <= hi[0] <= y1 + 3 and hi[0] - lo[1] > 0.3): continue
                c = _rgba(lo[2], raw.FPDFPageObj_GetStrokeColor)
                w = ctypes.c_float(); raw.FPDFPageObj_GetStrokeWidth(lo[2].raw, w)
                path = raw.FPDFPageObj_CreateNewPath(x, lo[1])
                raw.FPDFPath_LineTo(path, x, hi[0])
                raw.FPDFPageObj_SetStrokeColor(path, *c)
                raw.FPDFPageObj_SetStrokeWidth(path, w.value)
                raw.FPDFPath_SetDrawMode(path, 0, 1)
                raw.FPDFPage_InsertObject(p.raw, path)
    p.gen_content()


def render(pid: str, doc: str, page: int, scale: float):
    """page is 1-based; returns an RGB PIL image at scale px/pt."""
    pdf = pdfium.PdfDocument(str(src_path(pid, doc_entry(pid, doc))))
    p = pdf[page - 1]
    from common import deny
    reg = deny(pid).get('scrub_paths', {}).get(doc, {}).get(str(page))
    if reg: scrub(p, reg)
    img = p.render(scale=scale, fill_color=(255, 255, 255, 255)).to_pil().convert('RGB')
    p.close(); pdf.close()
    return img


def image_boxes(pid: str, doc: str, page: int) -> list[list[float]]:
    """Bounding boxes [x0,y0,x1,y1] (pt, top-left origin, rotation 0 pages only) of raster images on a page."""
    import pypdfium2.raw as raw
    pdf = pdfium.PdfDocument(str(src_path(pid, doc_entry(pid, doc))))
    p = pdf[page - 1]
    W, H = p.get_size()
    out = []
    if p.get_rotation() == 0:
        for o in p.get_objects(filter=(raw.FPDF_PAGEOBJ_IMAGE,), max_depth=4):
            l, b, r, t = o.get_bounds()
            out.append([round(l, 1), round(H - t, 1), round(r, 1), round(H - b, 1)])
    p.close(); pdf.close()
    return out
