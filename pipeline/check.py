"""Check (code only): the model's answers + intake -> bundle.json and report.json.

Every ref is resolved with resolve_quote, a port of resolveQuote in app/src/lib/refs.ts, against the
LinesFile this run wrote, so a ref left in the bundle is one the app finds and boxes. A quote found on another page
of the same doc moves there; a ref that resolves nowhere is removed and listed in the report, and its item stays.
A quote of text masked by --mask-amounts matches with each marker read as the amount printed in its place, and is
kept as printed. A quote of a word broken over two lines of a PDF is kept with the word joined.
Code computes the hours and fills the fields that need no model. On every page it counts the lines the checked quotes
cover. It joins the list of what the tender asks with the posts by id: an entry that the outline row of a post names
is taken, and an entry of work or material that no post takes is open unless the frame set it aside with a reason. A
product keeps its E-nummer only when a checked quote of it prints the digits. The tender form's fields become the
sections of the Anbud tab: a field keeps the checked quote of its label, and it is filled only by an answer whose
quote checked and never when it is a price or a percentage. The counts the calculation rests on become the first
quantity table, and a count is marked stated when the line the reading names as stating it checked, and counted when
code's own count of the drawing labels its quotes name gets its number; where code gets another number it is assumed.
A count taken from a drawing is a guide count, and so are the posts that rest on it, when the line where the tender
says that drawing is only a guide checked: the app shows it as "ca".
Two drawing pages that show one part of a floor are found by where identical labels stand on both, and a count over both
counts the places they share once.
No post, product or row of the reading's own tables shows a surer mark than holds for its number, and a post where code
counts another number gets a flag of kind motstrid with both counts.
A contradiction that its check finds is no contradiction becomes a note, when the words the check gives from the flag's
quotes are in them.
Nothing here fails a run on content.
"""
import itertools
import re
from collections import Counter

from pipeline.intake import AMOUNT, MASK, READ

_WS = re.compile(r"[\t\n\v\f\r    -     　﻿]+")   # JS \s
_QUOTES = re.compile(r"[“”\"'‘’]")
_DASHES = re.compile(r"[–—]")
_BREAK = re.compile(r"\ufffe\s*")


def _norm(s: str) -> str:
    return _WS.sub("", _DASHES.sub("-", _QUOTES.sub("", s.lower().replace("­", ""))))


def _build(ls, join_hyphen: bool):
    text, owner, pos = "", [], []
    for i, line in enumerate(ls):
        t = _norm(line[4])
        if join_hyphen and text.endswith("-") and t:       # hyphenated line break
            text = text[:-1]
            owner.pop()
            pos.pop()
        owner += [i] * len(t)
        pos += range(len(t))
        text += t
    return text, owner, pos


def quote_span(lines, page, quote: str):
    """{line index: [first char, last char]} of the quote on the 1-based page, or None; the matching of refs.ts."""
    if not isinstance(page, int) or not 1 <= page <= len(lines) or not quote:
        return None
    target = _norm(quote)
    if not target:
        return None
    for join_hyphen in (True, False):
        text, owner, pos = _build(lines[page - 1], join_hyphen)
        at = text.find(target)
        if at < 0:
            continue
        span = {}
        for k in range(at, at + len(target)):
            i, c = owner[k], pos[k]
            span[i] = [c, c] if i not in span else [span[i][0], c]
        return span
    return None


def resolve_quote(lines, page, quote: str):
    """Rects [x, y, w, h] of the quote on the 1-based page, or None; the same rules and arithmetic as refs.ts."""
    span = quote_span(lines, page, quote)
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

def _printed(page, q: str):
    """q as it is printed on the page, or None. Each MASK in q stands for the amount printed in its place, so the
    markers of one quote take a run of the page's amounts in reading order. A PDF's page text writes the hyphen of a
    word broken over two lines as U+FFFE; the printed lines leave it out, so the word is read joined."""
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


def _place(ref, lines):
    """(page, quote as printed there) of the ref: its own page first, then the doc's other pages in order."""
    if not isinstance(ref, dict) or not isinstance(ref.get("q"), str) or ref.get("d") not in lines:
        return None
    pages = lines[ref["d"]]
    own = [ref["p"]] if isinstance(ref.get("p"), int) and 1 <= ref["p"] <= len(pages) else []
    order = own + [n for n in range(1, len(pages) + 1) if n not in own]
    return next(((n, q) for n in order if (q := _printed(pages[n - 1], ref["q"]))), None)


