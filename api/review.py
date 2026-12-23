"""The delivered reading is immutable. Replay its tender's decisions for both the screen and Excel."""
import csv
import hashlib
import io
import json
from collections import Counter, defaultdict
from itertools import groupby
from pathlib import Path

from psycopg import Connection

from api.identity import NoAccess
from api.reading import Refused


def page(db: Connection, slug: str, run: str, query: dict) -> bytes:
    if set(query) != {"attempt", "d", "p"} or any(len(v) != 1 for v in query.values()):
        raise NoAccess
    doc, number = query["d"][0], query["p"][0]
    if not doc.isalnum() or not number.isdecimal():
        raise NoAccess
    row = db.execute("""
        SELECT p.image FROM reading_results r JOIN reading_pages p USING (firm, job, attempt)
        JOIN jobs j ON (j.firm, j.id) = (r.firm, r.job)
        WHERE j.tender = %s AND j.id::text = %s AND p.attempt::text = %s AND p.path = %s
        AND r.sources->'pages'->>p.path = encode(p.digest, 'hex')
        AND r.fingerprint = review_fingerprint(j.tender, r.bundle, r.sources, j.files)
    """, (slug, run, query["attempt"][0], f"{doc}-{number}.webp")).fetchone()
    if not row:
        raise NoAccess
    return row[0]


def _unit(row: dict) -> str:
    unit = row["unit"].strip()
    return "st" if unit.casefold() == "st" else unit


def _counted(row: dict, q) -> bool:
    return q is not None and q > 0 and (_unit(row) != "st" or q % 1 == 0)


def _complete(row: dict, q) -> bool:
    return bool(row["name"].strip() and _unit(row) and _counted(row, q))


def _sources(refs):
    return frozenset((r["d"], r["p"], r["line"], r["endLine"], r["q"]) for r in refs)


def _overlaps(products: list, materials: dict) -> set[str]:
    """Names and generated IDs cannot distinguish claims on the same checked evidence."""
    claims = defaultdict(list)
    for item in products:
        refs = _sources(item["refs"])
        for key in set(item.get("materialIds", [])):
            for nr in materials.get(key, set()).intersection(item["posts"]):
                claims[key, nr, refs, _unit(item), item["q"]].append(item)
    ambiguous = set()
    for group in claims.values():
        if len(group) < 2:
            continue
        # The reader only keeps E-numbers verified against the quoted source.
        numbers = ["".join(filter(str.isdigit, item.get("enr", ""))) for item in group]
        counts = Counter(numbers)
        ambiguous.update(item["id"] for item, n in zip(group, numbers, strict=True) if "" in counts or counts[n] > 1)
    return ambiguous


