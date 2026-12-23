"""Intake (code only): a tender folder -> intake.json and the source panel's files under b/.

Every file gets a sha256 and a kind, a PDF by its content whatever its name; zips are unpacked. Each page of a PDF, DOCX
or spreadsheet gets its text, its line boxes (b/lines/<doc>.json, a LinesFile) and an image (b/pages, b/thumbs). A note
typed over a PDF page is in the page's text after the printed lines, each of its lines over the note's box, and in no
label index (_notes). A page whose text equals an earlier page and that looks the same drawn small is marked as a
duplicate. Pages larger than A3 are drawings, and the request carries every short text run of each with a letter and a
digit, with its position in percent of the page; a label printed over other text is such a run, read from its own
line (_overprinted). Code counts with its own index of these labels (labels): on every page of A3 or larger,
without the rows of a legend, which print each label once more beside what it means. Code only
counts identical strings; what a label means is the model's job. DOCX pages come from the vendored renderer
(docx_render/VENDORED.md); when it cannot lay a file out, the text is stacked on plain pages and the manifest marks the
doc `approx`. A spreadsheet is drawn on plain pages as its sheets' rows, each cell as its address and the text Excel
shows (sheet_pages).
A PDF page that prints fewer than OCR_BELOW characters (a scan), or fewer than one for every OCR_PATHS vector paths it
draws (text drawn as outlines under a short printed title), is read from its picture by Tesseract on this machine
(tessdata/VENDORED.md). Its printed lines and notes stay; each read line that they do not cover by half is added after
them, to the lines and to the page text. The page is marked `ocr`, and the manifest lists it under the doc's
`ocr` so the app can say its text is machine-read. A picture on which Tesseract finds nothing, such as the blank back of
a scanned sheet, adds no line. An image file is one such page (image_pages).
A file that intake does not read, cannot open, or cannot unpack from its zip is listed as unread with why, and the rest
is read. The file check (file_check) is what code knows of each file before the model reads anything; run.py writes it
again beside the result.
The pages of PDFs are read side by side in worker processes (workers): intake hands them the text of every page and
the pictures the duplicate check compares, and ends; run.py then hands them the other pictures (pictures), which they
draw while the model reads. A DOCX, a spreadsheet or a picture file is read whole in intake's own process, pictures and
all.
"""
import bisect
import csv
import ctypes
import datetime as dt
import errno
import hashlib
import io
import lzma
import multiprocessing
import os
import re
import shutil
import tempfile
import threading
import time
import unicodedata
import warnings
import zipfile
import zlib
from collections import Counter, defaultdict
from collections.abc import Collection
from concurrent.futures import Executor, Future, ProcessPoolExecutor
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import docx
import openpyxl
import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
import tesserocr
from docx.oxml.exceptions import InvalidXmlError
from openpyxl.utils import get_column_letter
from PIL import Image, ImageChops, ImageDraw, ImageFont

from pipeline import Refused, load, save, workbook

A3_LONG_SIDE_PT = 1191   # a page larger than this is a drawing in the request; requests made so far carry it
INDEX_FROM_PT = 1190     # code counts labels on each page of A3 or larger; A3, 1190.55 pt, is stored as 1190 or 1191
LEGEND_GAP, LEGEND_TEXT = 3, 9   # see _legend
LABEL = re.compile(r"^(?=.*[A-Za-zÅÄÖåäö])(?=.*\d)[A-Za-zÅÄÖåäö0-9/.\-]{2,8}$")
AMOUNT = re.compile(r"\d{1,3}(?:[ \u00a0]\d{3})+(?:,\d\d)?(?= ?kr)")
MASK = "[belopp maskerat]"
PAGE_PX, DRAWING_PX, THUMB_PX = 1400, 4000, 180     # page width, drawing long side, thumb width
COPY_CHECK_PX, COPY_MAX_GREY = 256, 32
FONT = Path(__file__).parent / "docx_render" / "fonts" / "dejavu" / "DejaVuSans.ttf"
OCR_BELOW, OCR_PATHS, OCR_DPI = 20, 100, 300     # see the docstring; the page is read drawn at OCR_DPI
TESSDATA = Path(__file__).parent / "tessdata"
PLAIN, PLAIN_LINES = (1241, 1754), 44     # a plain page in pixels, and the lines it holds
NUMBER_FORMAT = re.compile(r'"[^"]*"|\\.|[_*].|\[[^\]]*\]|[0#?,.]+|General|.', re.I)
# A currency affix can contain whitespace, punctuation, signs and filename separators, never a word or
# another number. Keep the same affixes with the amount when wrapping cells and when masking prices.
SHEET_UNIT = re.compile(r"(?<=\d)[\W_]*(?=(?:kr|sek)(?![^\W_]))"
                        r"|(?P<prefix>(?<![^\W_])(?:kr|sek)[\W_]*(?=\d))", re.I)
SHEET_GROUP = re.compile(r"(?<=\d)\s+(?=\d{3}(?!\d))")
SHEET_ADDRESS = re.compile(r"^[A-Z]{1,3}[1-9][0-9]{0,6}:(?= |$)", re.M)
READ = ("pdf", "docx", "xlsx", "csv", "image")     # the kinds intake reads into pages and lines
ZIP_ROOM = 4 << 30     # what a tender's zips unpack to at most, together: what an upload may hold (api/reading.py)
PAGES_PER_TASK = 4     # a worker reads or draws this many pages of a PDF at a time
# What a damaged zip raises as one of its files is unpacked, and the errno of an OSError that is the zip's own: none (a
# broken bzip2 stream), EINVAL (a file whose header lies before the zip's first byte) or a name the disk cannot hold.
ZIP_ERRORS = (zipfile.BadZipFile, NotImplementedError, RuntimeError, zlib.error, lzma.LZMAError, EOFError, OSError)
ZIP_ERRNOS = (None, errno.EINVAL, errno.ENAMETOOLONG, errno.EEXIST, errno.EISDIR, errno.ENOTDIR)


# ---- the answer-key guard: runs before anything in the folder is read ----

def _sha256(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def guard(root: Path, manifest: Path) -> None:
    """Refuse the folder if any file in it, or in a zip in it, is an answer key (MANIFEST role "estimate"). The zips
    are unpacked as intake unpacks them, into a folder that is deleted after.
    Without a manifest there is nothing to check against: say so in one line and go on."""
    if not manifest.is_file():
        print(f"guard: nothing to check, no answer-key manifest at {manifest}", flush=True)
        return
    keys = {f["sha256"]: f"{slug}/{f['path']}" for slug, p in load(manifest)["projects"].items()
            for f in p.get("files", []) if f.get("role") == "estimate"}
    hits = []
    with tempfile.TemporaryDirectory() as tmp:
        work, found = Path(tmp), []
        _collect(root, work, found)
        names = {path: rel for rel, path, _ in found}
        for base in (root, work):
            hits += [f"{names.get(path, str(path.relative_to(base)))} = answer key {keys[s]}"
                     for path in sorted(base.rglob("*")) if path.is_file() and (s := _sha256(path)) in keys]
    if hits:
        raise Refused("answer-key", "refused: the tender folder holds an answer key:\n  " + "\n  ".join(hits))


# ---- pages ----

def _images(b: Path, doc: str, n: int, img: Image.Image) -> None:
    """b/pages/<doc>-<n>.webp as rendered, and its thumb."""
    img = img.convert("RGB")
    thumb = img.resize((THUMB_PX, max(1, round(img.height * THUMB_PX / img.width))), Image.Resampling.LANCZOS)
    for folder, im in (("pages", img), ("thumbs", thumb)):
        buf = io.BytesIO()
        im.save(buf, "WEBP", quality=80, method=4)
        save(b / folder / f"{doc}-{n}.webp", buf.getvalue())


class _Frame:
    """PDF user space -> the displayed page (rotation and crop applied), in centipoints with the origin top left."""

    def __init__(self, page, w: float, h: float):
        self.page, self.sx, self.sy = page, max(1, round(w * 100)), max(1, round(h * 100))
        self._x, self._y = ctypes.c_int(), ctypes.c_int()

    def box(self, left, bottom, right, top):
        pts = []
        for x, y in ((left, top), (right, bottom)):
            pdfium_c.FPDF_PageToDevice(self.page.raw, 0, 0, self.sx, self.sy, 0, x, y, self._x, self._y)
            pts.append((self._x.value, self._y.value))
        (x0, y0), (x1, y1) = pts
        return min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)

    def pct(self, x0, y0, x1, y1):
        return [round(100 * x0 / self.sx, 3), round(100 * y0 / self.sy, 3),
                round(100 * (x1 - x0) / self.sx, 3), round(100 * (y1 - y0) / self.sy, 3)]


