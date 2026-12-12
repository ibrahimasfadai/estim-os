"""The door (door/serve.py), driven through its routes, with the cloud around it faked (door/fake.py): Firestore, the
metadata server, Vertex AI and GitHub answer through urlopen, so no test reaches the network. Limits are set in worst
costs of the test's request, WORST, so no test names an amount."""
import email.message
import io
import json
import sys
import threading
import time
import urllib.error
import urllib.request
import urllib.response
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from door import serve  # noqa: E402
from door.fake import Cloud  # noqa: E402
from pipeline import read  # noqa: E402

MODEL = "gemini-4-neon"
NOON = datetime(2026, 12, 12, 11, 0, tzinfo=UTC)
PRICE: dict = serve.price(json.loads((ROOT / "door" / "model_prices.json").read_text())["prices"], MODEL,
                          "2026-12-12") or {}
PROMPT, MOST = 1000, 1000                                 # tokens countTokens gives, and the request's maxOutputTokens
WORST = (PROMPT * PRICE["input"] + MOST * PRICE["output"]) / 1e6      # in kronor: SEK_PER_USD is 1 here
BODY = {"contents": [{"role": "user", "parts": [{"text": "TENDER-TEXT-THAT-STAYS-WITH-THE-MODEL"}]}],
        "generationConfig": {"maxOutputTokens": MOST}}
TODAY = "projects/p/databases/door/documents/days/2026-12-12"


def usage(answer: int, prompt: int = PROMPT, cached: int = 0, thinking: int = 0) -> dict:
    return {"promptTokenCount": prompt, "cachedContentTokenCount": cached, "candidatesTokenCount": answer,
            "thoughtsTokenCount": thinking, "totalTokenCount": prompt + answer + thinking}


def model(answer: int = 100, **kw):
    """A model whose every answer has these tokens; the real cost of the default is a quarter of WORST."""
    return lambda body: (200, {"candidates": [{"content": {"parts": [{"text": "{\"ANSWER\": \"KEPT-BY-NOBODY\"}"}]},
                                               "finishReason": "STOP"}], "usageMetadata": usage(answer, **kw)})


@pytest.fixture
def cloud(monkeypatch):
    c = Cloud(model())
    c.tokens = lambda counted: PROMPT
    monkeypatch.setattr(urllib.request, "urlopen", c.urlopen)
    return c


class Clock:
    def __init__(self, at: datetime = NOON):
        self.at = at

    def __call__(self) -> datetime:
        return self.at


def settings(day: float = 10.0, month: float = 100.0, step: float = 1.0) -> dict[str, str]:
    return {"DOOR_TOKEN": "caller-token", "PAGE_KEY": "owner-key", "SEK_PER_USD": "1", "GOOGLE_CLOUD_PROJECT": "p",
            "GITHUB_REPO": "owner/repo", "GITHUB_TOKEN": "github-token", "DAY_LIMIT": str(day * WORST),
            "MONTH_LIMIT": str(month * WORST), "DAY_STEP": str(step * WORST)}


def door(day: float = 10.0, month: float = 100.0, step: float = 1.0, clock=None) -> serve.Door:
    return serve.Door(settings(day, month, step), clock or Clock())


def ask(d: serve.Door, step: str = "krav", token: str = "caller-token") -> serve.Reply:
    return d.handle("POST", f"/generate/{MODEL}", {"Authorization": f"Bearer {token}", "X-Run": "brf-test/r1",
                                                   "X-Step": step}, json.dumps(BODY).encode())


def owner(d: serve.Door, method: str, path: str, key: str = "owner-key") -> serve.Reply:
    return d.handle(method, path, {"Cookie": f"door={key}"}, b"")


def kept(cloud: Cloud, doc: str = TODAY) -> dict:
    return {k: serve.decode(v) for k, v in cloud.docs.get(doc, {}).items()}


def test_requests_side_by_side_cannot_pass_the_last_of_a_limit_together(cloud):
    """Three requests start together and the limit has room for one worst case. The model holds every answer until
    each request has reached it or been refused: one reaches it, two are refused."""
    gate, reached, answered = threading.Event(), [], []
    answer = cloud.model

    def slow(body):
        reached.append(1)
        gate.wait(5)
        return answer(body)

    cloud.model = slow
    d = door(day=1.5)
    threads = [threading.Thread(target=lambda: answered.append(ask(d))) for _ in range(3)]
    for t in threads:
        t.start()
    end = time.time() + 5
    while len(reached) + len(answered) < 3 and time.time() < end:
        time.sleep(0.01)
    gate.set()
    for t in threads:
        t.join()
    assert sorted(status for status, _, _ in answered) == [200, 429, 429] and len(reached) == 1


