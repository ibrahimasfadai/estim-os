"""The bespoke DOCX page renderer: our own layout engine over the DOCX XML, in integer EMU, drawn by Pillow from the
bundled fonts; no Chromium, LibreOffice, PDF or HTML in between. Boxes come from the layout, so they land exactly on
the cited offsets.

render(docx, doc, redact, strict) walks the file into the IR, checks the walk against the run's page texts (the
parity gate), sets every drawn character from those texts with the masked and redacted positions blank (and, in
strict mode, every digit outside the extraction), then lays out and draws. It raises Fallback when a gate fails; the
caller keeps its own pages then. RENDERER_VERSION names everything the output depends on."""
from __future__ import annotations

import hashlib
import io
from importlib import metadata
from typing import Any, Dict, List, Optional, Sequence, Tuple

import docx
import PIL
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from lxml import etree
from PIL import Image, features

from estim_pipeline.docx_render import fonts as FT
from estim_pipeline.docx_render.draw import draw
from estim_pipeline.docx_render.layout import Glyph, Layout, Page
from estim_pipeline.docx_render.offsets import OffsetMap, compose
from estim_pipeline.docx_render.ooxml import EP
from estim_pipeline.docx_render.styles import Styles
from estim_pipeline.docx_render.walk import Atom, Fallback, Walker, assign, clean, gate, trace
from estim_pipeline.docx_render.document import SourceDocument

CODE_VERSION = "1"        # raise with any change to what the renderer draws, boxes or maps
RENDERER_VERSION = hashlib.sha256("|".join([
    CODE_VERSION, FT.version_inputs(), PIL.__version__, features.version("freetype2") or "",
    features.version("webp") or "", metadata.version("python-docx")]).encode()).hexdigest()

class Pages(Sequence):
    """[(w_emu, h_emu, PIL image)], each page drawn when it is asked for."""

    def __init__(self, pages: List[Page]):
        self._pages = pages

    def __len__(self) -> int:
        return len(self._pages)

    def __getitem__(self, k: Any) -> Tuple[int, int, Image.Image]:
        p = self._pages[k]
        return p.w, p.h, draw(p)


class Rendered:
    def __init__(self, pages: List[Page], omap: OffsetMap, read: List[bool], blanked: int, app_pages: Optional[int]):
        self.pages = Pages(pages)
        self.read = read                  # per page: it holds a non-white extraction character
        self.blanked = blanked            # atoms drawn blank (masked or redacted)
        self.app_pages = app_pages        # docProps/app.xml Pages, a statistic only
        self.version = RENDERER_VERSION
        self._map = omap

    @property
    def text(self) -> str:
        """doc.text with the redacted offsets as spaces: the text lines() shows."""
        return self._map.text

    def page_of(self, offset: int) -> int:
        """The 1-based rendered page of a doc.text offset."""
        return self._map.page[offset] + 1

    def boxes(self, a: int, b: int) -> Dict[int, List[List[float]]]:
        return self._map.boxes(a, b)

    def lines(self) -> List[List[List[Any]]]:
        return self._map.lines()

    def offset_map(self) -> bytes:
        return self._map.blob()


def _app_pages(d: Any) -> Optional[int]:
    for rel in d.part.package.rels.values():
        if not rel.is_external and rel.reltype == RT.EXTENDED_PROPERTIES:
            el = next(etree.fromstring(rel.target_part.blob).iter(EP.PAGES), None)
            return int(el.text) if el is not None and (el.text or "").isdigit() else None
    return None


def _check(pages: List[Page], atoms: List[Atom], strict: bool) -> None:
    """Redaction step 7: no glyph is a digit of a blanked atom, or in strict mode of text outside the extraction. And
    every glyph has a size, so drawing a page cannot fail."""
    for p in pages:
        for it in p.items:
            if isinstance(it, Glyph) and it.size <= 0:
                raise Fallback("a glyph has no size")
            if isinstance(it, Glyph) and it.ch.isdigit():
                a = atoms[it.atom]
                if a.blank or (strict and a.src is None):
                    raise Fallback("a blanked digit reached the display list")


def render(raw: bytes, doc: SourceDocument, redact: Sequence[Tuple[int, int]] = (), strict: bool = False) -> Rendered:
    """The document's pages. `doc` is the run's SourceDocument of this file (its page_texts are pages_final's),
    `redact` doc.text ranges to draw blank, `strict` whether the run had an eval mask."""
    d = docx.Document(io.BytesIO(raw))
    walker = Walker()
    sections = walker.body(d.element.body)
    raw_traces = trace(d, walker.by_run, raw)
    traces = [clean(t) for t in raw_traces]
    blanks = gate(traces, doc.page_texts)
    ids = compose(doc, traces)
    redacted = [ids[o] for a, b in redact for o in range(max(a, 0), min(b, len(ids))) if ids[o] >= 0]
    assign(walker.atoms, raw_traces, traces, doc.page_texts, blanks, redacted, strict)
    styles = Styles(d)
    pictures = d.part.related_parts
    pg = Layout(styles, FT.Fonts(styles.classes), lambda rid: pictures[rid].blob if rid in pictures else None,
                any(a.blank for a in walker.atoms)).run(sections)
    _check(pg.pages, walker.atoms, strict)
    omap = OffsetMap(doc, ids, walker.atoms, pg.place, pg.lines, [(p.w, p.h) for p in pg.pages], redact)
    read = [False] * len(pg.pages)
    for aid, (page, _, _, _) in pg.place.items():
        a = walker.atoms[aid]
        if a.src is not None and a.draw_ch.strip():
            read[page] = True
    return Rendered(pg.pages, omap, read, sum(a.blank for a in walker.atoms), _app_pages(d))
