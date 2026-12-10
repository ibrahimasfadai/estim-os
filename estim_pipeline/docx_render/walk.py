"""The walk (redaction steps 1 to 4): a DOCX as the IR, every drawable character an Atom in document order, and per
engine page the trace of estimate.run.word_pages over the same elements, cleaned as clean_page_text cleans.

The trace walks the structure with python-docx exactly as word_pages does (iter_inner_content, row.cells with the
_tc identity dedupe, stripped cells joined by ' | ', empty rows dropped, the cut at about 3000 characters); a run's
characters are str(e) of its X.R_TEXT children, as CT_R.text builds them. A character word_pages adds (' | ', the
'\\n' between blocks and between a cell's paragraphs) has atom id -1; a vertically merged cell's copy points at the
root cell's atoms. The parity gate: per engine page the cleaned trace equals the run's page text, except where the
run's text has a space on a character of a NUMBER token (the eval mask's blanks); anything else raises Fallback.
"""
from __future__ import annotations

import io
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from docx.table import Table as DocxTable

from estim_pipeline.docx_render.glue import word_pages
from estim_pipeline.docx_render.document import NUMBER, clean_page_text
from estim_pipeline.docx_render.ooxml import ST, W, X

TEXT_TAGS = (W.BR, W.CR, W.NO_BREAK_HYPHEN, W.PTAB, W.T, W.TAB)     # the elements X.R_TEXT selects
INLINE = (W.HYPERLINK, W.INS, W.MOVE_TO, W.SMART_TAG, W.FLD_SIMPLE, W.CUSTOM_XML, W.DIR, W.BDO)
SOFT_HYPHEN = "­"


class Fallback(Exception):
    """The renderer cannot vouch for this document; the caller keeps its fallback pages."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


@dataclass(eq=False)
class Atom:
    id: int                                    # document order
    el: Any                                    # the element it comes from (w:t, w:tab, w:br ...)
    r: Any                                     # its w:r
    xml_ch: str                                # '' for a page or column break and a picture
    draw_ch: str = ""
    src: Optional[Tuple[int, int]] = None      # (engine page index, offset in its cleaned text); None outside it
    blank: bool = False                        # a masked or redacted position: drawn as a space


@dataclass(eq=False)
class Para:
    p: Any
    atoms: List[Atom]


@dataclass(eq=False)
class Cell:
    tc: Any
    col: int                                   # first grid column
    span: int
    blocks: List[Any]


@dataclass(eq=False)
class Table:
    tbl: Any
    grid: List[int]                            # tblGrid column widths, twips
    rows: List[List[Cell]]


@dataclass(eq=False)
class Section:
    sect_pr: Any                               # None when the body has none
    blocks: List[Any] = field(default_factory=list)


class Walker:
    def __init__(self) -> None:
        self.atoms: List[Atom] = []
        self.by_run: Dict[Any, List[Atom]] = {}

    def _atom(self, el: Any, r: Any, ch: str) -> Atom:
        a = Atom(len(self.atoms), el, r, ch)
        self.atoms.append(a)
        return a

    def body(self, body: Any) -> List[Section]:
        out, cur = [], []
        for el in body:
            if el.tag == W.SECT_PR:
                out.append(Section(el, cur))
                cur = []
                continue
            cur += self.blocks([el])
            ppr = _child(el, W.PPR) if el.tag == W.P else None
            sect = _child(ppr, W.SECT_PR) if ppr is not None else None
            if sect is not None:
                out.append(Section(sect, cur))
                cur = []
        if cur or not out:
            out.append(Section(None, cur))
        return out

    def blocks(self, els: Sequence[Any]) -> List[Any]:
        out: List[Any] = []
        for el in els:
            if el.tag == W.P:
                atoms: List[Atom] = []
                self.inline(el, atoms)
                out.append(Para(el, atoms))
            elif el.tag == W.TBL:
                out.append(self.table(el))
            elif el.tag == W.SDT:
                out += self.blocks(_kids(_child(el, W.SDT_CONTENT)))
            elif el.tag == W.CUSTOM_XML:
                out += self.blocks(list(el))
        return out

    def table(self, tbl: Any) -> Table:
        grid = [int(c.get(W.W) or 0) for c in _kids(_child(tbl, W.TBL_GRID)) if c.tag == W.GRID_COL]
        rows = []
        for tr in tbl:
            if tr.tag != W.TR:
                continue
            cells, col = [], 0
            for tc in tr:
                if tc.tag != W.TC:
                    continue
                span = _child(_child(tc, W.TC_PR), W.GRID_SPAN)
                n = max(1, int(span.get(W.VAL) or 1)) if span is not None else 1
                cells.append(Cell(tc, col, n, self.blocks(list(tc))))
                col += n
            rows.append(cells)
        return Table(tbl, grid, rows)

    def inline(self, parent: Any, atoms: List[Atom]) -> None:
        for el in parent:
            if el.tag == W.R:
                atoms += self.run(el)
            elif el.tag in INLINE:
                self.inline(el, atoms)
            elif el.tag == W.SDT:
                self.inline(_kids(_child(el, W.SDT_CONTENT)), atoms)

    def run(self, r: Any) -> List[Atom]:
        out, text = [], []
        for el in r:
            if el.tag in TEXT_TAGS:
                s = str(el)
                new = [self._atom(el, r, ch) for ch in s]
                text += new
                out += new
                if not s and el.get(W.TYPE) in ST.BREAKS:
                    out.append(self._atom(el, r, ""))
            elif el.tag == W.SOFT_HYPHEN:
                out.append(self._atom(el, r, SOFT_HYPHEN))
            elif el.tag == W.DRAWING:
                out.append(self._atom(el, r, ""))
        if "".join(a.xml_ch for a in text) != r.text:
            raise Fallback("run text")
        self.by_run[r] = text
        return out


def _child(el: Any, tag: str) -> Any:
    for c in _kids(el):
        if c.tag == tag:
            return c
    return None


def _kids(el: Any) -> List[Any]:
    return list(el) if el is not None else []


Trace = Tuple[List[str], List[int]]


def _para(p: Any, by_run: Dict[Any, List[Atom]]) -> Trace:
    chars: List[str] = []
    ids: List[int] = []
    for e in p.xpath(X.P_TEXT):
        for r in [e] if e.tag == W.R else e.xpath(X.H_TEXT):
            if r not in by_run:
                raise Fallback("unwalked run")
            chars += [a.xml_ch for a in by_run[r]]
            ids += [a.id for a in by_run[r]]
    return chars, ids


def _join(parts: List[Trace], sep: str) -> Trace:
    chars: List[str] = []
    ids: List[int] = []
    for k, (c, i) in enumerate(parts):
        if k:
            chars += list(sep)
            ids += [-1] * len(sep)
        chars += c
        ids += i
    return chars, ids


def _strip(t: Trace) -> Trace:
    c, i = t
    a, b = 0, len(c)
    while a < b and c[a].isspace():
        a += 1
    while b > a and c[b - 1].isspace():
        b -= 1
    return c[a:b], i[a:b]


def trace(d: Any, by_run: Dict[Any, List[Atom]], raw: bytes) -> List[Trace]:
    """word_pages' page texts with an atom id per character, before cleaning; checked against word_pages itself."""
    blocks: List[Trace] = []
    for block in d.iter_inner_content():
        if isinstance(block, DocxTable):
            for row in block.rows:
                seen, cells = set(), []
                for c in row.cells:
                    if id(c._tc) in seen:
                        continue
                    seen.add(id(c._tc))
                    cells.append(_strip(_join([_para(p._p, by_run) for p in c.paragraphs], "\n")))
                if any(c for c, _ in cells):
                    blocks.append(_join(cells, " | "))
        else:
            t = _para(block._p, by_run)
            if "".join(t[0]).strip():
                blocks.append(t)
    pages: List[Trace] = []
    cur: Trace = ([], [])
    for c, i in blocks:
        if cur[0] and len(cur[0]) + len(c) > 3000:
            pages.append(cur)
            cur = ([], [])
        cur = _join([cur, (c, i)], "\n") if cur[0] else (list(c), list(i))
    if cur[0]:
        pages.append(cur)
    pages = pages or [([], [])]
    if ["".join(c) for c, _ in pages] != word_pages(io.BytesIO(raw)):
        raise Fallback("trace differs from word_pages")
    return pages