def verify_refs(node, lines, tally, dropped, cited, kind, item=None):
    """Keep each ref under refs, qtyRefs, src or guide that resolves (moved to the page it resolves on) and list it in
    cited as (kind, doc, page, quote); drop the rest. A src or guide of null is no ref: it goes without a note. A kept
    ref loses the label the model wrote on it, so the app names it by its document and page, never by the reading's
    code."""
    if isinstance(node, list):
        for x in node:
            verify_refs(x, lines, tally, dropped, cited, kind, item)
        return
    if not isinstance(node, dict):
        return
    item = node.get("nr") or node.get("id") or node.get("k") or node.get("label") or item

    def keep(ref):
        found = _place(ref, lines)
        if found is None:
            why = "quote not found" if isinstance(ref, dict) and ref.get("q") else "no quote"
            dropped.append({"kind": kind, "item": item, "ref": ref, "why": why})
            return False
        page, ref["q"] = found
        tally["verified" if page == ref.get("p") else "moved"] += 1
        ref["p"] = page
        ref.pop("label", None)
        cited.append((kind, ref["d"], page, ref["q"]))
        return True

    for key in ("refs", "qtyRefs"):
        if isinstance(node.get(key), list):
            node[key] = [r for r in node[key] if keep(r)]
    if "src" in node and (node["src"] is None or not keep(node["src"])):
        del node["src"]
    if "guide" in node and (node["guide"] is None or not keep(node["guide"])):
        del node["guide"]
    for key, value in node.items():
        if key not in ("refs", "qtyRefs", "src", "guide"):
            verify_refs(value, lines, tally, dropped, cited, kind, item)


# ---- coverage: what the result cites on each page ----

BY = ("posts", "krav", "flags", "other")      # what quotes a page: these bundle keys, and every other key as other


def cited_lines(lines, cited, dup):
    """The lines the checked quotes cover, {(doc, page): {line index}}, and the quotes on each page by what quotes them,
    {(doc, page): {BY: count}}. cited holds (kind, doc, page, quote) of every checked quote; dup maps a duplicate page
    (doc, page) to its original, where its quotes count."""
    used, by = {}, {}
    for kind, d, p, q in cited:
        d, p = dup.get((d, p), (d, p))
        span = quote_span(lines[d], p, q)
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


def printed_enr(products):
    """Keep a product's E-nummer only when its digits stand in a checked quote of its refs, and return how many were
    kept and which were dropped. Run it after the refs are checked."""
    kept, dropped = 0, []
    for p in products:
        if not isinstance(p, dict) or "enr" not in p:
            continue
        n = digits(p["enr"])
        if n and any(n in digits(r.get("q")) for r in p.get("refs") or []):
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


def count_table(rows, nrs, index, dup, overlap):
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
        lvl = ("SM" if n is None else "A" if drawn not in (None, n) else "B" if src else "R" if drawn == n else "A")
        marks[lvl] += 1
        posts = [str(p) for p in r.get("posts") or [] if str(p) in nrs] if isinstance(r.get("posts"), list) else []
        cells = {"what": what, **({} if n is None else {"n": n}),
                 **({"drawn": drawn} if drawn is not None and drawn != n else {}),
                 "how": str(r.get("how") or "").strip()}
        out.append({"id": f"n{len(out) + 1}", "cells": cells, "lvl": lvl, "refs": refs,
                    **({"posts": posts} if posts else {})})
        if isinstance(guide := r.get("guide"), dict) and sheets and not src and n is not None:
            guided["counts"][out[-1]["id"]] = guide
            for nr in posts:
                if guide not in (held := guided["posts"].setdefault(nr, [])):
                    held.append(guide)
    other = any("drawn" in r["cells"] for r in out)
    table = {"id": "counts", "title": "Antal som kalkylen bygger på",
             "cols": [{"k": "what", "label": "Vad"}, {"k": "n", "label": "Antal", "num": True},
                      *([{"k": "drawn", "label": "Ritningen visar", "num": True}] if other else []),
                      {"k": "how", "label": "Hur"}],
             "rows": out}
    return (table if out else None), {"stated": marks["B"], "counted": marks["R"], "worked_out": marks["A"],
                                      "unknown": marks["SM"]}, guided


