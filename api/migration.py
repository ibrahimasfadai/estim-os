"""One-way import from a frozen pilot copy. Only a reviewed map can confer access."""
import hashlib
import json
import math
import os
import re
import subprocess
import zipfile
from collections import Counter
from contextlib import closing
from datetime import datetime
from pathlib import Path
from uuid import UUID

from PIL import Image
from psycopg import Connection
from psycopg.types.json import Jsonb

from api import backup, store
from api.backup import freeze, require, sequence

HOURS = Path(__file__).resolve().parents[1] / "tools/legacy-hours.mjs"


def snapshot(root: Path):
    path = root / "state/estim.db"
    require(path.is_file() and not path.is_symlink() and not path.parent.is_symlink(), "check frozen pilot database")
    require({"pins", "changes", "removed"} <= backup.checked_counts(path).keys(), "check pilot schema")
    with closing(backup.readonly(path)) as db:
        db.execute("BEGIN")
        pins = dict(db.execute("SELECT slug,run_id FROM pins"))
        removed = db.execute("SELECT slug,at,who FROM removed ORDER BY slug,at").fetchall()
        changes = []
        for seq, *row in db.execute(f"SELECT seq,{','.join(store.COLS)} FROM changes ORDER BY seq"):
            edit = dict(zip(store.COLS, row, strict=True))
            for key in ("post", "value"):
                edit[key] = json.loads(edit[key])
            store.parse(edit)
            require(datetime.fromisoformat(edit["at"]).tzinfo and edit["who"], "resolve unattributed edit")
            changes.append(dict(seq=seq, **edit))

    require(pins and all(store.SLUG.fullmatch(s) for s in pins), "resolve missing pins")
    require(pins.keys().isdisjoint(r[0] for r in removed), "review reused removed slug")
    trees = {}
    for folder in ("projects", "runs"):
        top = root / folder
        require(not top.is_symlink() and {d.name for d in top.iterdir()} == pins.keys(),
                "reconcile projects, pins and pending removals")
        trees[folder] = {slug: backup.files(top / slug) for slug in pins}
    return pins, removed, changes, trees


def inventory(root: Path) -> str:
    with backup.using(root / "state", alone=True):
        return backup.digest(snapshot(root))


def replies(run: Path) -> dict:
    return {p.name: backup.checksum(p) for p in (run / "calls").glob("*.json")
            if not p.name.endswith(".incomplete.json")}


def unindexed(root: Path, pins: dict) -> dict | None:
    """Absence of a historical index needs a separate acknowledgement of the exact saved reply sets."""
    missing = {f"{slug}/{run.name}": replies(run) for slug in pins for run in (root / "runs" / slug).iterdir()
               if "calls" not in store.load(run / "report.json")}
    if missing:
        return dict(runs=len(missing), replies=sum(map(len, missing.values())), digest=backup.digest(missing))


def inventory_report(root: Path) -> dict:
    with backup.using(root / "state", alone=True):
        frozen = snapshot(root)
        report: dict = {"inventory": backup.digest(frozen)}
        if missing := unindexed(root, frozen[0]):
            report["unindexed"] = missing
        return report


def matches_zip(path: Path, folder: Path, members: dict) -> bool:
    """Compare every member with the saved expansion, without extracting anything from the archive."""
    try:
        with zipfile.ZipFile(path) as archive:
            files = [entry for entry in archive.infolist() if not entry.is_dir()]
            if len(files) != len(members) or {e.filename for e in files} != members.keys():
                return False
            for entry in files:
                if entry.file_size != (folder / entry.filename).stat().st_size:
                    return False
                with archive.open(entry) as src:
                    if hashlib.file_digest(src, "sha256").hexdigest() != members[entry.filename]:
                        return False
            return True
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError):
        return False


def originals(run: Path, project: Path, documents: dict, docs: list) -> list:
    """Intake keys each expansion by the archive's full relative name, including any enclosing ZIP."""
    expanded = run / "unzipped"
    checked: dict[str, dict] = {}
    versions = []
    for doc in docs:
        name, sha, size = doc["name"], doc["sha256"], doc["bytes"]
        require(sha and (size > 0 or (size == 0 and doc.get("kind") == "unread")), "check recorded file size")
        candidates = [project / k for k in (f"tender/{name}", f"versions/{sha}/{name}") if documents.get(k) == sha]
        if not candidates:
            parts = name.split("/")
            parent, prefix = None, ""
            for i, part in enumerate(parts[:-1], 1):
                if not part.lower().endswith(".zip"):
                    continue
                rel = "/".join(parts[:i])
                folder = expanded / hashlib.sha256(rel.encode()).hexdigest()[:12]
                if rel not in checked:
                    members = backup.files(folder)
                    if parent is None:
                        choices = {v: project / k for k, v in documents.items()
                                   if k in (f"tender/{rel}", f"versions/{v}/{rel}")}
                    else:
                        key = rel.removeprefix(prefix)
                        require(key in checked[prefix[:-1]], "recover nested archive")
                        choices = {checked[prefix[:-1]][key]: parent / key}
                    require(sum(matches_zip(p, folder, members) for p in choices.values()) == 1,
                            "recover the matching original archive")
                    checked[rel] = members
                parent, prefix = folder, rel + "/"
            key = name.removeprefix(prefix)
            require(parent and checked[prefix[:-1]].get(key) == sha, "recover the recorded document version")
            assert parent
            candidates.append(parent / key)
        require(candidates[0].stat().st_size == size, "check recorded file size")
        versions.append([name, sha])
    return versions