def test_each_kind_of_token_is_counted_at_its_own_price(cloud):
    """Of the prompt, the cached part is priced as cached input and the rest as input; the answer and the thinking
    are priced as output. The request's line keeps the tokens by kind."""
    cloud.model = model(answer=100, prompt=1000, cached=600, thinking=300)
    status, _, _ = ask(door())
    assert status == 200
    real = (400 * PRICE["input"] + 600 * PRICE["cached_input"] + 400 * PRICE["output"]) / 1e6
    assert kept(cloud)["spent"] == pytest.approx(real) and kept(cloud)["used"] == pytest.approx(real)
    [line] = [kept(cloud, n) for n in cloud.docs if "/lines/" in n]
    assert {k: line[k] for k in ("input", "cached", "answer", "thinking")} == {
        "input": 400, "cached": 600, "answer": 100, "thinking": 300}


def test_the_count_survives_a_restart(cloud):
    """A door that starts again counts on from what the one before it counted, and refuses what the two together
    would pass."""
    assert ask(door(day=1.2))[0] == 200
    again = door(day=1.2)
    status, headers, _ = ask(again)
    assert status == 429 and headers["X-Door"] == "refused"
    assert "Model requests are closed for today" in ask(again)[2].decode()


def test_the_day_limit_resets_by_itself_and_the_month_limit_holds(cloud):
    """The day ends at midnight in Stockholm, and the next day's requests pass again. The month's count goes on
    across days until its own limit refuses."""
    clock = Clock()
    d = door(day=1.2, month=1.6, clock=clock)
    assert [ask(d)[0], ask(d)[0]] == [200, 429]
    clock.at = datetime(2026, 12, 12, 23, 30, tzinfo=UTC)          # half past midnight on the 13th in Stockholm
    assert ask(d)[0] == 200
    clock.at = NOON + timedelta(days=2)
    assert ask(d)[0] == 200
    clock.at = NOON + timedelta(days=3)
    status, _, said = ask(d)
    assert status == 429 and said.decode().startswith("Model requests are closed for this month.")


@pytest.mark.parametrize("why", ["paused", "day", "month"])
def test_a_refusal_says_stop_and_holds_no_amount(cloud, why):
    """Paused, or at the day's or the month's limit, the door answers 429 marked as its own, with a text that tells
    the caller to stop and not work around it, and no number in it."""
    d = door(day=0.5 if why == "day" else 10, month=0.5 if why == "month" else 100)
    if why == "paused":
        owner(d, "POST", "/pause")
    status, headers, said = ask(d)
    assert status == 429 and headers == {"Content-Type": "text/plain; charset=utf-8", "X-Door": "refused"}
    assert "Stop the work that needs the model now" in said.decode()
    assert not any(ch.isdigit() for ch in said.decode())


def test_no_request_body_or_answer_is_stored(cloud, capsys):
    """The door passes the answer back unchanged and keeps counts and lines only: neither the request's text nor the
    answer's is in the store or the output, also when a request is refused and the page is read."""
    status, _, got = ask(door(day=1.2))
    assert status == 200 and json.loads(got) == cloud.model(BODY)[1]
    assert ask(door(day=1.2))[0] == 429
    owner(door(), "GET", "/")
    out = capsys.readouterr()
    for secret in ("TENDER-TEXT", "KEPT-BY-NOBODY"):
        assert secret not in json.dumps(cloud.docs) + out.out + out.err


def test_the_phone_is_told_once_per_level_and_not_below_eighty_percent(cloud):
    """Below 80 % of the day nothing is sent. Crossing it sends day-80 once, the first refusal at the day's limit
    sends day-100 once, and the month's limit sends month-100 once, also from a door that started again. GitHub gets
    the level and nothing else."""
    cloud.model = model(answer=900)                    # each answer costs a little over nine tenths of WORST
    d = door(day=2)
    assert ask(d)[0] == 200 and cloud.told == []
    assert ask(d)[0] == 200 and cloud.told == [{"level": "day-80"}]
    assert [ask(d)[0], ask(door(day=2))[0]] == [429, 429]
    assert cloud.told == [{"level": "day-80"}, {"level": "day-100"}]
    later = door(day=100, month=3)
    assert [ask(later)[0], ask(later)[0], ask(door(day=100, month=3))[0]] == [200, 429, 429]
    assert cloud.told == [{"level": "day-80"}, {"level": "day-100"}, {"level": "month-100"}]


def test_a_failed_notice_is_sent_again_later_and_never_fails_the_request(cloud, monkeypatch):
    """When GitHub does not take the notice, the level is not marked as told, so the next refusal tells it. When the
    store fails while the notice is claimed, the answer that crossed 80 % still reaches the caller."""
    handle = cloud.handle
    monkeypatch.setattr(cloud, "handle", lambda m, u, b: (502, b"") if u.endswith("/dispatches") else handle(m, u, b))
    d = door(day=0.5)
    assert ask(d)[0] == 429 and cloud.told == []
    monkeypatch.setattr(cloud, "handle", handle)
    assert ask(d)[0] == 429 and cloud.told == [{"level": "day-100"}]
    claims = lambda m, u, b: (500, {}) if b and b"/notices/" in b else handle(m, u, b)  # noqa: E731
    monkeypatch.setattr(cloud, "handle", claims)
    cloud.model = model(answer=900)
    status, _, got = ask(door(day=1.1))
    assert status == 200 and json.loads(got)["usageMetadata"] == usage(900)


