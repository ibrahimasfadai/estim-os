"""Local managed worker adapter. Use worker.work(..., read, SyntheticGateway(cloud)) with synthetic inputs only."""
import base64
import hashlib
from pathlib import Path

from ai_gateway import fake, serve
from api.reading import Refused
from api.worker import Calls
from pipeline import run
from pipeline.read import Direct, Stop


class SyntheticGateway(serve.Gateway):
    """Run the gateway, including admission and settlement, entirely against one in-memory cloud."""

    def __init__(self, cloud: fake.Cloud):
        if type(cloud) is not fake.Cloud:
            raise ValueError("expected an in-memory provider")
        local = "http://127.0.0.1:0"
        super().__init__({"GOOGLE_CLOUD_PROJECT": "synthetic", "FILES_BUCKET": "private",
                          "AI_GATEWAY_TOKEN": "fixture", "PAGE_KEY": "unused", "GITHUB_TOKEN": "unused",
                          "GITHUB_REPO": "fixture/fixture", "DAY_LIMIT_USD": "10", "MONTH_LIMIT_USD": "10",
                          "DAY_STEP_USD": "0", "TOKEN_URL": local + "/computeMetadata/token",
                          "VERTEX_HOST": local, "FIRESTORE_HOST": local, "STORAGE_HOST": local, "GITHUB_API": local},
                         opener=cloud.urlopen)


def read(tender: Path, folder: Path, calls: Calls) -> None:
    gateway = calls.gateway
    if type(gateway) is not SyntheticGateway or gateway.pilot:
        raise ValueError("direct reading requires the in-memory gateway")
    calls.restore_cuts()

    def send(step, retry, segment, route, model, body, files):
        room = serve.ASKED

        def attach(part):
            nonlocal room
            if "inline_data" not in part:
                return part
            ref = part["inline_data"]
            path = files[ref["sha256"]].resolve(strict=True)
            if not (path.is_relative_to(tender) or path.is_relative_to(folder / "unzipped")
                    or path.parent in (folder / "cuts", folder / "b/pages")):
                raise ValueError("unscoped file")
            # Bound allocation before encoding. The gateway still checks the entire JSON request.
            room -= 4 * ((path.stat().st_size + 2) // 3)
            if room < 0:
                raise Stop("too-large", "attachments exceed the gateway request limit")
            data = path.read_bytes()
            if hashlib.sha256(data).hexdigest() != ref["sha256"]:
                raise ValueError("changed file")
            if path.parent == folder / "cuts":
                calls.save_cut(path.name, data)
            return {"inlineData": {"mimeType": ref["mime_type"], "data": base64.b64encode(data).decode()}}

        if route == "generate":
            [turn] = body["contents"]
            body = body | {"contents": [turn | {"parts": [attach(part) for part in turn["parts"]]}]}
        try:
            return calls(f"{step}:{retry}:{segment}", route, model, body)
        except Refused as exc:
            raise Stop("too-large" if exc.status == 413 else "gateway", "managed request refused") from exc

    transport = Direct(lambda: gateway.experiment()[2], send, calls.checkpoint)
    args = [str(tender), folder.parent.name, "--runs", str(folder.parent.parent), "--run-id", folder.name,
            "--keys", str(folder / "MANIFEST.json"), "--integrated", "--fast", "--quality", "--form-limit", "65536"]
    try:
        run.main(args, direct=transport)
        # Rebuild from the recorded answers and ledger before the worker accepts the result.
        if any((folder / name).read_bytes() != data for name, data in run.rebuild(folder).items()):
            raise ValueError("non-replayable reading")
    except (Stop, SystemExit, OSError) as exc:
        raise ValueError("reading stopped") from exc