def results(root: Path, slug: str, original: str, edits: list[dict], pin: str) -> dict:
    """Bind every historical input to its saved bytes. Never open absolute paths claimed by intake.json."""
    runs, project = root / "runs" / slug, root / "projects" / slug
    documents = backup.files(project)
    require(any(k.startswith("tender/") for k in documents), "recover tender originals")
    require(all(k.startswith(("tender/", "versions/")) or k == "upload.json" for k in documents),
            "separate unrelated project files")
    history, inputs = {}, []
    for run in sorted(runs.iterdir()):
        require(run.is_dir() and re.fullmatch("[a-zA-Z0-9_-]+", run.name), "review unfinished run")
        bundle = store.load(run / "bundle.json")
        report = store.load(run / "report.json")
        require(bundle["meta"]["id"] == slug and report["slug"] == original and report["run_id"] == run.name
                and report["posts"] == len(bundle["posts"]) and bundle["meta"]["addedAt"], "reconcile report")
        calls = replies(run)
        if "calls" in report:
            require(calls == report["calls"], "recover call history")
        if "sources_sha256" in report:
            evidence = run / "sources.json"
            original_bundle = run / ("bundle.json" if slug == original else "pilot-bundle.json")
            require(backup.checksum(evidence) == report["sources_sha256"]
                    and store.load(evidence)["bundle"] == backup.checksum(original_bundle), "recover source record")
        docs = store.load(run / "intake.json")["files"]
        require(docs, "recover intake")
        versions = originals(run, project, documents, docs)
        b = run / "b"
        manifest = store.load(b / "manifest.json")["docs"]
        symbols = {}
        for doc in docs:
            if not doc["pages"]:
                continue
            key = doc["id"]
            require(key.isalnum() and manifest[key]["pages"] == len(doc["pages"]), "check evidence index")
            for n in range(1, len(doc["pages"]) + 1):
                try:
                    with Image.open(b / "pages" / f"{key}-{n}.webp", formats=["WEBP"]) as image:
                        image.load()
                except OSError:
                    raise backup.RecoveryError("recover page evidence") from None
            if manifest[key].get("lines"):
                lines = store.load(b / "lines" / f"{key}.json")
                require(isinstance(lines, list) and len(lines) == len(doc["pages"])
                        and all(isinstance(page, list) and all(
                            isinstance(line, list) and len(line) == 5 and isinstance(line[4], str)
                            and all(type(n) in (float, int) and math.isfinite(n) for n in line[:4])
                            for line in page) for page in lines), "recover page lines")
            if manifest[key].get("sym"):
                sym = store.load(b / "sym" / f"{key}.json")
                symbols[key] = Counter(sym["legend"][box[4]]["code"] for box in sym["boxes"])
        changes = [c for c in edits if c["run_id"] == run.name]
        posts = {p["nr"]: p for p in bundle["posts"]}
        require(len(posts) == len(bundle["posts"]), "resolve duplicate post numbers")
        for edit in changes:
            if edit["kind"] == "override":
                post = posts.get(edit["key"])
                require(post and edit["post"] == {k: post.get(k) for k in store.SNAPSHOT},
                        "reconcile override with original post")
        state = store.fold(changes)
        inputs.extend([(bundle, {}, symbols), (bundle, state, symbols)])
        history[run.name] = dict(versions=versions, posts=report["posts"], reported=report["hours"])
        if "calls" not in report:
            history[run.name]["unverifiedReplies"] = dict(count=len(calls), digest=backup.digest(calls))
    require(pin in history and all(c["run_id"] in history for c in edits), "recover pinned or edited run")
    proc = subprocess.run(["node", HOURS], input=json.dumps(inputs, allow_nan=False).encode(), capture_output=True,
                          env={"PATH": os.environ["PATH"]}, timeout=120)
    require(proc.returncode == 0, "reconcile legacy calculation")
    totals = json.loads(proc.stdout)
    for record, base, total in zip(history.values(), totals[::2], totals[1::2], strict=True):
        require(round(base, 1) == record["reported"], "reconcile reported hours with the original screen")
        record["edited"] = total
    return history


