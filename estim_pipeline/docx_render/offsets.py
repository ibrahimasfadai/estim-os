"""The offset map: doc.text offset -> SourceDocument.kept -> position in the cleaned engine page text -> atom, and the
atom's place in the layout. The '\\n' between kept lines and the characters word_pages adds are synthetic: one takes
the page of the nearest atom before it (after it at the document start). A merged-cell copy points at the root
cell's atoms, so it takes the root's page and boxes."""
from __future__ import annotations

import json
from typing import Any, Dict, List, Sequence, Tuple

from estim_pipeline.docx_render.walk import Atom, Fallback
from estim_pipeline.docx_render.document import SourceDocument
from estim_pipeline.docx_render.glue import _pct


def compose(doc: SourceDocument, traces: List[Tuple[str, List[int]]]) -> List[int]:
    """The atom id behind every doc.text offset, -1 for a synthetic character."""
    out = [-1] * len(doc.text)
    for at, page, start, n in doc.kept:
        out[at:at + n] = traces[page][1][start:start + n]
    return out


class OffsetMap:
    """Pages, boxes and lines of one rendered document, from the composed ids and the layout's places."""

    def __init__(self, doc: SourceDocument, ids: List[int], atoms: List[Atom],
                 place: Dict[int, Tuple[int, int, int, int]], lines: List[Any], sizes: List[Tuple[int, int]],
                 redact: Sequence[Tuple[int, int]]):
        self.doc, self.ids, self.atoms, self.place, self.line, self.sizes = doc, ids, atoms, place, lines, sizes
        if any(a >= 0 and a not in place for a in ids):
            raise Fallback("an extraction character was not laid out")
        known = [place[a][0] if a >= 0 else None for a in ids]
        first = next((p for p in known if p is not None), 0)
        self.page: List[int] = []
        for p in known:
            self.page.append(p if p is not None else (self.page[-1] if self.page else first))
        chars = list(doc.text)
        for a, b in redact:
            chars[max(a, 0):max(b, 0)] = " " * len(chars[max(a, 0):max(b, 0)])
        self.text = "".join(chars)

    def _ink(self, a: int) -> bool:
        return bool(self.atoms[a].draw_ch.strip())

    def _box(self, line: int, members: List[int]) -> List[float]:
        ink = [a for a in members if self._ink(a)] or members
        x0, x1 = min(self.place[a][2] for a in ink), max(self.place[a][3] for a in ink)
        ln = self.line[line]
        w, h = self.sizes[ln.page]
        return _pct(x0, ln.top, x1 - x0, ln.height, w, h)

    def boxes(self, a: int, b: int) -> Dict[int, List[List[float]]]:
        """{page (1-based): boxes of the offsets [a, b), one per laid-out line they touch, x over their ink}."""
        groups: Dict[Tuple[int, int], List[int]] = {}
        for o in range(max(a, 0), min(b, len(self.ids))):
            aid = self.ids[o]
            if aid >= 0:
                p = self.place[aid]
                groups.setdefault((p[0], p[1]), []).append(aid)
        out: Dict[int, List[List[float]]] = {}
        for (page, line), members in groups.items():
            if any(self._ink(m) for m in members):
                out.setdefault(page + 1, []).append(self._box(line, members))
        return out

    def lines(self) -> List[List[List[Any]]]:
        """LinesFile: per page, an entry wherever the laid-out line changes in doc.text order; its text is that slice
        of doc.text (redacted offsets as spaces) with any synthetic characters that follow, its box the ink."""
        out: List[List[List[Any]]] = [[] for _ in self.sizes]
        cur: List[Any] = []                     # [line, start, end, members]; line None before the first atom
        for o, aid in enumerate(self.ids):
            key = self.place[aid][1] if aid >= 0 else None
            if cur and (key is None or cur[0] is None or key == cur[0]):
                cur[0] = key if cur[0] is None else cur[0]
                cur[2] = o + 1
                cur[3] += [aid] if aid >= 0 else []
                continue
            if cur:
                self._entry(out, cur)
            cur = [key, o, o + 1, [aid] if aid >= 0 else []]
        if cur:
            self._entry(out, cur)
        return out

    def _entry(self, out: List[List[List[Any]]], cur: List[Any]) -> None:
        line, a, b, members = cur
        text = self.text[a:b].strip()
        if line is None or not text:
            return
        out[self.line[line].page].append(self._box(line, members) + [text])

    def blob(self) -> bytes:
        """The map as bytes: page sizes, lines, and per doc.text offset its page and, for an atom, line, x0 and x1."""
        rows = [[self.page[o]] + (list(self.place[a][1:]) if a >= 0 else []) for o, a in enumerate(self.ids)]
        lines = [[ln.page, ln.x0, ln.top, ln.height, ln.ascent] for ln in self.line]
        return json.dumps({"pages": [list(s) for s in self.sizes], "lines": lines, "offsets": rows},
                          separators=(",", ":")).encode()
