"""The AI gateway: every model request of estim-os passes here (ai_gateway/README.md). Before it sends a request to
Vertex AI as the service's own identity, it holds room against the day, the month and any named experiment.
After the answer it counts the real cost from usage and the price table. Limits and costs are US dollars, as
Google prices the models, so no exchange rate comes into a count. A request whose worst cost does not fit
beside what is spent, or the owner's pause, answers 429 with the header X-AI-Gateway: refused and a text that tells the
caller to stop. A request that fits once the requests under way are answered answers a plain 429 with Retry-After.

The counts live in Firestore. A request holds room only on counts it has just read, in a commit that Firestore refuses
when another commit changed them since, so two requests side by side cannot both pass a limit, and a request told to
wait or refused writes nothing. A hold as old as the longest a request can take has no request left: the next request
counts it as spent at its worst case. The AI gateway keeps counts and one line per request, never a request body or an
answer.

Only the legacy pilot accepts HTTP file or model requests. Its reader hands each file over once at
/files/<sha256>; the AI gateway keeps it in the bucket FILES_BUCKET only under the sha256 of its bytes, and puts it in
each request as a Cloud Storage reference. The bucket deletes each file 7 days after it was put there.

A request of any other shape than the one pipeline/read.py sends is refused with 400 before anything is held, counted
or asked. Callers hold AI_GATEWAY_TOKEN, checked before a body is read. The page at / shows the counts to the owner, who
signs in with PAGE_KEY. /version answers anyone the commit the image was built of, so a deploy sees its code answer.
/name answers a caller with its token the service's name, so a caller sees which AI gateway takes its token."""
import hashlib
import hmac
import html
import json
import math
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from email.message import Message
from functools import partial
from http.client import HTTPException
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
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
EXPERIMENT = "reading-200-v1"
PILOT = f"experiments/{EXPERIMENT}"
MANAGED = "managed-reading-v1"
UNITS = 10**10                         # exact integer increments, down to $0.0001 per million tokens
PILOT_LIMIT = 10 * UNITS               # across all runs and dates
DEV_PILOT_LIMIT = 30 * UNITS           # cumulative, including prior readings
DEV_PILOT_FLOOR = 92_642_555_825       # already spent, never seed or replace the stored counts
ASKED = 4 * 2 ** 20                     # bytes a model request may carry: over ten times the largest of the 485
                                        # requests the reader had sent by 15 Dec 2026 (377 kB)
PIECE = 16 * 2 ** 20                    # bytes a file request may carry: the reader's pieces (pipeline/read.py)
FORM = 2 ** 12                          # bytes the sign-in form may carry
TOLD_AT = 0.8                           # the share of the day's limit at which the owner's phone is told
WAIT = 30                               # seconds a request that fits waits while requests under way hold the rest
LAPSE = 1800                            # seconds from a request's start after which its hold lapses: Cloud Run has
                                        # ended the request by then (golive.sh: --timeout=1800)
RACES = 100                             # tries to hold: a try fails only when another request's hold or count is
                                        # written between this one's read and its write, two at most per request
                                        # side by side; of sixteen at once on the Firestore emulator, 28 at most failed
CONFLICT = ("ALREADY_EXISTS", "FAILED_PRECONDITION", "NOT_FOUND", "ABORTED")    # a commit's precondition failed
CONTROL = "gateway/control"
WHY = {"paused": "The owner has paused model requests.",
       "experiment": "This request would exceed the reading pilot's budget.",
       "day": "Model requests are closed for today.",
       "month": "Model requests are closed for this month."}
STOP = ("Stop the work that needs the model now. Do not try again, do not wait for the AI gateway to open, and do not "
        "look for another way to reach the model. Report that the AI gateway refused. The owner opens it, and a "
        "reading continues later with --run-id.")
BUSY = ("Requests under way hold what is left of the limit. This request fits once they are answered: try it again "
        "after the seconds in Retry-After.")
NEEDS = ("AI_GATEWAY_TOKEN", "PAGE_KEY", "DAY_LIMIT_USD", "MONTH_LIMIT_USD", "DAY_STEP_USD", "GOOGLE_CLOUD_PROJECT",
         "GITHUB_REPO", "GITHUB_TOKEN", "FILES_BUCKET")

Reply = tuple[int, dict[str, str], bytes]
Snapshot = tuple[dict, dict]            # period fields and Firestore precondition
Attachments = tuple[tuple[str, bytes], ...]


def http(method: str, url: str, body: bytes | None = None, headers: Mapping[str, str] | None = None,
         timeout: float = 30, *, opener=None, attachments: Attachments = (), bounded=False) -> tuple[int, str, bytes]:
    """One request; an HTTP error is an answer like any other. Status, content type and body."""
    def read(response):
        if not bounded:
            return response.read()
        raw = response.read(PIECE + 1)
        if len(raw) > PIECE:
            raise OSError("oversize service reply")
        return raw

    req = urllib.request.Request(url, data=body, method=method, headers=dict(headers or {}))
    try:
        if attachments:
            if opener is None:
                raise ValueError("attachments require an in-process provider")
            response = opener(req, timeout=timeout, attachments=attachments)
        else:
            response = (urllib.request.urlopen if opener is None else opener)(req, timeout=timeout)
        with response as r:
            return r.status, r.headers.get("Content-Type", ""), read(r)
    except urllib.error.HTTPError as e:
        with e:
            return e.code, e.headers.get("Content-Type", ""), read(e)


def price(rows: list[dict], model: str, today: str, location: str = "eu") -> dict | None:
    """The model's price row in force today: USD per million tokens of input, cached input and output."""
    rows = [r for r in rows if r["model"] == model and r["starts_on"] <= today]
    if not rows:
        return None
    p = max(rows, key=lambda r: r["starts_on"])
    return p | p.get("global", {}) if location == "global" else p


