"""Check (code only): the model's answers + intake -> bundle.json and report.json.

Every ref is resolved with resolve_quote, a port of resolveQuote in app/src/lib/refs.ts, against the
LinesFile this run wrote, so a ref left in the bundle is one the app finds and boxes. A numbered quote must start and
end on the stated lines of its own page. Only a legacy quote can move to another page of the same doc. An unresolved
ref is removed and listed in the report, and its item stays.
A quote of text masked by --mask-amounts matches with each marker read as the amount printed in its place, and is
kept as printed. A quote of a word broken over two lines of a PDF is kept with the word joined.
Code computes the hours and fills the fields that need no model. On every page it counts the lines the checked quotes
cover. It joins the list of what the tender asks with the posts by id: an entry that the outline row of a post names
is taken, and an entry of work or material that no post takes is open unless the frame set it aside with a reason. A
product keeps its E-nummer only when a checked quote of it prints the digits. The tender form's fields become the
sections of the Anbud tab: a field keeps the checked quote of its label, and it is filled only by an answer whose
quote checked and never when it is a price or a percentage. For numbered fields only a supported numeric answer is
locked. The counts the calculation rests on become the first quantity table. A count is marked stated when the line
the reading names as stating it checked, and counted when code's own count of the drawing labels its quotes name
gets its number. Where code gets another number it is assumed.
A count taken from a drawing is a guide count, and so are the posts that rest on it, when the line where the tender
says that drawing is only a guide checked: the app shows it as "ca".
Two drawing pages that show one part of a floor are found by where identical labels stand on both, and a count over both
counts the places they share once.
No post, product or row of the reading's own tables shows a surer mark than holds for its number, and a post where code
counts another number gets a flag of kind motstrid with both counts.
Nothing here fails a run on content.
"""
import itertools
import re
from collections import Counter
from decimal import Decimal

from pipeline.intake import AMOUNT, MASK, READ, SHEET_UNIT, sheet_body

_WS = re.compile(r"[\t\n\v\f\r    -     　﻿]+")   # JS \s
_QUOTES = re.compile(r"[“”\"'‘’]")
_DASHES = re.compile(r"[–—]")
_BREAK = re.compile(r"\ufffe\s*")
# A digit in a label such as L1 does not start a group of thousands. Keep all decimal and grouping
# punctuation in one token, even when PDF extraction gives the separator its own box.
_NUMBER = re.compile(r"(?:(?<!\w)\d{1,3}(?:[ \u00a0\u1680\u2000-\u200a\u202f\u205f\u3000\ufeff]+\d{3}(?!\d))+"
                     r"|\d+)(?:\n?[.,]\n?\d+)*")
# Python 3.12 knows Unicode 15. Include the decimal blocks added in 16 and 17, as in the viewer.
# Translate only for finding token boundaries. The two excerpts must still contain the same characters.
_NEW_DIGITS = {start + i: str(i) for start in
               (0x10D40, 0x116D0, 0x116DA, 0x11BF0, 0x11DE0, 0x16130, 0x16D70, 0x1CCF0, 0x1E5F1) for i in range(10)}


class _WorkbookAmount:
    """Positions of numeric prices, preserving the unit and spacing on either side of the price."""
    number = re.compile(r"(?<!\d)\d+(?:[\s_]+\d{3}(?!\d))*(?:\n?[.,:]\n?\d+)*")

    def spans(self, text, *, cells=False, same_box=False):
        if cells:
            text = sheet_body(text)
        text = text.translate(_NEW_DIGITS)
        positions = None
        if "\u00ad" in text:
            positions = [i for i, c in enumerate(text) if c != "\u00ad"]
            text = text.replace("\u00ad", "")
        starts, ends = set(), set()
        for unit in SHEET_UNIT.finditer(text):
            if same_box and "\n" in unit[0]:
                continue
            if unit.lastgroup == "prefix":
                starts.add(unit.end())
            else:
                ends.add(unit.start())
        for m in self.number.finditer(text):
            if m.start() in starts or m.end() in ends:
                yield m.span() if positions is None else (positions[m.start()], positions[m.end() - 1] + 1)

    def sub(self, marker, text):
        out, prev = [], 0
        for start, end in self.spans(text):
            out.extend((text[prev:start], marker))
            prev = end
        return "".join([*out, text[prev:]])


WORKBOOK_AMOUNT = _WorkbookAmount()


def _workbook_view(pages):
    """Mask a price across wrapped boxes. Record exactly what each marker replaced in the original box.
    A long row can continue past a repeated worksheet heading. The heading is masked separately.
    """
    boxes = [[list(b) for b in page] for page in pages]
    removed = [[[] for _ in page] for page in pages]
    body = []
    for p, page in enumerate(boxes):
        for i, box in enumerate(page):
            if i == 0 and box[4].startswith("Blad: "):
                removed[p][i] = [box[4][a:b] for a, b in WORKBOOK_AMOUNT.spans(box[4])]
                box[4] = WORKBOOK_AMOUNT.sub(MASK, box[4])
            else:
                body.append((p, i, box))
    # Separate cells start with their Excel address. A break inside a cell has no new address.
    text = "\n".join(b[4] for _, _, b in body)
    spans = iter(WORKBOOK_AMOUNT.spans(text, cells=True))
    span = next(spans, None)
    offset = 0
    for p, i, box in body:
        raw, prev, parts = box[4], 0, []
        end = offset + len(raw)
        while span and span[0] < end:
            a, b = max(0, span[0] - offset), min(len(raw), span[1] - offset)
            if b > a:
                parts.extend((raw[prev:a], MASK))
                removed[p][i].append(raw[a:b])
                prev = b
            if span[1] > end:
                break
            span = next(spans, None)
        box[4] = "".join([*parts, raw[prev:]])
        offset = end + 1
    # WorkbookLines can also mark numeric formula results, percentages and currency formats.
    # Replace each once from the original, even if an explicit currency unit already matched.
    for p, i, start, stop in getattr(pages, "private_numbers", ()):
        raw = pages[p][i][4]
        boxes[p][i][4] = raw[:start] + MASK + raw[stop:]
        removed[p][i] = [raw[start:stop]]
    return boxes, removed


def workbook_boxes(pages):
    """The numbered reader's view of an XLSX LinesFile, with the original box and page indices."""
    return _workbook_view(pages)[0]


def _norm(s: str) -> str:
    return _WS.sub("", _DASHES.sub("-", _QUOTES.sub("", s.lower().replace("­", ""))))


def _inside_numbers(raw, offset=0):
    """Positions where cutting the normalised text would split a printed number. Read spaces before deleting them."""
    raw = raw.replace("\u00ad", "").translate(_NEW_DIGITS)
    previous = 0
    for token in _NUMBER.finditer(raw):
        offset += len(_norm(raw[previous:token.start()]))
        end = offset + len(_norm(token[0]))
        yield from range(offset + 1, end)
        previous, offset = token.end(), end


def _build(ls, join_hyphen: bool, numbers=None):
    text, owner, pos = "", [], []
    for i, line in enumerate(ls):
        t = _norm(line[4])
        # A word broken over two lines can be quoted joined. Never turn a range like 12- / 14 into 1214.
        if join_hyphen and text.endswith("-") and t and (
                numbers is None or (text[-2:-1].isalpha() and t[0].isalpha())):
            text = text[:-1]
            owner.pop()
            pos.pop()
        if numbers is not None:
            # Include one adjacent character on each side so "14." / "50" and "14" / ".50"
            # share the same boundaries as "14" / "." / "50". A bare newline never joins digits.
            left = ls[i - 1][4][-1:] if i else ""
            right = ls[i + 1][4][:1] if i + 1 < len(ls) else ""
            numbers.update(_inside_numbers(f"{left}\n{line[4]}\n{right}", len(text) - len(_norm(left))))
        owner += [i] * len(t)
        pos += range(len(t))
        text += t
    return text, owner, pos


