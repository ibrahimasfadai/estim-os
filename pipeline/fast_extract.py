"""Page routing and the compact list responses for the opt-in fast reader."""
from bisect import bisect_left
from collections import Counter, defaultdict
from copy import deepcopy
from enum import IntEnum
from itertools import pairwise
from statistics import median

from pipeline.check import anchored, workbook_boxes
from pipeline.evidence import drawing_source
from pipeline.intake import INDEX_FROM_PT, MASK


def task(batch: tuple[tuple[str, int], ...], intake: dict) -> str:
    """Choose instructions, never filter pages. A split can have a different layout from its parent.

    Include every sheet the label counter indexes, even A3 without intake's drawing flag. A scan
    or a small landscape page can also be a plan or schedule. Numbering and masking change neither.
    """
    shown = set(batch)
    for file in intake["files"]:
        for page in file.get("pages") or []:
            if (file.get("id"), page["p"]) not in shown:
                continue
            w, h = page.get("w", 0), page.get("h", 0)
            if (page.get("drawing") or page.get("labels") or page.get("ocr") or file.get("kind") == "image"
                    or w > h > 0 or max(w, h) >= INDEX_FROM_PT):
                return "drawing"
    return "extract_fast"


def page_break(batch: tuple[tuple[str, int], ...], intake: dict, lines: dict) -> dict | None:
    """Offer one checked quote for a clause continued on the first page of an ordinary PDF group."""
    doc, first = batch[0]
    prev = first - 1
    if not prev or task(((doc, prev), *batch), intake) != "extract_fast":
        return None
    file = next(f for f in intake["files"] if f.get("id") == doc)
    if file["kind"] != "pdf" or any(p.get("original") or p.get("duplicate_of")
                                    for p in file["pages"][prev - 1:first]):
        return None

    def ending(page):
        return "\n".join(box[4] for box in page[-2:]).strip()

    pages = lines[doc]
    page = pages[prev - 1]
    q = ending(page)
    if not q or len(q.encode()) > 256 or sum(ending(p) == q for p in pages) != 1:
        return None
    # Mask across the document before clipping. A price can wrap into or out of this excerpt.
    if ending(workbook_boxes(pages)[prev - 1]) != q:
        return None
    ref = {"d": doc, "p": prev, "line": max(1, len(page) - 1), "endLine": len(page), "q": q}
    return ref if anchored(ref, pages, keep_mask=True) == (prev, q) else None


PAGE_BREAK = """
Undantag för SIDBYTE. Om en regel eller lista där fortsätter på första sidan här, behåll villkor och
undantag i kravtexten. Citera fortsättningen på första sidan och kopiera då även hela källan i SIDBYTE
exakt till samma refs. Använd aldrig SIDBYTE i tallies eller som egen sida eller eget krav."""


STATE_CHANGES = """
Ange varje lägesändring per rum i kravtexten med utlösande villkor, värde och undantag, även återgång till drift."""
LINE_MARKERS = "\nVid radbyte i q, behåll radbrytningen men utelämna även nästa rads nummer inom hakparentes."


class _ListFormat(IntEnum):
    ORIGINAL = 0
    NUMBERED = 1
    GROUPED = 2


def copied_markers(request):
    """Both numbered formats decode printed line breaks. Replay the review marks from the saved format."""
    text = request["contents"][0]["parts"][-1]["text"]
    if not text.endswith(LINE_MARKERS):
        return _ListFormat.ORIGINAL
    return _ListFormat.GROUPED if _DRAWING_REFS in text else _ListFormat.NUMBERED


