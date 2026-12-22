"""Check the delivered calculation. Only the estimator can settle disputed scope or change a quantity."""
import math
from collections import Counter, defaultdict
from itertools import combinations, count

from pipeline.check import PRICED, _cites_material, checked_enr, hours, quote_span, workbook_boxes
from pipeline.intake import MASK
from pipeline.operations import require


def validate_section(answer: dict, frame: dict, key: str, *, material_ids: set[str] | None = None) -> None:
    """Run after the section's ID, quantity, range and percentage dependency checks, inside its retry."""
    planned = {o["nr"]: o["krav"] for o in frame["outline"] if o["sec"] == key}
    for post in answer["posts"]:
        require("krav" in post and sorted(post["krav"]) == sorted(planned[post["nr"]]),
                "missing or mismatched delivered requirements")
        # computeCalc counts SP even before acceptance. check.hours excludes it. Ask for A or SM instead.
        require(post["lvl"] != "SP", "proposal has no consistent hours")
        if post["unit"] == "%":
            require(post.get("pctOf") and post["q"] is None and "estimate" not in post and post["lvl"] != "SM",
                    "a percentage needs a rate and a base, not a quantity")
        else:
            require("pctOf" not in post, "percentage base on a regular post")
    if material_ids is not None:
        for item in answer["products"]:
            linked = item["materialIds"]
            scope = {k for nr in item["posts"] for k in planned[nr]}
            require(len(linked) == len(set(linked)) and set(linked) <= material_ids & scope,
                    "repeated or out-of-scope material ID")


def _source(ref):
    return (ref["d"], ref["p"], ref["line"], ref["endLine"], ref["q"]) if ref else None


def _refs(items) -> list:
    """Keep distinct occurrences, in delivery order."""
    return list({_source(ref): ref for ref in items}.values())


def _included(post: dict) -> bool:
    return not post.get("outside") and post["lvl"] not in ("EXT", "SM", "SP")


def _duplicate_purchases(products: list) -> list:
    """Keep all purchase IDs. Count each printed occurrence once per purchase, even if cited repeatedly."""
    groups = defaultdict(list)
    for item in products:
        sources = frozenset(map(_source, item["refs"]))
        groups[tuple(sorted(item["materialIds"])), tuple(sorted(item["posts"])), item["name"],
               item["q"], item["unit"], sources].append(item)
    return [items for items in groups.values() if len(items) > 1]


def _positions(ref):
    return ((ref["d"], ref["p"], n) for n in range(ref["line"], ref["endLine"] + 1))


def _supported_materials(bundle: dict, duplicates: set) -> dict[str, dict[str, set]]:
    """A shared heading can locate several obligations without identifying any of them."""
    material = {r["id"]: r["refs"] for r in bundle["krav"] if r["cat"] == "material"}

    owners = defaultdict(set)
    for key, refs in material.items():
        for ref in refs:
            for position in _positions(ref):
                owners[position].add(key)
    distinct = {k: [r for r in refs if any(len(owners[pos]) == 1 for pos in _positions(r))]
                for k, refs in material.items()}
    supported = {}
    for item in bundle["products"]:
        sources = {}
        if item["id"] not in duplicates and (item["q"] or 0) > 0 and item["lvl"] != "SM":
            for k in item["materialIds"]:
                matches = {_source(a) for a in item["refs"] if any(_cites_material(a, r) for r in distinct[k])}
                if matches:
                    sources[k] = matches
        supported[item["id"]] = sources
    return supported


def _purchase_gaps(bundle: dict, quality: bool) -> dict[str, list[str]]:
    """Track coverage, not the correctness of article choice or quantity. Never infer supply from installation.

    Before check.take, posts carry the demand IDs. Afterwards, demands carry the post numbers.
    """
    material = {r["id"]: r for r in bundle["krav"] if r["cat"] == "material"}
    due = defaultdict(set)
    for k, row in material.items():
        for nr in row.get("posts", []):
            due[nr].add(k)
    for p in bundle["posts"]:
        due[p["nr"]].update(material.keys() & p.get("krav", []))
    if quality:
        duplicates = {p["id"] for group in _duplicate_purchases(bundle["products"]) for p in group}
        supported = _supported_materials(bundle, duplicates)
    for product in bundle["products"]:
        for nr in product["posts"]:
            if quality:
                due[nr].difference_update(supported[product["id"]])
            elif (product["q"] or 0) > 0:  # Older answers carry post links only.
                due[nr].clear()
    return {p["nr"]: sorted(due[p["nr"]]) for p in bundle["posts"]
            if not p.get("outside") and p["lvl"] != "EXT" and due[p["nr"]]}


