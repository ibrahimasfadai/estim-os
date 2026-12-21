"""Pass checked quantity observations to their intended sections. A routing hint never determines a price."""
from collections import Counter, defaultdict

from pipeline.closing import tally_key
from pipeline.operations import citations, masked


def plan(frame: dict, tallies: list) -> dict:
    """Keep ambiguous groups out of the routing table. The original, unfiltered answer remains in calls/."""
    numbers = {post["nr"] for post in frame["outline"]}
    groups = frame.get("tallyPlan", [])
    counts = Counter(i for g in groups for i in g["indices"] if type(i) is int)
    entries = [{"index": i, "posts": [], "why": "", "status": "unplanned"} for i in range(1, len(tallies) + 1)]
    invalid = []
    for pos, group in enumerate(groups, 1):
        indices, posts, why = group["indices"], group["posts"], masked(group["why"]).strip()
        known = [i for i in indices if type(i) is int and 1 <= i <= len(tallies)]
        if (not indices or len(indices) != len(known) or any(counts[i] != 1 for i in known)
                or bool(posts) == bool(why) or len(posts) != len(set(posts)) or not set(posts) <= numbers):
            invalid.append(pos)
            for i in known:
                entries[i - 1]["status"] = "invalid"
            continue
        for i in indices:
            t = tallies[i - 1]
            if t.get("src") or t["refs"]:
                entries[i - 1].update(posts=posts, why=why, status="missing" if posts else "aside")
                if why and group.get("referenceOnly"):
                    entries[i - 1]["referenceOnly"] = group["referenceOnly"]
                if why and group.get("use"):
                    entries[i - 1]["use"] = group["use"]
    return {"invalid": invalid, "observations": entries, "contexts": {}}


def for_section(routes: dict, tallies: list, key: str, own: set, shown: frozenset) -> list:
    """Include every observation previously in scope plus those explicitly assigned. Do not fetch extra pages."""
    context, selected = [], []
    for entry, t in zip(routes["observations"], tallies, strict=True):
        targets = [nr for nr in entry["posts"] if nr in own]
        visible = any(r[:2] in shown for r in citations(t))
        if visible:
            context.append(entry["index"])
        if visible or targets:
            selected.append({**t, "index": entry["index"], "targets": targets})
    # Each worker owns a distinct section. The audit reads these only after all sections have returned.
    routes["contexts"][key] = set(context)
    return selected


def audit(routes: dict, tallies: list, delivered: list) -> dict:
    """Compare exact observations, including sources. Never pair two identical observations by guesswork."""
    counts = Counter(map(tally_key, tallies))
    uses = defaultdict(list)
    for t in delivered:
        if t["posts"] and t["what"].strip() and t["n"] is not None and (t.get("src") or t["refs"]):
            uses[tally_key(t)].append(t["posts"])
    records = []
    for entry, t in zip(routes["observations"], tallies, strict=True):
        identity = tally_key(t)
        matches = uses[identity]
        targets, status = entry["posts"], entry["status"]
        if not (t.get("src") or t["refs"]):
            status = "unsourced"
        elif t["n"] is None:
            status = "unknown"
        elif counts[identity] > 1 or len(matches) > 1:
            status = "ambiguous"
        elif matches and status != "invalid":
            if not targets and not entry["why"]:
                status = "contextual"
            else:
                status = "matched" if set(matches[0]) == set(targets) else "conflict"
        context = sorted(k for k, seen in routes["contexts"].items() if entry["index"] in seen)
        records.append({**entry, "context": context, "delivered": [n for m in matches for n in m], "status": status})
    return {"invalid": routes["invalid"], "observations": records}