def restore_markers(answer, lines, pages, workbooks):
    """Decode only literal copies from the numbered view. Leave every failed ref intact for the inventory."""
    for item in (*answer["krav"], *answer["tallies"]):
        for ref in (*item["refs"], item.get("src"), item.get("guide")):
            if not ref or "\n[" not in ref["q"]:
                continue
            doc, p, first, last = (ref[k] for k in ("d", "p", "line", "endLine"))
            if (doc, p) not in pages or doc in workbooks:
                continue
            head, *rest = ref["q"].split("\n")
            if last - first != len(rest) or not all(
                    s.startswith(f"[{i}] ") for i, s in enumerate(rest, first + 1)):
                continue
            clean = "\n".join([head, *(s.partition(" ")[2] for s in rest)])
            original = lines[doc]
            # The locator trims trailing spaces. It must still return the same text across the same breaks.
            if (1 <= p <= len(original) and 1 <= first < last <= len(original[p - 1])
                    and clean in "\n".join(box[4] for box in original[p - 1][first - 1:last])
                    and not anchored(ref, original, keep_mask=True)
                    and anchored(dict(ref, q=clean), original, keep_mask=True) == (p, clean.rstrip(" "))):
                ref["q"] = clean


def _bands(page):
    """Separate runs of printed cells by whitespace. PDF order can restart at the top of each column."""
    gap = 2.5 * median(box[3] for box in page)
    start = 0
    top = bottom = page[0][1]
    for i, (_, y, _, height, *_) in enumerate(page):
        if y > bottom + gap or y + height < top - gap:
            yield start, i
            start = i
            top = bottom = y
        top, bottom = min(top, y), max(bottom, y + height)
    yield start, len(page)


def _columns(cells):
    """A compact left label, possibly wrapped, followed by at least two other top-aligned cells."""
    x, y, width, height, *_ = cells[0]
    right, key, i = x + width, "", 0
    while i < len(cells) and abs(cells[i][0] - x) < .5:
        key += cells[i][4].strip()
        right = max(right, cells[i][0] + cells[i][2])
        i += 1
    if (i == len(cells) or any(b[0] <= right for b in cells[i:]) or len(key.split()) != 1
            or not any(c.isdigit() for c in key) or not any(c.isalpha() for c in key)):
        return None
    second = cells[i]
    if abs(second[1] - y) > height or not any(b[0] > second[0] + second[2] + 1 and abs(b[1] - y) < 2 * height
                                             for b in cells[i + 1:]):
        return None
    return key, x, second[0]


def table_rows(batch, intake, lines) -> list[tuple[str, dict]]:
    """Find repeated column layouts on plain PDFs only. This is context, never a new claim or cited amount."""
    if task(batch, intake) != "extract_fast":
        return []
    files = {f.get("id"): f for f in intake["files"]}
    masked, rows = {}, []
    for doc, p in batch:
        file = files[doc]
        meta = file["pages"][p - 1]
        if file["kind"] != "pdf" or meta.get("original") or meta.get("duplicate_of"):
            continue
        pages = lines[doc]
        page = pages[p - 1]
        if not page or any(b[2] <= 0 or b[3] <= 0 for b in page):
            continue
        bands = [(i, j, columns) for i, j in _bands(page) if (columns := _columns(page[i:j]))]
        for i, j, (key, left, second) in bands:
            if not any(a != i and abs(x - left) < .5 and abs(y - second) < .5 for a, _, (_, x, y) in bands):
                continue
            cells = page[i:j]
            q = "\n".join(b[4] for b in cells).strip()
            if (len(q.encode()) > 512 or MASK in q or any(not b[4].strip() for b in cells)
                    or sum(code == key for _, _, (code, *_) in bands) != 1):
                continue
            if doc not in masked:
                masked[doc] = workbook_boxes(pages)
            ref = {"d": doc, "p": p, "line": i + 1, "endLine": j, "q": q}
            if masked[doc][p - 1][i:j] == cells and anchored(ref, pages, keep_mask=True) == (p, q):
                rows.append((key, ref))
    return rows


