"""What the reader's tests share: an invented PDF, a source with the printed lines it stands on, the check of a draft,
and a whole reading through the reader's in-process transport, with each answer given by the test."""
import json
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest

from pipeline import check, fast_extract, read, run

AT = "2026-01-01T00:00:00+00:00"


def pdf(*pages: list[str], box: str = "0 0 595 842") -> bytes:
    """A PDF of these pages of lines in Helvetica, each the size box gives in points: A4 unless told."""
    n = len(pages)
    objs = ["<< /Type /Catalog /Pages 2 0 R >>",
            "<< /Type /Pages /Kids [" + " ".join(f"{4 + 2 * i} 0 R" for i in range(n)) + f"] /Count {n} >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    for i, lines in enumerate(pages):
        content = "BT /F1 11 Tf 72 770 Td 14 TL " + " ".join(f"({t}) '" for t in lines) + " ET"
        objs += [f"<< /Type /Page /Parent 2 0 R /MediaBox [{box}] /Resources << /Font << /F1 3 0 R >> >> "
                 f"/Contents {5 + 2 * i} 0 R >>",
                 f"<< /Length {len(content)} >>\nstream\n{content}\nendstream"]
    out, at = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        at.append(len(out))
        out += f"{i} 0 obj\n{o}\nendobj\n".encode()
    xref = len(out)
    out += (f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
            + b"".join(f"{a:010d} 00000 n \n".encode() for a in at))
    return out + f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()


def source(lines: dict, d: str, p: int, q: str) -> dict:
    """A source as the reader's draft holds it, with the printed lines the quote stands on: the page's first line when
    the page does not print it."""
    span = check.quote_span(lines[d], p, q) or {0: []}
    return {"d": d, "p": p, "line": min(span) + 1, "endLine": max(span) + 1, "q": q}


def parts_of(data: dict, folder: Path) -> tuple[list[dict], dict[str, Path]]:
    """Every page of the tender as a request carries it, and the files it names."""
    every = frozenset((f["id"], p["p"]) for f in data["files"] for p in f["pages"])
    return read.tender_parts(data, folder, every, lambda *_: None)


def built(draft: dict, intake: dict, lines: dict, labels: dict | None = None, overlap: dict | None = None):
    """The bundle, the report and the guides of a draft, with no review of the whole and no added counts."""
    return check.build(draft, intake, lines, "brf-test", AT, labels or {}, overlap or {}, lambda bundle: None,
                       lambda *counts: {})


def said(answer: dict, tokens: int = 1, **candidate) -> bytes:
    """The model's reply that holds answer."""
    return json.dumps({"candidates": [{"content": {"parts": [{"text": json.dumps(answer)}]}, "finishReason": "STOP",
                                       **candidate}],
                       "usageMetadata": {"promptTokenCount": 1, "candidatesTokenCount": tokens}}).encode()


def answering(answer: Callable[[str, dict], dict]) -> Callable[..., bytes]:
    """The transport's prepare from what the model answers each step, a list in the reader's canonical form."""
    def prepare(step, retry, segment, route, model, body, files) -> bytes:
        if route == "decisions":
            return json.dumps({"probabilities": dict.fromkeys(body["questions"], 0.0), "usage": {
                "prompt": 1, "cached": 0, "output": 0, "thoughts": 0}}).encode()
        a = answer(step, body)
        return said(fast_extract.compact("extract_fast", a) if step.startswith("list-") else a)
    return prepare


def read_whole(tender: Path, folder: Path, files: Mapping[str, bytes], prepare: Callable[..., bytes]) -> Path:
    """Read a tender of files into folder, or go on with the reading there. No answer is paid for."""
    for name, raw in files.items():
        tender.mkdir(exist_ok=True)
        (tender / name).write_bytes(raw)
    run.read_tender(tender, folder, read.Direct(lambda: pytest.fail("asked for money"), prepare, lambda *_: None,
                                                lambda: None))
    return folder
