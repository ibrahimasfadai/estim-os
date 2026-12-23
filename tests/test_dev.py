"""What ./dev adds to the product: a storage address that may only be this machine, and a stand-in for the model that
knows one tender. app/e2e goes through the whole of it in a browser. And the reader on its own, tools/sandbox.py."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from test_managed_service import authorize, grant, once, status, uploaded
from test_membership import firm, member
from test_rerun import pdf

from ai_gateway import fake
from api import objects

pytest_plugins = ("test_membership", "test_managed_service")  # pytest loads the disposable PostgreSQL fixtures
ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("address", [
    "", "https://storage.googleapis.com", "https://127.0.0.1:9000", "http://127.0.0.1", "http://127.0.0.1:0",
    "http://127.0.0.1:9000/", "http://127.0.0.1:9000/x", "http://127.0.0.1:9000?x", "http://127.0.0.1:9000#x",
    "http://127.0.0.1:9000\n", "http://127.0.0.1:09000", "http://127.0.0.1:90000", "http://127.0.0.1:x",
    "http://127.0.0.1:9000@example.test", "http://user@127.0.0.1:9000", "http://127.0.0.1.example.test:9000",
    "http://localhost:9000", "http://[::1]:9000", "http://127.0.0.2:9000", "http://0.0.0.0:9000",
    "HTTP://127.0.0.1:9000", "//127.0.0.1:9000", "127.0.0.1:9000", "http://169.254.169.254:80"])
def test_storage_is_googles_or_a_port_on_this_machine_and_nothing_else(address):
    with pytest.raises(ValueError):
        objects.origin(address)
    assert objects.origin("http://127.0.0.1:9000") == "http://127.0.0.1:9000"


def test_the_api_uses_googles_storage_without_the_setting_and_does_not_start_on_a_wrong_one():
    assert objects.origin(None) == objects.ORIGIN == "https://storage.googleapis.com"
    env = {k: v for k, v in os.environ.items() if k != "LOCAL_STORAGE"}
    for given, code in (({}, 0), ({"LOCAL_STORAGE": "https://example.test"}, 1)):
        ran = subprocess.run([sys.executable, "-I", ROOT / "api/serve.py", "routes"], env=env | given,
                             capture_output=True, text=True, timeout=30)
        assert ran.returncode == code and ("LOCAL_STORAGE must be" in ran.stderr) == bool(code), ran.stderr


def test_the_reading_of_a_tender_the_stand_in_does_not_know_stops_at_once(owner, site, google, environment):
    cloud, env = environment
    cloud.model = fake.stored
    company = firm(owner)
    pid, user = member(owner, google, site[0], company, "unknown")
    grant(owner, company, pid)
    authorize(owner, company)
    url = uploaded(user, company, {"Beskrivning.pdf": pdf(["Montera 4 armaturer"]), "Lista.csv": b"Antal\n4\n"})
    once(env)
    once(env)
    state = status(user, url)
    assert (state["state"], state["reason"]) == ("stopped", "provider_refused"), state


ALONE = """import runpy, sys
def alone(event, args):
    if event in ("socket.connect", "socket.getaddrinfo") or event == "import" and args[0] in ("api", "psycopg"):
        raise PermissionError(event, args[0])
sys.addaudithook(alone)
del sys.argv[0]
runpy.run_path(sys.argv[0], run_name="__main__")"""


def test_the_reader_runs_alone_from_a_tender_folder_and_from_the_intake_of_a_stored_run(tmp_path):
    first, second = tmp_path / "kv/first", tmp_path / "kv/second"
    for source, folder in ((fake.TENDER, first), (first, second)):
        ran = subprocess.run([sys.executable, "-I", "-c", ALONE, ROOT / "tools/sandbox.py", source, folder],
                             env={"HOME": str(tmp_path)}, cwd=tmp_path, capture_output=True, text=True, timeout=30)
        assert not ran.returncode, ran.stderr
    posts = [json.loads((folder / "bundle.json").read_bytes())["posts"] for folder in (first, second)]
    assert len(posts[0]) == 6 and posts[0] == posts[1]
    assert not [e for e in (second / "events.jsonl").read_text().splitlines() if '"intake"' in e]
