"""Two helpers the renderer imports from elsewhere in the earlier engine repository, copied verbatim: _pct from
estim_os/v2/bundle.py and word_pages from estim_os/estimate/run.py (commit eb31468a)."""
from typing import List


def _pct(x: float, y: float, w: float, h: float, pw: float, ph: float) -> List[float]:
    """A box in points (origin top left) as [x, y, w, h] in % of the page, inside 0-100."""
    def c(v: float) -> float:
        return round(min(100.0, max(0.0, v)), 3)
    return [c(x / pw * 100), c(y / ph * 100), c(w / pw * 100), c(h / ph * 100)]


def word_pages(path: str) -> List[str]:
    """A Word document as page texts: paragraphs and table rows in document order, one page per ~3000 chars
    (Word files carry no fixed pages)."""
    import docx
    from docx.table import Table
    d = docx.Document(path)
    blocks: List[str] = []
    for block in d.iter_inner_content():
        if isinstance(block, Table):
            for row in block.rows:
                seen, cells = set(), []
                for c in row.cells:
                    if id(c._tc) in seen:
                        continue
                    seen.add(id(c._tc))
                    cells.append(c.text.strip())
                if any(cells):
                    blocks.append(" | ".join(cells))
        elif block.text.strip():
            blocks.append(block.text)
    pages, cur = [], ""
    for b in blocks:
        if cur and len(cur) + len(b) > 3000:
            pages.append(cur)
            cur = ""
        cur = (cur + "\n" + b) if cur else b
    if cur:
        pages.append(cur)
    return pages or [""]
