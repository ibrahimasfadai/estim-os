"""The managed reading account is empty on a fresh install and cannot take over a pilot."""
import json

import pytest
from test_ai_gateway_reading import ASK, DEV, ENV, GENERATE

from ai_gateway import fake, serve


def fresh(cloud, **options):
    local = "http://127.0.0.1:0"
    env = ENV | DEV | dict(FILES_BUCKET="p-staging", VERTEX_HOST=local, FIRESTORE_HOST=local,
                           TOKEN_URL=local + "/computeMetadata/token", STORAGE_HOST=local, GITHUB_API=local)
    return serve.Gateway(env | options, opener=cloud.urlopen)


def test_blank_managed_account_starts_closed():
    cloud = fake.Cloud()
    gateway = fresh(cloud)
    assert json.loads(gateway.experiment()[2]) == dict(spent_usd=0, held_usd=0, limit_usd=0)
    assert not cloud.docs and not cloud.asked


def test_a_pilot_store_cannot_be_repurposed():
    cloud = fake.Cloud()
    gateway = fresh(cloud, MANAGED_LIMIT_USD="12")
    gateway.store.put(serve.PILOT, {"spent": serve.DEV_PILOT_FLOOR, "held": 0})
    counts = dict(cloud.docs)
    with pytest.raises(serve.StoreError):
        gateway.experiment()
    assert counts == cloud.docs and not cloud.asked


@pytest.mark.parametrize("closed", ["day", "month", "pause", "cumulative", "missing", "changed"])
def test_scoped_requests_keep_every_guard_without_experiment_headers(closed):
    cloud = fake.Cloud()
    gateway = fresh(cloud, MANAGED_LIMIT_USD="12")
    if closed == "day":
        gateway.day = 0
    elif closed == "month":
        gateway.month = 0
    elif closed == "pause":
        gateway.store.put(serve.CONTROL, {"paused": True})
    else:
        paid = 12 * serve.UNITS
        gateway.store.put(serve.CONTROL, serve.pilot_guard(paid, 0, "managed"))
        if closed != "missing":
            gateway.store.put(gateway.store.counter, {"spent": paid if closed == "cumulative" else 0, "held": 0})

    class Denied:
        attachments: serve.Attachments = ()

        def reserve(self, model, hold):
            pytest.fail("closed budget admitted a dispatch")

        def receive(self, receipt, status, usd, answer, prompt, output):
            pytest.fail("closed budget settled a dispatch")

    def ask():
        return gateway.ask("generate", GENERATE.split("/")[-1], json.dumps(ASK[GENERATE]).encode(), {}, scope=Denied())

    if closed in {"changed", "missing"}:
        with pytest.raises(serve.StoreError):
            ask()
    else:
        assert ask()[0] == 429
    assert not cloud.asked
