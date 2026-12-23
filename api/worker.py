"""One PostgreSQL delivery at a time. The reader gets a private tender, run folder and scoped model call."""
import hashlib
import json
import os
import random
import tempfile
import threading
import time
from collections.abc import Callable
from contextlib import contextmanager, nullcontext, suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import UUID, uuid5

import psycopg
from psycopg.types.json import Jsonb

from ai_gateway.serve import BUSY, WAIT, WHY, StoreError
from api import reading
from api.objects import Part
from api.uploads import CHUNK

if TYPE_CHECKING:
    from api.private import Connection

ReadPart = Callable[[Part, int], bytes]
Reader = Callable[[Path, Path, "Calls"], None]


# One generation-pinned compose can join 32 original-size chunks.
MAX_ATTACHMENT = 32 * CHUNK
# A step Google refuses for free waits before its next try, 8 tries in all as provider_steps allows: 15 s doubled per
# try up to 300 s, about 18 minutes, as the local reader waits (pipeline/README.md). Each wait is up to a quarter
# longer at random, so steps refused together do not come back together. The tests shorten it.
FIRST_WAIT = float(os.getenv("ESTIM_FIRST_WAIT", "15"))
TRIES = 8


def backoff(retry: int) -> float:
    return min(FIRST_WAIT * 2 ** (retry - 1), FIRST_WAIT * 20) * random.uniform(1, 1.25)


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


def file_hash(path: Path) -> str:
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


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
    on_lease_loss: Callable[[int], None]

    @property
    def key(self):
        return self.firm, self.run, self.ticket

    def renew(self):
        self.db.execute("SELECT renew_job(%s,%s,%s,%s)", (*self.key, self.phase))

    @contextmanager
    def heartbeat(self, step: Callable[[], str | None]):
        """Renew the lease every 15 s, and report the reading's named step within a second of its change. A step that
        cannot be read now is told at the next tick."""
        done = threading.Event()

        def maintain():
            retry, told, due = False, None, time.monotonic() + 15
            while not done.wait(1):
                named = told
                with suppress(OSError, ValueError):
                    named = step()
                try:
                    if retry or time.monotonic() >= due:
                        self.renew()
                        retry, due = False, time.monotonic() + 15
                    if named != told:
                        self.db.execute("SELECT step_job(%s,%s,%s,%s)", (*self.key, named))
                        told = named
                except psycopg.Error as error:
                    if not retry and isinstance(error, psycopg.OperationalError) and not self.db.closed:
                        retry = True
                        continue
                    # A refusal is a clean end, as in deliver: the job has stopped, or this ticket lost it.
                    self.on_lease_loss(0 if isinstance(error, psycopg.errors.InsufficientPrivilege) else 1)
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

    def read(self, read_part: ReadPart, root: Path, reader: Reader, gateway: "Connection"):
        with tempfile.TemporaryDirectory(dir=root, prefix=f"{self.ticket}-") as scratch:
            tender = Path(scratch).resolve() / "tender"
            run = Path(scratch).resolve() / "runs" / str(self.tender) / str(self.run)
            run.mkdir(parents=True)
            self.inputs(read_part, tender)
            self.renew()
            with self.heartbeat(lambda: reading.step(run)):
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

            def publish(images: dict[str, bytes]):
                # Binary: as text, the 45 MB of a tender of 402 pages took longer than a statement may.
                self.db.execute("SELECT publish_job(%s,%s,%s,%s,%s,%s,%s,%s,%b)", (
                    *self.key, Jsonb(bundle), Jsonb(report), Jsonb(history) if history else None,
                    Jsonb(sources), list(images), list(images.values())))

            held = {name: pages.pop(name) for name in calls.held & pages.keys()}
            try:
                publish(pages)
            except psycopg.errors.CheckViolation:
                if not held:
                    raise
                publish(pages | held)

    def fail(self, detail=None):
        self.db.execute("SELECT fail_job(%s,%s,%s,%s,%s)",
                        (*self.key, self.phase, Jsonb(detail) if detail else None))


