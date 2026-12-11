"""Check (code only): the model's answers + intake -> bundle.json and report.json.

Every ref is resolved with resolve_quote, a port of resolveQuote in app/src/lib/refs.ts, against the
LinesFile this run wrote, so a ref left in the bundle is one the app finds and boxes. A quote found on another page
of the same doc moves there; a ref that resolves nowhere is removed and listed in the report, and its item stays.
Code computes the hours and fills the fields that need no model. Nothing here fails a run on content.
"""
import re

_WS = re.compile(r"[\t\n\v\f\r    -     　﻿]+")   # JS \s
_QUOTES = re.compile(r"[“”\"'‘’]")
_DASHES = re.compile(r"[–—]")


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


def resolve_quote(lines, page, quote: str):
    """Rects [x, y, w, h] of the quote on the 1-based page, or None; the same rules and arithmetic as refs.ts."""
    if not isinstance(page, int) or not 1 <= page <= len(lines) or not quote:
        return None
    ls = lines[page - 1]
    target = _norm(quote)
    if not target:
        return None
    for join_hyphen in (True, False):
        text, owner, pos = _build(ls, join_hyphen)
        at = text.find(target)
        if at < 0:
            continue
        span = {}
        for k in range(at, at + len(target)):
            i, c = owner[k], pos[k]
            span[i] = [c, c] if i not in span else [span[i][0], c]
        rects = []
        for i in sorted(span):
            c0, c1 = span[i]
            x, y, w, h, t = ls[i]
            n = len(_norm(t)) or 1
            if c0 == 0 and c1 >= n - 1:
                rects.append([x, y, w, h])
                continue
            pad = 1.2 / n
            a, b = max(0, c0 / n - pad), min(1, (c1 + 1) / n + pad)
            rects.append([x + w * a, y, max(w * (b - a), min(w, 1.2)), h])
        return rects
    return None


# ---- refs ----

def _place(ref, lines):
    """The page the ref's quote resolves on: its own page first, then the doc's other pages in order."""
    if not isinstance(ref, dict) or not isinstance(ref.get("q"), str) or ref.get("d") not in lines:
        return None
    pages = lines[ref["d"]]
    order = [ref.get("p")] + [n for n in range(1, len(pages) + 1) if n != ref.get("p")]
    return next((n for n in order if resolve_quote(pages, n, ref["q"])), None)


def verify_refs(node, lines, tally, dropped, kind, item=None):
    """Keep each ref under refs, qtyRefs or src that resolves (moved to the page it resolves on); drop the rest."""
    if isinstance(node, list):
        for x in node:
            verify_refs(x, lines, tally, dropped, kind, item)
        return
    if not isinstance(node, dict):
        return
    item = node.get("nr") or node.get("id") or node.get("k") or item

    def keep(ref):
        page = _place(ref, lines)
        if page is None:
            why = "quote not found" if isinstance(ref, dict) and ref.get("q") else "no quote"
            dropped.append({"kind": kind, "item": item, "ref": ref, "why": why})
            return False
        tally["verified" if page == ref.get("p") else "moved"] += 1
        ref["p"] = page
        return True

    for key in ("refs", "qtyRefs"):
        if isinstance(node.get(key), list):
            node[key] = [r for r in node[key] if keep(r)]
    if "src" in node and not keep(node["src"]):
        del node["src"]
    for key, value in node.items():
        if key not in ("refs", "qtyRefs", "src"):
            verify_refs(value, lines, tally, dropped, kind, item)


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

def _docs(intake, model_docs):
    """One Doc per readable file: what code knows (kind, file, page count, view) from intake, the rest from the
    model's entry with the same id."""
    by_id = {d.get("id"): d for d in model_docs if isinstance(d, dict)}
    out = []
    for f in intake["files"]:
        if f["kind"] not in ("pdf", "docx"):
            continue
        m = by_id.get(f["id"], {})
        summaries = [p.get("summary", "") if isinstance(p, dict) else "" for p in m.get("pages") or []]
        doc = {"id": f["id"], "name": m.get("name") or f["name"].rsplit("/", 1)[-1], "short": m.get("short") or f["id"],
               "group": m.get("group") or "Övriga", "type": m.get("type") or "", "file": f["name"].rsplit("/", 1)[-1],
               "kind": f["kind"], "view": "page", "relevant": m.get("relevant", True),
               "pages": [{"status": "read" if p["text"].strip() else "none",
                          "summary": summaries[i] if i < len(summaries) else ""} for i, p in enumerate(f["pages"])]}
        if isinstance(m.get("sheet"), dict):
            doc["sheet"] = m["sheet"]
        out.append(doc)
    return out


def build(draft, intake, lines, slug, added_at):
    """The bundle and the report's content part."""
    bundle = dict(draft)
    tally, dropped = {"verified": 0, "moved": 0}, []
    for kind, value in bundle.items():
        verify_refs(value, lines, tally, dropped, kind)
    by_sha = {f["sha256"]: f for f in intake["files"] if f.get("id")}
    files = []
    for f in intake["files"]:
        folder, _, name = f["name"].rpartition("/")
        orig = by_sha[f["sha256"]]
        files.append({"name": name, **({"folder": folder} if folder else {}), "pages": len(orig["pages"]),
                      **({"doc": orig["id"]} if orig["kind"] in ("pdf", "docx") and not f.get("duplicate_of") else {})})
    unread = [f for f in intake["files"] if f["kind"] == "unread"]
    kinds = sorted({f["name"].rsplit(".", 1)[-1].upper() for f in unread})
    posts = bundle.get("posts") or []
    total, by_lvl, by_sec = hours(posts)
    bundle["meta"] = {**(bundle.get("meta") or {}), "id": slug, "addedAt": added_at}
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(bundle["meta"].get("deadline") or "")):
        bundle["meta"]["deadline"] = ""   # the contract wants an ISO date; the app shows a dash for none
    bundle["files"] = files
    bundle["docs"] = _docs(intake, bundle.get("docs") or [])
    if unread:
        bundle["unrendered"] = [{"label": "/".join(kinds), "files": len(unread),
                                 "note": "Filformatet kan inte läsas; innehållet är inte med i kalkylen."}]
    for k in ("sections", "posts", "settings", "flags", "krav", "checklist", "tables", "products", "fill"):
        bundle.setdefault(k, [])
    bundle.setdefault("crew", {"mont": 2, "hoursPerWeek": 40})
    bundle.setdefault("overview", {"scopeIn": [], "scopeOut": [], "lead": ""})
    readable = [f for f in intake["files"] if f["kind"] in ("pdf", "docx")]
    bundle["reading"] = {"rows": [{"label": f["name"].rsplit("/", 1)[-1], "pages": len(f["pages"])} for f in readable],
                         "steps": [f"Läser {len(intake['files'])} filer",
                                   f"Bygger kalkylen · {len(posts)} poster i {len(bundle['sections'])} moment"],
                         "summary": [f"{round(total)} h i {len(posts)} poster", f"{len(bundle['flags'])} flaggor"]}
    bundle.setdefault("anbud", {"title": "Anbud", "docTitle": "", "recipient": "", "sections": [], "exports": []})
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
              **{k: len(bundle[k]) for k in ("flags", "krav", "checklist", "products", "tables")}}
    return bundle, report