def _occurrence(text, owner, target, last, numbers, expected, single):
    """First legacy match, or the unique match spanning both ends of a numbered range."""
    at = text.find(target)
    if numbers is None:
        return at
    found = -1
    while at >= 0 and owner[at] == 0:
        end = at + len(target)
        # A PDF can put each character in a separate box. Never combine "Rum 1" and "4 st" into "14 st".
        if (owner[end - 1] == last and at not in numbers and end not in numbers
                and all((i in numbers) == (i - at in expected)
                        or (owner[i] != owner[i - 1] and owner[i] in single and owner[i - 1] in single)
                        for i in range(at + 1, end))):
            if found >= 0:
                return -1
            found = at
        at = text.find(target, at + 1)
    return found


def quote_span(lines, page, quote: str, line=None, end_line=None):
    """Zero-based line -> [first char, last char]. Page and optional inclusive bounds are 1-based, as in refs.ts."""
    if type(page) is not int or not 1 <= page <= len(lines) or not quote:
        return None
    target = _norm(quote)
    if not target:
        return None
    ls, offset = lines[page - 1], 0
    anchored = line is not None or end_line is not None
    if anchored:
        if type(line) is not int or type(end_line) is not int or not 1 <= line <= end_line <= len(ls):
            return None
        offset, ls = line - 1, ls[line - 1:end_line]
    expected = set(_inside_numbers(quote)) if anchored else None
    single = {i for i, box in enumerate(ls) if len(_norm(box[4])) == 1} if anchored else None
    for join_hyphen in (True, False):
        numbers = set() if anchored else None
        text, owner, pos = _build(ls, join_hyphen, numbers)
        at = _occurrence(text, owner, target, len(ls) - 1, numbers, expected, single)
        if at < 0:
            continue
        span = {}
        for k in range(at, at + len(target)):
            i, c = owner[k] + offset, pos[k]
            span[i] = [c, c] if i not in span else [span[i][0], c]
        return span
    return None


def resolve_quote(lines, page, quote: str, line=None, end_line=None):
    """Rects [x, y, w, h] of the quote on the 1-based page, or None; the same rules and arithmetic as refs.ts."""
    span = quote_span(lines, page, quote, line, end_line)
    if span is None:
        return None
    rects = []
    for i in sorted(span):
        c0, c1 = span[i]
        x, y, w, h, t = lines[page - 1][i]
        n = len(_norm(t)) or 1
        if c0 == 0 and c1 >= n - 1:
            rects.append([x, y, w, h])
            continue
        pad = 1.2 / n
        a, b = max(0, c0 / n - pad), min(1, (c1 + 1) / n + pad)
        rects.append([x + w * a, y, max(w * (b - a), min(w, 1.2)), h])
    return rects


# ---- refs ----

def checked_list(results, positional):
    """Keep row then column for a form field. A later source cannot take over an earlier one's role."""
    if positional:
        return list(itertools.takewhile(bool, results))
    return [r for r in results if r]


def _assume(item, reason):
    item["lvl"] = "A"
    item["quantityReason"] = reason


def _numbered(refs):
    return isinstance(refs, list) and any(isinstance(r, dict) and "line" in r for r in refs)


_SIGNS = frozenset("+-−–—")


def _label_char(c):
    return c.isalnum() or c == "_"


def _quantity_break(left, right):
    """A decimal may cross one box boundary, but never a new row or a separate column.

    PDF boxes use percentages of the page. A punctuation mark can be shorter than
    either digit. Require vertical overlap and a small forward gap in reading order.
    """
    x, y, w, h = left[:4]
    u, v, _, height = right[:4]
    overlap = min(y + h, v + height) - max(y, v)
    if overlap > 0 and u >= x and abs(u - x - w) <= max(h, height):
        return "\n"
    return "\n\n"


def _context(ref, lines, *, quantity=False):
    """Return original text and the exclusive bounds of the checked excerpt within it.

    Only the excerpt can supply evidence. Surrounding text can disqualify a cut token but cannot
    supply a missing number. Do not store any of this extra source text in the answer or bundle.
    """
    if lines is None or "line" not in ref:
        before, quoted, after = "", ref["q"], ""
    else:
        pages = lines.get(ref["d"], [])
        span = quote_span(pages, ref["p"], ref["q"], ref["line"], ref["endLine"])
        if not span and MASK in ref["q"]:
            # Closing can receive the original LinesFile with an already masked reference.
            pages = workbook_boxes(pages)
            span = quote_span(pages, ref["p"], ref["q"], ref["line"], ref["endLine"])
        if not span:
            return "", 0, 0
        page = pages[ref["p"] - 1]
        before, quoted, after = _excerpt(page, span, quantity=quantity)
        # A comma may occupy a box by itself. Retain the digits on its far side even for a cropped quote.
        first, last = min(span), max(span)
        for i in range(first - 1, max(-1, first - 3), -1):
            gap = _quantity_break(page[i], page[i + 1]) if quantity else "\n"
            before = page[i][4] + gap + before
        for i in range(last + 1, min(len(page), last + 3)):
            gap = _quantity_break(page[i - 1], page[i]) if quantity else "\n"
            after += gap + page[i][4]
    before, quoted, after = (s.replace("\u00ad", "").replace("\ufeff", " ") for s in (before, quoted, after))
    text = before + quoted + after
    # Wrapped workbook amounts are already masked. For other sources exclude prices in the same box,
    # without letting "67 kr" on a previous line take the genuine "67 m" on the next. Keep all offsets.
    visible = list(text)
    for a, b in WORKBOOK_AMOUNT.spans(text, cells=True, same_box=True):
        visible[a:b] = "×" * (b - a)
    return "".join(visible), len(before), len(before) + len(quoted)


def _decimal(token):
    """Read a complete _NUMBER token. Do not choose between 1.234 and 1234 for a lone triple."""
    s = _norm(token)
    separators = [c for c in s if c in ".,"]
    if not separators:
        return Decimal(s)
    if len(separators) == 1:
        whole, fraction = s.split(separators[0])
        if len(whole) <= 3 and len(fraction) == 3 and Decimal(whole) != 0:
            return None
        return Decimal(whole + "." + fraction)
    # With several punctuation marks, every group after the first must contain three digits.
    # A final, different separator can introduce a decimal fraction.
    group = separators[0]
    integer, fraction = s, ""
    if separators[-1] != group:
        integer, _, tail = s.rpartition(separators[-1])
        fraction = "." + tail
    groups = integer.split(group)
    if len(groups[0]) > 3 or any(len(g) != 3 or not g.isdecimal() for g in groups[1:]):
        return None
    return Decimal("".join(groups) + fraction)


def _stated(refs, quantity, lines=None, *, percent=False):
    """Compare exact printed decimal values, never substrings, label digits or inferred word meanings."""
    if type(quantity) not in (int, float, Decimal):
        return False
    expected = Decimal(str(quantity))
    if percent:
        expected *= 100  # a post rate of 0.15 must be printed as 15 %
    for r in refs:
        text, start, end = _context(r, lines, quantity=True)
        text = text.translate(_NEW_DIGITS)
        # A prefixed code can also span boxes. Exclude its digits without assembling an article
        # number from independent lines (checked_enr still requires one printed token).
        articles = [a.span() for a in _ENR.finditer(text.replace("\n", " "))
                    if a[0][0] in "Ee" or (not a[0].isdecimal() and "\n" not in text[a.start():a.end()])]
        for token in _NUMBER.finditer(text):
            if token.start() < start or token.end() > end:
                continue
            if any(a < token.end() and token.start() < b for a, b in articles):
                continue  # no part of an E-number, including the final pair, is a stated quantity
            value = _decimal(token[0])
            if value is None or value.copy_abs() != expected.copy_abs():
                continue
            before, after = text[:token.start()], text[token.end():]
            if _label_char(before[-1:]) or _label_char(after[:1]):
                continue
            if ((len(before) >= 2 and before[-2].isdecimal() and before[-1] in "/:-–—")
                    or (len(after) >= 2 and after[1].isdecimal() and after[0] in "/:-–—")):
                continue  # a component of a date, range, ratio or identifier
            prefix = before.rstrip()
            sign = prefix[-1:]
            if sign in _SIGNS:
                if len(prefix) <= start:
                    continue
                if sign != "+":
                    value = value.copy_negate()
            suffix = after.lstrip()
            if percent != suffix.startswith("%") or (percent and len(text) - len(suffix) >= end):
                continue
            if value == expected:
                return True
    return False


