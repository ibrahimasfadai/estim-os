"""How many of a post's things the drawings print, and where. No model is asked. A lamp list names a lamp by the label
that the plans print at each one, A1p or S4. The reading writes that label in a purchase row or in a post, and code
looks up the same text among the printed labels (intake.labels). The count is a table of its own beside the posts. It
changes no post and no hour: the estimator sees it with a ring on each thing, and decides."""
from bisect import bisect_left
from collections import defaultdict

from pipeline.intake import LABEL, LEGEND_TEXT

TABLE = "drawing-counts"
AGREE, MOST = 0.05, 1.5     # see table: when the button takes the drawings' number
RING = 14     # points: the least a ring measures
REACH = 12     # heights of a text: how far the next text of its row and the other rows of its table may be


def table(bundle: dict, data: dict, index: dict, overlap: dict, lines: dict, scope: dict) -> dict | None:
    """A row for each label of a post, with a source for each sheet that holds a ring for each place it is printed.

    A post in pieces has the labels of its purchase rows. A row's label is its code or, when that is no printed label,
    as a product code, what its quotes name: those that the post's own text names too, if any. A row that several posts
    share gives a label only to those whose text names it. A post whose rows give no label has those of its name. A
    label found in one of these places is not taken from a later one: a frame quotes the lamp that another post buys.
    A post with rows also has the labels its own text names that have no row and no other post: a lamp the client
    supplies is mounted but not bought. A post has no rows here when another post has one of its labels, for then
    nothing says which lamp is whose, or when the drawings print fewer than it says: a drawing can show one flat of
    many.

    The rows are marked R, and the app's button takes their number, when the reading's own list of the post's things
    bears it out: its pieces are within AGREE of what the drawings print for the same labels, and at most MOST times the
    post's number, for a bathroom with three lamps is counted in bathrooms. They are marked A otherwise. They are also
    marked A where only the post's name gives the labels, and where a quote names several and the post's text none of
    them: one can be there to compare with. So they are where the post's number already is what the drawings print for
    its list: a label that only the text names can be there to say that the lamp is not in the post.

    A sheet that the plan gave the post's section and whose print is no text gives a row without a label or a ring."""
    pages = {(f["id"], p["p"]): p for f in data["files"] for p in f["pages"] if not p.get("duplicate_of")}
    printed: dict[str, dict] = defaultdict(dict)
    for (d, p), page in pages.items():
        if found := index.get(d, {}).get(str(p)):
            shared = overlap.get(d, {}).get(str(p), {}).get("at", {})     # an earlier sheet of the floor counts these
            for label, boxes in places(found, shared, lines[d][p - 1], page).items():
                printed[label][d, p] = boxes
    means = {v: {v} for v in printed}
    for v in printed:
        if v[-1].isalpha() and v[-2].isdigit() and v[:-1] not in printed:     # A2 for A2p, A2v and A2s
            means.setdefault(v[:-1], set()).add(v)

    posts = {p["nr"]: p for p in bundle["posts"]}

    def told(*texts):
        return {v for text in texts for word in (text or "").split() for v in named(word.strip(",.:;()"), means)}

    said = {nr: told(p["name"], p.get("basis"), p.get("note")) for nr, p in posts.items()}
    listed, holders = defaultdict(list), defaultdict(set)

    def give(nr, labels, row):
        for v in labels:
            holders[v].add(nr)
        if labels and row["unit"] == "st":
            listed[nr].append((labels, row["q"] or 0))

    uncoded = []
    for row in bundle["products"]:
        labels = named(row.get("code") or "", means)
        for nr in posts.keys() & row["posts"]:
            if own := labels if len(row["posts"]) == 1 else labels & said[nr]:
                give(nr, own, row)
            else:
                uncoded.append((row, nr))
    coded, unsure = set(holders), set()
    for row, nr in uncoded:
        quotes = [told(ref.get("q")) for ref in row["refs"]]
        labels = set().union(*quotes)
        if len(row["posts"]) > 1 or labels & said[nr]:
            labels &= said[nr]
        elif any(len(quote) > 1 for quote in quotes):
            unsure.add(nr)
        give(nr, labels - coded, row)
    titled = {nr: told(posts[nr]["name"]) - holders.keys()
              for row, nr in uncoded if row["unit"] == "st" and nr not in listed}
    for nr, labels in titled.items():
        unsure.add(nr)
        give(nr, labels, posts[nr])
    rows = []
    for nr, post in posts.items():
        bought = {v for own, _ in listed[nr] for v in own}
        if not bought or post["unit"] != "st" or post["q"] is None or any(len(holders[v]) > 1 for v in bought):
            continue
        only = {v for v in said[nr] if v not in holders and sum(v in x for x in said.values()) == 1}
        many = {v for own, q in listed[nr] if q > len(own) for v in own}
        sheets = {}
        for v in sorted(bought | only):
            at = sorted(printed[v].items())
            # one of each on several sheets, and no more bought: board C7 on the plan and on the boards' diagram
            sheets[v] = at if v in many or any(len(boxes) > 1 for _, boxes in at) else at[:1]
        n = {v: sum(len(boxes) for _, boxes in at) for v, at in sheets.items()}
        if sum(n.values()) < post["q"]:
            continue
        pieces, drawn = sum(q for _, q in listed[nr]), sum(n[v] for v in bought)
        agree = (nr not in unsure and abs(drawn - pieces) <= AGREE * pieces and pieces <= MOST * post["q"]
                 and (drawn != post["q"] or drawn == sum(n.values())))
        rows += [{"cells": {"what": v, "n": n[v]}, "lvl": "R" if agree else "A", "posts": [nr],
                  "refs": [{"d": d, "p": p, "r": [ring(box, pages[d, p]) for box in boxes]}
                           for (d, p), boxes in at]} for v, at in sheets.items()]
        counted = {place for at in sheets.values() for place, _ in at}
        rows += [{"cells": {}, "posts": [nr], "refs": [{"d": s["d"], "p": p}]}
                 for s in scope.get(post["sec"], ()) for p in s["p"]
                 if (page := pages.get((s["d"], p), {})).get("drawing") and page.get("ocr")
                 and (s["d"], p) not in counted]
    return {"id": TABLE, "title": "Räknat ur ritning", "rows": [{"id": str(i), **r} for i, r in enumerate(rows, 1)],
            "cols": [{"k": "what", "label": "Vad"}, {"k": "n", "label": "Antal", "num": True}]} if rows else None


