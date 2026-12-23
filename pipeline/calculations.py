"""Verify an explicit sum of stated quantities. Never infer membership, split responsibility or change the bid."""
from collections import Counter, defaultdict
from decimal import Decimal

from pipeline.intake import MASK

REASONS = {
    "partial": "Kopplingen mellan ursprungliga antal och post är ofullständig eller tvetydig.",
    "role": "Kontrollera ansvar och vilka delar som ska ingå.",
    "source": "Källorna styrker inte alla delar. Kontrollera antal, enheter och avgränsningar.",
    "scope": "Kontrollera arbetsmoment, vara, utförande, enhet och platser mot posten.",
    "overlap": "Samma källa eller arbete kan ha räknats flera gånger.",
    "post": "Posten är osäker eller ligger utanför den beräknade arbetstiden.",
    "conflict": "Kontrollantalet avviker från summan av delarna.",
    "delta": "Postens mängd avviker från summan av delarna.",
    "supported": "",
}
_UNKNOWN = dict(role="open", action="", item="", spec="", unit="", location="")


def _words(text):
    return [word.strip(",.:;") for word in text.split()]


def statement(part: dict, src: dict, lines: dict) -> bool:
    """Require one complete numbered line. Check whole slots, not substring hits or adjacent context.

    The counts table already checked the number against the original. Here it must also be the
    number beside this unit. A location number cannot double as the quantity. Unassigned text
    could be a qualification, a different article or an exception, so keep that case open.
    """
    if src["line"] != src["endLine"] or MASK in src["q"] or not (part["n"] or 0) > 0:
        return False
    line = lines[src["d"]][src["p"] - 1][src["line"] - 1][4]
    if line.strip() != src["q"].strip():
        return False
    words = _words(line)
    unit = part["unit"]
    if not unit.isalpha() or words.count(unit) != 1 or (i := words.index(unit)) == 0:
        return False
    number = words[i - 1].replace(",", ".")
    if not number.replace(".", "", 1).isdecimal() or Decimal(number) != Decimal(str(part["n"])):
        return False
    # Cover the line exactly once. Several fields cannot be justified by the same printed token.
    occupied = {i - 1, i}
    for key in ("action", "item", "spec", "location"):
        phrase = part[key].split()
        if not phrase or not all(word.isalnum() for word in phrase):
            return False
        starts = [j for j in range(len(words)) if words[j:j + len(phrase)] == phrase]
        if len(starts) != 1:
            return False
        span = range(starts[0], starts[0] + len(phrase))
        if not occupied.isdisjoint(span):
            return False
        occupied.update(span)
    return len(occupied) == len(words)


def _location_key(text: str) -> str:
    """Treat alternate zero padding on a final number as a possible collision, never as evidence of another room."""
    location = " ".join(text.casefold().split())
    i = len(location)
    while i and location[i - 1].isdecimal():
        i -= 1
    return location if i == len(location) else location[:i] + str(Decimal(location[i:]))


def locations(parts: list) -> bool:
    """Compare explicit peer labels. Only a check naming those very same places may corroborate them."""
    labels = [p["location"].split() for p in parts if p["role"] == "add"]
    if not labels or len(labels[0]) < 2 or any(pair[:-1] != labels[0][:-1] for pair in labels):
        return False
    if len({_location_key(label[-1]) for label in labels}) != len(labels):
        return False
    width = len(labels[0])
    for part in parts:
        if part["role"] == "check":
            words = part["location"].split()
            if sorted(words[i:i + width] for i in range(0, len(words), width)) != sorted(labels):
                return False
    return True


def same_scope(post: dict, parts: list) -> bool:
    """Keep the supplied fields distinct even when the title has a different word order."""
    identity = {(p["action"], p["item"], p["spec"]) for p in parts}
    if len(identity) != 1 or any(p["unit"] != post["unit"] for p in parts):
        return False
    title = " ".join(next(iter(identity)))
    return sorted(title.casefold().split()) == sorted(_words(post["name"].casefold())) and locations(parts)


def _place(src: dict) -> tuple:
    return src["d"], src["p"], src["line"]


def _work(part: dict) -> tuple:
    identity = tuple(" ".join(part[k].casefold().split()) for k in ("action", "item", "spec"))
    return (*identity, _location_key(part["location"]))