def _pdf_lines(tp, frame: _Frame):
    """The page's text as line pieces in character order: a piece ends at a line break, a jump back or up, or a gap
    wider than 1.5 character heights. For an upright character a jump up or down is judged on the box its font gives
    the line, not on its ink: judged on the ink, the comma in "MCB, MCCB" sat too low and made a piece of its own, and a
    quote across it read on three lines. Turned text keeps the ink: a slanted label over a plan read from its picture,
    joined into one piece, covered room names that only the picture's text holds. Joined in order the pieces hold every
    character of the page text, so a quote of the page text resolves on them. pdfium gives a character outside the
    Basic Multilingual Plane as its two UTF-16 halves, so a piece is decoded from UTF-16 as the page text is."""
    out, text, box, band = [], [], None, (0, 0)    # band: the top and foot of the piece's line boxes

    def flush():
        piece = "".join(text).encode("utf-16-le", "surrogatepass").decode("utf-16-le", "ignore")
        if box and piece.strip():
            out.append([*frame.pct(*box), piece])

    for i in range(tp.count_chars()):
        ch = chr(pdfium_c.FPDFText_GetUnicode(tp.raw, i) or 32)
        if ch in "\r\n":
            flush()
            text, box = [], None
            continue
        if ch.isspace():
            text.append(ch)
            continue
        if ch < " ":             # control characters: the page text (get_text_range) leaves them out
            continue
        x0, y0, x1, y1 = frame.box(*tp.get_charbox(i))
        upright = pdfium_c.FPDFText_GetCharAngle(tp.raw, i) == 0
        _, top, _, foot = frame.box(*tp.get_charbox(i, loose=True)) if upright else (x0, y0, x1, y1)
        if box:
            size = max(y1 - y0, box[3] - box[1], 1)
            if (x0 > box[2] + 1.5 * size or x1 < box[0]
                    or abs(top + foot - band[0] - band[1]) > max(foot - top, band[1] - band[0], 1)):
                flush()
                text, box = [], None
        text.append(ch)
        if box is None:
            box, band = (x0, y0, x1, y1), (top, foot)
        else:
            box = (min(box[0], x0), min(box[1], y0), max(box[2], x1), max(box[3], y1))
            band = (min(band[0], top), max(band[1], foot))
    flush()
    return out


def _ocr_lines(img: Image.Image, tessdata: Path):
    """A picture read by Tesseract with the Swedish model in tessdata, as sparse text: its lines as [x, y, w, h, text]
    in percent, in the order Tesseract reads them. Where Tesseract finds nothing, its iterator still stands on one
    element, which is empty and has no text to give."""
    w, h = img.size
    out = []
    with tesserocr.PyTessBaseAPI(path=str(tessdata), lang="swe", psm=tesserocr.PSM.SPARSE_TEXT) as api:
        api.SetImage(img)
        api.Recognize()
        level = tesserocr.RIL.TEXTLINE
        for line in tesserocr.iterate_level(api.GetIterator(), level):
            if line.Empty(level):
                continue
            text, box = (line.GetUTF8Text(level) or "").strip(), line.BoundingBox(level)
            if text and box:
                x0, y0, x1, y1 = box
                out.append([round(100 * x0 / w, 3), round(100 * y0 / h, 3), round(100 * (x1 - x0) / w, 3),
                            round(100 * (y1 - y0) / h, 3), text])
    return out


def _under(line, printed) -> float:
    """How much of the line's box, in square percent, lies under the boxes of the printed lines."""
    x, y, w, h, _ = line
    return sum(max(0, min(x + w, a + c) - max(x, a)) * max(0, min(y + h, b + d) - max(y, b))
               for a, b, c, d, _ in printed)


def _runs(tp, frame: _Frame):
    """Each text run pdfium finds on the page, as (box, text), the box in centipoints of the displayed page."""
    rects = map(tp.get_rect, range(tp.count_rects()))
    return [(frame.box(*rect), tp.get_text_bounded(*rect).strip()) for rect in rects]


def _overprinted(page, tp, frame: _Frame, runs) -> list:
    """The runs, each label printed over other text in its run's place, decided by layout. pdfium gives a run the text
    of every character inside its box, so a label printed over other text reads as the label and the letters under it,
    on two lines, and fits no label: on the school one motion sensor's label stands over a room name. A run whose text
    holds more than one line is read again from its characters: those inside its box, cut where a line breaks or the
    character order skips a character outside. Its own line is the piece whose box best covers the run's box. It is a
    label when it fits LABEL as a whole, does not run on into a letter or digit outside the box (a piece of a longer
    tag), and each of its characters is drawn: where two texts share a place one often covers the other, as two scale
    bars' captions do on the third test tender."""
    if not any("\n" in text for _, text in runs):
        return runs
    chars = [chr(pdfium_c.FPDFText_GetUnicode(tp.raw, i) or 32) for i in range(tp.count_chars())]
    boxes = {i: frame.box(*tp.get_charbox(i)) for i, ch in enumerate(chars) if ch > " "}
    by_x = sorted(((x0 + x1) / 2, i) for i, (x0, _, x1, _) in boxes.items())
    out = list(runs)
    for k, (box, text) in enumerate(runs):
        if "\n" not in text:
            continue
        x0, y0, x1, y1 = box
        near = by_x[bisect.bisect_left(by_x, (x0, -1)):bisect.bisect_right(by_x, (x1, len(chars)))]
        pieces = []
        for i in sorted(i for _, i in near if y0 <= (boxes[i][1] + boxes[i][3]) / 2 <= y1):
            if pieces and all(c.isspace() and c not in "\r\n" for c in chars[pieces[-1][-1] + 1:i]):
                pieces[-1].append(i)
            else:
                pieces.append([i])
        if not pieces:
            continue
        own = max(pieces, key=lambda piece: _overlap(box, _union([boxes[i] for i in piece])))
        label = "".join(chars[own[0]:own[-1] + 1])
        ends = chars[own[0] - 1:own[0]] + chars[own[-1] + 1:own[-1] + 2]
        if LABEL.match(label) and not any(c.isalnum() for c in ends) and _drawn(page, tp, frame, own, boxes):
            out[k] = (_union([boxes[i] for i in own]), label)
    return out


