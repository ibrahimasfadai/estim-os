"""./dev: the product as Finland runs it, on this machine and on invented data. PostgreSQL, the API with DATABASE_URL,
the AI gateway, the file service, the worker with the live reader and the app, around a stand-in for Google
(ai_gateway/fake.py) and for its log-in (tests/standin_identity.py). The invented tender in tests/tender goes in
through the API's upload and the worker reads it, so a finished tender is there to open. With --run, a second firm
holds a stored reading and one tender for each state a reading can be in. This program, the API, the services and the
worker may reach only 127.0.0.1. Ctrl-C stops it and deletes everything it made."""
import argparse
import hashlib
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from collections import Counter
from collections.abc import Callable, Iterator, Mapping
from contextlib import ExitStack, contextmanager, suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import LiteralString, TypeVar, cast
from urllib.parse import urlsplit
from uuid import UUID, uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import psycopg
from psycopg.types.json import Jsonb

from ai_gateway import fake
from api.uploads import CHUNK
from tests.client import Client
from tests.standin_identity import KEY, PROJECT, TOKEN, Identity
from tools.managed_service import local_only

ROOT = Path(__file__).resolve().parents[1]
T = TypeVar("T")
# Each stops as Ctrl-C does: Ctrl-C itself, a parent that stops it and a terminal that closes. Set even when a shell
# started this in the background with SIGINT ignored.
STOPS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
EMAIL, PASSWORD, FIRM = "estimator@example.test", "lokal-demo-1", "Exempelfirman AB"
STORED_EMAIL, STORED_FIRM = "stored@example.test", "Lagrade läsningar AB"    # --run's account and firm
WORKER = "estim_consumer"
# The quality pass adds these to the reading's audit. A reading made before it has none.
QUALITY = {"missing_materials": {}, "duplicate_purchases": [], "undocumented_purchases": [], "assumed_purchases": []}
# Files a reading does not read, for the tender that stops on them. Each has a reason in app/src/app/reading.ts.
UNREAD = [("Ritningar/E-20 Plan 2.dwg", "dwg"), ("Handlingar/Beskrivning.pages", "type"),
          ("Handlingar/Mängdförteckning.xls", "xls"), ("Bilagor.zip", "zip")]


