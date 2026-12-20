"""Private service protocol. The wire carries no storage paths, user identities, bills or model replies."""
import hmac
import json
import threading
import time
import urllib.error
import urllib.request
from contextlib import nullcontext, suppress
from copy import copy
from dataclasses import dataclass, field
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlencode
from uuid import UUID, uuid4

import psycopg

from ai_gateway import serve
from api import staging
from api.objects import Objects, Part
from api.reading import MAX_UPLOAD, Refused
from api.uploads import CHUNK
from api.worker import MAX_ATTACHMENT, Attempt, PaidCall, request_hash

HEADER = 64 << 10
WIRE = HEADER + serve.ASKED
SLOTS = 4


def database(url: str, role: str):
    db = psycopg.connect(url, autocommit=True, connect_timeout=5,
                          options="-c search_path=pg_catalog,estim -c statement_timeout=15000")
    try:
        if not db.execute("""
            SELECT 1 FROM pg_roles WHERE rolname = current_user AND current_user = session_user
              AND NOT (rolsuper OR rolbypassrls OR rolcreaterole OR has_schema_privilege('estim','CREATE'))
              AND row_security_active('estim.jobs') AND row_security_active('estim.call_grants')
              AND ARRAY(SELECT rolname::text FROM pg_roles WHERE rolname IN
                      ('estim_app','estim_worker','estim_consumer','estim_parts','estim_gateway','estim_wake')
                      AND pg_has_role(oid,'MEMBER')) = ARRAY[%s::text]
              AND pg_has_role(%s::name,'USAGE')
        """, (role, role)).fetchone():
            raise ValueError("isolated service login required")
        return db
    except BaseException:
        db.close()
        raise


@dataclass(frozen=True)
class Endpoint:
    origin: str
    token: str
    metadata: str

    def post(self, path: str, body: bytes, limit: int, timeout: int) -> serve.Reply:
        # Cloud Run checks the audience-specific identity. The application token is separate.
        query = urlencode({"audience": self.origin})
        url = f"{self.metadata}/computeMetadata/v1/instance/service-accounts/default/identity?{query}"
        req = urllib.request.Request(url, headers={"Metadata-Flavor": "Google"})
        try:
            with urllib.request.urlopen(req, timeout=5) as response:
                identity = response.read(8193).decode("ascii")
            if not identity or len(identity) > 8192:
                raise ValueError("missing service identity")
            request = urllib.request.Request(self.origin + path, body, {
                "X-Serverless-Authorization": f"Bearer {identity}", "Authorization": f"Bearer {self.token}",
                "Content-Type": "application/octet-stream"})
            with urllib.request.urlopen(request, timeout=timeout) as response:
                data = response.read(limit + 1)
                if len(data) > limit:
                    raise ValueError("oversize response")
                return response.status, {}, data
        except urllib.error.HTTPError as error:
            with error:
                admission = error.headers.get("X-Estim-Admission")
                if error.code == 429 and (admission == "full" or admission in serve.WHY):
                    return 429, {"X-Estim-Admission": admission}, b""
                if (error.code == 429 and error.headers.get("Retry-After") == str(serve.WAIT)
                        and error.headers.get("X-Estim-Admission") == "busy"):
                    return serve.text(429, serve.BUSY, **{"Retry-After": str(serve.WAIT)})
                return serve.text(error.code, "private service refused")
        except (OSError, HTTPException, ValueError):
            raise Refused(503, "private service unavailable") from None

    def fetch(self, attempt: Attempt, part: Part, generation: int) -> bytes:
        row = attempt.db.execute("SELECT issue_part(%s,%s,%s,%s,%s,%s,%s)",
                                 (*attempt.key, attempt.phase, part.version, part.number, generation)).fetchone()
        assert row
        code, _, data = self.post("/part", row[0].bytes, part.size, 35)
        if code != 200:
            raise Refused(503 if code >= 500 else 409, "part unavailable")
        return data


