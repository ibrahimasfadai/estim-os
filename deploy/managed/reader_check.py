"""Use the consumer's installed files and probe the other two images on isolated loopback."""
import os
import sys
import time
from http.client import HTTPConnection
from pathlib import Path

import tesserocr

sys.path.insert(0, str(Path.cwd()))
from pipeline import intake, read
from pipeline.docx_render import fonts


def probe(port: int, route: str, token: str, other: str):
    for _ in range(100):
        client = HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            client.connect()
        except ConnectionRefusedError:
            time.sleep(0.1)
            continue
        client.close()
        break
    for bearer, expected in ((other, 401), (token, 403)):
        client = HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            client.request("POST", route, bytes(16), {"Authorization": f"Bearer {bearer}"})
            with client.getresponse() as response:
                assert response.status == expected, (route, response.status)
        finally:
            client.close()


for limit in ("DAY_LIMIT_USD", "MONTH_LIMIT_USD", "DAY_STEP_USD", "MANAGED_LIMIT_USD"):
    assert os.environ[limit] == "0"
assert read.prompt_contract().strip()
with tesserocr.PyTessBaseAPI(path=str(intake.TESSDATA), lang="swe") as ocr:
    assert "swe" in ocr.GetLoadedLanguages()
for relative in fonts.SPEC["sha256"]:
    fonts.Face(relative)
probe(9194, "/part", "storage", "models")
probe(9195, "/balance", "models", "storage")
print("Reader assets loaded. Both services refused the other bearer and an unknown permit.")
