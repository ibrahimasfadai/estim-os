"""Private Cloud Storage media requests. No bearer upload links, shared names or writable originals."""
import hashlib
import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from http.client import HTTPException
from urllib.parse import quote, urlsplit
from uuid import UUID

from api.identity import Google, Said, Unreachable
from api.reading import Refused


def origin(value: str | None) -> str:
    """Google's storage, or the stand-in on this machine that LOCAL_STORAGE names. Every other address is refused: the
    originals and the machine's token go there."""
    if value is None:
        return "https://storage.googleapis.com"
    port = urlsplit(value).port
    if not port or value != f"http://127.0.0.1:{port}":
        raise ValueError("LOCAL_STORAGE must be a loopback origin")
    return value


ORIGIN = origin(os.environ.get("LOCAL_STORAGE"))    # read at import, so nothing starts on a wrong one


@dataclass(frozen=True)
class Part:
    suffix: str
    tender: UUID
    version: UUID
    number: int
    size: int
    digest: str

    @property
    def name(self) -> str:
        return f"originals/{self.tender}/{self.version}/{self.number}"

    def check(self, data: bytes, status: int) -> None:
        if len(data) != self.size or hashlib.sha256(data).hexdigest() != self.digest:
            raise Refused(status, "file size or digest mismatch")


class Objects:
    def __init__(self, google: Google):
        self.google = google
        self.token = ""
        self.until = 0.0

    def _access_token(self) -> str:
        now = time.monotonic()
        if now + 60 >= self.until:
            response = self.google.ask(
                f"http://{self.google.metadata}/computeMetadata/v1/instance/service-accounts/default/token",
                headers={"Metadata-Flavor": "Google"})
            self.token, self.until = response["access_token"], now + float(response.get("expires_in", 0))
        return self.token

    def request(self, url: str, limit: int, data: bytes | None = None, method: str | None = None) -> bytes | None:
        for _ in range(2):
            try:
                req = urllib.request.Request(url, data, {"Content-Type": "application/octet-stream",
                                                         "Authorization": f"Bearer {self._access_token()}"},
                                             method=method)
                with urllib.request.urlopen(req, timeout=15) as result:
                    return result.read(limit + 1)
            except urllib.error.HTTPError as error:
                if error.code == 401:
                    self.until = 0
                    continue
                if data is None and error.code == 404:
                    return None
                if error.code in (404, 412):
                    raise Refused(409, "object unavailable") from None
                break
            except (Said, Unreachable, OSError, HTTPException, ValueError, KeyError, TypeError):
                break
        raise Refused(503, "storage unavailable")

    def bucket(self, part: Part) -> str:
        return f"{self.google.project}-firm-{part.suffix}"

    def url(self, part: Part) -> str:
        return f"{ORIGIN}/storage/v1/b/{self.bucket(part)}/o/{quote(part.name, safe='')}"

    def fetch(self, part: Part, generation: int) -> bytes:
        raw = self.request(f"{self.url(part)}?alt=media&ifGenerationMatch={generation}", part.size)
        if raw is None:
            raise Refused(409, "object unavailable")
        return raw

    def read(self, part: Part, generation: int) -> bytes:
        raw = self.fetch(part, generation)
        part.check(raw, 409)
        return raw

    def write(self, part: Part, data: bytes) -> int:
        url = f"{ORIGIN}/upload/storage/v1/b/{self.bucket(part)}/o"
        url += f"?uploadType=media&ifGenerationMatch=0&name={quote(part.name, safe='')}"
        return self.generation(part, self.request(url, 65536, data) or b"")

    def delete(self, part: Part) -> None:
        """Whatever its generation. A part that is not there, never stored or deleted before, is deleted."""
        self.request(self.url(part), 0, method="DELETE")

    def recover(self, part: Part) -> int | None:
        metadata = self.request(self.url(part), 65536)
        if metadata is None:
            return None
        return self.generation(part, metadata)

    def generation(self, part: Part, metadata: bytes) -> int:
        try:
            meta = json.loads(metadata)
            generation = int(meta["generation"])
            if (meta["name"] != part.name or meta["bucket"] != self.bucket(part) or int(meta["size"]) != part.size
                    or generation <= 0):
                raise Refused(409, "object mismatch")
        except (ValueError, KeyError, TypeError):
            raise Refused(503, "storage unavailable") from None
        return generation
