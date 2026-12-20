"""Simulate the supervisor's clock, child outcomes and demand reads without starting a worker."""
from contextlib import contextmanager, nullcontext
from types import SimpleNamespace

import psycopg
import pytest

from tools import managed_service as service


@pytest.fixture
def loop(monkeypatch):
    for name in ("PARTS", "AI_GATEWAY"):
        monkeypatch.setenv(name + "_TOKEN", name)
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("PROJECT_NUMBER", "123")
    monkeypatch.setenv("ESTIM_ON_DEMAND", "1")
    state = SimpleNamespace(now=0, login="reader", busy={}, codes={}, active=False, attempts=[])

    def sleep(seconds):
        state.now += seconds
        if state.now > 250:
            raise TimeoutError("still polling")

    @contextmanager
    def child(*args, **kwargs):
        state.active = True
        state.attempts.append(state.now)
        code = state.codes.pop(state.now, service.IDLE)
        yield SimpleNamespace(wait=lambda timeout: code, poll=lambda: code)
        state.active = False

    def execute(query):
        assert not state.active
        if "reader_needed" in query:
            busy = state.busy.get(state.now, False)
            if isinstance(busy, Exception):
                raise busy
            return SimpleNamespace(fetchone=lambda: (state.login, busy))
        return SimpleNamespace(fetchone=lambda: (state.login,))

    monkeypatch.setattr(service, "time", SimpleNamespace(monotonic=lambda: state.now, sleep=sleep))
    monkeypatch.setattr(service, "subprocess", SimpleNamespace(Popen=child, DEVNULL=-3))
    monkeypatch.setattr(service.private, "database", lambda *_: nullcontext(SimpleNamespace(execute=execute)))
    return state


@pytest.mark.parametrize(("codes", "busy", "expected"), [
    ({}, {}, 120),
    ({116: 0}, {}, 236),  # completed delivery
    ({116: 137}, {}, 241),  # died mid-read, includes 5 s retry delay
    ({}, {120: True}, 242),  # locked or leased job on the last poll
    ({}, {120: None}, 242),
])
def test_shutdown_requires_two_idle_minutes_between_deliveries(loop, codes, busy, expected, capsys):
    loop.codes = codes.copy()
    loop.busy = busy
    with pytest.raises(SystemExit) as stopped:
        service.supervise("database", False, False)
    assert loop.attempts[-1] == expected and not loop.active
    assert stopped.value.code == 42 and capsys.readouterr().out == "estim-consumer-idle\n"


def test_database_loss_or_wrong_reader_never_reports_idle(loop, capsys):
    loop.busy[120] = psycopg.OperationalError()
    with pytest.raises(psycopg.OperationalError):
        service.supervise("database", False, False)
    loop.busy.clear()
    loop.login = "wrong-runner"
    with pytest.raises(SystemExit) as stopped:
        service.supervise("database", False, False)
    assert stopped.value.code != 42 and not capsys.readouterr().out


def test_one_shot_other_environments_and_unconfigured_vms_keep_existing_behavior(loop, monkeypatch):
    service.supervise("database", False, True)
    assert loop.attempts == [0]
    for environment, flag in [("development", "0"), ("production", "1")]:
        monkeypatch.setenv("ENVIRONMENT", environment)
        monkeypatch.setenv("ESTIM_ON_DEMAND", flag)
        loop.now = 0
        with pytest.raises(TimeoutError, match="still polling"):
            service.supervise("database", False, False)