def named(word: str, means: dict[str, set[str]]) -> set[str]:
    """The printed labels of a word: its own, or those of A2p, A2v and A2s for "A2p/v/s" as a lamp list writes them. For
    two lamps, "A2p/A3p" or "A2/3", none when one of them is not printed."""
    if word in means:
        return means[word]
    head, *rest = word.split("/")
    parts = [means.get(head, set())]
    for w in rest:
        labels = means.get(w if len(w) > 2 else head[:-len(w)] + w, set())
        if w.isalpha() and len(w) <= 2:     # a kind of the same lamp, which need not be drawn
            parts[0] = parts[0] | labels
        else:
            parts.append(labels)
    return set().union(*parts) if all(parts) else set()


def places(found: dict, shared: dict, pieces: list, page: dict) -> dict[str, list[tuple]]:
    """The box, in points, of each label of the sheet's index that stands at a thing: not one that begins a row of a
    table or a legend, nor a size, a rating or a room, which begin with a digit, as 600x600, 16A and 101B. The index
    holds a label's corner alone, so its box is that of the nearest such word. A program can print a row of labels as
    one text, whose box is then shared out by its letters; turned text runs from the bottom of its box."""
    wide, high = page["w"] / 100, page["h"] / 100
    texts = sorted((x * wide, y * high, w * wide, h * high, text.strip()) for x, y, w, h, text in pieces)
    words = defaultdict(list)
    for x, y, w, h, text in texts:
        end = 0
        for word in text.split():
            start = text.index(word, end)
            end = start + len(word)
            a, b = start / len(text), end / len(text)
            if word in found:
                words[word].append((x + a * w, y, (b - a) * w, h) if w >= h else (x, y + (1 - b) * h, w, (b - a) * h))
    out = {}
    for label, corners in found.items():
        boxes = []
        for x, y in (at for at in corners if at not in shared.get(label, ())):
            at = x * wide, y * high
            near = min(words[label], key=lambda b, at=at: abs(b[0] - at[0]) + abs(b[1] - at[1]), default=(*at, 0, 0))
            boxes.append(near if abs(near[0] - at[0]) + abs(near[1] - at[1]) < RING else (*at, 0, 0))
        if label[0].isalpha() and (boxes := [box for box in boxes if not tabled(box, texts)]):
            out[label] = boxes
    return out


def tabled(box: tuple, texts: list) -> bool:
    """Whether a label begins a row of a table or a legend on the sheet, where nothing is drawn. Layout alone decides:
    other texts stand under each other with it, and what follows each on its line does too. Three labels are enough,
    or two texts that a long one follows, as an article number."""
    x, y, w, h = box

    def between(x0, x1):
        return texts[bisect_left(texts, (x0,)):bisect_left(texts, (x1,))]

    def after(x, y, w, h, *_):
        return next((t for t in between(x + w, x + w + REACH * h) if abs(t[1] + t[3] / 2 - y - h / 2) < h / 2), None)

    def long(text):
        return len(text) >= LEGEND_TEXT and not LABEL.match(text)

    if w < h or not (own := after(*box)):
        return False
    column = [(t[4], a[4]) for t in between(x - h / 2, x + h / 2)
              if abs(t[1] - y) <= REACH * h and (a := after(*t)) and abs(a[0] - own[0]) <= h / 2]
    labels = {text for text, _ in column if LABEL.match(text)}
    told = {text for text, told in column if long(told) and (text in labels or long(text))}
    return len(labels) >= 3 or (long(own[4]) and len(told) >= 2)


def ring(box: tuple, page: dict) -> list[float]:
    """A round box about a label, in percent of the page."""
    x, y, w, h = box
    side = max(RING, 1.5 * w, 1.5 * h)
    wide, high = page["w"] / 100, page["h"] / 100
    return [round(v, 3) for v in ((x + (w - side) / 2) / wide, (y + (h - side) / 2) / high, side / wide, side / high)]
