"""One PostgreSQL delivery at a time. The reader gets a private tender, run folder and scoped model call."""
import hashlib
import json
import tempfile
import threading
import time
from collections.abc import Callable
from contextlib import contextmanager, nullcontext, suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol
from uuid import UUID, uuid5

import psycopg
from psycopg.types.json import Jsonb

from ai_gateway.serve import BUSY, MANAGED, WAIT, WHY, Attachments, Gateway, Reply, StoreError
from api import reading
from api.objects import Part
from api.uploads import CHUNK

ReadPart = Callable[[Part, int], bytes]
Reader = Callable[[Path, Path, "Calls"], None]


# One generation-pinned compose can join 32 original-size chunks.
MAX_ATTACHMENT = 32 * CHUNK


class FileStop(Exception):
    """Only the tender-relative inventory name belongs in private progress, never a storage or scratch path."""

    def __init__(self, name: str, reason: str, *, step: str | None = None):
        super().__init__(reason)
        self.detail = {"file": name, "reason": reason}
        if step:
            self.detail["step"] = step


@dataclass(frozen=True)
class Source:
    path: Path
    mime: str
    size: int
    digest: bytes

    def chunks(self):
        with self.path.open("rb") as source:
            for offset in range(0, self.size, CHUNK):
                size = min(self.size - offset, CHUNK)
                piece = source.read(size)
                if len(piece) != size:
                    raise ValueError("short attachment")
                yield piece
            if source.read(1):
                raise ValueError("long attachment")


class Channel(Protocol):
    def experiment(self) -> Reply: ...
    def ask(self, route: str, model: str, body: bytes, headers: dict, *, scope: "PaidCall") -> Reply: ...