def quantity_evidence(kind, given, checked):
    """A missing quantity source makes the number an assumption. Do not lose the work or change its quantity.
    Scope refs can also state the quantity. If the reader cited different evidence for it, only that evidence counts.
    """
    if kind == "tallies" and given.get("src") and not checked.get("src") and given.get("n") is not None:
        checked["quantityReason"] = "Källan till det angivna antalet kunde inte verifieras."
    if kind not in ("posts", "products", "tables") or given.get("lvl") not in ("B", "R"):
        return
    key = "qtyRefs" if kind == "posts" and given.get("qtyRefs") else "refs"
    if not checked.get(key) or len(checked[key]) != len(given[key]):
        _assume(checked, "En källa till mängden saknas eller kunde inte verifieras.")


def _excerpt(page, span, *, quantity=False):
    """Split the boundary boxes at the first and last printed characters, keeping punctuation and line breaks."""
    first, last = min(span), max(span)
    parts = [ln[4] for ln in page[first:last + 1]]
    start = [i for i, c in enumerate(parts[0]) for _ in _norm(c)][span[first][0]]
    end = [i for i, c in enumerate(parts[-1]) for _ in _norm(c)][span[last][1]]
    if start and _QUOTES.fullmatch(parts[0][start - 1]):
        start -= 1
    if _QUOTES.fullmatch(parts[-1][end + 1:end + 2]):
        end += 1
    before, after = parts[0][:start], parts[-1][end + 1:]
    parts[-1] = parts[-1][:end + 1]
    parts[0] = parts[0][start:]
    if quantity:
        for i in range(1, len(parts)):
            parts[i] = _quantity_break(page[first + i - 1], page[first + i]) + parts[i]
        return before, "".join(parts), after
    return before, "\n".join(parts), after


def _original(page, span):
    return _excerpt(page, span)[1]


def unique_lines(pages, page: int, quote: str) -> tuple[int, int] | None:
    """Derive line numbers only when the unnumbered and numbered checks select one exact occurrence."""
    span = quote_span(pages, page, quote)
    if not span:
        return None
    printed = pages[page - 1]
    target = _norm(quote)
    # The ordinary resolver accepts both forms of a word broken over two lines.
    for join_hyphen in (True, False):
        text = _build(printed, join_hyphen)[0]
        start = text.find(target)
        if start < 0 or text.find(target, start + 1) >= 0:
            return None
    first, last = min(span) + 1, max(span) + 1
    if quote_span(pages, page, quote, first, last) != span:
        return None  # includes cuts through a printed number
    before, exact, after = _excerpt(printed, span)
    if (exact.split() != quote.split() or (_label_char(before[-1:]) and _label_char(exact[:1]))
            or (_label_char(after[:1]) and _label_char(exact[-1:]))):
        return None
    return first, last


def anchored(ref, pages, *, keep_mask: bool, redact: bool = False, views=None):
    """Match only the precise indicated occurrence. Only a final bundle may restore masked amounts."""
    if not isinstance(ref.get("q"), str):
        return None
    p, first, last = ref.get("p"), ref.get("line"), ref.get("endLine")
    if (type(p) is not int or not 1 <= p <= len(pages) or type(first) is not int or type(last) is not int
            or not 1 <= first <= last <= len(pages[p - 1])):
        return None
    region = pages[p - 1][first - 1:last]
    q = _BREAK.sub("", ref["q"])
    redacted = None
    if redact or MASK in q:
        # The masked view must identify one occurrence even if the underlying amounts differ. Keep that
        # exact view in every intermediate answer, including excerpts that stop immediately after a marker.
        if any(MASK in box[4] for box in region):
            return None  # a literal marker in the original cannot safely be expanded
        if views is None:
            views = {}
        if ref["d"] not in views:
            views[ref["d"]] = _workbook_view(pages)
        boxes, removed = views[ref["d"]]
        masked = boxes[p - 1][first - 1:last]
        visible = quote_span([masked], 1, q, 1, len(region))
        if not visible:
            return None
        redacted = _original(masked, visible)
        # Restore only the marker at this exact position. Trying earlier amounts can select a different
        # number on the same row if the excerpt ends before the currency unit.
        if MASK in redacted:
            skipped = _norm(masked[0][4])[:visible[0][0]].count(_norm(MASK))
            amounts = [a for cell in removed[p - 1][first - 1:last] for a in cell]
            head, *tails = redacted.split(MASK)
            if skipped + len(tails) > len(amounts):
                return None
            q = head + "".join(amounts[skipped + i] + t for i, t in enumerate(tails))
    span = quote_span([region], 1, q, 1, len(region))
    if not span:
        return None
    return p, redacted if keep_mask and redacted else _original(region, span)


def _printed(page, q: str):
    """Legacy placement. U+FFFE marks a line break in PDF text. The printed lines leave it out."""
    q = _BREAK.sub("", q)
    k = q.count(MASK)
    if not k:
        return q if resolve_quote([page], 1, q) else None
    amounts = [a for line in page for a in AMOUNT.findall(line[4])]
    head, *tails = q.split(MASK)
    for s in range(len(amounts) - k + 1):
        printed = head + "".join(a + t for a, t in zip(amounts[s:s + k], tails, strict=True))
        if resolve_quote([page], 1, printed):
            return printed
    return None


def place(ref, lines, *, views=None):
    """(page, quote as printed there) of the ref: its own page first, then the doc's other pages in order."""
    # Numbered references must resolve in place, before any legacy page search.
    if not isinstance(ref, dict) or not isinstance(ref.get("q"), str) or not isinstance(ref.get("d"), str):
        return None
    pages = lines.get(ref["d"])
    if not pages:
        return None
    if "line" in ref or "endLine" in ref:
        return anchored(ref, pages, keep_mask=False, views=views)
    own = [ref["p"]] if isinstance(ref.get("p"), int) and 1 <= ref["p"] <= len(pages) else []
    order = own + [n for n in range(1, len(pages) + 1) if n not in own]
    return next(((n, q) for n in order if (q := _printed(pages[n - 1], ref["q"]))), None)


def unplaced(kind, item, ref):
    """The report's entry of a ref of item, of the bundle key kind, that resolves nowhere, and why."""
    return {"kind": kind, "item": item, "ref": ref,
            "why": "quote not found" if isinstance(ref, dict) and ref.get("q") else "no quote"}