def one_number(post: dict, parts: list, routes: list) -> bool:
    """The reading marks the quantity as stated and nothing is added to it. Each count linked to the post holds that
    number, at most one is a part, and none that the plan gave the post is left out."""
    roles = [p["role"] for p in parts]
    planned = {route["index"] for route in routes if post["nr"] in route["posts"]}
    return (post["lvl"] == "B" and set(roles) <= {"add", "check"} and roles.count("add") <= 1
            and all(p["n"] == post["q"] for p in parts) and planned <= {p["index"] for p in parts})


def review(posts, tallies, rows, lines, index, dup, routes) -> dict:
    """After quote placement and individual count checks, before grading posts and adding up hours."""
    grouped = {nr for t in tallies if "part" in t for nr in t["posts"]}
    uses = Counter(nr for t in tallies for nr in t["posts"])
    grouped.update(nr for nr, n in uses.items() if n > 1)
    if not grouped:
        return {}
    planned = defaultdict(set)
    for route in routes:
        for nr in route["posts"]:
            planned[nr].add(route["index"])
    # The counts table omits unnamed rows. They still block a proof.
    linked = defaultdict(list)
    counts = iter(rows)
    for t in tallies:
        row = next(counts) if t["what"].strip() else None
        for nr in t["posts"]:
            linked[nr].append((t, row))
    sources = Counter(_place(t["src"]) for t in tallies if t.get("src"))
    charges = Counter()
    for post in posts:
        # Use the same fallback as post_marks. Count a second post using any line of a longer excerpt.
        refs = post.get("qtyRefs") or post["refs"]
        charges.update({(r["d"], r["p"], i) for r in refs for i in range(r["line"], r["endLine"] + 1)})
    work = Counter(_work(t["part"]) for t in tallies if t.get("part", {}).get("role") == "add")

    def assess(post, entries, parts):
        nr = post["nr"]
        if (any("part" not in t or not t["_origin"] or t["_origin"] != t["part"]["index"] or t["posts"] != [nr]
                for t, _ in entries)
                or sorted(p["index"] for p in parts) != sorted(planned[nr])):
            return "partial"
        roles = {p["role"] for p in parts}
        if "add" not in roles or roles - {"add", "check"}:
            return "role"
        refs = []
        for (t, row), part in zip(entries, parts, strict=True):
            src = t.get("src")
            if (not src or t.get("guide") or t.get("quantityReason") or not row or row["lvl"] != "B"
                    or any(ref != src for ref in t["refs"])
                    or _place(src)[:2] in dup or _place(src)[:2] in index or not statement(part, src, lines)):
                return "source"
            refs.append(src)
        if sorted(post.get("qtyRefs", []), key=_place) != sorted(refs, key=_place):
            return "source"
        if not same_scope(post, parts):
            return "scope"
        if (any(sources[_place(src)] > 1 or charges[_place(src)] > 1 for src in refs)
                or any(work[_work(p)] > 1 for p in parts if p["role"] == "add")):
            return "overlap"
        if (post["lvl"] != "R" or post.get("q") is None or post.get("estimate") or post.get("quantityReason")
                or post.get("option") or post.get("outside") or "%" in post["unit"] or post["t"] <= 0):
            return "post"
        return ""

    out = {}
    for post in posts:
        nr = post["nr"]
        if nr not in grouped:
            continue
        entries = linked[nr]
        parts = [{**t.get("part", dict(_UNKNOWN, index=t.get("_origin", 0))), "what": t["what"], "n": t["n"],
                  **({"row": row["id"]} if row else {})}
                 for t, row in entries]
        code = assess(post, entries, parts)
        total = delta = None
        if not code:
            amount = sum(Decimal(str(p["n"])) for p in parts if p["role"] == "add")
            difference = Decimal(str(post["q"])) - amount
            total, delta = float(amount), float(difference)
            if any(Decimal(str(p["n"])) != amount for p in parts if p["role"] == "check"):
                code = "conflict"
            else:
                code = "delta" if difference else "supported"
        out[nr] = {"status": "supported" if code == "supported" else "open", "code": code, "reason": REASONS[code],
                   "proposed": post["q"], "unit": post["unit"], "total": total, "delta": delta, "parts": parts}
    return out