def clean(t: Trace) -> Tuple[str, List[int]]:
    """clean_page_text over a trace, keeping ids: control characters dropped, NFC per combining sequence (a composed
    character keeps its sequence's first id; the ids it absorbed are left out)."""
    kept = [(ch, i) for ch, i in zip(*t) if clean_page_text(ch)]
    out_c: List[str] = []
    out_i: List[int] = []
    k = 0
    while k < len(kept):
        e = k + 1
        while e < len(kept) and unicodedata.combining(kept[e][0]):
            e += 1
        seg = unicodedata.normalize("NFC", "".join(ch for ch, _ in kept[k:e]))
        if len(seg) > e - k:
            raise Fallback("normalisation grows the text")
        out_c.append(seg)
        out_i += [i for _, i in kept[k:k + len(seg)]]
        k = e
    text = "".join(out_c)
    if text != clean_page_text("".join(t[0])):
        raise Fallback("cleaned trace differs from clean_page_text")
    return text, out_i


def gate(traces: List[Tuple[str, List[int]]], page_texts: List[str]) -> List[Tuple[int, int]]:
    """The parity gate. Returns the mask's blanks as (page index, offset); raises Fallback on any other difference."""
    if len(traces) != len(page_texts):
        raise Fallback("engine page count differs")
    blanks = []
    for i, ((t, _), pf) in enumerate(zip(traces, page_texts)):
        if len(t) != len(pf):
            raise Fallback("page text length differs")
        num = {j for m in NUMBER.finditer(t) for j in range(m.start(), m.end())}
        for j, (a, b) in enumerate(zip(t, pf)):
            if a == b:
                continue
            if b == " " and j in num:
                blanks.append((i, j))
                continue
            raise Fallback("page text differs")
    return blanks


def assign(atoms: List[Atom], raw_traces: List[Trace], traces: List[Tuple[str, List[int]]], page_texts: List[str],
           blanks: List[Tuple[int, int]], redacted: Sequence[int], strict: bool) -> None:
    """Redaction step 3 and 4: every extraction atom's draw_ch from the run's page texts (a blank or redacted atom's is
    a space); an atom the cleaning absorbed draws nothing; every other atom draws its own character, and in strict
    mode a digit there is drawn as a space."""
    for i, (_, ids) in enumerate(traces):
        for j, aid in enumerate(ids):
            if aid >= 0 and atoms[aid].src is None:
                atoms[aid].src, atoms[aid].draw_ch = (i, j), page_texts[i][j]
    for i, j in blanks:
        atoms[traces[i][1][j]].blank = True
    for aid in redacted:
        atoms[aid].blank = True
    traced = {aid for _, ids in raw_traces for aid in ids}
    for a in atoms:
        if a.blank:
            a.draw_ch = " "
        elif a.src is None:
            a.draw_ch = a.xml_ch if a.id not in traced and clean_page_text(a.xml_ch) else ""
            if strict and a.draw_ch.isdigit():
                a.draw_ch = " "
