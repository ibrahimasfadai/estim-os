"""Verify the estimate's delivered quantities, calculations, purchases and outstanding work."""
import json
from collections import Counter, defaultdict
from decimal import Decimal
from typing import NamedTuple

from eval.scorecard import strict_json
from eval.sources import checked_ref, encoded, list_order, measure_number, numeric, references, stage
from pipeline import check
from pipeline.check import PRICED, hours


def same_quantity(post, raw):
    """Source checks may demote a claim. They cannot change its value, scope or terms."""
    return all(encoded(post.get(k)) == encoded(raw.get(k))
               for k in ("name", "unit", "q", "t", "outside", "option", "estimate"))


def calculation_evidence(inputs, routes, delivered, checked_posts, bundle, boxes, intake, identity):
    """Prove each proposed group from the original observations, checked section replies and final count rows.

    Share the printed-line format checks with the reader. Never use its reported arithmetic or decisions as inputs.
    """
    from pipeline import calculations
    from pipeline.intake import INDEX_FROM_PT

    excluded = {(f["id"], p["p"]) for f in intake["files"] for p in f.get("pages", [])
                if p.get("duplicate_of") or max(p["w"], p["h"]) >= INDEX_FROM_PT}
    posts = {p["nr"]: p for p in bundle["posts"]}
    rows = {r["id"]: r for table in bundle["tables"] if table["id"] == "counts" for r in table["rows"]}
    planned, groups = defaultdict(list), defaultdict(list)
    for route in routes:
        for nr in route["posts"]:
            planned[nr].append(route["index"])

    def line(ref):
        return ref["d"], ref["p"], ref["line"]

    def scope(part):
        location = part["location"].casefold().split()
        if location and location[-1][-1].isdecimal():
            name, cut = location[-1], len(location[-1])
            while cut and name[cut - 1].isdecimal():
                cut -= 1
            location[-1] = name[:cut] + str(Decimal(name[cut:]))
        return (*(" ".join(part[k].casefold().split()) for k in ("action", "item", "spec")), " ".join(location))

    sources, additions = Counter(), Counter()
    charges = Counter()
    for nr, post in posts.items():
        # A cropped or spanning quote on a second charge cannot be hidden by deleting its quantity links.
        used = set()
        for version in (checked_posts[nr], post):
            for ref in version.get("qtyRefs") or version["refs"]:
                d, p, first, last = (*line(ref), ref["endLine"])
                if not 1 <= p <= len(boxes[d]) or not 1 <= first <= last <= len(boxes[d][p - 1]):
                    raise ValueError("invalid post source")
                used.update((d, p, i) for i in range(first, last + 1))
        charges.update(used)
    origins = {identity(t): r["index"] for t, r in zip(inputs, routes, strict=True)
               if r["status"] in ("matched", "contextual") and not t.get("quantityReason")}
    empty = dict(item="", unit="", spec="", action="", location="", role="open")
    i = 0
    for t in delivered:
        part = dict(t.get("part", dict(empty, index=origins.get(identity(t), 0))), n=t["n"], what=t["what"])
        if t["what"].strip():
            i += 1
            part["row"] = f"n{i}"
        if t.get("src"):
            sources[line(t["src"])] += 1
        if part["role"] == "add":
            additions[scope(part)] += 1
        for nr in t["posts"]:
            groups[nr].append((t, part))

    def matches(nr, t, i):
        return ("part" in t and 1 <= i <= len(inputs) and routes[i - 1]["status"] == "matched" and t["posts"] == [nr]
                and routes[i - 1]["delivered"] == [nr] and origins.get(identity(t)) == i)

    def stated(t, part):
        src, row = t.get("src"), rows.get(part.get("row"))
        original = inputs[part["index"] - 1]
        return (src and not any(a.get("guide") or a.get("quantityReason") or any(r != src for r in a["refs"])
                                for a in (t, original))
                and (src["d"], src["p"]) not in excluded and numeric(t["n"]) and t["n"] > 0
                and row and row["lvl"] == "B" and row["posts"] == t["posts"]
                and row["cells"].get("n") == t["n"] and row["cells"]["what"] == t["what"].strip()
                and row["refs"] == [src] and check._stated([src], t["n"], boxes)
                and calculations.statement(part, src, boxes))

    def result(nr, entries, parts, post, raw):
        if (sorted(p["index"] for p in parts) != planned[nr]
                or not all(matches(nr, t, p["index"]) for t, p in entries)):
            return "partial", None
        if not {"add"} <= {p["role"] for p in parts} <= {"check", "add"}:
            return "role", None
        if (not all(stated(t, p) for t, p in entries)
                or any(Counter(map(encoded, r.get("qtyRefs", []))) != Counter(encoded(t["src"]) for t, _ in entries)
                       for r in (post, raw))):
            return "source", None
        labels = [scope(p)[-1] for p in parts if p["role"] == "add"]
        if len(set(labels)) != len(labels) or not calculations.same_scope(post, parts):
            return "scope", None
        if (any(sources[line(t["src"])] > 1 or charges[line(t["src"])] > 1 for t, _ in entries)
                or any(additions[scope(p)] > 1 for p in parts if p["role"] == "add")):
            return "overlap", None
        if (not same_quantity(post, raw) or raw["lvl"] != "R" or raw.get("quantityReason")
                or post.get("outside") or post.get("option")
                or not numeric(post["q"]) or post.get("estimate") or "%" in post["unit"] or post["t"] <= 0):
            return "post", None
        total = sum(Decimal(str(p["n"])) for p in parts if p["role"] == "add")
        if any(Decimal(str(p["n"])) != total for p in parts if p["role"] == "check"):
            return "conflict", total
        if Decimal(str(post["q"])) != total:
            return "delta", total
        if post["lvl"] != "R" or post.get("quantityReason"):
            return "post", None
        return "supported", total

    expected = {}
    for nr, entries in groups.items():
        if len(entries) > 1 or any("part" in t for t, _ in entries):
            parts = [p for _, p in entries]
            post = posts[nr]
            code, total = result(nr, entries, parts, post, checked_posts[nr])
            expected[nr] = {"parts": parts, "status": "supported" if code == "supported" else "open",
                            "code": code, "reason": calculations.REASONS[code], "unit": post["unit"],
                            "proposed": post["q"], "total": float(total) if total is not None else None,
                            "delta": float(Decimal(str(post["q"])) - total) if total is not None else None}
    return expected