def calculate(bundle: dict, changes: dict) -> dict:
    """Percentages are worked out last, in the plan's order, as in the app. The revision holds each sum's last digit, so
    a sum is added in the plan's order too. Never scale an ambiguous purchase. An assumed purchase keeps its quantity
    here, for the screen, which marks it; settled() is what the files and the revision read. Only a quantity the reading
    did not give blocks: the estimator fills it in, and nothing else here can be settled."""
    posts = {p["nr"]: {**p, "h": 0} for p in bundle["posts"]}
    blocked = []
    for p in sorted(bundle["posts"], key=lambda p: p["unit"] == "%"):
        nr = p["nr"]
        included = not p.get("outside") and p["lvl"] != "EXT"
        q = changes.get(nr, p["q"])
        if p["unit"] == "%":
            base = p.get("pctOf", {})
            sections: dict[str, float] = defaultdict(float)
            for x in posts.values():
                sections[x["sec"]] += x["h"]
            q = sum(sections[s] for s in base.get("secs", [])) + sum(
                posts[n]["h"] for n in base.get("posts", []))
        missing = included and p["unit"] != "%" and (p["lvl"] == "SM" or not _counted(p, p["q"]))
        if missing and nr not in changes:
            blocked.append(nr)
        h = (q or 0) * p["t"] if included and (nr in changes or p["lvl"] not in ("SP", "SM")) else 0
        posts[nr] = {**p, "q": q, "h": h, "included": included, "original": p["q"], "missing": missing,
                     "corrected": nr in changes, "whole": _unit(p) == "st"}

    materials = {}
    supplies = {}
    work = defaultdict(set)
    for k in bundle["krav"]:
        if k["status"] == "ej":
            continue
        if k["cat"] == "material":
            materials[k["id"]] = set(k["posts"])
            supplies[k["id"]] = _sources(k["refs"])
        elif k["cat"] == "arbete":
            for nr in k["posts"]:
                work[nr].update(_sources(k["refs"]))

    def follows(item, post) -> bool:
        if _unit(item) != _unit(post) or item["q"] != post["original"]:
            return False
        if item["lvl"] in ("A", "R"):
            return True
        sources = _sources(post.get("qtyRefs") or post["refs"])
        shared = [sources & supplies[k] for k in item["materialIds"]]
        labor = sources & work[post["nr"]]
        return post["lvl"] == "B" and all(shared) and not labor.difference(*shared)

    products = []
    overlaps = _overlaps(bundle["products"], materials)
    for item in bundle["products"]:
        linked = [posts[n] for n in item["posts"] if posts[n]["included"]]
        if not linked and item["posts"]:
            continue
        ids = set(item.get("materialIds", []))
        q = item["q"]
        supported = item["lvl"] == "A" or (
            ids and all(materials.get(k, set()).intersection(item["posts"]) for k in ids)
            and item["refs"] and item["lvl"] in ("B", "R") and item["id"].strip())
        if (item["id"] in overlaps or not supported or not linked or len(linked) != len(item["posts"])
                or not _complete(item, q)):
            q = None
        if q and any(p["q"] != p["original"] and p["corrected"] for p in linked):
            q = linked[0]["q"] if len(linked) == 1 and follows(item, linked[0]) else None
        products.append({**item, "q": q})
    hours = sum(p["h"] for p in posts.values())
    return {"posts": list(posts.values()), "hours": hours, "products": products, "blocked": blocked}


def settled(products: list) -> list:
    """The purchases as both files and the revision hold them: neither file can say that a quantity is assumed, so an
    assumed one is empty there. The revision without it keeps an approval given before the screen showed it."""
    return [p | {"q": None} if p.get("lvl") == "A" else p for p in products]


def current(db: Connection, slug: str, run: str) -> dict:
    # A reconnect after a lost reply must wait for an in-flight correction to commit or roll back.
    db.execute("""SELECT pg_advisory_xact_lock_shared(hashtextextended(id::text, 2)) FROM jobs
                  WHERE tender = %s AND id::text = %s""", (slug, run))
    return _review(db, slug, run)[0]


def _review(db: Connection, slug: str, run: str) -> tuple[dict, dict]:
    row = db.execute("""
        SELECT a.role, t.name, r.attempt::text, r.bundle, r.sources, r.fingerprint,
            r.fingerprint = review_fingerprint(j.tender, r.bundle, r.sources, j.files) AND NOT EXISTS (
                SELECT FROM jsonb_each_text(r.sources->'pages') s
                LEFT JOIN reading_pages p ON (p.firm,p.job,p.attempt,p.path) = (r.firm,r.job,r.attempt,s.key)
                WHERE encode(p.digest,'hex') IS DISTINCT FROM s.value), j.preview->'docs'
        FROM jobs j JOIN assignments a USING (firm, tender)
        JOIN tenders t ON (t.firm, t.id) = (j.firm, j.tender)
        JOIN reading_results r ON (r.firm, r.job) = (j.firm, j.id)
        WHERE j.tender = %s AND j.id::text = %s AND r.bundle ? 'qualityReview'
    """, (slug, run)).fetchone()
    if not row:
        raise Refused(404, "no completed estimate")
    role, name, attempt, bundle, sources, fingerprint, intact, checkpoint = row
    if not intact:
        raise Refused(409, "source changed")
    found = ((bundle.get("meta") or {}).get("name") or "").strip() or name
    # The revision keeps the name the tender was opened under and the reading's own prose, so an approval given before
    # stays valid.
    result = replay(run, name, attempt, bundle, sources, fingerprint, events(db, run))
    return {"role": role, **named(result, bundle, checkpoint), "name": found}, bundle


