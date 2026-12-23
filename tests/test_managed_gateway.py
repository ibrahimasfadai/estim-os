"""Hosted readings keep the day, month and managed limits."""
import json
import urllib.request
from urllib.parse import urlsplit

import pytest
from test_ai_gateway_reading import ASK, GENERATE, gateway

from ai_gateway import fake, serve


@pytest.mark.parametrize("closed", ["day", "month", "cumulative"])
def test_scoped_requests_keep_every_guard_without_experiment_headers(monkeypatch, closed):
    cloud, sent = fake.Cloud(), set()

    def urlopen(req, timeout=None):
        sent.add(urlsplit(req.full_url).hostname)
        return cloud.urlopen(req, timeout)

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    g = gateway(K_SERVICE="ai-gateway-dev", FIRESTORE_DATABASE="ai-gateway-dev", FILES_BUCKET="p-staging",
                MANAGED_LIMIT_USD="12")
    if closed == "day":
        g.day = 0
    elif closed == "month":
        g.month = 0
    else:
        paid = 12 * serve.UNITS
        g.store.put(serve.CONTROL, serve.pilot_guard(paid, 0, "managed"))
        g.store.put(g.store.counter, {"spent": paid, "held": 0})

    class Denied:
        def reserve(self, model, hold):
            pytest.fail("closed budget admitted a dispatch")

        def receive(self, receipt, status, usd, answer, prompt, output):
            pytest.fail("closed budget settled a dispatch")

    body = json.dumps(ASK[GENERATE]).encode()
    assert g.ask("generate", GENERATE.split("/")[-1], body, {}, scope=Denied())[0] == 429
    assert sent == {"metadata.google.internal", "firestore.googleapis.com"}    # no model and no notice