def unreconciled(inputs, routes, delivered, checked_posts, bundle, calculations, boxes):
    """A contextual measure needs the separate source and decision checks in tally_routes."""
    planned, received, counts = defaultdict(set), defaultdict(list), defaultdict(list)
    for route in routes:
        for nr in route["posts"]:
            planned[nr].add(route["index"])
    for t in delivered:
        for nr in t["posts"]:
            received[nr].append(t)
    for table in bundle["tables"]:
        if table["id"] == "counts":
            for row in table["rows"]:
                for nr in row.get("posts", []):
                    counts[nr].append(row)
    posts = {p["nr"]: p for p in bundle["posts"]}

    def direct(t, route):
        if route["status"] == "reference":
            return True
        if route["status"] not in ("matched", "contextual") or len(route["delivered"]) != 1:
            return False
        nr, = route["delivered"]
        if nr in calculations:
            return calculations[nr]["status"] == "supported" and any(
                p["index"] == route["index"] for p in calculations[nr]["parts"])
        if planned[nr] - {route["index"]} or len(received[nr]) != 1 or len(counts[nr]) != 1:
            return False
        post, raw, row = posts[nr], checked_posts[nr], counts[nr][0]
        level = "B" if t.get("src") else "R"
        if (not same_quantity(post, raw) or not numeric(t["n"]) or t["n"] <= 0
                or t["n"] != post["q"] or t["n"] != row["cells"].get("n")
                or post["t"] <= 0 or "%" in post["unit"] or post.get("outside") or post.get("option")
                or post.get("estimate") or t.get("guide") or t.get("quantityReason")
                or received[nr][0].get("quantityReason") or raw["lvl"] != level
                or post["lvl"] != level or row["lvl"] != level):
            return False
        evidence = [t["src"]] if t.get("src") else t["refs"]
        for other in checked_posts.values():
            if other["nr"] != nr and any(
                    (a["d"], a["p"]) == (b["d"], b["p"])
                    and max(a["line"], b["line"]) <= min(a["endLine"], b["endLine"])
                    for a in evidence for b in other.get("qtyRefs") or other["refs"]):
                return False
        return (any(ref in (raw.get("qtyRefs") or raw["refs"]) for ref in evidence)
                and (level != "B" or check._stated(evidence, t["n"], boxes)))

    return [route["index"] for t, route in zip(inputs, routes, strict=True) if not direct(t, route)]


