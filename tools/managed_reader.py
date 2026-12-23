"""The private worker's run-folder adapter."""
import errno
from pathlib import Path

from ai_gateway import serve
from api.private import Connection
from api.reading import Refused
from api.worker import Calls
from pipeline import run
from pipeline.read import Direct, Stop

SCRATCH_LIMITS = (errno.ENOSPC, errno.EDQUOT, errno.EFBIG)


def run_reader(tender: Path, folder: Path, calls: Calls, limit: float) -> None:
    if type(calls.gateway) is not Connection:
        raise ValueError("private reading requires the attempt's connection")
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

    transport = Direct(calls.balance, prepare, calls.save_cut, calls.checkpoint, limit,
                       serve.MANAGED, calls.extra())
    args = [str(tender), folder.parent.name, "--runs", str(folder.parent.parent), "--run-id", folder.name,
            "--keys", str(folder / "MANIFEST.json"), "--integrated", "--fast", "--quality", "--form-limit", "65536"]
    try:
        run.main(args, direct=transport)
        # Rebuild from the recorded answers and ledger before the worker accepts the result.
        if any((folder / name).read_bytes() != data for name, data in run.rebuild(folder).items()):
            raise ValueError("non-replayable reading")
    except (Stop, SystemExit, OSError) as exc:
        if isinstance(exc, OSError) and exc.errno in SCRATCH_LIMITS:
            raise  # Let the delivery handle this even if the run could not write its failure log.
        raise ValueError("reading stopped") from exc
