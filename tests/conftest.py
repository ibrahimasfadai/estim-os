"""No test reaches Google. urlopen refuses unless the test fakes it, or the address is a server the test started on
this machine: a reading whose test lacked one step's saved answer once asked Vertex AI from a machine whose
$ESTIM_DATA holds a project. Every server a test starts has the stand-in log-in service of
tests/standin_google.py in Google's place, with no account and the config README sets."""
import os
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from standin_identity import KEY, PROJECT, Identity

OPEN = urllib.request.urlopen
WORKERS = os.environ.get("ESTIM_INTAKE_WORKERS")    # as the tests were started, for the tests of the workers


@pytest.fixture(autouse=True)
def no_model(monkeypatch):
    def refuse(req, *args, **kwargs):
        url = getattr(req, "full_url", req)
        if urllib.parse.urlsplit(url).hostname in ("127.0.0.1", "::1"):
            return OPEN(req, *args, **kwargs)
        raise AssertionError(f"a test asked the network: {url}")
    monkeypatch.setattr(urllib.request, "urlopen", refuse)


@pytest.fixture(scope="session")
def desktop_build(tmp_path_factory):
    if not os.getenv("ESTIM_TEST_BROWSER"):
        pytest.skip("set ESTIM_TEST_BROWSER=1 to run Chromium on the local fixtures")
    app = Path(__file__).resolve().parents[1] / "app"
    assets = tmp_path_factory.mktemp("desktop") / "dist"
    subprocess.run(["node_modules/.bin/vite", "build", "--outDir", assets], cwd=app,
                   env={**os.environ, "VITE_ESTIM_API": "/"}, check=True, stdout=subprocess.DEVNULL)
    return app, assets


@pytest.fixture
def desktop_app(desktop_build, tmp_path):
    app, assets = desktop_build
    shutil.copytree(assets, tmp_path / "app")
    return app


@pytest.fixture(scope="session")
def standin_google():
    identity = Identity()
    yield identity
    identity.close()


@pytest.fixture(autouse=True)
def google(standin_google) -> Iterator[Identity]:
    """The stand-in, empty, named by the settings every server reads; set apart from the test's own monkeypatch, whose
    undo would take them away."""
    standin_google.reset()
    host = urllib.parse.urlsplit(standin_google.url).netloc
    with pytest.MonkeyPatch.context() as settings:
        for name, value in [("GOOGLE_CLOUD_PROJECT", PROJECT), ("IDENTITY_API_KEY", KEY),
                            ("IDENTITY_URL", standin_google.url), ("GCE_METADATA_HOST", host)]:
            settings.setenv(name, value)
        yield standin_google


@pytest.fixture(autouse=True)
def one_worker() -> Iterator[None]:
    """Intake, and each reading a test starts, reads PDFs in its own process: a test starts no worker process, and
    mutmut sees the functions that read a page. Set apart from the test's own monkeypatch, whose undo would take it
    away."""
    with pytest.MonkeyPatch.context() as settings:
        settings.setenv("ESTIM_INTAKE_WORKERS", "1")
        yield


@pytest.fixture
def workers(monkeypatch) -> int:
    """For a test of the workers: intake reads PDFs in as many worker processes as ESTIM_INTAKE_WORKERS said when the
    tests were started, 2 at least."""
    count = max(2, int(WORKERS or 2))
    monkeypatch.setenv("ESTIM_INTAKE_WORKERS", str(count))
    return count