def unavailable(bundle: dict, *, quality: bool = False) -> dict[str, str]:
    """Same coverage rule for the delivered checklist and final audit. Never subtract partial hours."""
    return _unavailable(bundle, _purchase_gaps(bundle, quality))


def _unavailable(bundle: dict, gaps: dict) -> dict[str, str]:
    sections = defaultdict(list)
    missing = {}
    # check_section enforces the calculation order. A section contributes only its in-scope posts.
    for p in bundle["posts"]:
        nr = p["nr"]
        if p.get("outside") or p["lvl"] == "EXT":
            missing[nr] = "outside" if p["unit"] else "missing"
            continue
        sections[p["sec"]].append(nr)
        if not _included(p) or (p["q"] is None and p["unit"] != "%"):
            missing[nr] = "missing"
        elif p["t"] <= 0 or p["q"] == 0:
            missing[nr] = "zero"
        elif nr in gaps:
            missing[nr] = "purchase"
        elif (base := p.get("pctOf")) and (
                any(n in missing for n in base.get("posts", []))
                or any(not sections[s] or any(n in missing for n in sections[s]) for s in base.get("secs", []))):
            missing[nr] = "base"
    return missing


def uncounted(draft: dict) -> str:
    """What estim could not count, in the words the total, the Excel file and the export dialog show. Only a post of a
    missing section has no unit. A percentage of such a post, or of a percentage of one, is too low. An option can be
    too low, and gives no hours to another percentage."""
    def listed(names):
        return " och ".join(filter(None, (", ".join(names[:-1]), names[-1])))

    low = []
    for p in draft["posts"]:
        base = p.get("pctOf") or {}
        if not p["unit"] or (p["lvl"] not in ("EXT", "SM", "SP") and any(
                b["nr"] in base.get("posts", []) or b["sec"] in base.get("secs", [])
                for b in low if not b.get("outside"))):
            low.append(p)
    lost = {p["sec"] for p in low if not p["unit"]}
    if lost == {p["sec"] for p in draft["posts"]}:
        return "estim kunde inte göra någon kalkyl."
    if not lost:
        return ""
    sections = listed([f"moment {s['k']} {s['name']}" for s in draft["sections"] if s["k"] in lost])
    text = f"Totalen och inköpen är ofullständiga. estim kunde inte räkna {sections}."
    if rates := [p["nr"] for p in low if p["unit"]]:
        text += f" Post {listed(rates)} får för få timmar, eftersom procenten räknas på timmar som inte är med."
    return text


def _shared_rows(draft: dict):
    """The plan's shared quantities, without the posts of a missing section and the rows only such posts share."""
    lost = {p["nr"] for p in draft["posts"] if not p["unit"]}
    for table in draft["tables"]:
        for row in table["rows"] if table["id"] == "shared" else ():
            kept = [nr for nr in row["posts"] if nr not in lost]
            if kept or not row["posts"]:
                yield {**row, "posts": kept}


def _shared(row: dict, posts: dict) -> bool:
    """A conversion can be legitimate. It needs review, never a silent replacement with the frame's figure."""
    cells = row["cells"]
    q, unit = cells.get("value"), cells.get("unit")
    if (row["lvl"] not in ("A", "B", "R") or not row["posts"] or not isinstance(q, int | float)
            or not isinstance(unit, str) or not unit.strip()):
        return False
    if row["lvl"] != "A" and not row["refs"]:
        return False
    if row["lvl"] == "A":
        lo, hi, basis = cells.get("lo"), cells.get("hi"), cells.get("basis")
        if not (isinstance(lo, int | float) and isinstance(hi, int | float) and 0 <= lo <= q <= hi and lo < hi
                and isinstance(basis, str) and basis.strip()):
            return False
        for nr in row["posts"]:
            p = posts[nr]
            if p["lvl"] in ("B", "R") or (p.get("estimate") and (p["estimate"]["lo"], p["estimate"]["hi"]) != (lo, hi)):
                return False
    return all((posts[n]["q"], posts[n]["unit"]) == (q, unit) for n in row["posts"])


