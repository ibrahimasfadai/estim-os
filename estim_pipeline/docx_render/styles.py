"""Properties as Word resolves them, in this slice: docDefaults, the paragraph style chain (basedOn), the character
style chain, then direct formatting; theme fonts from theme1.xml; fontTable.xml classes; the default tab stop; each
section's page geometry. Styles are found by id only, never by name. Later units add toggles, table styles, numbering
and tabs."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

from docx.opc.constants import RELATIONSHIP_TYPE as RT
from lxml import etree

from estim_pipeline.docx_render.ooxml import A, ST, W

TWIP = 635                       # EMU per twip
HALF_POINT = 6350                # EMU per half-point
MERGED = (W.R_FONTS, W.IND, W.SPACING)   # merged attribute by attribute through the layers


@dataclass(frozen=True)
class RunProps:
    ascii: Optional[str]         # font name for U+0000-U+007F
    other: Optional[str]         # font name for every other character (hAnsi)
    style: int                   # 0 regular, 1 bold, 2 italic, 3 bold italic
    size: int                    # em size, EMU
    colour: Tuple[int, int, int]
    underline: bool
    strike: bool
    fill: Optional[Tuple[int, int, int]]
    caps: bool
    shift: int                   # 1 superscript, -1 subscript


@dataclass(frozen=True)
class ParaProps:
    style_id: Optional[str]
    jc: Optional[str]
    left: int                    # EMU
    right: int
    first: int                   # first-line offset from `left` (negative for a hanging indent)
    before: int
    after: int
    line: int                    # w:spacing w:line (240ths for auto, twips otherwise)
    rule: str
    contextual: bool
    page_break_before: bool


@dataclass(frozen=True)
class Geometry:
    w: int                       # page size, EMU
    h: int
    top: int
    right: int
    bottom: int
    left: int
    kind: Optional[str]          # w:type of the section's break (None: next page)


def _merge(layers: List[Any]) -> Dict[str, Dict[str, str]]:
    out: Dict[str, Dict[str, str]] = {}
    for pr in layers:
        for el in pr if pr is not None else ():
            tag = el.tag
            if not isinstance(tag, str):
                continue
            attrs = dict(el.attrib)
            if tag in MERGED:
                old = dict(out.get(tag, {}))
                if tag == W.R_FONTS:     # a named font overrides a theme font inherited from an earlier layer
                    for name, theme in ((W.ASCII, W.ASCII_THEME), (W.H_ANSI, W.H_ANSI_THEME)):
                        if name in attrs and theme not in attrs:
                            old.pop(theme, None)
                attrs = {**old, **attrs}
            out[tag] = attrs
    return out


def _on(props: Dict[str, Dict[str, str]], tag: str) -> bool:
    return tag in props and props[tag].get(W.VAL, ST.AUTO) not in ST.OFF_VALUES


def _int(v: Optional[str], default: int = 0) -> int:
    try:
        return int(float(v)) if v is not None else default
    except ValueError:
        return default


def _rgb(v: Optional[str]) -> Optional[Tuple[int, int, int]]:
    if not v or len(v) != 6:
        return None
    try:
        return int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16)
    except ValueError:
        return None


def _find(el: Any, *path: str) -> Any:
    for tag in path:
        el = next((c for c in el if c.tag == tag), None) if el is not None else None
    return el


class Styles:
    """One document's style sheet, theme fonts, font classes and settings."""

    def __init__(self, d: Any):
        root = d.styles.element
        self.defaults_r = _find(root, W.DOC_DEFAULTS, W.RPR_DEFAULT, W.RPR)
        self.defaults_p = _find(root, W.DOC_DEFAULTS, W.PPR_DEFAULT, W.PPR)
        self.styles: Dict[str, Any] = {}
        self.default: Dict[str, str] = {}            # style type -> its default style id
        for s in root:
            if s.tag != W.STYLE or s.get(W.STYLE_ID) is None:
                continue
            self.styles[s.get(W.STYLE_ID)] = s
            if s.get(W.DEFAULT) not in (None,) + ST.OFF_VALUES:
                self.default.setdefault(s.get(W.TYPE) or ST.PARAGRAPH, s.get(W.STYLE_ID))
        self.theme = {True: None, False: None}       # major? -> latin typeface
        self.classes: Dict[str, str] = {}
        for rel in d.part.rels.values():
            if rel.is_external:
                continue
            if rel.reltype == RT.THEME:
                theme = etree.fromstring(rel.target_part.blob)
                for major, tag in ((True, A.MAJOR_FONT), (False, A.MINOR_FONT)):
                    latin = _find(next(theme.iter(tag), None), A.LATIN)
                    self.theme[major] = latin.get(A.TYPEFACE) if latin is not None else None
            elif rel.reltype == RT.FONT_TABLE:
                for f in etree.fromstring(rel.target_part.blob):
                    fam = _find(f, W.FAMILY)
                    if f.tag == W.FONT and fam is not None:
                        self.classes[f.get(W.NAME)] = fam.get(W.VAL)
        tab = _find(d.settings.element, W.DEFAULT_TAB_STOP)
        self.tab = max(_int(tab.get(W.VAL), 720) if tab is not None else 720, 1) * TWIP

    def chain(self, style_id: Optional[str], kind: str) -> List[Any]:
        """The style and its basedOn ancestors, root first; the type's default style when no id is given."""
        sid = style_id or self.default.get(kind)
        out: List[Any] = []
        while sid in self.styles and len(out) < 32:
            s = self.styles[sid]
            if any(s is x for x in out):
                break
            out.insert(0, s)
            based = _find(s, W.BASED_ON)
            sid = based.get(W.VAL) if based is not None else None
        return out

    def _p_layers(self, p: Any) -> Tuple[Optional[str], List[Any], Any]:
        ppr = _find(p, W.PPR)
        ps = _find(ppr, W.P_STYLE)
        sid = ps.get(W.VAL) if ps is not None else None
        return sid, self.chain(sid, ST.PARAGRAPH), ppr

    def para(self, p: Any) -> ParaProps:
        sid, chain, ppr = self._p_layers(p)
        pr = _merge([self.defaults_p] + [_find(s, W.PPR) for s in chain] + [ppr])
        ind, sp = pr.get(W.IND, {}), pr.get(W.SPACING, {})
        left = _int(ind.get(W.START, ind.get(W.LEFT)))
        right = _int(ind.get(W.END, ind.get(W.RIGHT)))
        first = -_int(ind.get(W.HANGING)) if W.HANGING in ind else _int(ind.get(W.FIRST_LINE))
        return ParaProps(sid or self.default.get(ST.PARAGRAPH), pr.get(W.JC, {}).get(W.VAL), left * TWIP,
                         right * TWIP, first * TWIP, _int(sp.get(W.BEFORE)) * TWIP, _int(sp.get(W.AFTER)) * TWIP,
                         _int(sp.get(W.LINE), 240), sp.get(W.LINE_RULE) or ST.AUTO, _on(pr, W.CONTEXTUAL_SPACING),
                         _on(pr, W.PAGE_BREAK_BEFORE))

    def run(self, r: Optional[Any], p: Any) -> RunProps:
        """A run's properties; with r None, the paragraph mark's (pPr/rPr)."""
        _, chain, ppr = self._p_layers(p)
        layers = [self.defaults_r] + [_find(s, W.RPR) for s in chain]
        if r is None:
            layers.append(_find(ppr, W.RPR))
        else:
            rpr = _find(r, W.RPR)
            rs = _find(rpr, W.R_STYLE)
            layers += [_find(s, W.RPR) for s in self.chain(rs.get(W.VAL) if rs is not None else None,
                                                             ST.CHARACTER)] + [rpr]
        pr = _merge(layers)
        fonts = pr.get(W.R_FONTS, {})
        va = pr.get(W.VERT_ALIGN, {}).get(W.VAL)
        shd = _rgb(pr.get(W.SHD, {}).get(W.FILL))
        return RunProps(self._font(fonts, W.ASCII, W.ASCII_THEME), self._font(fonts, W.H_ANSI, W.H_ANSI_THEME),
                        int(_on(pr, W.B)) + 2 * int(_on(pr, W.I)),
                        max(_int(pr.get(W.SZ, {}).get(W.VAL), 20), 1) * HALF_POINT,
                        _rgb(pr.get(W.COLOR, {}).get(W.VAL)) or (0, 0, 0),
                        W.U in pr and pr[W.U].get(W.VAL) != ST.NONE,
                        _on(pr, W.STRIKE) or _on(pr, W.DSTRIKE),
                        ST.HIGHLIGHT.get(pr.get(W.HIGHLIGHT, {}).get(W.VAL)) or shd,
                        _on(pr, W.CAPS),
                        1 if va == ST.SUPERSCRIPT else -1 if va == ST.SUBSCRIPT else 0)

    def _font(self, fonts: Dict[str, str], name: str, theme: str) -> Optional[str]:
        if fonts.get(theme) is not None:
            return self.theme[fonts[theme] in ST.MAJOR_THEME] or fonts.get(name)
        return fonts.get(name)


def geometry(sect_pr: Any) -> Geometry:
    """The section's page size, margins and break kind; A4 with 2.5 cm margins where the section says nothing."""
    sz, mar = _find(sect_pr, W.PG_SZ), _find(sect_pr, W.PG_MAR)
    kind = _find(sect_pr, W.TYPE)

    def g(el: Any, attr: str, default: int) -> int:
        return abs(_int(el.get(attr), default)) if el is not None else default
    w, h = g(sz, W.W, 11906), g(sz, W.H, 16838)
    if sz is not None and sz.get(W.ORIENT) == ST.LANDSCAPE and w < h:
        w, h = h, w
    return Geometry(w * TWIP, h * TWIP, g(mar, W.TOP, 1417) * TWIP, g(mar, W.RIGHT, 1417) * TWIP,
                    g(mar, W.BOTTOM, 1417) * TWIP, g(mar, W.LEFT, 1417) * TWIP,
                    kind.get(W.VAL) if kind is not None else None)
