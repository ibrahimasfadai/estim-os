"""Advice for the frame. The reader keeps the rows, sources and raw replies.

Each possible duplicate is a separate question, even when two pairs share a
row. Neither an embedding nor a probability assigns work to a post.
"""
import json
import math
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import CancelledError, Future, ThreadPoolExecutor
from heapq import heappush, heappushpop
from itertools import batched, combinations
from threading import Event, Lock
from unicodedata import normalize

Ask = Callable[[str, str, dict], dict]
Pair = tuple[str, str]
Evidence = tuple[str, str, str]
EMBED = "gemini-embedding-2"
DECIDE = "gemini-decision-2"
MAX_EMBED_BYTES = 8192  # the gateway's UTF-8 limit for the input text
MAX_QUESTIONS = 256
MAX_BYTES = 128 * 1024  # the whole JSON request, including escaped quotes and the questions


def _ids(rows: list[dict]) -> list[str]:
    ids = [row.get("id", "") for row in rows]
    if not all(isinstance(k, str) and k.startswith("K") and k[1:].isdecimal() for k in ids) \
            or len(set(ids)) != len(ids):
        raise ValueError("invalid or repeated demand ID")
    return ids


def _evidence(row: dict) -> Evidence:
    """Keep the original category and sources even if the caller later mutates the row to assign its ID."""
    text = row.get("text")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("missing demand text")
    if len(text.encode()) > MAX_EMBED_BYTES:
        raise ValueError("demand exceeds the embedding input limit")
    return text, row["cat"], json.dumps(row["refs"], sort_keys=True)


def _embedding(reply: dict, step: str) -> list[float]:
    vector = reply.get("vector") if isinstance(reply, dict) else None
    if not isinstance(vector, list) or not all(type(v) in (float, int) for v in vector):
        raise ValueError(f"{step}: invalid embedding")
    length = math.hypot(*vector)
    if not length or not math.isfinite(length):
        raise ValueError(f"{step}: invalid embedding length")
    return [v / length for v in vector]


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


def _probabilities(reply: dict, step: str, questions: dict) -> dict[str, float]:
    values = reply.get("probabilities") if isinstance(reply, dict) else None
    if not isinstance(values, dict) or values.keys() != questions.keys():
        raise ValueError(f"{step}: decision IDs do not match the questions")
    if not all(type(p) in (float, int) and 0 <= p <= 1 for p in values.values()):
        raise ValueError(f"{step}: invalid probability")
    return {key: values[key] for key in questions}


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


class Advisor:
    """Submit checked, unnumbered groups during extraction. Finish with the
    numbered rows in group order. Always close if extraction is interrupted."""

    def __init__(self, ask: Ask):
        self._ask = ask
        self._pool = ThreadPoolExecutor(max_workers=8)
        self._stop = Event()
        self._lock = Lock()
        self._next = 1
        self._pending: dict[int, list[Evidence]] = {}
        self._submitted: list[Evidence] = []
        self._dimension: int | None = None
        self._vectors: dict[str, Future] = {}

    def _request(self, step: str, model: str, body: dict):
        # A refusal or bad reply ends the run. Queued work must not keep
        # calling the gateway while the reader waits for the failing future.
        if self._stop.is_set():
            return None
        try:
            reply = self._ask(step, model, body)
            if model == EMBED:
                vector = _embedding(reply, step)
                with self._lock:
                    if self._dimension is None:
                        self._dimension = len(vector)
                    elif self._dimension != len(vector):
                        raise ValueError("inconsistent embedding dimensions")
                return vector
            return _probabilities(reply, step, body["questions"])
        except BaseException:
            self._stop.set()
            raise

    def submit(self, index: int, rows: list[dict]) -> None:
        """Only number embeddings through the last contiguous group. Even
        repeated texts then have the same step on replay in a different order."""
        with self._lock:
            if type(index) is not int or index < self._next or index in self._pending:
                raise ValueError("invalid or repeated group index")
            self._pending[index] = [_evidence(row) for row in rows]
            while self._next in self._pending:
                for evidence in self._pending.pop(self._next):
                    self._submitted.append(evidence)
                    text = evidence[0]
                    if text not in self._vectors:
                        step = f"embed-{len(self._vectors) + 1:04d}"
                        self._vectors[text] = self._pool.submit(self._request, step, EMBED, {"text": text})
                self._next += 1

    def _questions(self, kind: str, context: dict, groups: Iterable[tuple[str, ...]]) -> list[Future]:
        return [self._pool.submit(self._request, f"decision-{kind}-{n:03d}", DECIDE, body)
                for n, body in enumerate(_bodies(context, groups), 1)]

    def finish(self, rows: list[dict]) -> dict:
        """Check each price and candidate pair against the numbered list."""
        try:
            ids = _ids(rows)
            if self._next == 1 and not self._pending:
                self.submit(1, rows)
            if self._pending or self._submitted != [_evidence(row) for row in rows]:
                raise ValueError("numbered rows do not match submitted groups")

            vectors = {text: job.result() for text, job in self._vectors.items()}
            if self._stop.is_set():
                raise CancelledError()
            ordered = [vectors[r["text"]] for r in rows]
            scores = ((i, j, math.sumprod(ordered[i], ordered[j])) for i, j in combinations(range(len(ids)), 2))
            return self._decide(rows, ids, scores)
        finally:
            self.close()

    def _decide(self, rows: list[dict], ids: list[str], similarities: Iterable[tuple[int, int, float]]) -> dict:
        # Keep the extraction category out of the independent price judgement.
        context = {r["id"]: {"text": r["text"], "refs": r["refs"]} for r in rows}
        jobs = self._questions("price", context, ((key,) for key in ids))
        near = _neighbours(ids, similarities)
        shared = _sources(rows)
        pairs = _pairs(ids, near, shared)
        jobs += self._questions("pair", context, pairs)
        replies = [job.result() for job in jobs]
        if self._stop.is_set():
            raise CancelledError()
        scores = {key: p for reply in replies for key, p in reply.items()}
        return _advice(rows, pairs, shared, len(near), scores)

    def close(self) -> None:
        self._stop.set()
        self._pool.shutdown(wait=True, cancel_futures=True)


def advise(rows: list[dict], ask: Ask) -> dict:
    """One-shot alternative when the full numbered list is already available."""
    return Advisor(ask).finish(rows)


def _fast_ids(rows: list[dict]) -> list[str]:
    ids = _ids(rows)
    for row in rows:
        _evidence(row)
    return ids


def fast_pairs(rows: list[dict]) -> list[Pair]:
    """Local candidates and all shared occurrences, sorted in numbered row order."""
    ids = _fast_ids(rows)
    return _pairs(ids, _neighbours(ids, _local_scores(rows)), _sources(rows))


def advise_fast(rows: list[dict], ask: Ask) -> dict:
    """Retrieve candidates locally and ask Decision 2 about every price and pair."""
    ids = _fast_ids(rows)
    advisor = Advisor(ask)
    try:
        return advisor._decide(rows, ids, _local_scores(rows))
    finally:
        advisor.close()
