"""Run-folder adapters for synthetic tests and the private worker."""
import errno
from pathlib import Path
from typing import TYPE_CHECKING

from ai_gateway import serve
from api.private import Connection
from api.reading import Refused
from api.worker import Calls
from pipeline import run
from pipeline.read import Direct, Stop

if TYPE_CHECKING:
    from ai_gateway import fake

SCRATCH_LIMITS = (errno.ENOSPC, errno.EDQUOT, errno.EFBIG)


class SyntheticGateway(serve.Gateway):
    """Run the gateway, including admission and settlement, entirely against one in-memory cloud."""

    def __init__(self, cloud: "fake.Cloud"):
        from ai_gateway import fake

        if type(cloud) is not fake.Cloud:
            raise ValueError("expected an in-memory provider")
        local = "http://127.0.0.1:0"
        super().__init__({"GOOGLE_CLOUD_PROJECT": "synthetic", "FILES_BUCKET": "private", "MANAGED_LIMIT_USD": "10",
                          "AI_GATEWAY_TOKEN": "fixture", "PAGE_KEY": "unused", "GITHUB_TOKEN": "unused",
                          "GITHUB_REPO": "fixture/fixture", "DAY_LIMIT_USD": "10", "MONTH_LIMIT_USD": "10",
                          "DAY_STEP_USD": "0", "TOKEN_URL": local + "/computeMetadata/token",
                          "VERTEX_HOST": local, "FIRESTORE_HOST": local, "STORAGE_HOST": local, "GITHUB_API": local},
                         opener=cloud.urlopen)


def read(tender: Path, folder: Path, calls: Calls) -> None:
    gateway = calls.gateway
    if type(gateway) is not SyntheticGateway or gateway.pilot or calls.attempt.remote:
        raise ValueError("direct reading requires the in-memory gateway")
    _read(tender, folder, calls, 10)


def run_reader(tender: Path, folder: Path, calls: Calls, limit: float) -> None:
    if type(calls.gateway) is not Connection or not calls.attempt.remote:
        raise ValueError("private reading requires the attempt's connection")
    _read(tender, folder, calls, limit)


def _read(tender: Path, folder: Path, calls: Calls, limit: float) -> None:
    calls.restore_cuts()

    def prepare(step, retry, segment, route, model, body, files):
        request = calls.prepare(f"{step}:{retry}:{segment}", route, model, body, files)
        if isinstance(request, bytes):
            return request

        def send():
            try:
                return request()
            except Refused as exc:
                raise Stop("too-large" if exc.status == 413 else "gateway", "managed request refused") from exc

        return send

    transport = Direct(lambda: calls.gateway.experiment()[2], prepare, calls.save_cut, calls.checkpoint, limit,
                       serve.MANAGED)
    args = [str(tender), folder.parent.name, "--runs", str(folder.parent.parent), "--run-id", folder.name,
            "--keys", str(folder / "MANIFEST.json"), "--integrated", "--fast", "--quality", "--form-limit", "65536"]
    try:
        run.main(args, direct=transport)
        # Rebuild from the recorded answers and ledger before the worker accepts the result.
        if any((folder / name).read_bytes() != data for name, data in run.rebuild(folder).items()):
            raise ValueError("non-replayable reading")
    except (Stop, SystemExit, OSError) as exc:
        if isinstance(exc, OSError) and exc.errno in SCRATCH_LIMITS and calls.attempt.remote:
            raise  # Let the delivery handle this even if the run could not write its failure log.
        raise ValueError("reading stopped") from exc