def reservation(p: dict, prompt: int, maximum: int) -> float:
    """Most one invocation can cost. For Gemini 4 every output token displaces at most one input token.
    Output costs more, so fill the non-streamed segment first, then the rest of the window with uncached input.
    A smaller prompt bound is used only for the first ordinary text call. Other models have separate limits."""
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


def pilot_guard(spent: int, held: int, prefix: str = "pilot") -> dict:
    return {f"{prefix}_started": True, f"{prefix}_spent": spent, f"{prefix}_held": held}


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

    def __init__(self, host: str, project: str, database: str, token: Callable[[], str], *,
                 development: bool, request=http, managed_limit: int | None = None):
        self.request = request
        self.root = f"projects/{project}/databases/{database}/documents"
        self.url, self.token = f"{host}/v1/{self.root}", token
        self.pilot_limit = DEV_PILOT_LIMIT if development else PILOT_LIMIT
        self.account = "pilot" if managed_limit is None else "managed"
        self.counter = PILOT if managed_limit is None else f"experiments/{MANAGED}"
        self.limit = self.pilot_limit if managed_limit is None else managed_limit
        self.floor = DEV_PILOT_FLOOR if development and managed_limit is None else 0

    def call(self, method: str, path: str, body: dict | None = None) -> tuple[int, Any]:
        status, _, data = self.request(method, self.url + path, None if body is None else json.dumps(body).encode(),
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
        """Validate both balances against the independent copy in control. A commit between the two
        reads can look like damage. Each write requires both versions to still hold."""
        control, version = gate or self.snapshot(CONTROL)
        account = self.account
        for _ in range(RACES):
            if account == "managed" and (any(k.startswith("pilot_") for k in control)
                                         or self.snapshot(PILOT)[1] != {"exists": False}):
                raise StoreError("A managed account needs its own database")
            doc, unchanged = self.snapshot(self.counter)
            mirrored = f"{account}_spent" in control or f"{account}_held" in control
            if self.floor and not mirrored:
                raise StoreError("Missing development pilot mirror")
            if unchanged == {"exists": False} and not mirrored and f"{account}_started" not in control:
                return 0, 0, unchanged, version
            if (doc.keys() != {"spent", "held"} or not all(type(n) is int and n >= 0 for n in doc.values())
                    or doc["spent"] < self.floor or (account == "pilot" and doc["spent"] + doc["held"] > self.limit)):
                raise StoreError("Invalid budget counts")
            spent, held = doc["spent"], doc["held"]
            if ((not mirrored and account == "pilot") or
                    (control.get(f"{account}_started") is True
                     and type(control.get(f"{account}_spent")) is int and control[f"{account}_spent"] == spent
                     and type(control.get(f"{account}_held")) is int and control[f"{account}_held"] == held)):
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
                    or not isinstance(fields.get("raised", False), bool)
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
        """Set validated balances together, preserving raised and legacy fields. Never increment missing data."""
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

    def claim(self, doc: str, at: str) -> bool:
        """Creates doc. False when it exists: of all who claim one doc, one gets True."""
        return self.commit([self.write(doc, {"at": at}) | {"currentDocument": {"exists": False}}]) is not None

    def drop(self, doc: str) -> None:
        self.ok("POST", ":commit", {"writes": [{"delete": f"{self.root}/{doc}"}]})

    def query(self, collection: str, op: str, at: str) -> list[tuple[str, dict]]:
        """The documents of collection whose field at compares to `at` by op, GREATER_THAN_OR_EQUAL or
        LESS_THAN_OR_EQUAL: each one's id and fields."""
        q = {"structuredQuery": {"from": [{"collectionId": collection}], "where": {"fieldFilter": {
            "field": {"fieldPath": "at"}, "op": op, "value": {"stringValue": at}}}}}
        return [(r["document"]["name"].rsplit("/", 1)[1],
                 {k: decode(v) for k, v in r["document"].get("fields", {}).items()})
                for r in self.ok("POST", ":runQuery", q) if "document" in r]


class Bucket:
    """The files callers hand over, in Cloud Storage over its JSON API as the service's identity, each object named by
    the sha256 of its bytes."""

    def __init__(self, host: str, name: str, token: Callable[[], str], request=http):
        self.request = request
        self.name, self.token = name, token
        self.objects, self.upload = f"{host}/storage/v1/b/{name}/o", f"{host}/upload/storage/v1/b/{name}/o"

    def call(self, method: str, url: str, body: bytes | None = None, ok: tuple = (200,),
             *, content_type="application/octet-stream", timeout=600) -> tuple[int, bytes]:
        headers = {"Authorization": f"Bearer {self.token()}", "Content-Type": content_type}
        status, _, data = self.request(method, url, body, headers, timeout)
        if status not in ok:
            raise StoreError(f"Cloud Storage answered {status}: {data[:300]!r}")
        return status, data

    def has(self, sha: str) -> bool:
        return self.call("GET", f"{self.objects}/{sha}?fields=name", ok=(200, 404))[0] == 200

    def read(self, sha: str) -> bytes | None:
        status, data = self.call("GET", f"{self.objects}/{sha}?alt=media", ok=(200, 404))
        return data if status == 200 else None

    def put(self, sha: str, raw: bytes) -> None:
        self.call("POST", f"{self.upload}?uploadType=media&name={sha}", raw)

    def join(self, sha: str, pieces: list[str]) -> None:
        self.call("POST", f"{self.objects}/{sha}/compose", json.dumps({
            "sourceObjects": [{"name": p} for p in pieces],
            "destination": {"contentType": "application/octet-stream"}}).encode())

    def uri(self, sha: str) -> str:
        return f"gs://{self.name}/{sha}"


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


def unlike_reader(req: Any, *, scoped: bool = False) -> str:
    """What sets req apart from a request pipeline/read.py sends, in one sentence, or "" when nothing does. The reader
    sends one turn of the user whose parts are texts and files named by sha256, and generationConfig with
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
    if n := next((n for n, part in enumerate(turns[0]["parts"], 1) if not is_part(part, scoped)), 0):
        return (f'Part {n} is neither {{"text": <text>}} nor {{"inline_data": {{"mime_type": <type>, "sha256": <the '
                "sha256 of the file's bytes, 64 lowercase hex digits>}}}}.")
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


def is_part(part: Any, scoped: bool = False) -> bool:
    """A part the reader sends: a text, or a file named by the sha256 of its bytes."""
    if not (isinstance(part, dict) and len(part) == 1):
        return False
    if "text" in part:
        return isinstance(part["text"], str)
    if scoped and "attachment" in part:
        return type(part["attachment"]) is int
    ref = part.get("inline_data")
    return (isinstance(ref, dict) and ref.keys() == {"mime_type", "sha256"} and isinstance(ref["mime_type"], str)
            and is_sha(ref["sha256"]))


def missing(shas: list[str]) -> Reply:
    return text(409, f"The AI gateway does not have the files {', '.join(shas)}. Hand each over with PUT "
                "/files/<sha256> and ask again.", **{"X-AI-Gateway": "missing"})


def text(status: int, says: str, **headers: str) -> Reply:
    return status, {"Content-Type": "text/plain; charset=utf-8", **headers}, says.encode()


def json_reply(value: dict) -> Reply:
    return 200, {"Content-Type": "application/json", "Cache-Control": "no-store"}, json.dumps(value).encode()


def invalid_success(usage: dict | None = None) -> Reply:
    """A provider 200 the pilot reader must not retry as a network error. Never echo the provider reply."""
    data: dict = {"error": "invalid"}
    if usage is not None:
        prompt = usage["promptTokenCount"]
        data["usage"] = {"prompt": prompt, "cached": usage.get("cachedContentTokenCount", 0),
                         "output": usage["totalTokenCount"] - prompt, "thoughts": usage.get("thoughtsTokenCount", 0)}
    _, headers, body = json_reply(data)
    return 502, headers | {"X-AI-Gateway": "invalid"}, body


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


def dollars(x: float) -> str:
    return f"${x:,.2f}"


class Staged:
    """Gateway-produced MIME types and private object URIs, never decoded from reader JSON."""

    files: tuple[tuple[str, str], ...] = ()


class Dispatch(Protocol):
    """Only a verified attempt may provide these callbacks. Never derive them from headers."""

    attachments: Attachments

    def reserve(self, model: str, hold: float) -> None: ...
    def receive(self, receipt: str, status: int, usd: float | None, answer: bytes | None,
                prompt: int | None, output: int | None) -> None: ...


class Gateway:
    def __init__(self, env: Mapping[str, str], clock: Callable[[], datetime] = lambda: datetime.now(UTC),
                 *, opener=None, staged_media: bool = False):
        self.staged_media = staged_media
        self.request = partial(http, opener=opener, bounded=staged_media)
        self.in_process = opener is not None
        if missing := [k for k in NEEDS if not env.get(k)]:
            raise SystemExit(f"the AI gateway needs {', '.join(missing)}")
        if env["AI_GATEWAY_TOKEN"] == env["PAGE_KEY"]:
            raise SystemExit("PAGE_KEY must differ from AI_GATEWAY_TOKEN: callers never hold the page's key")
        self.caller, self.key = env["AI_GATEWAY_TOKEN"], env["PAGE_KEY"]
        self.day, self.month = float(env["DAY_LIMIT_USD"]), float(env["MONTH_LIMIT_USD"])
        self.step, self.clock = float(env["DAY_STEP_USD"]), clock
        project, loc = env["GOOGLE_CLOUD_PROJECT"], env.get("VERTEX_LOCATION") or "eu"
        host = env.get("VERTEX_HOST") or ("https://aiplatform.googleapis.com" if loc == "global"
                                          else f"https://aiplatform.{loc}.rep.googleapis.com")
        self.location = loc
        self.vertex = f"{host}/v1/projects/{project}/locations/{loc}"
        self.long_decode = f"{host}/v1beta1/projects/{project}/locations/{loc}"
        fallback = env.get("VERTEX_HOST") or "https://aiplatform.googleapis.com"
        self.global_vertex = f"{fallback}/v1/projects/{project}/locations/global"
        self.metadata = env.get("TOKEN_URL") or ("http://metadata.google.internal/computeMetadata/v1/instance/"
                                                 "service-accounts/default/token")
        self.github = (f"{env.get('GITHUB_API') or 'https://api.github.com'}/repos/{env['GITHUB_REPO']}/actions/"
                       "workflows/ai-gateway-notify.yml/dispatches")
        self.github_token = env["GITHUB_TOKEN"]
        self.name = env.get("K_SERVICE") or "ai-gateway"    # Cloud Run's name of the service: a notice and /name say it
        self.commit = env.get("AI_GATEWAY_COMMIT", "")    # the image's own, not a setting: ai_gateway/Dockerfile
        self.prices = json.loads((HERE / "model_prices.json").read_text())["prices"]
        self.settled: dict[str, dict[str, float]] = {}    # before(), by day, once it can no longer change
        self.bearer, self.until, self.lock = "", 0.0, threading.Lock()
        database = env.get("FIRESTORE_DATABASE") or "ai-gateway"
        # Only the original pilot bucket supports the unscoped reader protocol.
        self.pilot = env["FILES_BUCKET"] == f"{project}-ai-gateway-files"
        if staged_media and (self.pilot or self.in_process):
            raise ValueError("private media requires an isolated gateway")
        self.experiment_name = EXPERIMENT if self.pilot else MANAGED
        cap = None
        if not self.pilot:
            limit = float(env.get("MANAGED_LIMIT_USD", "0"))
            if not all(math.isfinite(v) and 0 <= v <= 1_000_000 for v in (limit, self.day, self.month, self.step)):
                raise ValueError("invalid managed limits")
            cap = round(limit * UNITS)
        self.store = Store(env.get("FIRESTORE_HOST") or "https://firestore.googleapis.com", project, database,
                           self.google, request=self.request,
                           development=self.name == database == "ai-gateway-dev", managed_limit=cap)
        self.bucket = Bucket(env.get("STORAGE_HOST") or "https://storage.googleapis.com", env["FILES_BUCKET"],
                             self.google, request=self.request)

    def google(self) -> str:
        """The service's own access token, from the metadata server, kept until a minute before it expires."""
        with self.lock:
            if time.time() > self.until - 60:
                status, _, data = self.request("GET", self.metadata, headers={"Metadata-Flavor": "Google"}, timeout=10)
                if status != 200:
                    raise StoreError(f"the metadata server gave no token ({status})")
                got = json.loads(data)
                self.bearer, self.until = got["access_token"], time.time() + float(got["expires_in"])
            return self.bearer

    def periods(self, now: datetime) -> tuple[str, str]:
        local = now.astimezone(ZONE)
        return f"days/{local:%Y-%m-%d}", f"months/{local:%Y-%m}"

    def limits(self, raised: bool) -> dict[str, float]:
        return {"day": self.day + (self.step if raised else 0.0), "month": self.month}

    def experiment(self) -> Reply:
        self.lapse(self.clock())
        spent, held, _, _ = self.store.budget()
        limit = self.store.limit / UNITS
        return json_reply({"spent_usd": spent / UNITS, "held_usd": held / UNITS,
                           "limit_usd": int(limit) if limit.is_integer() else limit})

    def vertex_headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.google()}", "Content-Type": "application/json"}

    def ask(self, route: str, model: str, body: bytes, headers: dict, *, scope: Dispatch | None = None) -> Reply:
        """Check the model and body before any cloud requests, then use the same holds for all three operations."""
        if self.pilot != (scope is None):
            return text(403, "Wrong reading scope.")
        if len(body) > ASKED:
            return text(413, "Request too large.")
        now = self.clock()
        p = price(self.prices, model, now.astimezone(ZONE).date().isoformat(), self.location)
        if p is None:
            return text(400, f"The AI gateway has no price for the model {model}, so it cannot count it.")
        if route != {DECISION: "decisions", EMBEDDING: "embed"}.get(model, "generate"):
            return text(400, "The model does not support this operation.")
        try:
            req = json.loads(body, object_pairs_hook=unique)
            attachments = scope.attachments if scope is not None else ()
            staged = scope.files if self.staged_media and isinstance(scope, Staged) else ()
            if (attachments and not self.in_process) or ((attachments or staged) and route != "generate"):
                return text(403, "Attachments require a scoped generation provider.")
            if route != "generate":
                req = text_request(model, req)
            elif why := unlike_reader(req, scoped=(self.in_process or self.staged_media) and scope is not None):
                return text(400, why)
            else:
                # A position is meaningful only within this paid call. There is no file lookup API.
                slots = [p["attachment"] for p in req["contents"][0]["parts"] if "attachment" in p]
                if slots != list(range(len(attachments) + len(staged))) or any(
                        mime not in ("application/pdf", "image/webp") or not isinstance(data, bytes) or not data
                        for mime, data in attachments):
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
        line = {"at": now.astimezone(UTC).isoformat(timespec="seconds"), "model": model, "location": self.location,
                "price_date": p["starts_on"],
                "run": headers.get("x-run", "")[:200], "step": headers.get("x-step", "")[:200],
                "input": 0, "cached": 0, "answer": 0, "thinking": 0, "usd": 0.0}
        if scope is not None or "x-experiment" in headers:
            line["experiment"] = self.experiment_name
        if self.store.read(CONTROL).get("paused", False) is not False:
            return self.refuse("paused", line)
        base = f"{self.vertex}/publishers/google/models/{model}"
        if model in INPUT_LIMIT:
            url = f"{self.vertex}/decisions" if model == DECISION else f"{base}:embedContent"
            prompt = INPUT_LIMIT[model]
        else:
            files = [part for part in req["contents"][0]["parts"] if "inline_data" in part]
            if files and scope is not None:
                return text(403, "Managed readings cannot reference files by hash.")
            named = list(dict.fromkeys(part["inline_data"]["sha256"] for part in files))
            if lacking := [sha for sha in named if not self.bucket.has(sha)]:
                return missing(lacking)
            for part in files:
                ref = part.pop("inline_data")
                part["fileData"] = {"mimeType": ref["mime_type"], "fileUri": self.bucket.uri(ref["sha256"])}
            gen = req["generationConfig"]
            if "experiment" in line or "responseSchema" in gen or files or scope or "continuationToken" in req:
                # countTokens is only an estimate for pictures. Reserve the entire window, including schema,
                # every file and any continuation. Gemini 4 long decodes require v1beta1 from the first segment.
                prompt = CONTEXT
            else:
                count = json.dumps({"contents": req["contents"]}).encode()
                status, kind, got = self.request("POST", f"{base}:countTokens", count, self.vertex_headers(), 120)
                if status != 200:
                    self.refused_by_google(self.periods(now)[0], line["at"], status)
                    return status, {"Content-Type": kind}, got
                try:
                    counted = json.loads(got, object_pairs_hook=unique)
                    prompt = counted["totalTokens"]
                    if type(prompt) is not int or not 0 < prompt <= CONTEXT:
                        raise ValueError
                    breakdown(counted, "promptTokensDetails", prompt)
                except (ValueError, KeyError, TypeError, RecursionError):
                    return text(502, "Vertex AI gave no usable prompt count.")
            if model in SEGMENT and ("experiment" in line or "responseSchema" in gen
                                     or gen["maxOutputTokens"] > SEGMENT[model] or "continuationToken" in req):
                base = f"{self.long_decode}/publishers/google/models/{model}"
            url = f"{base}:generateContent"
        reply = self.dispatch(line, prompt, url, req, scope)
        if scope is None and model == EMBEDDING and self.location == "eu" and reply[0] == 404:
            # Only a definite EU rejection of this model allows a fresh admission against the global price.
            url = f"{self.global_vertex}/publishers/google/models/{model}:embedContent"
            return self.dispatch(line | {"location": "global"}, prompt, url, req)
        return reply

    def dispatch(self, line: dict, prompt: int, url: str, req: dict, scope: Dispatch | None = None) -> Reply:
        self.lapse(self.clock())
        attachments = scope.attachments if scope else ()
        if self.staged_media and isinstance(scope, Staged) and scope.files:
            for part in req["contents"][0]["parts"]:
                if "attachment" in part:
                    mime, uri = scope.files[part.pop("attachment")]
                    part["fileData"] = {"mimeType": mime, "fileUri": uri}
        payload = json.dumps(req, separators=(",", ":")).encode() if self.staged_media else json.dumps(req).encode()
        if self.staged_media and len(payload) > ASKED:
            return text(413, "Request too large.")
        gen = req.get("generationConfig", {})
        name = uuid.uuid4().hex
        for _ in range(RACES):
            now = self.clock()
            day, month = self.periods(now)
            p = price(self.prices, line["model"], now.astimezone(ZONE).date().isoformat(), line["location"])
            if p is None:
                return text(400, "The AI gateway has no current price for this model.")
            line = line | {"at": now.astimezone(UTC).isoformat(timespec="seconds"), "price_date": p["starts_on"]}
            worst = reservation(p, prompt, gen.get("maxOutputTokens", 0))
            control, version = self.store.snapshot(CONTROL)
            if control.get("paused", False) is not False:
                return self.refuse("paused", line)
            d, d_at = self.store.period(day, 0 if control.get("day") == day else None)
            m, m_at = self.store.period(month, 0 if control.get("month") == month else None)
            raised, before = bool(d.get("raised")), self.before(now, m)
            pilot = self.store.budget((control, version)) if "experiment" in line else None
            if self.periods(self.clock()) != (day, month) or (pilot and pilot[3] != version):
                continue
            limit, counts = self.limits(raised), {"day": d, "month": m}
            units = round(worst * UNITS)
            room = {k: round(limit[k] * UNITS) - round(c["spent_usd"] * UNITS) - round(before[k] * UNITS)
                    for k, c in counts.items()}
            if over := next((k for k in counts if units > room[k]), None):
                key = f"{day}-100{'-raised' if raised else ''}" if over == "day" else f"{month}-100"
                self.tell(key.replace("/", "-"), f"{over}-100", line["at"])
                return self.refuse(over, line)
            busy = any(units + round(c["held_usd"] * UNITS) > room[k] for k, c in counts.items())
            balances = {day: balance(d, worst, 0.0), month: balance(m, worst, 0.0)}
            hold = line | {"usd": worst, "day": day, "month": month,
                           "day_floor": d["spent_usd"], "month_floor": m["spent_usd"]}
            gate = {"paused": False, "day": day, "month": month}
            writes = [self.store.replace(day, balances[day], d_at),
                      self.store.replace(month, balances[month], m_at),
                      self.store.write(f"holds/{name}", hold)]
            if pilot is not None:
                paid, held, unchanged, _ = pilot
                needed = paid + units
                if needed > self.store.limit:
                    return self.refuse("experiment", line)
                busy |= needed + held > self.store.limit
                writes.append(self.store.bump(self.store.counter, {"spent": 0, "held": units}, unchanged))
                gate.update(pilot_guard(paid, held + units, self.store.account))
            # Firestore rejects the whole reservation if the owner paused first.
            writes.append(self.store.replace(CONTROL, gate, version))
            if busy:
                return text(429, BUSY, **{"Retry-After": str(WAIT)})
            headers = self.vertex_headers()
            if self.periods(self.clock()) != (day, month) or (done := self.store.commit(writes)) is None:
                continue
            snapshots: dict[str, Snapshot] = {doc: (balances[doc], {"updateTime": result["updateTime"]})
                                               for doc, result in zip((day, month), done[:2], strict=True)}
            if self.periods(self.clock()) == (day, month):
                break
            # The commit crossed Stockholm midnight. No paid request left the gateway. Give back all three
            # holds together, then obtain a fresh price and reservation before sending.
            if self.finish(name, hold, 0.0, snapshots) is None:
                raise StoreError("Cannot release a reservation at midnight")
        else:
            return text(429, BUSY, **{"Retry-After": str(WAIT)})
        if scope is not None:
            try:
                scope.reserve(line["model"], worst)
            except Exception:
                self.finish(name, hold, 0.0, snapshots)
                raise
        reply, tokens, usd = self.invoke(url, payload, headers, req, p, worst, "experiment" in line,
                                         attachments)
        status = reply[0]
        settled = self.settle(name, hold, line | tokens | {"status": status, "usd": usd}, snapshots, before["day"])
        if scope is not None:
            # Unknown usage keeps a worst-case budget hold, never report it as an actual charge.
            actual = None if tokens.get("unknown") or (not settled and not usd and status != 200) else usd
            input_count = tokens["input"] + tokens["cached"] if "input" in tokens else None
            output = tokens["answer"] + tokens["thinking"] if "answer" in tokens else None
            scope.receive(name, status, actual, reply[2] if status == 200 and actual is not None else None,
                          input_count, output)
        self.refused_by_google(day, line["at"], status)
        return reply

    def invoke(self, url: str, payload: bytes, headers: dict, req: dict, p: dict, worst: float,
               pilot: bool, attachments: Attachments = ()) -> tuple[Reply, dict, float]:
        """Only explicit free failures release a reservation without usage. Transport failures have no receipt."""
        try:
            send = partial(self.request, attachments=attachments) if attachments else self.request
            status, kind, got = send("POST", url, payload, headers, 900)
        except (OSError, HTTPException) as e:
            return (text(502, f"The AI gateway got no answer from Vertex AI ({type(e).__name__}). Try again."),
                    {"unknown": True}, worst)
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
        legacy = model not in INPUT_LIMIT and not pilot and "responseSchema" not in gen
        invalid = invalid_success() if pilot else text(502, "Vertex AI returned no usable usage.")
        try:
            data = json.loads(got, object_pairs_hook=unique)
        except (ValueError, RecursionError):
            return invalid, {"unknown": True}, worst
        feedback = data.get("promptFeedback") if isinstance(data, dict) else None
        blocked = ((model == DECISION and isinstance(data, dict) and bool(data.get("prompt_feedback")))
                   or (model not in INPUT_LIMIT and isinstance(feedback, dict) and bool(feedback.get("blockReason"))))
        if pilot and model not in INPUT_LIMIT and isinstance(data, dict) and isinstance(data.get("candidates"), list):
            blocked |= any(isinstance(c, dict) and c.get("finishReason") in (
                "SAFETY", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "IMAGE_SAFETY", "MODEL_ARMOR")
                           for c in data["candidates"])
        if blocked:
            reply = text(422, "Vertex AI blocked the request.")
        try:
            usage = measured(model, data, gen.get("maxOutputTokens", 0))
            tokens, usd = cost(p, usage)
        except (ValueError, KeyError, TypeError, AttributeError):
            # Legacy generation clients already handle the raw answer, including a missing usageMetadata.
            return (reply if blocked or legacy else invalid), {"unknown": True}, worst
        if "cache_write" in p:
            tokens["cache_bound"] = True
        if round(usd * UNITS) > round(worst * UNITS):
            # Only a plain, first, non-pilot prompt relies on countTokens. Keep a higher valid bill in full.
            tokens["over_hold"] = True
        if model in INPUT_LIMIT and not blocked:
            try:
                reply = text_answer(model, req, data, usage["promptTokenCount"])
            except (ValueError, TypeError, KeyError):
                reply = invalid_success(usage) if pilot else text(502, "Vertex AI returned an invalid answer.")
        elif pilot and not blocked and not generation_segment(data, req):
            reply = invalid_success(usage)
        return reply, tokens, usd

    def refused_by_google(self, day: str, at: str, status: int) -> None:
        """Vertex AI's 401 or 403 is Google refusing the AI gateway's account or its permission, which every request
        meets until the owner acts: the phone is told once a day. The answer still goes back to the caller unchanged."""
        if status in (401, 403):
            self.tell(f"{day}-provider".replace("/", "-"), "provider", at)

    def files(self, method: str, sha: str, body: bytes) -> Reply:
        """GET says whether the AI gateway has the file sha. PUT hands its bytes over. POST {"pieces": [sha256, ...]}
        joins files it has, in that order, into it. A file is kept only under the sha256 of its bytes."""
        if not is_sha(sha):
            return text(404, "Not here.")
        if method == "GET":
            has = self.bucket.has(sha)
            return text(200 if has else 404, f"The AI gateway {'has' if has else 'does not have'} the file {sha}.")
        if method == "PUT":
            if (got := hashlib.sha256(body).hexdigest()) != sha:
                return text(400, f"These bytes hash to {got}, not to {sha}: a file is kept only under its own sha256.")
            self.bucket.put(sha, body)
            return text(201, f"The AI gateway has the file {sha}.")
        try:
            pieces = json.loads(body)["pieces"]
        except (ValueError, KeyError, TypeError):
            return text(400, 'POST /files/<sha256> takes {"pieces": [sha256, ...]}.')
        whole = hashlib.sha256()
        for piece in pieces:
            raw = self.bucket.read(piece) if is_sha(piece) else None
            if raw is None:
                return missing([str(piece)])
            whole.update(raw)
        if (got := whole.hexdigest()) != sha:
            return text(400, f"The pieces hash to {got}, not to {sha}: a file is kept only under its own sha256.")
        self.bucket.join(sha, pieces)
        return text(201, f"The AI gateway has the file {sha}.")

    def finish(self, name: str, hold: dict, usd: float, snapshots: dict[str, Snapshot] | None,
               line: dict | None = None) -> float | None:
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
            if hold.get("experiment") == self.experiment_name:
                paid, held, version, gate = self.store.budget()
                units = round(worst * UNITS)
                debit = round(usd * UNITS)
                if held < units or debit > units:
                    return None
                writes.append(self.store.bump(self.store.counter, {"held": -units, "spent": debit}, version))
                mirror = pilot_guard(paid + debit, held - units, self.store.account)
                writes.append(self.store.replace(CONTROL, mirror, gate))
            if self.store.commit(writes):
                return balances[day]["spent_usd"]
            if not self.store.read(f"holds/{name}"):
                return None
            snapshots = None
        return None

    def settle(self, name: str, hold: dict, line: dict, snapshots: dict[str, Snapshot] | None = None,
               prior: float | None = None) -> bool:
        """Lapse and ordinary receipts use the same warning threshold. A failed settlement keeps its hold."""
        try:
            if "kr" in hold and "usd" not in hold:
                # A pre-dollar hold never reserved USD. Its lapse cannot write either USD balance.
                return self.store.commit([self.store.remove(f"holds/{name}"),
                                          self.store.write(f"lines/{name}", line)]) is not None
            spent = self.finish(name, hold, line["usd"], snapshots, line)
            if spent is not None:
                if line["usd"] > 0:
                    self.warn(hold["day"], hold["month"], spent, line["at"], prior)
                return True
            why = "its hold had lapsed, or Firestore refused the commit"
        except Exception as e:
            # Even a malformed Firestore response after dispatch must not trigger a retry of the paid operation.
            why = type(e).__name__
        print(f"a request's real cost was not counted, its worst case is: {why}", file=sys.stderr, flush=True)
        return False

    def warn(self, day: str, month: str, spent: float, at: str, prior: float | None) -> None:
        try:
            if prior is None:   # a lapsed hold has no admission snapshot in this process
                prior = self.before(datetime.fromisoformat(at), self.store.read(month))["day"]
            if spent + prior >= TOLD_AT * self.day:
                raised = bool(self.store.read(day).get("raised"))
                if spent + prior >= TOLD_AT * self.limits(raised)["day"]:
                    self.tell(f"{day}-80{'-raised' if raised else ''}".replace("/", "-"), "day-80", at)
        except Exception as e:
            # A notification failure must never turn a completed operation into a paid retry.
            print(f"the daily warning could not be checked: {type(e).__name__}", file=sys.stderr, flush=True)

    def lapse(self, now: datetime) -> None:
        """Counts each hold as old as LAPSE as spent at its worst case, with a line that says it lapsed: no request
        holds it any more, and its request may have reached Vertex AI. A hold of the code before, in kronor, holds no
        worst case in dollars, and its line then counts as before() counts it."""
        start = (now - timedelta(seconds=LAPSE)).astimezone(UTC).isoformat(timespec="seconds")
        for name, hold in self.store.query("holds", "LESS_THAN_OR_EQUAL", start):
            if (hold.get("experiment") == MANAGED) != (self.experiment_name == MANAGED):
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
        headers = {"X-AI-Gateway": "refused"}
        if not self.pilot:
            headers["X-Estim-Admission"] = why
        return text(429, f"{WHY[why]} {STOP}", **headers)

    def tell(self, key: str, level: str, at: str) -> None:
        """Claim a notice before dispatch. Release the claim on a send error so a later request can retry.
        Either acknowledgement may be lost. A notice that fails never fails the request."""
        try:
            if not self.store.claim(f"notices/{key}", at):
                return
            told = {"ref": "main", "inputs": {"level": level, "gateway": self.name}}
            try:
                status, _, _ = self.request("POST", self.github, json.dumps(told).encode(),
                                    {"Authorization": f"Bearer {self.github_token}",
                                     "Accept": "application/vnd.github+json"}, 15)
                if status != 204:
                    raise StoreError(f"GitHub answered {status}")
            except Exception:
                self.store.drop(f"notices/{key}")
                raise
        except Exception as e:
            print(f"the phone was not told {level}: {type(e).__name__}", file=sys.stderr, flush=True)

    def page(self) -> str:
        now = self.clock()
        day, month = self.periods(now)
        d, m, paused = self.store.read(day), self.store.read(month), self.store.read(CONTROL).get("paused")
        limit, before = self.limits(bool(d.get("raised"))), self.before(now, m)
        runs: dict[str, dict[str, list]] = {}     # run -> step -> [asked, refused, dollars], in the order first seen
        since = (now - timedelta(minutes=15)).astimezone(UTC).isoformat(timespec="seconds")
        for _, x in sorted(self.store.query("lines", "GREATER_THAN_OR_EQUAL", since), key=lambda x: x[1].get("at", "")):
            s = runs.setdefault(x.get("run", ""), {}).setdefault(x.get("step", ""), [0, 0, 0.0])
            s[1 if x.get("refused") else 0] += 1
            s[2] += x.get("usd", 0.0)
        rows = "".join(f"<tr><th colspan=4>{html.escape(r or 'no run named')}</th></tr>"
                       + "".join(f"<tr><td>{html.escape(st)}</td><td>{n}</td><td>{no or ''}</td><td>{dollars(k)}</td>"
                                 "</tr>" for st, (n, no, k) in steps.items())
                       for r, steps in runs.items())

        def meter(name: str, spent: float, lim: float) -> str:
            return (f"<h2>{name}</h2><p class=big>{dollars(spent)} <span>of {dollars(lim)}</span></p>"
                    f"<meter min=0 max={lim} high={TOLD_AT * lim} value={spent}></meter>")

        held = d.get("held_usd", 0.0)

        raise_form = ("<p>Today's limit is raised once.</p>" if d.get("raised") else
                      f"<form method=post action=/raise><button>Raise today's limit by {dollars(self.step)}</button>"
                      "</form>")
        toggle = ("<form method=post action=/resume><button>Resume</button></form>" if paused else
                  "<form method=post action=/pause><button>Pause</button></form>")
        return (PAGE.format(state="Paused" if paused else "Open")
                + meter("Today", d.get("spent_usd", 0.0) + before["day"], limit["day"])
                + (f"<p>{dollars(held)} held for requests not yet answered</p>" if held > 0.005 else "")
                + meter("This month", m.get("spent_usd", 0.0) + before["month"], limit["month"])
                + "<h2>Last 15 minutes</h2>"
                + (f"<table><tr><td>Step</td><td>Asked</td><td>Refused</td><td>Cost</td></tr>{rows}</table>"
                   if rows else "<p>No requests.</p>")
                + toggle + raise_form
                + f"<p class=small>{now.astimezone(ZONE):%Y-%m-%d %H:%M}</p>")

    def handle(self, method: str, path: str, headers: Mapping[str, str] | Message,
               body: Callable[[int], bytes | None]) -> Reply:
        """Every route. Callers present AI_GATEWAY_TOKEN as a bearer token; the page takes the cookie set by signing in
        with PAGE_KEY. body(most) reads the request's body, or gives None when it is longer than most bytes: a caller's
        is read only once its token is checked."""
        h = {k.lower(): v for k, v in headers.items()}
        path = urllib.parse.urlsplit(path).path
        if path.startswith(("/generate/", "/decisions/", "/embed/", "/experiment/", "/files/")) or path == "/name":
            if not hmac.compare_digest(h.get("authorization", "").encode(), f"Bearer {self.caller}".encode()):
                return text(401, "The AI gateway needs the caller's token, AI_GATEWAY_TOKEN, as a bearer token.")
            experiments = [v for k, v in headers.items() if k.lower() == "x-experiment"]
            if experiments and experiments != [EXPERIMENT]:
                return text(400, "The AI gateway does not support this experiment.")
            if method == "GET" and path == "/name":
                return text(200, self.name)
            if path.startswith("/experiment/"):
                if method == "GET" and path == f"/experiment/{EXPERIMENT}":
                    return self.experiment()
                return text(404, "Not here.")
            if not self.pilot:
                return text(403, "A scoped reading is required.")
            most = PIECE if path.startswith("/files/") else ASKED
            if (raw := body(most)) is None:
                return text(413, f"The AI gateway takes at most {most} bytes in one request here.")
            if method == "POST" and path.startswith(("/generate/", "/decisions/", "/embed/")):
                route, model = path[1:].split("/", 1)
                return self.ask(route, model, raw, h)
            if method in ("GET", "PUT", "POST") and path.startswith("/files/"):
                return self.files(method, path.removeprefix("/files/"), raw)
        if method == "GET" and path == "/version":
            return text(200, self.commit)
        if method == "POST" and path == "/login":
            given = urllib.parse.parse_qs((body(FORM) or b"").decode()).get("key", [""])[0]
            if not hmac.compare_digest(given.encode(), self.key.encode()):
                return 303, {"Location": "/"}, b""
            return 303, {"Location": "/", "Set-Cookie": f"gateway={urllib.parse.quote(self.key)}; Path=/; "
                         "Max-Age=31536000; HttpOnly; Secure; SameSite=Strict"}, b""
        cookie = SimpleCookie(h.get("cookie", "")).get("gateway")
        owner = cookie is not None and hmac.compare_digest(urllib.parse.unquote(cookie.value).encode(),
                                                           self.key.encode())
        if method == "GET" and path == "/":
            page = self.page() if owner else PAGE.format(state="Sign in") + LOGIN
            return 200, {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store"}, page.encode()
        if method == "POST" and path in ("/pause", "/resume", "/raise") and owner:
            day, _ = self.periods(self.clock())
            self.store.put(*((day, {"raised": True}) if path == "/raise" else (CONTROL, {"paused": path == "/pause"})))
            return 303, {"Location": "/"}, b""
        return text(404, "Not here.")


PAGE = """<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width,
initial-scale=1"><meta http-equiv=refresh content=60><title>AI gateway</title><style>
*{{box-sizing:border-box}} :root{{color-scheme:light dark;font:16px/1.4 system-ui,sans-serif}}
body{{max-width:32rem;margin:0 auto;padding:1rem}}
h1{{font-size:1.4rem}} h2{{font-size:1rem;margin:1.4rem 0 .2rem}} .big{{font-size:1.6rem;margin:0}}
.big span{{font-size:1rem;opacity:.7}} meter{{width:100%;height:1.2rem}} table{{width:100%;border-collapse:collapse}}
td,th{{text-align:left;padding:.2rem .3rem;border-bottom:1px solid #8884;font-size:.9rem;overflow-wrap:anywhere}}
th{{padding-top:.7rem}} td:last-child{{text-align:right;white-space:nowrap}}
button,input{{font:inherit;padding:.6rem 1rem;margin:.8rem 0 0;width:100%}} .small{{opacity:.6;font-size:.8rem}}
</style><h1>AI gateway: {state}</h1>"""
LOGIN = ("<form method=post action=/login><input type=password name=key autocomplete=current-password "
         "placeholder=\"Page key\"><button>Sign in</button></form>")


def main() -> None:
    gateway = Gateway(os.environ)

    class Handler(BaseHTTPRequestHandler):
        def answer(self):
            length = self.headers.get("Content-Length") or "0"
            try:
                if not length.isdecimal():
                    status, headers, out = text(400, "Content-Length is the length of the body, a whole number.")
                else:
                    status, headers, out = gateway.handle(
                        self.command, self.path, self.headers,
                        lambda most: self.rfile.read(int(length)) if int(length) <= most else None)
            except (StoreError, OSError, ValueError, KeyError) as e:
                detail = type(e).__name__
                if gateway.pilot and self.path.startswith("/generate/"):
                    detail = f"{self.command} {urllib.parse.urlsplit(self.path).path}: {detail}: {e}"
                print(detail, file=sys.stderr, flush=True)
                status, headers, out = text(503, "The AI gateway cannot count this request now. Try again later.")
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        do_GET = do_POST = do_PUT = answer

        def log_message(self, format, *args):
            pass

    ThreadingHTTPServer(("", int(os.environ.get("PORT") or 8080)), Handler).serve_forever()


if __name__ == "__main__":
    main()