def _drawn(page, tp, frame: _Frame, chars, boxes, scale=4) -> bool:
    """Whether each of the characters is drawn: their box rendered with their text objects as they are, and again with
    those set invisible, differs inside each character's box."""
    objs = {}
    for i in chars:
        if obj := pdfium_c.FPDFText_GetTextObject(tp.raw, i):
            objs[ctypes.addressof(obj.contents)] = obj
    x0, y0, x1, y1 = (v / 100 for v in _union([boxes[i] for i in chars]))
    w, h = frame.sx / 100, frame.sy / 100
    left, top = max(0, x0 - 1), max(0, y0 - 1)
    crop = (left, max(0, h - y1 - 1), max(0, w - x1 - 1), top)
    shown = page.render(scale=scale, crop=crop, may_draw_forms=False).to_pil()
    modes = [(obj, pdfium_c.FPDFTextObj_GetTextRenderMode(obj)) for obj in objs.values()]
    for obj, _ in modes:
        pdfium_c.FPDFTextObj_SetTextRenderMode(obj, pdfium_c.FPDF_TEXTRENDERMODE_INVISIBLE)
    hidden = page.render(scale=scale, crop=crop, may_draw_forms=False).to_pil()
    for obj, mode in modes:
        pdfium_c.FPDFTextObj_SetTextRenderMode(obj, mode)
    diff = ImageChops.difference(shown.convert("RGB"), hidden.convert("RGB"))

    def pixels(b):
        return (round((b[0] / 100 - left) * scale), round((b[1] / 100 - top) * scale),
                round((b[2] / 100 - left) * scale), round((b[3] / 100 - top) * scale))
    return all(diff.crop(pixels(boxes[i])).getbbox() for i in chars)


def _union(boxes):
    return tuple(f(b[k] for b in boxes) for k, f in enumerate((min, min, max, max)))


def _overlap(a, b) -> float:
    """How much two boxes overlap: the area they share over the area they cover together."""
    shared = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
    covered = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - shared
    return shared / covered if covered > 0 else 0


def _labels(runs, frame: _Frame, leave_out: Collection[int] = ()):
    """{label: [[x, y], ...]}: each run with a letter and a digit, at its top left in percent of the page."""
    labels = {}
    for k, (box, tok) in enumerate(runs):
        if k not in leave_out and LABEL.match(tok):
            x, y, _, _ = frame.pct(*box)
            labels.setdefault(tok, []).append([round(x, 1), round(y, 1)])
    return labels


def _legend(runs) -> set[int]:
    """The label runs that are rows of a legend, decided by layout alone. A row is a label written along its line, its
    box at least as wide as tall, whose next run on its line, starting within LEGEND_GAP label heights after it with
    its middle on the label's line, is explaining text: no label, and at least LEGEND_TEXT characters, more than a
    label can hold. A legend is a column of such rows: a row counts when another row's label and text start where its
    own do, within a label height. On the school each sheet prints every motion sensor's label once more in such a
    column, and code counted one too many on each sheet. A label on the plan with a note beside it stands alone, a
    label written up the page beside a note is no row, and neither is a label whose tag goes on in a smaller run, as
    two flat tags one above the other on a plan do."""
    rows = {}
    for k, ((x0, y0, x1, y1), tok) in enumerate(runs):
        h = y1 - y0
        if h <= 0 or x1 - x0 < h or not LABEL.match(tok):
            continue
        after = [(a0, text) for j, ((a0, b0, _, b1), text) in enumerate(runs)
                 if j != k and text and x1 - h / 2 <= a0 <= x1 + LEGEND_GAP * h and y0 <= (b0 + b1) / 2 <= y1]
        if after and len((nxt := min(after))[1]) >= LEGEND_TEXT and not LABEL.match(nxt[1]):
            rows[k] = (x0, nxt[0], h)
    return {k for k, (lx, tx, h) in rows.items()
            if any(j != k and abs(lx - mx) <= h and abs(tx - nx) <= h for j, (mx, nx, _) in rows.items())}


def _column_labels(boxes, page):
    """Three distinct stacked labels followed by aligned long descriptions. Work in physical points.

    The label and its description can differ in size and baseline. Require vertical overlap
    and inspect the nearest run so a smaller continuation of a tag blocks a match.
    """
    sx, sy = page["w"] / 100, page["h"] / 100
    runs = sorted((x * sx, y * sy, w * sx, h * sy, text, (round(x, 1), round(y, 1)))
                  for x, y, w, h, text in boxes)
    rows = []
    for x, y, w, h, token, at in runs:
        if h <= 0 or w < h or not LABEL.fullmatch(token):
            continue
        left = x + w
        start = bisect.bisect_left(runs, (left - h / 2,))
        end = bisect.bisect_left(runs, (left + 4 * h,))
        for a, b, _, height, text, _ in runs[start:end]:
            if min(y + h, b + height) - max(y, b) < h / 2:
                continue
            if len(text) >= LEGEND_TEXT and not LABEL.fullmatch(text):
                rows.append((x, y, h, a, token, at))
            break
    # Insist on a middle row with neighbours both above and below, at comparable spacing.
    legend = set()
    for x, y, h, a, token, at in rows:
        peers = [(v, t, p) for u, v, height, b, t, p in rows
                 if abs(x - u) <= h / 2 and abs(a - b) <= h / 2 and abs(h - height) <= h / 4
                 and h < abs(y - v) <= 8 * h and t != token]
        above = max((z for z in peers if z[0] < y), default=None)
        below = min((z for z in peers if z[0] > y), default=None)
        if above and below and above[1] != below[1] and abs(above[0] + below[0] - 2 * y) <= h:
            legend.update(((token, at), above[1:], below[1:]))
    return legend


def quality_labels(page: dict, lines: list, found: dict) -> dict:
    """Correct the same two native PDF layouts in the input list and the post-check index.

    The bounded PDF text can concatenate two coincident prints or omit both. A shared
    rounded marker alone proves nothing. Require two identical whole native boxes,
    no other text at the marker and an independently indexed occurrence on this sheet.
    """
    if page.get("ocr") or not found or max(page.get("w", 0), page.get("h", 0)) < INDEX_FROM_PT:
        return found
    boxes = Counter((*line[:4], line[4].strip()) for line in lines)
    occupied = Counter((round(x, 1), round(y, 1)) for x, y, *_ in boxes)
    marks = defaultdict(list)
    for token, points in found.items():
        for point in points:
            marks[tuple(point)].append(token)
    legend = {(token, at) for token, at in _column_labels(boxes, page) if occupied[at] == 1}
    singles = {token for (x, y, _, _, token), n in boxes.items() if n == 1
               and token in marks[at := (round(x, 1), round(y, 1))] and (token, at) not in legend}
    out = {t: [p for p in points if (t, tuple(p)) not in legend] for t, points in found.items()}
    for (x, y, w, h, token), n in boxes.items():
        at = round(x, 1), round(y, 1)
        if (n != 2 or min(w, h) <= 0 or token not in singles or occupied[at] != 1 or not LABEL.fullmatch(token)):
            continue
        if marks[at] == [token * 2] * 2:
            out[token * 2] = [p for p in out[token * 2] if tuple(p) != at]
        elif marks[at]:
            continue
        if (token, at) not in legend:
            out[token].append(list(at))
    return {t: points for t, points in out.items() if points}


