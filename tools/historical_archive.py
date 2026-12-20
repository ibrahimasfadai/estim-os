"""Operator-only transfer of frozen migration output. The private import inventory is the restore authority."""
import hashlib
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO
from uuid import UUID, uuid4

from psycopg import Connection
from psycopg.pq import TransactionStatus
from psycopg.types.json import Jsonb

from api import backup, recovery
from api.backup import require
from api.objects import Objects, Part
from api.uploads import CHUNK


class HistoricalPart(Part):
    @property
    def name(self) -> str:
        # A fresh random version per file, including on retry. Never address the application's originals/.
        return "history/" + backup.digest([str(self.tender), str(self.version), self.number])


@dataclass(frozen=True)
class Imported:
    tender: UUID
    suffix: str
    binding: str
    trees: dict
    receipt: dict | None

    def paths(self):
        # Only the existing private inventory supplies paths. Receipts follow its canonical file order.
        for folder in ("projects", "runs"):
            for name, sha in sorted(self.trees[folder].items()):
                yield Path(folder) / str(self.tender) / name, sha


def _imports(db: Connection, objects: Objects):
    # A repeatable snapshot can predate an exclusion even after we acquire all the table locks.
    require(db.execute("SHOW transaction_isolation").fetchone() == ("read committed",),
            "use read committed to avoid a stale deletion snapshot")
    backup.freeze(db)
    recovery.bindings(db)
    project = objects.google.project
    require(re.fullmatch("[a-z][a-z0-9-]{4,28}[a-z0-9]", project), "check storage project")
    for firm, tender, suffix, imported, pin, slug, inventory in db.execute("""
        SELECT t.firm, t.id, b.suffix, t.imported, t.run_id, i.slug, i.inventory FROM tenders t
        LEFT JOIN legacy_imports i ON (i.firm,i.tender)=(t.firm,t.id)
        LEFT JOIN firm_buckets b ON b.firm=t.firm
        WHERE (t.imported OR i.tender IS NOT NULL)
          AND NOT EXISTS (SELECT FROM recovery_exclusions e WHERE e.tender=t.id)
        ORDER BY t.id
    """):
        require(imported and suffix and slug and inventory, "check imported tender and firm bucket")
        receipt = inventory.pop("archive", None)
        require(set(inventory) == {"files", "runs"} and pin in inventory["runs"]
                and set(inventory["files"]) == {"projects", "runs"}, "check historical inventory")
        for tree in inventory["files"].values():
            require(tree, "check empty historical inventory")
            for name, sha in tree.items():
                require("\\" not in name and all(p not in ("", ".", "..") for p in name.split("/"))
                        and re.fullmatch("[0-9a-f]{64}", sha), "check historical path and digest")
        binding = backup.digest([project, suffix, str(firm), str(tender), slug, inventory])
        yield Imported(tender, suffix, binding, inventory["files"], receipt)


def _digests(source: BinaryIO, expected: str) -> list[str]:
    # Check each outgoing chunk before sending it, even if scratch changed after the directory scan.
    # Single-part and empty files already have their chunk digest in the inventory.
    if os.fstat(source.fileno()).st_size <= CHUNK:
        return [expected]
    whole = hashlib.sha256()
    digests = []
    while data := source.read(CHUNK):
        whole.update(data)
        digests.append(hashlib.sha256(data).hexdigest())
    require(whole.hexdigest() == expected, "recover changed historical file")
    source.seek(0)
    return digests


def _upload(objects: Objects, item: Imported, path: Path, expected: str) -> dict:
    require(path.resolve() == path and path.is_file() and path.stat().st_nlink == 1, "check frozen migration file")
    version = uuid4()
    parts = []
    whole = hashlib.sha256()
    with path.open("rb") as source:
        for number, digest in enumerate(_digests(source, expected)):
            data = source.read(CHUNK)
            part = HistoricalPart(item.suffix, item.tender, version, number, len(data), digest)
            part.check(data, 409)
            generation = objects.write(part, data)
            # A write receipt alone does not establish that the exact bytes can be retrieved.
            whole.update(objects.read(part, generation))
            parts.append([generation, part.size, part.digest])
        require(not source.read(1) and whole.hexdigest() == expected, "recover changed historical file")
    return dict(version=str(version), parts=parts)


def archive(db: Connection, objects: Objects, source: Path) -> int:
    """Commit receipts for all retained imports together, only after reading every generation back."""
    require(db.info.transaction_status == TransactionStatus.IDLE, "use a dedicated operator connection")
    require(source.is_dir() and not source.is_symlink(), "check frozen migration directory")
    source = source.resolve()
    with db.transaction():
        imports = list(_imports(db, objects))
        require(imports, "check retained imports")
        db.execute("LOCK TABLE legacy_imports IN SHARE ROW EXCLUSIVE MODE NOWAIT")
        for item in imports:
            require(item.receipt is None, "preserve existing historical archive")
            for folder, tree in item.trees.items():
                root = source / folder
                require(not root.is_symlink() and backup.files(root / str(item.tender)) == tree,
                        "check frozen migration files")
        for item in imports:
            saved = [_upload(objects, item, source / path, sha) for path, sha in item.paths()]
            receipt = dict(files=saved, digest=backup.digest([item.binding, saved]))
            updated = db.execute("""UPDATE legacy_imports SET inventory=jsonb_set(inventory,'{archive}',%s)
                WHERE tender=%s AND NOT inventory ? 'archive'""", (Jsonb(receipt), item.tender))
            require(updated.rowcount == 1, "preserve existing historical archive")
        return len(imports)


def restore(db: Connection, objects: Objects, output: Path) -> int:
    """Rebuild only currently retained private trees. Never grant access, list objects or delete anything."""
    with db.transaction(), backup.isolated(output) as stage:
        imports = list(_imports(db, objects))
        for item in imports:
            receipt = item.receipt
            require(receipt and len(receipt["files"]) == sum(map(len, item.trees.values()))
                    and receipt["digest"] == backup.digest([item.binding, receipt["files"]]),
                    "check historical archive binding and inventory")
        for item in imports:
            assert item.receipt
            for (path, sha), saved in zip(item.paths(), item.receipt["files"], strict=True):
                target = stage / path
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as out:
                    for number, (generation, size, digest) in enumerate(saved["parts"]):
                        require(type(size) is int and 0 <= size <= CHUNK and type(generation) is int and generation > 0,
                                "check historical generation and size")
                        part = HistoricalPart(item.suffix, item.tender, UUID(saved["version"]), number, size, digest)
                        out.write(objects.read(part, generation))
                require(backup.checksum(target) == sha, "recover exact historical file")
        return len(imports)