def review_measures(call, inputs, routes, delivered, bundle, boxes, workbooks):
    """Rebuild the second reading and source conflicts independently of the reported dispositions."""
    from pipeline import measurements, operations

    pending = [dict(t, index=r["index"]) for t, r in zip(inputs, routes, strict=True)
               if not r["posts"] and (t.get("src") or t["refs"])]
    parts = call["request"]["contents"][0]["parts"]
    sent = strict_json(parts[-2]["text"].removeprefix("KALKYL\n"))
    expected = strict_json(operations.part("KALKYL", pending, workbooks)["text"].partition("\n")[2])
    if encoded(sent.get("unassigned", [])) != encoded(expected):
        return False
    reviews = strict_json(call["answer"]).get("tallyReview", [])
    counts = Counter(i for g in reviews for i in g["indices"])
    votes = {i: g for g in reviews if all(1 <= j <= len(inputs) and counts[j] == 1 and not routes[j - 1]["posts"]
                                         for j in g["indices"]) for i in g["indices"]}
    priced = [r for r in bundle["krav"] if r["cat"] in check.PRICED or r["posts"]]
    charges = [*bundle["products"], *bundle["posts"]]
    linked = [x for x in [*bundle["flags"], *bundle["checklist"]] if x.get("posts")]
    used = {(r["d"], r["p"]) for r in references([priced, linked, charges, delivered, sent["tables"]])}
    table_id = "observations"
    while any(t["id"] == table_id for t in sent["tables"]):
        table_id += "-"
    rows = {r["id"]: r for table in bundle["tables"] if table["id"] == table_id for r in table["rows"]}
    for t, r in zip(inputs, routes, strict=True):
        if r["status"] not in ("aside", "unplanned"):
            continue
        i = r["index"]
        vote = votes.get(i, {})
        reason = operations.masked(vote.get("why", "")).strip()
        if reason:
            r["review"] = reason
        if vote.get("use"):
            r["reviewUse"] = vote["use"]
        row = rows.pop(f"t{i}")
        if row.get("posts") or row["cells"]["what"] != t["what"] or row["cells"]["how"] != t["how"]:
            return False
        if row["cells"]["value"] != str(t["n"]).replace(".", ","):
            return False
        if field := t.get("field"):
            original = t["src"]
            if (checked_ref(field, boxes) != field or field not in row["refs"] or original not in row["refs"]
                    or not check._stated([original], t["n"], boxes)):
                return False
            page = field["d"], field["p"]
            label = field["q"].splitlines()[0].strip()
            symbol = measurements.field_unit(label)
            overlap = any((s["d"], s["p"]) == page
                          and max(s["line"], ref["line"]) <= min(s["endLine"], ref["endLine"])
                          for j, q in enumerate(inputs, 1) if i != j
                          for s in references([q, {"src": q.get("field")}]) for ref in [field, *t["refs"]])
            first, second = measurements.reason_words(r["why"]), measurements.reason_words(reason)
            if (r.get("use") == vote.get("use") == "background" and symbol
                    and all(symbol not in measurements.unit(p["unit"]) and p["q"] != t["n"] for p in charges)
                    and page not in used and not overlap and all((s["d"], s["p"]) == page for s in t["refs"])
                    and r.get("referenceOnly") == label == vote.get("referenceOnly")
                    and min(len(first), len(second)) >= 4
                    and first - second and second - first):
                r["status"] = "reference"
        if (row["cells"]["use"] != ("Bakgrundsmått" if r["status"] == "reference" else "Kontrollera")
                or row["cells"]["why"] != " ".join(filter(None, (r["why"], reason)))):
            return False
    return not rows


