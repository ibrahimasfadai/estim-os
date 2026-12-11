"""Intake (code only): a tender folder -> intake.json and the source panel's files under b/.

Every file gets a sha256 and a kind; zips are unpacked. Each page of a PDF or DOCX gets its text, its line boxes
(b/lines/<doc>.json, a LinesFile) and an image (b/pages, b/thumbs). A page whose text equals an earlier page and
that looks the same drawn small is marked as a duplicate. Pages larger than A3 are drawings and get a label index:
every short text run with a letter and a digit, with its position in percent of the page. Code only counts identical
strings; what a label means is the model's job. DOCX pages come from the vendored renderer (docx_render/VENDORED.md);
when it cannot lay a file out, the text is stacked on plain pages and the manifest marks the doc `approx`.
A PDF page that prints fewer than OCR_BELOW characters (a scan), or fewer than one for every OCR_PATHS vector paths it
draws (text drawn as outlines under a short printed title), is read from its picture by Tesseract on this machine
(tessdata/VENDORED.md). Its printed lines stay as printed; each read line that printed lines do not cover by half is
added after them, to the lines and to the page text. The page is marked `ocr`, and the manifest lists it under the doc's
`ocr` so the app can say its text is machine-read.
"""
import ctypes
import hashlib
import io
import re
import zipfile
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
import tesserocr
from PIL import Image, ImageChops, ImageDraw, ImageFont

from pipeline import load, save

A3_LONG_SIDE_PT = 1191
LABEL = re.compile(r"^(?=.*[A-Za-zÅÄÖåäö])(?=.*\d)[A-Za-zÅÄÖåäö0-9/.\-]{2,8}$")
AMOUNT = re.compile(r"\d{1,3}(?:[ \u00a0]\d{3})+(?:,\d\d)?(?= ?kr)")
MASK = "[belopp maskerat]"
PAGE_PX, DRAWING_PX, THUMB_PX = 1400, 4000, 180     # page width, drawing long side, thumb width
COPY_CHECK_PX, COPY_MAX_GREY = 256, 32
FONT = Path(__file__).parent / "docx_render" / "fonts" / "dejavu" / "DejaVuSans.ttf"
OCR_BELOW, OCR_PATHS, OCR_DPI = 20, 100, 300     # see the docstring; the page is read drawn at OCR_DPI
TESSDATA = Path(__file__).parent / "tessdata"


# ---- the answer-key guard: runs before anything in the folder is read ----

def _members(raw: bytes, prefix: str):
    """(name, bytes) of every file in a zip, nested zips opened in memory."""
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        for info in z.infolist():
            if info.is_dir():
                continue
            data = z.read(info)
            name = prefix + info.filename
            yield name, data
            if name.lower().endswith(".zip"):
                yield from _members(data, name + "/")