def row_context(row: dict, candidates: list[tuple[str, dict]]) -> dict | None:
    """Keep the original refs separate. Require the exact label and complete cells in this one printed row."""
    if not row["refs"] or row["cat"] not in ("arbete", "material", "produktdata"):
        return None
    for key, context in candidates:
        if key not in row["text"].split():
            continue
        cells = context["q"].split("\n")
        start = context["line"]
        if all(r["d"] == context["d"] and r["p"] == context["p"]
               and start <= r["line"] <= r["endLine"] <= context["endLine"]
               and r["q"] == "\n".join(cells[r["line"] - start:r["endLine"] - start + 1]).strip()
               for r in row["refs"]):
            return context.copy()
    return None


def row_hint(candidates: list[tuple[str, dict]]) -> str:
    """Supply locations only. A table row can contain several obligations or none."""
    spans = ", ".join(f"{r['d']} s{r['p']} [{r['line']}–{r['endLine']}]" for _, r in candidates)
    return f"""
Möjliga tabellrader enligt layouten: {spans}.
Kontrollera varje rad mot bilden. Läs från beteckningen till sista kolumnen. Ange hela beteckningen i text.
Skriv även ett eget krav för varje föreskrivet utförande med data och citat, även där montage anges separat.
Skilj materialkrav från enbart produktdata. En rad är inte ett antal."""


def _annotation_index(page, aspect):
    """Pair a short label and number with the aligned equation below. Index by a separate column of definitions."""
    at = Counter((x, y) for x, y, *_ in page)
    definitions = defaultdict(list)
    for i, (x, y, w, h, text) in enumerate(page, 1):
        prefix, sep, body = text.partition("=")
        key, value = prefix.strip(), body.strip()
        if (sep and key.isalpha() and key.isupper() and len(key) <= 8 and len(value) > len(key)
                and value[0].isalpha() and min(w, h) > 0 and at[x, y] == 1):
            definitions[key].append((i, x, h))
    unique = {key: items[0] for key, items in definitions.items() if len(items) == 1}
    column = {key: i for key, (i, x, h) in unique.items()
              if any(i != j and abs(x - u) * aspect <= min(h, v) for j, u, v in unique.values())}
    if not column:
        return {}
    pairs = defaultdict(list)
    for i, (first, second) in enumerate(pairwise(page), 1):
        x, y, w, h, text = first
        u, v, width, height, below = second
        words = text.split()
        prefix, sep, body = below.partition("=")
        if (len(words) not in (2, 3) or not words[-1].isdecimal()
                or not all(word.isalpha() and word.isupper() for word in words[:-1])
                or not sep or not prefix.strip().isalpha() or not body.strip()[:1].isdecimal()
                or min(h, w, width, height) <= 0 or at[x, y] != 1 or at[u, v] != 1
                or abs(x - u) * aspect > h / 2 or not h <= v - y <= 3 * h):
            continue
        key = words[-2]
        if key in definitions and key not in column:
            continue
        if any(abs(x - unique[k][1]) * aspect < 10 * h for k in column):
            continue
        pairs[column.get(key)].append(i)
    if not any(i in pairs for i in column.values()):
        return {}
    return {i: pairs[i] for i in (*column.values(), None) if i or i in pairs}


def _short_mark(page, i, legend):
    """Match the printed proportions, including scaled marks. Reject digits inside a printed value."""
    x, y, w, h, text = page[i - 1]
    _, _, width, height, label = page[legend - 1]
    if not .45 * height <= h <= 1.1 * height:
        return False
    if text.strip() != label.strip():  # two joined copies share one box, never infer a quantity
        return True
    if abs(w / h - width / height) > .1 * width / height:
        return False
    if text.strip().isdecimal() and i > 1:
        u, v, size, high, _ = page[i - 2]
        if abs(u + size - x) < h / 3 and v < y + h and v + high > y:
            return False
    return True