@dataclass(frozen=True)
class Stored:
    """What a managed run keeps on the server, built by today's code from a stored run's answers."""
    run: Path    # the copy the result was built in, which the previews are boxed from
    name: str
    bundle: dict
    report: dict
    ledger: list | None
    sources: dict
    files: list[dict]    # the file check
    manifest: list[dict]    # the uploaded files: path, size, sha256, digests
    krav: list[dict]
    tallies: list[dict]

    def page(self, name: str) -> bytes:
        return (self.run / "b/pages" / name).read_bytes()

    def preview(self, processed: int, limit: int | None) -> tuple[dict, dict[str, bytes]]:
        """The checked requirements and counts of the first pages read, as a checkpoint commits them."""
        from api import reading
        from pipeline import preview

        files = json.loads((self.run / "intake.json").read_bytes())["files"]
        order = [(f["id"], p["p"]) for f in files for p in f["pages"]]
        allowed = set(order[:processed])
        names = {f["id"]: f["name"] for f in files if "id" in f}

        def inside(*refs) -> bool:
            return all((r["d"], r["p"]) in allowed for r in refs if r)

        rows = [k for k in self.krav if k["refs"] and inside(*k["refs"])][:limit]
        tallies = [t for t in self.tallies if inside(t.get("src"), t.get("guide"), *t["refs"])]
        if limit is not None:
            tallies = tallies[:limit // 3]
        (self.run / "preview.json").unlink(missing_ok=True)
        read = dict(Counter(names[d] for d, _ in order[:processed]))
        if not preview.publish(self.run, rows, processed, len(order), tallies, group=(1, read)):
            raise ValueError("no preview")
        _, snapshot, pages = reading.checkpoint(self.run, set())
        assert snapshot is not None
        snapshot.pop("group")
        return snapshot, pages


def stored(run: Path, scratch: Path) -> Stored:
    """Build the result of a finished integrated run again, asking nothing, in a copy named as the run."""
    from pipeline import load
    from pipeline import run as pipeline
    from pipeline.read import Reader, read, records, step_of

    copy = scratch / run.parent.name / run.name
    shutil.copytree(run, copy, symlinks=False)
    meta, data = load(copy / "run.json"), load(copy / "intake.json")
    if not meta["settings"].get("integrated"):
        raise SystemExit(f"{run} was not read by the integrated reader")
    reader = Reader(copy, data, meta["settings"]["model"], meta["settings"]["thinking"], stored=True,
                    integrated=meta["settings"]["integrated"])
    draft = read(reader)
    if unused := [step_of(name) for name in records(copy) if copy / "calls" / name not in reader.used]:
        raise SystemExit(f"the records of {', '.join(unused)} answer no step this code asks")
    tallies = list(draft["tallies"])
    files, checked = pipeline.result(copy, data, draft, meta["created"])
    audit = checked["integrated"]
    for key, empty in QUALITY.items():
        audit["closing"].setdefault(key, empty)
    bundle = files["bundle.json"]
    bundle.setdefault("qualityReview", pipeline.quality_review(bundle, audit))
    pipeline.review_sources(copy, files, checked)
    ledger = copy / "attempts.jsonl"
    on_disk = {f["name"]: Path(f["path"]) for f in data["files"]}
    check = [{k: v for k, v in f.items() if k != "why"} for f in load(copy / "files.json")]
    return Stored(copy, bundle["meta"]["name"], bundle, pipeline.report(copy, meta, checked, legacy=reader.legacy),
                  [json.loads(line) for line in ledger.read_bytes().splitlines()] if ledger.exists() else None,
                  files["sources.json"], check,
                  [described(f["name"], f["bytes"], on_disk.get(f["name"])) for f in check], bundle["krav"], tallies)


def described(path: str, size: int, source: Path | None = None) -> dict:
    """An uploaded file as its manifest holds it. A file not on disk gets invented digests."""
    if source and source.is_file():
        raw = source.read_bytes()
        parts = [hashlib.sha256(raw[i:i + CHUNK]).hexdigest() for i in range(0, len(raw), CHUNK)]
        return {"path": path, "size": len(raw), "sha256": hashlib.sha256(raw).hexdigest(), "digests": parts}
    seed = hashlib.sha256(path.encode()).hexdigest()
    parts = [hashlib.sha256(f"{seed}:{i}".encode()).hexdigest() for i in range((size + CHUNK - 1) // CHUNK)]
    return {"path": path, "size": size, "sha256": seed, "digests": parts}


@dataclass(frozen=True)
class State:
    """One seeded tender. stage says how far it came: open (uploaded, never sent), check-queued, checking,
    check-expired, check-stopped, queued, reading, stopped or completed. read is (pages read, rows shown) of its
    preview."""
    name: str
    stage: str
    reason: str | None = None
    failure: dict | None = None
    refusal: str | None = None
    read: tuple[int, int | None] | None = None
    steps: int = 41
    files: str | None = "check"    # the file check: check, duplicate, unread or None before intake
    step: str | None = None    # the step the worker names once the files are read: facts, build or link
    extra: list[tuple[str, int]] = field(default_factory=list)    # uploaded files beyond the tender's own


def states(stored: Stored) -> list[State]:
    """Each state the reading screens tell apart (app/src/app/progress.ts and app/src/app/reading.ts), from the job
    states and stop reasons of api/schema.sql."""
    total = sum(f["pages"] for f in stored.files)

    def upto(pages: int, rows: int) -> tuple[int, int]:
        """(pages read, rows shown) of a reading that stopped part way, within a shorter tender's pages."""
        return min(pages, total), rows

    some = upto(120, 40)
    # The file the storage and size stops name: the largest one-page PDF, else the largest PDF, else the largest file.
    pdf = max(stored.files, key=lambda f: (f["kind"] == "pdf", f["pages"] == 1, f["bytes"]))
    first = stored.files[0]
    sections = stored.bundle["sections"]
    section = sections[min(4, len(sections) - 1)]["name"] if sections else None
    copy = {"name": f"Kopior/{first['name'].rsplit('/', 1)[-1]}", "bytes": first["bytes"]}

    def stop(name, reason="reader_failed", **kw):
        return State(name, "stopped", reason, **kw)

    def at(step, why="invalid", part=None):
        return {"step": step, "section": part, "reason": why}

    return [
        State(stored.name, "completed", read=(total, None), steps=len(stored.report["calls"])),
        State("Ej inskickad", "open"),
        State("Filkontroll i kö", "check-queued", files=None),
        State("Filkontroll pågår", "checking", files=None),
        State("Läsning i kö", "queued", files=None),
        State("Läsning pågår", "reading", read=upto(180, 150)),
        State("Läsning efter sista sidan", "reading", read=(total, 150), step="build"),
        State("Dubblett i underlaget", "reading", read=upto(60, 40), files="duplicate",
              extra=[(copy["name"], copy["bytes"])]),
        stop("Avbruten", "cancelled", read=upto(140, 60)),
        stop("Stopp · dagens budget", refusal="day", failure=at("list-30", "gateway"), read=some),
        stop("Stopp · månadens budget", refusal="month", failure=at("list-30", "gateway"), read=some),
        stop("Stopp · total budget", refusal="experiment", failure=at("list-30", "gateway"), read=some),
        stop("Stopp · modelltjänsten pausad", refusal="paused", failure=at("list-30", "gateway"), read=some),
        stop("Stopp · andra läsningar", refusal="busy", failure=at("list-30", "gateway"), read=some),
        stop("Stopp · oklar kostnad", "reconciliation", failure=at("list-30", "reconciliation"), read=some),
        stop("Stopp · lästjänsten nekade", "provider_refused", failure=at("list-30", "provider_refused"), read=some),
        stop("Stopp · lästjänsten blockerade", "provider_blocked", failure=at("list-30", "provider_blocked"),
             read=some),
        stop("Stopp · svaret gick inte att kontrollera", "invalid_provider_answer",
             failure=at("list-30", "invalid_provider_answer"), read=some),
        stop("Stopp · för många avbrott", "attempts_exhausted", read=some),
        stop("Stopp · inga fler frågor", failure={"reason": "gateway"}, read=some),
        stop("Stopp · lagringsutrymmet tog slut", failure={"reason": "worker-capacity"}, read=some),
        stop("Stopp · originalet gick inte att hämta", failure={"file": pdf["name"], "reason": "input-unavailable"},
             files=None, steps=0),
        State("Stopp · originalet vid filkontrollen", "check-stopped", "invalid_input",
              {"file": pdf["name"], "reason": "input-unavailable"}, files=None, steps=0),
        stop("Stopp · ett avsnitt blev inte klart", failure=at("posts-5", part=section), read=(total, 300)),
        stop("Stopp · filer läses inte", failure={"reason": "unsupported", "step": "intake"}, files="unread",
             steps=0, extra=[(name, 48213 + i) for i, (name, _) in enumerate(UNREAD)]),
        stop("Stopp · för stor del", failure={"file": pdf["name"], "reason": "too-large", "step": "intake"},
             steps=0),
        stop("Stopp · resultatet gick inte att verifiera", failure={"reason": "record"}, read=(total, 60)),
        stop("Stopp · anbudsformuläret", failure=at("form-1"), read=(total, 60)),
        stop("Stopp · fördelningen på avsnitt", failure=at("frame"), read=(total, 60)),
        stop("Stopp · slutkontrollen", failure=at("review"), read=(total, 60)),
        stop("Stopp · sidorna gick inte att läsa", failure=at("intake", "failed"), files=None, steps=0),
        stop("Stopp · kraven kunde inte kontrolleras", failure=at("list-30"), read=some),
        State("Stopp · tiden för filkontrollen gick ut", "check-expired", files=None, steps=0),
        State("Stopp · underlaget gick inte att verifiera", "check-stopped", "invalid_input", files=None, steps=0),
        stop("Stopp · behörigheten ändrades", "revoked", read=some),
        stop("Stopp · spärrad efter återställning", "recovery_hold", read=some),
    ]


def file_check(stored: Stored, kind: str | None) -> list[dict] | None:
    if kind is None:
        return None
    if kind == "duplicate":
        first = stored.files[0]
        name = f"Kopior/{first['name'].rsplit('/', 1)[-1]}"
        return [*stored.files, {"name": name, "bytes": first["bytes"], "kind": "duplicate", "pages": 0,
                                "duplicate_of": first["name"]}]
    if kind == "unread":
        return [{"name": name, "bytes": 48213 + i, "kind": "unread", "pages": 0, "reason": why}
                for i, (name, why) in enumerate(UNREAD)]
    return stored.files


def seed(db: psycopg.Connection, person: UUID, firm: UUID, suffix: str, stored: Stored) -> list[tuple[str, str]]:
    """Every seeded tender as (name, path in the app). The times run back from now, the newest first."""
    out, previews = [], {}
    now = datetime.now(UTC)
    for i, state in enumerate(states(stored)):
        submitted = now - timedelta(minutes=30 + 7 * i, seconds=20)
        if state.read and state.read not in previews:
            previews[state.read] = stored.preview(*state.read)
        tender = add(db, person, firm, suffix, stored, state, submitted, previews.get(state.read, (None, {})))
        out.append((state.name, f"/nytt/{tender}" if state.stage == "open" else f"/p/{tender}/oversikt"))
    return out


def one(db: psycopg.Connection, sql: LiteralString, params: tuple) -> UUID:
    row = db.execute(sql, params).fetchone()
    assert row
    return row[0]


def add(db: psycopg.Connection, person: UUID, firm: UUID, suffix: str, stored: Stored, state: State,
        submitted: datetime, shown: tuple[dict | None, dict[str, bytes]]) -> UUID:
    """One tender with its upload, files, job, attempts, cited pages and, when finished, its result, written as the
    rows a worker leaves. The schema's triggers act on update and delete, so these inserts pass them by."""
    stage = state.stage
    sealed = stage in ("queued", "reading", "stopped", "completed")
    tender = one(db, "INSERT INTO tenders (firm, name, managed) VALUES (%s,%s,true) RETURNING id", (firm, state.name))
    db.execute("INSERT INTO assignments VALUES (%s,%s,%s,'owner')", (firm, tender, person))
    upload = {"open": "open", "check-queued": "pending_verification", "checking": "pending_verification",
              "check-expired": "pending_verification", "check-stopped": "cancelled"}.get(stage, "sealed")
    expires = submitted - timedelta(minutes=1) if stage == "check-expired" else submitted + timedelta(hours=24)
    if stage == "open":
        expires = datetime.now(UTC) + timedelta(hours=23)
    db.execute("INSERT INTO uploads (firm, tender, person, request, suffix, expires, state)"
               " VALUES (%s,%s,%s,%s,%s,%s,%s)", (firm, tender, person, uuid4(), suffix, expires, upload))
    manifest = [*stored.manifest, *(described(path, size) for path, size in state.extra)]
    versions = {}
    for f in manifest:
        versions[f["path"]] = version = uuid4()
        db.execute("INSERT INTO file_versions (firm, tender, id, path, size, sha256, digests, generations)"
                   " VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                   (firm, tender, version, f["path"], f["size"], f["sha256"] if sealed else None, f["digests"],
                    list(range(1, len(f["digests"]) + 1))))
    if stage == "open":
        return tender
    checking = stage == "checking"
    count = {"check-queued": 0, "check-expired": 0, "checking": len(manifest) * 2 // 5,
             "check-stopped": len(manifest) // 3}.get(stage, len(manifest))
    verified = {str(versions[f["path"]]): f["sha256"] for f in manifest[:count]}
    run, attempts = uuid4(), []
    check_start = submitted + timedelta(seconds=48)
    sealed_at = check_start + timedelta(seconds=22) if sealed else None
    if stage in ("checking", "check-stopped") or sealed:
        attempts.append(("pending_verification", submitted, check_start,
                         sealed_at or (None if checking else check_start + timedelta(seconds=9)),
                         "sealed" if sealed else None if checking else "stopped"))
    read_start = sealed_at + timedelta(seconds=20) if sealed_at else None
    finished = None
    if stage in ("reading", "stopped", "completed"):
        assert sealed_at and read_start
        finished = None if stage == "reading" else read_start + timedelta(minutes=14 if stage == "completed" else 4)
        attempts.append(("reading", sealed_at, read_start, finished, None if finished is None else stage))
    if stage == "check-stopped":
        finished = check_start + timedelta(seconds=9)
    tickets = [uuid4() for _ in attempts]
    ticket = tickets[-1] if tickets else None
    preview, pages = shown
    if preview:
        preview = preview | {"slug": str(tender), "run_id": str(run), "attempt": str(ticket), "version": uuid4().hex}
    running = stage in ("checking", "reading")
    job_state = {"check-queued": "pending_verification", "checking": "pending_verification",
                 "check-expired": "pending_verification", "check-stopped": "stopped"}.get(stage, stage)
    last = finished or datetime.now(UTC)
    draft = [{"nr": p["nr"], "name": p["name"], "q": p["q"], "unit": p["unit"]} for p in stored.bundle["posts"]]
    db.execute("""
        INSERT INTO jobs (firm, tender, id, submitted, sealed, progress, first_source, finished, refusal, person,
                          suffix, inputs, verified, verified_bytes, steps, state, reason, attempt, worker,
                          lease_until, verified_files, files, preview, failure, draft, step)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,upload_inputs(%s),%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
    """, (firm, tender, run, submitted, sealed_at, min(last, datetime.now(UTC)) if attempts else None,
          read_start + timedelta(seconds=50) if preview and read_start else None, finished, state.refusal, person,
          suffix, tender, Jsonb(verified), sum(f["size"] for f in manifest if str(versions[f["path"]]) in verified),
          state.steps if stage in ("reading", "stopped", "completed") else 0, job_state, state.reason, ticket,
          WORKER if ticket else None, datetime.now(UTC) + timedelta(days=365) if running else None, len(verified),
          Jsonb(file_check(stored, state.files)) if stage in ("reading", "stopped", "completed") and state.files
          else None, Jsonb(preview) if preview else None, Jsonb(state.failure) if state.failure else None,
          Jsonb(draft) if stage == "completed" else None, state.step))
    for (phase, queued, started, ended, outcome), number in zip(attempts, tickets, strict=True):
        db.execute("INSERT INTO job_attempts (firm, job, id, worker, phase, queued, started, heartbeat, ended, outcome)"
                   " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                   (firm, run, number, WORKER, phase, queued, started, ended or datetime.now(UTC), ended, outcome))
    if stage == "completed":
        pages = pages | {name: stored.page(name) for name in stored.sources["pages"]}
    for name, image in pages.items():
        db.execute("INSERT INTO reading_pages (firm, job, attempt, path, image) VALUES (%s,%s,%s,%s,%s)",
                   (firm, run, ticket, name, image))
    if stage == "completed":
        bundle = stored.bundle | {"meta": stored.bundle["meta"] | {"id": str(tender)}}
        report = stored.report | {"slug": str(tender), "run_id": str(run)}
        db.execute("""
            INSERT INTO reading_results (firm, job, attempt, bundle, report, ledger, sources, fingerprint)
            VALUES (%s,%s,%s,%s,%s,%s,%s,'')
        """, (firm, run, ticket, Jsonb(bundle), Jsonb(report), Jsonb(stored.ledger) if stored.ledger else None,
              Jsonb(stored.sources)))
        # Bind the result to its sealed files as publish_job does.
        db.execute("""
            UPDATE reading_results r SET fingerprint = review_fingerprint(j.tender, r.bundle, r.sources, j.files)
            FROM jobs j WHERE (j.firm, j.id) = (r.firm, r.job) AND j.id = %s
        """, (run,))
    return tender


class Switch(fake.Site):
    """The stand-in's model, which app/e2e can stop: POST {"hold": [step], "spoil": [step]} says from now on which of
    the reading's steps (fake.model_step) wait for their answer and which get one that no reading can use."""
    def __init__(self):
        self.hold: list[str] = []
        self.spoil: list[str] = []
        self.changed = threading.Condition()

    def refusal(self, method: str, url: str, headers: Mapping[str, str]) -> None:
        return None

    def handle(self, method: str, url: str, body: bytes | None) -> tuple[int, dict]:
        said = json.loads(body or b"{}")
        with self.changed:
            self.hold, self.spoil = said.get("hold", []), said.get("spoil", [])
            self.changed.notify_all()
        return 200, {}

    def model(self, body: dict) -> tuple[int, dict]:
        step = fake.model_step(body)
        with self.changed:
            self.changed.wait_for(lambda: step not in self.hold)
            return fake.said({}) if step in self.spoil else fake.stored(body)


@contextmanager
def held() -> Iterator[None]:
    """A stop that comes inside waits for the end, so no server is started and then forgotten."""
    came = []
    for number in STOPS:
        signal.signal(number, lambda *_: came.append(True))
    try:
        yield
    finally:
        for number in STOPS:
            signal.signal(number, signal.default_int_handler)
    if came:
        raise KeyboardInterrupt


@dataclass
class Processes:
    """The servers of one start. Each has a process group of its own, which stopping it stops whole, the last started
    first. env is all a server gets from this machine, so none reads a setting, a key or a data folder it was not
    given here."""
    stack: ExitStack
    root: Path
    env: dict[str, str]
    running: dict[str, subprocess.Popen] = field(default_factory=dict)

    def start(self, name: str, args: list[str | Path], env: dict[str, str], cwd: Path = ROOT,
              stop: signal.Signals = signal.SIGTERM, quiet: bool = False) -> None:
        """Start a server, its output in <name>.log and its errors on the terminal, or with quiet in the log too."""
        with held(), (self.root / f"{name}.log").open("wb") as log:
            child = subprocess.Popen(args, env=self.env | env, cwd=cwd, start_new_session=True,
                                     stdin=subprocess.DEVNULL, stdout=log, stderr=log if quiet else None)
            self.stack.callback(end, child, stop)
            self.running[name] = child

    def check(self) -> None:
        for name, child in self.running.items():
            if child.poll() is not None:
                raise SystemExit(f"{name} stopped\n{(self.root / f'{name}.log').read_text(errors='replace')[-2000:]}")

    def wait(self, what: str, there: Callable[[], T | None], seconds: int = 120) -> T:
        """What there gives once it gives something."""
        deadline = time.monotonic() + seconds
        while not (found := there()):
            self.check()
            if time.monotonic() > deadline:
                raise SystemExit(f"{what} did not come in {seconds} s")
            time.sleep(0.3)
        return found

    def address(self, name: str) -> str:
        """Where a server started on any free port says that it listens."""
        said = re.compile(r"(?:^ready |http://127\.0\.0\.1:)(\d+)\b")
        port = self.wait(name, lambda: said.search((self.root / f"{name}.log").read_text()))[1]
        return f"http://127.0.0.1:{port}"


def end(child: subprocess.Popen, stop: signal.Signals) -> None:
    """Stop a server and wait until no process of its group is left."""
    with suppress(ProcessLookupError, PermissionError):    # macOS says the second of a group that only holds the dead
        os.killpg(child.pid, stop)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            child.poll()
            os.killpg(child.pid, 0)
            time.sleep(0.05)
        os.killpg(child.pid, signal.SIGKILL)
    child.wait()


def database(processes: Processes) -> str:
    """PostgreSQL on a private Unix socket, with the schema and the roles Finland's database has."""
    with held():
        sock = Path(tempfile.mkdtemp(prefix="estim-", dir="/tmp"))    # below the 103-byte limit of a socket's path
        processes.stack.callback(shutil.rmtree, sock, ignore_errors=True)
    data = processes.root / "postgres"
    subprocess.run(["initdb", "-D", data, "--no-locale", "-E", "UTF8", "-U", "postgres", "-A", "trust"],
                   env=processes.env, check=True, stdout=subprocess.DEVNULL)
    # A cluster deleted on exit need not survive a crash: fsync off. SIGINT is PostgreSQL's fast shutdown.
    processes.start("postgres", ["postgres", "-D", data, "-F", "-h", "", "-k", sock], {"LC_ALL": "C"},
                    stop=signal.SIGINT, quiet=True)    # with no locale at all it does not start on macOS
    url = f"host='{sock}' dbname=postgres"

    def connected() -> psycopg.Connection | None:
        with suppress(psycopg.OperationalError):
            return psycopg.connect(url, user="postgres", autocommit=True)

    with processes.wait("PostgreSQL", connected) as owner:
        for role in ("estim_app", "estim_consumer", "estim_parts", "estim_gateway"):
            owner.execute(cast(LiteralString, f"CREATE ROLE {role} LOGIN"))
        for path in ("api/schema.sql", "deploy/managed/services.sql"):
            owner.execute(cast(LiteralString, (ROOT / path).read_text()))
    return url


def served(site: fake.Site) -> str:
    server = fake.server(site, 0, quiet=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}"


def product(processes: Processes, url: str, google: Identity, model: Callable[[dict], tuple[int, dict]],
            *serve: str | Path) -> str:
    """Start the API, the AI gateway, the file service and the worker, each on the settings Finland gives it but for a
    stand-in's address in Google's place. serve is the API's own options. The API's address."""
    originals = fake.Bucket(TOKEN)
    cloud = served(fake.Private(originals, PROJECT, model))
    python = [sys.executable, "-I"]
    processes.start("api", [*python, "tests/replica.py", *serve], {
        "ESTIM_DATA": str(processes.root), "DATABASE_URL": url + " user=estim_app", "GOOGLE_CLOUD_PROJECT": PROJECT,
        "IDENTITY_API_KEY": KEY, "IDENTITY_URL": google.url, "GCE_METADATA_HOST": urlsplit(google.url).netloc,
        "LOCAL_STORAGE": served(originals)})

    def service(role: str, **env: str) -> None:
        processes.start(role, [*python, "tools/managed_service.py", role], {
            "ESTIM_SERVICES": "loopback", "PORT": "0", "GOOGLE_CLOUD_PROJECT": PROJECT, "LOCAL_CLOUD": cloud,
            "DATABASE_URL": f"{url} user=estim_{role}", **env})

    limit = "12"    # dollars, of which an answer of the stand-in costs next to nothing
    service("parts", PARTS_TOKEN="storage", LOCAL_STORAGE=cloud)
    service("gateway", AI_GATEWAY_TOKEN="models", ESTIM_PROVIDER="standin", PAGE_KEY="unused",
            K_SERVICE="ai-gateway-dev", FIRESTORE_DATABASE="ai-gateway-dev", FILES_BUCKET=f"{PROJECT}-staging",
            VERTEX_LOCATION="eu", MANAGED_LIMIT_USD=limit, DAY_LIMIT_USD=limit, MONTH_LIMIT_USD=limit,
            DAY_STEP_USD="0")
    service("consumer", PARTS_TOKEN="storage", PARTS_URL=processes.address("parts"), AI_GATEWAY_TOKEN="models",
            AI_GATEWAY_URL=processes.address("gateway"), MANAGED_LIMIT_USD=limit)
    return processes.address("api")


def firm(db: psycopg.Connection, google: Identity, name: str, email: str) -> tuple[UUID, UUID, str]:
    """An invented firm with one account, which may upload and read. The person, the firm and its bucket's suffix."""
    uid = google.add(email, PASSWORD, verified=True)
    company = one(db, "INSERT INTO firms (name) VALUES (%s) RETURNING id", (name,))
    person = one(db, "INSERT INTO people (issuer, uid) VALUES (%s,%s) RETURNING id", (PROJECT, uid))
    suffix = uuid4().hex[:20]
    db.execute("INSERT INTO memberships VALUES (%s,%s,'admin')", (company, person))
    db.execute("INSERT INTO firm_buckets VALUES (%s,%s)", (company, suffix))
    db.execute("INSERT INTO tender_creators VALUES (%s,%s)", (company, person))
    db.execute("INSERT INTO reading_grants VALUES (%s,%s)", (company, person))
    return person, company, suffix


def upload(processes: Processes, api: str, company: UUID) -> str:
    """Send the invented tender as the browser does and wait until the worker has read it. Its path in the app."""
    client = Client(urlsplit(api).port or 0)

    def ask(method: str, path: str, body: dict | None = None) -> dict:
        status, headers, raw = client(method, path, body)
        if status >= 300:
            raise SystemExit(f"{method} {path} answered {status}: {raw.decode()}")
        client.take(status, headers)
        return json.loads(raw)

    client.headers["X-Estim-Session"] = ask("POST", "/api/login", {"email": EMAIL, "password": PASSWORD})["session"]
    sources = {str(path.relative_to(fake.TENDER.parent)): path for path in sorted(fake.TENDER.rglob("*.*"))}
    files = [described(name, path.stat().st_size, path) for name, path in sources.items()]
    sent = ask("POST", f"/api/firms/{company}/uploads", {"name": fake.TENDER.name, "request": str(uuid4()), "files": [
        {k: f[k] for k in ("path", "size", "digests")} for f in files]})
    tender = f"/api/projects/{sent['tender']}"
    for f in sent["files"]:
        raw = sources[f["path"]].read_bytes()
        for part in range(len(f["digests"])):
            status, _, said = client.raw("PUT", f"{tender}/upload", raw[part * CHUNK:(part + 1) * CHUNK],
                                         {"X-Estim-Version": f["version"], "X-Estim-Part": str(part)})
            if status != 204:
                raise SystemExit(f"part {part} of {f['path']} was answered {status}: {said.decode()}")
    run = ask("POST", f"{tender}/upload/seal", {"versions": [f["version"] for f in sent["files"]]})["run_id"]

    def read() -> dict | None:
        job = ask("GET", f"{tender}/runs/{run}")
        return job if job["state"] in ("completed", "stopped") else None

    job = processes.wait("the reading", read)
    if job["state"] != "completed":
        raise SystemExit(f"the reading of {fake.TENDER.name} stopped: {json.dumps(job, ensure_ascii=False)}")
    return f"/p/{sent['tender']}/oversikt"


def answers(url: str) -> bool:
    try:
        urllib.request.urlopen(url, timeout=2).close()
    except urllib.error.HTTPError:
        return True
    except OSError:
        return False
    return True


def run(stack: ExitStack, port: int, reading: Path | None, built: bool) -> None:
    began = time.monotonic()
    root = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="estim-dev-")))
    env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG", "TERM") if k in os.environ} | {"TMPDIR": str(root)}
    processes = Processes(stack, root, env)
    # The pipeline reads settings too when it builds the stored reading again: it finds an empty data folder.
    os.environ.clear()
    os.environ.update(env, ESTIM_DATA=str(root))
    google, switch = Identity(), Switch()
    url = database(processes)
    app = f"http://127.0.0.1:{port}"
    if built:
        subprocess.run(["bunx", "vite", "build", "--outDir", root / "app", "--logLevel", "error"], env=env,
                       cwd=ROOT / "app", check=True)
        api = product(processes, url, google, switch.model, "--port", str(port), "--app", root / "app")
    else:
        api = product(processes, url, google, switch.model, "--port", "0")
        processes.start("app", ["bun", "run", "dev", "--host", "127.0.0.1", "--port", str(port), "--strictPort"],
                        {"VITE_ESTIM_API": "/", "ESTIM_API": api}, ROOT / "app")
    with psycopg.connect(url, user="postgres", autocommit=True, options="-c search_path=estim,pg_catalog") as db:
        _, company, _ = firm(db, google, FIRM, EMAIL)
        db.execute("INSERT INTO worker_firms VALUES (%s,%s)", (WORKER, company))
        path = upload(processes, api, company)
        seeded, shown = [], None
        if reading:
            print(f"building the result of {reading} again from its answers", flush=True)
            result = stored(reading, root / "copy")
            # No row in worker_firms: the worker that runs here must not claim this firm's invented jobs.
            person, shown, suffix = firm(db, google, STORED_FIRM, STORED_EMAIL)
            with db.transaction():
                seeded = seed(db, person, shown, suffix, result)
        processes.wait("the app", lambda: answers(app))
        print(f"\nopen {app}/logga-in and log in as {EMAIL} with {PASSWORD}    (Ctrl-C stops everything)\n"
              f"  {app}{path}  {fake.TENDER.name}, just read from {fake.TENDER.relative_to(ROOT)}\n"
              "Only this invented tender has answers. The reading of any other tender stops.", flush=True)
        if seeded:
            print(f"\nlog in as {STORED_EMAIL} with {PASSWORD} for {reading} and each state of a reading", flush=True)
        for name, path in seeded:
            print(f"  {app}{path}  {name}", flush=True)
        print(f"the stand-ins take a test's word at {served(switch)} (the model) and {google.url} (the log-in)",
              flush=True)
        print(f"started in {time.monotonic() - began:.0f} s", flush=True)
        beat = 0.0
        while True:
            processes.check()
            if shown and time.monotonic() - beat > 15:
                # A seeded reading that runs shows fresh progress, as a worker's heartbeat gives it.
                db.execute("UPDATE jobs SET progress = clock_timestamp() WHERE firm = %s"
                           " AND lease_until > clock_timestamp()", (shown,))
                db.execute("UPDATE job_attempts SET heartbeat = clock_timestamp() WHERE firm = %s AND ended IS NULL",
                           (shown,))
                beat = time.monotonic()
            time.sleep(1)


def main() -> None:
    ap = argparse.ArgumentParser(prog="./dev", description=__doc__)
    ap.add_argument("--port", type=int, default=5173, help="where the app opens; every other server takes a free port")
    ap.add_argument("--run", type=Path, help="a finished run folder of the live reader, to show with each state of a "
                                             "reading")
    ap.add_argument("--built", action="store_true", help="build the app and let the API serve it, as Finland does; "
                                                         "app/e2e runs on this")
    a = ap.parse_args()
    if a.run and not a.run.is_dir():
        raise SystemExit(f"no run folder {a.run}")
    if not shutil.which("initdb") and shutil.which("pg_config"):    # Debian and Ubuntu keep initdb off PATH
        found = subprocess.run(["pg_config", "--bindir"], capture_output=True, text=True, check=True).stdout.strip()
        os.environ["PATH"] = f"{found}:{os.environ['PATH']}"
    for tool in ("initdb", "postgres", "bun"):
        if not shutil.which(tool):
            raise SystemExit(f"put {tool} on PATH")
    with socket.socket() as taken:
        if taken.connect_ex(("127.0.0.1", a.port)) == 0:
            raise SystemExit(f"port {a.port} is taken: give another with --port")
    sys.addaudithook(local_only)
    for number in STOPS:
        signal.signal(number, signal.default_int_handler)
    with ExitStack() as stack:
        try:
            run(stack, a.port, a.run and a.run.resolve(), a.built)
        finally:
            for number in STOPS:    # a second Ctrl-C must not cut the stopping short
                signal.signal(number, signal.SIG_IGN)


if __name__ == "__main__":
    with suppress(KeyboardInterrupt):
        main()