def labels(data: dict, *, quality_lines: dict | None = None) -> dict:
    """Code's label index, {doc: {page: {label: [[x, y], ...]}}}, as b/labels.json holds it: on each page of A3 or
    larger, the runs _labels finds but the rows of a legend, with a label printed over other text in place of its run
    (_overprinted). A page of A3 or larger that is no PDF page has none. It reads each PDF again at the path intake.json
    holds, so a stored run gets the index of the code that builds its result; the request is made from intake.json
    and does not change."""
    out = {}
    for f in data["files"]:
        pages = [pg for pg in f["pages"] if max(pg["w"], pg["h"]) >= INDEX_FROM_PT]
        if not pages:
            continue
        doc = out[f["id"]] = {}
        pdf = pdfium.PdfDocument(f["path"]) if f["kind"] == "pdf" else None
        for pg in pages:
            found = {}
            if pdf:
                page = pdf[pg["p"] - 1]
                frame = _Frame(page, *page.get_size())
                tp = page.get_textpage()
                runs = _runs(tp, frame)
                found = _labels(_overprinted(page, tp, frame, runs), frame, _legend(runs))
                if quality_lines is not None:
                    found = quality_labels(pg, quality_lines[f["id"]][pg["p"] - 1], found)
            doc[str(pg["p"])] = found
        if pdf:
            pdf.close()
    return out


def _notes(page, frame: _Frame):
    """Each line of the notes typed over the page, as [x, y, w, h, text] in percent over its note's whole box: a
    FreeText annotation, the one kind the PDF shows as text on the page, with text of its own. A mark of another kind
    keeps its text in a pop-up or as a description the page does not show."""
    out = []
    for k in range(pdfium_c.FPDFPage_GetAnnotCount(page.raw)):
        annot = pdfium_c.FPDFPage_GetAnnot(page.raw, k)
        if pdfium_c.FPDFAnnot_GetSubtype(annot) == pdfium_c.FPDF_ANNOT_FREETEXT:
            rect = pdfium_c.FS_RECTF()
            pdfium_c.FPDFAnnot_GetRect(annot, rect)
            box = frame.pct(*frame.box(rect.left, rect.bottom, rect.right, rect.top))
            size = pdfium_c.FPDFAnnot_GetStringValue(annot, b"Contents", None, 0)
            buf = ctypes.create_string_buffer(size)
            pdfium_c.FPDFAnnot_GetStringValue(annot, b"Contents", ctypes.cast(buf, pdfium_c.FPDF_WIDESTRING), size)
            text = buf.raw[:-2].decode("utf-16-le", "ignore")     # pdfium passes on half a broken character
            out += [[*box, t] for t in map(str.strip, text.splitlines()) if t]
        pdfium_c.FPDFPage_CloseAnnot(annot)
    return out


def workers(count: int | None = None) -> Executor:
    """The worker processes that read and draw the pages of PDFs: count, else ESTIM_INTAKE_WORKERS for a measurement,
    else one per processor thread of this machine. Each starts as a new process, as on macOS, so the Linux server runs
    the same way; each opens a PDF itself, as pdfium is not safe on threads. One worker is the process that asks for a
    result. Leaving the pool waits for what its worker processes were handed."""
    count = count or int(os.environ.get("ESTIM_INTAKE_WORKERS") or os.cpu_count() or 1)
    if count == 1:
        return _Here()
    return ProcessPoolExecutor(count, multiprocessing.get_context("spawn"), _worker, (os.getpid(),))


class _Here(Executor):
    """The process that asks for a result as its one worker: each call runs when its result is asked for, so a PDF is
    read when intake keeps it and a picture is drawn when a preview or the final check needs it."""

    def submit(self, fn, /, *args, **kwargs):
        return _Later(lambda: fn(*args, **kwargs))


class _Later(Future):
    def __init__(self, call):
        super().__init__()
        self.call = call

    def start(self):
        """A single-worker preview can advance this task. Report any drawing error at the normal check."""
        if not self.done():
            try:
                self.result()
            except Exception as e:
                self.set_exception(e)

    def result(self, timeout=None):
        if not self.done():
            self.set_result(self.call())
        return super().result(timeout)


def _worker(parent: int) -> None:
    """A worker ends itself once the process that started it is gone: run.py's cancel ends that process at once and
    leaves its workers to end on their own."""
    def watch():
        while os.getppid() == parent:
            time.sleep(0.2)
        os._exit(1)
    threading.Thread(target=watch, daemon=True).start()


def pdf_pages(path: Path, pool: Executor) -> list[Future]:
    """The text pass of a PDF: its pages handed to the workers PAGES_PER_TASK at a time, each future giving its pages in
    order as (entry, lines) (_pdf_text). It is opened here only to count its pages, so a PDF that does not open raises
    PdfiumError here."""
    pdf = pdfium.PdfDocument(str(path))
    n = len(pdf)
    pdf.close()
    return [pool.submit(_pdf_text, path, k, min(n, k + PAGES_PER_TASK), TESSDATA) for k in range(0, n, PAGES_PER_TASK)]


def _pdf_text(path: Path, first: int, last: int, tessdata: Path) -> list[tuple[dict, list]]:
    """Pages first to last - 1 of a PDF, read in a worker: each page's entry in intake.json and its lines. tessdata is
    the Tesseract model of the process that started the worker."""
    pdf = pdfium.PdfDocument(str(path))
    out = []
    for i in range(first, last):
        page = pdf[i]
        w, h = page.get_size()
        tp = page.get_textpage()
        frame = _Frame(page, w, h)
        entry = {"p": i + 1, "w": round(w), "h": round(h), "text": tp.get_text_range()}
        if max(w, h) > A3_LONG_SIDE_PT:
            entry["drawing"] = True
            entry["labels"] = _labels(_overprinted(page, tp, frame, _runs(tp, frame)), frame)
        chars, printed = len("".join(entry["text"].split())), _pdf_lines(tp, frame)
        notes = _notes(page, frame)
        printed += notes
        if chars >= OCR_BELOW and chars * OCR_PATHS > sum(1 for _ in page.get_objects([pdfium_c.FPDF_PAGEOBJ_PATH])):
            out.append((entry, printed))
            entry["text"] = "\n".join([entry["text"]] + [ln[4] for ln in notes])
        else:
            picture = page.render(scale=OCR_DPI / 72, grayscale=True).to_pil()  # pyright: ignore[reportArgumentType]
            read = [ln for ln in _ocr_lines(picture, tessdata) if 2 * _under(ln, printed) < ln[2] * ln[3]]
            out.append((entry, printed + read))
            head = [entry["text"]] if chars else []
            entry["text"], entry["ocr"] = "\n".join(head + [ln[4] for ln in notes + read]), True
    pdf.close()
    return out


def _pdf_pictures(path: Path, doc: str, pages: list[int], b: Path) -> None:
    """The pictures of these pages of a PDF, drawn in a worker (_images)."""
    pdf = pdfium.PdfDocument(str(path))
    for p in pages:
        page = pdf[p - 1]
        w, h = page.get_size()
        scale = DRAWING_PX / max(w, h) if max(w, h) > A3_LONG_SIDE_PT else PAGE_PX / w
        _images(b, doc, p, page.render(scale=scale, fill_color=(255, 255, 255, 255)).to_pil())
    pdf.close()


def _draw_missing(pool: Executor, b: Path, pdfs: dict[str, tuple[Path, list[int]]], deferred=None,
                  cited=None) -> list[Future]:
    """Each page of each PDF {doc: (path, pages)} whose picture or thumb b lacks, handed to the workers PAGES_PER_TASK
    pages at a time: each future ends when its pages are drawn. A picture in b is of the file whose text is kept: intake
    removes the pictures of a PDF before it keeps the text it read again."""
    missing = {doc: (path, [p for p in pages if not all((b / folder / f"{doc}-{p}.webp").is_file()
                                                        for folder in ("pages", "thumbs"))])
               for doc, (path, pages) in pdfs.items()}
    tasks = []
    for doc, (path, pages) in missing.items():
        for k in range(0, len(pages), PAGES_PER_TASK):
            group = pages[k:k + PAGES_PER_TASK]
            task = pool.submit(_pdf_pictures, path, doc, group, b)
            if deferred is not None and isinstance(task, _Later):
                deferred.update({(doc, p): task.start for p in group})
            if cited is not None:
                cited.update({(doc, p): task.result for p in group})
            tasks.append(task)
    return tasks