def _symbol_index(page, aspect, *, note_starts=None):
    """A repeated short label has one long neighbour and separate occurrences away from that column."""
    extended = note_starts is not None
    boxes = {}
    for i, box in enumerate(page, 1):
        boxes.setdefault(tuple(box), i)  # one line per exact overprint
    at = Counter((x, y) for x, y, *_ in boxes)
    by_x = sorted((x, y, w, h, i) for (x, y, w, h, _), i in boxes.items() if min(w, h) > 0)
    groups = defaultdict(list)
    for (x, y, w, h, text), i in boxes.items():
        key = text.strip()
        if min(w, h) <= 0 or len(key) > 8:
            continue
        if key.isalnum() and (extended or (len(key) >= 2 and any(c.isalpha() for c in key))):
            groups[key].append((i, x, y, w, h))
        # One run can show two instances of a single-letter symbol, with or without a space.
        joined = key.replace(" ", "")
        if extended and len(joined) == 2 and joined[0] == joined[1] and joined.isupper():
            groups[joined[0]].append((i, x, y, w, h))
    legends = []
    for key, points in groups.items():
        small = len(key) == 1 or key.isdecimal()
        if (not extended and len(points) < 2) or any(at[x, y] != 1 for _, x, y, *_ in points):
            continue
        pairs = []
        for i, x, y, w, h in points:
            if page[i - 1][4].strip() != key or (w * aspect < h and not small):
                continue
            start = bisect_left(by_x, (x + w,))
            end = bisect_left(by_x, (x + w + 4 * h / aspect,))
            adjacent = [j for _, v, _, height, j in by_x[start:end]
                        if (overlap := min(y + h, v + height) - max(y, v)) > 0 and (small or overlap >= h / 2)]
            if small and len(adjacent) > 1:
                first = min(adjacent)
                if _note_end(page, first, aspect) >= max(adjacent):
                    adjacent = [first]
            if any(len(page[j - 1][4].strip()) >= 16 for j in adjacent):
                # Competing neighbours make the whole group ambiguous, even beside another occurrence.
                pairs.extend((i, j, x, h) for j in adjacent)
        if len(pairs) == 1:
            i, j, x, h = pairs[0]
            if note_starts is not None:
                # Another key ends a wrapped note even if that key has no local occurrence.
                note_starts[j] += 1
            local = [k for k, u, *_ in points if abs(u - x) * aspect > 10 * h]
            if small:
                local = [k for k in local if _short_mark(page, k, i)]
            if local:
                legends.append((i, j, local, small))
    own_key = {k for _, _, local, small in legends if not small for k in local}
    for i, j, local, small in legends:
        if note_starts is not None and note_starts[j] > 1:
            continue
        if small:
            # A double letter with its own legend cannot also stand for two single letters.
            local = [k for k in local if k not in own_key]
            if not local or not any(i != a and abs(page[j - 1][0] - page[b - 1][0]) * aspect <= page[j - 1][3]
                                    for a, b, _, _ in legends):
                continue
        yield i, j, local


def _sheets(batch, intake, lines):
    files = {f.get("id"): f for f in intake["files"]}
    for doc, p in batch:
        file = files[doc]
        meta = file["pages"][p - 1]
        if (file["kind"] == "pdf" and meta.get("drawing") and not meta.get("ocr") and not meta.get("original")
                and not meta.get("duplicate_of") and min(meta.get("w", 0), meta.get("h", 0)) > 0):
            yield doc, p, lines[doc][p - 1], meta["w"] / meta["h"]