def file_hash(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def fingerprint(route: str, model: str, raw: bytes, attachments: Attachments) -> bytes:
    """Stable across tickets, including the bytes, order and type of every attachment."""
    return request_hash(route, model, raw, [(mime, hashlib.sha256(data).digest()) for mime, data in attachments])


def request_hash(route: str, model: str, raw: bytes, digests: list[tuple[str, bytes]]) -> bytes:
    digest = hashlib.sha256(json.dumps([route, model]).encode() + raw)
    for mime, sha in digests:
        digest.update(mime.encode() + sha)
    return digest.digest()


@dataclass(frozen=True)
class Attempt:
    db: psycopg.Connection
    firm: UUID
    run: UUID
    ticket: UUID
    tender: UUID
    phase: str
    suffix: str
    files: list[dict]
    verified: dict
    on_lease_loss: Callable[[], None] | None = None

    @property
    def remote(self):
        return self.on_lease_loss is not None

    @property
    def key(self):
        return self.firm, self.run, self.ticket

    def renew(self):
        self.db.execute("SELECT renew_job(%s,%s,%s,%s)", (*self.key, self.phase))

    @contextmanager
    def heartbeat(self):
        done = threading.Event()

        def maintain():
            retry = False
            while not done.wait(1 if retry else 15):
                try:
                    self.renew()
                    retry = False
                except psycopg.Error as error:
                    if not retry and isinstance(error, psycopg.OperationalError) and not self.db.closed:
                        retry = True
                        continue
                    if self.on_lease_loss:
                        self.on_lease_loss()
                    return  # Access and lease are checked again at every dispatch and commit.

        thread = threading.Thread(target=maintain, daemon=True)
        thread.start()
        try:
            yield
        finally:
            done.set()
            thread.join()

    def inputs(self, read_part: ReadPart, folder: Path | None):
        """Restart a partial file from byte zero for SHA-256. Reuse committed whole-file hashes."""
        for file in self.files:
            version = file["id"]
            if folder is None and version in self.verified:
                continue
            digest = hashlib.sha256()
            path = folder / file["path"] if folder is not None else None
            if path is not None:
                if not path.resolve().is_relative_to(folder):
                    raise reading.Refused(409, "invalid input path")
                path.parent.mkdir(parents=True, exist_ok=True)
            with (path.open("xb") if path is not None else nullcontext()) as out:
                for i, generation in enumerate(file["generations"]):
                    part = Part(self.suffix, self.tender, UUID(version), i,
                                min(CHUNK, file["size"] - i * CHUNK), file["digests"][i])
                    self.renew()
                    try:
                        raw = read_part(part, generation)
                        part.check(raw, 409)
                    except reading.Refused as error:
                        if error.status != 409:
                            raise
                        raise FileStop(file["path"], "input-unavailable") from None
                    digest.update(raw)
                    if out is not None:
                        out.write(raw)
            if folder is None:
                self.db.execute("SELECT verify_file(%s,%s,%s,%s,%s)", (*self.key, version, digest.hexdigest()))
            elif digest.hexdigest() != self.verified.get(version):
                raise FileStop(file["path"], "input-unavailable")

    def read(self, read_part: ReadPart, root: Path, reader: Reader, gateway: Channel):
        with tempfile.TemporaryDirectory(dir=root, prefix=f"{self.ticket}-") as scratch:
            tender = Path(scratch).resolve() / "tender"
            run = Path(scratch).resolve() / "runs" / str(self.tender) / str(self.run)
            run.mkdir(parents=True)
            self.inputs(read_part, tender)
            self.renew()
            with self.heartbeat():
                try:
                    calls = Calls(self, gateway, run, tender)
                    reader(tender, run, calls)
                    bundle, report = reading.result(run)
                    sources, pages = reading.final_sources(run, bundle, report, calls.saved)
                except reading.Refused as error:
                    reason = {413: "too-large", 415: "unsupported"}.get(error.status)
                    self.fail({"reason": reason, "step": "intake"} if reason else calls.failure())
                    return
                except (ValueError, StoreError):
                    self.fail(calls.failure())
                    return
            ledger = run / "attempts.jsonl"
            history = [json.loads(row) for row in ledger.read_bytes().splitlines()] if ledger.exists() else None
            self.db.execute("SELECT publish_job(%s,%s,%s,%s,%s,%s,%s,%s,%s)", (
                *self.key, Jsonb(bundle), Jsonb(report), Jsonb(history) if history else None,
                Jsonb(sources), list(pages), list(pages.values())))

    def fail(self, detail=None):
        self.db.execute("SELECT fail_job(%s,%s,%s,%s,%s)",
                        (*self.key, self.phase, Jsonb(detail) if detail else None))


@dataclass
class Calls:
    attempt: Attempt
    gateway: Channel
    run: Path
    tender: Path
    allowed: dict[Path, tuple[str, str]] = field(default_factory=dict)
    locks: dict[str, threading.Lock] = field(default_factory=dict)
    saved: set[str] = field(default_factory=set)

    refusal: str | None = None

    def balance(self) -> bytes:
        raw = self.gateway.experiment()[2]
        state = json.loads(raw)
        if (isinstance(state, dict) and type(state.get("spent_usd")) in (float, int)
                and type(state.get("limit_usd")) in (float, int) and state["spent_usd"] >= state["limit_usd"]):
            self.refusal = "experiment"
        return raw

    def failure(self):
        return reading.failure(self.run) | {"refusal": self.refusal}

    def checkpoint(self):
        inventory, snapshot, pages = reading.checkpoint(self.run, self.saved)
        if snapshot:
            snapshot["attempt"] = str(self.attempt.ticket)
        self.attempt.db.execute("SELECT checkpoint_job(%s,%s,%s,%s,%s,%s,%s)", (
            *self.attempt.key, Jsonb(inventory) if inventory is not None else None,
            Jsonb(snapshot) if snapshot else None, list(pages), list(pages.values())))
        self.saved.update(pages)
        if inventory is not None:
            if not inventory or any(f["kind"] == "unread" for f in inventory):
                raise reading.Refused(415, "unreadable submission")
            self.index_inputs()

    def index_inputs(self):
        """Freeze only this attempt's verified originals and reader-produced image and archive entries."""
        originals = {self.tender / f["path"]: self.attempt.verified[f["id"]] for f in self.attempt.files}
        for doc in json.loads((self.run / "intake.json").read_bytes())["files"]:
            if doc["kind"] not in ("pdf", "image"):
                continue
            path = Path(doc["path"])
            if path != path.resolve(strict=True) or not (
                    originals.get(path) == doc["sha256"] or path.is_relative_to(self.run / "unzipped")):
                raise ValueError("unverified input")
            if (self.attempt.remote and doc["kind"] == "pdf" and len(doc["pages"]) == 1
                    and path.stat().st_size > MAX_ATTACHMENT):
                raise FileStop(doc["name"], "too-large", step="intake")
            if doc["kind"] == "image":
                path = self.run / "b/pages" / f"{doc['id']}-1.webp"
                if not doc["id"].isalnum() or path != path.resolve(strict=True):
                    raise ValueError("unverified image")
                self.allowed[path] = ("image/webp", file_hash(path))
            else:
                self.allowed[path] = ("application/pdf", doc["sha256"])

    def restore_cuts(self):
        for name, pdf in self.attempt.db.cursor().stream(
                "SELECT path, pdf FROM job_cuts(%s,%s,%s)", self.attempt.key):
            if Path(name).name != name or not name.endswith(".pdf"):
                raise ValueError("invalid cut")
            path = self.run / "cuts" / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(pdf)
            self.allowed[path] = ("application/pdf", hashlib.sha256(pdf).hexdigest())

    def save_cut(self, original: Path, path: Path, data: bytes):
        if self.attempt.remote and len(data) > MAX_ATTACHMENT:
            raise reading.Refused(413, "cut too large")
        if original not in self.allowed or path.parent != self.run / "cuts" or path.suffix != ".pdf":
            raise ValueError("unverified cut")
        self.attempt.db.execute("SELECT save_cut(%s,%s,%s,%s,%s)", (*self.attempt.key, path.name, data))
        self.allowed[path] = ("application/pdf", hashlib.sha256(data).hexdigest())

    def attach(self, body: dict, files: dict[str, Path]) -> tuple[dict, tuple[Source, ...]]:
        [turn] = body["contents"]
        attachments = []
        remaining = reading.MAX_UPLOAD
        parts = []
        for part in turn["parts"]:
            if "inline_data" not in part:
                parts.append(part)
                continue
            ref = part["inline_data"]
            sha, mime = ref["sha256"], ref["mime_type"]
            path = files.get(sha)
            if (not path or self.allowed.get(path) != (mime, sha) or path != path.resolve(strict=True)
                    or path.stat().st_nlink != 1):
                raise ValueError("unscoped attachment")
            size = path.stat().st_size
            remaining -= size
            if self.attempt.remote and (size > MAX_ATTACHMENT or remaining < 0):
                raise reading.Refused(413, "attachment exceeds the staging limit")
            if file_hash(path) != sha:
                raise ValueError("changed attachment")
            parts.append({"attachment": len(attachments)})
            attachments.append(Source(path, mime, size, bytes.fromhex(sha)))
        return body | {"contents": [turn | {"parts": parts}]}, tuple(attachments)

    def __call__(self, step: str, route: str, model: str, body: dict) -> bytes:
        prepared = self.prepare(step, route, model, body)
        return prepared() if callable(prepared) else prepared

    def prepare(self, step: str, route: str, model: str, body: dict,
                files: dict[str, Path] | None = None) -> bytes | Callable[[], bytes]:
        sources: tuple[Source, ...] = ()
        if files is not None and route == "generate":
            body, sources = self.attach(body, files)
        raw = json.dumps(body, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        digest = request_hash(route, model, raw, [(s.mime, s.digest) for s in sources])
        attachments = () if self.attempt.remote else tuple((s.mime, s.path.read_bytes()) for s in sources)
        if attachments and fingerprint(route, model, raw, attachments) != digest:
            raise ValueError("changed attachment")
        section = None
        if step.startswith("posts-"):
            section = next((e.get("section") for e in reading.events(self.run)
                            if e["event"] == "start" and e["step"] == step.partition(":")[0]), None)
        call = PaidCall(self.attempt, step, digest, attachments, section, sources)
        lock = self.locks.setdefault(step, threading.Lock())
        with lock:
            if prior := call.lookup(False):
                return prior[1]

        def send() -> bytes:
            with lock:
                waited = False
                while True:
                    # An earlier delivery may have settled while waiting for budget or the step lock.
                    if prior := call.lookup(False):
                        return prior[1]
                    retry = call.retry
                    if retry:
                        time.sleep(1)
                    headers = {"x-run": str(self.attempt.run), "x-step": str(call.key), "x-experiment": MANAGED}
                    status, reply, answer = self.gateway.ask(route, model, raw, headers, scope=call)
                    if status == 200 and call.settled == answer:
                        return answer
                    if not retry and status in (429, 500, 503):
                        with suppress(psycopg.errors.InsufficientPrivilege, psycopg.errors.RaiseException):
                            if prior := call.lookup(False):
                                return prior[1]
                            if call.retry:
                                continue
                    delay = reply.get("Retry-After", "")
                    if (waited or call.reserved or status != 429 or answer != BUSY.encode()
                            or "X-AI-Gateway" in reply or not delay.isdigit() or int(delay) > WAIT):
                        if not call.reserved and status == 429:
                            admission = reply.get("X-Estim-Admission")
                            if admission in WHY:
                                self.refusal = admission
                            elif answer == BUSY.encode():
                                self.refusal = "busy"
                        break
                    waited = True
                    time.sleep(int(delay))
                raise reading.Refused(status if status != 200 else 409, "model step stopped")

        return send


@dataclass
class PaidCall:
    attempt: Attempt
    step: str
    fingerprint: bytes
    attachments: Attachments
    section: str | None
    sources: tuple[Source, ...] = ()
    reserved: bool = False
    settled: bytes | None = None
    retry: bool = False

    @property
    def key(self):
        first = uuid5(self.attempt.run, self.step)
        return uuid5(first, "retry") if self.retry else first

    def lookup(self, reserve: bool, model=None, hold=None):
        if self.attempt.remote:
            if reserve:
                raise ValueError("only the private gateway can dispatch")
            row = self.attempt.db.execute("SELECT * FROM replay_step(%s,%s,%s,%s,%s,%s)",
                                          (*self.attempt.key, self.step, self.key, self.fingerprint)).fetchone()
        else:
            row = self.attempt.db.execute("SELECT * FROM paid_step(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                                          (*self.attempt.key, self.step, self.key, self.fingerprint, reserve,
                                           self.section, model, hold)).fetchone()
        if not reserve and row and row[1] is None and not self.retry:
            self.retry = True
            self.reserved = False
            return self.lookup(False)
        return row

    def reserve(self, model: str | None = None, hold: float | None = None):
        # Called after gateway admission, immediately before the provider request.
        # Autocommit makes this barrier durable even if the process never comes back.
        if not self.lookup(True, model, str(hold) if hold is not None else None):
            raise reading.Refused(409, "dispatch refused")
        self.reserved = True

    def receive(self, receipt: str, status: int, usd: float | None, answer: bytes | None,
                prompt: int | None, output: int | None):
        cost = None if usd is None else str(usd)
        row = self.attempt.db.execute("SELECT receive_step(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                                      (*self.attempt.key, self.key, receipt, status, cost, answer,
                                       prompt, output)).fetchone()
        self.settled = answer if row and row[0] else None