def valid_id(value):
    require(str(UUID(value)) == value, "use canonical UUIDs")
    return value


def migrate(db: Connection, root: Path, plan: dict, output: Path) -> dict:
    with backup.using(root / "state", alone=True), db.transaction(), backup.isolated(output) as stage:
        freeze(db, target=True)
        db.execute("SET LOCAL timezone = 'UTC'")
        frozen = snapshot(root)
        pins, removed, edits, trees = frozen
        require(backup.digest(frozen) == plan["inventory"], "re-inventory changed pilot copy")
        missing = unindexed(root, pins)
        require(plan.get("unindexed") == missing, "review unverified historical reply inventory")
        mapping = plan["tenders"]
        require(mapping.keys() == pins.keys() and all(e["slug"] in pins for e in edits), "map every tender and edit")
        for person, identity in plan["people"].items():
            require(identity["issuer"].strip() and identity["uid"].strip(), "map verified identities")
            db.execute("INSERT INTO people VALUES (%s,%s,%s)", (valid_id(person), identity["issuer"], identity["uid"]))
        for firm, info in plan["firms"].items():
            require("admin" in info["members"].values(), "map firm admin")
            db.execute("INSERT INTO firms VALUES (%s,%s)", (valid_id(firm), info["name"]))
            for person, role in info["members"].items():
                require(person in plan["people"], "map every member")
                db.execute("INSERT INTO memberships VALUES (%s,%s,%s)", (firm, person, role))
        for row in removed:
            db.execute("INSERT INTO legacy_removals VALUES (%s,%s,%s)", row)
        count = 0
        for slug, pin in pins.items():
            item = mapping[slug]
            tender, firm = valid_id(item["id"]), item["firm"]
            assigned = item["assignments"]
            require("owner" in assigned.values() and assigned.keys() <= plan["firms"][firm]["members"].keys(),
                    "map owner and assignments to current members")
            changes = [e for e in edits if e["slug"] == slug]
            require(item["authors"].keys() == {c["who"] for c in changes}
                    and all(p in plan["people"] for p in item["authors"].values()), "map every historical author")
            history = results(root, slug, slug, changes, pin)
            name = store.load(root / "runs" / slug / pin / "bundle.json")["meta"].get("name") or slug
            db.execute("INSERT INTO tenders (firm,id,name,run_id) VALUES (%s,%s,%s,%s)", (firm, tender, name, pin))
            for person, role in assigned.items():
                db.execute("INSERT INTO assignments VALUES (%s,%s,%s,%s)", (firm, tender, person, role))
            for e in changes:
                db.execute("""INSERT INTO changes OVERRIDING SYSTEM VALUE
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", (
                    e["seq"], firm, tender, e["id"], e["run_id"], e["at"], e["kind"], e["key"], Jsonb(e["value"]),
                    item["authors"][e["who"]], e["who"], Jsonb(e["post"])))
            saved = []
            for folder, tree in trees.items():
                for path, sha in tree[slug].items():
                    backup.transfer(root / folder / slug / path, stage / folder / tender / path, sha)
            # Older API builds also serve bundle.json verbatim. Retain the source bytes separately.
            index = {k: v[slug].copy() for k, v in trees.items()}
            for run in history:
                bundle = stage / "runs" / tender / run / "bundle.json"
                source = bundle.with_name("pilot-bundle.json")
                require(not source.exists(), "check reserved filename")
                bundle.rename(source)
                display = store.load(source)
                display["meta"]["id"] = tender
                bundle.write_text(json.dumps(display, ensure_ascii=False))
                index["runs"][f"{run}/pilot-bundle.json"] = index["runs"][f"{run}/bundle.json"]
                index["runs"][f"{run}/bundle.json"] = backup.checksum(bundle)
            for seq, key, run, at, kind, field, value, author, who, post in db.execute("""
                SELECT seq,id::text,run_id,at,kind,key,value,author::text,who,post FROM changes
                WHERE tender=%s ORDER BY seq""", (tender,)):
                require(author == item["authors"][who], "reconcile edit author")
                saved.append(dict(seq=seq, id=key, slug=slug, run_id=run, at=at.isoformat(timespec="milliseconds"),
                                  kind=kind, key=field, value=value, who=who, post=post))
            require(saved == changes and results(stage, tender, slug, saved, pin) == history,
                    "reconcile edits and totals")
            db.execute("INSERT INTO legacy_imports VALUES (%s,%s,%s,%s)",
                       (firm, tender, slug, Jsonb(dict(files=index, runs=history))))
            count += len(history)
        require(frozen == snapshot(root), "freeze pilot writes")
        sequence(db)
        report = dict(projects=len(pins), runs=count, edits=len(edits), removed=len(removed))
        if missing:
            report.update(unverified_runs=missing["runs"], unverified_replies=missing["replies"])
        return report