def _legacy_hint(sheets, current, marks):
    """Rebuild the two older request formats with their original shared byte limit."""
    index, symbols = [], []
    routes, spots = [], []
    for doc, p, page, aspect in sheets:
        if groups := _annotation_index(page, aspect):
            index.append(f"{doc} s{p}")
            for key, positions in groups.items():
                pairs = []
                for i in positions:
                    x, y = page[i - 1][:2]
                    pairs.append(f"[{i}–{i + 1}] ({x:.1f},{y:.1f})")
                    routes.append((doc, p, i, i + 1))
                index.append((f"[{key}]" if key else "?") + " → " + (", ".join(pairs) or "?"))
        if current and (local := list(_symbol_index(page, aspect))):
            symbols.append(f"{doc} s{p}")
            for i, j, positions in local:
                symbols.append(f"[{i}] + [{j}] → " + ", ".join(f"[{k}]" for k in positions))
                spots.extend((doc, p, k, k) for k in positions)
    hint = """
Kontrollera möjliga samband på samma blad. Förklaring → två lokala textrader (x,y i procent från övre vänster).
? betyder ingen säker textkoppling. Sök också grafiska stråk i bilden. Läs båda raderna och följ pilarna.
Skilj mellan riktningar, dimensioner, nivåer och områden. Ange separata krav med lokala citat där arbetet ingår.
Använd aldrig antalet texter som mängd eller längd.
""" + "\n".join(index) if index else ""
    if len(hint.encode()) > 2048:
        return ""
    if not current or not (index or symbols):
        return hint
    if marks is not None:
        marks.extend(routes)
    extra = "\nMöjliga samband på samma blad. Beteckning + intilliggande text → lokala rader.\n" + "\n".join(symbols)
    combined = hint + (extra if symbols else "") + """
Kontrollera varje grupp mot bilden. Citera varje bekräftat läge för sig i krav och vid räkning även i tallies.refs.
Skilj montage från leverans. Behåll undantag. Räkna inte förklaringar, övertryck eller upprepade vyer flera gånger."""
    if len(combined.encode()) > 2048:
        return hint
    if marks is not None:
        marks.extend(spots)
    return combined


def _note_end(page, start, aspect):
    """The following PDF runs must continue the same printed line or wrap directly below it."""
    x, y, w, h, _ = page[start - 1]
    right = x + w
    end = start
    for index in range(start, len(page)):
        u, v, width, height, text = page[index]
        if not text.strip() or min(width, height) <= 0:
            break
        if abs(x - u) * aspect <= h / 2 and .7 * h <= v - y <= 1.9 * h:
            y, h = v, height
        elif not (abs(u - right) * aspect <= .6 * h and y - .2 * h <= v < y + h):
            break
        right = u + width
        end += 1
    return end


def _drawing_groups(page, aspect):
    """Ranges on one original sheet. The model still decides what relates to what in the image."""
    routes = _annotation_index(page, aspect)
    for key, starts in routes.items():
        yield [(key, key)] if key else [], [(i, i + 1) for i in starts]
    # Some graphical keys have no text token. Keep the notes between the first and last
    # definitions in the same column visible without assigning them to a particular route.
    column = [page[i - 1] for i in routes if i]
    if column:
        left = column[0][0]
        top, bottom = min(b[1] for b in column), max(b[1] for b in column)
        for i, (x, y, _, h, text) in enumerate(page, 1):
            if i not in routes and top < y < bottom and abs(x - left) * aspect < h / 2 and len(text.strip()) >= 16:
                yield [(i, i)], []
    starts = Counter()
    symbols = list(_symbol_index(page, aspect, note_starts=starts))
    for key, start, positions in symbols:
        end = _note_end(page, start, aspect)
        end = next((i - 1 for i in range(start + 1, end + 1) if i in starts), end)
        yield [(key, key), (start, end)], [(i, i) for i in positions]
    if not symbols:
        return
    # Look for separate callouts outside the legend column, including notes with no short label.
    end = 0
    for i, (x, _, w, h, text) in enumerate(page, 1):
        if i <= end or len(text.strip()) < 16 or min(w, h) <= 0:
            continue
        if any(abs(x - page[start - 1][0]) * aspect <= 10 * h for start in starts):
            continue
        end = _note_end(page, i, aspect)
        if end > i and len(page[i][4].strip()) >= 8:
            yield [], [(i, end)]


def _span(start, end):
    return f"[{start}]" if start == end else f"[{start}–{end}]"


