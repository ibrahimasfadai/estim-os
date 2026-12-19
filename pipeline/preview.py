"""Requirements and provisional counts from completed groups, separate from the result."""
import json
import math
import threading
from contextlib import suppress
from functools import lru_cache
from itertools import groupby
from pathlib import Path
from uuid import uuid4

from pipeline import load, save
from pipeline.check import WORKBOOK_AMOUNT, place, resolve_quote
from pipeline.intake import MASK
from pipeline.workbook import indexed_lines

_writing = threading.RLock()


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
            # docnames.ts WORD is a run of letters and numbers. Intake gives each document a D code.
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


def publish(run: Path, rows: list[dict], processed: int, total: int, tallies: list[dict] | None = None) -> None:
    """Atomically replace preview.json. A late group cannot overwrite a newer count. No preview error stops a run."""
    with _writing, suppress(OSError, ValueError, KeyError, TypeError, IndexError):
        path = run / "preview.json"
        # run.py rewrites the lock under exclusive flock before each run start, including a retry of the same id.
        attempt = str((run / "lock").stat().st_mtime_ns)
        cancelled = run / f".preview-cancelled-{attempt}"
        if cancelled.exists():
            return
        with suppress(FileNotFoundError, ValueError, KeyError, TypeError):
            old = load(path)
            if old["attempt"] == attempt and old["processed"] > processed:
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
        if cancelled.exists() or attempt != str((run / "lock").stat().st_mtime_ns):
            return
        save(path, json.dumps(snapshot, ensure_ascii=False, separators=(",", ":")))
        if cancelled.exists():  # SIGTERM can still be in transit while save replaces the file.
            path.unlink(missing_ok=True)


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
