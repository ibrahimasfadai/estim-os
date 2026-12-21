"""Private mode on this machine, as the Finland deployment runs it: PostgreSQL, the API with DATABASE_URL and managed
readings, the stand-in of Google's log-in and the app. One invented firm with one invented account holds a finished
reading built from a stored run and one tender for each state a reading can be in. No worker runs and no process
here reaches a model or any address but 127.0.0.1. Run with python -I. Ctrl-C stops it and deletes the cluster."""
import argparse
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from collections import Counter
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager, suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import LiteralString, cast
from uuid import UUID, uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import psycopg
from psycopg.types.json import Jsonb

from api.uploads import CHUNK
from tools.managed_service import local_only

ROOT = Path(__file__).resolve().parents[1]
DATA = Path(os.environ.get("ESTIM_DATA") or "~/estim-os-data").expanduser()
# No run in runs/ is by the integrated reader yet. This is its paid reading of 19 Dec of the 402-page tender that
# Finland's proof read on 21 Dec, kept with the tender's files. Today's code builds the result again from its answers.
RUN = DATA / "reviews/2026-12-18/whole-reading/next/fast-01/data/runs/tender/20261219-091015"
EMAIL, PASSWORD, FIRM = "estimator@example.test", "lokal-demo-1", "Exempelfirman AB"
PROJECT, KEY = "standin-project", "standin-key"    # PROJECT and KEY in tests/standin_identity.py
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
        return [*stored.files, *({"name": name, "bytes": 48213 + i, "kind": "unread", "pages": 0, "reason": why}
                                 for i, (name, why) in enumerate(UNREAD))]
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


@contextmanager
def cluster(root: Path) -> Iterator[str]:
    """A PostgreSQL cluster of its own on a private Unix socket, as the tests start one, with the schema applied."""
    sock = Path(tempfile.mkdtemp(prefix="estim-", dir="/tmp"))    # below the 103-byte limit of a socket's path
    data = root / "postgres"
    try:
        subprocess.run(["initdb", "-D", data, "--no-locale", "-E", "UTF8", "-U", "postgres", "-A", "trust"],
                       check=True, capture_output=True)
        # A cluster deleted on exit need not survive a crash: fsync off.
        subprocess.run(["pg_ctl", "-D", data, "-l", root / "postgres.log", "-o", f"-F -h '' -k '{sock}'", "-w",
                        "start"], check=True, capture_output=True)
        try:
            url = f"host='{sock}' dbname=postgres"
            with psycopg.connect(url, user="postgres", autocommit=True) as owner:
                owner.execute("CREATE ROLE estim_app LOGIN")
                owner.execute(cast(LiteralString, (ROOT / "api/schema.sql").read_text()))
            yield url
        finally:
            subprocess.run(["pg_ctl", "-D", data, "-w", "-m", "fast", "stop"], check=True, capture_output=True)
    finally:
        shutil.rmtree(sock, ignore_errors=True)