def tally_routes(calls, frame, proof, audit, workbooks, bundle, boxes, intake):
    """Reconstruct dispatch and exact coverage from checked replies. An explanation alone earns no credit."""
    from pipeline import measurements, operations

    def key(t):
        return (t["what"], t["n"], encoded(t.get("src")), encoded(t.get("guide")), frozenset(map(encoded, t["refs"])))

    replies = proof["tallies"]
    inputs = measurements.fields([t for step in list_order(replies) for t in replies[step]], intake, boxes)
    counts = Counter(map(key, inputs))
    sections = {p["nr"]: p["sec"] for p in frame["outline"]}
    section_keys = [s["k"] for s in frame["sections"]]
    uses = defaultdict(list)
    delivered = [t for sec in section_keys for t in replies["posts-" + sec]]
    for t in delivered:
        if t["posts"] and t["what"].strip() and t["n"] is not None and (t.get("src") or t["refs"]):
            uses[key(t)].append(t["posts"])

    groups = frame.get("tallyPlan", [])
    purposes = {i: g.get("use") for g in groups for i in g["indices"]}
    assigned = Counter(i for g in groups for i in g["indices"])
    valid, invalid, disputed = {}, [], set()
    for pos, group in enumerate(groups, 1):
        indices, posts, why = group["indices"], group["posts"], operations.masked(group["why"]).strip()
        if (not indices or any(i < 1 or i > len(inputs) or assigned[i] > 1 for i in indices)
                or set(posts) - sections.keys() or len(set(posts)) != len(posts) or bool(posts) == bool(why)):
            invalid.append(pos)
            disputed.update(indices)
        else:
            valid.update(dict.fromkeys(indices, (posts, why, group.get("referenceOnly"))))

    scoped, expected = defaultdict(list), []
    for i, t in enumerate(inputs, 1):
        sourced = bool(t.get("src") or t["refs"])
        targets, why, field = valid.get(i, ([], "", None)) if sourced else ([], "", None)
        context = []
        for sec in section_keys:
            own = [nr for nr in targets if sections[nr] == sec]
            pages = proof["pages"]["posts-" + sec]
            if any((ref["d"], ref["p"]) in pages for ref in references(t)):
                context.append(sec)
            if own or sec in context:
                scoped[sec].append(dict(t, index=i, targets=own))
        identity = key(t)
        matches = uses[identity]
        if not sourced:
            status = "unsourced"
        elif t["n"] is None:
            status = "unknown"
        elif counts[identity] > 1 or len(matches) > 1:
            status = "ambiguous"
        elif i in disputed:
            status = "invalid"
        elif not matches:
            status = "aside" if why else "missing" if targets else "unplanned"
        elif not targets and not why:
            status = "contextual"
        else:
            status = "matched" if set(targets) == set(matches[0]) else "conflict"
        expected.append(dict(index=i, posts=targets, why=why, context=sorted(context), status=status,
                             delivered=[nr for match in matches for nr in match]))
        if why and field:
            expected[-1]["referenceOnly"] = field
        if why and purposes.get(i):
            expected[-1]["use"] = purposes[i]
    for sec in section_keys:
        parts = calls["posts-" + sec]["request"]["contents"][0]["parts"]
        ram = strict_json(parts[-2]["text"].removeprefix("RAM\n"))
        sent = operations.part("RAM", scoped[sec], workbooks)["text"].partition("\n")[2]
        if encoded(strict_json(sent)) != encoded(ram["tallies"]):
            return False
    if not review_measures(calls["review"], inputs, expected, delivered, bundle, boxes, workbooks):
        return False
    calculations = calculation_evidence(inputs, expected, delivered, proof["checked_posts"], bundle, boxes, intake, key)
    proof["calculations"] = calculations
    proof["unresolved_tallies"] = unreconciled(
        inputs, expected, delivered, proof["checked_posts"], bundle, calculations, boxes)
    return encoded(audit["tally_plan"]) == encoded({"observations": expected, "invalid": invalid})