def verify_refs(node, lines, tally, dropped, cited, kind, item=None, *, views=None, pending=None):
    """Keep each ref under refs, qtyRefs, src or guide that resolves and list it in cited with its line bounds.
    Drop the rest. A src or guide of null is no ref: it goes without a note. A kept
    ref loses the label the model wrote on it, so the app names it by its document and page, never by the reading's
    code."""
    if isinstance(node, list):
        for x in node:
            verify_refs(x, lines, tally, dropped, cited, kind, item, views=views, pending=pending)
        return
    if not isinstance(node, dict):
        return
    item = node.get("nr") or node.get("id") or node.get("k") or node.get("label") or item

    def keep(ref):
        found = place(ref, lines, views=views)
        if found is None:
            dropped.append(unplaced(kind, item, ref))
            return False
        page, printed = found
        tally["verified" if page == ref.get("p") else "moved"] += 1
        ref["p"] = page
        ref.pop("label", None)
        if "line" in ref:
            ref.pop("r", None)  # explicit rectangles must never override a checked quote
            if pending is not None:
                ref.pop("partialLabel", None)
                pending.append((kind, ref, printed))
        if pending is None or "line" not in ref or MASK not in ref["q"]:
            ref["q"] = printed
        cited.append((kind, ref["d"], page, printed, ref.get("line"), ref.get("endLine")))
        return True

    given = node.copy()
    numbered = False
    for key in ("refs", "qtyRefs"):
        if isinstance(refs := node.get(key), list):
            numbered |= any(isinstance(r, dict) and ("line" in r or "endLine" in r) for r in refs)
            positional = numbered and kind == "form" and "label" in node
            node[key] = checked_list([r if keep(r) else None for r in refs], positional)
    if numbered:
        quantity_evidence(kind, given, node)
    if "src" in node and (node["src"] is None or not keep(node["src"])):
        del node["src"]
    if "guide" in node and (node["guide"] is None or not keep(node["guide"])):
        del node["guide"]
    for key, value in node.items():
        if kind == "tables" and key == "cells":  # arbitrary column names, never source fields
            continue
        if key not in ("refs", "qtyRefs", "src", "guide"):
            verify_refs(value, lines, tally, dropped, cited, kind, item, views=views, pending=pending)


# ---- coverage: what the result cites on each page ----

BY = ("posts", "krav", "flags", "other")      # what quotes a page: these bundle keys, and every other key as other


def cited_lines(lines, cited, dup):
    """The lines the checked quotes cover, {(doc, page): {line index}}, and the quotes on each page by what quotes them,
    {(doc, page): {BY: count}}. cited holds (kind, doc, page, quote, line, endLine); dup maps a duplicate page
    (doc, page) to its original, where its quotes count."""
    used, by = {}, {}
    for kind, d, p, q, *bounds in cited:
        d, p = dup.get((d, p), (d, p))
        span = quote_span(lines[d], p, q, *bounds)
        if span is None:
            continue
        used.setdefault((d, p), set()).update(span)
        counts = by.setdefault((d, p), dict.fromkeys(BY, 0))
        counts[kind if kind in counts else "other"] += 1
    return used, by


def coverage(docs, lines, cited, dup):
    """Write on each page of docs what code counts there, and return the run's totals. cited and dup as in
    cited_lines."""
    used, by = cited_lines(lines, cited, dup)
    total = dict.fromkeys(("pages", "lines", "lines_used"), 0)
    for doc in docs:
        for n, page in enumerate(doc["pages"], 1):
            key = (doc["id"], n)
            if key in dup:
                page["duplicateOf"] = {"d": dup[key][0], "p": dup[key][1]}
                continue
            ls, u = lines[doc["id"]][n - 1], used.get(key, set())
            page.update(lines=len(ls), used=len(u), by=by.get(key, dict.fromkeys(BY, 0)))
            total["pages"] += 1
            total["lines"] += len(ls)
            total["lines_used"] += len(u)
    return total


# ---- the list of what the tender asks, joined with the posts ----

PRICED = ("arbete", "material")     # the kinds of entry that a post takes, or that is set aside with a reason


def is_open(entry) -> bool:
    """An entry of work or material that no post takes and that was not set aside: the check step gives it status
    'fraga' and no posts."""
    return entry.get("status") == "fraga" and not entry.get("posts")


def take(krav, posts, outline, aside):
    """Join the entries with the posts by id and return the counts. The frame's outline row with a post's nr names the
    entries the post takes; they get that post. A krav key the posts request wrote on a post is dropped, as the post
    has no such field. An entry a post takes is 'kalkyl'. One that no post takes gets the frame's reason from aside as
    why: 'ej', and it is set aside. Without a reason, an entry of a PRICED kind is open ('fraga'), another party's is
    'ej' and every other is 'info'."""
    ids, nrs = {k["id"] for k in krav}, {str(p.get("nr")) for p in posts}
    for p in posts:
        p.pop("krav", None)
    takers, unknown = {}, 0
    for row in outline:
        named = row.get("krav") if isinstance(row, dict) and str(row.get("nr")) in nrs else None
        for k in named if isinstance(named, list) else []:
            if str(k) in ids:
                takers.setdefault(str(k), []).append(str(row["nr"]))
            else:
                unknown += 1
    why = {str(a["id"]): a["why"] for a in aside if isinstance(a, dict) and a.get("id") and a.get("why")}
    counts = {"entries": len(krav), "taken": 0, "set_aside": 0, "open": 0, "unknown_ids_named": unknown, "kinds": {}}
    for k in krav:
        kind = str(k.get("cat") or "")
        counts["kinds"][kind] = counts["kinds"].get(kind, 0) + 1
        k["posts"] = list(dict.fromkeys(takers.get(k["id"], [])))
        if k["posts"]:
            k["status"] = "kalkyl"
            counts["taken"] += 1
        elif k["id"] in why:
            k["status"], k["why"] = "ej", str(why[k["id"]])
            counts["set_aside"] += 1
        elif kind in PRICED:
            k["status"] = "fraga"
            counts["open"] += 1
        else:
            k["status"] = "ej" if kind == "annans" else "info"
    return counts


# ---- the purchase list ----

def digits(s) -> str:
    return "".join(c for c in str(s) if c.isdigit())


_ENR = re.compile(r"(?<!\w)(?<!\d[.,])(?:[Ee][^\S\r\n]*)?"
                  r"([0-9]{7}|[0-9]{2}[^\S\r\n]+[0-9]{3}[^\S\r\n]+[0-9]{2})(?!\w|[.,]\d)")


def checked_enr(product, lines=None) -> str:
    """The seven digits must occur together in one quote, as one number or in the printed 2-3-2 format.
    Pass lines when checking numbered references so a cut label cannot masquerade as an article code.
    """
    code = str(product.get("enr") or "").strip()
    if not _ENR.fullmatch(code):
        return ""
    n = digits(code)
    for ref in product.get("refs") or []:
        text, start, end = _context(ref, lines)
        for token in _ENR.finditer(text):
            if token.start(1) < start or token.end() > end or digits(token[0]) != n:
                continue
            if text[:token.start()].rstrip()[-1:] in _SIGNS or text[token.end():].lstrip().startswith("%"):
                continue
            if any(num.start() < token.start(1) < num.end() or num.start() < token.end() < num.end()
                   for num in _NUMBER.finditer(text)):
                continue
            return n
    return ""


def printed_enr(products, lines=None):
    """Keep a product's E-nummer only when its digits stand in a checked quote of its refs, and return how many were
    kept and which were dropped. Run it after the refs are checked."""
    kept, dropped = 0, []
    for p in products:
        if not isinstance(p, dict) or "enr" not in p:
            continue
        n = digits(p["enr"])
        refs = p.get("refs") or []
        supported = checked_enr(p, lines) if _numbered(refs) else n and any(n in digits(r.get("q")) for r in refs)
        if supported:
            kept += 1
        else:
            dropped.append({"item": p.get("id"), "enr": p.pop("enr")})
    return {"kept": kept, "dropped": dropped}


# ---- the counts the calculation rests on ----

def label_index(labels) -> dict:
    """{(doc, page): {label: [[x, y], ...]}} of code's label index as b/labels.json holds it ({doc: {page: ...}}): each
    page of A3 or larger, without the rows of its legend. A page whose text is drawn as curves has no label."""
    return {(doc, int(p)): found for doc, pages in labels.items() for p, found in pages.items()}


OVERLAP_TOL = 0.002   # a place lands within this share of the larger page's long side: twice the index's rounding


