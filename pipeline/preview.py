"""Requirements and provisional counts from completed groups, separate from the result."""
import hashlib
import json
import math
import re
import threading
from collections.abc import Callable
from contextlib import suppress
from functools import lru_cache
from itertools import groupby
from pathlib import Path
from uuid import uuid4

from pipeline import drawings, dump, load, save
from pipeline.check import WORKBOOK_AMOUNT, place, resolve_quote, unique_lines
from pipeline.intake import MASK
from pipeline.workbook import indexed_lines

_writing = threading.RLock()

# These additional forms apply only to the ordinary preview. Preserve the reader's original masking contract.
_CURRENCY = re.compile(r"(?<![^\W\d_])(?:kronor|krona|[tm](?:kr|sek))(?![^\W_])|(?<=\d)\s*:\s*[-–—−]", re.I)
_LEFT_NUMBER = re.compile(r"(?:[+−–—±/<>≤≥-]|\d(?:\s*[.,:])?)\s*$")
_RIGHT_NUMBER = re.compile(r"\s*(?:[−–—/%-]|(?:[.,:]\s*)?\d)")


def _priced(text: str) -> bool:
    return MASK in text or any(WORKBOOK_AMOUNT.spans(_CURRENCY.sub("kr", text)))


def _ordinary_ref(ref, eligible, lines):
    """Never use a relocated legacy quote or let a batch cite a page it wasn't shown."""
    if not isinstance(ref, dict):
        return None
    d, p, q = ref.get("d"), ref.get("p"), ref.get("q")
    if not (isinstance(d, str) and type(p) is int and (d, p) in eligible and isinstance(q, str) and q.strip()):
        return None
    left, excerpt, right = eligible[d, p].partition(" ".join(q.split()))
    if not excerpt or _priced(q):
        return None
    # A range, sign or decimal point can sit just outside the first or last indexed box.
    if ((excerpt[0].isdecimal() and _LEFT_NUMBER.search(left))
            or (excerpt[-1].isdecimal() and _RIGHT_NUMBER.match(right))):
        return None
    span = unique_lines(lines[d], p, q)
    if not span:
        return None
    if ("line" in ref or "endLine" in ref) and (
            type(ref.get("line")) is not int or type(ref.get("endLine")) is not int
            or (ref["line"], ref["endLine"]) != span):
        return None
    return {"d": d, "p": p, "q": q, "line": span[0], "endLine": span[1]}


class Ordinary:
    """Project ordinary list replies onto the read-only preview. Never edit the answers sent for calculation."""

    def __init__(self, run: Path, intake: dict):
        self.run = run
        # Every snapshot carries a document index, even for documents with no cited rows.
        self.private_names = any(_priced(f["name"]) for f in intake["files"] if f.get("pages"))
        self.pages = {(f["id"], p["p"]): (f["kind"], p) for f in intake["files"] for p in f.get("pages") or []}
        self.completed: dict[int, tuple[int, list[dict]]] = {}
        self.deferred: dict[tuple[str, int], Callable[[], None]] = {}
        self.drawing = threading.Lock()

    def add(self, index: int, batch, answer: dict, lines: dict) -> None:
        # A malformed optional preview must not prevent pricing. Check original refs, before the reader
        # discards failed ones. Refuse a whole row if part of its support cannot be located.
        with suppress(OSError, ValueError, KeyError, TypeError, IndexError, ArithmeticError, AttributeError):
            reported = answer.get("sidor")
            if self.private_names or not isinstance(reported, list):
                return
            read = 0
            eligible = {}
            for d, p in batch:
                claims = [s for s in reported if isinstance(s, dict) and s.get("d") == d and s.get("p") == p]
                kind, page = self.pages[d, p]
                if (len(claims) != 1 or type(claims[0]["p"]) is not int or claims[0].get("bild") is not False
                        or page.get("duplicate_of") or not page["text"].strip()):
                    continue
                read += 1
                # The ordinary reader lacks the numbered reader's private workbook view. A citation also
                # grants access to the page image, so withhold sheets and pages with explicit amounts.
                if (kind not in ("xlsx", "csv") and not _priced(page["text"])
                        and not _priced("\n".join(box[4] for box in lines[d][p - 1]))):
                    eligible[d, p] = " ".join(page["text"].split())
            rows = []
            for row in answer.get("krav") or []:
                # The preview omits the role. Never present another party's work or general terms as ours.
                if not isinstance(row, dict) or row.get("cat") not in ("arbete", "material"):
                    continue
                text, refs = row.get("text"), row.get("refs")
                if not (isinstance(text, str) and text.strip() and isinstance(refs, list) and refs) or _priced(text):
                    continue
                located = [_ordinary_ref(ref, eligible, lines) for ref in refs]
                if all(located):
                    rows.append({"text": text, "refs": located})
            # Single-worker intake leaves rendering until check. Advance just the tasks with cited pages.
            # The list requests are text-only. Serialize PDFium here before later steps can cut their PDFs.
            if self.deferred:
                with self.drawing:
                    for row in rows:
                        for ref in row["refs"]:
                            if draw := self.deferred.get((ref["d"], ref["p"])):
                                draw()
            with _writing:
                self.completed[index] = read, rows
                ordered = [self.completed[i] for i in sorted(self.completed)]
                visible = [row for _, group in ordered for row in group]
                if visible:
                    publish(self.run, visible, sum(n for n, _ in ordered), len(self.pages))