def supply_reviews(bundle, calculations, *, coverage=None):
    """A verified installation quantity cannot settle who supplies the material. Require a separate internal flag."""
    posts = {p["nr"]: p for p in bundle["posts"]}
    verified = (coverage or _material_coverage(bundle)).verified
    for item in bundle["products"]:
        linked = [posts[n] for n in item["posts"] if n in calculations or item["id"] not in verified]
        if not linked:
            continue
        prefix = f"supply-{item['id']}"
        refs = item["refs"] + [r for p in linked for r in p.get("qtyRefs") or p["refs"]]
        expected = list(dict.fromkeys(map(encoded, refs)))
        if not any(f["id"].startswith(prefix) and not f["id"][len(prefix):].strip("-")
                   and f.get("internal") is True and f["kind"] == "notering" and f["posts"] == item["posts"]
                   and list(map(encoded, f["refs"])) == expected for f in bundle["flags"]):
            return False
    return True


def _sources(refs):
    return frozenset(tuple(r[k] for k in ("d", "p", "line", "endLine", "q")) for r in refs)


def purchase_evidence(bundle, *, coverage=None):
    """Rebuild the final assumption and exact-repeat inventories after product quantity checks."""
    posts = {p["nr"]: p for p in bundle["posts"]}
    coverage = coverage or _material_coverage(bundle)

    def documented(item):
        if not item["refs"] or not numeric(item["q"]):
            return False
        estimate = item.get("estimate")
        if estimate is None and item["id"] in coverage.verified and len(item["posts"]) == 1:
            p = posts[item["posts"][0]]
            quantity_sources = _sources(p.get("qtyRefs") or p["refs"])
            if (p["lvl"] == "A" and not p.get("option") and not p.get("outside") and "%" not in p["unit"]
                    and p["unit"] == item["unit"] and p["q"] == item["q"]
                    and all(not quantity_sources.isdisjoint(refs) for refs in coverage.verified[item["id"]])):
                estimate = p.get("estimate")
        return (estimate and estimate["basis"].strip() and estimate["q"] == item["q"]
                and 0 <= estimate["lo"] <= item["q"] <= estimate["hi"] and estimate["lo"] < estimate["hi"])

    assumed = [p for p in bundle["products"] if p["lvl"] == "A"]
    return {"assumed_purchases": sorted(p["id"] for p in assumed),
            "undocumented_purchases": sorted(p["id"] for p in assumed if not documented(p)),
            "duplicate_purchases": sorted(coverage.duplicates)}


class MaterialCoverage(NamedTuple):
    duplicates: set
    verified: dict[str, list[frozenset]]
    missing: dict


