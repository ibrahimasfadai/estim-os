"""Source text documents: page-mapped clean text, boilerplate removal, headings, sections, sentences,
number tokens.

Structure only (principle 6): digits and number formats, line layout, punctuation, letter case,
Unicode normalisation. No word lists and no letters in patterns.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from itertools import accumulate
from typing import Any, Dict, List, Optional, Tuple

import pypdfium2 as pdfium


@dataclass
class Page:
    number: int
    start: int
    end: int


@dataclass
class Heading:
    hid: str
    start: int
    end: int
    text: str
    code: Optional[str]
    level: int


@dataclass
class Sentence:
    sid: str
    start: int
    end: int
    text: str
    section_id: str


@dataclass
class NumberToken:
    start: int
    end: int
    text: str
    value: float


_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufffe\uffff]")
NUMBER = re.compile(r"(?<![\d,.])\d+(?:[ \u00a0]\d{3})*(?:[,.]\d+)?(?![\d])")
_BULLETS = "\u2022-\u2013*"
_TERMINAL = (".", ",", ";", ":")
START_SECTION = "h0"


def clean_page_text(t: str) -> str:
    return unicodedata.normalize("NFC", _CTRL.sub("", t))


def parse_number(token: str) -> Optional[float]:
    """Number format only: digits, space/nbsp thousand groups, comma or dot decimals."""
    t = (token or "").strip().replace("\u00a0", " ")
    if not t or not NUMBER.fullmatch(t):
        return None
    t = t.replace(" ", "").replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return None


TOKEN_NONE, TOKEN_JOINED, TOKEN_GROUP, TOKEN_WHOLE = 0, 1, 2, 3
_ALNUM = r"[^\W_]"          # a letter or a digit; '_' and punctuation are not word characters (B2)
_GROUP_SEP = re.compile(r"[ \u00a0]")


def token_match(tok: Any, text: Optional[str]) -> int:
    """How the token occurs in the text. TOKEN_WHOLE: as a whole token. TOKEN_GROUP: a number that is one or more
    whole space-separated digit groups of a longer number ('4' in '4 230'), ambiguous. TOKEN_JOINED: a number
    found only glued to a letter ('44' in 'IP44'). TOKEN_NONE: not found. Only letters and digits are word
    characters, so 'R-17' stands in 'R-17_plan.pdf'."""
    if not isinstance(tok, str) or not tok.strip() or not text:
        return TOKEN_NONE
    tok = tok.strip()
    best = TOKEN_NONE
    if parse_number(tok) is not None:
        for m in NUMBER.finditer(text):
            g = m.group()
            joined = (m.start() > 0 and text[m.start() - 1].isalpha()) or (m.end() < len(text) and text[m.end()].isalpha())
            if g == tok:
                if not joined:
                    return TOKEN_WHOLE
                best = max(best, TOKEN_JOINED)
                continue
            parts = _GROUP_SEP.split(g)
            if len(parts) > 1 and not joined:
                runs = {" ".join(parts[i:j]) for i in range(len(parts)) for j in range(i + 1, len(parts) + 1)
                        if (i, j) != (0, len(parts))}
                if " ".join(_GROUP_SEP.split(tok)) in runs:
                    best = max(best, TOKEN_GROUP)
        return best
    pat = (f"(?<!{_ALNUM})" if re.match(_ALNUM, tok) else "") + re.escape(tok) + \
        (f"(?!{_ALNUM})" if re.search(_ALNUM + "$", tok) else "")
    return TOKEN_WHOLE if re.search(pat, text) is not None else TOKEN_NONE


def has_token(tok: Any, text: Optional[str]) -> bool:
    """(C1) The token occurs in the text as a whole token only: a number is one of the text's own number tokens
    ('2' is not found in '12', '2 000' or '2,5'; '4' is not found in '4 230'); a number glued to a letter ('44'
    in 'IP44') is not found. Any other token is not glued to a letter or digit on either side. A site that
    accepts a space-group match calls token_match itself and records the flag; token_miss_reason names why a
    number was not found."""
    return token_match(tok, text) == TOKEN_WHOLE


def whole_token_spans(tok: Any, text: Optional[str]) -> List[Tuple[int, int]]:
    """(C2) Where the token stands in the text as a whole token (the same test as has_token), as (start, end)."""
    if not isinstance(tok, str) or not tok.strip() or not text:
        return []
    tok = tok.strip()
    if parse_number(tok) is not None:
        return [(m.start(), m.end()) for m in NUMBER.finditer(text) if m.group() == tok
                and not ((m.start() > 0 and text[m.start() - 1].isalpha())
                         or (m.end() < len(text) and text[m.end()].isalpha()))]
    pat = (f"(?<!{_ALNUM})" if re.match(_ALNUM, tok) else "") + re.escape(tok) + \
        (f"(?!{_ALNUM})" if re.search(_ALNUM + "$", tok) else "")
    return [(m.start(), m.end()) for m in re.finditer(pat, text)]


def token_miss_reason(tok: Any, texts: Any) -> Optional[str]:
    """(C1) Why a number token is not found as a whole token in any of the texts, when it stands there in an
    ambiguous way: inside a space-grouped number, or glued to letters. None when it is found or simply absent."""
    if isinstance(texts, str):
        texts = [texts]
    best = max([token_match(tok, t) for t in texts or [] if isinstance(t, str)] or [TOKEN_NONE])
    if best == TOKEN_WHOLE:
        return None
    return {TOKEN_GROUP: "number_space_group_ambiguous", TOKEN_JOINED: "number_joined_to_letters"}.get(best)


def cut(s: Optional[str], n: int) -> str:
    """Shorten at a whitespace boundary so a word is never split (keeps replay mapping exact)."""
    s = s or ""
    if len(s) <= n:
        return s
    i = s.rfind(" ", 0, n)
    return s[:i if i > 0 else n] + " ..."


@dataclass
class SourceDocument:
    doc_id: str
    filename: str
    text: str
    pages: List[Page]
    sha256: str
    page_texts: List[str] = field(default_factory=list)   # cleaned (NFC) page texts as loaded
    removed_boilerplate: List[str] = field(default_factory=list)
    removed_lines: List[Dict[str, Any]] = field(default_factory=list)    # (C6) each removed line, with its page
    headings: List[Heading] = field(default_factory=list)
    # each kept line: (its doc.text offset, page index, its offset in that cleaned page text, length)
    kept: List[Tuple[int, int, int, int]] = field(default_factory=list)

    def boilerplate_view(self) -> Dict[str, Any]:
        """(C6) What header/footer removal took out of this document, for the estimate."""
        keys = [{"rule": "exact_in_band", "line": k[len(EXACT_PREFIX):]} if k.startswith(EXACT_PREFIX)
                else {"rule": "digits_normalised", "key": k} for k in self.removed_boilerplate]
        return {"keys": keys, "lines": list(self.removed_lines), "lines_removed": len(self.removed_lines)}

    @classmethod
    def from_page_texts(cls, doc_id: str, filename: str, page_texts: List[str], raw: bytes = b"") -> "SourceDocument":
        page_texts = [clean_page_text(t) for t in page_texts]
        page_lines = [[ln.rstrip() for ln in t.replace("\r", "\n").split("\n")] for t in page_texts]
        boiler = detect_boilerplate(page_lines)
        parts: List[str] = []
        pages: List[Page] = []
        removed: List[Dict[str, Any]] = []
        kept_at: List[Tuple[int, int, int, int]] = []
        offset = 0
        for i, lines in enumerate(page_lines):
            bset = set(boiler)
            nonempty = [j for j, ln in enumerate(lines) if ln.strip()]
            band = set(nonempty[:HEADER_BAND] + nonempty[-HEADER_BAND:])
            kept = []
            starts = list(accumulate([0] + [len(x) + 1 for x in page_texts[i].replace("\r", "\n").split("\n")]))
            for j, ln in enumerate(lines):
                if not ln.strip():
                    continue
                if is_boiler(ln, bset, j in band):
                    removed.append({"page": i + 1, "line": ln.strip(),
                                    "rule": "digits_normalised" if _boiler_key(ln) in bset else "exact_in_band"})
                else:
                    at = kept_at[-1][0] + kept_at[-1][3] + 1 if kept else offset
                    kept_at.append((at, i, starts[j], len(ln)))
                    kept.append(ln)
            body = "\n".join(kept)
            pages.append(Page(i + 1, offset, offset + len(body)))
            parts.append(body)
            offset += len(body) + 1
        text = "\n".join(parts)
        doc = cls(doc_id=doc_id, filename=unicodedata.normalize("NFC", filename), text=text, pages=pages,
                  sha256=hashlib.sha256(raw or text.encode()).hexdigest(), page_texts=page_texts,
                  removed_boilerplate=[k for k in boiler], removed_lines=removed, kept=kept_at)
        doc.headings = detect_headings(text)
        return doc

    @classmethod
    def from_pdf(cls, path: str, doc_id: str) -> "SourceDocument":
        with open(path, "rb") as f:
            raw = f.read()
        pdf = pdfium.PdfDocument(raw)
        texts = [pdf[i].get_textpage().get_text_range() for i in range(len(pdf))]
        return cls.from_page_texts(doc_id, path.rsplit("/", 1)[-1], texts, raw)

    # -- lookups -------------------------------------------------------------
    def page_of(self, offset: int) -> int:
        for p in self.pages:
            if offset <= p.end:
                return p.number
        return self.pages[-1].number if self.pages else 1

    def pages_of(self, start: int, end: int) -> List[int]:
        a, b = self.page_of(start), self.page_of(max(start, end - 1))
        return [a] if a == b else [a, b]

    def heading_chain(self, offset: int) -> List[Heading]:
        chain: List[Heading] = []
        for h in self.headings:
            if h.start > offset:
                break
            while chain and chain[-1].level >= h.level:
                chain.pop()
            chain.append(h)
        return chain

    def section_path(self, offset: int) -> List[str]:
        return [h.text for h in self.heading_chain(offset)]

    def section_id(self, offset: int) -> str:
        last = None
        for h in self.headings:
            if h.start > offset:
                break
            last = h
        return last.hid if last else START_SECTION

    def sections(self, start: int = 0, end: Optional[int] = None) -> List[dict]:
        end = len(self.text) if end is None else end
        out = [{"id": START_SECTION, "heading": ""}] if start == 0 else []   # text before the first heading
        out += [{"id": h.hid, "heading": h.text} for h in self.headings if start <= h.start < end]
        return out

    def text_with_page_markers(self, start: int = 0, end: Optional[int] = None) -> str:
        end = len(self.text) if end is None else end
        out = []
        for p in self.pages:
            s, e = max(p.start, start), min(p.end, end)
            if s < e:
                out.append(f"[[{p.number}]]\n{self.text[s:e]}")
        return "\n".join(out)

    def split_points(self) -> List[int]:
        """Offsets where a read may be split: heading starts, then page starts."""
        return [h.start for h in self.headings] or [p.start for p in self.pages]

    def sentences(self) -> List[Sentence]:
        return split_sentences(self)

    def number_tokens(self, start: int, end: int) -> List[NumberToken]:
        out = []
        for m in NUMBER.finditer(self.text, start, end):
            v = parse_number(m.group())
            if v is not None:
                out.append(NumberToken(m.start(), m.end(), m.group(), v))
        return out


def _boiler_key(line: str) -> str:
    return re.sub(r"\d+", "#", re.sub(r"\s+", " ", line.strip()))


def detect_boilerplate(page_lines: List[List[str]]) -> List[str]:
    """Lines (digits normalised) in the top/bottom band repeating on at least half the pages (min 3) are running
    headers/footers."""
    n = len(page_lines)
    if n < 3:
        return []
    counts: Counter = Counter()
    order: List[str] = []
    for lines in page_lines:
        seen = []
        kept_lines = [ln for ln in lines if ln.strip()]
        # (D1) only the top and bottom band of each page can hold a running header or footer
        for ln in kept_lines[:HEADER_BAND] + kept_lines[-HEADER_BAND:]:
            k = _boiler_key(ln)
            if ln.strip() and k not in seen:
                seen.append(k)
        counts.update(seen)
        order += [k for k in seen if k not in order]
    threshold = max(3, (n + 1) // 2)
    # (C6) a key with no letters (a number, a measure, a sign) is never a running header or footer
    out = [k for k in order if counts[k] >= threshold and len(k) > 1 and _has_letter(k)]
    # identity test: a line repeated exactly (same characters) in the top or bottom band of the pages is a
    # running header or footer. Only the band counts, so a short value repeated in the body of the pages (a table
    # cell) stays. (A6) The length check is on the normalised key: a bare number is never a header, it may be a
    # quantity.
    exact: Counter = Counter()
    for lines in page_lines:
        kept = [ln.strip() for ln in lines if ln.strip()]
        exact.update(set(kept[:HEADER_BAND] + kept[-HEADER_BAND:]))
    out += [EXACT_PREFIX + ln for ln, c in exact.items()
            if c >= threshold and len(_boiler_key(ln)) > 1 and _has_letter(ln) and _boiler_key(ln) not in out]
    return out


def _has_letter(s: str) -> bool:
    return any(ch.isalpha() for ch in s)


HEADER_BAND = 3


EXACT_PREFIX = "\x00"


def is_boiler(line: str, boiler: Any, in_band: bool = True) -> bool:
    """Digit-normalised and exact-identity running lines, both only in the page's top or bottom band (D1)."""
    if not _has_letter(line) or not in_band:
        return False                                       # (C6) never a number on its own; (D1) band only
    return _boiler_key(line) in boiler or (EXACT_PREFIX + line.strip()) in boiler


