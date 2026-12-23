"""No test reaches Google. urlopen refuses unless the test fakes it, or the address is a server the test started on
this machine: a reading whose test lacked one step's saved answer once asked Vertex AI from a machine whose
$ESTIM_DATA holds a project. Every server a test starts has the stand-in log-in service of
tests/standin_identity.py in Google's place, with no account and the config README sets."""
import sys
import urllib.parse
import urllib.request
from collections.abc import Iterator
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from standin_identity import KEY, PROJECT, Identity

OPEN = urllib.request.urlopen


@pytest.fixture(autouse=True)
def no_model(monkeypatch):
    def refuse(req, *args, **kwargs):
        url = getattr(req, "full_url", req)
        if urllib.parse.urlsplit(url).hostname in ("127.0.0.1", "::1"):
            return OPEN(req, *args, **kwargs)
        raise AssertionError(f"a test asked the network: {url}")
    monkeypatch.setattr(urllib.request, "urlopen", refuse)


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
