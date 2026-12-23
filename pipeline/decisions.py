"""Advice for the frame. The reader keeps the rows, sources and raw replies.

Each possible duplicate is a separate question, even when two pairs share a
row. No probability assigns work to a post.
"""
import json
import math
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from heapq import heappush, heappushpop
from itertools import batched
from unicodedata import normalize

Ask = Callable[[str, str, dict], dict]
Pair = tuple[str, str]
DECIDE = "gemini-decision-2"
MAX_TEXT = 8192  # bytes of one requirement's text
MAX_QUESTIONS = 256
MAX_BYTES = 128 * 1024  # the whole JSON request, including escaped quotes and the questions


def _neighbours(ids: list[str], scores: Iterable[tuple[int, int, float]]) -> set[Pair]:
    """Cosine on unit vectors. Compute a dot product once and keep just three
    scores per row. On ties prefer the earlier row in the numbered list."""
    best: list[list[tuple[float, int]]] = [[] for _ in ids]
    for i, j, score in scores:
        for a, b in ((i, j), (j, i)):
            push = heappush if len(best[a]) < 3 else heappushpop
            push(best[a], (score, -b))
    return {(ids[min(i, -neg)], ids[max(i, -neg)]) for i, group in enumerate(best) for _, neg in group}


def _trigrams(text: str) -> Counter[str]:
    # Keep Swedish letters, numbers and punctuation. Boundary spaces also
    # give a one-character demand a feature of its own.
    padded = " " + " ".join(normalize("NFC", text.casefold()).split()) + " "
    return Counter(padded[i:i + 3] for i in range(len(padded) - 2))


def _local_scores(rows: list[dict]) -> Iterator[tuple[int, int, float]]:
    """Cosines of sparse TF-IDF vectors. Each posting holds a previous row
    and its unit-vector component. Only matching trigrams require multiplies."""
    counts = [_trigrams(row["text"]) for row in rows]
    frequency = Counter(gram for row in counts for gram in row)
    idf = {gram: 1 + math.log((1 + len(rows)) / (1 + n)) for gram, n in frequency.items()}
    postings: dict[str, list[tuple[int, float]]] = defaultdict(list)
    for i, terms in enumerate(counts):
        weights = {gram: (1 + math.log(n)) * idf[gram] for gram, n in terms.items()}
        length = math.hypot(*weights.values())
        scores = [0.0] * i
        for gram, weight in weights.items():
            component = weight / length
            matches = postings[gram]
            for j, other in matches:
                scores[j] += component * other
            matches.append((i, component))
        for j, score in enumerate(scores):
            yield j, i, score


def _sources(rows: list[dict]) -> set[Pair]:
    """A checked occurrence can support several distinct obligations. Send
    each pair for judgement, including matches outside the nearest three."""
    citing: dict[tuple, set[str]] = defaultdict(set)
    pairs = set()
    for row in rows:
        key = row["id"]
        for ref in row["refs"]:
            if not ref.get("q"):
                continue
            source = (ref["d"], ref["p"], ref.get("line"), ref.get("endLine"), ref["q"])
            pairs.update((other, key) for other in citing[source] if other != key)
            citing[source].add(key)
    return pairs


def _pairs(ids: list[str], near: set[Pair], shared: set[Pair]) -> list[Pair]:
    order = {key: i for i, key in enumerate(ids)}
    return sorted(near | shared, key=lambda pair: (order[pair[0]], order[pair[1]]))


def _question(keys: tuple[str, ...]) -> str:
    if len(keys) == 1:
        return f"Medför {keys[0]} arbete eller material som elentreprenören ska prissätta?"
    a, b = keys
    return (f"Gäller {a} och {b} samma åtagande med samma omfattning, plats, mängd, enhet, "
            "ansvar och typ av insats (arbete eller leverans)?")


def _bodies(context: dict, questions: Iterable[tuple[str, ...]]) -> Iterator[dict]:
    """Include the evidence for each named row once per request. Split a
    large request without cutting an individual demand or its sources."""
    def fit(group: tuple[tuple[str, ...], ...]) -> Iterator[dict]:
        shared = {key: context[key] for keys in group for key in keys}
        body = {"text": json.dumps(shared, ensure_ascii=False, separators=(",", ":")),
                "questions": {"_".join(keys): _question(keys) for keys in group}}
        if len(json.dumps(body).encode()) <= MAX_BYTES:
            yield body
        elif len(group) == 1:
            raise ValueError("one decision question and its evidence exceed the input limit")
        else:
            middle = len(group) // 2
            yield from fit(group[:middle])
            yield from fit(group[middle:])

    for group in batched(questions, MAX_QUESTIONS):
        yield from fit(group)


def _advice(rows: list[dict], pairs: list[Pair], shared: set[Pair], neighbours: int, scores: dict) -> dict:
    """The midpoint only flags things to review. A low score never removes
    a row or a source match. The caller has all unrounded decisions."""
    price = {row["id"]: round(scores[row["id"]], 3) for row in rows}
    review = []
    for row in rows:
        p = price[row["id"]]
        priced = row["cat"] in ("arbete", "material")
        if p == 0.5 or (p > 0.5) != priced:
            review.append(row["id"])
    return {
        "priceProbability": price,
        "priceReview": review,
        "possibleDuplicates": [[a, b, round(p, 3)] for a, b in pairs if (p := scores[f"{a}_{b}"]) >= 0.5],
        "sharedSource": [[a, b] for a, b in pairs if (a, b) in shared],
        "neighbourPairs": neighbours,
        "pairsChecked": len(pairs),
    }


def advise(rows: list[dict], ask: Ask) -> dict:
    """Ask Decision 2 about the price of each numbered row and about each candidate pair, found locally."""
    pool = ThreadPoolExecutor(8)

    def questions(kind: str, groups: Iterable[tuple[str, ...]]) -> list:
        return [pool.submit(ask, f"decision-{kind}-{n:03d}", DECIDE, body)
                for n, body in enumerate(_bodies(context, groups), 1)]

    try:
        # Keep the extraction category out of the independent price judgement.
        context = {r["id"]: {"text": r["text"], "refs": r["refs"]} for r in rows}
        jobs = questions("price", ((key,) for key in context))
        near, shared = _neighbours(list(context), _local_scores(rows)), _sources(rows)
        pairs = _pairs(list(context), near, shared)
        jobs += questions("pair", pairs)
        scores = {key: p for job in jobs for key, p in job.result()["probabilities"].items()}
        return _advice(rows, pairs, shared, len(near), scores)
    finally:
        pool.shutdown(cancel_futures=True)
