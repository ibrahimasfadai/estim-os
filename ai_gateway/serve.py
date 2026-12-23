"""The AI gateway: every paid model request passes through Gateway.ask (ai_gateway/README.md), which api/private.py
calls for one step of an attempt it has verified. Before it sends a request to Vertex AI as the service's own identity,
it holds room against the day, the month and the total. After the answer it counts the real cost from usage and the
price table. Limits and costs are US dollars, as Google prices the models, so no exchange rate comes into a count. A
request whose worst cost does not fit beside what is spent, or that comes while the gateway is paused, answers 429 with
the reason, one of WHY, in X-Estim-Admission. A request that fits once the requests under way are answered answers 429
with BUSY and Retry-After.

The counts live in Firestore. A request holds room only on counts it has just read, in a commit that Firestore refuses
when another commit changed them since, so two requests side by side cannot both pass a limit, and a request told to
wait or refused writes nothing. A hold as old as the longest a request can take has no request left: the next request
counts it as spent at its worst case. The AI gateway keeps counts and one line per request, never a request body or an
answer.

A request of any other shape than the one pipeline/read.py sends is refused with 400 before anything is held, counted
or asked."""
import json
import math
import re
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from http.client import HTTPException
from pathlib import Path
from typing import Any, Protocol
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
ZONE = ZoneInfo("Europe/Stockholm")     # the day and the month the limits count are the owner's
MAX_OUT = 131072                        # the most answer tokens a request may name: the reader's (pipeline/read.py)
CONTEXT = 1_048_576                     # full input window, including schema and media, for all writing models here
SEGMENT = {"gemini-4-carbon": 32768, "gemini-4-neon": 65536, "gemini-4-hydrogen": 65536}  # non-streaming
DECISION = "gemini-decision-2"
EMBEDDING = "gemini-embedding-2"
INPUT_LIMIT = {DECISION: 262_144, EMBEDDING: 8192}
VECTOR_SIZE = 3072                      # default dimensionality of Gemini Embedding 2
MANAGED = "managed-reading-v1"
TOTAL = f"experiments/{MANAGED}"        # the count across all runs and dates
UNITS = 10**10                         # exact integer increments, down to $0.0001 per million tokens
ASKED = 4 * 2 ** 20                     # bytes a model request may carry: over ten times the largest of the 485
                                        # requests the reader had sent by 15 Dec 2026 (377 kB)
ANSWER = 16 * 2 ** 20                   # bytes a reply of Google's may carry
WAIT = 30                               # seconds a request that fits waits while requests under way hold the rest
LAPSE = 1800                            # seconds from a request's start after which its hold lapses: Cloud Run has
                                        # ended the request by then (deploy/managed/infra/services.tf)
RACES = 100                             # tries to hold: a try fails only when another request's hold or count is
                                        # written between this one's read and its write, two at most per request
                                        # side by side; of sixteen at once on the Firestore emulator, 28 at most failed
CONFLICT = ("ALREADY_EXISTS", "FAILED_PRECONDITION", "NOT_FOUND", "ABORTED")    # a commit's precondition failed
CONTROL = "gateway/control"
WHY = ("paused", "experiment", "day", "month")    # what stops a request; experiment is the total
BUSY = ("Requests under way hold what is left of the limit. This request fits once they are answered: try it again "
        "after the seconds in Retry-After.")
NEEDS = ("DAY_LIMIT_USD", "MONTH_LIMIT_USD", "GOOGLE_CLOUD_PROJECT", "FIRESTORE_DATABASE", "FILES_BUCKET")

Reply = tuple[int, dict[str, str], bytes]
Snapshot = tuple[dict, dict]            # period fields and Firestore precondition


def http(method: str, url: str, body: bytes | None = None, headers: Mapping[str, str] | None = None,
         timeout: float = 30) -> tuple[int, str, bytes]:
    """One request; an HTTP error is an answer like any other. Status, content type and body."""
    def read(response):
        raw = response.read(ANSWER + 1)
        if len(raw) > ANSWER:
            raise OSError("oversize service reply")
        return raw

    req = urllib.request.Request(url, data=body, method=method, headers=dict(headers or {}))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.headers.get("Content-Type", ""), read(r)
    except urllib.error.HTTPError as e:
        with e:
            return e.code, e.headers.get("Content-Type", ""), read(e)


def price(rows: list[dict], model: str, today: str) -> dict | None:
    """The model's price row in force today: USD per million tokens of input, cached input and output."""
    rows = [r for r in rows if r["model"] == model and r["starts_on"] <= today]
    return max(rows, key=lambda r: r["starts_on"]) if rows else None