def conflicts(draft: dict, advice: dict, lines: dict | None = None) -> list:
    """A checked identity or corroborated disagreement is a question, never a decision to merge two rows."""
    posts = {p["nr"]: p for p in draft["posts"]}
    taken = defaultdict(list)
    for nr, p in posts.items():
        for k in p["krav"] if _included(p) else []:
            taken[k].append(nr)
    rows = {r["id"]: r for r in draft["krav"] if r["id"] in taken}
    used = {f["id"] for f in draft["flags"]}
    ids = (f"closing-{i}" for i in count(1) if f"closing-{i}" not in used)
    issues = []

    def add(reason, numbers, refs, **detail):
        issues.append({"id": next(ids), "reason": reason, "posts": list(dict.fromkeys(numbers)),
                       "refs": _refs(refs), **detail})

    def sources(numbers):
        return [r for n in numbers for r in (posts[n].get("qtyRefs") or posts[n]["refs"])[:1]]

    # Group by the *same* printed source or article, not by a chain of neighbouring matches.
    counts = defaultdict(list)
    for t in draft["tallies"]:
        if src := t.get("src"):
            counts[t["what"], _source(src)].append(t)
    for group in counts.values():
        numbers = [n for t in group for n in t["posts"]]
        if len(set(numbers)) > 1 and len({t["n"] for t in group}) > 1:
            add(f"Olika antal för {group[0]['what']}", numbers, [group[0]["src"]])

    articles = defaultdict(list)
    for product in draft["products"]:
        if code := checked_enr(product, lines):
            articles[code].append(product)
    for code, items in articles.items():
        numbers = [n for p in items for n in p["posts"]]
        if len(items) > 1 and numbers:
            reason = "Olika enheter" if len({p["unit"] for p in items}) > 1 else "Möjligt dubbelt inköp"
            refs = [r for p in items for r in p["refs"] if checked_enr({"enr": code, "refs": [r]}, lines)]
            add(f"{reason} för E-nummer {code}", numbers, refs, products=[p["id"] for p in items])

    # The section returns the exact shared ID in basis. Do not search its explanation for possible IDs.
    uses = defaultdict(list)
    for nr, post in posts.items():
        uses[post.get("basis", "").strip()].append(nr)
    for row in _shared_rows(draft):
        declared, actual = row["posts"], uses[row["id"]]
        if set(declared) != set(actual) or not _shared(row, posts):
            numbers = list(dict.fromkeys(declared + actual))
            add(f"Kontrollera gemensam mängd {row['id']}", numbers, row["refs"] or sources(numbers), shared=row["id"])

    # General posts need no K ID. They can still be priced twice.
    by_post = defaultdict(list)
    for nr, post in posts.items():
        if _included(post):
            by_post[post["name"], post["q"], post["unit"]].append(nr)
    for (name, _, _), numbers in by_post.items():
        if len(numbers) > 1 and any(not posts[n]["krav"] for n in numbers):
            add(f"Möjlig dubbelräkning av {name}", numbers, sources(numbers))

    def duplicate(keys, common=()):
        numbers = [nr for k in keys for nr in taken[k]]
        if any(taken[k] != taken[keys[0]] for k in keys):
            refs = common or [r for k in keys for r in rows[k]["refs"][:1]] or sources(numbers)
            add("Möjlig dubbelräkning av " + ", ".join(keys), numbers, refs,
                krav={k: rows[k]["text"] for k in keys})

    identical = defaultdict(list)
    for k, row in rows.items():
        identical[row["text"]].append(k)
    for keys in identical.values():
        duplicate(keys)
    for a, b, _ in advice.get("possibleDuplicates", []):
        if a not in rows or b not in rows or rows[a]["text"] == rows[b]["text"]:
            continue
        pairs = [(posts[m], posts[n]) for m in taken[a] for n in taken[b] if m != n]
        common = ([r for r in rows[a]["refs"] if r in rows[b]["refs"]]
                  or [r for left, right in pairs for r in left["refs"] if r in right["refs"]])
        if common or any(all(left[k] == right[k] for k in ("name", "unit", "q")) for left, right in pairs):
            duplicate([a, b], common)
    return issues


