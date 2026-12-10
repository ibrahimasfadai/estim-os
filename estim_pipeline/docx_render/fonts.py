"""The bundled fonts (fonts/fonts.json) and a small TrueType reader: cmap (formats 4 and 12), hmtx, hhea, head and
OS/2. Fonts are read by path from this package only, never from the system; each file's sha256 is checked when it is
first loaded. Font names live only in fonts.json (principle 6)."""
from __future__ import annotations

import hashlib
import json
import os
import struct
from functools import lru_cache
from typing import Dict, Optional, Tuple

DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
with open(os.path.join(DIR, "fonts.json"), encoding="utf-8") as _f:
    SPEC = json.load(_f)
WORD = {k.casefold(): v for k, v in SPEC["word"].items()}


def _u16(b: bytes, at: int) -> int:
    return struct.unpack_from(">H", b, at)[0]


def _u32(b: bytes, at: int) -> int:
    return struct.unpack_from(">I", b, at)[0]


class Face:
    """One font file: its path, units per em, Windows ascent and descent, advances and character map."""

    def __init__(self, rel: str):
        self.path = os.path.join(DIR, rel)
        with open(self.path, "rb") as f:
            raw = f.read()
        if hashlib.sha256(raw).hexdigest() != SPEC["sha256"][rel]:
            raise ValueError(f"{rel}: sha256 differs from fonts.json")
        tables = {raw[12 + 16 * i:16 + 16 * i]: _u32(raw, 20 + 16 * i) for i in range(_u16(raw, 4))}
        self.upem = _u16(raw, tables[b"head"] + 18)
        n_hm = _u16(raw, tables[b"hhea"] + 34)
        self.adv = [_u16(raw, tables[b"hmtx"] + 4 * i) for i in range(n_hm)]
        os2 = tables[b"OS/2"]
        self.ascent, self.descent = _u16(raw, os2 + 74), _u16(raw, os2 + 76)
        self.cmap = _cmap(raw, tables[b"cmap"])

    def advance(self, gid: int) -> int:
        return self.adv[min(gid, len(self.adv) - 1)]


def _cmap(raw: bytes, at: int) -> Dict[int, int]:
    """Unicode -> glyph id from the best Unicode subtable: format 12 (3,10 or 0,4/0,6), else format 4 (3,1 or 0,3)."""
    subs = {(_u16(raw, at + 4 + 8 * i), _u16(raw, at + 6 + 8 * i)): at + _u32(raw, at + 8 + 8 * i)
            for i in range(_u16(raw, at + 2))}
    for key in ((3, 10), (0, 6), (0, 4), (3, 1), (0, 3)):
        off = subs.get(key)
        if off is None:
            continue
        fmt = _u16(raw, off)
        if fmt == 12:
            out = {}
            for g in range(_u32(raw, off + 12)):
                s, e, gid = struct.unpack_from(">III", raw, off + 16 + 12 * g)
                for c in range(s, e + 1):
                    out[c] = gid + c - s
            return out
        if fmt == 4:
            seg = _u16(raw, off + 6) // 2
            ends, starts = off + 14, off + 16 + 2 * seg
            deltas, ranges = starts + 2 * seg, starts + 4 * seg
            out = {}
            for s in range(seg):
                a, b = _u16(raw, starts + 2 * s), _u16(raw, ends + 2 * s)
                delta, ro = _u16(raw, deltas + 2 * s), _u16(raw, ranges + 2 * s)
                for c in range(a, min(b, 0xFFFE) + 1):
                    if ro == 0:
                        gid = (c + delta) & 0xFFFF
                    else:
                        gid = _u16(raw, ranges + 2 * s + ro + 2 * (c - a))
                        gid = (gid + delta) & 0xFFFF if gid else 0
                    if gid:
                        out[c] = gid
            return out
    return {}


@lru_cache(maxsize=None)
def face(rel: str) -> Face:
    return Face(rel)


class Fonts:
    """A document's font resolution: a Word font name and a style (0 regular, 1 bold, 2 italic, 3 bold italic) to a
    bundled face; a character the face lacks falls back through SPEC['fallback'], then to the primary .notdef.
    `classes` is fontTable.xml's w:family per font name."""

    def __init__(self, classes: Dict[str, str]):
        self.classes = classes

    def family(self, name: Optional[str]) -> str:
        n = name or ""
        return WORD.get(n.casefold()) or SPEC["class"].get(self.classes.get(n, "")) or SPEC["default"]

    def primary(self, name: Optional[str], style: int) -> Face:
        return face(SPEC["families"][self.family(name)][style])

    @lru_cache(maxsize=None)
    def pick(self, name: Optional[str], style: int, ch: str) -> Tuple[Face, int]:
        """(the face that draws `ch`, its glyph id); glyph 0 (.notdef) of the primary face when none has it."""
        first = self.primary(name, style)
        for f in [first] + [face(SPEC["families"][fb][style]) for fb in SPEC["fallback"]]:
            gid = f.cmap.get(ord(ch))
            if gid:
                return f, gid
        return first, 0


def version_inputs() -> str:
    """The font part of RENDERER_VERSION: every bundled file's pinned sha256, in path order."""
    return ";".join(f"{k}={v}" for k, v in sorted(SPEC["sha256"].items()))