def reservation(p: dict, prompt: int, maximum: int) -> float:
    """Most one invocation can cost. For Gemini 4 every output token displaces at most one input token.
    Output costs more, so fill the non-streamed segment first, then the rest of the window with uncached input.
    Other models have separate limits."""
    rate = p.get("cache_write", p["input"])
    if segment := SEGMENT.get(p["model"]):
        maximum = min(maximum, segment)
        prompt = min(prompt, CONTEXT - maximum)
    if p["cached_input"] > rate or (maximum and rate > p["output"]):
        raise ValueError("Price order no longer supports the reservation bound")
    return round((prompt * rate + maximum * p["output"]) * (UNITS // 1_000_000)) / UNITS


def cost(p: dict, usage: dict) -> tuple[dict[str, int], float]:
    """Tokens by kind and their cost in USD: input and cached input each at its own price, the answer and the thinking
    at the output price."""
    prompt, cached = int(usage.get("promptTokenCount") or 0), int(usage.get("cachedContentTokenCount") or 0)
    answer, thinking = int(usage.get("candidatesTokenCount") or 0), int(usage.get("thoughtsTokenCount") or 0)
    rate = p.get("cache_write", p["input"])  # upper bound where the bill doesn't distinguish cache writes
    usd = ((prompt - cached) * rate + cached * p["cached_input"] + (answer + thinking) * p["output"]) / 1e6
    return {"input": prompt - cached, "cached": cached, "answer": answer, "thinking": thinking}, usd


def balance(fields: dict, held: float, spent: float) -> dict:
    """Keep the original writers' USD fields. Checkpoint spend and reservations separately in exact units."""
    remaining = round(fields["held_usd"] * UNITS) + round(held * UNITS)
    if remaining < 0:
        raise StoreError("Period no longer covers its reservation")
    paid = round(fields["spent_usd"] * UNITS) + round(spent * UNITS)
    return {"held_usd": remaining / UNITS, "spent_usd": paid / UNITS,
            "spent_floor_units": paid, "booked_units": paid + remaining}


def mirror(spent: int, held: int) -> dict:
    """The copy of the total's counts in gateway/control."""
    return {"managed_started": True, "managed_spent": spent, "managed_held": held}


def encode(v) -> dict:
    if isinstance(v, bool):
        return {"booleanValue": v}
    if isinstance(v, int):
        return {"integerValue": str(v)}
    if isinstance(v, float):
        return {"doubleValue": v}
    return {"stringValue": str(v)}


def decode(v: dict):
    kind, x = next(iter(v.items()))
    return int(x) if kind == "integerValue" else x


class StoreError(Exception):
    pass


class Store:
    """Firestore over its REST API, as the service's identity."""

    def __init__(self, host: str, project: str, database: str, token: Callable[[], str]):
        self.root = f"projects/{project}/databases/{database}/documents"
        self.url, self.token = f"{host}/v1/{self.root}", token

    def call(self, method: str, path: str, body: dict | None = None) -> tuple[int, Any]:
        status, _, data = http(method, self.url + path, None if body is None else json.dumps(body).encode(),
                               {"Authorization": f"Bearer {self.token()}", "Content-Type": "application/json"})
        return status, json.loads(data or b"null")

    def ok(self, method: str, path: str, body: dict | None = None) -> Any:
        status, data = self.call(method, path, body)
        if status != 200:
            raise StoreError(f"Firestore answered {status}: {data}")
        return data

    def read(self, doc: str) -> dict:
        return self.snapshot(doc)[0]

    def snapshot(self, doc: str) -> tuple[dict, dict]:
        """The document's fields, and the precondition under which a write to it holds only while no commit has changed
        it since."""
        status, data = self.call("GET", f"/{doc}")
        if status == 404:
            return {}, {"exists": False}
        if status != 200 or not isinstance(data, dict):
            raise StoreError(f"Firestore answered {status}: {data}")
        return {k: decode(v) for k, v in data.get("fields", {}).items()}, {"updateTime": data["updateTime"]}

    def write(self, doc: str, fields: dict) -> dict:
        return {"update": {"name": f"{self.root}/{doc}", "fields": {k: encode(v) for k, v in fields.items()}}}

    def budget(self, gate: Snapshot | None = None) -> tuple[int, int, dict, dict]:
        """Validate the total's counts against the independent copy in control. A commit between the two
        reads can look like damage. Each write requires both versions to still hold."""
        control, version = gate or self.snapshot(CONTROL)
        for _ in range(RACES):
            doc, unchanged = self.snapshot(TOTAL)
            if unchanged == {"exists": False} and not control.keys() & {"managed_started", "managed_spent",
                                                                        "managed_held"}:
                return 0, 0, unchanged, version
            if doc.keys() != {"spent", "held"} or not all(type(n) is int and n >= 0 for n in doc.values()):
                raise StoreError("Invalid budget counts")
            spent, held = doc["spent"], doc["held"]
            if (control.get("managed_started") is True
                    and type(control.get("managed_spent")) is int and control["managed_spent"] == spent
                    and type(control.get("managed_held")) is int and control["managed_held"] == held):
                return spent, held, unchanged, version
            control, current = self.snapshot(CONTROL)
            if current == version:
                raise StoreError("Inconsistent budget counts")
            version = current
        raise StoreError("Budget counts changed repeatedly")

    def outstanding(self, doc: str) -> int:
        """Check the live USD holds only when an older writer changed the reserved balance."""
        active = 0
        for _, hold in self.query("holds", "GREATER_THAN_OR_EQUAL", ""):
            if doc not in (hold.get("day"), hold.get("month")) or ("kr" in hold and "usd" not in hold):
                continue
            if not number(hold.get("usd")) or hold["usd"] <= 0:
                raise StoreError("Invalid outstanding reservation")
            active += round(hold["usd"] * UNITS)
        return active

    def period(self, doc: str, minimum: float | None = None) -> Snapshot:
        """Older writers increment USD but never lower spend. A change in held dollars since our last
        checkpoint is legitimate only if the surviving reservations agree with it."""
        for _ in range(RACES):
            fields, version = self.snapshot(doc)
            spent, held = fields.get("spent_usd", 0), fields.get("held_usd", 0)
            guarded = minimum is not None or "booked_units" in fields or "spent_floor_units" in fields
            if (not number(spent) or spent < 0 or not number(held) or held < -1e-9
                    or (guarded and not {"spent_usd", "held_usd", "booked_units"} <= fields.keys())):
                raise StoreError("Invalid day or month counts")
            paid, reserved = round(spent * UNITS), round(max(0, held) * UNITS)
            booked = fields.get("booked_units", 0)
            # The first guarded format recorded only the total. Preserve its lower bound on migration.
            floor = fields.get("spent_floor_units", 0)
            if (type(booked) is not int or type(floor) is not int or not 0 <= floor <= booked
                    or paid < floor or paid < round((minimum or 0) * UNITS)
                    or ("spent_floor_units" not in fields and paid + reserved < booked)):
                raise StoreError("Inconsistent day or month counts")
            if "spent_floor_units" in fields and reserved != booked - floor and self.outstanding(doc) != reserved:
                # The period and its holds change together. If another writer won between reads, try again.
                if self.snapshot(doc)[1] != version:
                    continue
                raise StoreError("Inconsistent outstanding reservations")
            return fields | {"spent_usd": spent, "held_usd": max(0, held)}, version
        raise StoreError("Period changed repeatedly")

    def replace(self, doc: str, amounts: dict, version: dict) -> dict:
        """Set validated balances together, preserving other fields. Never increment missing data."""
        return self.write(doc, amounts) | {"updateMask": {"fieldPaths": list(amounts)}, "currentDocument": version}

    def bump(self, doc: str, amounts: dict[str, float], unchanged: dict | None = None) -> dict:
        """A write that adds each amount to its field, creating what is missing; with `unchanged` from snapshot, it
        holds only while the document is as read."""
        return ({"update": {"name": f"{self.root}/{doc}", "fields": {}}, "updateMask": {"fieldPaths": []},
                 "updateTransforms": [{"fieldPath": f, "increment": encode(n)}
                                      for f, n in amounts.items()]}
                | ({"currentDocument": unchanged} if unchanged else {}))

    def remove(self, doc: str) -> dict:
        """A write that deletes doc and holds only while doc is there: of all who remove one doc, one does."""
        return {"delete": f"{self.root}/{doc}", "currentDocument": {"exists": True}}

    def commit(self, writes: list[dict]) -> list[dict] | None:
        """Applies the writes together or not at all. The WriteResults, including each updateTime, or None when a
        precondition failed: another commit changed what this one holds on."""
        status, data = self.call("POST", ":commit", {"writes": writes})
        if status == 200:
            return data["writeResults"]
        if isinstance(data, dict) and (data.get("error") or {}).get("status") in CONFLICT:
            return None
        raise StoreError(f"Firestore answered {status}: {data}")

    def put(self, doc: str, fields: dict) -> None:
        """Sets these fields and keeps the document's others."""
        self.ok("POST", ":commit", {"writes": [self.write(doc, fields) | {"updateMask": {"fieldPaths": list(fields)}}]})

    def query(self, collection: str, op: str, at: str) -> list[tuple[str, dict]]:
        """The documents of collection whose field at compares to `at` by op, GREATER_THAN_OR_EQUAL or
        LESS_THAN_OR_EQUAL: each one's id and fields."""
        q = {"structuredQuery": {"from": [{"collectionId": collection}], "where": {"fieldFilter": {
            "field": {"fieldPath": "at"}, "op": op, "value": {"stringValue": at}}}}}
        return [(r["document"]["name"].rsplit("/", 1)[1],
                 {k: decode(v) for k, v in r["document"].get("fields", {}).items()})
                for r in self.ok("POST", ":runQuery", q) if "document" in r]


class Bucket:
    """The staging bucket, in Cloud Storage over its JSON API as the service's identity (api/staging.py)."""

    def __init__(self, host: str, name: str, token: Callable[[], str]):
        self.name, self.token = name, token
        self.objects, self.upload = f"{host}/storage/v1/b/{name}/o", f"{host}/upload/storage/v1/b/{name}/o"

    def call(self, method: str, url: str, body: bytes | None = None, ok: tuple = (200,),
             *, content_type="application/octet-stream", timeout: float) -> tuple[int, bytes]:
        headers = {"Authorization": f"Bearer {self.token()}", "Content-Type": content_type}
        status, _, data = http(method, url, body, headers, timeout)
        if status not in ok:
            raise StoreError(f"Cloud Storage answered {status}: {data[:300]!r}")
        return status, data

    def uri(self, name: str) -> str:
        return f"gs://{self.name}/{name}"


def is_sha(name: object) -> bool:
    return isinstance(name, str) and len(name) == 64 and set(name) <= set("0123456789abcdef")


def unique(pairs: list[tuple[str, Any]]) -> dict:
    """Never let the JSON decoder silently pick the last of two questions or answers with the same ID."""
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return fields


def names(values: Any) -> bool:
    return (isinstance(values, list) and all(isinstance(s, str) and s.strip() for s in values)
            and len(set(values)) == len(values))


def number(x: Any) -> bool:
    return type(x) in (float, int) and -sys.float_info.max <= x <= sys.float_info.max


def schema(node: Any, depth: int = 1) -> bool:
    """The reader's subset of Vertex responseSchema. Reject unknown fields even where Vertex silently ignores them."""
    if not isinstance(node, dict) or depth > 16:
        return False
    if depth == 1 and (node.get("type") != "OBJECT" or len(json.dumps(node).encode()) > 65536):
        return False
    if not (isinstance(node.get("description", ""), str) and isinstance(node.get("nullable", False), bool)):
        return False
    extra = node.keys() - {"type", "description", "nullable"}
    kind = node.get("type")
    if kind == "OBJECT":
        props = node.get("properties")
        return (extra <= {"properties", "required", "propertyOrdering"} and isinstance(props, dict) and bool(props)
                and all(names(node[k]) and set(node[k]) <= props.keys() for k in ("required", "propertyOrdering")
                        if k in node)
                and all(k.strip() and schema(v, depth + 1) for k, v in props.items()))
    if kind == "ARRAY":
        low, high = node.get("minItems", 0), node.get("maxItems", MAX_OUT)
        return (extra <= {"items", "minItems", "maxItems"} and schema(node.get("items"), depth + 1)
                and all(type(n) is int or (isinstance(n, str) and n.isascii() and n.isdigit() and len(n) <= 6)
                        for n in (low, high)) and 0 <= int(low) <= int(high) <= MAX_OUT)
    if kind == "STRING":
        return (extra <= {"enum", "format"} and ("enum" not in node or (bool(node["enum"]) and names(node["enum"])))
                and ("format" not in node or node["format"] in ("date", "date-time", "time", "duration")))
    if kind in ("INTEGER", "NUMBER"):
        return (extra <= {"minimum", "maximum"} and all(number(node[k]) for k in extra)
                and node.get("minimum", -math.inf) <= node.get("maximum", math.inf))
    return kind == "BOOLEAN" and not extra


def unlike_reader(req: Any) -> str:
    """What sets req apart from a request api/worker.py sends, in one sentence, or "" when nothing does. The reader
    sends one turn of the user whose parts are texts and positions of staged files, and generationConfig with
    maxOutputTokens, responseMimeType, responseSchema and thinkingConfig.thinkingLevel. To continue, it also sends
    the continuationToken the last segment ended with. The AI gateway counts and asks only such a request, so no
    part or setting reaches the model that the count leaves out."""
    if not (isinstance(req, dict) and req.keys() - {"continuationToken"} == {"contents", "generationConfig"}):
        return "A request holds contents and generationConfig, may hold continuationToken, and nothing else."
    if "continuationToken" in req and not (isinstance(req["continuationToken"], str) and req["continuationToken"]):
        return "continuationToken is the text the last segment of an answer ended with."
    turns, gen = req["contents"], req["generationConfig"]
    if not (isinstance(turns, list) and len(turns) == 1 and isinstance(turns[0], dict)
            and turns[0].keys() == {"role", "parts"} and turns[0]["role"] == "user"
            and isinstance(turns[0]["parts"], list)):
        return 'contents is one turn of the user, [{"role": "user", "parts": [...]}].'
    if n := next((n for n, part in enumerate(turns[0]["parts"], 1) if not is_part(part)), 0):
        return f'Part {n} is neither {{"text": <text>}} nor {{"attachment": <its position among the staged files>}}.'
    think = gen.get("thinkingConfig", {}) if isinstance(gen, dict) else None
    if not (isinstance(gen, dict) and "maxOutputTokens" in gen
            and gen.keys() <= {"maxOutputTokens", "responseMimeType", "thinkingConfig", "responseSchema"}
            and isinstance(gen.get("responseMimeType", ""), str)
            and isinstance(think, dict) and think.keys() <= {"thinkingLevel"}
            and isinstance(think.get("thinkingLevel", ""), str)):
        return ("generationConfig holds maxOutputTokens and may hold responseMimeType, responseSchema and "
                "thinkingConfig with thinkingLevel.")
    if type(most := gen["maxOutputTokens"]) is not int or not 1 <= most <= MAX_OUT:
        return f"maxOutputTokens is a whole number from 1 to {MAX_OUT}."
    if "responseSchema" in gen and (gen.get("responseMimeType") != "application/json"
                                    or not schema(gen["responseSchema"])):
        return "responseSchema needs application/json and a bounded Vertex object schema."
    return ""


def is_part(part: Any) -> bool:
    """A part the reader sends: a text, or a staged file by its position."""
    return isinstance(part, dict) and len(part) == 1 and (
        isinstance(part.get("text"), str) or type(part.get("attachment")) is int)


def text(status: int, says: str, **headers: str) -> Reply:
    return status, {"Content-Type": "text/plain; charset=utf-8", **headers}, says.encode()


def json_reply(value: dict) -> Reply:
    return 200, {"Content-Type": "application/json", "Cache-Control": "no-store"}, json.dumps(value).encode()


def finite_float(token: str) -> float:
    value = float(token)
    if not math.isfinite(value):
        raise ValueError("Nonfinite JSON number")
    return value


def generation_segment(data: dict, req: dict) -> bool:
    """Validate the envelope and complete JSON. The reader joins segments and checks the full answer schema."""
    candidates = data.get("candidates")
    if not isinstance(candidates, list) or len(candidates) != 1 or not isinstance(candidates[0], dict):
        return False
    c = candidates[0]
    finish, token = c.get("finishReason"), c.get("continuationToken")
    if finish == "CONTINUATION":
        # A segment may consist entirely of thinking, but a token alone makes no progress.
        usage = data["usageMetadata"]
        if not (isinstance(token, str) and token) or usage["totalTokenCount"] == usage["promptTokenCount"]:
            return False
    if finish not in ("STOP", "CONTINUATION", "MAX_TOKENS"):
        return False
    content = c.get("content", {})
    parts = content.get("parts", []) if isinstance(content, dict) else None
    if not isinstance(parts, list) or not all(isinstance(p, dict) and isinstance(p.get("text", ""), str)
                                              and type(p.get("thought", False)) is bool for p in parts):
        return False
    if finish != "STOP":
        return True
    answer = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    if "continuationToken" in req:
        return True  # this text is only the end of the JSON value
    gen = req["generationConfig"]
    if gen.get("responseMimeType") == "application/json":
        try:
            obj = json.loads(answer, object_pairs_hook=unique, parse_constant=finite_float, parse_float=finite_float)
        except (ValueError, RecursionError):
            return False
        if "responseSchema" in gen and not isinstance(obj, dict):
            return False
    return bool(answer.strip())


def text_request(model: str, req: Any) -> dict:
    """Translate only one text, plus keyed yes/no questions for Decisions. Local byte limits supplement token caps."""
    if not isinstance(req, dict) or not isinstance(req.get("text"), str) or not req["text"].strip():
        raise ValueError
    if model == EMBEDDING:
        if req.keys() != {"text"} or len(req["text"].encode()) > INPUT_LIMIT[model]:
            raise ValueError
        return {"content": {"parts": [{"text": req["text"]}]}}
    questions = req.get("questions")
    if (req.keys() != {"text", "questions"} or not isinstance(questions, dict) or not 1 <= len(questions) <= 1000
            or not all(re.fullmatch(r"[A-Za-z0-9_-]{1,64}", k) and isinstance(q, str) and q.strip()
                       for k, q in questions.items())):
        raise ValueError
    body = {"model": model, "input": req["text"],
            "questions": {k: {"type": "noul", "instructions": q} for k, q in questions.items()}}
    if len(json.dumps(body).encode()) > INPUT_LIMIT[model]:
        raise ValueError
    return body


def breakdown(usage: dict, key: str, total: int, field: str = "tokenCount") -> dict[str, int]:
    """Optional counts by modality must agree with the aggregate used for billing."""
    if key not in usage:
        return {}
    parts = usage[key]
    if not isinstance(parts, list):
        raise ValueError
    tokens: dict[str, int] = {}
    for part in parts:
        if not isinstance(part, dict) or type(part.get(field)) is not int or part[field] < 0:
            raise ValueError
        kind = part.get("modality", "")
        if not isinstance(kind, str):
            raise ValueError
        tokens[kind] = tokens.get(kind, 0) + part[field]
    if sum(tokens.values()) != total:
        raise ValueError
    return tokens


def measured(model: str, data: dict, max_out: int) -> dict:
    """Usage in generateContent's units. Missing, negative or inconsistent counts must never release the hold."""
    if model == DECISION:
        usage = data["usage"]
        counts = {"promptTokenCount": usage["total_input_tokens"], "candidatesTokenCount": usage["total_output_tokens"],
                  "totalTokenCount": usage["total_tokens"]}
        breakdown(usage, "input_tokens_by_modality", counts["promptTokenCount"], "tokens")
        breakdown(usage, "output_tokens_by_modality", counts["candidatesTokenCount"], "tokens")
    else:
        counts = data["usageMetadata"]
    if not isinstance(counts, dict):
        raise ValueError
    prompt, total = counts["promptTokenCount"], counts["totalTokenCount"]
    tools = counts.get("toolUsePromptTokenCount", 0)
    cached, answer, thoughts = (counts.get(k, 0) for k in ("cachedContentTokenCount", "candidatesTokenCount",
                                                           "thoughtsTokenCount"))
    if (not all(type(n) is int and n >= 0 for n in (prompt, total, cached, answer, thoughts, tools)) or tools != 0
            or not 0 < prompt <= INPUT_LIMIT.get(model, CONTEXT) or cached > prompt
            or answer + thoughts > max_out or total != prompt + answer + thoughts
            or (model in SEGMENT and (total > CONTEXT or answer + thoughts > SEGMENT[model]))
            or (model in INPUT_LIMIT and (cached or total != prompt))):
        raise ValueError
    inputs = breakdown(counts, "promptTokensDetails", prompt)
    hits = breakdown(counts, "cacheTokensDetails", cached)
    if inputs and any(n > inputs.get(kind, 0) for kind, n in hits.items()):
        raise ValueError
    breakdown(counts, "candidatesTokensDetails", answer)
    breakdown(counts, "toolUsePromptTokensDetails", tools)
    if model not in INPUT_LIMIT and not answer:
        for candidate in data.get("candidates", []):
            for part in candidate.get("content", {}).get("parts", []):
                if part.get("text") and (part.get("thought") is not True or not thoughts):
                    raise ValueError
    return counts


def text_answer(model: str, req: dict, data: dict, prompt: int) -> Reply:
    usage = {"prompt": prompt, "cached": 0, "output": 0, "thoughts": 0}
    if model == EMBEDDING:
        vector = data["embedding"]["values"]
        if (data.get("truncated", False) is not False or not isinstance(vector, list) or len(vector) != VECTOR_SIZE
                or not all(number(v) for v in vector) or not 0 < math.hypot(*vector) < math.inf):
            raise ValueError
        return json_reply({"vector": vector, "usage": usage})
    answers = data["answers"]
    if not isinstance(answers, dict) or answers.keys() != req["questions"].keys():
        raise ValueError
    probabilities = {}
    for k, a in answers.items():
        if not isinstance(a, dict) or a.get("type") != "noul" or not number(a.get("noul")) or not 0 <= a["noul"] <= 1:
            raise ValueError
        probabilities[k] = a["noul"]
    return json_reply({"probabilities": probabilities, "usage": usage})


class Dispatch(Protocol):
    """Only a verified attempt may provide these. Never derive them from headers. files are the MIME types and private
    object URIs the gateway made, never decoded from reader JSON."""

    files: tuple[tuple[str, str], ...]

    def reserve(self, model: str, hold: float) -> None: ...
    def receive(self, receipt: str, status: int, usd: float | None, answer: bytes | None,
                prompt: int | None, output: int | None) -> None: ...


class Gateway:
    def __init__(self, env: Mapping[str, str], clock: Callable[[], datetime] = lambda: datetime.now(UTC)):
        if missing := [k for k in NEEDS if not env.get(k)]:
            raise SystemExit(f"the AI gateway needs {', '.join(missing)}")
        day, month, total = (float(env.get(k, "0")) for k in ("DAY_LIMIT_USD", "MONTH_LIMIT_USD", "MANAGED_LIMIT_USD"))
        if not all(math.isfinite(v) and 0 <= v <= 1_000_000 for v in (day, month, total)):
            raise ValueError("invalid managed limits")
        self.limits, self.total, self.clock = {"day": day, "month": month}, round(total * UNITS), clock
        project = env["GOOGLE_CLOUD_PROJECT"]
        host = env.get("VERTEX_HOST") or "https://aiplatform.eu.rep.googleapis.com"
        self.vertex = f"{host}/v1/projects/{project}/locations/eu"
        self.long_decode = f"{host}/v1beta1/projects/{project}/locations/eu"
        self.metadata = env.get("TOKEN_URL") or ("http://metadata.google.internal/computeMetadata/v1/instance/"
                                                 "service-accounts/default/token")
        self.prices = json.loads((HERE / "model_prices.json").read_text())["prices"]
        self.settled: dict[str, dict[str, float]] = {}    # before(), by day, once it can no longer change
        self.bearer, self.until, self.lock = "", 0.0, threading.Lock()
        self.store = Store(env.get("FIRESTORE_HOST") or "https://firestore.googleapis.com", project,
                           env["FIRESTORE_DATABASE"], self.google)
        self.bucket = Bucket(env.get("STORAGE_HOST") or "https://storage.googleapis.com", env["FILES_BUCKET"],
                             self.google)

    def google(self) -> str:
        """The service's own access token, from the metadata server, kept until a minute before it expires."""
        with self.lock:
            if time.time() > self.until - 60:
                status, _, data = http("GET", self.metadata, headers={"Metadata-Flavor": "Google"}, timeout=10)
                if status != 200:
                    raise StoreError(f"the metadata server gave no token ({status})")
                got = json.loads(data)
                self.bearer, self.until = got["access_token"], time.time() + float(got["expires_in"])
            return self.bearer

    def periods(self, now: datetime) -> tuple[str, str]:
        local = now.astimezone(ZONE)
        return f"days/{local:%Y-%m-%d}", f"months/{local:%Y-%m}"

    def experiment(self) -> Reply:
        """The total, which the reader checks before its first paid request and after its last."""
        self.lapse(self.clock())
        spent, held, _, _ = self.store.budget()
        limit = self.total / UNITS
        return json_reply({"spent_usd": spent / UNITS, "held_usd": held / UNITS,
                           "limit_usd": int(limit) if limit.is_integer() else limit})

    def vertex_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.google()}", "Content-Type": "application/json"}

    def ask(self, route: str, model: str, body: bytes, headers: dict, *, scope: Dispatch) -> Reply:
        """Check the model and body before any cloud requests, then use the same holds for all three operations."""
        if len(body) > ASKED:
            return text(413, "Request too large.")
        now = self.clock()
        p = price(self.prices, model, now.astimezone(ZONE).date().isoformat())
        if p is None:
            return text(400, f"The AI gateway has no price for the model {model}, so it cannot count it.")
        if route != {DECISION: "decisions", EMBEDDING: "embed"}.get(model, "generate"):
            return text(400, "The model does not support this operation.")
        try:
            req = json.loads(body, object_pairs_hook=unique)
            if scope.files and route != "generate":
                return text(403, "Only the generate operation takes attachments.")
            if route != "generate":
                req = text_request(model, req)
            elif why := unlike_reader(req):
                return text(400, why)
            else:
                # A position is meaningful only within this paid call. There is no file lookup API.
                slots = [p["attachment"] for p in req["contents"][0]["parts"] if "attachment" in p]
                if slots != list(range(len(scope.files))):
                    return text(403, "Wrong attachment scope.")
                thinking = req["generationConfig"].get("thinkingConfig", {})
                if "thinkingLevel" in thinking:
                    level = thinking["thinkingLevel"].upper() if thinking["thinkingLevel"].isascii() else ""
                    if level not in ("LOW", "MEDIUM", "HIGH") and not (
                            level == "XHIGH" and model in ("gemini-4-neon", "gemini-4-hydrogen")):
                        return text(400, "The model does not support this thinkingLevel.")
                    thinking["thinkingLevel"] = level
        except (ValueError, RecursionError):
            return text(400, "Expected a bounded JSON request with distinct keys and nonempty text.")
        line = {"at": now.astimezone(UTC).isoformat(timespec="seconds"), "model": model, "location": "eu",
                "price_date": p["starts_on"],
                "run": headers.get("x-run", "")[:200], "step": headers.get("x-step", "")[:200],
                "input": 0, "cached": 0, "answer": 0, "thinking": 0, "usd": 0.0, "experiment": MANAGED}
        if self.store.read(CONTROL).get("paused", False) is not False:
            return self.refuse("paused", line)
        # Gemini 4 long decodes require v1beta1 from the first segment.
        base = f"{self.long_decode if model in SEGMENT else self.vertex}/publishers/google/models/{model}"
        url = {"decisions": f"{self.vertex}/decisions", "embed": f"{base}:embedContent"}.get(
            route, f"{base}:generateContent")
        # A count of the prompt's tokens is only an estimate for pictures. Reserve the entire window, including schema,
        # every file and any continuation.
        return self.dispatch(line, INPUT_LIMIT.get(model, CONTEXT), url, req, scope)

    def dispatch(self, line: dict, prompt: int, url: str, req: dict, scope: Dispatch) -> Reply:
        self.lapse(self.clock())
        if scope.files:
            for part in req["contents"][0]["parts"]:
                if "attachment" in part:
                    mime, uri = scope.files[part.pop("attachment")]
                    part["fileData"] = {"mimeType": mime, "fileUri": uri}
        payload = json.dumps(req, separators=(",", ":")).encode()
        if len(payload) > ASKED:
            return text(413, "Request too large.")
        gen = req.get("generationConfig", {})
        name = uuid.uuid4().hex
        for _ in range(RACES):
            now = self.clock()
            day, month = self.periods(now)
            p = price(self.prices, line["model"], now.astimezone(ZONE).date().isoformat())
            if p is None:
                return text(400, "The AI gateway has no current price for this model.")
            line = line | {"at": now.astimezone(UTC).isoformat(timespec="seconds"), "price_date": p["starts_on"]}
            worst = reservation(p, prompt, gen.get("maxOutputTokens", 0))
            control, version = self.store.snapshot(CONTROL)
            if control.get("paused", False) is not False:
                return self.refuse("paused", line)
            d, d_at = self.store.period(day, 0 if control.get("day") == day else None)
            m, m_at = self.store.period(month, 0 if control.get("month") == month else None)
            before = self.before(now, m)
            paid, held, unchanged, current = self.store.budget((control, version))
            if self.periods(self.clock()) != (day, month) or current != version:
                continue
            counts = {"day": d, "month": m}
            units = round(worst * UNITS)
            room = {k: round(self.limits[k] * UNITS) - round(c["spent_usd"] * UNITS) - round(before[k] * UNITS)
                    for k, c in counts.items()}
            if over := next((k for k in counts if units > room[k]), None):
                return self.refuse(over, line)
            if paid + units > self.total:
                return self.refuse("experiment", line)
            busy = (paid + units + held > self.total
                    or any(units + round(c["held_usd"] * UNITS) > room[k] for k, c in counts.items()))
            if busy:
                return text(429, BUSY, **{"Retry-After": str(WAIT)})
            balances = {day: balance(d, worst, 0.0), month: balance(m, worst, 0.0)}
            hold = line | {"usd": worst, "day": day, "month": month,
                           "day_floor": d["spent_usd"], "month_floor": m["spent_usd"]}
            gate = {"paused": False, "day": day, "month": month, **mirror(paid, held + units)}
            # Firestore rejects the whole reservation if a pause came first.
            writes = [self.store.replace(day, balances[day], d_at),
                      self.store.replace(month, balances[month], m_at),
                      self.store.write(f"holds/{name}", hold),
                      self.store.bump(TOTAL, {"spent": 0, "held": units}, unchanged),
                      self.store.replace(CONTROL, gate, version)]
            headers = self.vertex_headers()
            if self.periods(self.clock()) != (day, month) or (done := self.store.commit(writes)) is None:
                continue
            snapshots: dict[str, Snapshot] = {doc: (balances[doc], {"updateTime": result["updateTime"]})
                                               for doc, result in zip((day, month), done[:2], strict=True)}
            if self.periods(self.clock()) == (day, month):
                break
            # The commit crossed Stockholm midnight. No paid request left the gateway. Give back all three
            # holds together, then obtain a fresh price and reservation before sending.
            if not self.finish(name, hold, 0.0, snapshots):
                raise StoreError("Cannot release a reservation at midnight")
        else:
            return text(429, BUSY, **{"Retry-After": str(WAIT)})
        try:
            scope.reserve(line["model"], worst)
        except Exception:
            self.finish(name, hold, 0.0, snapshots)
            raise
        reply, tokens, usd = self.invoke(url, payload, headers, req, p, worst)
        status = reply[0]
        settled = self.settle(name, hold, line | tokens | {"status": status, "usd": usd}, snapshots)
        # Unknown usage keeps a worst-case budget hold, never report it as an actual charge.
        actual = None if tokens.get("unknown") or (not settled and not usd and status != 200) else usd
        input_count = tokens["input"] + tokens["cached"] if "input" in tokens else None
        output = tokens["answer"] + tokens["thinking"] if "answer" in tokens else None
        scope.receive(name, status, actual, reply[2] if status == 200 and actual is not None else None,
                      input_count, output)
        return reply

    def invoke(self, url: str, payload: bytes, headers: dict, req: dict, p: dict,
               worst: float) -> tuple[Reply, dict, float]:
        """Only explicit free failures release a reservation without usage. Transport failures have no receipt."""
        try:
            status, kind, got = http("POST", url, payload, headers, 900)
        except (OSError, HTTPException) as e:
            return text(502, f"Vertex AI gave no answer ({type(e).__name__})."), {"unknown": True}, worst
        reply = status, {"Content-Type": kind}, got
        gen = req.get("generationConfig", {})
        model = p["model"]
        if 400 <= status < 600:
            # Google bills retrievable Gemini 4 output over 32K on client or server timeout. An explicit
            # UNAVAILABLE (503), for example, is free. A lost connection above needn't have been a timeout.
            if (status in (408, 499, 504) and model.startswith("gemini-4-")
                    and (gen["maxOutputTokens"] > 32_000 or "continuationToken" in req)):
                return reply, {"unknown": True}, worst
            return reply, {}, 0.0
        if status != 200:
            return text(502, "Unexpected response from Vertex AI."), {"unknown": True}, worst
        invalid = text(502, "Vertex AI returned no usable usage.")
        try:
            data = json.loads(got, object_pairs_hook=unique)
        except (ValueError, RecursionError):
            return invalid, {"unknown": True}, worst
        feedback = data.get("promptFeedback") if isinstance(data, dict) else None
        blocked = ((model == DECISION and isinstance(data, dict) and bool(data.get("prompt_feedback")))
                   or (model not in INPUT_LIMIT and isinstance(feedback, dict) and bool(feedback.get("blockReason"))))
        if model not in INPUT_LIMIT and isinstance(data, dict) and isinstance(data.get("candidates"), list):
            blocked |= any(isinstance(c, dict) and c.get("finishReason") in (
                "SAFETY", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "IMAGE_SAFETY", "MODEL_ARMOR")
                           for c in data["candidates"])
        if blocked:
            reply = text(422, "Vertex AI blocked the request.")
        try:
            usage = measured(model, data, gen.get("maxOutputTokens", 0))
            tokens, usd = cost(p, usage)
        except (ValueError, KeyError, TypeError, AttributeError):
            return (reply if blocked else invalid), {"unknown": True}, worst
        if "cache_write" in p:
            tokens["cache_bound"] = True
        if model in INPUT_LIMIT and not blocked:
            try:
                reply = text_answer(model, req, data, usage["promptTokenCount"])
            except (ValueError, TypeError, KeyError):
                reply = text(502, "Vertex AI returned an invalid answer.")
        elif not blocked and not generation_segment(data, req):
            reply = text(502, "Vertex AI returned an invalid answer.")
        return reply, tokens, usd

    def finish(self, name: str, hold: dict, usd: float, snapshots: dict[str, Snapshot] | None,
               line: dict | None = None) -> bool:
        """Replace one reservation or cancel it before dispatch. A conflict retries only the bookkeeping.
        The commit that reserved the periods supplies their first versions. On a conflict or expiry read both
        again and check that neither spent balance decreased and both still cover the hold."""
        day, month, worst = hold["day"], hold["month"], hold["usd"]
        if not number(worst) or worst <= 0 or not number(usd) or usd < 0:
            raise StoreError("Invalid reservation amount")
        for _ in range(RACES):
            if snapshots is None:
                snapshots = {day: self.store.period(day, hold.get("day_floor")),
                             month: self.store.period(month, hold.get("month_floor"))}
            balances = {doc: balance(snapshots[doc][0], -worst, usd) for doc in (day, month)}
            writes = [self.store.remove(f"holds/{name}")]
            for doc, amounts in balances.items():
                writes.append(self.store.replace(doc, amounts, snapshots[doc][1]))
            if line is not None:
                writes.append(self.store.write(f"lines/{name}", line))
            paid, held, version, gate = self.store.budget()
            units = round(worst * UNITS)
            debit = round(usd * UNITS)
            if held < units or debit > units:
                return False
            writes.append(self.store.bump(TOTAL, {"held": -units, "spent": debit}, version))
            writes.append(self.store.replace(CONTROL, mirror(paid + debit, held - units), gate))
            if self.store.commit(writes):
                return True
            if not self.store.read(f"holds/{name}"):
                return False
            snapshots = None
        return False

    def settle(self, name: str, hold: dict, line: dict, snapshots: dict[str, Snapshot] | None = None) -> bool:
        """A failed settlement keeps its hold."""
        try:
            if "kr" in hold and "usd" not in hold:
                # A pre-dollar hold never reserved USD. Its lapse cannot write either USD balance.
                return self.store.commit([self.store.remove(f"holds/{name}"),
                                          self.store.write(f"lines/{name}", line)]) is not None
            if self.finish(name, hold, line["usd"], snapshots, line):
                return True
            why = "its hold had lapsed, or Firestore refused the commit"
        except Exception as e:
            # Even a malformed Firestore response after dispatch must not trigger a retry of the paid operation.
            why = type(e).__name__
        print(f"a request's real cost was not counted, its worst case is: {why}", file=sys.stderr, flush=True)
        return False

    def lapse(self, now: datetime) -> None:
        """Counts each hold as old as LAPSE as spent at its worst case, with a line that says it lapsed: no request
        holds it any more, and its request may have reached Vertex AI. A hold of the code before, in kronor, holds no
        worst case in dollars, and its line then counts as before() counts it."""
        start = (now - timedelta(seconds=LAPSE)).astimezone(UTC).isoformat(timespec="seconds")
        for name, hold in self.store.query("holds", "LESS_THAN_OR_EQUAL", start):
            if hold.get("experiment") != MANAGED:
                raise StoreError("Foreign budget hold")
            line = {k: v for k, v in hold.items() if k not in ("day", "month", "day_floor", "month_floor")}
            self.settle(name, hold, line | {"status": 0, "lapsed": True})

    def before(self, now: datetime, month: dict) -> dict[str, float]:
        """What the code before this one, which counted in kronor until December 2026, counted today and this month, in
        dollars: each line it wrote, from the line's tokens and the price list, never from its kronor. A line of a
        request that lapsed or got no answer holds no tokens, so it counts nothing. Nothing in a month whose document,
        `month`, that code did not count in. Once none of its requests is under way it writes no more lines, so each
        process reads them once a day; until then at each call."""
        if "spent" not in month:
            return {"day": 0.0, "month": 0.0}
        day, _ = self.periods(now)
        if day in self.settled:
            return self.settled[day]
        holds = self.store.query("holds", "GREATER_THAN_OR_EQUAL", "")       # all, whatever clock wrote them
        under_way = any("kr" in hold for _, hold in holds)    # read before the lines: one that ends in between is read
        midnight = now.astimezone(ZONE).replace(hour=0, minute=0, second=0, microsecond=0)
        since = {k: t.astimezone(UTC).isoformat(timespec="seconds")
                 for k, t in (("day", midnight), ("month", midnight.replace(day=1)))}
        spent = dict.fromkeys(since, 0.0)
        for _, x in self.store.query("lines", "GREATER_THAN_OR_EQUAL", since["month"]):
            if "kr" in x:
                p = price(self.prices, x["model"], datetime.fromisoformat(x["at"]).astimezone(ZONE).date().isoformat())
                assert p, f"the code before counted {x['model']} at a price this list no longer has"
                _, usd = cost(p, {"promptTokenCount": x["input"] + x["cached"], "cachedContentTokenCount": x["cached"],
                                  "candidatesTokenCount": x["answer"], "thoughtsTokenCount": x["thinking"]})
                for k, start in since.items():
                    spent[k] += usd if x["at"] >= start else 0.0
        if not under_way:
            self.settled[day] = spent
        return spent

    def refuse(self, why: str, line: dict) -> Reply:
        try:
            self.store.ok("POST", ":commit", {"writes": [self.store.write(f"lines/{uuid.uuid4().hex}",
                                                                          line | {"status": 429, "refused": why})]})
        except Exception as e:
            print(f"a refusal's line was not confirmed: {type(e).__name__}", file=sys.stderr, flush=True)
        return 429, {"X-Estim-Admission": why}, b""
