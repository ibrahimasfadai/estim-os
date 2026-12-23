"""The cloud around the AI gateway, faked for the tests and a local run: the Firestore calls the AI gateway makes, as
the Firestore emulator answers them; the metadata server's token; the Cloud Storage bucket of the files; Vertex AI's
countTokens and generateContent, which read a file named by a gs:// URI from that bucket, and the Decisions and
embedContent endpoints for text.
Like Google, it refuses a request that lacks what Google needs (Cloud.refusal). Cloud.handle answers every other
request. For the private services, Bucket holds a firm's originals as the API writes them and Private is the cloud the
services meet; ./dev and tests/test_managed_service.py start the product on the two, each with the model's answers to
an invented tender (stored and invented). The tests route urlopen to both, and

    python ai_gateway/fake.py 8799

serves it, for an AI gateway started with FIRESTORE_HOST, STORAGE_HOST, VERTEX_HOST and TOKEN_URL pointing there."""
import base64
import email.message
import hashlib
import io
import json
import math
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.response
from collections.abc import Callable, Mapping
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TENDER = Path(__file__).resolve().parents[1] / "tests/tender/Kv Granen"    # what ./dev uploads: stored answers it


def prompt_tokens(body: dict) -> int:
    schema = body.get("generationConfig", {}).get("responseSchema")
    return (len(json.dumps(body.get("contents"))) + (len(json.dumps(schema)) if schema else 0)) // 4


def example(node: dict):
    """A small, empty example with every required field of a reader schema. Never invent tender facts."""
    kind = node["type"]
    if kind == "OBJECT":
        return {k: example(node["properties"][k]) for k in node.get("required", [])}
    if kind == "ARRAY":
        if int(node.get("minItems", 0)):
            raise ValueError("The empty fixture cannot supply rows.")
        return []
    if kind == "STRING":
        if "enum" in node:
            return node["enum"][0]
        return {"date": "2000-01-01", "date-time": "2000-01-01T00:00:00Z",
                "time": "00:00:00", "duration": "0s"}.get(node.get("format", ""), "")
    if kind == "BOOLEAN":
        return False
    value = max(node.get("minimum", -math.inf), min(0, node.get("maximum", math.inf)))
    if kind == "INTEGER":
        value = math.ceil(node["minimum"]) if "minimum" in node else math.floor(value)
        if value > node.get("maximum", math.inf):
            raise ValueError
    return value


def answer(body: dict) -> tuple[int, dict]:
    """An empty answer, a tenth of the prompt cached and some thinking."""
    config = body.get("generationConfig", {})
    try:
        text = json.dumps(example(config["responseSchema"])) if "responseSchema" in config else "{}"
    except (KeyError, TypeError, ValueError):
        return 400, {"error": {"status": "INVALID_ARGUMENT"}}
    prompt = prompt_tokens(body)
    out = min(440, config.get("maxOutputTokens", 440))
    usage = {"promptTokenCount": prompt, "cachedContentTokenCount": prompt // 10, "candidatesTokenCount": min(40, out),
             "thoughtsTokenCount": max(0, out - 40), "totalTokenCount": prompt + out}
    return 200, {"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}],
                 "usageMetadata": usage, "modelVersion": "fake"}


def ref(i: int) -> dict:
    """The line of the invented tender's document i that its work rests on."""
    return {"d": f"D{i}", "p": 1, "line": 1, "endLine": 1, "q": f"Installera {i} uttag"}


def outline(i: int) -> dict:
    return {"nr": f"{i}.1", "sec": str(i), "name": f"Uttag hus {i}", "krav": [f"K{i}"]}