def drawing_hint(batch, intake, lines, *, current: bool | _ListFormat = True, marks=None) -> str:
    """Budget each sheet independently. Only send complete groups, without copying any tender text."""
    sheets = _sheets(batch, intake, lines)
    if not current or current is _ListFormat.NUMBERED:
        return _legacy_hint(sheets, current, marks)
    hints = []
    for doc, p, page, aspect in sheets:
        rows = []
        has_places = False
        remaining = 5120
        for legend, places in _drawing_groups(page, aspect):
            key = " + ".join(_span(*r) for r in legend) or "?"
            points = [f"{_span(i, j)} ({float(page[i - 1][0])},{float(page[i - 1][1])})" for i, j in places]
            row = key + " → " + (", ".join(points) or "?") + "\n"
            size = len(row.encode())
            if size > min(remaining, 2048):
                continue
            remaining -= size
            rows.append(row)
            has_places |= bool(places)
            if marks is not None and places:
                marks.append((doc, p, legend, places))
        if has_places:
            hints.append(f"{doc} s{p}\n" + "".join(rows))
    return "\n" + "".join(hints) if hints else ""


def _pending_marks(marks, answer, lines):
    if marks and isinstance(marks[0][2], int):
        # Earlier numbered lists used ungrouped ranges and pooled work and counts.
        from pipeline.operations import citations
        cited = citations([answer["krav"], answer["tallies"]])
        seen = {(doc, p, tuple(box)) for doc, p, i, j, _ in cited for box in lines[doc][p - 1][i - 1:j]}
        for doc, p, i, j in marks:
            if not any((doc, p, tuple(box)) in seen for box in lines[doc][p - 1][i - 1:j]):
                yield doc, p, [(i, j)]
        return

    # Index complete boxes by work row. Exact overprints identify the same position.
    rows = defaultdict(set)
    for index, row in enumerate(answer["krav"]):
        if row["cat"] != "arbete":
            continue
        for ref in row["refs"]:
            doc, p = ref["d"], ref["p"]
            boxes = lines[doc][p - 1][ref["line"] - 1:ref["endLine"]]
            if ref["q"].split() == " ".join(box[4] for box in boxes).split():
                for box in boxes:
                    rows[doc, p, tuple(box)].add(index)

    for doc, p, legend, places in marks:
        page = lines[doc][p - 1]
        missing = []
        for place in places:
            linked = [rows[doc, p, tuple(box)] for i, j in [*legend, place] for box in page[i - 1:j]]
            if not set.intersection(*linked):
                missing.append(place)
        if missing:
            yield doc, p, legend + missing


def drawing_reviews(marks, answer, lines):
    """Keep the unresolved positions with their context, once per group."""
    reviews, visible = defaultdict(list), {}
    for doc, p, ranges in _pending_marks(marks, answer, lines):
        pages = lines[doc]
        for start, end in ranges:
            if doc not in visible:
                visible[doc] = workbook_boxes(pages)
            if ref := drawing_source(doc, p, start, end, pages, visible[doc]):
                reviews[doc, p].append(ref)
    return reviews


_DRAWING = """Ritningsanalys. Bedöm varje sida för sig, även små blad, skannade tabeller och vanlig text i samma grupp.
Granska hela bilden zon för zon. Läs namnruta, ändringar, förklaringar och varje not även i kanter och detaljvyer.
Följ pilar, symboler, beteckningar och förbindelser till rätt plats och text. Stäm av mot den numrerade texten.
Skilj befintligt som behålls från det som ska tas bort, flyttas, ändras eller tillkomma. Följ varje berört objekt
från matning till anslutning. Kontrollera vem som levererar, monterar, ansluter och provar där det framgår.
Stäm av varje not, delfras och tabellrad mot krav. Varje åtgärd, leverans och ansvarsgräns ska gå att kalkylera
för sig även när flera står vid samma pil eller bara anges med en symbol. En bildbeskrivning räcker inte.
Räkna per blad, område och typ. Jämför eventuell etikettlista med bilden. Uteslut teckenförklaring och upprepade
vyer ur antalet och redovisa råantal och avdrag i how."""