def post_marks(posts, rows, index, dup, overlap):
    """Lower each post that shows a surer mark than holds for its number. A post's quantity is counted (R) only when
    code's count of the labels its quantity quotes, by the rule of count_table, gets its number. A post at B or R is
    the reading's own (A) where code counts another number, where it is R and code has no count, and where the counts
    table holds its number at A: on the school a post said 23 motion sensors, counted, while code counted 28 and the
    table held 23 as assumed. The app shows code's number in the post's row."""
    held = {}
    for r in rows:
        if r["lvl"] == "A":
            for nr in r.get("posts") or []:
                held.setdefault(nr, set()).add(r["cells"]["n"])
    for p in posts:
        q = p.get("q") if isinstance(p, dict) and p.get("lvl") in ("B", "R") else None
        if not isinstance(q, int | float) or isinstance(q, bool) or p.get("unit") == "%":
            continue
        refs = p["qtyRefs"] if isinstance(p.get("qtyRefs"), list) else []
        drawn = code_count(drawing_counts(refs, index, dup, overlap))
        if drawn not in (None, q) or (p["lvl"] == "R" and drawn is None) or q in held.get(str(p.get("nr")), ()):
            p["lvl"] = "A"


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



def contradictions(flags) -> list[tuple[dict, list]]:
    """Each flag of kind motstrid that quotes anything, with its quotes as {d, p, q}: what the check of contradictions
    (read.py CHECK) is sent, numbered from 1 in this order."""
    out = []
    for f in flags or []:
        if isinstance(f, dict) and f.get("kind") == "motstrid":
            qs = [{k: r.get(k) for k in ("d", "p", "q")} for r in f.get("refs") or []
                  if isinstance(r, dict) and isinstance(r.get("q"), str)]
            if qs:
                out.append((f, qs))
    return out


def settle(flags, checks) -> None:
    """Make a note of each contradiction whose check (read.py CHECK) says that its quotes speak of different things or
    do not disagree, when the words the check gives from each quote are in that quote, from two of them when it has two.
    A flag the check leaves out, or whose words are not so, stays a contradiction: the model's verdict counts only where
    its quote checks."""
    sent, seen = contradictions(flags), set()
    for c in checks or []:
        nr = c.get("nr") if isinstance(c, dict) else None
        if type(nr) is not int or not 1 <= nr <= len(sent) or nr in seen:
            continue
        seen.add(nr)
        flag, qs = sent[nr - 1]
        same, differ, about = c.get("same"), c.get("differ"), c.get("about")
        if not (isinstance(same, bool) and isinstance(differ, bool) and isinstance(about, list)) or (same and differ):
            continue
        found = [a for a in about if isinstance(a, dict) and type(a.get("ref")) is int and 0 <= a["ref"] < len(qs)
                 and isinstance(a.get("q"), str) and _norm(a["q"]) and _norm(a["q"]) in _norm(qs[a["ref"]]["q"])]
        if len(found) == len(about) and len({a["ref"] for a in found}) >= min(2, len(qs)):
            flag["kind"] = "notering"


def place_marks(products, tables, posts, index, dup, overlap):
    """Lower each product and each row of the reading's own tables that shows counted (R) where code did not confirm
    it. A product is no surer than the posts it names: it is A where one of them is A or SM after post_marks. A
    product quotes the schedule, not the drawing, so its own refs judge it only where it names no post: on the school
    25 products named posts code confirms and quoted only the schedule. That product, and a row that prints a number,
    stay R only when code's count of the labels their own refs name, by the rule of count_table, is the product's
    quantity or one of the row's numbers. Stated (B) is left alone, and so is a row that prints no number."""
    lvl = {str(p.get("nr")): p.get("lvl") for p in posts if isinstance(p, dict)}

    def drawn(item):
        refs = [r for r in item.get("refs") or [] if isinstance(r, dict)]
        return code_count(drawing_counts(refs, index, dup, overlap))
    for pr in products:
        if not isinstance(pr, dict) or pr.get("lvl") != "R":
            continue
        named = [lvl[str(n)] for n in pr["posts"] if str(n) in lvl] if isinstance(pr.get("posts"), list) else []
        if (any(m in ("A", "SM") for m in named) if named else (c := drawn(pr)) is None or c != pr.get("q")):
            pr["lvl"] = "A"
    for r in (r for t in tables if isinstance(t, dict) for r in t.get("rows") or [] if isinstance(r, dict)):
        nums = [v for v in (r.get("cells") or {}).values() if isinstance(v, int | float) and not isinstance(v, bool)]
        if r.get("lvl") == "R" and nums and drawn(r) not in nums:
            r["lvl"] = "A"


# ---- the tender form ----

KINDS = ("price", "pct", "number", "text")     # what a field of the form asks for; the form request's kinds
OFFER = ("price", "pct")                        # the kinds that are the bidder's offer, never filled from the tender


