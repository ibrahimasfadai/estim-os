"""No test reaches the model. urlopen refuses unless the test fakes it: a reading whose test lacked one step's saved
answer once asked Vertex AI from a machine whose $ESTIM_DATA holds a project."""
import urllib.request

import pytest


@pytest.fixture(autouse=True)
def no_model(monkeypatch):
    def refuse(req, *args, **kwargs):
        raise AssertionError(f"a test asked the network: {getattr(req, 'full_url', req)}")
    monkeypatch.setattr(urllib.request, "urlopen", refuse)
