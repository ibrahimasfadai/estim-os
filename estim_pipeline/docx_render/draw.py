"""The Pillow backend: a display-list page as a white RGB image 1400 px wide. Pixel x is x_emu * 1400 / w_emu, one
float division of integers; each glyph is drawn alone at its fractional position (FreeType through
ImageFont.Layout.BASIC, grayscale anti-aliasing); fills and rules snap to whole pixels. The page is never resampled."""
from __future__ import annotations

import io
from functools import lru_cache
from typing import Optional, Tuple

from PIL import Image, ImageDraw, ImageFont

from estim_pipeline.docx_render.layout import Fill, Glyph, Page, Picture, Rule

PX = 1400
WHITE = (255, 255, 255)
FRAME, FRAME_EDGE = (235, 235, 235), (160, 160, 160)
RASTER = (b"\x89PNG", b"\xff\xd8", b"GIF8", b"BM")     # PNG, JPEG, GIF, BMP: decoded; any other picture is a frame
_LAYER = {Fill: 0, Picture: 1, Glyph: 2, Rule: 3}


@lru_cache(maxsize=256)
def _font(path: str, px: float) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(path, px, layout_engine=ImageFont.Layout.BASIC)


def _raster(blob: Optional[bytes], w: int, h: int) -> Optional[Image.Image]:
    """The picture decoded and resized (BILINEAR) to w x h, on white; None when it is not a raster Pillow decodes."""
    if not blob or not blob.startswith(RASTER):
        return None
    try:
        img = Image.open(io.BytesIO(blob))
        img.load()
    except Exception:
        return None
    rgba = img.convert("RGBA").resize((w, h), Image.Resampling.BILINEAR)
    out = Image.new("RGB", (w, h), WHITE)
    out.paste(rgba, (0, 0), rgba)
    return out


def size_px(w_emu: int, h_emu: int) -> Tuple[int, int]:
    return PX, (PX * h_emu + w_emu // 2) // w_emu


def draw(page: Page) -> Image.Image:
    img = Image.new("RGB", size_px(page.w, page.h), WHITE)
    d = ImageDraw.Draw(img)
    d.fontmode = "L"
    w = page.w

    def px(v: int) -> float:
        return v * PX / w

    for it in sorted(page.items, key=lambda it: _LAYER[type(it)]):
        if isinstance(it, Glyph):
            if not it.ch.isspace():
                d.text((px(it.x), px(it.baseline)), it.ch, font=_font(it.font, px(it.size)), fill=it.colour,
                       anchor="ls")
            continue
        x0, y0 = round(px(it.x)), round(px(it.y))
        x1, y1 = max(round(px(it.x + it.w)), x0 + 1), max(round(px(it.y + it.h)), y0 + 1)
        if isinstance(it, Picture):
            pic = _raster(it.blob, x1 - x0, y1 - y0)
            if pic is not None:
                img.paste(pic, (x0, y0))
            else:
                d.rectangle((x0, y0, x1 - 1, y1 - 1), fill=FRAME, outline=FRAME_EDGE)
        else:
            d.rectangle((x0, y0, x1 - 1, y1 - 1), fill=it.colour)
    return img