def _pdfs(files: list[dict]) -> dict[str, tuple[Path, list[int]]]:
    """Each PDF of intake.json's files, {doc: (path, pages)}."""
    return {f["id"]: (Path(f["path"]), [pg["p"] for pg in f["pages"]]) for f in files if f["kind"] == "pdf"}


def pictures(pool: Executor, run: Path, data: dict, deferred=None, *, cited=None) -> list[Future]:
    """The pictures of the PDF pages that run/b lacks, handed to the workers to be drawn while the model reads: each
    future ends when its pages are drawn, or raises why one cannot be. Intake drew those the duplicate check compares;
    a cut or a cancel may have left others undrawn, so a continued run draws those too."""
    return _draw_missing(pool, run / "b", _pdfs(data["files"]), deferred, cited)


class Unreadable(Exception):
    """A file of a kind intake reads that cannot be read: intake lists it as unread and goes on with the rest. A reader
    raises it where a library opens or reads the file, for the errors the library raises on a damaged file; an error in
    intake's own code after the file opened, or a fault of this machine, still ends the reading."""


def image_pages(path: Path, doc: str, b: Path):
    """An image file as one page: the picture as it is, laid on white, read by Tesseract as a scanned page is, and
    marked `ocr`. Its size in points comes from the resolution the file states, 72 dpi when it states none, and past
    A3 it is a drawing. A file of several pictures gives its first, and its page says how many the file holds, so
    the rest are listed as not read. A picture PIL refuses, too large or broken, is Unreadable."""
    try:
        with Image.open(path) as im:
            count = getattr(im, "n_frames", 1)
            dpi = float((im.info.get("dpi") or (72, 72))[0]) or 72.0
            picture = Image.alpha_composite(Image.new("RGBA", im.size, "white"), im.convert("RGBA")).convert("RGB")
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as e:
        raise Unreadable(str(e)) from None
    w, h = picture.width * 72 / dpi, picture.height * 72 / dpi
    lines = _ocr_lines(picture.convert("L"), TESSDATA)
    entry = {"p": 1, "w": round(w), "h": round(h), "text": "\n".join(ln[4] for ln in lines), "ocr": True,
             **({"pictures": count} if count > 1 else {})}
    drawing = max(w, h) > A3_LONG_SIDE_PT
    if drawing:
        entry["drawing"] = True
    scale = min(1, DRAWING_PX / max(picture.size) if drawing else PAGE_PX / picture.width)
    _images(b, doc, 1, picture.resize((max(1, round(picture.width * scale)), max(1, round(picture.height * scale))),
                                      Image.Resampling.LANCZOS))
    return [entry], [lines], False


def _stacked(texts, doc: str, b: Path):
    """Text stacked line by line on A4 pages drawn with a bundled font: the boxes are where this image puts the
    text, not where Word would."""
    lines = [[]]
    for t in texts:
        for raw in t.splitlines() or [""]:
            for k in range(0, max(len(raw), 1), 110):
                if len(lines[-1]) == PLAIN_LINES:
                    lines.append([])
                piece = raw[k:k + 110]
                if piece.strip():
                    y = 6 + 2 * len(lines[-1])
                    lines[-1].append([8.0, float(y), round(min(84.0, 0.62 * len(piece)), 3), 1.6, piece])
                else:
                    lines[-1].append(None)
    lines = [[ln for ln in page if ln] for page in lines]
    _draw(lines, doc, b)
    return lines


def _draw(lines, doc: str, b: Path) -> None:
    """Each page of lines drawn on a plain page in the bundled font, each text where its box starts."""
    font = ImageFont.truetype(str(FONT), 18)
    for n, page in enumerate(lines, 1):
        img = Image.new("RGB", PLAIN, "white")
        draw = ImageDraw.Draw(img)
        for x, y, _, _, t in page:
            draw.text((x / 100 * PLAIN[0], y / 100 * PLAIN[1]), t, fill="black", font=font)
        _images(b, doc, n, img)


# ---- spreadsheets ----

# For each printed box, keep the offset of a sensitive value and the address only for a complete cell.
SheetRow = list[tuple[str, int | None, str | None]]


def _number(v: float, fmt: str) -> str:
    """A number as Swedish Excel shows it in the format's first section: its decimals, rounded half away from zero on
    the number as written, the thousands grouped by a space when the format groups them, times 100 with % for a
    percentage, and the text the format adds, such as kr. General, or a format without digits, shows a whole number
    with every digit and any other with up to ten significant digits, never as a power of ten."""
    head, tail, spec, percent = [], [], "", False
    for tok in NUMBER_FORMAT.findall(fmt.split(";")[0]):
        if tok.lower() == "general":
            spec = "General"
        elif tok[0] in "0#?,.":
            spec += tok
        elif tok == "%":
            percent = True
            (tail if spec else head).append(tok)
        elif tok.startswith("[$"):
            # [$kr-41D] prints kr. The locale after the dash and locale-only tokens like [$-409] print nothing.
            (tail if spec else head).append(tok[2:-1].partition("-")[0])
        elif tok[0] not in "_*[":
            (tail if spec else head).append(tok[1:-1] if tok[0] == '"' else tok[-1])
    written = Decimal(repr(v))                    # 2.675 as written, not the binary float just under it
    if spec == "General" or not spec.strip(",."):
        digits = str(int(written)) if written == written.to_integral_value() else f"{Decimal(f'{v:.10g}'):f}"
        digits = digits.replace(".", ",")
        return "".join(head) + digits + "".join(tail) if spec == "General" else digits
    whole, _, part = spec.partition(".")
    decimals = sum(1 for c in part if c in "0#?")
    x = (abs(written) * (100 if percent else 1)).quantize(Decimal(1).scaleb(-decimals), ROUND_HALF_UP)
    digits = f"{x:,.{decimals}f}".replace(",", " " if "," in whole else "").replace(".", ",")
    return ("-" if v < 0 and digits.strip("0, ") else "") + "".join(head) + digits + "".join(tail)


def _shown(v, fmt: str) -> str:
    """A cell's value as Excel shows it: a date as YYYY-MM-DD (with the time when it has one), a number by `_number`,
    TRUE and FALSE as Swedish Excel writes them, any other value as its text on one line. A formula's value is the
    one Excel saved with the file."""
    if isinstance(v, dt.datetime):
        return v.date().isoformat() if v.time() == dt.time() else v.isoformat(" ", "minutes")
    if isinstance(v, bool):
        return "SANT" if v else "FALSKT"
    if isinstance(v, int | float):
        return _number(v, fmt)
    return "" if v is None else " ".join(str(v).split())


def _private_format(fmt: str) -> bool:
    """Include inherited currency formats even when the data-only cell displays a bare number."""
    shown = []
    for token in NUMBER_FORMAT.findall(fmt):
        if token.startswith("[$"):
            if token[2:-1].partition("-")[0]:
                return True
        elif token[0] in "_*[":
            continue
        elif "%" in token or any(unicodedata.category(c) == "Sc" for c in token):
            return True
        elif token[0] in "0#?,." or token.lower() == "general":
            shown.append("0")
        else:
            shown.append(token[1:-1] if token[0] == '"' else token[-1])
    # Apply the same kr/SEK boundaries to quoted, escaped and plain format text as to printed cells.
    return SHEET_UNIT.search("".join(shown)) is not None