def test_a_google_429_passes_through_unchanged_and_holds_nothing(cloud):
    """Vertex AI's own 429 reaches the caller as Google gave it, without the door's mark, and the hold is let go."""
    busy = {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED"}}
    cloud.model = lambda body: (429, busy)
    status, headers, got = ask(door())
    assert status == 429 and "X-Door" not in headers and json.loads(got) == busy
    assert kept(cloud)["used"] == pytest.approx(0) and kept(cloud)["spent"] == 0


def test_a_caller_needs_its_token_and_the_page_its_own_key(cloud):
    """The model route takes only DOOR_TOKEN; the page and its controls take only the cookie that signing in with
    PAGE_KEY sets. The door does not start when the two are the same."""
    d = door()
    assert [ask(d, token="")[0], ask(d, token="owner-key")[0]] == [401, 401] and kept(cloud) == {}
    assert b"Sign in" in owner(d, "GET", "/", key="caller-token")[2]
    assert owner(d, "POST", "/pause", key="caller-token")[0] == 404 and ask(d)[0] == 200
    _, wrong, _ = d.handle("POST", "/login", {}, b"key=caller-token")
    _, right, _ = d.handle("POST", "/login", {}, b"key=owner-key")
    assert "Set-Cookie" not in wrong and right["Set-Cookie"].startswith("door=owner-key;")
    assert "HttpOnly" in right["Set-Cookie"] and "SameSite=Strict" in right["Set-Cookie"]
    with pytest.raises(SystemExit):
        serve.Door(settings() | {"DOOR_TOKEN": "same", "PAGE_KEY": "same"})


def test_the_page_shows_the_counts_and_the_owner_pauses_resumes_and_raises_today_once(cloud):
    """The page shows today and the month in kronor and the last quarter of an hour by step. Pause refuses requests
    and resume lets them through. Raising today's limit adds one step, once."""
    clock = Clock(NOON - timedelta(minutes=20))
    d = door(day=1.2, step=0.5, clock=clock)
    ask(d, step="old")
    clock.at = NOON + timedelta(days=1)
    assert [ask(d, step="frame")[0], ask(d, step="posts-1")[0]] == [200, 429]
    page = owner(d, "GET", "/")[2].decode()
    assert "Door: Open" in page and "frame" in page and "posts-1" in page and "old" not in page and " kr" in page
    assert owner(d, "POST", "/pause")[0] == 303 and "Door: Paused" in owner(d, "GET", "/")[2].decode()
    assert ask(d)[0] == 429
    owner(d, "POST", "/resume")
    owner(d, "POST", "/raise")
    owner(d, "POST", "/raise")
    assert "raised once" in owner(d, "GET", "/")[2].decode()
    assert [ask(d)[0], ask(d)[0], ask(d)[0]] == [200, 200, 429]


def test_the_reader_stops_on_the_doors_own_refusal_and_tries_googles_429_again(cloud, monkeypatch):
    """The reader's Vertex, talking to this door: the door's refusal stops it with the door's words after one
    request, and Google's 429 that the door passes through is waited out and tried again."""
    d, sent, slept = door(), [], []

    def through(req, timeout=None):
        if not req.full_url.startswith("https://door.test/"):
            return cloud.urlopen(req, timeout)
        sent.append(req.get_header("X-step"))
        status, headers, out = d.handle(req.get_method(), req.full_url.removeprefix("https://door.test"),
                                        dict(req.header_items()), req.data)
        message = email.message.Message()
        for k, v in headers.items():
            message[k] = v
        if status >= 400:
            raise urllib.error.HTTPError(req.full_url, status, "", message, io.BytesIO(out))
        return urllib.response.addinfourl(io.BytesIO(out), message, req.full_url, status)

    monkeypatch.setattr(urllib.request, "urlopen", through)
    monkeypatch.setattr(read.time, "sleep", slept.append)
    monkeypatch.setenv("DOOR_URL", "https://door.test")
    monkeypatch.setenv("DOOR_TOKEN", "caller-token")
    vertex = read.Vertex(MODEL, "brf-test/r1")
    owner(d, "POST", "/pause")
    with pytest.raises(read.Stop) as stopped:
        vertex.post(BODY, "krav")
    assert str(stopped.value).startswith("The owner has paused model requests.") and sent == ["krav"]
    owner(d, "POST", "/resume")
    busy = iter([(429, {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED"}})])
    answer = cloud.model
    cloud.model = lambda body: next(busy, None) or answer(body)
    assert vertex.post(BODY, "frame")["usageMetadata"] == usage(100)
    assert sent == ["krav", "frame", "frame"] and len(slept) == 1