@dataclass(frozen=True)
class Connection:
    endpoint: Endpoint
    attempt: Attempt
    slots: threading.BoundedSemaphore = field(default_factory=lambda: threading.BoundedSemaphore(SLOTS))

    def experiment(self) -> serve.Reply:
        row = self.attempt.db.execute("SELECT issue_call(%s,%s,%s,'balance',%s,%s,NULL)",
                                      (*self.attempt.key, uuid4(), b"")).fetchone()
        assert row
        code, headers, body = self.endpoint.post("/balance", row[0].bytes, 4096, 30)
        if code != 200:
            raise Refused(code, "budget unavailable")
        return code, headers, body

    def ask(self, route: str, model: str, body: bytes, headers: dict, *, scope: PaidCall) -> serve.Reply:
        if scope.attempt is not self.attempt:
            raise Refused(403, "wrong attempt")
        if len(body) > serve.ASKED:
            return serve.text(413, "request too large")
        # Fast schedules eight calls. Wait locally before starting any short-lived grant.
        with self.slots:
            deadline = time.monotonic() + 1050
            while True:
                if prior := scope.lookup(False):
                    scope.settled = prior[1]
                    return 200, {}, prior[1]
                reply = self.transfer(route, model, body, scope)
                if reply[1].get("X-Estim-Admission") != "full":
                    break
                # A different consumer filled this gateway. No permit was sealed or step reserved.
                if time.monotonic() >= deadline:
                    return serve.text(503, "gateway slots unavailable")
                time.sleep(serve.WAIT)
        if (reply[0] == 200 or reply[0] >= 500) and (prior := scope.lookup(False)):
            scope.settled = prior[1]
            return 200, {}, prior[1]
        return reply

    def transfer(self, route: str, model: str, body: bytes, scope: PaidCall) -> serve.Reply:
        row = scope.attempt.db.execute("SELECT issue_call(%s,%s,%s,%s,%s,%s,%s)", (
            *scope.attempt.key, scope.step, scope.key, scope.fingerprint, scope.section)).fetchone()
        assert row
        permit = row[0]
        try:
            media = [(s.mime, s.size, s.digest.hex()) for s in scope.sources]
            head = json.dumps([str(permit), route, model, len(body), media]).encode() + b"\n"
            if len(head) > HEADER:
                return serve.text(413, "too many attachments")
            chunks = (piece for source in scope.sources for piece in source.chunks())
            for index, piece in enumerate(chunks):
                prefix = permit.bytes + scope.fingerprint + index.to_bytes(4)
                result = self.endpoint.post("/stage", prefix + piece, 0, 60)
                if result[0] != 200:
                    return result
            return self.endpoint.post("/dispatch", head + body, 0, 1050)
        except Refused:
            # Lost acknowledgement. A committed, matching answer is the sole proof of success.
            return serve.text(503, "gateway unavailable")
        finally:
            # Only unsealed transfers can be abandoned, even if a dispatch reply was lost.
            with suppress(Refused):
                self.endpoint.post("/discard", permit.bytes, 0, 30)


@dataclass
class Dispatch(serve.Staged):
    db: psycopg.Connection
    token: UUID
    digest: bytes
    bucket: serve.Bucket
    objects: list[staging.Object] = field(default_factory=list)
    attachments: serve.Attachments = ()
    reserved: bool = False

    def authorize(self, reserve: bool, model=None, hold=None):
        row = self.db.execute("SELECT * FROM resolve_call(%s,%s,%s,%s,%s)",
                              (self.token, self.digest, reserve, model, hold)).fetchone()
        if not row:
            raise Refused(403, "invalid permit")
        return row

    def reserve(self, model: str, hold: float):
        for obj in self.objects:
            obj.check(self.bucket)
        self.authorize(True, model, str(hold))
        self.reserved = True

    def receive(self, receipt: str, status: int, usd: float | None, answer: bytes | None,
                prompt: int | None, output: int | None):
        cost = None if usd is None else str(usd)
        self.db.execute("SELECT settle_call(%s,%s,%s,%s,%s,%s,%s)",
                        (self.token, receipt, status, cost, answer, prompt, output))


def dispatch(db, gateway: serve.Gateway, wire: bytes) -> serve.Reply:
    boundary = wire.index(b"\n", 0, HEADER)
    token, route, model, length, media = json.loads(wire[:boundary])
    if (not isinstance(route, str) or not isinstance(model, str) or not isinstance(media, list)
            or type(length) is not int or not 0 < length <= serve.ASKED):
        raise ValueError
    body = wire[boundary + 1:]
    if len(body) != length:
        raise ValueError
    digests = []
    remaining = MAX_UPLOAD
    for mime, size, sha in media:
        if (mime not in ("application/pdf", "image/webp") or type(size) is not int or size <= 0
                or not serve.is_sha(sha)):
            raise ValueError
        remaining -= size
        if size > MAX_ATTACHMENT or remaining < 0:
            raise Refused(413, "attachment exceeds the staging limit")
        digests.append((mime, bytes.fromhex(sha)))
    call = Dispatch(db, UUID(token), request_hash(route, model, body, digests), gateway.bucket)
    row = db.execute("SELECT seal_media(%s,%s)", (call.token, call.digest)).fetchone()
    pieces = [staging.Object(UUID(name), generation) for name, generation in row[0]]
    try:
        index = 0
        files = []
        for mime, size, sha in media:
            end = index + (size + CHUNK - 1) // CHUNK
            if end > len(pieces):
                raise ValueError
            obj = staging.assemble(call.bucket, pieces[index:end], mime, size, bytes.fromhex(sha))
            call.objects.append(obj)
            files.append((mime, call.bucket.uri(obj.name)))
            index = end
        if index != len(pieces):
            raise ValueError
        call.files = tuple(files)
        run, key = call.authorize(False)
        status, headers, data = gateway.ask(route, model, body, {"x-run": str(run), "x-step": str(key)}, scope=call)
        if not call.reserved and status == 429 and headers.get("X-Estim-Admission") in serve.WHY:
            return status, {"X-Estim-Admission": headers["X-Estim-Admission"]}, b""
        if not call.reserved and status == 429 and data == serve.BUSY.encode():
            return status, headers, b""
        return status, {}, b""
    finally:
        for obj in set(pieces + call.objects):
            obj.remove(call.bucket)
        if not call.reserved:
            db.execute("SELECT discard_media(%s,true)", (call.token,))


