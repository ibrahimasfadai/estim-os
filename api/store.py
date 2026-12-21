"""The API's store: one pinned run per project and an append-only log of the estimator's changes in SQLite.
See api/README.md."""
import fcntl
import json
import math
import re
import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _text(v):
    return isinstance(v, str)


def _part(v):
    return isinstance(v, dict) and v.keys() <= {"q", "t"} and all(x is None or _num(x) for x in v.values())


def _missing(v):
    """{text, d?, p?}: what the estimator says is missing, and the document and page it was reported from."""
    if not (isinstance(v, dict) and v.keys() <= {"text", "d", "p"} and _text(v.get("text")) and v["text"].strip()):
        return False
    if "d" in v and not (_text(v["d"]) and v["d"]):
        return False
    return "p" not in v or ("d" in v and isinstance(v["p"], int) and not isinstance(v["p"], bool) and v["p"] >= 1)


def _signoff(v):
    """{ok: true}: the lines that take the requirement row cover it. {ok: false, text}: they do not, and text says
    what is missing."""
    if not (isinstance(v, dict) and isinstance(v.get("ok"), bool)):
        return False
    if v["ok"]:
        return v.keys() == {"ok"}
    return v.keys() == {"ok", "text"} and _text(v["text"]) and bool(v["text"].strip())


# kind -> (field of ProjState in app/src/state/store.ts, test for a value that is not null)
KINDS = {"override": ("overrides", _part), "settings": ("settings", _num), "reviewed": ("reviewed", _text),
         "pageReviewed": ("pageReviewed", _text), "accepted": ("accepted", _text), "anbud": ("anbud", _text),
         "checklist": ("checklist", _text), "note": ("notes", _text), "missing": ("missing", _missing),
         "signoff": ("signoff", _signoff)}
SNAPSHOT = ("nr", "name", "sec", "lvl", "q", "unit", "t")
COLS = ("id", "slug", "run_id", "at", "kind", "key", "value", "who", "post")
SELECT = f"SELECT {', '.join(COLS)} FROM changes"
INSERT = f"INSERT OR IGNORE INTO changes ({', '.join(COLS)}) VALUES ({', '.join('?' * len(COLS))})"
SCHEMA = """
CREATE TABLE IF NOT EXISTS changes (seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT NOT NULL UNIQUE,
  slug TEXT NOT NULL, run_id TEXT NOT NULL, at TEXT NOT NULL, kind TEXT NOT NULL, key TEXT NOT NULL,
  value TEXT NOT NULL, who TEXT, post TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS pins (slug TEXT PRIMARY KEY, run_id TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS removed (slug TEXT NOT NULL, at TEXT NOT NULL, who TEXT NOT NULL, PRIMARY KEY (slug, at));
"""
SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")


class Invalid(ValueError):
    pass


class Stale(Exception):
    def __init__(self, pinned: str):
        super().__init__(f"run {pinned} is pinned")
        self.pinned = pinned


def parse(body) -> dict:
    """A POST body {id, run_id, kind, key, value} as a change; any other field is left out. Raises Invalid."""
    if not isinstance(body, dict):
        raise Invalid("expected a JSON object")
    if missing := [k for k in ("id", "run_id", "kind", "key", "value") if k not in body]:
        raise Invalid(f"missing {', '.join(missing)}")
    if body["kind"] not in KINDS:
        raise Invalid(f"unknown kind {body['kind']!r}, expected one of {', '.join(KINDS)}")
    try:
        uuid.UUID(body["id"])
    except (AttributeError, TypeError, ValueError):
        raise Invalid("id must be a uuid") from None
    if not all(isinstance(body[k], str) and body[k] for k in ("run_id", "key")):
        raise Invalid("run_id and key must be non-empty strings")
    if body["value"] is not None and not KINDS[body["kind"]][1](body["value"]):
        raise Invalid(f"bad value for {body['kind']}")
    return {k: body[k] for k in ("id", "run_id", "kind", "key", "value")}


def fold(changes) -> dict:
    """ProjState from changes in log order. A null value clears its key. An override merges like
    setOverride in store.ts: a field set to null is removed, and an override with no field left is cleared."""
    state = {field: {} for field, _ in KINDS.values()}
    for c in changes:
        d, key, value = state[KINDS[c["kind"]][0]], c["key"], c["value"]
        if c["kind"] == "override" and value is not None:
            value = {k: v for k, v in {**d.get(key, {}), **value}.items() if v is not None} or None
        if value is None:
            d.pop(key, None)
        else:
            d[key] = value
    return state