def validate_contradictions(flags: list, lines: dict | None) -> None:
    """Two excerpts from the same printed characters cannot be the two sides of a contradiction."""
    views = {}
    for flag in flags:
        if flag["kind"] != "motstrid":
            continue
        refs = flag["refs"]
        require(len(refs) >= 2, "contradiction needs two sources")
        if len({(r["d"], r["p"]) for r in refs}) > 1:
            continue
        if any(a["endLine"] < b["line"] or b["endLine"] < a["line"] for a, b in combinations(refs, 2)):
            continue
        # A pair may be disjoint even on the same line. Compare offsets in one common view.
        doc = refs[0]["d"]
        pages = (lines or {}).get(doc, [])
        if any(MASK in r["q"] for r in refs):
            if doc not in views:
                views[doc] = workbook_boxes(pages)
            pages = views[doc]
        spans = [quote_span(pages, r["p"], r["q"], r["line"], r["endLine"]) for r in refs]
        require(any(a and b and all(a[i][1] < b[i][0] or b[i][1] < a[i][0] for i in a.keys() & b.keys())
                    for a, b in combinations(spans, 2)), "contradiction needs two separate occurrences")


def validate_resolutions(issues: list, answer: dict, lines: dict | None = None) -> None:
    """Only flags can be added. One reasoned, source-linked flag per issue, even for the same pair of posts."""
    require(not (answer["checklist"] or answer["products"] or answer["tallies"]), "expected conflict flags only")
    flags = {f["id"]: f for f in answer["flags"]}
    require(len(flags) == len(answer["flags"]) and flags.keys() == {i["id"] for i in issues},
            "missing, repeated or unknown conflict disposition")
    for issue in issues:
        flag = flags[issue["id"]]
        require(flag["title"].strip() and flag["desc"].strip(), "missing conflict reasoning")
        require(sorted(flag["posts"]) == sorted(issue["posts"]), "wrong conflict posts")
        require(Counter(map(_source, flag["refs"])) == Counter(map(_source, issue["refs"])),
                "wrong conflict evidence")
    validate_contradictions(answer["flags"], lines)


def tally_key(tally: dict) -> tuple:
    """Account for exact deliveries only. A changed label, count or source still needs an estimator's judgement."""
    return (tally["what"], tally["n"], _source(tally.get("src")), _source(tally.get("guide")),
            frozenset(_source(r) for r in tally["refs"]))


def _quantity_issue(tally: dict, route: dict, posts: dict, uses: dict, planned: dict) -> str:
    """A repeated observation is only evidence of use if it directly supports exactly one included post."""
    numbers = route["delivered"]
    if len(numbers) != 1:
        return "Flera poster delar antalet. Kontrollera fördelningen."
    nr = numbers[0]
    post = posts[nr]
    if len(uses[nr]) != 1 or planned[nr] - {route["index"]}:
        return "Flera antal hänvisar till samma post. Kontrollera hur de ska räknas ihop."
    if post.get("outside") or post.get("option") or "%" in post["unit"] or post["t"] <= 0:
        return "Posten är utanför totalen eller saknar direkt beräknad arbetstid."
    if tally["n"] != post["q"] or tally["n"] <= 0:
        return f"Post {nr} har mängden {post['q'] if post['q'] is not None else 'okänd'}. Kontrollera avvikelsen."
    stated = tally.get("src")
    if (post["lvl"] != ("B" if stated else "R") or post.get("estimate") or tally.get("guide")
            or tally.get("quantityReason") or uses[nr][0].get("quantityReason")):
        return "Mängden är osäker. Kontrollera beräkningsgrund och ansvar."
    evidence = {_source(stated)} if stated else set(map(_source, tally["refs"]))
    if evidence.isdisjoint(map(_source, post.get("qtyRefs") or post["refs"])):
        return "Postens mängdkälla skiljer sig från underlaget. Kontrollera båda källorna."
    for other in posts.values():
        if other["nr"] == nr:
            continue
        for ref in other.get("qtyRefs") or other["refs"]:
            if any(s["d"] == ref["d"] and s["p"] == ref["p"] and s["line"] <= ref["endLine"]
                   and ref["line"] <= s["endLine"] for s in ([stated] if stated else tally["refs"])):
                return "Samma mängdkälla förekommer på en annan post. Kontrollera eventuell dubbelräkning."
    return ""