def events(db: Connection, run: str) -> list:
    return [event for event, in db.execute("""
        SELECT jsonb_build_object('seq', seq, 'at', at, 'who', who, 'revision', revision,
            'nr', nr, 'before', before, 'quantity', quantity)
        FROM review_events WHERE job = %s ORDER BY seq
    """, (run,))]


A4 = 2 ** 0.5  # height over width of a page no citation gives the shape of


def delivered(db: Connection, slug: str) -> tuple[str, dict, dict, list | None]:
    """A private tender's finished reading while it is as published: its job, bundle, final sources and file check.
    The bundle is the project's, so it carries the tender's id, and names its documents as the screens do."""
    row = db.execute("""
        SELECT j.id::text, r.bundle, r.sources, j.files, j.preview->'docs' FROM jobs j
        JOIN reading_results r ON (r.firm, r.job) = (j.firm, j.id)
        WHERE j.tender = %s AND r.bundle ? 'qualityReview'
        AND r.fingerprint = review_fingerprint(j.tender, r.bundle, r.sources, j.files)
    """, (slug,)).fetchone()
    if not row:
        raise Refused(404, "no completed estimate")
    run, bundle, sources, files, checkpoint = row
    return run, named({**bundle, "meta": {**bundle["meta"], "id": slug}}, bundle, checkpoint), sources, files


def _words(s: str) -> list[str]:
    """s as runs of letters and digits and the runs between them, so "D1" is not a word of "D16" or "AD1"."""
    return ["".join(run) for _, run in groupby(s, str.isalnum)]


def _joined(words: list[str], i: int) -> bool:
    """words[i] is joined by a hyphen to a run of letters or digits, as K3 in "YD11-K3": part of a printed code."""
    return (i > 1 and words[i - 1] == "-") or (i + 2 < len(words) and words[i + 1] == "-")


def _places(docs: list) -> dict:
    """Each document's chip name and page count. A short that holds a document code, as "E-61-01-1110 (D84)", names
    nothing the estimator can find, so the document goes by its file's name."""
    ids = {d["id"] for d in docs}
    return {d["id"]: (Path(d["file"]).stem if ids.intersection(_words(d["short"])) else d["short"], len(d["pages"]))
            for d in docs}


def _label(places: dict, ref: dict) -> str:
    """A source as its chip names it, with no page for a document of one page."""
    short, pages = places.get(ref["d"], (ref["d"], 0))
    return short if pages == 1 else f"{short} s. {ref['p']}"