def offered(bundle: dict, labels: dict) -> dict[str, set[str]]:
    """Field of ProjState -> the keys a result, its bundle and its label index, offers that field's changes, for each
    field whose key names a part of the result: a post's nr, a drawing's label as doc:code, a requirement's id, a
    section's k, a field of the tender form, a checklist item and a setting by their id. A page's doc:page is the
    intake's, and a report of something missing has an id of its own."""
    posts = {p["nr"] for p in bundle.get("posts") or []}
    drawn = {f"{d}:{code}" for d, pages in labels.items() for page in pages.values() for code in page}
    form = (bundle.get("anbud") or {}).get("sections") or []
    return {"overrides": posts, "notes": posts, "accepted": posts | drawn,
            "signoff": {k["id"] for k in bundle.get("krav") or []},
            "reviewed": {s["k"] for s in bundle.get("sections") or []},
            "anbud": {f["id"] for s in form for f in s.get("fields") or []},
            "checklist": {c["id"] for c in bundle.get("checklist") or []},
            "settings": {s["id"] for g in bundle.get("settings") or [] for s in g.get("items") or []}}


def lost(state: dict, old: tuple[dict, dict], new: tuple[dict, dict]) -> list[str]:
    """Each key that a value of state, as fold gives it, holds, which the result old offers and the result new does
    not, as "field key"; each result is its bundle and its label index."""
    was, now = offered(*old), offered(*new)
    return [f"{field} {key}" for field, keys in was.items() for key in state[field]
            if key in keys and key not in now[field]]


def authors(changes) -> dict:
    """Who made the last change of each key that fold leaves set, {field: {key: who}}."""
    last = {(KINDS[c["kind"]][0], c["key"]): c["who"] for c in changes}
    return {f: {k: last[f, k] for k in d if last[f, k]} for f, d in fold(changes).items()}


def load(path: Path):
    return json.loads(path.read_text())


def label_index(run: Path) -> dict:
    """The label index the run's result was built with, {doc: {page: {label: [[x, y], ...]}}}: b/labels.json, code's
    index of each page of A3 or larger without its legend's rows. A result built before it was built with the labels
    intake stored for each drawing page, legend and all. A page whose text is drawn as curves has no label."""
    if (run / "b" / "labels.json").is_file():
        return json.loads((run / "b" / "labels.json").read_text())
    out = {}
    for f in json.loads((run / "intake.json").read_text())["files"]:
        for pg in f["pages"]:
            if pg.get("drawing"):
                out.setdefault(f["id"], {})[str(pg["p"])] = pg.get("labels") or {}
    return out


def _row(t) -> dict:
    c = dict(zip(COLS, t, strict=True))
    c["value"], c["post"] = json.loads(c["value"]), json.loads(c["post"])
    return c


def snapshot(runs: Path, slug: str, run: str, c: dict) -> dict | None:
    return post_snapshot(load(runs / slug / run / "bundle.json"), slug, run, c)


def post_snapshot(bundle: dict, slug: str, run: str, c: dict) -> dict | None:
    post = next((p for p in bundle["posts"] if p["nr"] == c["key"]), None)
    if c["kind"] == "override" and post is None:
        raise Invalid(f"no post {c['key']} in {slug}/{run}")
    if c["kind"] == "signoff" and all(k.get("id") != c["key"] for k in bundle.get("krav") or []):
        raise Invalid(f"no requirement {c['key']} in {slug}/{run}")
    return {k: post.get(k) for k in SNAPSHOT} if post and c["kind"] in ("override", "note") else None


