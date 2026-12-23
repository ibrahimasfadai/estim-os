"""The private worker's way into the live reader."""
import errno
from contextlib import suppress
from pathlib import Path

from api.private import Connection
from api.reading import Refused
from api.worker import Calls
from pipeline.read import Direct, Stop
from pipeline.run import read_tender, second_build

SCRATCH_LIMITS = (errno.ENOSPC, errno.EDQUOT, errno.EFBIG)


def run_reader(tender: Path, folder: Path, calls: Calls, limit: float, log: Path) -> None:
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

    try:
        read_tender(tender, folder, Direct(calls.balance, prepare, calls.save_cut, calls.checkpoint, limit,
                                           calls.extra()))
    except (Stop, SystemExit, OSError) as exc:
        if isinstance(exc, OSError) and exc.errno in SCRATCH_LIMITS:
            raise  # Let the delivery handle this even if the run could not write its failure log.
        raise ValueError("reading stopped") from exc
    # The first build checked every quote and receipt, so the estimator gets it. A second one that goes otherwise is a
    # fault in the reader's code: the log names it.
    if found := second_build(folder):
        with suppress(OSError):
            log.write_text(f"reading {folder.name}: the second build {found}\n")
