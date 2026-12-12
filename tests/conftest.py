"""No test reaches the model. urlopen refuses unless the test fakes it, or the address is a server the test started on
this machine: a reading whose test lacked one step's saved answer once asked Vertex AI from a machine whose
$ESTIM_DATA holds a project."""
import urllib.parse
import urllib.request

import pytest

OPEN = urllib.request.urlopen


@pytest.fixture(autouse=True)
def no_model(monkeypatch):
    def refuse(req, *args, **kwargs):
        url = getattr(req, "full_url", req)
        if urllib.parse.urlsplit(url).hostname in ("127.0.0.1", "::1"):
            return OPEN(req, *args, **kwargs)
        raise AssertionError(f"a test asked the network: {url}")
    monkeypatch.setattr(urllib.request, "urlopen", refuse)