def named(b: dict, reading: dict, checkpoint: list | None) -> dict:
    """b with the reading's own codes put as what the estimator can find, in each prose field and document short that
    the screens, the Excel and the purchase list read. Refs, quotes and figures do not change.

    A word of the reading's is the tender's where a quote of the row prints it or a hyphen joins it to a code, as K3 in
    "YD11-K3" or D70 in "Glamox D70-S195".

    The reading calls the documents D1, D2 ... A code that stands as a word is put as its document's name. A text keeps
    every code when it holds one the tender prints and that is not plainly the row's own source: a code of a document
    the row cites, and not the tender's by the rule above. There the word may be the tender's, a door type "D4".
    checkpoint is the documents of the reading's last checkpoint (pipeline/preview.py, documents), which say whether the
    tender's page text prints a code as a word; with none, every code counts as printed.

    A post's prose may name a requirement or a shared row that lists the post by its id, as "enligt krav K468" or "(ref
    shared S5)". Unless the word is the tender's, the id is put as the place of the row's first source. A basis that is
    only a shared row's id stays: the app shows that row's page as a chip in its place (app/src/lib/truth.ts,
    basisText)."""
    names = {d["id"]: d["name"] for d in reading["docs"]}
    printed = {d["id"] for d in checkpoint if d["printed"]} if checkpoint else set(names)
    places = _places(reading["docs"])
    shared = {r["id"]: r for t in reading["tables"] if t["id"] == "shared" for r in t["rows"]}
    linked = defaultdict(dict)
    for key, row in (shared | {k["id"]: k for k in reading["krav"]}).items():
        if row.get("refs"):
            for nr in row.get("posts") or []:
                linked[nr][key] = _label(places, row["refs"][0])

    def text(s, cited=frozenset(), own=None):
        if not s or s.strip() in shared:
            return s
        own = own or {}
        for key in own:
            s = s.replace(f"ref shared {key}", key)
        words = _words(s)
        kept = any(w in printed and (w not in cited or _joined(words, i)) for i, w in enumerate(words))
        return "".join(own[w] if w in own and not _joined(words, i) else w if kept else names.get(w, w)
                       for i, w in enumerate(words))

    def prose(row: dict, keys: tuple, cited=frozenset(), own=None) -> dict:
        return row | {k: text(row[k], cited, own) for k in keys if k in row}

    def sources(row: dict) -> tuple[frozenset, set]:
        """The documents a row cites but its quotes do not print, and the words its quotes print."""
        refs = (row.get("refs") or []) + (row.get("qtyRefs") or [])
        quoted = {w for r in refs for w in _words(r.get("q") or "")}
        return frozenset(r["d"] for r in refs) - quoted, quoted

    def item(row: dict, keys: tuple, own=None) -> dict:
        cited, quoted = sources(row)
        own = {k: label for k, label in (own or {}).items() if k not in quoted}
        out = prose(row, keys, cited, own)
        return out | {"estimate": prose(row["estimate"], ("basis",), cited, own)} if row.get("estimate") else out

    def table(x: dict) -> dict:
        return prose(x, ("title", "note")) | {"cols": [prose(c, ("label",)) for c in x["cols"]], "rows": [
            r | {"cells": {k: text(v, sources(r)[0]) if isinstance(v, str) else v
                           for k, v in r["cells"].items()}}
            for r in x["rows"]]}

    rows = {"sections": lambda s: prose(s, ("name", "scope")),
            "posts": lambda p: item(p, ("name", "basis", "ingar", "note"), linked.get(p["nr"])),
            "flags": lambda f: item(f, ("title", "desc")), "krav": lambda k: item(k, ("text", "why")),
            "checklist": lambda c: prose(c, ("label", "note")), "tables": table,
            "products": lambda p: item(p, ("name", "data")),
            "docs": lambda d: d | {"short": places[d["id"]][0],
                                   "pages": [prose(page, ("summary",)) for page in d["pages"]]}}
    out = b | {key: [shape(row) for row in b[key]] for key, shape in rows.items() if key in b}
    if "overview" in b:
        out["overview"] = b["overview"] | {k: [text(s) for s in b["overview"][k]] for k in ("scopeIn", "scopeOut")}
    return out


def manifest(slug: str, bundle: dict, sources: dict) -> dict:
    """Every page of each document, with the shape and machine reading of each page a final citation names. No other
    page has an image: a private reading keeps only the cited pages."""
    cited = {(r["d"], r["p"]): r for r in sources["refs"]}
    docs = {}
    for doc in bundle["docs"]:
        pages = [cited.get((doc["id"], n)) for n in range(1, len(doc["pages"]) + 1)]
        docs[doc["id"]] = {"pages": len(pages), "ar": [r["ar"] if r else A4 for r in pages], "lines": False,
                           "ocr": [n for n, r in enumerate(pages, 1) if r and r["ocr"]]}
    return {"id": slug, "docs": docs}


def cited(db: Connection, slug: str, name: str) -> bytes:
    """The image of a page a final citation of the finished reading names, while reading and page are as published."""
    stem, _, kind = name.rpartition(".")
    doc, _, number = stem.rpartition("-")
    if kind != "webp" or not doc.isalnum() or not number.isdecimal():
        raise Refused(404, "no such file")
    row = db.execute("""
        SELECT p.image FROM jobs j JOIN reading_results r ON (r.firm, r.job) = (j.firm, j.id)
        JOIN reading_pages p ON (p.firm, p.job, p.attempt, p.path) = (r.firm, r.job, r.attempt, %s)
        WHERE j.tender = %s AND r.bundle ? 'qualityReview' AND r.sources->'pages'->>p.path = encode(p.digest, 'hex')
        AND r.fingerprint = review_fingerprint(j.tender, r.bundle, r.sources, j.files)
    """, (name, slug)).fetchone()
    if not row:
        raise Refused(404, "no such file")
    return row[0]


