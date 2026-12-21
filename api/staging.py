"""One private gateway permit owns every staged generation. No caller supplies an object name."""
import hashlib
import json
from contextlib import suppress
from dataclasses import dataclass
from http.client import HTTPException
from uuid import UUID, uuid4

import psycopg

from ai_gateway.serve import Bucket, StoreError
from api.reading import Refused
from api.uploads import CHUNK

PREFIX = 16 + 32 + 4  # permit, request fingerprint, sequential chunk number


@dataclass(frozen=True)
class Object:
    key: UUID
    generation: int

    @property
    def name(self):
        return f"managed-{self.key.hex}"

    def check(self, bucket: Bucket):
        # The provider accepts a name. Check its current generation, not an archived version.
        query = f"ifGenerationMatch={self.generation}&fields=generation"
        _, raw = bucket.call("GET", f"{bucket.objects}/{self.name}?{query}", timeout=10)
        if json.loads(raw)["generation"] != str(self.generation):
            raise StoreError("changed staged generation")

    def remove(self, bucket: Bucket):
        # Never delete a replacement. Lifecycle expiry covers outages and process death.
        version = f"generation={self.generation}&ifGenerationMatch={self.generation}"
        with suppress(StoreError, OSError, HTTPException):
            bucket.call("DELETE", f"{bucket.objects}/{self.name}?{version}", ok=(204, 404), timeout=5)

    def read(self, bucket: Bucket) -> bytes:
        version = f"generation={self.generation}&ifGenerationMatch={self.generation}"
        return bucket.call("GET", f"{bucket.objects}/{self.name}?alt=media&{version}", timeout=30)[1]


def create(bucket: Bucket, data: bytes, size: int, *, compose=False) -> Object:
    key = uuid4()
    name = f"managed-{key.hex}"
    target = (f"{bucket.objects}/{name}/compose?" if compose else
              f"{bucket.upload}?uploadType=media&name={name}&")
    kind = "application/json" if compose else "application/octet-stream"
    _, raw = bucket.call("POST", target + "ifGenerationMatch=0", data, content_type=kind, timeout=30)
    result = json.loads(raw)
    if result["bucket"] != bucket.name or result["name"] != name or int(result["generation"]) <= 0:
        raise StoreError("unexpected staged object")
    obj = Object(key, int(result["generation"]))
    if result.get("size") != str(size):
        obj.remove(bucket)
        raise StoreError("wrong staged size")
    return obj


def stage(db: psycopg.Connection, bucket: Bucket, wire: bytes):
    permit, digest = UUID(bytes=wire[:16]), wire[16:48]
    ordinal = int.from_bytes(wire[48:PREFIX])
    db.execute("SELECT * FROM resolve_call(%s,%s,false)", (permit, digest))
    data = wire[PREFIX:]
    obj = create(bucket, data, len(data))
    try:
        db.execute("SELECT stage_piece(%s,%s,%s,%s,%s)", (permit, digest, ordinal, obj.key, obj.generation))
    except BaseException:
        obj.remove(bucket)
        raise


def discard(db: psycopg.Connection, bucket: Bucket, permit: UUID):
    for (objects,) in db.execute("SELECT discard_media(%s,false)", (permit,)):
        for key, generation in objects:
            Object(UUID(key), generation).remove(bucket)


def assemble(bucket: Bucket, pieces: list[Object], mime: str, size: int, digest: bytes) -> Object:
    """Verify every pinned source and compose only those exact generations in order."""
    actual = hashlib.sha256()
    sources = []
    for piece in pieces:
        data = piece.read(bucket)
        if len(data) != min(CHUNK, size - len(sources) * CHUNK):
            raise Refused(403, "invalid staged piece")
        actual.update(data)
        sources.append({"name": piece.name, "generation": str(piece.generation),
                        "objectPreconditions": {"ifGenerationMatch": str(piece.generation)}})
    if actual.digest() != digest:
        raise Refused(403, "changed staged attachment")
    if len(pieces) == 1:
        return pieces[0]
    body = {"sourceObjects": sources, "destination": {"contentType": mime}}
    return create(bucket, json.dumps(body).encode(), size, compose=True)