def guard(root: Path, manifest: Path) -> None:
    """Refuse the folder if any file in it, or in a zip in it, is an answer key (MANIFEST role "estimate").
    Without a manifest there is nothing to check against: say so in one line and go on."""
    if not manifest.is_file():
        print(f"guard: nothing to check, no answer-key manifest at {manifest}", flush=True)
        return
    keys = {f["sha256"]: f"{slug}/{f['path']}" for slug, p in load(manifest)["projects"].items()
            for f in p.get("files", []) if f.get("role") == "estimate"}
    hits = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        raw = path.read_bytes()
        found = [(str(path.relative_to(root)), raw)]
        if path.suffix.lower() == ".zip":
            found += list(_members(raw, str(path.relative_to(root)) + "/"))
        hits += [f"{name} = answer key {keys[s]}" for name, data in found
                 if (s := hashlib.sha256(data).hexdigest()) in keys]
    if hits:
        raise SystemExit("refused: the tender folder holds an answer key:\n  " + "\n  ".join(hits))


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
    wider than 1.5 character heights. Joined in order they hold every character of the page text, so a quote of
    the page text resolves on them. pdfium gives a character outside the Basic Multilingual Plane as its two UTF-16
    halves, so a piece is decoded from UTF-16 as the page text is."""
    out, text, box = [], [], None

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
        if box:
            size = max(y1 - y0, box[3] - box[1], 1)
            if x0 > box[2] + 1.5 * size or x1 < box[0] or abs((y0 + y1) - (box[1] + box[3])) > size:
                flush()
                text, box = [], None
        text.append(ch)
        box = (x0, y0, x1, y1) if box is None else (min(box[0], x0), min(box[1], y0), max(box[2], x1), max(box[3], y1))
    flush()
    return out


def _ocr_lines(page):
    """The page as displayed, drawn at OCR_DPI and read by Tesseract with the Swedish model, as sparse text: its lines
    as [x, y, w, h, text] in percent, in the order Tesseract reads them."""
    img = page.render(scale=OCR_DPI / 72, grayscale=True).to_pil()
    w, h = img.size
    out = []
    with tesserocr.PyTessBaseAPI(path=str(TESSDATA), lang="swe", psm=tesserocr.PSM.SPARSE_TEXT) as api:
        api.SetImage(img)
        api.Recognize()
        level = tesserocr.RIL.TEXTLINE
        for line in tesserocr.iterate_level(api.GetIterator(), level):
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


def _labels(tp, frame: _Frame):
    labels = {}
    for r in range(tp.count_rects()):
        rect = tp.get_rect(r)
        tok = tp.get_text_bounded(*rect).strip()
        if LABEL.match(tok):
            x, y, _, _ = frame.pct(*frame.box(*rect))
            labels.setdefault(tok, []).append([round(x, 1), round(y, 1)])
    return labels


def pdf_pages(path: Path, doc: str, b: Path):
    pdf = pdfium.PdfDocument(str(path))
    pages, lines = [], []
    for i in range(len(pdf)):
        page = pdf[i]
        w, h = page.get_size()
        tp = page.get_textpage()
        frame = _Frame(page, w, h)
        entry = {"p": i + 1, "w": round(w), "h": round(h), "text": tp.get_text_range()}
        drawing = max(w, h) > A3_LONG_SIDE_PT
        if drawing:
            entry["drawing"] = True
            entry["labels"] = _labels(tp, frame)
        chars, printed = len("".join(entry["text"].split())), _pdf_lines(tp, frame)
        if chars >= OCR_BELOW and chars * OCR_PATHS > sum(1 for _ in page.get_objects([pdfium_c.FPDF_PAGEOBJ_PATH])):
            lines.append(printed)
        else:
            read = [ln for ln in _ocr_lines(page) if 2 * _under(ln, printed) < ln[2] * ln[3]]
            lines.append(printed + read)
            head = [entry["text"]] if chars else []
            entry["text"], entry["ocr"] = "\n".join(head + [ln[4] for ln in read]), True
        scale = DRAWING_PX / max(w, h) if drawing else PAGE_PX / w
        _images(b, doc, i + 1, page.render(scale=scale, fill_color=(255, 255, 255, 255)).to_pil())
        pages.append(entry)
    pdf.close()
    return pages, lines, False


def _stacked(texts, doc: str, b: Path):
    """Text stacked line by line on A4 pages drawn with a bundled font: the boxes are where this image puts the
    text, not where Word would."""
    font, size = ImageFont.truetype(str(FONT), 18), (1241, 1754)
    lines = [[]]
    for t in texts:
        for raw in t.splitlines() or [""]:
            for k in range(0, max(len(raw), 1), 110):
                if len(lines[-1]) == 44:
                    lines.append([])
                piece = raw[k:k + 110]
                if piece.strip():
                    y = 6 + 2 * len(lines[-1])
                    lines[-1].append([8.0, float(y), round(min(84.0, 0.62 * len(piece)), 3), 1.6, piece])
                else:
                    lines[-1].append(None)
    lines = [[ln for ln in page if ln] for page in lines]
    for n, page in enumerate(lines, 1):
        img = Image.new("RGB", size, "white")
        draw = ImageDraw.Draw(img)
        for x, y, _, _, t in page:
            draw.text((x / 100 * size[0], y / 100 * size[1]), t, fill="black", font=font)
        _images(b, doc, n, img)
    return lines


def docx_pages(path: Path, doc: str, b: Path):
    from pipeline import docx_render as DR
    from pipeline.docx_render.document import SourceDocument
    from pipeline.docx_render.glue import word_pages
    raw = path.read_bytes()
    texts = word_pages(str(path))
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

def _collect(root: Path, work: Path, out, prefix=""):
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.name.startswith("."):
            continue
        rel = prefix + str(path.relative_to(root))
        if path.suffix.lower() == ".zip":
            dest = work / "unzipped" / hashlib.sha256(rel.encode()).hexdigest()[:12]
            with zipfile.ZipFile(path) as z:
                for info in z.infolist():
                    target = (dest / info.filename).resolve()
                    if not info.is_dir() and str(target).startswith(str(dest.resolve())):
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(z.read(info))
            _collect(dest, work, out, rel + "/")
        else:
            out.append((rel, path))


def intake(root: Path, run: Path, mask: bool) -> dict:
    b = run / "b"
    found = []
    _collect(root, run, found)
    files, seen_file, seen_page, manifest = [], {}, {}, {}
    for rel, path in found:
        sha = hashlib.sha256(path.read_bytes()).hexdigest()
        f = {"name": rel, "path": str(path), "sha256": sha, "bytes": path.stat().st_size}
        files.append(f)
        if sha in seen_file:
            f["duplicate_of"] = seen_file[sha]
            f["kind"], f["pages"] = "duplicate", []
            continue
        f["id"] = seen_file[sha] = f"D{len(seen_file) + 1}"
        reader = {".pdf": pdf_pages, ".docx": docx_pages}.get(path.suffix.lower())
        if reader is None:
            f["kind"], f["pages"] = "unread", []
            continue
        f["kind"] = path.suffix.lower()[1:]
        f["pages"], lines, approx = reader(path, f["id"], b)
        save(b / "lines" / f"{f['id']}.json", lines)
        ocr = [p["p"] for p in f["pages"] if p.get("ocr")]
        manifest[f["id"]] = {"pages": len(f["pages"]), "ar": [round(p["h"] / p["w"], 4) for p in f["pages"]],
                             "lines": True, **({"approx": True} if approx else {}), **({"ocr": ocr} if ocr else {})}
        for pg in f["pages"]:
            if mask:
                pg["text"] = AMOUNT.sub(MASK, pg["text"])
            key = hashlib.sha256(re.sub(r"\s+", " ", pg["text"]).encode()).hexdigest()
            page, earlier = (f["id"], pg["p"]), seen_page.setdefault(key, [])
            orig = next((o for o in earlier if _looks_same(b, page, o)), None) if len(pg["text"]) > 200 else None
            if orig:
                pg["duplicate_of"] = f"{orig[0]} p{orig[1]}"
            else:
                earlier.append(page)
    data = {"root": str(root), "masked": mask, "files": files}
    save(b / "manifest.json", {"id": run.parent.name, "docs": manifest})
    save(run / "intake.json", data)
    return data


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
