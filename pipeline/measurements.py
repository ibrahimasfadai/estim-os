"""Preserve printed measures for review, separately from the quantities used for pricing."""
import unicodedata
from collections import Counter
from decimal import Decimal

from pipeline import check
from pipeline.intake import INDEX_FROM_PT, MASK
from pipeline.operations import citations, masked


def _field(t, pages, visible):
    """One complete horizontal label and one numeric cell. Digits and decimal punctuation can be separate boxes."""
    src = t["src"]
    p, start, end = src["p"], src["line"] - 1, src["endLine"]
    page = pages[p - 1]
    if (not (t["n"] or 0) > 0 or t.get("guide") or t.get("quantityReason")
            or src["q"] != "\n".join(b[4] for b in page[start:end]).strip()
            or not check._stated([src], t["n"], {src["d"]: pages})):
        return None
    if check._NUMBER.fullmatch(src["q"]):
        start -= 1
    if start < 0 or end - start < 2:
        return None
    cells = page[start:end]
    if visible[p - 1][start:end] != cells:
        return None
    x, y, w, h, first = cells[0]
    value = "\n".join(b[4] for b in cells[1:]).strip()
    if (not any(c.isalpha() for c in first) or x + w >= cells[1][0] or not check._NUMBER.fullmatch(value)
            or check._decimal(value) != Decimal(str(t["n"])) or any(b[2] <= 0 or b[3] <= 0 for b in cells)):
        return None
    # Extra boxes in the band could qualify the figure or be different columns of a schedule.
    if [i for i, (_, top, _, height, *_) in enumerate(page)
            if y <= top + height / 2 <= y + h] != list(range(start, end)):
        return None
    q = "\n".join(b[4] for b in cells).strip()
    ref = dict(src, line=start + 1, q=q)
    if len(q.encode()) <= 256 and MASK not in q and check.anchored(ref, pages, keep_mask=True) == (p, q):
        return ref
    return None


def fields(tallies, intake, lines):
    """Only original native pages. The verified source of the amount stays unchanged."""
    files = {f.get("id"): f for f in intake["files"]}
    visible, out = {}, []
    for t in tallies:
        item = t
        if src := t.get("src"):
            d, p = src["d"], src["p"]
            f = files[d]
            page = f["pages"][p - 1]
            if (f["kind"] == "pdf" and not page.get("ocr") and not page.get("original")
                    and not page.get("duplicate_of") and max(page["w"], page["h"]) < INDEX_FROM_PT):
                if d not in visible:
                    visible[d] = check.workbook_boxes(lines[d])
                if field := _field(t, lines[d], visible[d]):
                    item = dict(t, field=field)
        out.append(item)
    return out


def unit(text: str) -> str:
    return "".join(unicodedata.normalize("NFKC", text).casefold().split()).replace("^", "")


def field_unit(title: str) -> str:
    """Only a square/cubic metre symbol with an optional SI prefix. Compare dimension across scales."""
    name, _, suffix = title.partition("(")
    symbol = unicodedata.normalize("NFKC", suffix[:-1].strip())
    if not name.strip() or not suffix.endswith(")") or not symbol or symbol[-1] not in "23":
        return ""
    base = symbol[:-1].removesuffix("^")
    prefix = base[:-1]
    if not base.endswith("m") or (prefix and prefix != "da" and (len(prefix) != 1 or prefix not in
                                                                  "qryzafpnμmcdhkMGTPEZYRQ")):
        return ""
    return "m" + symbol[-1]


def reason_words(why: str) -> set[str]:
    """Reject punctuation, terse labels and cosmetic rewrites. Meaning still needs source review."""
    return {word for word in "".join(c if c.isalpha() else " " for c in why.casefold()).split() if len(word) > 1}


def review_inputs(routes, tallies):
    """Ask the parallel reviewer about the measured facts without forwarding any planner rationale."""
    return [dict(t, index=r["index"]) for t, r in zip(tallies, routes["observations"], strict=True)
            if not r["posts"] and (t.get("src") or t["refs"])]


def assess(observations, tallies, draft, reviews):
    """A suggested exclusion has no force. Two separately reasoned classifications must agree with
    a checked printed field. Any possible use in pricing keeps the observation open.
    """
    votes = Counter(i for g in reviews for i in g["indices"])
    answers = {i: g for g in reviews
               if all(1 <= i <= len(observations) and votes[i] == 1 and not observations[i - 1]["posts"]
                      for i in g["indices"]) for i in g["indices"]}
    assigned = {k for p in draft["posts"] for k in p["krav"]}
    work = [r for r in draft["krav"] if r["cat"] in check.PRICED or r["id"] in assigned]
    linked = [x for x in [*draft.get("checklist", []), *draft.get("flags", [])] if x.get("posts")]
    used = {r[:2] for r in citations([work, linked, draft["posts"], draft["products"], draft["tallies"],
                                     draft["tables"]])}
    units = {unit(p["unit"]) for p in [*draft["posts"], *draft["products"]]}
    amounts = {p["q"] for p in [*draft["posts"], *draft["products"]]}
    fields_used = Counter()
    for tally in tallies:
        refs = [tally, {"src": tally.get("field")}]
        fields_used.update({(d, p, j) for d, p, a, b, _ in citations(refs) for j in range(a, b + 1)})
    for t, r in zip(tallies, observations, strict=True):
        if r["status"] not in ("aside", "unplanned"):
            continue
        vote = answers.get(r["index"], {})
        name, reason = vote.get("referenceOnly"), masked(vote.get("why", "")).strip()
        if reason:
            r["review"] = reason
        if vote.get("use"):
            r["reviewUse"] = vote["use"]
        if not (field := t.get("field")):
            continue
        title = field["q"].split("\n")[0].strip()
        symbol = field_unit(title)
        source = field["d"], field["p"]
        first, second = reason_words(r["why"]), reason_words(reason)
        if (r.get("use") == vote.get("use") == "background" and symbol and not any(symbol in s for s in units)
                and t["n"] not in amounts and source not in used
                and all((q["d"], q["p"]) == source for q in t["refs"])
                and name == title == r.get("referenceOnly") and min(len(first), len(second)) >= 4
                and first - second and second - first
                and all(fields_used[(*source, j)] == 1 for j in range(field["line"], field["endLine"] + 1))
                and all(fields_used[(*source, j)] == 1 for ref in t["refs"]
                        for j in range(ref["line"], ref["endLine"] + 1))):
            r["status"] = "reference"
