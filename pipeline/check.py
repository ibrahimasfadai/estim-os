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
No post shows a surer mark than holds for its number, and each count to confirm gets a note that names its posts.
Nothing here fails a run on content.
"""
import re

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
    """Keep each ref under refs, qtyRefs or src that resolves (moved to the page it resolves on) and list it in cited
    as (kind, doc, page, quote); drop the rest. A src of null is no ref: it goes without a note."""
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
        cited.append((kind, ref["d"], page, ref["q"]))
        return True

    for key in ("refs", "qtyRefs"):
        if isinstance(node.get(key), list):
            node[key] = [r for r in node[key] if keep(r)]
    if "src" in node and (node["src"] is None or not keep(node["src"])):
        del node["src"]
    for key, value in node.items():
        if key not in ("refs", "qtyRefs", "src"):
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

def label_index(intake) -> dict:
    """{(doc, page): {label: [[x, y], ...]}} of each drawing page, as intake stored it. A page whose text is drawn as
    curves has no label."""
    return {(f["id"], pg["p"]): pg.get("labels") or {} for f in intake["files"] if f.get("id")
            for pg in f["pages"] if pg.get("drawing")}


def drawing_counts(refs, index, dup) -> dict:
    """The drawing pages refs quote, {(doc, page): {label: hits}}, a duplicate page as its original. A quote names a
    label when each of its words is that one label of the page's index. A page where no quote names one is empty: code
    has no count there. The rules of countOf in app/src/lib/marks.ts."""
    out = {}
    for r in refs:
        key = dup.get((r["d"], r["p"]), (r["d"], r["p"]))
        if key not in index:
            continue
        found = out.setdefault(key, {})
        words = set(str(r.get("q") or "").split())
        if len(words) == 1 and (w := words.pop()) in index[key]:
            found[w] = len(index[key][w])
    return out


def code_count(sheets) -> int | None:
    """What code counts over every page, or None when it has no count on one of them."""
    return sum(sum(s.values()) for s in sheets.values()) if sheets and all(sheets.values()) else None


def count_table(rows, nrs, index, dup):
    """The counts the calculation rests on, as a table, and how many have each mark. A count is unknown (SM) without a
    number. Where code counts the labels its quotes name on the drawing pages they quote, with drawing_counts, and gets
    another number, it is the reading's own (A) and shows code's number beside its own. Otherwise it is stated (B) when
    src, the line the reading says states it in digits or in words, checked, and counted (R) when code gets its number.
    Every other count is A: on a tender with an AF the reading listed 10 risers, as counted, where the sketch prints 11.
    A count keeps the posts that exist. Run it after the refs are checked."""
    out, marks = [], {"B": 0, "R": 0, "A": 0, "SM": 0}
    for r in rows:
        what = str(r.get("what") or "").strip() if isinstance(r, dict) else ""
        if not what:
            continue
        n, src = r.get("n"), r.get("src") if isinstance(r.get("src"), dict) else None
        n = n if isinstance(n, int | float) and not isinstance(n, bool) else None
        refs = ([src] if src else []) + [x for x in r.get("refs") or [] if x != src]
        drawn = code_count(drawing_counts(refs, index, dup))
        lvl = ("SM" if n is None else "A" if drawn not in (None, n) else "B" if src else "R" if drawn == n else "A")
        marks[lvl] += 1
        posts = [str(p) for p in r.get("posts") or [] if str(p) in nrs] if isinstance(r.get("posts"), list) else []
        cells = {"what": what, **({} if n is None else {"n": n}),
                 **({"drawn": drawn} if drawn is not None and drawn != n else {}),
                 "how": str(r.get("how") or "").strip()}
        out.append({"id": f"n{len(out) + 1}", "cells": cells, "lvl": lvl, "refs": refs,
                    **({"posts": posts} if posts else {})})
    other = any("drawn" in r["cells"] for r in out)
    table = {"id": "counts", "title": "Antal som kalkylen bygger på",
             "cols": [{"k": "what", "label": "Vad"}, {"k": "n", "label": "Antal", "num": True},
                      *([{"k": "drawn", "label": "Ritningen visar", "num": True}] if other else []),
                      {"k": "how", "label": "Hur"}],
             "rows": out}
    return (table if out else None), {"stated": marks["B"], "counted": marks["R"], "worked_out": marks["A"],
                                      "unknown": marks["SM"]}


def post_marks(posts, rows, index, dup) -> dict:
    """Lower each post that shows a surer mark than holds for its number, and return {nr: code's count} for each post
    where code counts another number. A post's quantity is counted (R) only when code's count of the labels its
    quantity quotes, by the rule of count_table, gets its number. A post at B or R is the reading's own (A) where code
    counts another number, where it is R and code has no count, and where the counts table holds its number at A: on
    the school a post said 23 motion sensors, counted, while code counted 28 and the table held 23 as assumed."""
    held = {}
    for r in rows:
        if r["lvl"] == "A":
            for nr in r.get("posts") or []:
                held.setdefault(nr, set()).add(r["cells"]["n"])
    other = {}
    for p in posts:
        q = p.get("q") if isinstance(p, dict) else None
        if not isinstance(q, int | float) or isinstance(q, bool) or p.get("unit") == "%":
            continue
        refs = p["qtyRefs"] if isinstance(p.get("qtyRefs"), list) else []
        drawn = code_count(drawing_counts(refs, index, dup))
        if drawn not in (None, q):
            other[str(p.get("nr"))] = drawn
        if p.get("lvl") in ("B", "R") and (drawn not in (None, q) or (p["lvl"] == "R" and drawn is None)
                                           or q in held.get(str(p.get("nr")), ())):
            p["lvl"] = "A"
    return other


def _num(x) -> str:
    """A number as the table shows it: 23, not 23.0."""
    return str(int(x)) if float(x).is_integer() else str(x)


def count_flags(rows, posts, other) -> list:
    """A note for each count the estimator should confirm, naming its posts, so that every place that states the
    count says so: on a tender with an AF a checklist row said 9 risers with nothing beside it while the table held
    them as assumed. One per count that is A or SM, and one per post where code counts another number that no such
    count holds."""
    flags, held = [], set()
    for r in rows:
        if r["lvl"] not in ("A", "SM"):
            continue
        c = r["cells"]
        why = ("Underlaget anger inget antal." if "n" not in c else
               f"Läsningen säger {_num(c['n'])}, koden räknar {c['drawn']} på ritningen." if "drawn" in c else
               f"Läsningen säger {_num(c['n'])}, men ingen rad i underlaget anger det och koden har inte räknat det.")
        flags.append({"id": f"F-{r['id']}", "kind": "notering", "title": f"Antal att bekräfta: {c['what']}",
                      "desc": f"{why} {c['how']}".strip(), "refs": r["refs"], "posts": r.get("posts") or []})
        held |= {(nr, c.get("n")) for nr in r.get("posts") or []}
    for p in posts:
        nr = str(p.get("nr")) if isinstance(p, dict) else ""
        if nr in other and (nr, p["q"]) not in held:
            flags.append({"id": f"F-{nr}", "kind": "notering", "title": f"Antal att bekräfta: {p.get('name') or nr}",
                          "desc": f"Posten säger {' '.join(filter(None, (_num(p['q']), p.get('unit'))))}, koden "
                                  f"räknar {other[nr]} på ritningen.",
                          "refs": p.get("qtyRefs") or [], "posts": [nr]})
    return flags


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


def build(draft, intake, lines, slug, added_at):
    """The bundle and the report's content part."""
    bundle = dict(draft)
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
    unread = [f for f in intake["files"] if f["kind"] == "unread"]
    kinds = sorted({f["name"].rsplit(".", 1)[-1].upper() for f in unread})
    posts = bundle.get("posts") or []
    bundle["meta"] = {**(bundle.get("meta") or {}), "id": slug, "addedAt": added_at}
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
    unrendered = [{"label": "/".join(kinds), "files": len(unread),
                   "note": "Filformatet kan inte läsas; innehållet är inte med i kalkylen."}] if unread else []
    if more:
        unrendered.append({"label": "/".join(sorted({f["name"].rsplit(".", 1)[-1].upper() for f in more}))
                           + ", bild 2 och följande", "files": len(more),
                           "note": "Filen har fler bilder än den första; bara den första är läst och med i kalkylen."})
    if unrendered:
        bundle["unrendered"] = unrendered
    for k in ("sections", "posts", "settings", "flags", "krav", "checklist", "tables", "products", "fill"):
        bundle.setdefault(k, [])
    index = label_index(intake)
    counted, tallied = count_table(bundle.pop("tallies", None) or [], {str(p.get("nr")) for p in posts}, index, dup)
    rows = counted["rows"] if counted else []
    other = post_marks(posts, rows, index, dup)
    bundle["flags"] += count_flags(rows, posts, other)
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
    return bundle, report
