"""What a reading tells of itself after each group of pages, and where the quotes of its result stand."""
import hashlib
from itertools import groupby
from pathlib import Path

from pipeline import drawings, dump, load, save
from pipeline.check import WORKBOOK_AMOUNT, resolve_quote
from pipeline.intake import MASK
from pipeline.workbook import indexed_lines


def documents(run: Path) -> list[dict]:
    """Each document's code and name, and whether the tender prints the code as a word."""
    files = [f for f in load(run / "intake.json")["files"] if f["pages"]]
    ids = {f["id"] for f in files}
    printed = set()
    for f in files:
        for page in load(run / "b" / "lines" / f"{f['id']}.json"):
            # A word is a run of letters and numbers, as api/review.py named splits prose.
            # Intake gives each document a D code.
            for *_, text in page:
                if "D" in text:
                    printed.update(ids.intersection("".join(word) for alnum, word in groupby(text, str.isalnum)
                                                    if alnum))
    return [{"id": f["id"], "name": Path(WORKBOOK_AMOUNT.sub(MASK, f["name"])).stem, "printed": f["id"] in printed}
            for f in files]


def publish(run: Path, group: int, read: dict[str, int], total: int, docs: list[dict],
            cited: set[tuple[str, int]]) -> None:
    """Replace preview.json with one group of pages: its number, how many of its pages each file gave, by the file's
    name in files.json, and the pages its answers cite."""
    save(run / "preview.json", {"group": group, "processed": sum(read.values()), "total": total, "read": read,
                                "docs": docs, "pages": sorted(cited)})


def final_sources(run: Path, bundle: dict) -> dict:
    """Box each citation of the result within its checked lines, never elsewhere on the page."""
    printed = {}
    for f in load(run / "intake.json")["files"]:
        if f["pages"]:
            lines = indexed_lines(f, load(run / "b" / "lines" / f"{f['id']}.json"))
            name = WORKBOOK_AMOUNT.sub(MASK, f["name"])
            printed |= {(f["id"], p["p"]): (name, p["h"] / p["w"], p.get("ocr", False), lines) for p in f["pages"]}
    sources: dict[tuple, dict] = {}
    pages = {}

    def keep(*at, sheet=False):
        if at in sources:
            return
        d, p, line, end, q = at
        found = (d, p) in printed and (
            [[0, 0, 100, 100]] if sheet else resolve_quote(printed[d, p][-1], p, q, line, end))
        if not found:
            raise ValueError("unlocated final citation")
        name, ar, ocr, _ = printed[d, p]
        sources[at] = {"d": d, "name": name, "p": p, "line": line, "endLine": end, "q": q, "boxes": found, "ar": ar,
                       "ocr": ocr}
        image = f"{d}-{p}.webp"
        if image not in pages:
            pages[image] = hashlib.sha256((run / "b/pages" / image).read_bytes()).hexdigest()

    def visit(node):
        if isinstance(node, list):
            for item in node:
                visit(item)
        elif isinstance(node, dict):
            if {"d", "p", "q"} <= node.keys():
                keep(*(node[k] for k in ("d", "p", "line", "endLine", "q")))
            else:
                for key, value in node.items():
                    if key != "cells":
                        visit(value)

    visit(bundle)
    # A sheet that things were counted on has no quote, and the estimator opens it like a quoted page.
    for ref in (r for t in bundle["tables"] if t["id"] == drawings.TABLE for row in t["rows"] for r in row["refs"]):
        keep(ref["d"], ref["p"], 0, 0, "", sheet=True)
    return {"bundle": hashlib.sha256(dump(bundle)).hexdigest(), "refs": list(sources.values()), "pages": pages}