def _workbook(raw: bytes, typed: bool):
    """(name, hidden, rows) of each sheet with content, a row as (hidden, [(address, text, private)]) of cells with
    text. Read from the bytes, so that a workbook saved under the old .xls name opens too."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")       # openpyxl warns about the styles and extensions it does not read
        try:
            wb = openpyxl.load_workbook(io.BytesIO(raw), data_only=True)
            private = workbook.private_cells(raw, _private_format) if typed else [set() for _ in wb.worksheets]
        except MemoryError:
            raise                           # this machine's fault, not the file's
        except Exception as e:
            raise Unreadable(str(e)) from None
    out = []
    for ws, sensitive in zip(wb.worksheets, private, strict=True):
        rows = [(bool(ws.row_dimensions[r].hidden), cells) for r, row in enumerate(ws.iter_rows(), 1)
                if (cells := [(c.coordinate, t, (r, c.column) in sensitive)
                              for c in row if (t := _shown(c.value, c.number_format))])]
        if rows:
            out.append((ws.title, ws.sheet_state != "visible", rows))
    return out


def _csv(path: Path):
    """A CSV file as one sheet without a name, each record a row and each field a cell addressed as in Excel."""
    text = path.read_bytes().decode("utf-8-sig", errors="replace")
    try:
        dialect = csv.Sniffer().sniff(text[:4096], ";,\t")
    except csv.Error:
        dialect = csv.excel
    try:
        records = list(csv.reader(io.StringIO(text), dialect))
    except csv.Error as e:                    # a field longer than the csv module reads
        raise Unreadable(str(e)) from None
    rows = [(False, cells) for n, record in enumerate(records, 1)
            if (cells := [(f"{get_column_letter(i + 1)}{n}", t, False) for i, v in enumerate(record)
                          if (t := " ".join(v.split()))])]
    return [(None, False, rows)] if rows else []


def sheet_body(text: str):
    """Keep offsets, but never treat a generated coordinate like KR5 or A1: as part of a price."""
    return SHEET_ADDRESS.sub(lambda m: "X" * len(m[0]), text)


def _sheet_words(text: str):
    """Keep the original spaces within a number and its unit in one box, including when the row spans pages."""
    breaks = {i for i, char in enumerate(text) if char == " "}
    for group in SHEET_GROUP.finditer(text):
        breaks.difference_update(range(*group.span()))
    # Pair a unit only once. In "10 kr 20 kr", the first kr belongs to 10 and the space after it can wrap.
    end = -1
    for unit in SHEET_UNIT.finditer(sheet_body(text)):
        if unit.start() <= end:
            continue
        breaks.difference_update(range(*unit.span()))
        end = unit.end()
        while end < len(text) and end not in breaks:
            end += 1
    start = 0
    for i in sorted(breaks):
        yield text[start:i]
        start = i + 1
    yield text[start:]


def _fit(text: str, font, room: float, *, workbook: bool = True) -> list[str]:
    """The text in pieces no wider than room, broken between words, and inside a word only when it alone is wider."""
    if font.getlength(text) <= room:
        return [text]
    out, cur = [], ""
    joins = workbook and SHEET_UNIT.search(text) is not None
    for word in _sheet_words(text) if joins else text.split(" "):
        if font.getlength(f"{cur} {word}" if cur else word) <= room:
            cur = f"{cur} {word}" if cur else word
            continue
        if cur:
            out.append(cur)
        while font.getlength(word) > room:
            if joins and SHEET_UNIT.search(word):
                raise Unreadable("a number with its currency unit is wider than a spreadsheet page")
            k = max(1, int(len(word) * room / font.getlength(word)))
            out, word = [*out, word[:k]], word[k:]
        cur = word
    return out + ([cur] if cur else [])


def sheet_pages(path: Path, doc: str, b: Path, *, typed: bool = False):
    """A spreadsheet drawn on plain pages: each sheet from a new page, and each page starts with the sheet's name.
    Then the sheet's rows with text in order, each cell as its address and the text Excel shows, so the sheet, the row
    and the column of every text can be read on the page and in its text. A row too wide for the page goes on over
    the next lines. A hidden sheet or row is read like the rest and says that it is hidden. An empty cell draws
    nothing. The page text holds a line per drawn line, its cells apart by a tab."""
    sheets = _csv(path) if path.suffix.lower() == ".csv" else _workbook(path.read_bytes(), typed)
    entries, lines = _sheet_boxes(sheets, typed)
    _draw(lines, doc, b)
    return entries, lines, False


def _sheet_boxes(sheets, typed: bool):
    font = ImageFont.truetype(str(FONT), 18)
    room, gap = 0.84 * PLAIN[0], font.getlength("    ")
    # Keep the boundary of the generated address beside each private value until its final page and box are known.
    pages: list[list[SheetRow]] = []
    for name, hidden, rows in sheets:
        head: list[SheetRow] = []
        if name is not None:
            head.append([(f"Blad: {name}" + (" (dolt)" if hidden else ""), None, None)])
        page = None
        for row_hidden, cells in rows:
            drawn: list[SheetRow] = [[("(dold rad)", None, None)] if row_hidden else []]
            for address, value, private in cells:
                prefix = address + ": "
                parts = _fit(prefix + value, font, room, workbook=name is not None)
                for n, part in enumerate(parts):
                    used = sum(font.getlength(t) + gap for t, _, _ in drawn[-1])
                    if drawn[-1] and used + font.getlength(part) > room:
                        drawn.append([])
                    offset = (0 if n else len(prefix)) if private else None
                    drawn[-1].append((part, offset, address if len(parts) == 1 else None))
            if page is not None and len(page) + len(drawn) > PLAIN_LINES and len(page) > len(head):
                page = None                   # the row starts the next page
            for texts in drawn:
                if page is None or len(page) == PLAIN_LINES:
                    page = [*head]
                    pages.append(page)
                page.append(texts)
    lines, entries = [], []
    for page in pages:
        lines.append([])
        spans, cells = [], []
        for k, texts in enumerate(page):
            x = 8.0
            for t, offset, address in texts:
                cells.append(address)
                if offset is not None:
                    digits = [i for i in range(offset, len(t)) if t[i].isdecimal()]
                    if digits:
                        spans.append([len(lines[-1]), digits[0], digits[-1] + 1])
                w = 100 * font.getlength(t) / PLAIN[0]
                lines[-1].append([round(x, 3), float(6 + 2 * k), round(w, 3), 1.6, t])
                x += w + 100 * gap / PLAIN[0]
        text = "\n".join("\t".join(t for t, _, _ in row) for row in page)
        entries.append({"p": len(lines), "w": 595, "h": 842, "text": text,
                        **({"private_numbers": spans, "whole_cells": cells} if typed else {})})
    return entries, lines


def whole_cells(file: dict, boxes: list) -> list:
    """Return original addresses for single-box labels. Older intakes need the unchanged workbook as proof."""
    pages = file["pages"]
    if not any("whole_cells" in p for p in pages):
        try:
            pages, original = _sheet_boxes(_workbook(workbook.verified_bytes(file), True), True)
        except (OSError, Unreadable) as error:
            raise ValueError("cannot verify original workbook cell boundaries") from error
        if original != boxes:
            raise ValueError("workbook boxes differ from intake")
    for page, lines in zip(pages, boxes, strict=True):
        if not isinstance(page.get("whole_cells"), list) or len(page["whole_cells"]) != len(lines):
            raise ValueError("incomplete workbook cell index")
    return [p["whole_cells"] for p in pages]


def docx_pages(path: Path, doc: str, b: Path):
    from pipeline import docx_render as DR
    from pipeline.docx_render.document import SourceDocument
    from pipeline.docx_render.glue import word_pages
    raw = path.read_bytes()
    try:
        docx.Document(io.BytesIO(raw))       # word_pages opens it again: it is vendored as it is
    except MemoryError:
        raise                               # this machine's fault, not the file's
    except Exception as e:
        raise Unreadable(str(e)) from None
    try:
        texts = word_pages(str(path))
    except (ValueError, InvalidXmlError) as e:   # what python-docx raises on a table it cannot walk
        raise Unreadable(str(e)) from None
    try:
        r = DR.render(raw, SourceDocument.from_page_texts(doc, path.name, texts, raw))
        drawn = [(w, h, img) for w, h, img in r.pages]
        lines, approx = r.lines(), False
    except Exception:            # the renderer's Fallback or any failure: keep verified text on plain pages
        lines, approx = _stacked(texts, doc, b), True
        drawn = [(1241, 1754, None)] * len(lines)
    pages = []
    for i, (w, h, img) in enumerate(drawn):
        if img is not None:
            _images(b, doc, i + 1, img)
        pages.append({"p": i + 1, "w": round(w / 12700) if not approx else 595,
                      "h": round(h / 12700) if not approx else 842,
                      "text": "\n".join(ln[4] for ln in lines[i])})
    return pages, lines, approx


def _looks_same(b: Path, page: tuple[str, int], earlier: tuple[str, int]) -> bool:
    ims = [Image.open(b / "pages" / f"{d}-{p}.webp").convert("L") for d, p in (page, earlier)]
    size = (COPY_CHECK_PX, max(1, round(ims[0].height * COPY_CHECK_PX / ims[0].width)))
    small = [im.resize(size, Image.Resampling.BOX) for im in ims]
    return not any(ImageChops.difference(*small).histogram()[COPY_MAX_GREY + 1:])


# ---- the folder ----

def _collect(root: Path, work: Path, out: list, prefix: str = "", room: int | None = None) -> int:
    """Each file under root as (name, path, why it is not read or None), a zip's files in its place. A zip is unpacked
    under work/unzipped a file at a time, and a file of it that would land outside the zip's folder is left out. A zip
    that cannot be opened, holds no file, or would unpack to more than the zips before it left of ZIP_ROOM is listed
    itself, and nothing of it is written. Each file of a zip is first unpacked to <zip folder>.parts/<n> and then moved
    into the zip's folder; one that zipfile cannot unpack, or that cannot be moved there (a name too long for the disk,
    or one the zip also gives a folder), stays in .parts and is listed after the zip's other files with why
    (ZIP_ERRORS). A fault of this machine, a full disk or a refused write, ends the reading. Returns the room left."""
    room = ZIP_ROOM if room is None else room
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.name.startswith("."):
            continue
        rel = prefix + str(path.relative_to(root))
        if path.suffix.lower() != ".zip":
            out.append((rel, path, None))
            continue
        try:
            z = zipfile.ZipFile(path)
        except (zipfile.BadZipFile, NotImplementedError):
            out.append((rel, path, ("zip", "the zip file cannot be unpacked")))
            continue
        dest = work / "unzipped" / hashlib.sha256(rel.encode()).hexdigest()[:12]
        with z:
            inside = dest.resolve()
            files = [(info, target) for info in z.infolist()
                     if not info.is_dir() and inside in (target := (dest / info.filename).resolve()).parents]
            size = sum(info.file_size for info, _ in files)     # zipfile reads no more of a file than it says
            if not files:
                out.append((rel, path, ("zip-empty", "the zip file holds no file")))
                continue
            if size > room:
                out.append((rel, path, ("zip-large", "the tender's zip files would unpack to more than an upload may "
                                                     f"hold, {ZIP_ROOM / (1 << 30):g} GiB")))
                continue
            parts, broken = dest.with_name(dest.name + ".parts"), []
            parts.mkdir(parents=True, exist_ok=True)
            for n, (info, target) in enumerate(files):
                part = parts / str(n)
                try:
                    with part.open("wb") as dst, z.open(info) as src:
                        shutil.copyfileobj(src, dst)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    part.replace(target)
                except ZIP_ERRORS as e:
                    if isinstance(e, OSError) and e.errno not in ZIP_ERRNOS:
                        raise                   # this machine's fault, a full disk or a refused write, ends the reading
                    said = e.strerror if isinstance(e, OSError) and e.strerror else e     # its text names our paths
                    broken.append((f"{rel}/{target.relative_to(inside)}", part,
                                   ("broken", f"the file cannot be unpacked: {said}")))
        room = _collect(dest, work, out, rel + "/", room - size)
        out += broken
    return room


def _reader(path: Path):
    """(kind, reader) of a file, or ("unread", None). A file is a PDF whatever its name when its PDF header starts
    within its first 1024 bytes, where pdfium looks for it. A workbook saved under the old .xls name is read as the
    xlsx it is; a file in the old binary Excel format has no reader."""
    with path.open("rb") as f:
        if b"%PDF" in f.read(1024 + len(b"%PDF")):
            return "pdf", pdf_pages
    suffix = path.suffix.lower()
    if suffix == ".xls" and not zipfile.is_zipfile(path):
        return "unread", None
    return {".pdf": ("pdf", pdf_pages), ".docx": ("docx", docx_pages), ".xlsx": ("xlsx", sheet_pages),
            ".xls": ("xlsx", sheet_pages), ".csv": ("csv", sheet_pages), ".png": ("image", image_pages),
            ".jpg": ("image", image_pages), ".jpeg": ("image", image_pages), ".tif": ("image", image_pages),
            ".tiff": ("image", image_pages)}.get(suffix, ("unread", None))


# The formats that are not read and have a reason of their own, for what the estimator can do about them: a DWG is a
# drawing the client can send as a PDF.
UNREAD = {".xls": ("xls", "an Excel file in the old binary format is not read; saved as .xlsx it is"),
          ".dwg": ("dwg", "a DWG drawing is not read; as a PDF it is")}


def _unread(path: Path) -> tuple[str, str]:
    """Why intake does not read a file of this kind: the reason in one word an app can name (xls, dwg or type), and
    in English. Why a zip is not unpacked comes from _collect."""
    suffix = path.suffix.lower()
    return UNREAD.get(suffix) or ("type", (f"{suffix} files are not read" if suffix else
                                           "files without an extension are not read")
                                  + "; intake reads PDF, DOCX, XLSX, CSV and pictures")


def intake(root: Path, run: Path, mask: bool, pool: Executor, *, integrated: bool = False) -> dict:
    """The tender read in passes, with the workers of pool. The text: each PDF's pages in the workers, side by side,
    and each other file whole in this process, pictures and all. Then the pictures of the PDF pages the duplicate check
    compares, and the duplicate check. The pictures of the other PDF pages are left to pictures. What is made of each
    file is kept in run/intake/<doc>.json, of a PDF once its lines are written and of another file once its pictures
    are too. So an intake that is cut goes on at the file it was reading, and draws only the PDF pictures that are
    missing; a record of other bytes is read again. An intake that fails cancels each text task no worker has started,
    so the run ends without reading the pages left."""
    b, kept = run / "b", run / "intake"
    found = []
    _collect(root, run, found)
    files, seen_file, ids = [], {}, 0
    made, reading = {}, {}     # what is made of each file; each PDF the workers read, {doc: (path, sha, parts)}
    try:
        for rel, path, unread in found:
            sha = _sha256(path)
            f = {"name": rel, "path": str(path), "sha256": sha, "bytes": path.stat().st_size}
            files.append(f)
            if sha in seen_file and not unread:      # a file _collect gives a reason is never a copy, nor copied
                f["duplicate_of"] = seen_file[sha]
                f["kind"], f["pages"] = "duplicate", []
                continue
            ids += 1
            f["id"] = f"D{ids}"
            if not unread:
                seen_file[sha] = f["id"]
            kind, reader = _reader(path)
            if unread or reader is None:
                f["kind"], f["pages"] = "unread", []
                f["reason"], f["why"] = unread or _unread(path)
                continue
            f["kind"] = kind
            # Never stamp an interrupted older workbook read as having the new typed positions.
            record = kept / f"{f['id']}.json"
            old = load(record) if record.is_file() else {}
            typed = integrated and kind == "xlsx"
            reusable = (old.get("workbook_version") == workbook.WORKBOOK_VERSION if typed
                        else kind != "xlsx" or old.get("xlsx_currency"))
            if old.get("sha256") == sha and reusable:
                made[f["id"]] = old
            elif kind != "pdf":
                made[f["id"]] = _read(reader, path, f["id"], sha, b, record, typed)
            else:
                try:
                    reading[f["id"]] = (path, sha, pdf_pages(path, pool))
                except pdfium.PdfiumError as e:
                    made[f["id"]] = {"sha256": sha, "why": _why(e, path)}
                    save(record, made[f["id"]])
        for doc, (path, sha, parts) in reading.items():
            try:
                read = [page for part in parts for page in part.result()]
            except pdfium.PdfiumError as e:
                made[doc] = {"sha256": sha, "why": _why(e, path)}
                save(kept / f"{doc}.json", made[doc])
                continue
            for folder in ("pages", "thumbs"):       # the pictures of what was read before under this id
                for old in (b / folder).glob(f"{doc}-*.webp"):
                    old.unlink()
            save(b / "lines" / f"{doc}.json", [lines for _, lines in read])
            made[doc] = {"sha256": sha, "pages": [entry for entry, _ in read], "approx": False}
            save(kept / f"{doc}.json", made[doc])
    except BaseException:
        for _, _, parts in reading.values():     # a failed intake reads no page it has not started
            for part in parts:
                part.cancel()
        raise
    manifest = {}
    for f in files:
        if (m := made.get(f.get("id"))) is None:
            continue
        if "why" in m:
            f["kind"], f["pages"], f["reason"], f["why"] = "unread", [], "broken", m["why"]
            continue
        f["pages"], approx = m["pages"], m["approx"]
        ocr = [p["p"] for p in f["pages"] if p.get("ocr")]
        manifest[f["id"]] = {"pages": len(f["pages"]), "ar": [round(p["h"] / p["w"], 4) for p in f["pages"]],
                             "lines": True, **({"approx": True} if approx else {}), **({"ocr": ocr} if ocr else {})}
    pages = [((f["id"], pg["p"]), pg) for f in files for pg in f["pages"]]
    if mask:
        for _, pg in pages:
            pg["text"] = AMOUNT.sub(MASK, pg["text"])
    key = {page: hashlib.sha256(re.sub(r"\s+", " ", pg["text"]).encode()).hexdigest() for page, pg in pages}
    sharing = {}
    for page, pg in pages:
        sharing.setdefault(key[page], []).append((page, len(pg["text"]) > 200))
    compared = {page for group in sharing.values() if len(group) > 1 and any(long for _, long in group)
                for page, _ in group}      # each page the duplicate check may draw on
    for part in _draw_missing(pool, b, {doc: (path, [p for p in ps if (doc, p) in compared])
                                        for doc, (path, ps) in _pdfs(files).items()}):
        part.result()
    seen_page = {}
    for page, pg in pages:
        earlier = seen_page.setdefault(key[page], [])
        orig = next((o for o in earlier if _looks_same(b, page, o)), None) if len(pg["text"]) > 200 else None
        if orig:
            pg["duplicate_of"] = f"{orig[0]} p{orig[1]}"
        else:
            earlier.append(page)
    data = {"root": str(root), "masked": mask, "files": files}
    if integrated and any(f["kind"] == "xlsx" for f in files):
        data["workbook_version"] = workbook.WORKBOOK_VERSION
    save(b / "manifest.json", {"id": run.parent.name, "docs": manifest})
    save(run / "files.json", file_check(data))
    save(run / "intake.json", data)
    shutil.rmtree(run / "intake", ignore_errors=True)
    return data


def _read(reader, path: Path, doc: str, sha: str, b: Path, record: Path, typed: bool) -> dict:
    """What the reader made of a whole file in this process: its pages and whether they are approximate, or why it
    cannot be opened, kept in record once the file's lines and images are written."""
    try:
        pages, lines, approx = reader(path, doc, b, typed=True) if typed else reader(path, doc, b)
        save(b / "lines" / f"{doc}.json", lines)
        made = {"sha256": sha, "pages": pages, "approx": approx}
    except Unreadable as e:
        made = {"sha256": sha, "why": _why(e, path)}
    if typed:
        made = {**made, "workbook_version": workbook.WORKBOOK_VERSION}
    elif reader is sheet_pages and path.suffix.lower() != ".csv":
        made = {**made, "xlsx_currency": True}
    save(record, made)
    return made