@lru_cache(maxsize=1)
def _sources(run: Path, attempt: str) -> tuple[dict, list[dict], dict]:
    """Keep the indexed lines for boxing. Send only the document codes printed as words, never the page text."""
    pages = {}
    files = [{**f, "name": WORKBOOK_AMOUNT.sub(MASK, f["name"])}
             for f in load(run / "intake.json")["files"] if f["pages"]]
    ids = {f["id"] for f in files}
    printed = set()
    for f in files:
        doc = f["id"]
        lines = indexed_lines(f, load(run / "b" / "lines" / f"{doc}.json"))
        for p in f["pages"]:
            page = lines[p["p"] - 1]
            pages[doc, p["p"]] = (f["name"], p["h"] / p["w"], p.get("ocr", False), lines)
            # A word is a run of letters and numbers, as api/review.py named and docnames.ts WORD split prose.
            # Intake gives each document a D code.
            for *_, text in page:
                if "D" in text:
                    printed.update(ids.intersection("".join(word) for alnum, word in groupby(text, str.isalnum)
                                                    if alnum))
    docs = [{"id": f["id"], "name": Path(f["name"]).stem, "printed": f["id"] in printed} for f in files]
    # Share the checker's masked pages across citations and groups until this attempt ends.
    return pages, docs, {}


def _source(run: Path, attempt: str, ref) -> dict | None:
    if not isinstance(ref, dict):
        return None
    d, p, q = ref.get("d"), ref.get("p"), ref.get("q")
    first, last = ref.get("line"), ref.get("endLine")
    if not isinstance(d, str) or not isinstance(q, str) or type(p) is not int:
        return None
    if type(first) is not int or type(last) is not int:
        return None
    return _located(run, attempt, d, p, q, first, last)


def _sheet(run: Path, attempt: str, ref: dict) -> dict | None:
    """The whole page of a sheet that things were counted on, which no quote names."""
    if not (page := _sources(run, attempt)[0].get((ref["d"], ref["p"]))):
        return None
    name, ar, ocr, _ = page
    return {"d": ref["d"], "name": name, "p": ref["p"], "line": 0, "endLine": 0, "q": "", "boxes": [[0, 0, 100, 100]],
            "ar": ar, "ocr": ocr}


@lru_cache(maxsize=4096)
def _located(run: Path, attempt: str, d: str, p: int, q: str, first: int, last: int) -> dict | None:
    """Box each quote once as the list grows. Use the final check within the checked lines, without relocating."""
    pages, _, views = _sources(run, attempt)
    if (d, p) not in pages:
        return None
    name, ar, ocr, lines = pages[d, p]
    printed = q
    if MASK in q:
        # Use the checker's original workbook occurrence for geometry only. Keep the checked quote masked.
        ref = {"d": d, "p": p, "q": q, "line": first, "endLine": last}
        found = place(ref, {d: lines}, views=views)
        if not found or found[0] != p:
            return None
        printed = found[1]
    boxes = resolve_quote(lines, p, printed, first, last)
    if not boxes:
        return None
    return {"d": d, "name": name, "p": p, "line": first, "endLine": last, "q": q, "boxes": boxes, "ar": ar, "ocr": ocr}


def _tally(run: Path, attempt: str, tally: dict) -> dict | None:
    """A located passage lets the estimator inspect a suggestion. It does not confirm the number."""
    if not isinstance(tally, dict) or "n" not in tally or not isinstance(tally.get("refs"), list):
        return None
    what, n, how = tally.get("what"), tally["n"], tally.get("how")
    if not isinstance(what, str) or not what.strip() or not isinstance(how, str) or not how.strip():
        return None
    if n is not None and not (type(n) in (int, float) and 0 <= n < math.inf):
        return None
    # A guide describes how to use a drawing. Only src and refs say where the count came from.
    guide = _source(run, attempt, tally.get("guide"))

    def support(ref):
        source = _source(run, attempt, ref)
        # A shorter quote of the same guide is still guidance. Require separate lines for a count.
        if (source and guide and source["d"] == guide["d"] and source["p"] == guide["p"]
                and source["line"] <= guide["endLine"] and guide["line"] <= source["endLine"]):
            return None
        return source

    direct = support(tally.get("src"))
    # resolve() removes a failed src and records quantityReason. Never replace that source with a scope quote.
    if n is not None and (tally.get("quantityReason") or (tally.get("src") is not None and direct is None)):
        return None
    refs = [direct] if direct else []
    for ref in tally["refs"]:
        if (source := support(ref)) and source not in refs:
            refs.append(source)
    if not refs:
        return None
    return {"what": WORKBOOK_AMOUNT.sub(MASK, what), "n": n, "how": WORKBOOK_AMOUNT.sub(MASK, how),
            "countSource": direct is not None, "refs": refs}