def _material_coverage(bundle, duplicates=()):
    """Rebuild covered assignments and fully supported purchases from the checked occurrences."""
    def lines(ref):
        numbers = range(ref["line"], ref["endLine"] + 1)
        return {(ref["d"], ref["p"], n, text) for n, text in zip(numbers, ref["q"].split("\n"), strict=True)}

    groups = defaultdict(list)
    for product in bundle["products"]:
        identity = (tuple(sorted(product["posts"])), tuple(sorted(product["materialIds"])),
                    product["name"], product["q"], product["unit"], _sources(product["refs"]))
        groups[identity].append(product["id"])
    duplicates = set(duplicates) | {k for keys in groups.values() if len(keys) > 1 for k in keys}
    due = {r["id"]: r for r in bundle["krav"] if r["cat"] == "material"}
    clauses = {k: [lines(r) for r in row["refs"]] for k, row in due.items()}
    # Count each requirement once per printed line, even when two of its own quotes overlap.
    uses = Counter(pos for refs in clauses.values() for pos in {line[:3] for ref in refs for line in ref})
    covered, verified = set(), {}
    for item in bundle["products"]:
        links = item["materialIds"]
        if len(set(links)) != len(links):
            raise ValueError("repeated material")
        sources = [(r, lines(r)) for r in item["refs"]]
        supported = []
        for key in links:
            numbers = set(due[key]["posts"]).intersection(item["posts"])
            if not numbers:
                raise ValueError("unrelated material")
            if item["id"] in duplicates or not numeric(item.get("q")) or item["q"] <= 0 or item["lvl"] == "SM":
                continue
            matches = _sources(r for r, source in sources
                               if any(ref <= source and any(uses[line[:3]] == 1 for line in ref)
                                      for ref in clauses[key]))
            if matches:
                supported.append(matches)
                covered.update((nr, key) for nr in numbers)
        if supported and len(supported) == len(links):
            verified[item["id"]] = supported
    included = {p["nr"] for p in bundle["posts"] if not p.get("outside") and p["lvl"] != "EXT"}
    missing = defaultdict(list)
    for key, row in due.items():
        for nr in row["posts"]:
            if nr in included and (nr, key) not in covered:
                missing[nr].append(key)
    return MaterialCoverage(duplicates, verified, {nr: sorted(keys) for nr, keys in missing.items()})


def missing_materials(bundle, duplicates=()):
    """A positive line for one material cannot discharge its neighbours on the same post."""
    return _material_coverage(bundle, duplicates).missing


def unavailable_posts(bundle, *, missing=None):
    """Independently follow delivered quantities, purchases and earlier percentage bases in calculation order."""
    material = {nr for r in bundle["krav"] if r["cat"] == "material" for nr in r["posts"]}
    bought = {nr for p in bundle["products"] if numeric(p.get("q")) and p["q"] > 0 for nr in p["posts"]}
    unpurchased = material - bought if missing is None else set(missing)
    sections, unavailable = defaultdict(list), {}
    for post in bundle["posts"]:
        nr, qty, time = post["nr"], post["q"], post["t"]
        if post.get("outside") or post["lvl"] == "EXT":
            unavailable[nr] = "outside"
            continue
        if post["lvl"] in ("SM", "SP") or not numeric(time) or (post["unit"] != "%" and not numeric(qty)):
            unavailable[nr] = "missing"
        elif time <= 0 or (numeric(qty) and qty <= 0):
            unavailable[nr] = "zero"
        elif nr in unpurchased:
            unavailable[nr] = "purchase"
        elif post["unit"] == "%":
            base = post.get("pctOf") or {}
            previous = {n for numbers in sections.values() for n in numbers}
            named, groups = base.get("posts", []), base.get("secs", [])
            if (not (named or groups) or any(n not in previous or n in unavailable for n in named)
                    or any(not sections[s] or any(n in unavailable for n in sections[s]) for s in groups)):
                unavailable[nr] = "base"
        sections[post["sec"]].append(nr)
    return unavailable