def reply(step: str, request: dict) -> dict:
    if step == "list-1":
        text = request["contents"][0]["parts"][1]["text"]
        docs = [i for i in (1, 2) if f"--- D{i} sida 1" in text]
        return {"docs": [{"id": f"D{i}", "name": f"Hus {i}", "short": f"H{i}", "group": "EL",
                          "type": "Beskrivning", "relevant": True, "pages": [{"p": 1, "summary": f"Hus {i}"}]}
                         for i in docs],
                "krav": [{"cat": "arbete", "text": f"Montera i hus {i}", "refs": [ref(i)]} for i in docs],
                "sidor": [{"d": f"D{i}", "p": 1, "summary": "Uttag", "bild": False, "form": i == 2} for i in docs],
                "tallies": []}
    if step == "form-1":
        return {"form": [{"section": "Pris", "label": "Uttag", "kind": "price", "unit": "kr", "refs": [ref(2)],
                          "answer": None, "cell": f"B{i}"} for i in (3, 4)]}
    if step == "frame":
        return {"meta": {"name": "Husen", "client": "", "kind": "", "deadline": "", "contract": "", "role": "",
                         "kpi": {"label": "hus", "count": 2}},
                "overview": {"scopeIn": [], "scopeOut": [], "lead": ""}, "crew": {"mont": 2, "hoursPerWeek": 40},
                "sections": [{"k": str(i), "name": f"Hus {i}"} for i in (1, 2)],
                "tables": [], "fill": [], "outline": [outline(1), outline(2)], "aside": [],
                "pages": {"all": [], "sections": [{"k": str(i), "pages": [{"d": f"D{i}", "p": [1]}]}
                                                  for i in (1, 2)]}}
    if step == "review":
        return {"flags": [], "checklist": [{"id": "C1", "label": "Uttag", "state": "med",
                                            "posts": ["1.1", "2.1"], "refs": [ref(1), ref(2)]}]}
    i = int(step[-1])
    return {"posts": [{**outline(i), "q": i, "unit": "st", "t": 2, "lvl": "B", "refs": [ref(i)]}],
            "products": [{"id": "P1", "code": "", "name": "Uttag", "q": i, "unit": "st", "materialIds": [],
                          "lvl": "B", "refs": [ref(i)], "posts": [f"{i}.1"]}],
            "tallies": [{"what": "Uttag", "n": i, "how": "Angivet", "src": ref(i), "refs": [ref(i)],
                         "guide": None, "posts": [f"{i}.1"]}]}


def model_step(body: dict) -> str:
    """The reading's step, told by the fields its answer must have."""
    fields = body["generationConfig"]["responseSchema"]["properties"]
    if "sidor" in fields:
        return "list-1"
    if "form" in fields:
        return "form-1"
    if "outline" in fields:
        return "frame"
    if "posts" in fields:
        ram = json.loads(body["contents"][0]["parts"][-2]["text"].partition("\n")[2])
        return "posts-" + next(o["sec"] for o in ram["outline"] if ram["krav"][0]["id"] in o["krav"])
    assert "checklist" in fields, fields.keys()
    return "review"


def invented(body: dict) -> tuple[int, dict]:
    """The model's answers to the invented tender in tests/tender."""
    from pipeline import fast_extract  # the deploy check mounts this file alone, without the pipeline

    step = model_step(body)
    result = reply(step, body)
    if step == "list-1":
        text = body["contents"][0]["parts"][1]["text"]
        if "--- D1 sida 2" in text:
            doc = next(d for d in result["docs"] if d["id"] == "D1")
            doc["pages"].append(dict(p=2, summary="Villkor"))
            result["sidor"].append(dict(d="D1", p=2, summary="Villkor", bild=False, form=False))
        if "--- D1 sida 1" in text:
            result["tallies"].append(dict(what="Uttag hus 1", n=1, how="Angivet", src=ref(1), refs=[], posts=[],
                                          guide=None))
        result = fast_extract.compact("extract_fast", result, quality=True)
    return said(result)


def said(result: dict) -> tuple[int, dict]:
    return 200, {"candidates": [{"content": {"parts": [{"text": json.dumps(result)}]}, "finishReason": "STOP"}],
                 "usageMetadata": {"promptTokenCount": 11, "candidatesTokenCount": 2, "totalTokenCount": 13}}


def stored(body: dict) -> tuple[int, dict]:
    """The model's answers to ./dev's tender, from the file beside it, and Google's 400 to a tender it does not know,
    which stops that reading at once. A list step gets what the answers say of the pages it shows."""
    answers = json.loads(TENDER.with_name(f"{TENDER.name}.json").read_text())
    step, _, section = model_step(body).partition("-")
    if step == "posts":
        return said(answers["posts"][section])
    if step != "list":
        return said(answers[step])
    text = "".join(part.get("text", "") for part in body["contents"][0]["parts"])
    if TENDER.name not in text:
        return 400, {"error": {"code": 400, "status": "INVALID_ARGUMENT", "message": "Not the invented tender."}}
    pages = [s for s in answers["list"]["sidor"] if f"--- {s['d']} sida {s['p']}" in text]
    shown = {(s["d"], s["p"]) for s in pages}
    return said({"sidor": pages, "docs": [d for d in answers["list"]["docs"] if d["id"] in {d for d, _ in shown}],
                 "krav": [k for k in answers["list"]["krav"] if (k["refs"][0]["d"], k["refs"][0]["p"]) in shown],
                 "tallies": [t for t in answers["list"]["tallies"] if (t["src"]["d"], t["src"]["p"]) in shown]})


