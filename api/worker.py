"""One PostgreSQL delivery at a time. The reader gets a private tender, run folder and scoped model call."""
import hashlib
import json
import tempfile
import threading
from collections.abc import Callable
from contextlib import contextmanager, nullcontext, suppress
from dataclasses import dataclass, field
from pathlib import Path
from uuid import UUID, uuid5

import psycopg
from psycopg.types.json import Jsonb

from ai_gateway.serve import EXPERIMENT, Gateway, StoreError
from api import reading
from api.objects import Part
from api.uploads import CHUNK

ReadPart = Callable[[Part, int], bytes]
Reader = Callable[[Path, Path, "Calls"], None]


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

    @property
    def key(self):
        return self.firm, self.run, self.ticket

    def renew(self):
        self.db.execute("SELECT renew_job(%s,%s,%s,%s)", (*self.key, self.phase))

    @contextmanager
    def heartbeat(self):
        done = threading.Event()

        def maintain():
            while not done.wait(15):
                try:
                    self.renew()
                except psycopg.Error:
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
                    raw = read_part(part, generation)
                    part.check(raw, 409)
                    digest.update(raw)
                    if out is not None:
                        out.write(raw)
            if folder is None:
                self.db.execute("SELECT verify_file(%s,%s,%s,%s,%s)", (*self.key, version, digest.hexdigest()))
            elif digest.hexdigest() != self.verified.get(version):
                raise reading.Refused(409, "changed input")

    def read(self, read_part: ReadPart, root: Path, reader: Reader, gateway: Gateway):
        with tempfile.TemporaryDirectory(dir=root, prefix=f"{self.ticket}-") as scratch:
            tender = Path(scratch).resolve() / "tender"
            run = Path(scratch).resolve() / "runs" / str(self.tender) / str(self.run)
            run.mkdir(parents=True)
            self.inputs(read_part, tender)
            self.renew()
            with self.heartbeat():
                try:
                    reader(tender, run, Calls(self, gateway, run))
                except (ValueError, reading.Refused, StoreError):
                    self.fail(reading.failure(run))
                    return
            bundle, report = reading.result(run)
            ledger = run / "attempts.jsonl"
            history = [json.loads(row) for row in ledger.read_bytes().splitlines()] if ledger.exists() else None
            self.db.execute("SELECT publish_job(%s,%s,%s,%s,%s,%s)",
                            (*self.key, Jsonb(bundle), Jsonb(report), Jsonb(history) if history else None))

    def fail(self, detail=None):
        self.db.execute("SELECT fail_job(%s,%s,%s,%s,%s)",
                        (*self.key, self.phase, Jsonb(detail) if detail else None))


@dataclass
class Calls:
    attempt: Attempt
    gateway: Gateway
    run: Path
    locks: dict[str, threading.Lock] = field(default_factory=dict)
    saved: set[str] = field(default_factory=set)

    def checkpoint(self):
        inventory, snapshot, pages = reading.checkpoint(self.run, self.saved)
        if snapshot:
            snapshot["attempt"] = str(self.attempt.ticket)
        self.attempt.db.execute("SELECT checkpoint_job(%s,%s,%s,%s,%s,%s,%s)", (
            *self.attempt.key, Jsonb(inventory) if inventory is not None else None,
            Jsonb(snapshot) if snapshot else None, list(pages), list(pages.values())))
        self.saved.update(pages)

    def restore_cuts(self):
        for name, pdf in self.attempt.db.execute("SELECT path, pdf FROM job_cuts(%s,%s,%s)", self.attempt.key):
            if Path(name).name != name or not name.endswith(".pdf"):
                raise ValueError("invalid cut")
            path = self.run / "cuts" / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(pdf)

    def save_cut(self, name: str, data: bytes):
        self.attempt.db.execute("SELECT save_cut(%s,%s,%s,%s,%s)", (*self.attempt.key, name, data))

    def __call__(self, step: str, route: str, model: str, body: dict) -> bytes:
        # Only duplicate deliveries of the same step wait for each other. Each
        # waiter rechecks the lease and payload before it can read the stored answer.
        raw = json.dumps(body, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        fingerprint = hashlib.sha256(json.dumps([route, model]).encode() + raw).digest()
        call = PaidCall(self.attempt, step, fingerprint)
        with self.locks.setdefault(step, threading.Lock()):
            if prior := call.lookup(False):
                return prior[1]
            headers = {"x-run": str(self.attempt.run), "x-step": str(call.key), "x-experiment": EXPERIMENT}
            status, _, answer = self.gateway.ask(route, model, raw, headers, scope=call)
            if status != 200 or not call.settled:
                raise reading.Refused(status if status != 200 else 409, "model step stopped")
            return answer


@dataclass
class PaidCall:
    attempt: Attempt
    step: str
    fingerprint: bytes
    settled: bool = False

    @property
    def key(self):
        return uuid5(self.attempt.run, self.step)

    def lookup(self, reserve: bool):
        return self.attempt.db.execute("SELECT * FROM paid_step(%s,%s,%s,%s,%s,%s,%s)",
                                       (*self.attempt.key, self.step, self.key, self.fingerprint, reserve)).fetchone()

    def reserve(self):
        # Called after gateway admission, immediately before the provider request.
        # Autocommit makes this barrier durable even if the process never comes back.
        if not self.lookup(True):
            raise reading.Refused(409, "dispatch refused")

    def receive(self, receipt: str, status: int, usd: float | None, answer: bytes | None):
        cost = None if usd is None else str(usd)
        row = self.attempt.db.execute("SELECT receive_step(%s,%s,%s,%s,%s,%s,%s,%s)",
                                      (*self.attempt.key, self.key, receipt, status, cost, answer)).fetchone()
        self.settled = bool(row and row[0])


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
        try:
            if attempt.phase == "pending_verification":
                attempt.inputs(read_part, None)
                db.execute("SELECT seal_job(%s,%s,%s)", attempt.key)
            else:
                assert reader and gateway
                attempt.read(read_part, scratch, reader, gateway)
        except psycopg.errors.InsufficientPrivilege:
            pass  # Lost the lease or access. A stale delivery may not even stop a newer attempt.
        except (reading.Refused, ValueError, FileExistsError, psycopg.errors.RaiseException) as error:
            if isinstance(error, reading.Refused) and error.status == 503:
                raise  # Transient storage error. Expiry makes this delivery eligible again.
            with suppress(psycopg.errors.InsufficientPrivilege):
                attempt.fail()
        return True