def _documented_purchase(item: dict, posts: dict, verified: dict[str, set] | None) -> bool:
    """Only share a post's estimate when the purchase is for that same evidenced quantity."""
    if not item["refs"]:
        return False
    estimate = item.get("estimate")
    if estimate is None and verified and len(item["posts"]) == 1:
        post = posts[item["posts"][0]]
        quantity_sources = set(map(_source, post.get("qtyRefs") or post["refs"]))
        if (post["lvl"] == "A" and not post.get("outside") and not post.get("option") and "%" not in post["unit"]
                and (post["unit"], post["q"]) == (item["unit"], item["q"])
                and all(quantity_sources & sources for sources in verified.values())):
            estimate = post.get("estimate")
    return bool(estimate and estimate["basis"].strip() and estimate["q"] == item["q"]
                and 0 <= estimate["lo"] <= item["q"] <= estimate["hi"] and estimate["lo"] < estimate["hi"])


def review_quality(bundle: dict, audit: dict) -> None:
    """Recheck the final quantity levels after source restoration and drawing checks. Never edit a value."""
    closing = audit["closing"]
    used = {f["id"] for f in bundle["flags"]}

    def flag(key, title, desc, numbers, refs):
        while key in used:
            key += "-"
        used.add(key)
        bundle["flags"].append({"id": key, "kind": "notering", "internal": True, "title": title, "desc": desc,
                                "posts": numbers, "refs": _refs(refs)})

    posts = {p["nr"]: p for p in bundle["posts"]}
    counts = defaultdict(list)
    for table in bundle["tables"]:
        if table["id"] == "counts":
            for row in table["rows"]:
                for nr in row.get("posts", []):
                    counts[nr].append(row)
    unresolved = set(closing["unresolved_tallies"])
    for entry in audit["tally_plan"]["observations"]:
        i = entry["index"]
        if i in unresolved or entry["status"] == "reference":
            continue
        nr, = entry["delivered"]
        post, rows = posts[nr], counts[nr]
        if calculation := closing.get("calculations", {}).get(nr):
            if calculation["status"] == "supported":
                continue
            problem = calculation["reason"]
        else:
            if (len(rows) == 1 and rows[0]["lvl"] == post["lvl"] and post["lvl"] in ("B", "R")
                    and rows[0]["cells"].get("n") == post["q"]):
                continue
            problem = "Källkontrollen kunde inte bekräfta att antalet styrker postens mängd."
        unresolved.add(i)
        flag(f"tally-{i}", f"Kontrollera antalet i {nr}", problem + " Kontrollera mängd och underlag.",
             [nr], [r for row in rows for r in row["refs"]] or post.get("qtyRefs") or post["refs"])
    closing["unresolved_tallies"] = sorted(unresolved)
    assumed = [p for p in bundle["products"] if p["lvl"] == "A"]
    duplicates = _duplicate_purchases(bundle["products"])
    closing["duplicate_purchases"] = sorted(p["id"] for group in duplicates for p in group)
    supported = _supported_materials(bundle, set(closing["duplicate_purchases"]))
    verified = {p["id"]: supported[p["id"]] for p in bundle["products"] if p["materialIds"]
                and len(supported[p["id"]]) == len(p["materialIds"])}
    closing["assumed_purchases"] = sorted(p["id"] for p in assumed)
    closing["undocumented_purchases"] = sorted(
        p["id"] for p in assumed if not _documented_purchase(p, posts, verified.get(p["id"])))
    for item in bundle["products"]:
        linked = [posts[n] for n in item["posts"] if n in closing.get("calculations", {}) or item["id"] not in verified]
        if linked:
            # A separate stated number can still refer to material supplied by somebody else.
            refs = item["refs"] + [r for p in linked for r in p.get("qtyRefs") or p["refs"]]
            flag(f"supply-{item['id']}", f"Kontrollera leveransansvaret för {item['name']}",
                 f"Inköpsrad {item['id']}. Kontrollera i källorna vem som ska leverera varan och hur mycket som "
                 "ska köpas in.", item["posts"], refs)
    for p in assumed:
        advice = ("Grund eller intervall saknas eller behöver kontrolleras."
                  if p["id"] in closing["undocumented_purchases"] else "Kontrollera mängd och källa.")
        flag(f"assumed-purchase-{p['id']}", f"Kontrollera inköpsmängd för {p['name']}",
             f"Inköpsrad {p['id']} bygger på antagen mängd {p['q']} {p['unit']}. {advice}",
             p["posts"], p["refs"])
    for group in duplicates:
        item = group[0]
        names = ", ".join(sorted(p["id"] for p in group))
        flag(f"duplicate-purchase-{item['id']}", f"Möjligt dubbelt inköp av {item['name']}",
             f"Raderna {names} har samma mängd, källor och kopplingar. Kontrollera innan inköpet räknas.",
             item["posts"], item["refs"])


