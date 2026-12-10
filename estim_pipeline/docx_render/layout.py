"""Layout in integer EMU: lines, paragraphs, tables as plain grids from tblGrid, sections and pagination. It writes
the display list (Glyph, Line, Fill, Rule per page) and each atom's place (page, line, x0, x1).

Text: advance widths only (no kerning, ligatures, shaping or hyphenation); a line breaks after a space, a hard hyphen
or an en dash, at a soft hyphen (which then draws a hyphen) and at a zero-width space, never at a no-break space or a
w:noBreakHyphen; a word longer than the line breaks at a character. A glyph advance is adv_fu * size // upem, rounded
once. A single line is winAscent + winDescent; extra line spacing goes above the text."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

from estim_pipeline.docx_render import styles as S
from estim_pipeline.docx_render.fonts import Face, Fonts
from estim_pipeline.docx_render.ooxml import A, ST, W, WP
from estim_pipeline.docx_render.walk import SOFT_HYPHEN, Atom, Fallback, Para, Section, Table

RGB = Tuple[int, int, int]
CHAR, SPACE, TAB, NEWLINE, BREAK, SOFT, ZERO, PICTURE = range(8)
BREAK_AFTER = "-–"                     # a line may break after these (and after a space)
ZERO_WIDTH = "​﻿⁠"
CELL_MARGIN = 108 * S.TWIP                  # Word's default left and right cell margin
RULE = 6350                                 # a grid line: half a point


@dataclass(frozen=True)
class Glyph:
    atom: int
    ch: str
    font: str                               # the face's path
    size: int                               # em size, EMU
    x: int
    baseline: int
    advance: int
    colour: RGB


@dataclass(frozen=True)
class Line:
    id: int
    page: int
    x0: int
    top: int
    height: int
    ascent: int


@dataclass(frozen=True)
class Fill:
    x: int
    y: int
    w: int
    h: int
    colour: RGB


@dataclass(frozen=True)
class Rule:
    x: int
    y: int
    w: int
    h: int
    colour: RGB


@dataclass(frozen=True)
class Picture:
    x: int
    y: int
    w: int
    h: int
    blob: Optional[bytes]                   # None: drawn as a grey frame


@dataclass
class Page:
    w: int
    h: int
    items: List[Any] = field(default_factory=list)


@dataclass(eq=False)
class M:
    """A measured atom."""
    atom: Atom
    kind: int
    ch: str
    face: Face
    gid: int
    size: int
    adv: int
    asc: int
    desc: int
    dy: int                                 # baseline shift, up
    props: S.RunProps
    blob: Optional[bytes] = None            # a picture's bytes


class Pager:
    """Pages, lines and places as units are placed; the cursor of the current page."""

    def __init__(self) -> None:
        self.pages: List[Page] = []
        self.lines: List[Line] = []
        self.place: Dict[int, Tuple[int, int, int, int]] = {}
        self.geo: Optional[S.Geometry] = None
        self.y = 0
        self.empty = True

    def new_page(self) -> None:
        self.pages.append(Page(self.geo.w, self.geo.h))
        self.y, self.empty = self.geo.top, True

    @property
    def bottom(self) -> int:
        return self.geo.h - self.geo.bottom

    def add(self, item: Any) -> None:
        self.pages[-1].items.append(item)


@dataclass(eq=False)
class Gap:
    """Paragraph spacing: dropped at the top of a page and where it does not fit."""
    h: int

    def emit(self, pg: Pager, x: int, y: int) -> None:
        pass


@dataclass(eq=False)
class LineUnit:
    h: int
    asc: int
    desc: int
    x0: int
    glyphs: List[Tuple[int, str, str, int, int, int, int, RGB]]    # atom, ch, font, size, x, dy, advance, colour
    places: List[Tuple[int, int, int]]                             # atom, x0, x1
    marks: List[Tuple[bool, int, int, int, int, RGB]]              # fill?, x, y from baseline, w, h, colour
    pictures: List[Tuple[int, int, int, Optional[bytes]]]          # x, w, h, bytes
    brk_before: bool = False
    brk_after: bool = False

    def emit(self, pg: Pager, x: int, y: int) -> None:
        base = y + self.h - self.desc
        page = len(pg.pages) - 1
        line = Line(len(pg.lines), page, x + self.x0, base - self.asc, self.asc + self.desc, self.asc)
        pg.lines.append(line)
        for fill, mx, my, w, h, c in self.marks:
            pg.add((Fill if fill else Rule)(x + mx, base + my, w, h, c))
        for px, w, h, blob in self.pictures:
            pg.add(Picture(x + px, base - h, w, h, blob))
        for atom, ch, font, size, gx, dy, adv, c in self.glyphs:
            pg.add(Glyph(atom, ch, font, size, x + gx, base - dy, adv, c))
        for atom, x0, x1 in self.places:
            pg.place.setdefault(atom, (page, line.id, x + x0, x + x1))


@dataclass(eq=False)
class CellBox:
    x: int
    w: int
    units: List[Any]

    @property
    def h(self) -> int:
        return sum(u.h for u in self.units)


@dataclass(eq=False)
class RowUnit:
    cells: List[CellBox]
    brk_before: bool = False
    brk_after: bool = False

    @property
    def h(self) -> int:
        return max([c.h for c in self.cells] + [0])

    def emit(self, pg: Pager, x: int, y: int) -> None:
        h = self.h
        if not h:
            return
        for c in self.cells:
            cy = y
            for u in c.units:
                u.emit(pg, x + c.x + CELL_MARGIN, cy)
                cy += u.h
            for rx, ry, rw, rh in ((c.x, 0, c.w, RULE), (c.x, h - RULE, c.w, RULE), (c.x, 0, RULE, h),
                                   (c.x + c.w - RULE, 0, RULE, h)):
                pg.add(Rule(x + rx, y + ry, rw, rh, (0, 0, 0)))

    def split(self, avail: int) -> Tuple["RowUnit", "RowUnit"]:
        """(the part that fits in `avail`, the rest); each cell keeps at least its first unit in the first part."""
        head, rest = [], []
        for c in self.cells:
            k, acc = 0, 0
            while k < len(c.units) and (k == 0 or acc + c.units[k].h <= avail):
                acc += c.units[k].h
                k += 1
            head.append(CellBox(c.x, c.w, c.units[:k]))
            rest.append(CellBox(c.x, c.w, c.units[k:]))
        return RowUnit(head), RowUnit(rest)


class Layout:
    """`blob` gives a picture relationship's bytes; with `frames` every picture is drawn as a grey frame."""

    def __init__(self, styles: S.Styles, fonts: Fonts, blob: Callable[[str], Optional[bytes]], frames: bool):
        self.styles, self.fonts, self.blob, self.frames = styles, fonts, blob, frames
        self.pg = Pager()
        self._props: Dict[Any, S.RunProps] = {}

    # ------------------------------------------------------------------------------------------- measuring
    def _run_props(self, r: Optional[Any], p: Any) -> S.RunProps:
        key = r if r is not None else p
        if key not in self._props:
            self._props[key] = self.styles.run(r, p)
        return self._props[key]

    def _face(self, props: S.RunProps, ch: str) -> Tuple[Face, int]:
        name = (props.ascii or props.other) if ord(ch) < 128 else (props.other or props.ascii)
        return self.fonts.pick(name, props.style, ch)

    def measure(self, a: Atom, p: Any) -> M:
        props = self._run_props(a.r, p)
        ch = a.draw_ch
        if a.el.tag == W.DRAWING:
            return self._picture(a, props)
        if a.xml_ch == "":
            kind = BREAK
        elif ch in ("\n", "\r"):
            kind = NEWLINE
        elif ch == "\t":
            kind = TAB
        elif ch == SOFT_HYPHEN:
            kind = SOFT
        elif ch == "" or ch in ZERO_WIDTH:
            kind = ZERO
        elif ch == " ":
            kind = SPACE
        else:
            kind = CHAR
            if props.caps and len(ch.upper()) == 1:
                ch = ch.upper()
        size = props.size * 2 // 3 if props.shift else props.size
        face, gid = self._face(props, ch if kind == CHAR else " ")
        adv = face.advance(gid) * size // face.upem if kind in (CHAR, SPACE) else 0
        dy = props.size // 3 if props.shift > 0 else -props.size // 8 if props.shift < 0 else 0
        return M(a, kind, ch, face, gid, size, adv, face.ascent * size // face.upem,
                 face.descent * size // face.upem, dy, props)

    def _picture(self, a: Atom, props: S.RunProps) -> M:
        """An inline picture, sized by wp:extent; an anchored one is left to a later unit (drawn as nothing)."""
        face, gid = self._face(props, " ")
        inline = next((c for c in a.el if c.tag == WP.INLINE), None)
        ext = next((c for c in inline if c.tag == WP.EXTENT), None) if inline is not None else None
        if ext is None:
            return M(a, ZERO, "", face, gid, props.size, 0, 0, 0, 0, props)
        blip = next(inline.iter(A.BLIP), None)
        rid = blip.get(A.EMBED) if blip is not None else None
        blob = None if self.frames or rid is None else self.blob(rid)
        cx, cy = max(int(ext.get(WP.CX) or 0), 0), max(int(ext.get(WP.CY) or 0), 0)
        return M(a, PICTURE, "", face, gid, props.size, cx, cy, 0, 0, props, blob)

    # ------------------------------------------------------------------------------------------- paragraphs
    def _tab(self, pos: int, pp: S.ParaProps, first: bool) -> int:
        """The next tab stop after `pos` (from the column's left edge): the hanging indent's own stop on a first
        line, else the next default stop."""
        if first and pp.first < 0 and pos < pp.left:
            return pp.left
        step = self.styles.tab
        return (pos // step + 1) * step

    def para(self, para: Para, width: int) -> Tuple[S.ParaProps, List[LineUnit]]:
        pp = self.styles.para(para.p)
        items = [self.measure(a, para.p) for a in para.atoms]
        mark = self._run_props(None, para.p)
        mface = self.fonts.primary(mark.ascii or mark.other, mark.style)
        mark_m = (mface.ascent * mark.size // mface.upem, mface.descent * mark.size // mface.upem)
        out: List[LineUnit] = []
        i, first = 0, True
        while i < len(items) or first:
            start = pp.left + (pp.first if first else 0)
            avail = width - pp.right - start
            j, x, brk = i, 0, None
            while j < len(items):
                m = items[j]
                if m.kind in (NEWLINE, BREAK):
                    j += 1
                    break
                w = self._tab(start + x, pp, first) - start - x if m.kind == TAB else m.adv
                if x + w > avail and m.kind != SPACE and j > i:
                    j = brk if brk is not None else j
                    break
                x += w
                if m.kind in (SPACE, SOFT) or (m.kind == ZERO and m.ch) or \
                        (m.kind == CHAR and m.ch in BREAK_AFTER and m.atom.el.tag != W.NO_BREAK_HYPHEN):
                    brk = j + 1
                j += 1
            out.append(self._line(items[i:j], pp, start, avail, first, j >= len(items), mark_m))
            i, first = j, False
        return pp, out

    def _line(self, items: List[M], pp: S.ParaProps, start: int, avail: int, first: bool, last: bool,
              mark_m: Tuple[int, int]) -> LineUnit:
        k = len(items)
        while k and items[k - 1].kind in (SPACE, NEWLINE, BREAK, ZERO):
            k -= 1
        widths, pos = [], start
        for m in items:
            w = self._tab(pos, pp, first) - pos if m.kind == TAB else m.adv
            widths.append(w)
            pos += w
        natural = sum(widths[:k])
        slack = avail - natural
        ends_hard = bool(items) and items[-1].kind in (NEWLINE, BREAK)
        offset, extra = 0, {}
        if pp.jc == ST.CENTER:
            offset = slack // 2
        elif pp.jc in (ST.RIGHT, ST.END):
            offset = slack
        elif pp.jc in (ST.BOTH, ST.DISTRIBUTE) and not last and not ends_hard and slack > 0:
            spaces = [n for n in range(k) if items[n].kind == SPACE]
            for r, n in enumerate(spaces):
                extra[n] = slack // len(spaces) + (1 if r < slack % len(spaces) else 0)
        metric = [m for m in items if m.kind != BREAK]
        asc = max([m.asc for m in metric] or [mark_m[0]])
        desc = max([m.desc for m in metric] or [mark_m[1]])
        nat = asc + desc
        if pp.rule == ST.EXACT:
            h = pp.line * S.TWIP
        elif pp.rule == ST.AT_LEAST:
            h = max(nat, pp.line * S.TWIP)
        else:
            h = nat * pp.line // 240
        glyphs, places, marks, pictures = [], [], [], []
        x = start + max(offset, 0)
        x0 = x
        for n, m in enumerate(items):
            w = widths[n] + extra.get(n, 0)
            places.append((m.atom.id, x, x + w))
            if m.kind == PICTURE:
                pictures.append((x, w, m.asc, m.blob))
            ch = m.ch if m.kind == CHAR else "-" if m.kind == SOFT and n == len(items) - 1 and not last else ""
            if ch:
                face, gid = (m.face, m.gid) if m.kind == CHAR else self._face(m.props, ch)
                adv = m.adv if m.kind == CHAR else face.advance(gid) * m.size // face.upem
                glyphs.append((m.atom.id, ch, face.path, m.size, x, m.dy, adv, m.props.colour))
                w = max(w, adv) if m.kind == SOFT else w
            if n < k and m.kind in (CHAR, SPACE, TAB):
                if m.props.fill is not None:
                    marks.append((True, x, -asc, w, asc + desc, m.props.fill))
                thick = max(m.props.size // 20, 1)
                if m.props.underline:
                    marks.append((False, x, m.props.size // 10, w, thick, m.props.colour))
                if m.props.strike:
                    marks.append((False, x, -m.props.size * 3 // 10, w, thick, m.props.colour))
            x += w
        return LineUnit(h, asc, desc, x0, glyphs, places, marks, pictures,
                        brk_after=bool(items) and items[-1].kind == BREAK)

    # ------------------------------------------------------------------------------------------- flow
    def flow(self, blocks: List[Any], width: int) -> List[Any]:
        """The blocks as units (lines, gaps, table rows), x from the column's left edge."""
        units: List[Any] = []
        prev: Optional[S.ParaProps] = None
        for b in blocks:
            if isinstance(b, Para):
                pp, lines = self.para(b, width)
                same = prev is not None and prev.style_id == pp.style_id
                gap = (prev.after if prev is not None and not (same and prev.contextual) else 0) + \
                    (0 if same and pp.contextual else pp.before)
                if gap:
                    units.append(Gap(gap))
                lines[0].brk_before = pp.page_break_before
                units += lines
                prev = pp
            elif isinstance(b, Table):
                if prev is not None and prev.after:
                    units.append(Gap(prev.after))
                units += self.table(b, width)
                prev = None
        if prev is not None and prev.after:
            units.append(Gap(prev.after))
        return units

    def table(self, t: Table, width: int) -> List[RowUnit]:
        n = max([c.col + c.span for row in t.rows for c in row] + [len(t.grid)])
        grid = [g * S.TWIP for g in t.grid]
        if not n:
            return []
        if len(grid) < n or not sum(grid):
            grid = [width // n] * n
        xs = [sum(grid[:k]) for k in range(n + 1)]
        rows = []
        for row in t.rows:
            cells = []
            for c in row:
                a, b = min(c.col, n), min(c.col + c.span, n)
                cw = xs[b] - xs[a]
                cells.append(CellBox(xs[a], cw, self.flow(c.blocks, max(cw - 2 * CELL_MARGIN, S.TWIP))))
            rows.append(RowUnit(cells))
        return rows

    # ------------------------------------------------------------------------------------------- pages
    def place(self, units: List[Any]) -> None:
        pg = self.pg
        x = pg.geo.left
        for u in units:
            if isinstance(u, Gap):
                if not pg.empty:
                    if pg.y + u.h > pg.bottom:
                        pg.new_page()
                    else:
                        pg.y += u.h
                continue
            if (u.brk_before or pg.y + u.h > pg.bottom) and not pg.empty:
                pg.new_page()
            while isinstance(u, RowUnit) and u.h and pg.y + u.h > pg.bottom:
                head, u = u.split(pg.bottom - pg.y)
                head.emit(pg, x, pg.y)
                pg.new_page()
            u.emit(pg, x, pg.y)
            pg.y += u.h
            pg.empty = False
            if u.brk_after:
                pg.new_page()

    def run(self, sections: List[Section]) -> Pager:
        pg = self.pg
        for k, sec in enumerate(sections):
            geo = S.geometry(sec.sect_pr)
            if geo.left + geo.right >= geo.w or geo.top + geo.bottom >= geo.h:
                raise Fallback("page geometry leaves no room")
            same = pg.geo is not None and (pg.geo.w, pg.geo.h) == (geo.w, geo.h)
            pg.geo = geo
            if pg.pages and pg.empty:
                pg.pages.pop()
                pg.new_page()
            elif k == 0 or not (same and geo.kind == ST.CONTINUOUS):
                pg.new_page()
            self.place(self.flow(sec.blocks, geo.w - geo.left - geo.right))
        return pg