def work(url: str, read_part: ReadPart, scratch: Path, reader: Reader | None = None,
         gateway: Gateway | None = None) -> bool:
    """Claim at most one phase. Without a managed adapter, only verify. Never launch the local reader."""
    if (reader is None) != (gateway is None) or (gateway and gateway.pilot):
        raise ValueError("a managed reader and managed gateway must be supplied together")
    with psycopg.connect(url, autocommit=True, options="-c search_path=pg_catalog,estim") as db:
        if not db.execute("""
            SELECT 1 FROM pg_roles WHERE rolname = current_user AND NOT rolsuper AND NOT rolbypassrls
              AND pg_has_role('estim_worker','USAGE') AND NOT pg_has_role('estim_app','USAGE')
              AND row_security_active('estim.jobs') AND NOT has_schema_privilege('estim','CREATE')
        """).fetchone():
            raise ValueError("worker needs an isolated non-owner role")
        row = db.execute("SELECT * FROM claim_job(%s)", (reader is not None,)).fetchone()
        if not row:
            return False
        attempt = Attempt(db, *row)
        deliver(attempt, read_part, scratch, reader, gateway)
        return True


def deliver(attempt: Attempt, read_part: ReadPart, scratch: Path, reader: Reader | None, gateway: Channel | None):
    db = attempt.db
    try:
        if attempt.phase == "pending_verification":
            attempt.inputs(read_part, None)
            db.execute("SELECT seal_job(%s,%s,%s)", attempt.key)
        else:
            assert reader and gateway
            attempt.read(read_part, scratch, reader, gateway)
    except psycopg.errors.InsufficientPrivilege:
        pass  # Lost the lease or access. A stale delivery may not even stop a newer attempt.
    except psycopg.errors.CheckViolation:
        with suppress(psycopg.errors.InsufficientPrivilege):
            attempt.fail({"reason": "record"})
    except (FileStop, reading.Refused, ValueError, FileExistsError, psycopg.errors.RaiseException) as error:
        if isinstance(error, reading.Refused) and error.status == 503:
            raise  # Transient storage error. Expiry makes this delivery eligible again.
        with suppress(psycopg.errors.InsufficientPrivilege):
            attempt.fail(error.detail if isinstance(error, FileStop) else None)