def ask(url: str, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    with urllib.request.urlopen(urllib.request.Request(url, data, {"Content-Type": "application/json"})) as r:
        return json.loads(r.read() or b"{}")


def answers(url: str) -> bool:
    try:
        urllib.request.urlopen(url, timeout=2).close()
    except urllib.error.HTTPError:
        return True
    except OSError:
        return False
    return True


def started(stack: ExitStack, args: list[str], env: dict, cwd: Path = ROOT) -> subprocess.Popen:
    child = subprocess.Popen(args, env=env, cwd=cwd, start_new_session=True, stdout=subprocess.DEVNULL)

    def stop():
        with suppress(ProcessLookupError):
            os.killpg(child.pid, signal.SIGTERM)
        try:
            child.wait(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(child.pid, signal.SIGKILL)

    stack.callback(stop)
    return child


def wait(url: str, children: list[subprocess.Popen]) -> None:
    deadline = time.monotonic() + 120
    while not answers(url):
        if any(c.poll() is not None for c in children) or time.monotonic() > deadline:
            raise SystemExit(f"{url} did not start")
        time.sleep(0.3)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run", type=Path, default=RUN, help="the finished integrated run to build the result from")
    ap.add_argument("--app-port", type=int, default=5175)
    ap.add_argument("--api-port", type=int, default=8777)
    ap.add_argument("--id-port", type=int, default=8775)
    a = ap.parse_args()
    if not a.run.is_dir():
        raise SystemExit(f"no run folder {a.run}")
    for tool in ("initdb", "pg_ctl", "bun"):
        if not shutil.which(tool):
            raise SystemExit(f"put {tool} on PATH")
    sys.addaudithook(local_only)
    # Stop as Ctrl-C does when the terminal closes or a parent stops it, and even when started in the background.
    signal.signal(signal.SIGINT, signal.default_int_handler)
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    google, api, app = (f"http://127.0.0.1:{p}" for p in (a.id_port, a.api_port, a.app_port))
    with ExitStack() as stack:
        root = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="estim-private-")))
        # Nothing here may read the data folder's .env, which names the development AI gateway, or ask a model.
        env = {k: v for k, v in os.environ.items() if not k.startswith(("AI_GATEWAY", "DATABASE", "GOOGLE", "ESTIM_"))}
        env |= {"ESTIM_DATA": str(root), "AI_GATEWAY_URL": "http://127.0.0.1:9", "AI_GATEWAY_TOKEN": "none"}
        os.environ |= {k: env[k] for k in ("ESTIM_DATA", "AI_GATEWAY_URL", "AI_GATEWAY_TOKEN")}
        url = stack.enter_context(cluster(root))
        identity = started(stack, [sys.executable, "-I", "tests/standin_identity.py", str(a.id_port)], env)
        (root / "runs").mkdir()
        server = started(stack, [sys.executable, "-I", "tests/replica.py", "--port", str(a.api_port)],
                         env | {"DATABASE_URL": url + " user=estim_app", "GOOGLE_CLOUD_PROJECT": PROJECT,
                                "IDENTITY_API_KEY": KEY, "IDENTITY_URL": google,
                                "GCE_METADATA_HOST": f"127.0.0.1:{a.id_port}"})
        web = started(stack, ["bun", "run", "dev", "--host", "127.0.0.1", "--port", str(a.app_port), "--strictPort"],
                      env | {"VITE_ESTIM_API": "/", "ESTIM_API": api}, ROOT / "app")
        children = [identity, server, web]
        print(f"building the result of {a.run} again from its answers", flush=True)
        began = time.monotonic()
        result = stored(a.run, root / "copy")
        print(f"built in {time.monotonic() - began:.0f} s; seeding the tenders", flush=True)
        wait(google + "/standin", children)
        account = {"email": EMAIL, "password": PASSWORD, "emailVerified": True}
        uid = ask(google + "/standin", {"add": account})["localId"]
        with psycopg.connect(url, user="postgres", options="-c search_path=estim,pg_catalog") as db:
            firm = one(db, "INSERT INTO firms (name) VALUES (%s) RETURNING id", (FIRM,))
            person = one(db, "INSERT INTO people (issuer, uid) VALUES (%s,%s) RETURNING id", (PROJECT, uid))
            suffix = uuid4().hex[:20]
            db.execute("INSERT INTO memberships VALUES (%s,%s,'admin')", (firm, person))
            db.execute("INSERT INTO firm_buckets VALUES (%s,%s)", (firm, suffix))
            db.execute("INSERT INTO tender_creators VALUES (%s,%s)", (firm, person))
            db.execute("INSERT INTO reading_grants VALUES (%s,%s)", (firm, person))
            began = time.monotonic()
            seeded = seed(db, person, firm, suffix, result)
        print(f"seeded in {time.monotonic() - began:.0f} s", flush=True)
        wait(api + "/api/me", children)
        wait(app, children)
        print(f"\nopen {app}/logga-in and log in as {EMAIL} with {PASSWORD}    (Ctrl-C stops everything)", flush=True)
        for name, path in seeded:
            print(f"  {app}{path}  {name}", flush=True)
        with psycopg.connect(url, user="postgres", autocommit=True, options="-c search_path=estim,pg_catalog") as db:
            beat = 0.0
            while all(c.poll() is None for c in children):
                if time.monotonic() - beat > 15:
                    # A reading that runs shows fresh progress, as a worker's heartbeat gives it.
                    db.execute("UPDATE jobs SET progress = clock_timestamp() WHERE lease_until > clock_timestamp()")
                    db.execute("UPDATE job_attempts SET heartbeat = clock_timestamp() WHERE ended IS NULL")
                    beat = time.monotonic()
                time.sleep(1)
        raise SystemExit("a server stopped")


if __name__ == "__main__":
    with suppress(KeyboardInterrupt):
        main()