_ORDINARY = """Läsning av text och tabeller. Gå sida för sida genom rubriker, löptext, listor, noter och bilagor.
Kontrollera även bilderna. Hittar du en ritning, följ varje beteckning och hänvisning i bilden till rätt plats,
läs alla noter och skilj nya åtgärder från befintligt. Räkna per typ och blad. Uteslut legend och dubbla vyer."""

_READINGS = {"drawing": _DRAWING, "extract_fast": _ORDINARY}

_PAGES = """Läs alla visade sidor, även kopior och sidor utan krav. Använd bara uppgifter från dessa sidor.
Läs tabeller rad för rad mot rätt kolumn, enhet, fotnot och fortsättningssida. Skilj delmängder från summor.
Bevara alternativ, undantag och motstridiga uppgifter med egna belägg. Svara med krav, sidor, docs och tallies."""

_SHARED = """Skriv kort på svenska. Ange aktör, handling, objekt, läge och avgörande mängd eller villkor i text.
Håll platser, arbeten, leveranser och ansvar isär. Bara krav med exakt samma uppsättning citat får dela refs.
Ange det första med text och cat, varje ytterligare krav som eget objekt i also med egen text och cat.
Vid olika belägg skriv separata rader i krav. Korta formuleringen, behåll varje åtagande."""

_SEPARATE = """Skriv varje åtagande i en egen kravrad med text, cat och egna refs, även för upprepade svarsfält.
Ange vem som gör vad och var. Ta med villkorets utlösande händelse, tidsfrist, gränsvärde, enhet och undantag
i text där de gäller. Följ regeln över sidbyte men citera varje sida för sig. Hoppa aldrig över en mellanrubrik
i ett citat. Citera rätt rad för varje fält, även när formuleringen upprepas.
Skilj montage från föreskriven materiel. Bevara per variant beteckning, fabrikat, artikelnummer, prestanda och
tillbehör när de krävs. Kontrollera vem som levererar. En montageplats bevisar inget inköpsansvar.
Stäm av per rum vilka funktioner, värden och undantag som gäller. Skriv kraven i text även när de står i refs."""

_DRAWING_REFS = """Citera läget, teckenförklaringen och hela tillhörande noten i samma kravrads refs."""
_ROUTES = f"""Följ varje stråk, även avbrott och nivåbyten. Ange typ, dimension, läge och gränser även utan längd.
Kontrollera ett blad i taget. Eventuella radförslag visar förklaring och not → lokala rader (x,y i procent
från övre vänster). ? saknar säker koppling. Följ pilarna i bilden och kontrollera även omärkta stråk.
Skriv varje bekräftat arbete i krav. {_DRAWING_REFS}
Ett antal i tallies ersätter inget arbete. Citera varje räknat läge i tallies.refs. Anta aldrig antal eller längd
från textträffar, övertryck eller legender."""