def decide(body: dict) -> tuple[int, dict]:
    questions = body.get("questions")
    if (body.get("model") != "gemini-decision-2" or not isinstance(body.get("input"), str) or not body["input"].strip()
            or not isinstance(questions, dict) or not 1 <= len(questions) <= 1000
            or any(not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", k) or not isinstance(q, dict) or q.get("type") != "noul"
                   or not isinstance(q.get("instructions"), str) or not q["instructions"].strip()
                   for k, q in questions.items())):
        return 400, {"error": {"status": "INVALID_ARGUMENT"}}
    prompt = max(1, len(json.dumps(body, ensure_ascii=False)) // 4)
    answers = {k: {"type": "noul", "noul": 0.1 if i % 2 else 0.9, "confidence": 0.9}
               for i, k in enumerate(questions)}
    return 200, {"answers": answers,
                 "usage": {"total_input_tokens": prompt, "total_output_tokens": 0, "total_tokens": prompt}}


def embed(body: dict) -> tuple[int, dict]:
    [part] = body["content"]["parts"]
    raw = part["text"].encode()
    prompt = max(1, len(raw) // 4)
    vector = [(n - 128) / 4096 for n in hashlib.shake_256(raw).digest(3072)]
    return 200, {"embedding": {"values": vector}, "truncated": False,
                 "usageMetadata": {"promptTokenCount": prompt, "totalTokenCount": prompt}}


def in_two(model: Callable[[dict], tuple[int, dict]], again: bool = False) -> Callable[[dict], tuple[int, dict]]:
    """model, its answer given in two segments as Gemini 4 gives an answer longer than one segment of 65,536 tokens. The
    first holds the first half of the text and ends with the finish reason CONTINUATION and a continuationToken; the
    same request with that token at its top level gets the rest, which ends as the model's answer ends. Each segment
    counts its own answer. Thinking fills the first segment. The next prompt includes all its decoded tokens.
    With again, each segment holds the whole text,
    as a model would that gave each segment as a JSON answer of its own. A second segment that ends with MAX_TOKENS
    carries a token too, as Gemini's does; like any token this model did not give for the same request as one that
    continues it, it gets a 400."""
    def segment(body: dict) -> tuple[int, dict]:
        body = body.copy()
        token = body.pop("continuationToken", None)
        same = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
        if token not in (None, same):
            return 400, {"error": {"code": 400, "status": "INVALID_ARGUMENT", "message": "Invalid continuation token."}}
        status, out = model(body)
        limit = body.get("generationConfig", {}).get("maxOutputTokens", 131072)
        if status != 200 or limit <= 65536:
            return status, out
        whole, usage = out["candidates"][0], out["usageMetadata"]
        text = "".join(part.get("text") or "" for part in whole["content"]["parts"])
        first = token is None
        prompt = usage["promptTokenCount"] + (0 if first else 65536)
        reply = min(65536 if first else limit - 65536, (usage["candidatesTokenCount"] + int(first)) // 2)
        thinking = 65536 - reply if first else limit - 65536 - reply
        if not first and whole["finishReason"] != "MAX_TOKENS":
            thinking = min(thinking, usage.get("thoughtsTokenCount", 0) // 2)
        half = {"promptTokenCount": prompt, "candidatesTokenCount": reply, "thoughtsTokenCount": thinking,
                "totalTokenCount": prompt + reply + thinking}
        piece = text if again else text[:len(text) // 2] if first else text[len(text) // 2:]
        if first:
            ends = {"finishReason": "CONTINUATION", "continuationToken": same}
        else:
            ends = {"finishReason": whole["finishReason"]} | (
                {"continuationToken": f"cut-{same}"} if whole["finishReason"] == "MAX_TOKENS" else {})
        return 200, out | {"candidates": [{"content": {"role": "model", "parts": [{"text": piece}]}} | ends],
                           "usageMetadata": usage | half}
    return segment


class Site:
    """What answers in Google's place: refusal is Google's no to a request that lacks what it needs, or None, and
    handle answers every other request."""
    def refusal(self, method: str, url: str, headers: Mapping[str, str]) -> tuple[int, dict | bytes] | None:
        raise NotImplementedError

    def handle(self, method: str, url: str, body: bytes | None) -> tuple[int, dict | list | bytes]:
        raise NotImplementedError

    def urlopen(self, req: urllib.request.Request, timeout: float | None = None):
        """urllib.request.urlopen, answered by this site."""
        data = req.data if isinstance(req.data, bytes) else None
        status, out = (self.refusal(req.get_method(), req.full_url, dict(req.header_items()))
                       or self.handle(req.get_method(), req.full_url, data))
        raw = out if isinstance(out, bytes) else json.dumps(out).encode()
        headers = email.message.Message()
        headers["Content-Type"] = "application/json"
        if status >= 400:
            raise urllib.error.HTTPError(req.full_url, status, "fake", headers, io.BytesIO(raw))
        return urllib.response.addinfourl(io.BytesIO(raw), headers, req.full_url, status)


class Cloud(Site):
    def __init__(self, model: Callable[[dict], tuple[int, dict]] = answer):
        self.model = model
        self.tokens: Callable[[dict], int] = prompt_tokens
        self.decide, self.embed = decide, embed
        self.docs: dict[str, dict] = {}      # Firestore: document name -> fields as Firestore values
        self.times: dict[str, str] = {}      # Firestore: document name -> the time a commit last changed it
        self.commits = 0
        self.objects: dict[str, bytes] = {}  # Cloud Storage: <bucket>/<object> -> its bytes
        self.asked: list[dict] = []          # each paid model request as Vertex AI got it
        self.issued: dict[str, float] = {}   # the metadata server: each access token it gave -> when it expires
        self.lifetime = 3600                 # seconds an access token lasts
        self.lock = threading.Lock()

    def refusal(self, method: str, url: str, headers: Mapping[str, str]) -> tuple[int, dict | bytes] | None:
        """Google's answer to a request that lacks what it needs, or None. The metadata server takes GET alone, with
        Metadata-Flavor: Google; Vertex AI, Firestore and Cloud Storage take a bearer token the metadata server gave
        and that has not expired."""
        path = urllib.parse.urlsplit(url).path
        h = {k.lower(): v for k, v in headers.items()}
        if "/computeMetadata/" in path:
            if method != "GET":
                return 405, b"Method not allowed"
            return None if h.get("metadata-flavor") == "Google" else (403, b"Missing Metadata-Flavor:Google header.")
        auth = h.get("authorization", "")
        with self.lock:
            if auth.startswith("Bearer ") and self.issued.get(auth.removeprefix("Bearer "), 0.0) > time.time():
                return None
        if "/storage/v1/b/" in path:
            why = ("authError", "Invalid Credentials") if auth else ("required", "Login Required")
            return 401, {"error": {"errors": [{"domain": "global", "reason": why[0], "message": why[1],
                                               "locationType": "header", "location": "Authorization"}],
                                   "code": 401, "message": why[1]}}
        return 401, {"error": {"code": 401, "status": "UNAUTHENTICATED", "message": "Request had invalid "
                               "authentication credentials. Expected OAuth 2 access token, login cookie or other valid "
                               "authentication credential."}}

    def handle(self, method: str, url: str, body: bytes | None) -> tuple[int, dict | list | bytes]:
        path = urllib.parse.urlsplit(url).path
        if "/computeMetadata/" in path:
            with self.lock:
                token = f"fake-google-token-{len(self.issued) + 1}"
                self.issued[token] = time.time() + self.lifetime
            return 200, {"access_token": token, "expires_in": self.lifetime, "token_type": "Bearer"}
        if "/storage/v1/b/" in path:
            with self.lock:
                return self.storage(method, url, body or b"")
        if path.endswith(("/decisions", "/gemini-embedding-2:embedContent")):
            req = json.loads(body or b"{}")
            self.asked.append(req)
            return self.decide(req) if path.endswith("/decisions") else self.embed(req)
        if path.endswith((":countTokens", ":generateContent")):
            req = json.loads(body or b"{}")
            if path.endswith(":generateContent"):
                self.asked.append(json.loads(body or b"{}"))
                thinking = req.get("generationConfig", {}).get("thinkingConfig", {})
                levels = ["LOW", "MEDIUM", "HIGH"]
                if path.endswith(("/gemini-4-neon:generateContent", "/gemini-4-hydrogen:generateContent")):
                    levels.append("XHIGH")
                if "thinkingLevel" in thinking and thinking["thinkingLevel"] not in levels:
                    return 400, {"error": {"status": "INVALID_ARGUMENT"}}
            if lacking := self.read_files(req):
                return 400, {"error": {"code": 400, "status": "INVALID_ARGUMENT", "message": f"No {lacking}."}}
            return (200, {"totalTokens": self.tokens(req)}) if path.endswith(":countTokens") else self.model(req)
        name = path.split("/v1/", 1)[1]
        with self.lock:
            if path.endswith(":commit"):
                return self.commit(json.loads(body or b"{}")["writes"])
            if path.endswith(":runQuery"):
                q = json.loads(body or b"{}")["structuredQuery"]
                f, coll = q["where"]["fieldFilter"], q["from"][0]["collectionId"]
                field, value = f["field"]["fieldPath"], f["value"]["stringValue"]
                within = {"GREATER_THAN_OR_EQUAL": str.__ge__, "LESS_THAN_OR_EQUAL": str.__le__}[f["op"]]
                root = name.removesuffix(":runQuery")
                found = [{"document": {"name": n, "fields": d, "updateTime": self.times[n]}}
                         for n, d in self.docs.items()
                         if n.startswith(f"{root}/{coll}/") and field in d and within(d[field]["stringValue"], value)]
                return 200, found or [{"readTime": "now"}]
            if name in self.docs:
                return 200, {"name": name, "fields": self.docs[name], "updateTime": self.times[name]}
            return 404, {"error": {"code": 404, "status": "NOT_FOUND"}}

    def storage(self, method: str, url: str, body: bytes) -> tuple[int, dict | bytes]:
        """The Cloud Storage JSON API calls the AI gateway makes: an object's metadata or bytes, a simple upload, and
        compose."""
        parts = urllib.parse.urlsplit(url)
        query = urllib.parse.parse_qs(parts.query)
        bucket, _, name = parts.path.split("/storage/v1/b/", 1)[1].partition("/o")
        name = name.removeprefix("/")
        if parts.path.startswith("/upload/"):
            self.objects[f"{bucket}/{query['name'][0]}"] = body
            return 200, {"name": query["name"][0], "size": str(len(body))}
        if method == "POST" and name.endswith("/compose"):
            sources = [f"{bucket}/{s['name']}" for s in json.loads(body)["sourceObjects"]]
            if any(s not in self.objects for s in sources):
                return 404, {"error": {"code": 404, "message": "No such object."}}
            self.objects[f"{bucket}/{name.removesuffix('/compose')}"] = b"".join(self.objects[s] for s in sources)
            return 200, {"name": name.removesuffix("/compose")}
        if f"{bucket}/{name}" not in self.objects:
            return 404, {"error": {"code": 404, "message": "No such object."}}
        raw = self.objects[f"{bucket}/{name}"]
        return (200, raw) if query.get("alt") == ["media"] else (200, {"name": name, "size": str(len(raw))})

    def read_files(self, req: dict) -> str:
        """Puts each file the request names by a gs:// URI in as the bytes the bucket holds, as Vertex AI reads it.
        The URI of a file the bucket lacks, or ""."""
        for c in req.get("contents") or []:
            for p in c.get("parts") or []:
                if "fileData" in p:
                    uri = p["fileData"]["fileUri"]
                    if uri.removeprefix("gs://") not in self.objects:
                        return uri
                    p["inline_data"] = {"mime_type": p.pop("fileData")["mimeType"],
                                        "data": base64.b64encode(self.objects[uri.removeprefix("gs://")]).decode()}
        return ""

    def commit(self, writes: list[dict]) -> tuple[int, dict]:
        """Every write's precondition is checked before any write is applied, and a failed one fails the whole commit
        with the status the Firestore emulator gives it. A document's update time moves only when a write changes it."""
        for w in writes:
            name, pre = w.get("delete") or w["update"]["name"], w.get("currentDocument", {})
            if pre.get("exists") is False and name in self.docs:
                return 409, {"error": {"code": 409, "status": "ALREADY_EXISTS"}}
            if pre.get("exists") is True and name not in self.docs:
                return 404, {"error": {"code": 404, "status": "NOT_FOUND"}}
            if "updateTime" in pre and self.times.get(name) != pre["updateTime"]:
                return 400, {"error": {"code": 400, "status": "FAILED_PRECONDITION"}}
        self.commits += 1
        now = f"2026-01-01T00:00:00.{self.commits:06d}Z"
        results = []
        for w in writes:
            if "delete" in w:
                self.docs.pop(w["delete"], None)
                self.times.pop(w["delete"], None)
                results.append({})
                continue
            name = w["update"]["name"]
            before = json.dumps(self.docs.get(name), sort_keys=True)
            doc = self.docs.setdefault(name, {})
            fields = w["update"].get("fields", {})
            if "updateMask" in w:
                for f in w["updateMask"]["fieldPaths"]:
                    doc.pop(f, None)
                    doc.update({f: fields[f]} if f in fields else {})
            else:
                doc.clear()
                doc.update(fields)
            done = []
            for t in w.get("updateTransforms", []):
                field, increment = t["fieldPath"], t["increment"]
                old = next(iter(doc.get(field, {"integerValue": "0"}).values()))
                if "integerValue" in increment:
                    doc[field] = {"integerValue": str(int(old) + int(increment["integerValue"]))}
                else:
                    doc[field] = {"doubleValue": float(old) + increment["doubleValue"]}
                done.append(doc[t["fieldPath"]])
            if json.dumps(doc, sort_keys=True) != before:
                self.times[name] = now
            results.append({"updateTime": self.times[name]} | ({"transformResults": done} if done else {}))
        return 200, {"writeResults": results}


class Bucket(Site):
    """The firms' originals, at the door the API writes and reads them through with the machine's token."""
    def __init__(self, token: str):
        self.token = token
        self.objects: dict[tuple[str, str], tuple[int, bytes]] = {}    # (bucket, name) -> its generation and bytes

    def refusal(self, method: str, url: str, headers: Mapping[str, str]) -> tuple[int, dict | bytes] | None:
        given = {k.lower(): v for k, v in headers.items()}.get("authorization")
        return None if given == "Bearer " + self.token else (401, b"expired")

    def handle(self, method: str, url: str, body: bytes | None) -> tuple[int, dict | bytes]:
        location = urllib.parse.urlsplit(url)
        query = urllib.parse.parse_qs(location.query)
        bucket, _, path = location.path.split("/storage/v1/b/")[1].partition("/o")
        if method == "POST":
            assert location.path.startswith("/upload/") and query["uploadType"] == ["media"]
            assert query["ifGenerationMatch"] == ["0"]
            key = bucket, query["name"][0]
            if key in self.objects:
                return 412, b"exists"
            self.objects[key] = 100 + len(self.objects), body or b""
        elif method == "DELETE":
            gone = self.objects.pop((bucket, urllib.parse.unquote(path[1:])), None)
            return (204, b"") if gone else (404, b"absent")
        else:
            assert method == "GET"
            key = bucket, urllib.parse.unquote(path[1:])
        if key not in self.objects:
            return 404, b"absent"
        gen, raw = self.objects[key]
        if query.get("ifGenerationMatch", [str(gen)])[0] not in ("0", str(gen)):
            return 412, b"changed"
        if query.get("alt") == ["media"]:
            assert query["ifGenerationMatch"] == [str(gen)]
            return 200, raw
        return 200, {"bucket": bucket, "name": key[1], "generation": str(gen), "size": str(len(raw))}


class Private(Cloud):
    """The cloud the private services meet: their identity, the originals to read by generation, and a staging bucket
    whose objects are pinned by generation and deleted after use."""
    def __init__(self, originals: Bucket, project: str, model: Callable[[dict], tuple[int, dict]] = invented):
        super().__init__(model)
        self.originals, self.project = originals, project
        self.reads: list[tuple[str, str, int]] = []            # each original asked for: bucket, name, generation
        self.identities: list[str] = []                        # the audience of each identity given
        self.staged: dict[str, tuple[int, bytes]] = {}         # the staging bucket: name -> generation and bytes
        self.uploaded: list[int] = []                          # the size of each piece staged
        self.seen: list[list[tuple[int, int, str]]] = []       # each model request's files: generation, size, sha256
        self.generation = 1

    def staging(self, method: str, path: str, query: dict[str, list[str]], body: bytes) -> tuple[int, dict | bytes]:
        with self.lock:
            if method == "POST":
                assert query["ifGenerationMatch"] == ["0"]
                if path.endswith("/compose"):
                    key = path.split("/")[-2]
                    pieces = json.loads(body)["sourceObjects"]
                    assert 2 <= len(pieces) <= 32
                    for part in pieces:
                        generation = str(self.staged[part["name"]][0])
                        assert part["generation"] == part["objectPreconditions"]["ifGenerationMatch"] == generation
                    body = b"".join(self.staged[p["name"]][1] for p in pieces)
                else:
                    key = query["name"][0]
                    assert 0 < len(body) <= 4 << 20
                    self.uploaded.append(len(body))
                assert key.startswith("managed-") and key not in self.staged
                self.generation += 1
                self.staged[key] = self.generation, body
            else:
                key = path.split("/")[-1]
                if key not in self.staged:
                    return 404, b""
                generation, body = self.staged[key]
                if query["ifGenerationMatch"] != [str(generation)]:
                    return 412, b""
                if method == "DELETE":
                    assert query["generation"] == [str(generation)]
                    del self.staged[key]
                    return 204, b""
                if query.get("alt") == ["media"]:
                    assert query["generation"] == [str(generation)]
                    return 200, body
                return 200, {"generation": str(generation)}
            return 200, {"bucket": f"{self.project}-staging", "name": key, "size": str(len(body)),
                         "generation": str(self.generation)}

    def read_files(self, req: dict) -> str:
        from ai_gateway.serve import ASKED  # the deploy check mounts this file alone, without the gateway

        files = []
        assert len(json.dumps(req, separators=(",", ":")).encode()) <= ASKED
        for part in req["contents"][0]["parts"]:
            assert not {"inlineData", "inline_data", "attachment"} & part.keys()
            if "fileData" in part:
                uri = part["fileData"]["fileUri"]
                assert uri.startswith(f"gs://{self.project}-staging/managed-")
                generation, data = self.staged[uri.rsplit("/", 1)[1]]
                files.append((generation, len(data), hashlib.sha256(data).hexdigest()))
        self.seen.append(files)
        return ""

    def handle(self, method: str, url: str, body: bytes | None) -> tuple[int, dict | list | bytes]:
        location = urllib.parse.urlsplit(url)
        query = urllib.parse.parse_qs(location.query)
        if location.path.endswith("/identity"):
            self.identities.extend(query["audience"])
            return 200, b"loopback-id"
        if f"/storage/v1/b/{self.project}-staging/" in location.path:
            return self.staging(method, location.path, query, body or b"")
        if "/storage/v1/b/" in location.path:
            assert method == "GET" and query["alt"] == ["media"]
            name, key = location.path.split("/storage/v1/b/")[1].split("/o/")
            part = self.originals.objects.get((name, urllib.parse.unquote(key)))
            if part is None:
                return 404, b""
            expected, raw = part
            self.reads.append((name, key, expected))
            if query["ifGenerationMatch"] != [str(expected)]:
                return 412, b""
            return 200, raw
        return super().handle(method, url, body)


def server(cloud: Site, port: int, quiet: bool = False) -> ThreadingHTTPServer:
    """The site over HTTP on 127.0.0.1:port, any free port for 0; serve_forever serves it. quiet logs no request."""
    class Handler(BaseHTTPRequestHandler):
        def answer(self):
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            url = f"http://fake{self.path}"
            status, out = (cloud.refusal(self.command, url, dict(self.headers.items()))
                           or cloud.handle(self.command, url, body))
            raw = out if isinstance(out, bytes) else json.dumps(out).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        do_GET = do_POST = do_PUT = do_DELETE = answer

        def log_message(self, format, *args):
            if not quiet:
                print(f"{time.strftime('%H:%M:%S')} fake cloud: {self.requestline}", flush=True)

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


if __name__ == "__main__":
    server(Cloud(), int(sys.argv[1])).serve_forever()