def _why(e: Exception, path: Path) -> str:
    return "the file cannot be opened: " + str(e).replace(str(path), path.name)


def file_check(data: dict) -> list[dict]:
    """What code knows of each file before the model reads anything: its name, size, kind and pages, the name of the
    file it repeats byte for byte, why a file is not read with its reason (zip, zip-empty, zip-large, xls, dwg, type
    or broken), how many of its drawing pages were read from the picture with no label in their text layer
    (ocr_drawings), and how many of its pages were read from the picture and have no text (ocr_empty). An intake made
    before it kept why has a file unread only for its kind, so its reason is the kind's."""
    names = {f["id"]: f["name"] for f in data["files"] if "id" in f}
    out = []
    for f in data["files"]:
        unread = (f["reason"], f["why"]) if "reason" in f else _unread(Path(f["name"]))
        pictures = sum(1 for pg in f["pages"] if pg.get("drawing") and pg.get("ocr") and not pg.get("labels"))
        empty = sum(1 for pg in f["pages"] if pg.get("ocr") and not pg["text"])
        out.append({"name": f["name"], "bytes": f["bytes"], "kind": f["kind"], "pages": len(f["pages"]),
                    **({"duplicate_of": names[f["duplicate_of"]]} if "duplicate_of" in f else {}),
                    **({"why": unread[1], "reason": unread[0]} if f["kind"] == "unread" else {}),
                    **({"ocr_drawings": pictures} if pictures else {}), **({"ocr_empty": empty} if empty else {})})
    return out


def summary(data: dict) -> str:
    rows = []
    for f in data["files"]:
        pages = f["pages"]
        rows.append(f"{f.get('id', '--'):4} {f['kind']:9} pages {len(pages):3} drawings "
                    f"{sum(1 for p in pages if p.get('drawing')):2} dup pages "
                    f"{sum(1 for p in pages if p.get('duplicate_of')):2} ocr {sum(1 for p in pages if p.get('ocr')):2}"
                    f" chars {sum(len(p['text']) for p in pages):7}  {f['name']}"
                    + (f"  (same file as {f['duplicate_of']})" if f.get("duplicate_of") else ""))
    return "\n".join(rows)