def replay(run: str, name: str, attempt: str, bundle: dict, sources: dict, fingerprint: bytes,
           history: list) -> dict:
    edits = [event for event in history if event["nr"] is not None]
    # A quantity set back to the reading's is no correction; an assumed one confirmed as it stands is (confirms).
    read = {p["nr"]: p["q"] for p in bundle["posts"]}
    last = {e["nr"]: e for e in edits}
    changes = {nr: e["quantity"] for nr, e in last.items()
               if e["quantity"] != read.get(nr) or e.get("before") == e["quantity"]}
    gaps = sources.get("quantityGaps", {})
    missing = set(gaps.get("posts", []))
    filled = frozenset(p["nr"] for p in bundle["posts"] if p["nr"] in missing and p["nr"] in changes
                       and p["lvl"] == "SM" and p["q"] is None and not p.get("outside")
                       and p["t"] > 0 and p["refs"] and _complete(p, changes[p["nr"]]))
    if filled:
        restored = {key for key, rows in gaps["checklist"].items() if rows and filled.issuperset(rows)}
        checklist = [c | {"state": "med"} if c["id"] in restored else c for c in bundle["checklist"]]
        bundle = bundle | {"checklist": checklist}
    calc = calculate(bundle, changes)
    content = json.dumps([run, attempt, name, edits, calc | {"products": settled(calc["products"])}],
                         sort_keys=True).encode()
    revision = hashlib.sha256(fingerprint + content).hexdigest()
    approved = bool(history and history[-1]["nr"] is None and history[-1]["revision"] == revision)
    return {**calc, "attempt": attempt, "revision": revision, "approved": approved, "history": history,
            "sources": sources["refs"], "name": name, "krav": bundle["krav"], "flags": bundle["flags"],
            "checklist": bundle["checklist"]}


def confirms(p: dict) -> bool:
    """An assumed quantity nobody has changed, which the person may take as theirs as it stands (reference design §19,
    Bekräfta): the one correction that keeps the figure."""
    return p["lvl"] == "A" and not p["corrected"] and p["q"] is not None


def takes(p: dict, q) -> bool:
    """Whether a post of the result takes q as a correction (app/src/project/review.ts, takes): a counted post, a
    number above zero, whole on a whole unit, and another figure than the post has unless it confirms an assumed one."""
    return bool(p["included"] and p["unit"] != "%" and type(q) in (int, float) and 0 < q <= 1_000_000_000
                and (q != p["q"] or confirms(p)) and not (p["whole"] and q % 1))


def decide(db: Connection, slug: str, run: str, action: str, body, who: str) -> dict | bytes:
    """The owner's Excel download approves the revision on screen, and the owner's purchase list approves nothing.
    Anyone else downloads either file only of an approved revision. A result with nothing counted has neither file."""
    if action not in ("correct", "export", "purchases"):
        raise Refused(404, "unknown action")
    fields = {"revision", "nr", "quantity"} if action == "correct" else {"revision"}
    if not isinstance(body, dict) or set(body) != fields:
        raise Refused(400, "invalid decision")
    # Serialize writers and downloads across instances. Read a fresh snapshot after obtaining the lock.
    db.execute("""SELECT pg_advisory_xact_lock(hashtextextended(id::text, 2)) FROM jobs
                  WHERE tender = %s AND id::text = %s""", (slug, run))
    result, bundle = _review(db, slug, run)
    if result["role"] == "viewer":
        raise NoAccess
    if result["revision"] != body["revision"]:
        raise Refused(409, "stale revision")
    if action != "correct":
        if not any(p["included"] for p in result["posts"]):
            raise Refused(409, "no calculation")
        if not result["approved"]:
            if result["role"] != "owner":
                raise Refused(409, "approval required")
            if result["blocked"]:
                raise Refused(409, "incomplete estimate")
            if action == "export":
                _record(db, slug, run, result, who, None, None, None)
        return excel(result, bundle["docs"], who) if action == "export" else purchases(result)
    p = next((p for p in result["posts"] if p["nr"] == body["nr"]), None)
    q = body["quantity"]
    if not p or not takes(p, q):
        raise Refused(400, "invalid correction")
    _record(db, slug, run, result, who, body["nr"], p["q"], q)
    return _review(db, slug, run)[0]