def form(fields):
    """The Anbud tab's sections and the counts, from the form request's fields after their quotes are checked. A field
    keeps its first checked label quote as src; one without is dropped. An answer whose quote checked fills a field
    that is not a price or a percentage, which are the bidder's offer: kind readonly, its value and valueSrc. Every
    other field is the estimator's to fill. Fields one after the other under the same heading make one section."""
    sections, counts = [], {"fields": 0, "filled": 0, "dropped": 0}
    for f in fields:
        label = str(f.get("label") or "").strip() if isinstance(f, dict) else ""
        if not label or not f.get("refs"):
            counts["dropped"] += 1
            continue
        kind = f.get("kind") if f.get("kind") in KINDS else "text"
        field = {"id": f"A{counts['fields'] + 1}", "label": label, "kind": kind, "src": f["refs"][0]}
        if unit := str(f.get("unit") or "").strip():
            field["unit"] = unit
        answer = f["answer"] if isinstance(f.get("answer"), dict) else {}
        value = str(answer.get("value") or "").strip()
        if kind not in OFFER and value and answer.get("refs"):
            field.update(kind="readonly", value=value, valueSrc=answer["refs"][0])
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
    """As the prototype: q * t, a % post takes its rate of the hours of the sections and posts before it."""
    by_nr, by_sec, by_lvl, total = {}, {}, {}, 0.0
    for p in posts:
        if p.get("outside") or p.get("lvl") in ("SM", "EXT", "SP"):
            h = 0.0
        elif p.get("unit") == "%":
            po = p.get("pctOf") or {}
            base = (sum(by_sec.get(s, 0) for s in po.get("secs") or [])
                    + sum(by_nr.get(n, 0) for n in po.get("posts") or []))
            h = base * (p.get("t") or 0)
        else:
            h = (p.get("q") or 0) * (p.get("t") or 0)
        by_nr[p.get("nr")] = h
        by_sec[p.get("sec")] = by_sec.get(p.get("sec"), 0) + h
        by_lvl[p.get("lvl")] = by_lvl.get(p.get("lvl"), 0) + h
        total += h
    return total, by_lvl, by_sec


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


def build(draft, intake, lines, slug, added_at, labels, overlap):
    """The bundle, the report's content part and the guide counts (count_table, b/guides.json). labels
    is code's label index (intake.labels, b/labels.json), and overlap the pages that overlap by it (overlaps,
    b/overlaps.json)."""
    bundle = dict(draft)
    settle(bundle.get("flags"), bundle.pop("checks", None))
    tally, dropped, cited = {"verified": 0, "moved": 0}, [], []
    for kind, value in bundle.items():
        verify_refs(value, lines, tally, dropped, cited, kind)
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
    more = [f for f in intake["files"] if f["kind"] == "image" and f["pages"][0].get("pictures")]
    if more:     # a file that is not read at all is in the file check, files.json
        bundle["unrendered"] = [{"label": "/".join(sorted({f["name"].rsplit(".", 1)[-1].upper() for f in more}))
                                 + ", bild 2 och följande", "files": len(more),
                                 "note": "Filen har fler bilder än den första; bara den första är läst och med i "
                                         "kalkylen."}]
    for k in ("sections", "posts", "settings", "flags", "krav", "checklist", "tables", "products", "fill"):
        bundle.setdefault(k, [])
    index = label_index(labels)
    counted, tallied, guided = count_table(bundle.pop("tallies", None) or [], {str(p.get("nr")) for p in posts}, index,
                                           dup, overlap)
    rows = counted["rows"] if counted else []
    post_marks(posts, rows, index, dup, overlap)
    bundle["flags"] += count_flags(posts, index, dup, overlap)
    place_marks(bundle["products"], bundle["tables"], posts, index, dup, overlap)
    if counted:
        bundle["tables"] = [counted, *bundle["tables"]]
    total, by_lvl, by_sec = hours(posts)
    enr = printed_enr(bundle["products"])
    bundle.setdefault("crew", {"mont": 2, "hoursPerWeek": 40})
    bundle.setdefault("overview", {"scopeIn": [], "scopeOut": [], "lead": ""})
    readable = [f for f in intake["files"] if f["kind"] in READ]
    bundle["reading"] = {"rows": [{"label": f["name"].rsplit("/", 1)[-1], "pages": len(f["pages"])} for f in readable],
                         "steps": [f"Läser {len(intake['files'])} filer",
                                   f"Bygger kalkylen · {len(posts)} poster i {len(bundle['sections'])} moment"],
                         "summary": [f"{round(total)} h i {len(posts)} poster", f"{len(bundle['flags'])} flaggor"]}
    bundle["anbud"], fields = form(bundle.pop("form", None) or [])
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
    return bundle, report, guided