def publish(run: Path, rows: list[dict], processed: int, total: int,
            tallies: list[dict] | None = None, *, group: tuple[int, dict[str, int]] | None = None) -> dict | None:
    """Atomically replace preview.json. A late group cannot overwrite a newer count. No preview error stops a run.
    A managed group is its number and how many of its pages each file gave, by the file's name in files.json."""
    with _writing, suppress(OSError, ValueError, KeyError, TypeError, IndexError):
        path = run / "preview.json"
        # run.py rewrites the lock under exclusive flock before each run start, including a retry of the same id.
        attempt = str((run / "lock").stat().st_mtime_ns)
        cancelled = run / f".preview-cancelled-{attempt}"
        if cancelled.exists():
            return
        with suppress(FileNotFoundError, ValueError, KeyError, TypeError):
            old = load(path)
            if group is None and old["attempt"] == attempt and old["processed"] > processed:
                return
        checked = []
        for row in rows:
            if not isinstance(row, dict) or not isinstance(row.get("refs"), list):
                continue
            text = row.get("text")
            refs = [src for r in row["refs"] if (src := _source(run, attempt, r))]
            if refs and isinstance(text, str) and text.strip():
                checked.append({"text": text, "refs": refs})
        counts = [count for t in tallies or [] if (count := _tally(run, attempt, t))]
        _, docs, _ = _sources(run, attempt)
        snapshot = {"slug": run.parent.name, "run_id": run.name, "attempt": attempt, "version": uuid4().hex,
                    "processed": processed, "total": total, "rows": checked, "tallies": counts, "docs": docs}
        if group is not None:
            snapshot["group"], snapshot["read"] = group
        if cancelled.exists() or attempt != str((run / "lock").stat().st_mtime_ns):
            return
        save(path, json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")))
        if cancelled.exists():  # SIGTERM can still be in transit while save replaces the file.
            path.unlink(missing_ok=True)
            return None
        return snapshot


def final_sources(run: Path, bundle: dict) -> dict:
    """Box the delivered citations, including post, table, requirement and form evidence absent from preview."""
    attempt = str((run / "lock").stat().st_mtime_ns)
    sources: dict[tuple, dict] = {}
    pages = {}

    def keep(key, source):
        if not source:
            raise ValueError("unlocated final citation")
        sources[key] = source
        name = f"{source['d']}-{source['p']}.webp"
        if name not in pages:
            pages[name] = hashlib.sha256((run / "b/pages" / name).read_bytes()).hexdigest()

    def visit(node):
        if isinstance(node, list):
            for item in node:
                visit(item)
        elif isinstance(node, dict):
            if {"d", "p", "q"} <= node.keys():
                keep(tuple(node[k] for k in ("d", "p", "line", "endLine", "q")), _source(run, attempt, node))
            else:
                for key, value in node.items():
                    if key != "cells":
                        visit(value)

    try:
        visit(bundle)
        # A sheet that things were counted on has no quote, and the estimator opens it like a quoted page.
        for ref in (r for t in bundle["tables"] if t["id"] == drawings.TABLE for row in t["rows"] for r in row["refs"]):
            keep((ref["d"], ref["p"]), _sheet(run, attempt, ref))
    finally:
        # A standalone rebuild has no reading context to release the cached tender text.
        _located.cache_clear()
        _sources.cache_clear()
    return {"bundle": hashlib.sha256(dump(bundle)).hexdigest(), "refs": list(sources.values()), "pages": pages}


def clear(run: Path) -> None:
    """Discard only the side output, also on a retry."""
    with _writing, suppress(OSError):
        _located.cache_clear()
        _sources.cache_clear()
        (run / "preview.json").unlink(missing_ok=True)
        for tmp in run.glob(".preview.json.*.tmp"):
            tmp.unlink(missing_ok=True)
        # A late publisher must still see the current cancellation until the next invocation takes the lock.
        current = f".preview-cancelled-{(run / 'lock').stat().st_mtime_ns}"
        for old in run.glob(".preview-cancelled-*"):
            if old.name != current:
                old.unlink(missing_ok=True)