@dataclass
class Calls:
    attempt: Attempt
    gateway: "Connection"
    run: Path
    tender: Path
    allowed: dict[Path, tuple[str, str]] = field(default_factory=dict)
    locks: dict[str, threading.Lock] = field(default_factory=dict)
    saved: set[str] = field(default_factory=set)
    held: set[str] = field(default_factory=set)    # pages of groups that an earlier release stored
    asked: set[str] = field(default_factory=set)    # steps that had no stored answer, a half by its group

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

    def pause(self, seconds: float):
        """Wait, and stop within a second of a cancel or a lost lease."""
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0:
            time.sleep(min(left, 1))
            try:
                self.attempt.renew()
            except psycopg.errors.InsufficientPrivilege:
                raise reading.Refused(409, "model step stopped") from None
            except psycopg.OperationalError:
                pass    # The heartbeat decides whether a lost connection lost the lease.

    def checkpoint(self):
        inventory, snapshot, pages = reading.checkpoint(self.run, self.saved)
        if snapshot:
            _, run, ticket = self.attempt.key
            snapshot |= {"slug": str(self.attempt.tender), "run_id": str(run), "attempt": str(ticket),
                         "rows": [], "tallies": []}    # checkpoint_job still takes a group's requirements and counts
        try:
            self.attempt.db.execute("SELECT checkpoint_job(%s,%s,%s,%s,%s,%s,%s)", (
                *self.attempt.key, Jsonb(inventory) if inventory is not None else None,
                Jsonb(snapshot) if snapshot else None, list(pages), list(pages.values())))
            self.saved.update(pages)
        except psycopg.errors.CheckViolation:
            # An earlier release stored this group with its requirements and counts, and perhaps without a page that the
            # result cites. The group stays as it is. Its answers are stored too, so nothing was asked for it now.
            if not snapshot or f"list-{snapshot['group']}" in self.asked:
                raise
            self.held.update(pages)
        if inventory is not None:
            if not any(f["pages"] for f in inventory):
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
            if doc["kind"] == "pdf" and len(doc["pages"]) == 1 and path.stat().st_size > MAX_ATTACHMENT:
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

    def extra(self) -> dict[str, int]:
        """How many answers beyond two each step may ask for, from the times the stopped reading was put back."""
        row = self.attempt.db.execute("SELECT job_extra(%s,%s,%s)", self.attempt.key).fetchone()
        assert row
        return row[0]

    def save_cut(self, original: Path, path: Path, data: bytes):
        if len(data) > MAX_ATTACHMENT:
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
            if size > MAX_ATTACHMENT or remaining < 0:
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
        section = None
        if step.startswith("posts-"):
            section = next((e.get("section") for e in reading.events(self.run)
                            if e["event"] == "start" and e["step"] == step.partition(":")[0]), None)
        call = PaidCall(self.attempt, step, digest, section, sources)
        lock = self.locks.setdefault(step, threading.Lock())
        with lock:
            if prior := call.lookup():
                return prior[1]

        def send() -> bytes:
            with lock:
                waited, paused = False, 0
                while True:
                    # An earlier delivery may have settled while waiting for budget or the step lock.
                    if prior := call.lookup():
                        return prior[1]
                    if call.retry > paused:
                        paused = call.retry
                        # The eighth refusal stopped the reading. A reading put back begins with eight new tries.
                        if paused % TRIES:
                            self.pause(backoff(paused % TRIES))
                        continue
                    tried = call.retry
                    status, reply, answer = self.gateway.ask(route, model, raw, scope=call)
                    if status == 200 and call.settled == answer:
                        return answer
                    if status in (429, 500, 503):
                        with suppress(psycopg.errors.InsufficientPrivilege, psycopg.errors.RaiseException):
                            if prior := call.lookup():
                                return prior[1]
                            if call.retry > tried:
                                continue
                    delay = reply.get("Retry-After", "")
                    if (waited or status != 429 or answer != BUSY.encode()
                            or not delay.isdigit() or int(delay) > WAIT):
                        if status == 429:
                            admission = reply.get("X-Estim-Admission")
                            if admission in WHY:
                                self.refusal = admission
                            elif answer == BUSY.encode():
                                self.refusal = "busy"
                        break
                    waited = True
                    self.pause(int(delay))
                raise reading.Refused(status if status != 200 else 409, "model step stopped")

        self.asked.add("-".join(step.partition(":")[0].split("-")[:2]))
        return send


@dataclass
class PaidCall:
    attempt: Attempt
    step: str
    fingerprint: bytes
    section: str | None
    sources: tuple[Source, ...] = ()
    settled: bytes | None = None
    retry: int = 0

    @property
    def key(self):
        """The first try's key comes from the step, and each later try's from the try before."""
        key = uuid5(self.attempt.run, self.step)
        for _ in range(self.retry):
            key = uuid5(key, "retry")
        return key

    def lookup(self):
        """The step's answer, or None for the try to send now. A try with no answer was refused for free."""
        row = self.attempt.db.execute("SELECT * FROM replay_step(%s,%s,%s,%s,%s,%s)",
                                      (*self.attempt.key, self.step, self.key, self.fingerprint)).fetchone()
        if row and row[1] is None:
            self.retry += 1
            return self.lookup()
        return row


def deliver(attempt: Attempt, read_part: ReadPart, scratch: Path, reader: Reader, gateway: "Connection"):
    db = attempt.db
    try:
        if attempt.phase == "pending_verification":
            attempt.inputs(read_part, None)
            db.execute("SELECT seal_job(%s,%s,%s)", attempt.key)
        else:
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