def _land(a, b, cells, t, lo, hi, tol):
    """(i, j) for each place a[i] that, moved by t, stands in the box lo, hi and lands within tol on the nearest place
    b[j] of its label not taken, as cells holds b by label and square of side tol; None as soon as one of them lands
    on nothing. A place outside the box lands on nothing."""
    taken, pairs = set(), []
    for i, (lab, x, y, _) in enumerate(a):
        x, y = x + t[0], y + t[1]
        if not (lo[0] <= x <= hi[0] and lo[1] <= y <= hi[1]):
            continue
        near = [(max(abs(x - b[j][1]), abs(y - b[j][2])), j) for di in (-1, 0, 1) for dj in (-1, 0, 1)
                for j in cells.get((lab, x // tol + di, y // tol + dj), ()) if j not in taken]
        if not near or (best := min(near))[0] > tol:
            return None
        taken.add(best[1])
        pairs.append((i, best[1]))
    return pairs


def _shared(a, b, tol):
    """The pairs of places of a and b that stand on both where the pages overlap, by the rules of overlaps, or []. A
    label printed n times on both pages gives n * n moves, so a move is left at the first place in the area both pages
    then cover that lands on nothing, and a place looks for its partner only next to where it lands."""
    in_b, cells = {}, {}
    for j, (lab, x, y, _) in enumerate(b):
        in_b.setdefault(lab, []).append((x, y))
        cells.setdefault((lab, x // tol, y // tol), []).append(j)
    moves = ((bx - x, by - y) for lab, x, y, _ in a for bx, by in in_b.get(lab, ()))
    ends = [[f(v[k] for v in vs) for k in (1, 2)] for vs in (a, b) for f in (min, max)]   # a's box, then b's
    for t in (t for t in moves if max(map(abs, t)) > tol):
        # the area both pages cover: the box of a's places moved, cut by b's, grown by tol
        lo = [max(ends[0][k] + t[k], ends[2][k]) - tol for k in (0, 1)]
        hi = [min(ends[1][k] + t[k], ends[3][k]) + tol for k in (0, 1)]
        pairs = _land(a, b, cells, t, lo, hi, tol)   # None where a place of a there lands on nothing
        if pairs is None or len({a[i][0] for i, _ in pairs}) < 2 or len(pairs) >= max(len(a), len(b)):
            continue
        if len(pairs) == sum(lo[0] <= x <= hi[0] and lo[1] <= y <= hi[1] for _, x, y, _ in b):   # and each of b's
            return pairs
    return []


def overlaps(intake, labels) -> dict:
    """{doc: {page: {"d": doc, "p": page, "at": {label: [[x, y], ...]}}}}, as b/overlaps.json holds it: each drawing
    page that shows one part of a floor with an earlier page, that page, and the places here of the labels that stand
    on both, as the label index labels holds them. That two pages show one part of a floor comes from where identical
    labels stand on both, never from a sheet's title. Each pair of identical labels, one on each page, gives a move
    of one page onto the other in pt, no turn and no scale, and a place lands on a place of the same label within
    OVERLAP_TOL. The pages overlap at a move where
    - the move is not zero: a move of zero lands what two sheets print at the same place, as a title block or a
      legend, and on another tender a ground floor and an upper floor shared only their legend;
    - places of two different labels land: two sections of one house each print one label twice at their edges;
    - in the area both pages then cover, the box of the earlier page's places moved cut by the box of the later
      page's, every place of either page lands: on the school a move maps one classroom on a like classroom of the
      other part, where the rest of that area does not match;
    - some place of either page lands on nothing: two floors that look alike land every place at one move;
    and neither page overlaps another page so: labels alone cannot tell which one shows the same floor, as a top floor
    and a normal floor share their pipe stacks and the flats of two houses share a bathroom. A copy of a page
    (duplicate_of) is its original. On the 32 tenders on disk this keeps 3 pairs, each two parts of one floor; on the
    school the two parts of one house share a luminaire and a sensor, which code counted on both."""
    index = label_index(labels)
    pages = [((f["id"], pg["p"]), (pg["w"], pg["h"])) for f in intake["files"] for pg in f["pages"]
             if not pg.get("duplicate_of") and index.get((f["id"], pg["p"]))]
    places = {k: [(lab, x * w / 100, y * h / 100, [x, y]) for lab, at in index[k].items() for x, y in at]
              for k, (w, h) in pages}
    kept = []
    for (ka, sa), (kb, sb) in itertools.combinations(pages, 2):
        if pairs := _shared(places[ka], places[kb], OVERLAP_TOL * max(*sa, *sb)):
            kept.append((ka, kb, pairs))
    partners = Counter(k for ka, kb, _ in kept for k in (ka, kb))
    out = {}
    for ka, kb, pairs in kept:
        if partners[ka] == partners[kb] == 1:
            at = {}
            for _, j in pairs:
                lab, _, _, xy = places[kb][j]
                at.setdefault(lab, []).append(xy)
            out.setdefault(kb[0], {})[str(kb[1])] = {"d": ka[0], "p": ka[1], "at": at}
    return out


def drawing_counts(refs, index, dup, overlap) -> dict:
    """The drawing pages refs quote, {(doc, page): {label: hits}}, a duplicate page as its original. A quote names
    labels when each of its words is a label of the page's index. Each label that a quote names alone is counted on
    every page where a quote of refs names labels, where the page holds it: on the school a line of two luminaires
    quoted one of them on four sheets and the other on a fifth, each also stands on sheets quoted for the other, and
    code counted 30 of the 35 the label list holds. A label that no quote names alone is not counted: on the school a
    line quoted a row of four of its luminaires and one of another kind. A page where no quote names labels is empty,
    and code has no count there: on the school a line for taking down the old luminaires quoted a note on one sheet,
    which also prints the new luminaire the line quotes on another. Where refs quote two pages that overlap, as overlap
    (overlaps) says, and count a label on both, the later page leaves out the places of it that stand on both. The
    rules of drawingCount in app/src/lib/marks.ts."""
    out, alone, named = {}, set(), set()
    for r in refs:
        key = dup.get((r["d"], r["p"]), (r["d"], r["p"]))
        if key not in index:
            continue
        out.setdefault(key, {})
        if r.get("partialLabel"):
            continue
        words = set(str(r.get("q") or "").split())
        if words and words <= index[key].keys():
            named.add(key)
            if len(words) == 1:
                alone |= words
    for key in named:
        out[key].update((w, len(index[key][w])) for w in alone & index[key].keys())
    for d, pages in overlap.items():
        for p, o in pages.items():
            key, other = (d, int(p)), (o["d"], o["p"])
            for w in out.get(key, {}).keys() & out.get(other, {}).keys():
                out[key][w] -= len(o["at"].get(w, ()))
    return out


def code_count(sheets) -> int | None:
    """What code counts over every page, or None when it has no count on one of them."""
    return sum(sum(s.values()) for s in sheets.values()) if sheets and all(sheets.values()) else None


def count_table(rows, nrs, index, dup, overlap, lines=None):
    """The counts the calculation rests on, as a table, and how many have each mark. A count is unknown (SM) without a
    number. Where code counts the labels its quotes name on the drawing pages they quote, with drawing_counts, and gets
    another number, it is the reading's own (A) and shows code's number beside its own. Otherwise it is stated (B) when
    src, the line the reading says states it in digits or in words, checked, and counted (R) when code gets its number.
    Every other count is A: on a tender with an AF the reading listed 10 risers, as counted, where the sketch prints 11.
    A count keeps the posts that exist. A count taken from a drawing, one with a number that quotes a drawing page and
    that no line states, is a guide count when guide, the line where the tender says that drawing is only a guide,
    checked, and so is each post it names: on the school the frame description says the plans are a guide and the
    contractor verifies and adapts, and the sensor counts read as counted. Such a count can move either way. A count
    without a number is none: on the school a list of rooms quoted a plan and named an hours post. The guide counts are
    {"counts": {row id: guide}, "posts": {post nr: [guide, ...]}}, b/guides.json; the mark stays. Run it after the refs
    are checked."""
    out, marks, guided = [], {"B": 0, "R": 0, "A": 0, "SM": 0}, {"counts": {}, "posts": {}}
    for r in rows:
        what = str(r.get("what") or "").strip() if isinstance(r, dict) else ""
        if not what:
            continue
        n, src = r.get("n"), r.get("src") if isinstance(r.get("src"), dict) else None
        n = n if isinstance(n, int | float) and not isinstance(n, bool) else None
        refs = ([src] if src else []) + [x for x in r.get("refs") or [] if x != src]
        sheets = drawing_counts(refs, index, dup, overlap)
        drawn = code_count(sheets)
        stated = src and ("line" not in src or _stated([src], n, lines))
        lvl = ("SM" if n is None else "A" if drawn not in (None, n) else "B" if stated else "R" if drawn == n else "A")
        marks[lvl] += 1
        posts = [str(p) for p in r.get("posts") or [] if str(p) in nrs] if isinstance(r.get("posts"), list) else []
        cells = {"what": what, **({} if n is None else {"n": n}),
                 **({"drawn": drawn} if drawn is not None and drawn != n else {}),
                 "how": str(r.get("how") or "").strip()}
        out.append({"id": f"n{len(out) + 1}", "cells": cells, "lvl": lvl, "refs": refs,
                    **({"posts": posts} if posts else {})})
        if lvl == "A":
            if _numbered(refs) and (src or drawn is not None):
                _assume(out[-1], _quantity_reason(n, drawn))
            elif r.get("quantityReason"):
                _assume(out[-1], r["quantityReason"])
        if isinstance(guide := r.get("guide"), dict) and sheets and not stated and n is not None:
            guided["counts"][out[-1]["id"]] = guide
            for nr in posts:
                if guide not in (held := guided["posts"].setdefault(nr, [])):
                    held.append(guide)
        if guide and "part" in r and guide not in refs:
            # Keep the qualification for review even on a stated part, outside the count evidence above.
            refs.append(guide)
    other = any("drawn" in r["cells"] for r in out)
    table = {"id": "counts", "title": "Antal som kalkylen bygger på",
             "cols": [{"k": "what", "label": "Vad"}, {"k": "n", "label": "Antal", "num": True},
                      *([{"k": "drawn", "label": "Ritningen visar", "num": True}] if other else []),
                      {"k": "how", "label": "Hur"}],
             "rows": out}
    return (table if out else None), {"stated": marks["B"], "counted": marks["R"], "worked_out": marks["A"],
                                      "unknown": marks["SM"]}, guided


def _quantity_reason(q, drawn, *, counted=False):
    if q is None:
        return "Mängden saknas."
    if drawn is not None and drawn != q:
        return f"Ritningen ger {drawn:g}. Kalkylen behåller {q:g} som antagande."
    if counted:
        return "Antalet kunde inte bekräftas genom en oberoende räkning."
    return "Den angivna mängden kunde inte verifieras som ett eget tal i citatet."


def post_marks(posts, rows, index, dup, overlap, lines=None, *, sums=None):
    """Lower each post that shows a surer mark than holds for its number. A post's quantity is counted (R) only when
    code's count of the labels its quantity quotes, by the rule of count_table, gets its number. A post at B or R is
    the reading's own (A) where code counts another number, where it is R and code has no count, and where the counts
    table holds its number at A: on the school a post said 23 motion sensors, counted, while code counted 28 and the
    table held 23 as assumed. A verified sum has its own check against each stated part instead."""
    held = {}
    for r in rows:
        if r["lvl"] == "A":
            for nr in r.get("posts") or []:
                held.setdefault(nr, set()).add(r["cells"]["n"])
    for p in posts:
        if not isinstance(p, dict) or p.get("lvl") not in ("B", "R"):
            continue
        if sums and (calculation := sums.get(p["nr"])):
            if calculation["status"] != "supported":
                _assume(p, calculation["reason"])
            continue
        q = p.get("q")
        refs = p.get("qtyRefs") or p.get("refs") or []
        counted = p["lvl"] == "R"
        assumed = type(q) in (int, float) and q in held.get(str(p.get("nr")), ())
        if not _numbered(refs):
            # Legacy evidence used only explicit quantity sources, and left percentage rates untouched.
            if type(q) in (int, float) and p.get("unit") != "%":
                sources = p["qtyRefs"] if isinstance(p.get("qtyRefs"), list) else []
                drawn = code_count(drawing_counts(sources, index, dup, overlap))
                if drawn not in (None, q) or (counted and drawn is None) or assumed:
                    p["lvl"] = "A"
            continue
        if p.get("unit") == "%":
            if counted or not _stated(refs, p.get("t"), lines, percent=True):
                _assume(p, "Procentsatsen kunde inte verifieras i citatet.")
            continue
        sheets = drawing_counts(refs, index, dup, overlap)
        if sheets and not p.get("qtyRefs"):
            p["qtyRefs"] = refs  # show the same count in the app and in count_flags
        drawn = code_count(sheets)
        supported = drawn == q if counted else _stated(refs, q, lines)
        if q is None or drawn not in (None, q) or not supported:
            _assume(p, _quantity_reason(q, drawn, counted=counted))
        elif assumed:
            _assume(p, "Antalet i mängdunderlaget är ett antagande.")


def count_flags(posts, index, dup, overlap) -> list:
    """A flag of kind motstrid for each post where code's count of the labels its quantity quotes, by the rule of
    count_table, is another number than the post's quantity. It names the post and both counts, and carries the post's
    qtyRefs. It says that the two differ, not which is right: on the school 3 of the 35 lines that quote a drawing
    differed, and only their mark said so."""
    out = []
    for p in (p for p in posts if isinstance(p, dict)):
        refs = p["qtyRefs"] if isinstance(p.get("qtyRefs"), list) else []
        drawn, q, nr = code_count(drawing_counts(refs, index, dup, overlap)), p.get("q"), str(p.get("nr"))
        if drawn is None or drawn == q:
            continue
        has = f"{q:g} {p.get('unit') or ''}".strip() if isinstance(q, int | float) else "ingen mängd"
        line = f"{nr} {p.get('name') or ''}".strip()
        out.append({"id": f"count-{nr}", "kind": "motstrid",
                    "title": f"{line}: koden räknar {drawn:g}, läsningen har {has}",
                    "desc": f"Koden räknar etiketterna som mängden citerar, på varje ritningsblad den citerar, och får "
                            f"{drawn:g}. Läsningen har {has}.",
                    "refs": [dict(r) for r in refs], "posts": [nr]})
    return out



def _cites_material(article: dict, requirement: dict) -> bool:
    if (article["d"], article["p"]) != (requirement["d"], requirement["p"]):
        return False
    start = requirement["line"] - article["line"]
    stop = requirement["endLine"] - article["line"] + 1
    lines = article["q"].split("\n")
    return (0 <= start < stop <= len(lines) == article["endLine"] - article["line"] + 1
            and lines[start:stop] == requirement["q"].split("\n"))


def place_marks(products, tables, posts, index, dup, overlap, lines=None, *, sums=(), krav=()):
    """Lower each product and each row of the reading's own tables that shows counted (R) where code did not confirm
    it. A product is no surer than the posts it names: it is A where one of them is A or SM after post_marks. A
    product quotes the schedule, not the drawing, so its own refs judge it only where it names no post: on the school
    25 products named posts code confirms and quoted only the schedule. That product, and a row that prints a number,
    stay R only when code's count of the labels their own refs name, by the rule of count_table, is the product's
    quantity or one of the row's numbers. A numbered product must have an actual matching count on the product
    or a linked post. The older bundles accepted the link alone."""
    lvl = {str(p.get("nr")): p.get("lvl") for p in posts if isinstance(p, dict)}
    # A sum for installation cannot establish who supplies the material, even at the same quantity.
    counted = {str(p.get("nr")): (p.get("q"), p.get("unit")) for p in posts
               if isinstance(p, dict) and p.get("lvl") == "R" and p.get("qtyRefs") and p.get("unit") != "%"
               and p.get("nr") not in sums}
    components = {(r["d"], r["p"], r["line"]) for p in posts if sums and p["nr"] in sums
                  for r in p.get("qtyRefs", [])}
    work = {(r["d"], r["p"], i) for k in krav if k.get("cat") == "arbete"
            for r in k.get("refs", []) if "line" in r for i in range(r["line"], r["endLine"] + 1)}
    material = {k["id"]: k.get("refs", []) for k in krav if k.get("cat") == "material"}

    def purchase_sources(refs, ids):
        for r in refs:
            positions = {(r["d"], r["p"], i) for i in range(r["line"], r["endLine"] + 1)}
            if positions & components:
                continue
            if ids and positions & work:
                yield from (m for k in ids for m in material[k] if _cites_material(r, m))
            else:
                yield r

    def drawn(item):
        refs = [r for r in item.get("refs") or [] if isinstance(r, dict)]
        return code_count(drawing_counts(refs, index, dup, overlap))
    for pr in products:
        if not isinstance(pr, dict) or pr.get("lvl") not in ("B", "R"):
            continue
        refs = pr.get("refs") or []
        if pr["lvl"] == "B":
            if _numbered(refs):
                q, c = pr.get("q"), drawn(pr)
                if c not in (None, q) or not _stated(refs, q, lines):
                    _assume(pr, _quantity_reason(q, c))
                elif (components or (work and pr.get("materialIds"))) and not _stated(
                        purchase_sources(refs, pr.get("materialIds")), q, lines):
                    _assume(pr, "Mängden för arbetet styrker inte inköpet. Kontrollera leveransansvaret.")
            continue
        named = [lvl[str(n)] for n in pr["posts"] if str(n) in lvl] if isinstance(pr.get("posts"), list) else []
        if _numbered(refs):
            q, c = pr.get("q"), drawn(pr)
            backed = any(counted.get(str(n)) == (q, pr.get("unit")) for n in pr.get("posts") or [])
            if any(m in ("A", "SM") for m in named):
                _assume(pr, "En tillhörande post har antagen eller saknad mängd.")
            elif q is None or c not in (None, q) or (c is None and not backed):
                _assume(pr, _quantity_reason(q, c, counted=True))
        elif (any(m in ("A", "SM") for m in named) if named else (c := drawn(pr)) is None or c != pr.get("q")):
            pr["lvl"] = "A"
    for r in (r for t in tables if isinstance(t, dict) for r in t.get("rows") or [] if isinstance(r, dict)):
        nums = [v for v in (r.get("cells") or {}).values() if isinstance(v, int | float) and not isinstance(v, bool)]
        refs = r.get("refs") or []
        if _numbered(refs) and r.get("lvl") in ("B", "R"):
            c = drawn(r)
            supported = all(n == c for n in nums) if r["lvl"] == "R" else all(_stated(refs, n, lines) for n in nums)
            if not nums or (c is not None and c not in nums) or not supported:
                _assume(r, "Alla mängder på raden kunde inte verifieras mot källan.")
        elif r.get("lvl") == "R" and nums and drawn(r) not in nums:
            r["lvl"] = "A"


# ---- the tender form ----

KINDS = ("price", "pct", "number", "text")     # what a field of the form asks for; the kinds FORM names
OFFER = ("price", "pct")                        # the kinds that are the bidder's offer, never filled from the tender


def _answer_source(kind, value, refs, lines, *, numbered):
    """Choose the source that actually supports the value shown on a locked field."""
    if not numbered and not _numbered(refs):
        return refs[0] if refs else None
    # A text quote can be a prompt or an unselected option. Numbered references carry no bidder
    # selection state, so even an exact copy of a printed choice must stay editable.
    if kind != "number":
        return None
    printed = value.replace("\u00ad", "").translate(_NEW_DIGITS)
    sign = printed[:1] if printed[:1] in _SIGNS else ""
    unsigned = printed[len(sign):].lstrip()
    if not _NUMBER.fullmatch(unsigned) or (n := _decimal(unsigned)) is None:
        return None
    if sign and sign != "+":
        n = n.copy_negate()
    return next((r for r in refs if "line" in r and _stated([r], n, lines)), None)


def form(fields, lines=None):
    """The Anbud tab's sections and the counts, from the form's fields that the docs requests wrote, after their quotes
    are checked. A field keeps its first checked label quote as src. Drop a field without one. A supported answer
    provides the readonly value and valueSrc. Leave unsupported answers and bidder prices and percentages editable.
    Fields one after the other under the same heading make one section."""
    sections, counts = [], {"fields": 0, "filled": 0, "dropped": 0}
    for f in fields:
        label = str(f.get("label") or "").strip() if isinstance(f, dict) else ""
        if not label or not f.get("refs"):
            counts["dropped"] += 1
            continue
        kind = f.get("kind") if f.get("kind") in KINDS else "text"
        field = {"id": f"A{counts['fields'] + 1}", "label": label, "kind": kind, "src": f["refs"][0]}
        if "line" in field["src"]:
            if isinstance(cell := f.get("cell"), str) and cell.strip():
                field["cell"] = cell
            if len(f["refs"]) > 1:
                field["columnSrc"] = f["refs"][1]
        if unit := str(f.get("unit") or "").strip():
            field["unit"] = unit
        answer = f["answer"] if isinstance(f.get("answer"), dict) else {}
        value = str(answer.get("value") or "").strip()
        if kind not in OFFER and value and (source := _answer_source(
                kind, value, answer.get("refs") or [], lines, numbered="line" in field["src"])):
            field.update(kind="readonly", value=value, valueSrc=source)
            counts["filled"] += 1
        counts["fields"] += 1
        title = str(f.get("section") or "").strip() or "Anbudsformulär"
        if not sections or sections[-1]["title"] != title:
            sections.append({"id": f"s{len(sections) + 1}", "title": title, "fields": []})
        sections[-1]["fields"].append(field)
    return {"title": "Anbudsformulär", "docTitle": "Anbudsformulär", "recipient": "", "sections": sections,
            "exports": []}, counts


# ---- hours ----

def hours(posts):
    """As the prototype: q * t, and then each % post, in the plan's order, takes its rate of the hours its sections and
    posts have so far. Each sum is added in the plan's order, which settles its last digit."""
    worked = [0.0] * len(posts)

    def by(field):
        sums = {}
        for p, h in zip(posts, worked, strict=True):
            sums[p.get(field)] = sums.get(p.get(field), 0) + h
        return sums

    for i, p in sorted(enumerate(posts), key=lambda x: x[1].get("unit") == "%"):
        if p.get("outside") or p.get("lvl") in ("SM", "EXT", "SP"):
            continue
        q = p.get("q") or 0
        if p.get("unit") == "%":
            po, by_sec, by_nr = p.get("pctOf") or {}, by("sec"), by("nr")
            q = (sum(by_sec.get(s, 0) for s in po.get("secs") or [])
                 + sum(by_nr.get(n, 0) for n in po.get("posts") or []))
        worked[i] = q * (p.get("t") or 0)
    total = 0.0
    for h in worked:
        total += h
    return total, by("lvl"), by("sec")


# ---- the bundle ----

SHOWN_AS = {"csv": "xlsx", "image": "pdf"}    # the result names three kinds of file: a CSV is a sheet, a picture a page


def _docs(intake, model_docs):
    """One Doc per readable file: what code knows (kind, file, page count, view) from intake, the rest from the
    model's first entry with the same id, and each page's summary from the entry that names its page number. A
    document whose pages were summarised by two requests has an entry from each."""
    entries = [d for d in model_docs if isinstance(d, dict)]
    out = []
    for f in intake["files"]:
        if f["kind"] not in READ:
            continue
        mine = [d for d in entries if d.get("id") == f["id"]]
        m = mine[0] if mine else {}
        summaries = {p.get("p"): p.get("summary", "") for d in mine for p in d.get("pages") or []
                     if isinstance(p, dict)}
        doc = {"id": f["id"], "name": m.get("name") or f["name"].rsplit("/", 1)[-1], "short": m.get("short") or f["id"],
               "group": m.get("group") or "Övriga", "type": m.get("type") or "", "file": f["name"].rsplit("/", 1)[-1],
               "kind": SHOWN_AS.get(f["kind"], f["kind"]), "view": "page", "relevant": m.get("relevant", True),
               "pages": [{"status": "read" if p["text"].strip() else "none",
                          "summary": summaries.get(p["p"], "")} for p in f["pages"]]}
        if isinstance(m.get("sheet"), dict):
            doc["sheet"] = m["sheet"]
        out.append(doc)
    return out


def build(draft, intake, lines, slug, added_at, labels, overlap, *, review_posts=None, review_counts=None
          ) -> tuple[dict, dict, dict]:
    """The bundle, the report's content part and the guide counts (count_table, b/guides.json). labels
    is code's label index (intake.labels, b/labels.json), and overlap the pages that overlap by it (overlaps,
    b/overlaps.json). The draft's dropped, the refs of the list that read.py's check removed, are counted and listed
    first among the refs dropped."""
    bundle = dict(draft)
    tally, dropped, cited = {"verified": 0, "moved": 0}, list(bundle.pop("dropped", [])), []
    views, pending = {}, []
    for kind, value in bundle.items():
        verify_refs(value, lines, tally, dropped, cited, kind, views=views, pending=pending)
    by_sha = {f["sha256"]: f for f in intake["files"] if f.get("id")}
    files = []
    for f in intake["files"]:
        folder, _, name = f["name"].rpartition("/")
        orig = by_sha[f["sha256"]]
        files.append({"name": name, **({"folder": folder} if folder else {}), "pages": len(orig["pages"]),
                      **({"doc": orig["id"]} if orig["kind"] in READ and not f.get("duplicate_of") else {})})
    posts = bundle.get("posts") or []
    # The status is the app's, not the tender's: a result just read is under calculation.
    bundle["meta"] = {**(bundle.get("meta") or {}), "id": slug, "addedAt": added_at, "status": "Under kalkyl"}
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(bundle["meta"].get("deadline") or "")):
        bundle["meta"]["deadline"] = ""   # the contract wants an ISO date; the app shows a dash for none
    bundle["files"] = files
    bundle["docs"] = _docs(intake, bundle.get("docs") or [])
    dup = {(f["id"], pg["p"]): (d, int(p)) for f in intake["files"] for pg in f["pages"] if pg.get("duplicate_of")
           for d, _, p in [pg["duplicate_of"].rpartition(" p")]}
    covered = coverage(bundle["docs"], lines, cited, dup)
    asked = take(bundle.setdefault("krav", []), posts, bundle.pop("outline", None) or [],
                 bundle.pop("aside", None) or [])
    bundle.pop("pages", None)     # the pages the frame named for the posts requests
    more = [f for f in intake["files"] if f["kind"] == "image" and f["pages"][0].get("pictures")]
    if more:     # a file that is not read at all is in the file check, files.json
        bundle["unrendered"] = [{"label": "/".join(sorted({f["name"].rsplit(".", 1)[-1].upper() for f in more}))
                                 + ", bild 2 och följande", "files": len(more),
                                 "note": "Filen har fler bilder än den första; bara den första är läst och med i "
                                         "kalkylen."}]
    for k in ("sections", "posts", "settings", "flags", "krav", "checklist", "tables", "products", "fill"):
        bundle.setdefault(k, [])
    index = label_index(labels)
    # Keep masked excerpts and their exact source coordinates until every evidence check has finished.
    # A number restored for local highlighting must never confirm a quantity, article or form answer.
    visible = {**lines, **{d: boxes for d, (boxes, _) in views.items()}}
    for kind, ref, _ in pending:
        if kind not in ("posts", "products", "tables", "tallies"):
            continue
        key = ref["d"], ref["p"]
        drawing = index.get(dup.get(key, key))
        if drawing and set(ref["q"].split()) <= drawing.keys():
            # The excerpt remains a real highlight, but a fragment of XL1 cannot count L1 elsewhere.
            text, start, end = _context(ref, visible)
            if not text or (start and not text[start - 1].isspace()) or (end < len(text) and not text[end].isspace()):
                ref["partialLabel"] = True
    tallies = bundle.pop("tallies", None) or []
    counted, tallied, guided = count_table(tallies, {str(p.get("nr")) for p in posts}, index, dup, overlap, visible)
    rows = counted["rows"] if counted else []
    sums = review_counts(posts, tallies, rows, visible, index, dup) if review_counts else {}
    post_marks(posts, rows, index, dup, overlap, visible, sums=sums)
    place_marks(bundle["products"], bundle["tables"], posts, index, dup, overlap, visible,
                sums=sums, krav=bundle["krav"])
    if counted:
        bundle["tables"] = [counted, *bundle["tables"]]
    total, by_lvl, by_sec = hours(posts)
    enr = printed_enr(bundle["products"], visible)
    bid, fields = form(bundle.pop("form", None) or [], visible)
    for _, ref, printed in pending:
        ref["q"] = printed
    bundle["flags"] += count_flags(posts, index, dup, overlap)
    if review_posts:
        review_posts(bundle)
    bundle.setdefault("crew", {"mont": 2, "hoursPerWeek": 40})
    bundle.setdefault("overview", {"scopeIn": [], "scopeOut": [], "lead": ""})
    readable = [f for f in intake["files"] if f["kind"] in READ]
    bundle["reading"] = {"rows": [{"label": f["name"].rsplit("/", 1)[-1], "pages": len(f["pages"])} for f in readable],
                         "steps": [f"Läser {len(intake['files'])} filer",
                                   f"Bygger kalkylen · {len(posts)} poster i {len(bundle['sections'])} moment"],
                         "summary": [f"{round(total)} h i {len(posts)} poster", f"{len(bundle['flags'])} flaggor"]}
    # Check the bid against masked sources above, but preserve the serialized order of existing estimates.
    bundle["anbud"] = bid
    bundle.setdefault("copy", {})
    bundle.setdefault("search", {"suggest": []})
    unsourced = [{"kind": kind, "item": it.get("nr") or it.get("id"),
                  "name": it.get("name") or it.get("title") or it.get("label")}
                 for kind in ("posts", "flags", "krav", "checklist", "products") for it in bundle[kind]
                 if isinstance(it, dict) and not (it.get("refs") or it.get("qtyRefs"))]
    report = {"quotes": {**tally, "dropped": len(dropped)}, "dropped": dropped, "without_source": unsourced,
              "posts": len(posts), "hours": round(total, 1),
              "hours_by_lvl": {str(k): round(v, 1) for k, v in by_lvl.items()},
              "hours_by_section": {str(k): round(v, 1) for k, v in by_sec.items()},
              **{k: len(bundle[k]) for k in ("flags", "krav", "checklist", "products", "tables")}, "coverage": covered,
              "requirements": asked, "enr": enr, "form": fields, "counts": tallied}
    groups = [("posts", posts), ("products", bundle["products"])]
    groups.extend((t.get("id", "tables"), t.get("rows") or []) for t in bundle["tables"] if isinstance(t, dict))
    checks = [{"kind": kind, "item": r.get("nr") or r.get("id"), "why": r["quantityReason"]}
              for kind, entries in groups for r in entries if isinstance(r, dict) and r.get("quantityReason")]
    if checks:
        report["quantity_checks"] = checks
    return bundle, report, guided