def _record(db: Connection, slug: str, run: str, result: dict, who: str, nr, before, quantity) -> None:
    db.execute("""
        INSERT INTO review_events (firm, job, seq, author, who, revision, nr, before, quantity)
        SELECT firm, id, %s, actor(), %s, %s, %s, %s, %s FROM jobs WHERE tender = %s AND id::text = %s
    """, (len(result["history"]) + 1, who, result["revision"], nr, before, quantity, slug, run))


# Where a quantity comes from, in the words of the screen (app/src/ui/level.ts, LV). Every level of a post the
# calculation includes has its word; a saved quantity is the downloader's own or a colleague's, as truth.ts origin says.
LEVELS = {"B": "Står i underlaget", "R": "Räknat ur ritning", "A": "Inte i underlaget", "SM": "Saknar mängd",
          "SP": "Förslag"}


def purchases(result: dict) -> bytes:
    """The purchase list for Symbrio: the rows and the first four columns of Inköp in the Excel file. Swedish
    separators, so a spreadsheet in Sweden opens it in columns, and a byte order mark, so it reads the letters.
    A spreadsheet runs a cell that starts as a formula does, so such tender text starts with an apostrophe."""
    def text(s: str) -> str:
        return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s

    out = io.StringIO()
    rows = csv.writer(out, delimiter=";", lineterminator="\r\n")
    rows.writerow(["Artikel", "Mängd", "Enhet", "E-nummer"])
    for p in settled(result["products"]):
        q = "" if p["q"] is None else format(p["q"], "f").rstrip("0").rstrip(".").replace(".", ",")
        rows.writerow([text(p["name"]), q, text(p["unit"]), text(p.get("enr") or "")])
    return ("\ufeff" + out.getvalue()).encode()


def excel(result: dict, docs: list, who: str | None = None) -> bytes:
    """Numeric values from the same calculation as the approved screen. Treat all tender text as literal. Name
    each source and level as the screen does for the person who downloads, with no page for a document of one page."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    places = _places(docs)
    book = Workbook()
    book.remove(book.worksheets[0])

    def sheet(name, freeze, headers, widths, rows):
        ws = book.create_sheet(name)
        ws.freeze_panes = freeze
        ws.append(headers)
        for i, width in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = width
        for row in rows:
            ws.append(row)
        for cell in ws[1]:
            cell.fill = PatternFill("solid", fgColor="242340")
            cell.font = Font(bold=True, color="FFFFFF")
        return ws

    last = {e["nr"]: e.get("who") for e in result["history"] if e["nr"] is not None}

    def level(post):
        if not post["corrected"]:
            return LEVELS[post["lvl"]]
        return "Satt av en kollega" if who and last.get(post["nr"]) not in (None, who) else "Satt av dig"

    def sources(row):
        return ", ".join(dict.fromkeys(_label(places, r) for r in row.get("qtyRefs", []) + row["refs"]))

    estimate = sheet("Kalkyl", "C2", ["Nr", "Post", "Mängd", "Enhet", "Tid/enhet", "Timmar", "Källa", "Säkerhet"],
                     [12, 45, 15, 11, 14, 15, 32, 22], (
                         [p["nr"], p["name"], p["q"], p["unit"], p["t"], p["h"], sources(p),
                          level(p)] for p in result["posts"] if p["included"]))
    units = [p["unit"] for p in result["posts"] if p.get("outside") or not p["unit"]]
    outside = f"{len(units)} post{'er' if len(units) > 1 else ''} utanför kalkylen"
    estimate.append(["Totalt", result["name"], None, None, None, result["hours"], None if all(units) else outside])
    for cell in estimate[estimate.max_row]:
        cell.font = Font(bold=True)
    sheet("Inköp", "B2", ["Artikel", "Mängd", "Enhet", "E-nummer", "Poster", "Källa"],
          [45, 15, 11, 15, 24, 32], (
              [p["name"], p["q"], p["unit"], p.get("enr"), ", ".join(p["posts"]), sources(p)]
              for p in settled(result["products"])))
    # Apply to every sheet after all rows, including the project title in the total.
    for ws in book:
        for line in ws:
            for cell in line:
                if isinstance(cell.value, str):
                    cell.data_type = "s"
                    cell.alignment = Alignment(wrap_text=True, vertical="top")
    output = io.BytesIO()
    book.save(output)
    return output.getvalue()