def review_assumptions(draft: dict, reported: list) -> None:
    """Run again after source and drawing checks. They can demote a stated quantity to an assumption."""
    posts = {p["nr"]: p for p in draft["posts"]}
    shared = {row["id"]: row for row in _shared_rows(draft)}
    demands = {row["id"]: row["refs"] for row in draft["krav"]}
    used = {flag["id"] for flag in draft["flags"]}
    seen = set(reported)
    for post in draft["posts"]:
        nr = post["nr"]
        basis = post.get("basis", "").strip()
        if post["lvl"] != "A" or nr in seen:
            continue
        if basis in shared:
            row = shared[basis]
            if row["lvl"] == "A" and nr in row["posts"] and _shared(row, posts):
                continue
        else:
            estimate = post.get("estimate") or {}
            has_range = estimate and estimate["lo"] < estimate["hi"]
            if (estimate.get("basis", "").strip() or basis) and (has_range or post["unit"] == "%"):
                continue
        key = f"basis-{nr}"
        while key in used:
            key += "-"
        used.add(key)
        reported.append(nr)
        refs = post.get("qtyRefs") or post["refs"] or [r for k in post.get("krav", []) for r in demands[k]]
        draft["flags"].append({"id": key, "kind": "notering", "internal": True,
                               "title": f"Kontrollera antagandet i {nr}",
                               "desc": "Underlaget är ofullständigt. Kontrollera antagandets motivering och intervall.",
                               "posts": [nr], "refs": _refs(refs)})


def _unassigned(draft, extracted, routes, review):
    """Keep the original numbers, sources and both decisions in the estimator's sortable quantity register."""
    groups, rows = defaultdict(list), []
    for t, route in zip(extracted, routes, strict=True):
        i, status = route["index"], route["status"]
        if status not in ("aside", "unplanned", "reference"):
            continue
        refs = _refs(r for r in (t.get("field"), t.get("src"), *t["refs"], t.get("guide")) if r)
        if not refs:
            continue
        doc = refs[0]["d"]
        cells = {"source": f"{doc} s. {refs[0]['p']}", "what": t["what"], "how": t["how"],
                 "value": str(t["n"]).replace(".", ",") if t["n"] is not None else "Okänt",
                 "use": "Bakgrundsmått" if status == "reference" else "Kontrollera",
                 "why": " ".join(filter(None, (route["why"], route.get("review"))))}
        rows.append({"id": f"t{i}", "cells": cells, "refs": refs})
        if (status != "reference" and not t.get("quantityReason") and not t.get("guide")
                and all(r["d"] == doc for r in refs)):
            groups[doc].append((i, refs[0]))
    if not rows:
        return set()
    key = "observations"
    while any(t["id"] == key for t in draft["tables"]):
        key += "-"
    cols = [("source", "Källa"), ("what", "Uppgift"), ("value", "Värde"), ("how", "Underlag"),
            ("use", "Bedömning"), ("why", "Motivering")]
    draft["tables"].append({"id": key, "title": "Mått utan kalkylpost",
                            "cols": [{"k": k, "label": label} for k, label in cols], "rows": rows})
    grouped = set()
    for doc, items in groups.items():
        if len(items) > 1:
            grouped.update(i for i, _ in items)
            review(f"tally-{items[0][0]}", f"Kontrollera {len(items)} mått i {doc}",
                   "Se varje värde, källa och bedömning i Mängdunderlag under Mått utan kalkylpost. "
                   "Kontrollera vilka som påverkar kalkylen.", [], [r for _, r in items])
    return grouped