_EVIDENCE = """Citera direkt i refs, src och guide med d, p, line, endLine och q. Kopiera q ur den numrerade sidtexten,
aldrig ur bilden eller etikettlistan. Kontrollera första och sista radnumret mot just det utdraget.
På en rad är line och endLine samma heltal. Behåll alla mellanrader, läsfel och maskering, uteslut radnummer.
Citera hela meningen för villkor, annars kort och entydigt med hela beteckningar och tal. Citera skilda celler
och textstycken var för sig. För bildinformation citera beteckningen, rumstexten eller noten i den numrerade
texten och ange vad bilden visar. Saknas belägg, behåll uppgiften som osäker med tomma refs. Gissa aldrig ett citat.

Ange varje visad sida en gång i sidor med d och p i läsordning. Sätt bild om bilden behövs för tolkningen,
form om sidan ingår i en blankett att besvara. Skriv en enda kort, konkret summary för dokumentlistan och
kalkylplaneringen med sidans ämne, plats eller system och det viktigaste för kalkylen. Ange varje visat dokument
en gång i docs, för ritningar även sheet med kod, titel och eventuell skala och storlek.

I tallies ange varje kalkylgrundande mängd ur text, ritningar och tabeller. Ange vad, enhet och plats i what,
tal i n eller null vid okänd mängd. Beskriv kort hur den erhållits i how med beräkning och osäkerhet.
Citera i src bara om källan uttryckligen anger just mängden, annars null. I refs citera underlaget för
räkningen, även faktorer och beteckningar. Upprepa inte src i refs. Citera i guide den mening som säger att
ritningen bara är vägledande för den mängden. Ritningens status eller skede räcker inte som belägg.
Bevara en sådan begränsning även som villkor i krav när den gäller fler blad."""


def instruction(task: str, base: str, *, quality: bool = False) -> str:
    """Keep the integrated definitions of responsibilities, categories and contract terms."""
    # Replace the ordinary row example and page contract, which ask for a different wire format.
    scope, _, rest = base.partition("\nVarje rad är ")
    categories = rest.partition("\n")[2].partition("\nsidor har en rad")[0]
    guide = "Sätt guide till null" if task == "drawing" else "Utelämna guide"
    rows = _SEPARATE if quality else _SHARED
    if quality and task == "drawing":
        rows += "\n" + _ROUTES
    elif quality:
        rows += ("\nFör angivna mängder i vanlig text, citera hela raden i src när plats, arbetsmoment, vara, "
                 "utförande, antal och enhet står tillsammans.")
    return (f"{_READINGS[task]}\n\n{scope}\nAnge slag i cat enligt följande.\n{categories}\n\n"
            f"{_PAGES}\n\n{rows}\n\n{_EVIDENCE} {guide} om sådan vägledning saknas.")


def _copy(task: str, answer: dict) -> dict:
    if task not in _READINGS:
        raise ValueError("unknown fast extraction task")
    return {k: [deepcopy(item) for item in items] for k, items in answer.items()}


def expand(task: str, answer: dict) -> dict:
    """After raw schema validation, restore the standard extract before checking every source occurrence."""
    result = _copy(task, answer)
    pages = {}
    for page in result["sidor"]:
        pages.setdefault(page["d"], []).append({"p": page["p"], "summary": page["summary"]})
    for doc in result["docs"]:
        doc["pages"] = pages.get(doc["id"], [])
    rows = []
    for row in result["krav"]:
        rows.append(row)
        for extra in row.pop("also", []):
            rows.append({**extra, "refs": deepcopy(row["refs"])})
    result["krav"] = rows
    for tally in result["tallies"]:
        tally["posts"] = []
        if task == "extract_fast":
            tally.setdefault("guide", None)
    return result


def compact(task: str, canonical: dict, *, quality: bool = False) -> dict:
    """Offline only. Keep the original sidor summary for both roles and preserve the order of requirements."""
    result = _copy(task, canonical)
    pages = Counter()
    for doc in result["docs"]:
        pages.update((doc["id"], p["p"]) for p in doc.pop("pages"))
    if pages != Counter((p["d"], p["p"]) for p in result["sidor"]):
        raise ValueError("mismatched page summaries")
    rows = []
    for row in result["krav"]:
        if not quality and rows and row["refs"] and row["refs"] == rows[-1]["refs"]:
            del row["refs"]
            rows[-1].setdefault("also", []).append(row)
        else:
            rows.append(row)
    result["krav"] = rows
    for tally in result["tallies"]:
        if tally.pop("posts") != []:
            raise ValueError("premature post links")
        if task == "extract_fast" and tally["guide"] is None:
            del tally["guide"]
    return result