def quantities(bundle, report, out, answers, proof, *, quality=False):
    posts = bundle["posts"]
    total, levels, sections = hours(posts)
    checks = out["checks"]
    checks["hours_match_report"] = (round(total, 1) == report["hours"] and len(posts) == report["posts"]
                                    and {k: round(h, 1) for k, h in levels.items()} == report["hours_by_lvl"]
                                    and {k: round(h, 1) for k, h in sections.items()} == report["hours_by_section"])
    rows = [k for k in bundle["krav"] if k["cat"] in PRICED]
    nrs = {p["nr"] for p in posts}
    unmapped = sum(not (k.get("posts") or k.get("why", "").strip()) or not set(k.get("posts") or []) <= nrs
                   for k in rows)
    products = sum(not p.get("posts") or not set(p["posts"]) <= nrs for p in bundle["products"])
    checks["linked"] = (not unmapped and not products and not report["integrated"]["unmapped"]
                        and not report["requirements"]["unknown_ids_named"]
                        and not report["requirements"]["open"] and len(nrs) == len(posts))
    missing = [p["nr"] for p in posts if p["lvl"] == "SM" or (p["q"] is None and p["unit"] != "%")]
    coverage = _material_coverage(bundle) if quality else None
    purchases = purchase_evidence(bundle, coverage=coverage) if quality else {}
    purchase_gaps = coverage.missing if coverage else None
    unavailable = unavailable_posts(bundle, missing=purchase_gaps)
    closing = report["integrated"].get("closing", {})
    quantified = nrs - unavailable.keys()
    checks["availability"] = (closing["unavailable"] == unavailable if "unavailable" in closing else
                              not any(reason in ("purchase", "base", "zero") for reason in unavailable.values()))
    if quality:
        # A supplied bundle could promote an unsupported purchase and change both its counts and review flags.
        # Compare final levels with the independent rebuild, including after the last source downgrade.
        levels_checked = {p["id"]: p["lvl"] for p in proof.get("checked", {}).get("products", [])}
        checks["purchase_evidence"] = (
            all(closing.get(k) == v for k, v in purchases.items())
            and levels_checked == {p["id"]: p["lvl"] for p in bundle["products"]})
        checks["supply_review"] = supply_reviews(bundle, proof.get("calculations", {}), coverage=coverage)
        checks["availability"] &= closing["missing_materials"] == purchase_gaps
        checks["availability"] &= checks["purchase_evidence"] and checks["supply_review"]
    extraction = sum(len(a["tallies"]) for step, a in answers.items() if stage(step) == "list")
    frame = answers["frame"]
    raw = [p for a in answers.values() for p in a.get("posts", [])]
    # The last source check can downgrade a stated quantity. Count those late flags even
    # if the file lost their inventory. Older writers only have the original post evidence.
    shared = {r["id"]: r for table in bundle["tables"] if table["id"] == "shared" for r in table["rows"]}
    assumptions = set(closing.get("assumptions", [])) | set(proof.get("assumptions", []))
    for p in [*raw, *posts]:
        basis = (p.get("basis") or "").strip()
        estimate = p.get("estimate") or {}
        if p["lvl"] != "A":
            continue
        if basis in shared:
            row = shared[basis]
            cells = row["cells"]
            low, high, value = (cells.get(k) for k in ("lo", "hi", "value"))
            if not (row["lvl"] == "A" and p["nr"] in row["posts"] and (cells.get("basis") or "").strip()
                    and all(numeric(n) for n in (low, high, value)) and 0 <= low <= value <= high and low < high
                    and (p["q"], p["unit"]) == (value, cells.get("unit"))):
                assumptions.add(p["nr"])
            continue
        if (not (basis or (estimate.get("basis") or "").strip())
                or (p["unit"] != "%" and not (estimate and estimate["lo"] < estimate["hi"]))):
            assumptions.add(p["nr"])
    omissions = closing.get("unresolved_tallies")
    checks["assumptions_documented"] = not assumptions
    checks["extracted_tallies_resolved"] = (omissions == [] if omissions is not None else None if extraction else True)
    if quality:
        checks["assumptions_documented"] &= checks["purchase_evidence"] and not purchases["undocumented_purchases"]
        checks["tally_reconciliation"] = ("unresolved_tallies" in proof
                                          and encoded(omissions) == encoded(proof["unresolved_tallies"])
                                          and encoded(closing.get("calculations")) == encoded(
                                              proof.get("calculations") or None))
        checks["extracted_tallies_resolved"] = (
            checks["tally_routes"] and checks["tally_reconciliation"] and not omissions)
    priced = [r["id"] for r in rows if quantified.intersection(r["posts"])]
    aside = [r["id"] for r in rows if r["status"] == "ej" and r.get("why", "").strip() and not r["posts"]]
    unresolved = [r["id"] for r in rows if r["id"] not in aside and r["id"] not in priced]
    dispositions = {"missing_quantities": missing, "quantified": priced, "set_aside": aside, "unresolved": unresolved}
    expected = [{k: r[k] for k in ("id", "cat")} for r in bundle["krav"]]
    summary = check.take(expected, [dict(p) for p in posts], frame["outline"], frame["aside"])
    checks["requirement_totals"] = summary == report["requirements"]
    checks["quantities_resolved"] = not purchase_gaps and all(reason == "outside" for reason in unavailable.values())
    checks["dispositions"] = (not unresolved and all(report["integrated"][k] == v for k, v in dispositions.items())
                              and all(all(r.get(k) == e.get(k) for k in ("posts", "status", "why"))
                                      for r, e in zip(bundle["krav"], expected, strict=True)))
    if quality:
        checks["quantities_resolved"] &= not purchases["duplicate_purchases"]
        reasons = {r["id"]: unavailable[r["posts"][0]] if r["posts"] else "unassigned"
                   for r in rows if r["id"] in unresolved}
        review = {"unresolved": reasons, "missingMaterials": purchase_gaps,
                  "unresolvedTallies": len(proof.get("unresolved_tallies", closing["unresolved_tallies"])),
                  "assumedPurchases": len(purchases["assumed_purchases"]),
                  "undocumentedAssumptions": len(assumptions)}
        if proof.get("calculations"):
            review["calculations"] = proof["calculations"]
        checks["quality_review"] = encoded(bundle.get("qualityReview")) == encoded(review)
        checks["extracted_tallies_resolved"] &= checks["quality_review"]
        checks["dispositions"] &= checks["quality_review"]
    checks["pricing_delivered"] = not rows or bool(priced)
    checks["nonempty"] = total > 0 and bool(priced) and bool(posts)
    assigned = {o["nr"]: sorted(o["krav"]) for o in frame["outline"]}
    checks["post_assignments"] = all(isinstance(p.get("krav"), list) and sorted(p["krav"]) == assigned.get(p["nr"])
                                     for p in raw)
    # The source checker can lower the support level. It cannot change the measured quantity or unit time.
    keys = ("nr", "sec", "name", "q", "unit", "t", "outside", "pctOf")
    checks["post_quantities"] = (
        Counter(p["nr"] for p in frame["outline"]) == Counter(p["nr"] for p in posts)
        and Counter(json.dumps([p.get(k) for k in keys], sort_keys=True) for p in raw)
        == Counter(json.dumps([p.get(k) for k in keys], sort_keys=True) for p in posts))
    proxy = sum(numeric(p.get("q")) and p["q"] != 1 and bool(p.get("unit")) and p["unit"] != "h" for p in posts)
    timed = sum(numeric(p.get("q")) and numeric(p.get("t")) for p in posts)
    checks["proxy_198"] = bool(posts) and proxy * 81 >= len(posts) * 63
    checks["quantity_and_time_208"] = bool(posts) and timed * 100 >= len(posts) * 78
    out["estimate"] = {"priced_rows": len(rows), "unmapped": unmapped, "unlinked_products": products,
                       "contract_terms": sum(k["cat"] == "villkor" for k in bundle["krav"]),
                       "hours": measure_number(total), "assumed_hours": round(levels.get("A", 0), 1),
                       "supported_hours": round(levels.get("B", 0) + levels.get("R", 0), 1),
                       "missing_quantities": len(missing), "actually_priced": len(priced),
                       "unavailable": Counter(unavailable.values()), "extracted_tallies": extraction,
                       "unsupported_assumptions": len(assumptions),
                       "unresolved_tallies": (len(proof["unresolved_tallies"]) if "unresolved_tallies" in proof
                                              else len(omissions) if omissions is not None else None),
                       "set_aside": len(aside), "unresolved": len(unresolved),
                       "outside": sum(bool(p.get("outside")) for p in posts), "posts": len(posts),
                       "proxy_198": proxy, "quantity_and_time_208": timed}
    out["estimate"].update({k: len(v) for k, v in purchases.items()})
    # A section number may be reused for unrelated work in another reading.
    by_name = {(s["name"], s.get("group"), s.get("scope")): sections.get(s["k"], 0) for s in bundle["sections"]}
    keys = {s["k"] for s in bundle["sections"]}
    checks["sections_identified"] = (len(by_name) == len(keys) == len(bundle["sections"])
                                      and set(sections) <= keys and bool(keys))
    return by_name
