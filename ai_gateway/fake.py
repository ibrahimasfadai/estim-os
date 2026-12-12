"""The cloud around the AI gateway, faked for the tests and a local run: the Firestore calls the AI gateway makes, as
the Firestore emulator answers them; the metadata server's token; Vertex AI's countTokens and generateContent; GitHub's
workflow dispatch. Cloud.handle answers every request. The tests route urlopen to it, and

    python ai_gateway/fake.py 8799

serves it, for an AI gateway started with FIRESTORE_HOST, VERTEX_HOST, TOKEN_URL and GITHUB_API pointing there."""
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
        self.told: list[dict] = []           # the inputs of each workflow GitHub was asked to dispatch
        self.lock = threading.Lock()

    def handle(self, method: str, url: str, body: bytes | None) -> tuple[int, dict | list | bytes]:
        path = urllib.parse.urlsplit(url).path
        if "/computeMetadata/" in path:
            return 200, {"access_token": "fake-google-token", "expires_in": 3600}
        if path.endswith(":countTokens"):
            return 200, {"totalTokens": self.tokens(json.loads(body or b"{}"))}
        if path.endswith(":generateContent"):
            return self.model(json.loads(body or b"{}"))
        if path.endswith("/dispatches"):
            self.told.append(json.loads(body or b"{}")["inputs"])
            return 204, b""
        name = path.split("/v1/", 1)[1]
        with self.lock:
            if path.endswith(":commit"):
                return self.commit(json.loads(body or b"{}")["writes"])
            if path.endswith(":runQuery"):
                f = json.loads(body or b"{}")["structuredQuery"]["where"]["fieldFilter"]
                coll = json.loads(body or b"{}")["structuredQuery"]["from"][0]["collectionId"]
                root = name.removesuffix(":runQuery")
                found = [{"document": {"name": n, "fields": d}} for n, d in self.docs.items()
                         if n.startswith(f"{root}/{coll}/") and d.get("at", {}).get("stringValue", "")
                         >= f["value"]["stringValue"]]
                return 200, found or [{"readTime": "now"}]
            if name in self.docs:
                return 200, {"name": name, "fields": self.docs[name]}
            return 404, {"error": {"code": 404, "status": "NOT_FOUND"}}

    def commit(self, writes: list[dict]) -> tuple[int, dict]:
        for w in writes:
            if w.get("currentDocument", {}).get("exists") is False and w["update"]["name"] in self.docs:
                return 409, {"error": {"code": 409, "status": "ALREADY_EXISTS"}}
        results = []
        for w in writes:
            if "delete" in w:
                self.docs.pop(w["delete"], None)
                results.append({})
                continue
            doc = self.docs.setdefault(w["update"]["name"], {})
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
            results.append({"transformResults": done} if done else {})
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

        do_GET = do_POST = answer

        def log_message(self, format, *args):
            print(f"{time.strftime('%H:%M:%S')} fake cloud: {self.requestline}", flush=True)

    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    serve(Cloud(), int(sys.argv[1]))
