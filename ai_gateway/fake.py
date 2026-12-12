"""The cloud around the AI gateway, faked for the tests and a local run: the Firestore calls the AI gateway makes, as
the Firestore emulator answers them; the metadata server's token; the Cloud Storage bucket of the files; Vertex AI's
countTokens and generateContent, which read a file named by a gs:// URI from that bucket; GitHub's workflow dispatch.
Cloud.handle answers every request. The tests route urlopen to it, and

    python ai_gateway/fake.py 8799

serves it, for an AI gateway started with FIRESTORE_HOST, STORAGE_HOST, VERTEX_HOST, TOKEN_URL and GITHUB_API pointing
there."""
import base64
import email.message
import io
import json
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.response
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def answer(body: dict) -> tuple[int, dict]:
    """A model that answers {} to everything, its tokens growing with the request: a tenth of the prompt cached, and
    some thinking."""
    prompt = len(json.dumps(body.get("contents"))) // 4
    usage = {"promptTokenCount": prompt, "cachedContentTokenCount": prompt // 10, "candidatesTokenCount": 40,
             "thoughtsTokenCount": 400, "totalTokenCount": prompt + 440}
    return 200, {"candidates": [{"content": {"parts": [{"text": "{}"}]}, "finishReason": "STOP"}],
                 "usageMetadata": usage, "modelVersion": "fake"}


class Cloud:
    def __init__(self, model: Callable[[dict], tuple[int, dict]] = answer):
        self.model = model
        self.tokens: Callable[[dict], int] = lambda counted: len(json.dumps(counted.get("contents"))) // 4
        self.docs: dict[str, dict] = {}      # Firestore: document name -> fields as Firestore values
        self.times: dict[str, str] = {}      # Firestore: document name -> the time a commit last changed it
        self.commits = 0
        self.told: list[dict] = []           # the inputs of each workflow GitHub was asked to dispatch
        self.objects: dict[str, bytes] = {}  # Cloud Storage: <bucket>/<object> -> its bytes
        self.asked: list[dict] = []          # each generateContent body as Vertex AI got it
        self.lock = threading.Lock()

    def handle(self, method: str, url: str, body: bytes | None) -> tuple[int, dict | list | bytes]:
        path = urllib.parse.urlsplit(url).path
        if "/computeMetadata/" in path:
            return 200, {"access_token": "fake-google-token", "expires_in": 3600}
        if "/storage/v1/b/" in path:
            with self.lock:
                return self.storage(method, url, body or b"")
        if path.endswith((":countTokens", ":generateContent")):
            req = json.loads(body or b"{}")
            if path.endswith(":generateContent"):
                self.asked.append(json.loads(body or b"{}"))
            if lacking := self.read_files(req):
                return 400, {"error": {"code": 400, "status": "INVALID_ARGUMENT", "message": f"No {lacking}."}}
            return (200, {"totalTokens": self.tokens(req)}) if path.endswith(":countTokens") else self.model(req)
        if path.endswith("/dispatches"):
            self.told.append(json.loads(body or b"{}")["inputs"])
            return 204, b""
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
                old = doc.get(t["fieldPath"], {"doubleValue": 0.0})
                doc[t["fieldPath"]] = {"doubleValue": float(next(iter(old.values())))
                                       + t["increment"]["doubleValue"]}
                done.append(doc[t["fieldPath"]])
            if json.dumps(doc, sort_keys=True) != before:
                self.times[name] = now
            results.append({"updateTime": self.times[name]} | ({"transformResults": done} if done else {}))
        return 200, {"writeResults": results}

    def urlopen(self, req: urllib.request.Request, timeout: float | None = None):
        """urllib.request.urlopen, answered by this cloud."""
        data = req.data if isinstance(req.data, bytes) else None
        status, out = self.handle(req.get_method(), req.full_url, data)
        raw = out if isinstance(out, bytes) else json.dumps(out).encode()
        headers = email.message.Message()
        headers["Content-Type"] = "application/json"
        if status >= 400:
            raise urllib.error.HTTPError(req.full_url, status, "fake", headers, io.BytesIO(raw))
        return urllib.response.addinfourl(io.BytesIO(raw), headers, req.full_url, status)


def serve(cloud: Cloud, port: int) -> None:
    class Handler(BaseHTTPRequestHandler):
        def answer(self):
            body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            status, out = cloud.handle(self.command, f"http://fake{self.path}", body)
            raw = out if isinstance(out, bytes) else json.dumps(out).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        do_GET = do_POST = do_PUT = answer

        def log_message(self, format, *args):
            print(f"{time.strftime('%H:%M:%S')} fake cloud: {self.requestline}", flush=True)

    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    serve(Cloud(), int(sys.argv[1]))