class Store:
    def __init__(self, runs: Path, state: Path):
        self.runs, self.db = runs, state / "estim.db"
        state.mkdir(parents=True, exist_ok=True)
        with self.tx() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def tx(self):
        """A new connection per call, committed when the block ends without an error. Each request has a thread."""
        db = sqlite3.connect(self.db, timeout=10)
        try:
            with db:
                yield db
        finally:
            db.close()

    def finished(self, slug: str) -> list[str]:
        """Run ids of slug that have bundle.json and report.json, oldest first. A slug must be a folder in runs/."""
        d = self.runs / slug
        if not SLUG.fullmatch(slug) or slug not in [r.name for r in self.runs.iterdir()] or not d.is_dir():
            return []
        found = []
        for run in d.iterdir():
            bundle, report = run / "bundle.json", run / "report.json"
            if not bundle.is_file() or not report.is_file():
                continue
            # Only one side can withdraw its file. If the reader retired the bundle first,
            # leave its permission intact and keep this run out of the list.
            marker = run / ".replaceable"
            with suppress(FileNotFoundError), marker.open("rb") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                if not bundle.is_file() or not report.is_file():
                    continue
                marker.unlink()
            found.append(run.name)
        return sorted(found)

    def pinned(self, slug: str) -> str | None:
        """The run shown for slug, or None. The first time slug is seen, its latest finished run is pinned."""
        runs = self.finished(slug)
        if not runs:
            return None
        with self.tx() as db:
            db.execute("INSERT OR IGNORE INTO pins VALUES (?, ?)", (slug, runs[-1]))
            return db.execute("SELECT run_id FROM pins WHERE slug = ?", (slug,)).fetchone()[0]

    def pin(self, slug: str, run_id: str) -> str | None:
        """Show run_id for slug from now on and return the run shown before. Changes stay with their own run."""
        if run_id not in self.finished(slug):
            raise Invalid(f"{slug}/{run_id} is not a finished run")
        old = self.pinned(slug)
        with self.tx() as db:
            db.execute("UPDATE pins SET run_id = ? WHERE slug = ?", (run_id, slug))
        return old

    def projects(self) -> list[dict]:
        out = []
        for slug in sorted(r.name for r in self.runs.iterdir()):
            if run := self.pinned(slug):
                d = self.runs / slug / run
                meta, report = load(d / "bundle.json")["meta"], load(d / "report.json")
                out.append({"id": slug, "name": meta.get("name"), "run_id": run, "addedAt": meta["addedAt"], "posts":
                            report["posts"], "hours": report["hours"], "changes": len(self.changes(slug, run))})
        return out

    def add(self, slug: str, run: str, body, who: str) -> tuple[dict, bool]:
        """Append one change, made by who, to the log of slug's pinned run. Returns (change, created). A repeated id
        returns the stored change, whatever run is pinned now, so a retry is safe. It holds the log's write lock before
        it reads the run's bundle.json, so a rebuild's check of the keys and its rename come wholly before or after it
        (closed). Raises Invalid or Stale."""
        c = parse(body)
        with self.tx() as db:
            db.execute("BEGIN IMMEDIATE")
            if old := db.execute(f"{SELECT} WHERE id = ?", (c["id"],)).fetchone():
                return _row(old), False
            if c["run_id"] != run:
                raise Stale(run)
            snap = snapshot(self.runs, slug, run, c)
            at = datetime.now(UTC).isoformat(timespec="milliseconds")
            value, snap = json.dumps(c["value"], ensure_ascii=False), json.dumps(snap, ensure_ascii=False)
            row = (c["id"], slug, run, at, c["kind"], c["key"], value, who, snap)
            created = db.execute(INSERT, row).rowcount == 1
            return _row(db.execute(f"{SELECT} WHERE id = ?", (c["id"],)).fetchone()), created

    @contextmanager
    def closed(self, slug: str, run_id: str) -> Iterator[dict]:
        """What the changes of slug's run run_id hold, as fold gives it, with the log's write lock held to the block's
        end: a change sent meanwhile waits, and add then checks it against the bundle.json the block leaves."""
        with self.tx() as db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute(f"{SELECT} WHERE slug = ? AND run_id = ? ORDER BY seq", (slug, run_id)).fetchall()
            yield fold(_row(t) for t in rows)

    def changes(self, slug: str | None = None, run_id: str | None = None) -> list[dict]:
        """Every change in log order, optionally of one project and one run."""
        with self.tx() as db:
            rows = db.execute(f"{SELECT} WHERE (? IS NULL OR slug = ?) AND (? IS NULL OR run_id = ?) ORDER BY seq",
                              (slug, slug, run_id, run_id)).fetchall()
        return [_row(t) for t in rows]

    def holds(self, slug: str) -> bool:
        with self.tx() as db:
            return any(db.execute(f"SELECT 1 FROM {t} WHERE slug = ? LIMIT 1", (slug,)).fetchone()
                       for t in ("changes", "pins"))

    def forget(self, slug: str, at: str, who: str) -> None:
        """Delete every change and the pin of slug, their bytes overwritten in the file, and keep one line that who
        removed the project at `at`. Repeated with the same at, it changes nothing."""
        with self.tx() as db:
            db.execute("PRAGMA secure_delete = ON")
            db.execute("INSERT OR IGNORE INTO removed VALUES (?, ?, ?)", (slug, at, who))
            db.execute("DELETE FROM changes WHERE slug = ?", (slug,))
            db.execute("DELETE FROM pins WHERE slug = ?", (slug,))
