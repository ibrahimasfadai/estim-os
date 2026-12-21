"""Hosted readings keep the day, month and managed limits."""
import json
import urllib.request

import pytest
from test_ai_gateway_reading import ASK, GENERATE, gateway

from ai_gateway import fake, serve


@pytest.mark.parametrize("closed", ["day", "month", "cumulative"])
def test_scoped_requests_keep_every_guard_without_experiment_headers(monkeypatch, closed):
    cloud = fake.Cloud()
    monkeypatch.setattr(urllib.request, "urlopen", cloud.urlopen)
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
        attachments: serve.Attachments = ()

        def reserve(self, model, hold):
            pytest.fail("closed budget admitted a dispatch")

        def receive(self, receipt, status, usd, answer, prompt, output):
            pytest.fail("closed budget settled a dispatch")

    body = json.dumps(ASK[GENERATE]).encode()
    assert g.ask("generate", GENERATE.split("/")[-1], body, {}, scope=Denied())[0] == 429
    assert not cloud.asked