def finalize(draft: dict, advice: dict, issues: list, extracted: list | None = None, *, quality: bool = False,
             tally_trace: dict | None = None, drawing_reviews=(), corrections: dict | None = None) -> dict:
    """Keep all delivered work, make open questions visible and recheck the parallel checklist against delivery."""
    posts = {p["nr"]: p for p in draft["posts"]}
    flags = {f["id"]: f for f in draft["flags"]}
    for issue in issues:
        flag = flags[issue["id"]]
        flag["internal"] = True
        flag["title"] = f"{issue['reason']} – {flag['title']}"

    def review(key, title, desc, numbers, refs, *, internal=True):
        while key in flags:
            key += "-"
        flags[key] = {"id": key, "kind": "notering", "internal": internal, "title": title, "desc": desc,
                      "posts": numbers, "refs": _refs(refs)}
        draft["flags"].append(flags[key])

    corrections = corrections or {}
    conflict = corrections.get("frame", {}).get("conflict")
    assigned = {k for p in posts.values() for k in p["krav"]} | {r["id"] for r in draft["aside"]}
    disputed = set(advice.get("priceReview", [])) - assigned
    for row in draft["krav"]:
        k = row["id"]
        if quality and row["cat"] in PRICED and k not in assigned:
            disputed.add(k)
        if k == conflict:
            review("review-frame", f"Ska {k} ingå i kalkylen?",
                   f"Planen både tog med och undantog kravet. Kopplingen är öppen. {row['text']}", [], row["refs"])
        elif k in disputed:
            review(f"price-{k}", f"Ska {k} prissättas?", f"Kravet saknar kalkylpost. {row['text']}", [], row["refs"])
        numbers = [nr for nr, p in posts.items() if k in p["krav"] and not p.get("outside") and p["lvl"] != "EXT"]
        if row["cat"] in PRICED and len(numbers) > 1:
            review(f"shared-{k}", f"Möjlig dubbelräkning i {', '.join(numbers)}",
                   f"Posterna delar ett krav som kan vara räknat flera gånger. {row['text']}", numbers, row["refs"],
                   internal=False)

    products = {p["id"]: p for p in draft["products"]}
    for step, change in sorted(corrections.items()):
        for key in change.get("links", ()):
            item = products[f"{step.removeprefix('posts-')}/{key}"]
            review(f"link-{item['id']}", f"Kontrollera inköpet av {item['name']}",
                   "Inköpet var kopplat till ett krav som inte är ett materialkrav på dess poster. Kopplingen är "
                   "borttagen. Kontrollera vara, mängd och leveransansvar.", item["posts"], item["refs"],
                   internal=False)
        if nr := change.get("unused_pct"):
            review(f"review-{step}", f"Kontrollera beräkningen i {nr}",
                   "En procentrubrik utan beräkningsunderlag togs bort. Kontrollera mängd och enhetstid.",
                   [nr], posts[nr].get("qtyRefs") or posts[nr]["refs"])

    delivered = Counter(tally_key(t) for t in draft["tallies"] if t["posts"] and t["what"].strip()
                        and t["n"] is not None and (t.get("src") or t["refs"]))
    uses, planned = defaultdict(list), defaultdict(set)
    deferred = set()
    grouped = set()
    if tally_trace is not None:
        grouped = _unassigned(draft, extracted or [], tally_trace["observations"], review)
        # Bind to this observation before check replaces the tallies with count rows. Matching some
        # other observation of the same post cannot justify a swapped or invented index.
        origins = {tally_key(t): route["index"]
                   for t, route in zip(extracted or [], tally_trace["observations"], strict=True)
                   if route["status"] in ("matched", "contextual") and not t.get("quantityReason")}
        for item in draft["tallies"]:
            for nr in item["posts"]:
                uses[nr].append(item)
            if quality:
                item["_origin"] = origins.get(tally_key(item), 0)
                if "part" in item:
                    deferred.add(item["_origin"])
        for entry in tally_trace["observations"]:
            for nr in entry["posts"]:
                planned[nr].add(entry["index"])
    unresolved = []
    for i, t in enumerate(extracted or [], 1):
        key = tally_key(t)
        route = tally_trace["observations"][i - 1] if tally_trace is not None else None
        if route and route["status"] == "reference":
            continue
        problem = ""
        if delivered[key]:
            delivered[key] -= 1
            if not route:
                continue
            if route["status"] in ("matched", "contextual"):
                if len(route["delivered"]) == 1 and i in deferred:
                    # Only explicit parts carry guides through the count table. Keep the original flag
                    # for any other observation that happens to refer to the same post.
                    continue
                problem = _quantity_issue(t, route, posts, uses, planned)
                if not problem:
                    continue
        unresolved.append(i)
        if i in grouped:
            continue
        refs = [r for r in (t.get("src"), *t["refs"], t.get("guide")) if r]
        value = t["n"] if t["n"] is not None else "okänt antal"
        detail, numbers = "Kontrollera hur antalet ingår i kalkylen.", []
        if route:
            numbers = list(dict.fromkeys(route["posts"] + route["delivered"]))
            if route["why"]:
                detail = f"Föreslaget undantag – {route['why']} Kontrollera mot källan innan antalet undantas."
            elif route["posts"]:
                detail = f"Föreslagna poster – {', '.join(route['posts'])}. Kontrollera mängd och fördelning."
            elif route["status"] == "unsourced":
                detail = "Källa saknas. Kontrollera antalet i originalet innan det används."
            if route["delivered"]:
                detail += f" Antalet kopplades till {', '.join(route['delivered'])}. "
                detail += problem or "Kontrollera eventuell dubbelräkning."
        review(f"tally-{i}", f"Kontrollera antal för {t['what']}",
               f"Första läsningen gav {value}. {detail} {t['how']}", numbers, refs)

    demands = {row["id"]: row["refs"] for row in draft["krav"]}
    gaps = _purchase_gaps(draft, quality)
    missing = _unavailable(draft, gaps)
    problems = {"purchase": "Materialet saknar en inköpsrad med mängd.",
                "zero": "Mängden eller tiden är noll. Kontrollera hur arbetet är prissatt.",
                "base": "Beräkningsunderlaget för procentsatsen är ofullständigt."}
    for nr, post in posts.items():
        refs = post.get("qtyRefs") or post["refs"] or [r for k in post["krav"] for r in demands[k]]
        if quality and nr in gaps:
            detail = "Kontrollera inköpsrad, mängd och källa för " + ", ".join(gaps[nr]) + "."
            evidence = [r for k in gaps[nr] for r in demands[k]]
            review(f"purchase-{nr}", f"Kontrollera inköp för {nr}", detail, [nr], evidence)
            if missing[nr] == "purchase":
                continue
        if problem := problems.get(missing.get(nr, "")):
            review(f"delivery-{nr}", f"Kontrollera post {nr}", problem, [nr], refs)

    for (doc, page), refs in drawing_reviews:
        review(f"drawing-{doc}-{page}", f"Kontrollera markeringar på {doc} s. {page}",
               "Kontrollera att varje markerat läge hör till rätt arbetskrav. Ett antal räcker inte som belägg. "
               "Kontrollera ritningen, ansvaret för leverans och montage samt möjliga dubbletter.", [], refs)

    assumptions = []
    review_assumptions(draft, assumptions)
    changed = {}
    for item in draft["checklist"]:
        if item["state"] != "med":
            continue
        omitted = [n for n in item["posts"] if n in missing]
        if omitted:
            outside = all(missing.get(n) == "outside" for n in item["posts"])
            item["state"] = "utanfor" if outside else "saknas"
            note = f"Kontrollera underlaget för post {', '.join(omitted)}."
            item["note"] = (item.get("note", "") + " " + note).strip()
            changed[item["id"]] = item["state"]

    total = hours(draft["posts"])[0]
    require(math.isfinite(total), "invalid total hours")
    return {"hours": total, "checklist": changed, "price_review": sorted(disputed),
            **({"missing_materials": gaps} if quality else {}),
            "unavailable": missing, "assumptions": assumptions, "unresolved_tallies": unresolved,
            "review": [{k: issue[k] for k in ("id", "reason", "posts")} for issue in issues]}
