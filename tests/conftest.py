"""No test reaches the network. A test that answers each request from a saved answer asked the model for real when a
new request had none saved; a test that fakes Vertex AI sets its own urlopen over this one."""
import urllib.request

import pytest


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(req, *args, **kwargs):
        raise AssertionError(f"a test asked the network: {getattr(req, 'full_url', req)}")
    monkeypatch.setattr(urllib.request, "urlopen", refuse)