_NUM_CODE = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){0,4})\.?\s+(\S.*)$")
_FIRST_TOKEN = re.compile(r"^(\S{1,12})\s+(\S.*)$")


def _is_upper_title(s: str) -> bool:
    letters = [c for c in s if c.isalpha()]
    return len(letters) >= 2 and all(c.isupper() for c in letters)


def _is_code_token(tok: str) -> bool:
    """A section code: starts with an upper-case letter, then upper-case letters, digits, dots or a slash."""
    return (tok[:1].isalpha() and tok[:1].isupper()
            and all((c.isalpha() and c.isupper()) or c.isdigit() or c in "./" for c in tok)
            and sum(c.isalpha() for c in tok) <= 5)


def detect_headings(text: str) -> List[Heading]:
    headings: List[Heading] = []
    offset = 0
    prev_line = ""
    prev_was_heading = False
    lines = text.split("\n")
    for li, line in enumerate(lines):
        stripped = line.strip()
        next_line = next((l.strip() for l in lines[li + 1:] if l.strip()), "")
        start = offset + (len(line) - len(line.lstrip()))
        end = start + len(stripped)
        offset += len(line) + 1
        if not stripped:
            prev_line = stripped
            continue
        hid = f"h{len(headings) + 1}"
        found = None
        m = _FIRST_TOKEN.match(stripped)
        if m and _is_code_token(m.group(1)) and _is_upper_title(m.group(2)) and not stripped.endswith("."):
            code = m.group(1)
            found = Heading(hid, start, end, stripped, code, level=sum(c.isalpha() or c.isdigit() for c in code))
        else:
            m = _NUM_CODE.match(stripped)
            if (m and m.group(2)[:1].isupper() and len(stripped) <= 80 and not stripped.endswith(_TERMINAL)):
                code = m.group(1)
                found = Heading(hid, start, end, stripped, code, level=code.count(".") + 1)
            elif (len(stripped) <= 60 and len(stripped.split()) <= 7 and stripped[0].isupper()
                  and not stripped.endswith(_TERMINAL)
                  and not next_line[:1].islower()
                  and (not prev_line or prev_line.endswith((".", ":")) or prev_was_heading
                       or (len(stripped.split()) <= 3 and len(stripped) <= 30 and not prev_line.endswith((",", "-"))))):
                found = Heading(hid, start, end, stripped, None, level=20)
        if found:
            headings.append(found)
        prev_was_heading = found is not None
        prev_line = stripped
    return headings