def fetch(db, objects: Objects, wire: bytes) -> bytes:
    def resolve(consume):
        row = db.execute("SELECT * FROM resolve_part(%s,%s)", (UUID(bytes=wire), consume)).fetchone()
        if not row:
            raise Refused(403, "unknown part")
        return Part(*row[:-1]), row[-1]

    part, generation = resolve(False)
    data = objects.read(part, generation)
    if resolve(True) != (part, generation):
        raise Refused(403, "changed part")
    return data


def server(address, url: str, secret: str, service: serve.Gateway | Objects):
    role = "estim_parts" if isinstance(service, Objects) else "estim_gateway"
    with database(url, role):
        pass

    slots = threading.BoundedSemaphore(SLOTS)
    transfers = threading.BoundedSemaphore(SLOTS)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def handle_request(self) -> serve.Reply:
            auth = self.headers.get_all("Authorization", [])
            if len(auth) != 1 or not hmac.compare_digest(auth[0].encode(), f"Bearer {secret}".encode()):
                return serve.text(401, "unauthorized")
            sizes = self.headers.get_all("Content-Length", [])
            if len(sizes) != 1 or "Transfer-Encoding" in self.headers:
                raise ValueError
            size = int(sizes[0])
            if isinstance(service, Objects):
                if self.path != "/part" or size != 16:
                    raise ValueError
                with database(url, role) as db:
                    return 200, {}, fetch(db, copy(service), self.rfile.read(size))
            if self.path == "/balance" and size == 16:
                token = UUID(bytes=self.rfile.read(size))
                with database(url, role) as db:
                    Dispatch(db, token, b"", service.bucket).authorize(False)
                return service.experiment()
            if self.path == "/discard" and size == 16:
                token = UUID(bytes=self.rfile.read(size))
                with database(url, role) as db:
                    staging.discard(db, service.bucket, token)
                return 200, {}, b""
            if self.path == "/stage" and staging.PREFIX < size <= staging.PREFIX + CHUNK:
                with database(url, role) as db:
                    staging.stage(db, service.bucket, self.read_wire(size))
                return 200, {}, b""
            if self.path != "/dispatch" or not 0 < size <= WIRE:
                raise ValueError
            with transfers:
                wire = self.read_wire(size)
            if not slots.acquire(blocking=False):
                return 429, {"X-Estim-Admission": "full"}, b""
            try:
                with database(url, role) as db:
                    return dispatch(db, service, wire)
            finally:
                slots.release()

        def read_wire(self, size):
            wire = self.rfile.read(size)
            if len(wire) != size:
                raise ValueError
            return wire

        def do_POST(self):
            self.connection.settimeout(35)
            try:
                with transfers if self.path != "/dispatch" else nullcontext():
                    status, headers, data = self.handle_request()
            except Refused as error:
                status, headers, data = error.status, {}, b""
            except (ValueError, TypeError, AttributeError, RecursionError, psycopg.errors.NoDataFound,
                    psycopg.errors.InsufficientPrivilege, psycopg.errors.RaiseException):
                status, headers, data = 403, {}, b""
            except Exception:
                status, headers, data = 503, {}, b""
            self.send_response(status)
            if "X-Estim-Admission" in headers:
                self.send_header("X-Estim-Admission", headers["X-Estim-Admission"])
            if "Retry-After" in headers:
                self.send_header("Retry-After", headers["Retry-After"])
                self.send_header("X-Estim-Admission", "busy")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    return ThreadingHTTPServer(address, Handler)