def _sentence_breaks(chunk: str) -> List[Tuple[int, int]]:
    """Split after . ! ? followed by whitespace and an upper-case letter (case, not words)."""
    out, pos, i = [], 0, 0
    while i < len(chunk):
        if chunk[i] in ".!?":
            j = i + 1
            while j < len(chunk) and chunk[j].isspace():
                j += 1
            if j > i + 1 and j < len(chunk) and chunk[j].isupper():
                out.append((pos, i + 1))
                pos = j
                i = j
                continue
        i += 1
    out.append((pos, len(chunk)))
    return out


def split_sentences(doc: SourceDocument) -> List[Sentence]:
    """Every sentence in the document, with spans. Lines inside a paragraph are joined; headings and bullets break."""
    heading_spans = {(h.start, h.end) for h in doc.headings}
    text = doc.text
    units: List[Tuple[int, int]] = []
    cur_start: Optional[int] = None
    cur_end = 0
    offset = 0
    for line in text.split("\n"):
        stripped = line.strip()
        s = offset + (len(line) - len(line.lstrip()))
        e = s + len(stripped)
        offset += len(line) + 1
        is_break = (not stripped) or (s, e) in heading_spans or stripped[:1] in _BULLETS or re.match(r"^\d+[.)]\s", stripped)
        if is_break and cur_start is not None:
            units.append((cur_start, cur_end))
            cur_start = None
        if not stripped or (s, e) in heading_spans:
            continue
        if cur_start is None:
            cur_start = s
        cur_end = e
        if stripped.endswith((".", "!", "?")):
            units.append((cur_start, cur_end))
            cur_start = None
    if cur_start is not None:
        units.append((cur_start, cur_end))
    sentences: List[Sentence] = []
    for (us, ue) in units:
        for a, b in _sentence_breaks(text[us:ue]):
            s, e = us + a, us + b
            t = text[s:e]
            if len(t.strip()) < 3:
                continue
            sentences.append(Sentence(f"{doc.doc_id}:s{len(sentences) + 1}", s, e,
                                      re.sub(r"\s+", " ", t).strip(), doc.section_id(s)))
    return sentences
