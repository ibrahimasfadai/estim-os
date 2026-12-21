"""The AI gateway (ai_gateway/serve.py), driven through its routes, with the cloud around it faked (ai_gateway/fake.py):
Firestore, the metadata server, Vertex AI and GitHub answer through urlopen, so no test reaches the network. Limits are
set in worst costs of the test's request, WORST, so no test names an amount."""
import base64
import contextlib
import email.message
import hashlib
import http.client
import io
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import urllib.response
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pypdfium2 as pdfium
import pytest

ROOT = Path(__file__).resolve().parents[1]
PAUSE = time.sleep                                         # the real one, for a test that patches the reader's
sys.path.insert(0, str(ROOT))
from ai_gateway import fake, serve  # noqa: E402
from ai_gateway.fake import Cloud  # noqa: E402
from pipeline import read  # noqa: E402

BUCKET = "p-ai-gateway-files"
MODEL = "gemini-4-neon"
NOON = datetime(2026, 12, 12, 11, 0, tzinfo=UTC)
PRICE: dict = serve.price(json.loads((ROOT / "ai_gateway" / "model_prices.json").read_text())["prices"], MODEL,
                          "2026-12-12") or {}
PROMPT, MOST = 1000, 1000                                 # tokens countTokens gives, and the request's maxOutputTokens
WORST = (PROMPT * PRICE["input"] + MOST * PRICE["output"]) / 1e6                      # in US dollars
BODY = {"contents": [{"role": "user", "parts": [{"text": "TENDER-TEXT-THAT-STAYS-WITH-THE-MODEL"}]}],
        "generationConfig": {"maxOutputTokens": MOST}}
SMALL = BODY | {"generationConfig": {"maxOutputTokens": MOST // 10}}   # its worst case is a quarter of WORST
TURN, SET = BODY["contents"], BODY["generationConfig"]
FILE = {"mime_type": "application/pdf", "sha256": "0" * 64}
# Bodies the reader never sends: each is refused with 400 before the AI gateway reads, holds, counts or asks anything
UNLIKE_READER = [b"not json", b"[]", b"[" * 100_000, b"\xff", b'{"contents": [], "generationConfig": []}',
                 b'{"contents": ' + json.dumps(TURN).encode() + b', "generationConfig": {"maxOutputTokens": 1e999}}',
                 *(json.dumps(body).encode() for body in [
                     *({"contents": TURN, "generationConfig": {"maxOutputTokens": n}}
                       for n in (-10 ** 9, -1, 0, 0.5, float(MOST), str(MOST), True, None, serve.MAX_OUT + 1, 10 ** 9)),
                     {"contents": TURN}, {"contents": TURN, "generationConfig": {}},
                     {"contents": TURN, "generationConfig": []},
                     {"contents": TURN, "generation_config": {"max_output_tokens": 8}},
                     *({"contents": TURN, "generationConfig": SET, k: v} for k, v in (
                         ("systemInstruction", {"parts": [{"text": "x"}]}),
                         ("system_instruction", {"parts": [{"text": "x"}]}), ("tools", [{"googleSearch": {}}]),
                         ("cachedContent", "projects/p/locations/eu/cachedContents/1"))),
                     *({"contents": TURN, "generationConfig": SET, "continuationToken": t}
                       for t in ("", 1, None, ["t"])),
                     *({"contents": TURN, "generationConfig": SET | setting} for setting in (
                         {"responseSchema": {"type": "OBJECT"}}, {"responseMimeType": 1},
                         {"thinkingConfig": {"thinkingBudget": 100_000}}, {"thinkingConfig": "high"})),
                     *({"contents": [{"role": "user", "parts": [part]}], "generationConfig": SET} for part in (
                         {"fileData": {"mimeType": "application/pdf", "fileUri": "gs://another-bucket/x.pdf"}},
                         {"fileData": {"mimeType": "application/pdf", "fileUri": "https://example.invalid/x.pdf"}},
                         {"file_data": {"mime_type": "application/pdf", "file_uri": f"gs://b/{'0' * 64}"}},
                         {"inline_data": {"mime_type": "application/pdf", "data": "JVBERi0="}},
                         {"inline_data": FILE | {"data": "JVBERi0="}}, {"inline_data": FILE | {"sha256": "0" * 63}},
                         {"inline_data": FILE | {"sha256": ["0"] * 64}}, {"text": "x", "inline_data": FILE},
                         {"text": 1}, "x")),
                     {"contents": TURN * 2, "generationConfig": SET},
                     {"contents": [{"role": "model", "parts": [{"text": "x"}]}], "generationConfig": SET},
                     {"contents": [{"role": "user", "parts": [{"text": "x"}], "x": 1}], "generationConfig": SET}])]
TODAY = "projects/p/databases/ai-gateway/documents/days/2026-12-12"
MONTH = "projects/p/databases/ai-gateway/documents/months/2026-12"
LONGEST = timedelta(minutes=30)       # Cloud Run ends a request 30 minutes after it starts (golive.sh: --timeout=1800)


class Stopped(Exception):
    """The handler stops after its hold and before its count, as when the caller goes away and the instance is
    stopped."""


def stops(body):
    raise Stopped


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
    return {"AI_GATEWAY_TOKEN": "caller-token", "PAGE_KEY": "owner-key", "GOOGLE_CLOUD_PROJECT": "p",
            "GITHUB_REPO": "owner/repo", "GITHUB_TOKEN": "github-token", "FILES_BUCKET": BUCKET,
            "DAY_LIMIT_USD": str(day * WORST), "MONTH_LIMIT_USD": str(month * WORST), "DAY_STEP_USD": str(step * WORST)}


def notices(*levels: str) -> list[dict[str, str]]:
    """What GitHub was asked to tell, level by level, by the production AI gateway."""
    return [{"level": level, "gateway": "ai-gateway"} for level in levels]


def gateway(day: float = 10.0, month: float = 100.0, step: float = 1.0, clock=None) -> serve.Gateway:
    return serve.Gateway(settings(day, month, step), clock or Clock())


def given(raw: bytes):
    """A request's body as the AI gateway reads it: its bytes, or None when they are more than the route takes."""
    return lambda most: raw if len(raw) <= most else None


def ask(d: serve.Gateway, step: str = "krav", token: str = "caller-token", body: dict = BODY) -> serve.Reply:
    return d.handle("POST", f"/generate/{MODEL}", {"Authorization": f"Bearer {token}", "X-Run": "brf-test/r1",
                                                   "X-Step": step}, given(json.dumps(body).encode()))


# Google's answer when it refuses the AI gateway's account or its permission; 403 as it was on 13 Dec 2026 (billing),
# its project number invented
REFUSAL = {401: {"error": {"code": 401, "message": "Request had invalid authentication credentials.",
                           "status": "UNAUTHENTICATED"}},
           403: {"error": {"code": 403, "message": "There are issues with your billing account, please resolve / pay "
                           "your outstanding balance for project: projects/111122223333",
                           "status": "PERMISSION_DENIED"}}}


def google_refuses(cloud: Cloud, monkeypatch) -> dict[str, int]:
    """Vertex AI refuses the AI gateway's account at each method ("countTokens", "generateContent") the returned dict
    names, with the HTTP code it maps to and Google's answer for it."""
    refuses: dict[str, int] = {}
    handle = cloud.handle

    def answer(method, url, body):
        how = url.rsplit(":", 1)[-1]
        return (refuses[how], REFUSAL[refuses[how]]) if "/publishers/" in url and how in refuses else handle(method,
                                                                                                             url, body)

    monkeypatch.setattr(cloud, "handle", answer)
    return refuses


def owner(d: serve.Gateway, method: str, path: str, key: str = "owner-key") -> serve.Reply:
    return d.handle(method, path, {"Cookie": f"gateway={key}"}, given(b""))


def shown(raw: bytes) -> str:
    """The text the owner sees of a page."""
    return " ".join(re.sub(r"<(style|title)>.*?</\1>|<[^>]*>", " ", raw.decode(), flags=re.S).split())


def steps(raw: bytes) -> dict[str, list[str]]:
    """Asked, refused and cost of each step a page shows for the last quarter of an hour."""
    rows = [re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row) for row in re.findall(r"<tr>(.*?)</tr>", raw.decode())]
    return {r[0]: r[1:] for r in rows if len(r) == 4 and r[0] != "Step"}


def kept(cloud: Cloud, doc: str = TODAY) -> dict:
    return {k: serve.decode(v) for k, v in cloud.docs.get(doc, {}).items()}


def lines(cloud: Cloud) -> dict[str, dict]:
    """Each request's line, by its step."""
    return {line["step"]: line for line in (kept(cloud, n) for n in cloud.docs if "/lines/" in n)}


def counted(cloud: Cloud, doc: str = TODAY) -> float:
    """What the counts hold against a limit: spent plus room held for requests under way."""
    return kept(cloud, doc).get("spent_usd", 0.0) + kept(cloud, doc).get("held_usd", 0.0)


def dead_hold(cloud: Cloud, d: serve.Gateway) -> None:
    """A request whose handler stops after its hold and before its count, at the gateway's clock."""
    answer, cloud.model = cloud.model, stops
    with pytest.raises(Stopped):
        ask(d, step="dead")
    cloud.model = answer


@contextlib.contextmanager
def store_down_after_one_write(cloud: Cloud, monkeypatch):
    """Firestore takes one more write and fails every later one."""
    handle, writes = cloud.handle, []

    def down(method, url, body):
        if url.endswith(":commit"):
            writes.append(url)
            if len(writes) > 1:
                return 500, {"error": {"code": 500, "status": "INTERNAL"}}
        return handle(method, url, body)

    monkeypatch.setattr(cloud, "handle", down)
    yield
    monkeypatch.setattr(cloud, "handle", handle)


def reader(cloud: Cloud, d: serve.Gateway, monkeypatch, sleep, files: dict | None = None) -> tuple[read.Vertex, list]:
    """The reader's Vertex for a reading of files, talking to gateway d, its waits going to sleep; and the requests it
    sends, each a step or, for a file, its method and path."""
    sent = []

    def through(req, timeout=None):
        if not req.full_url.startswith("https://ai-gateway.test/"):
            return cloud.urlopen(req, timeout)
        sent.append(req.get_header("X-step") or f"{req.get_method()} {req.full_url.removeprefix('https://ai-gateway.test')}")
        status, headers, out = d.handle(req.get_method(), req.full_url.removeprefix("https://ai-gateway.test"),
                                        dict(req.header_items()), given(req.data or b""))
        message = email.message.Message()
        for k, v in headers.items():
            message[k] = v
        if status >= 400:
            raise urllib.error.HTTPError(req.full_url, status, "", message, io.BytesIO(out))
        return urllib.response.addinfourl(io.BytesIO(out), message, req.full_url, status)

    monkeypatch.setattr(urllib.request, "urlopen", through)
    monkeypatch.setattr(read.time, "sleep", sleep)
    monkeypatch.setenv("AI_GATEWAY_URL", "https://ai-gateway.test")
    monkeypatch.setenv("AI_GATEWAY_TOKEN", "caller-token")
    return read.Vertex("brf-test/r1", files), sent


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def tender(folder: Path, *sizes: int) -> dict[str, Path]:
    """Files of these sizes in folder, each different, by the sha256 of its bytes."""
    files = {}
    for i, n in enumerate(sizes):
        path = folder / f"D{i + 1}.pdf"
        path.write_bytes(bytes([i % 256]) * n)
        files[sha(path.read_bytes())] = path
    return files


def naming(files: dict[str, Path], types: tuple[str, ...] = ()) -> dict:
    """BODY with each of files named by its sha256, as the reader sends it: of the types given, then PDFs."""
    kinds = [*types, *["application/pdf"] * len(files)]
    parts = BODY["contents"][0]["parts"] + [{"inline_data": {"mime_type": t, "sha256": s}}
                                            for s, t in zip(files, kinds, strict=False)]
    return {"contents": [{"role": "user", "parts": parts}], "generationConfig": BODY["generationConfig"]}


def file_route(d: serve.Gateway, method: str, name: str, raw: bytes = b"", token: str = "caller-token") -> serve.Reply:
    return d.handle(method, f"/files/{name}", {"Authorization": f"Bearer {token}"}, given(raw))


def side_by_side_posts(vertex: read.Vertex, body: dict, n: int) -> list:
    got = []
    threads = [threading.Thread(target=lambda i=i: got.append(vertex.post(body, f"posts-{i}", MODEL)))
               for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return got


def side_by_side(cloud: Cloud, d: serve.Gateway, monkeypatch, n: int, read_together: str = TODAY) -> list:
    """n readers ask gateway d at once. Firestore gives each reader its first read of the counts in read_together only
    once all n have read them, so all decide on the same counts. The model holds each answer until a reader is told to
    wait, so the holds of the first requests are in place when the others ask. What each reader got, an answer or its
    Stop."""
    gate, got, used = threading.Event(), [], []
    together, arrived, handle = threading.Barrier(n), set(), cloud.handle
    answer = cloud.model

    def arriving(method, url, body):
        out = handle(method, url, body)
        if method == "GET" and url.endswith(read_together) and threading.get_ident() not in arrived:
            arrived.add(threading.get_ident())
            with contextlib.suppress(threading.BrokenBarrierError):
                together.wait(5)
        return out

    def held(body):
        used.append((counted(cloud), counted(cloud, MONTH)))
        gate.wait(5)
        return answer(body)

    monkeypatch.setattr(cloud, "handle", arriving)

    def wait(seconds):
        assert seconds == serve.WAIT
        gate.set()
        PAUSE(0.01)

    cloud.model = held
    vertex, _ = reader(cloud, d, monkeypatch, wait)

    def one(step):
        try:
            got.append(vertex.post(BODY, step, MODEL))
        except read.Stop as e:
            got.append(e)

    threads = [threading.Thread(target=one, args=(f"posts-{i}",)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert gate.is_set()                                                  # some waited
    assert max(u[0] for u in used) <= d.day and max(u[1] for u in used) <= d.month   # and no hold let in passed a limit
    return got


def test_requests_held_back_only_by_each_others_holds_all_get_through_and_nobody_is_told(cloud, monkeypatch):
    """Four requests start together and the day has room for two worst cases, while little is spent. The two that do
    not fit beside the others' holds are told to wait, not refused, and get through once those are answered."""
    d = gateway(day=2.5)
    got = side_by_side(cloud, d, monkeypatch, 4)
    assert all(isinstance(g, dict) for g in got) and len(got) == 4 and cloud.told == []
    assert kept(cloud)["spent_usd"] == pytest.approx(WORST) == pytest.approx(counted(cloud))    # four of a quarter
    assert not any(kept(cloud, n).get("refused") for n in cloud.docs if "/lines/" in n)


def test_a_request_that_cannot_fit_beside_what_is_spent_is_refused_and_the_limit_is_never_passed(cloud, monkeypatch):
    """Each answer costs its whole worst case. Of three requests side by side two fit; the third waits, and once the
    two are spent it cannot fit at all, so the AI gateway refuses it as its own and tells the phone. The real cost stays
    under the limit."""
    cloud.model = model(answer=MOST)
    got = side_by_side(cloud, gateway(day=2.4), monkeypatch, 3)
    assert sum(isinstance(g, dict) for g in got) == 2
    assert [str(g).split(".")[0] for g in got if isinstance(g, read.Stop)] == ["Model requests are closed for today"]
    assert kept(cloud)["spent_usd"] == pytest.approx(2 * WORST) == pytest.approx(counted(cloud))
    assert sorted(t["level"] for t in cloud.told) == ["day-100", "day-80"]


def test_a_request_whose_worst_case_reaches_the_limits_exactly_is_answered(cloud):
    """A limit is what may be spent: a request whose worst case takes the day and the month exactly to their limits is
    answered, neither refused nor told to wait."""
    assert ask(gateway(day=1, month=1))[0] == 200


def test_a_wait_holds_no_amount_and_the_reader_stops_when_a_hold_never_frees(cloud, monkeypatch):
    """The AI gateway's wait is a plain 429 with Retry-After and no number but that. The reader waits it out without
    counting tries, gets through when the request under way is answered, and stops when a hold never frees."""
    d, inside, release, answer = gateway(day=1.6), threading.Event(), threading.Event(), cloud.model

    def under_way(body):
        inside.set()
        release.wait(5)
        return answer(body)

    cloud.model = under_way
    first = threading.Thread(target=ask, args=(d,), kwargs={"step": "under way"})
    first.start()
    inside.wait(5)
    cloud.model = answer
    status, headers, said = ask(d)
    assert status == 429 and "X-AI-Gateway" not in headers and headers["Retry-After"] == str(serve.WAIT)
    assert not any(ch.isdigit() for ch in said.decode()) and cloud.told == []
    slept = []

    def wait(seconds):
        slept.append(seconds)
        if len(slept) == read.TRIES + 2:                 # more waits than tries, then the request under way is answered
            release.set()
            first.join()

    vertex, sent = reader(cloud, d, monkeypatch, wait)
    assert vertex.post(BODY, "frame", MODEL)["usageMetadata"] == usage(100) and len(sent) == read.TRIES + 3
    dead_hold(cloud, d)                                  # the gateway's clock stands still, so it never lapses
    slept.clear()

    def endless(seconds):
        slept.append(seconds)
        assert sum(slept) <= 2 * read.WAITING

    vertex, _ = reader(cloud, d, monkeypatch, endless)
    with pytest.raises(read.Stop) as stopped:
        vertex.post(BODY, "posts-1", MODEL)
    assert sum(slept) == read.WAITING and "a hold may be stuck" in str(stopped.value)


def test_a_hold_whose_request_never_settled_stops_making_callers_wait_after_the_lapse_time(cloud):
    """A request whose handler stopped after its hold and before its count leaves room that no request holds. While that
    request could still be under way, a request that does not fit beside its hold waits. After that the hold makes no
    one wait: a request that does not fit beside what is spent is refused, and one that fits is answered."""
    clock = Clock()
    d = gateway(day=1.5, clock=clock)
    dead_hold(cloud, d)
    clock.at = NOON + LONGEST - timedelta(seconds=1)
    status, headers, _ = ask(d)
    assert status == 429 and headers.get("Retry-After") == str(serve.WAIT)
    clock.at = NOON + LONGEST
    status, headers, _ = ask(d)
    assert status == 429 and headers.get("X-AI-Gateway") == "refused"
    assert ask(d, body=SMALL)[0] == 200


def test_a_lapsed_hold_is_then_counted_as_spent_at_its_worst_case_and_its_line_says_it_lapsed(cloud):
    """A request that may have reached Vertex AI and was never counted is counted at its worst case once its hold
    lapses, so the count is never under the bill. Its line says that it lapsed, so the day can be set against the bill
    line by line: the lines add up to what is spent."""
    clock = Clock()
    d = gateway(clock=clock)
    dead_hold(cloud, d)
    clock.at = NOON + LONGEST
    assert ask(d, step="next")[0] == 200
    for doc in (TODAY, MONTH):
        assert kept(cloud, doc)["spent_usd"] == pytest.approx(WORST + WORST / 4) == pytest.approx(counted(cloud, doc))
    dead, after = lines(cloud)["dead"], lines(cloud)["next"]
    assert dead["lapsed"] is True and dead["usd"] == pytest.approx(WORST) and dead["at"] == NOON.isoformat()
    assert "lapsed" not in after
    assert sum(x["usd"] for x in lines(cloud).values()) == pytest.approx(kept(cloud)["spent_usd"])
    assert "held for requests" not in owner(d, "GET", "/")[2].decode()


def test_a_request_answered_after_its_hold_lapsed_is_counted_once(cloud, capsys):
    """A request whose answer comes after its hold lapsed was counted at its worst case when it lapsed. Its answer still
    reaches the caller, the count does not take it again, and the log says why its real cost was not counted."""
    clock = Clock()
    d = gateway(clock=clock)
    answer = cloud.model

    def late(body):
        cloud.model = answer
        clock.at = NOON + LONGEST
        assert ask(d, step="next")[0] == 200
        return answer(body)

    cloud.model = late
    status, _, got = ask(d, step="late")
    assert status == 200 and json.loads(got)["usageMetadata"] == usage(100)
    assert kept(cloud)["spent_usd"] == pytest.approx(WORST + WORST / 4) == pytest.approx(counted(cloud))
    assert {step: bool(x.get("lapsed")) for step, x in lines(cloud).items()} == {"late": True, "next": False}
    assert "lapsed" in capsys.readouterr().err


@pytest.mark.parametrize("told", ["wait", "refused"])
def test_a_failed_give_back_leaves_no_room_held(cloud, monkeypatch, told):
    """A request told to wait, or refused, never reached Vertex AI. When the store fails after its first write, no room
    stays held for it: the next request that fits beside what is spent is answered, and the page shows nothing held."""
    d, got = gateway(day=1.5 if told == "wait" else 1.2), []
    answer = cloud.model

    def second():
        with store_down_after_one_write(cloud, monkeypatch):
            try:
                got.append(ask(d, step="second")[0])
            except serve.StoreError:              # the AI gateway's server answers this with 503
                got.append(503)

    def under_way(body):
        cloud.model = answer
        second()
        return answer(body)

    if told == "wait":                            # asked while the first request is under way
        cloud.model = under_way
        assert ask(d, step="first")[0] == 200
    else:                                         # asked when it no longer fits beside what the first spent
        assert ask(d, step="first")[0] == 200
        second()
        owner(d, "POST", "/raise")
    assert ask(d, step="third")[0] == 200
    assert "held for requests" not in owner(d, "GET", "/")[2].decode() and got == [429]


def test_side_by_side_requests_still_cannot_both_pass_a_limit_when_they_find_a_lapsed_hold(cloud, monkeypatch):
    """Four readers ask at once, after a hold has lapsed, with room for one worst case at a time. However many find the
    lapsed hold, it is counted once. Each request holds only on counts that no other request changed since it read
    them, so no two pass the limit together: three are answered one after another, and the last no longer fits beside
    what is spent and is refused."""
    clock = Clock()
    d = gateway(day=2.6, clock=clock)
    dead_hold(cloud, d)
    clock.at = NOON + LONGEST
    got = side_by_side(cloud, d, monkeypatch, 4)
    assert sum(isinstance(g, dict) for g in got) == 3
    assert [str(g).split(".")[0] for g in got if isinstance(g, read.Stop)] == ["Model requests are closed for today"]
    assert [step for step, x in lines(cloud).items() if x.get("lapsed")] == ["dead"]
    assert kept(cloud)["spent_usd"] == pytest.approx(WORST + 3 * WORST / 4) == pytest.approx(counted(cloud))


def test_requests_side_by_side_that_all_fit_are_all_answered_while_firestore_takes_its_time(cloud, monkeypatch):
    """Sixteen requests at once, with room for all. Firestore takes a moment per call, so a request's try to hold fails
    whenever another request's hold or count is written between its read and its write; it reads again until it holds,
    and none is told to wait."""
    handle = cloud.handle
    monkeypatch.setattr(cloud, "handle", lambda method, url, body: PAUSE(0.002) or handle(method, url, body))
    d, got = gateway(day=100), []
    threads = [threading.Thread(target=lambda: got.append(ask(d)[0])) for _ in range(16)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert got == [200] * 16 and kept(cloud)["spent_usd"] == pytest.approx(4 * WORST) == pytest.approx(counted(cloud))


def test_side_by_side_requests_on_either_side_of_midnight_still_cannot_both_pass_the_month_limit(cloud, monkeypatch):
    """Two requests at once, a second before and a second after midnight in Stockholm, count against two days and one
    month, with room for one worst case. Both read the month's counts before either writes; one is answered first, and
    the other waits until it is."""
    first = iter([datetime(2026, 12, 12, 22, 59, 59, tzinfo=UTC)])
    d = gateway(month=1.5, clock=lambda: next(first, datetime(2026, 12, 12, 23, 0, 1, tzinfo=UTC)))
    got = side_by_side(cloud, d, monkeypatch, 2, read_together=MONTH)
    assert len(got) == 2 and all(isinstance(g, dict) for g in got)


def test_each_kind_of_token_is_counted_at_its_own_price(cloud):
    """Of the prompt, the cached part is priced as cached input and the rest as input; the answer and the thinking
    are priced as output. The request's line keeps the tokens by kind."""
    cloud.model = model(answer=100, prompt=1000, cached=600, thinking=300)
    status, _, _ = ask(gateway())
    assert status == 200
    real = (400 * PRICE["input"] + 600 * PRICE["cached_input"] + 400 * PRICE["output"]) / 1e6
    assert kept(cloud)["spent_usd"] == pytest.approx(real) == pytest.approx(counted(cloud))
    [line] = [kept(cloud, n) for n in cloud.docs if "/lines/" in n]
    assert {k: line[k] for k in ("input", "cached", "answer", "thinking")} == {
        "input": 400, "cached": 600, "answer": 100, "thinking": 300}


def test_the_count_survives_a_restart(cloud):
    """An AI gateway that starts again counts on from what the one before it counted, and refuses what the two together
    would pass."""
    assert ask(gateway(day=1.2))[0] == 200
    again = gateway(day=1.2)
    status, headers, _ = ask(again)
    assert status == 429 and headers["X-AI-Gateway"] == "refused"
    assert "Model requests are closed for today" in ask(again)[2].decode()


def test_the_day_limit_resets_by_itself_and_the_month_limit_holds(cloud):
    """The day ends at midnight in Stockholm, and the next day's requests pass again. The month's count goes on
    across days until its own limit refuses."""
    clock = Clock()
    d = gateway(day=1.2, month=1.6, clock=clock)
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
    """Paused, or at the day's or the month's limit, the AI gateway answers 429 marked as its own, with a text that
    tells the caller to stop and not work around it, and no number in it."""
    d = gateway(day=0.5 if why == "day" else 10, month=0.5 if why == "month" else 100)
    if why == "paused":
        owner(d, "POST", "/pause")
    status, headers, said = ask(d)
    assert status == 429 and headers == {"Content-Type": "text/plain; charset=utf-8", "X-AI-Gateway": "refused"}
    assert "Stop the work that needs the model now" in said.decode()
    assert not any(ch.isdigit() for ch in said.decode())


def test_no_request_body_or_answer_is_stored(cloud, capsys):
    """The AI gateway passes the answer back unchanged and keeps counts and lines only: neither the request's text nor
    the answer's is in the store or the output, also when a request is refused and the page is read."""
    status, _, got = ask(gateway(day=1.2))
    assert status == 200 and json.loads(got) == cloud.model(BODY)[1]
    assert ask(gateway(day=1.2))[0] == 429
    owner(gateway(), "GET", "/")
    out = capsys.readouterr()
    for secret in ("TENDER-TEXT", "KEPT-BY-NOBODY"):
        assert secret not in json.dumps(cloud.docs) + out.out + out.err


def test_the_phone_is_told_once_per_level_and_not_below_eighty_percent(cloud):
    """Below 80 % of the day nothing is sent. Crossing it sends day-80 once, the first refusal at the day's limit sends
    day-100 once, and the month's limit sends month-100 once, also from an AI gateway that started again. GitHub gets
    the level and the AI gateway's name, and nothing else."""
    cloud.model = model(answer=900)                    # each answer costs a little over nine tenths of WORST
    d = gateway(day=2)
    assert ask(d)[0] == 200 and cloud.told == []
    assert ask(d)[0] == 200 and cloud.told == notices("day-80")
    assert [ask(d)[0], ask(gateway(day=2))[0]] == [429, 429]
    assert cloud.told == notices("day-80", "day-100")
    later = gateway(day=100, month=3)
    assert [ask(later)[0], ask(later)[0], ask(gateway(day=100, month=3))[0]] == [200, 429, 429]
    assert cloud.told == notices("day-80", "day-100", "month-100")


def test_a_notice_names_the_ai_gateway_by_the_service_cloud_run_runs_it_as(cloud):
    """Cloud Run sets K_SERVICE to the service's name, so a notice of the development AI gateway says so
    (tests/test_workflows.py checks the workflow takes the name). Without it, as in the tests above, the name is the
    production one's."""
    cloud.model = model(answer=900)                    # each answer costs a little over nine tenths of WORST
    d = serve.Gateway(settings(day=1.1) | {"K_SERVICE": "ai-gateway-dev"}, Clock())
    assert ask(d)[0] == 200 and cloud.told == [{"level": "day-80", "gateway": "ai-gateway-dev"}]


def test_on_a_day_after_earlier_spend_the_phone_is_told_at_eighty_percent_by_what_is_spent_today_and_not_before(cloud):
    """The month already holds what an earlier day spent. Today's notice at 80 % counts what is spent today: the first
    answer today tells nothing, though the month is past 80 % of today's limit, and the answer that takes today past it
    tells day-80."""
    cloud.model = model(answer=900)                    # each answer costs a little over nine tenths of WORST
    clock = Clock()
    d = gateway(day=2, clock=clock)
    assert ask(d)[0] == 200
    clock.at = NOON + timedelta(days=1)
    assert ask(d)[0] == 200 and cloud.told == []
    assert kept(cloud, MONTH)["spent_usd"] >= serve.TOLD_AT * d.day
    assert ask(d)[0] == 200 and cloud.told == notices("day-80")


def test_a_failed_notice_is_sent_again_later_and_never_fails_the_request(cloud, monkeypatch):
    """When GitHub does not take the notice, the level is not marked as told, so the next refusal tells it. When the
    store fails while the notice is claimed, the answer that crossed 80 % still reaches the caller."""
    handle = cloud.handle
    monkeypatch.setattr(cloud, "handle", lambda m, u, b: (502, b"") if u.endswith("/dispatches") else handle(m, u, b))
    d = gateway(day=0.5)
    assert ask(d)[0] == 429 and cloud.told == []
    monkeypatch.setattr(cloud, "handle", handle)
    assert ask(d)[0] == 429 and cloud.told == notices("day-100")
    claims = lambda m, u, b: (500, {}) if b and b"/notices/" in b else handle(m, u, b)  # noqa: E731
    monkeypatch.setattr(cloud, "handle", claims)
    cloud.model = model(answer=900)
    status, _, got = ask(gateway(day=1.1))
    assert status == 200 and json.loads(got)["usageMetadata"] == usage(900)


def test_the_phone_is_told_once_a_day_that_google_refuses_the_ai_gateways_account(cloud, monkeypatch):
    """The first refusal of the AI gateway's account by Google today, at countTokens or at generateContent, tells the
    phone provider once: not again that day, also from an AI gateway that started again, and again the next day.
    Google's answer reaches the caller unchanged and without the AI gateway's mark, and GitHub gets the level and
    the AI gateway's name, and nothing else."""
    refuses, clock = google_refuses(cloud, monkeypatch), Clock()
    refuses["countTokens"] = 403
    status, headers, got = ask(gateway(clock=clock))
    assert (status, json.loads(got)) == (403, REFUSAL[403]) and "X-AI-Gateway" not in headers
    assert cloud.told == notices("provider")
    assert [ask(gateway(clock=clock))[0], ask(gateway(clock=clock))[0]] == [403, 403]
    refuses.clear()
    refuses["generateContent"] = 401
    assert ask(gateway(clock=clock))[0] == 401 and cloud.told == notices("provider")
    clock.at = NOON + timedelta(days=1)
    assert ask(gateway(clock=clock))[0] == 401 and cloud.told == notices("provider") * 2
    refuses.clear()
    assert ask(gateway(clock=clock))[0] == 200 and cloud.told == notices("provider") * 2


def test_no_other_answer_of_google_tells_the_phone_of_its_account(cloud):
    """Google's 400, 429 and 500 are not about the AI gateway's account: they tell the phone nothing."""
    for code in (400, 429, 500):
        cloud.model = lambda body, code=code: (code, {"error": {"code": code, "status": "OTHER"}})
        assert ask(gateway())[0] == code
    assert cloud.told == []


def test_the_hold_is_the_worst_case_of_the_answer_limit_the_request_names(cloud):
    """The first invocation counts the smaller of maxOutputTokens and the model's segment limit."""
    seen = []
    answer = cloud.model
    cloud.model = lambda body: seen.append(kept(cloud)["held_usd"]) or answer(body)
    d = gateway(day=200, month=200)
    for n in (1, 3 * MOST, serve.MAX_OUT):
        assert ask(d, body=BODY | {"generationConfig": {"maxOutputTokens": n}})[0] == 200
    assert seen == pytest.approx([(PROMPT * PRICE["input"] + n * PRICE["output"]) / 1e6
                                  for n in (1, 3 * MOST, 65536)])


def test_no_answer_from_google_keeps_the_hold_counted(cloud):
    """When Vertex AI does not answer, the AI gateway cannot know whether Google counted the request, so the worst case
    stays spent."""
    def silent(body):
        raise TimeoutError
    cloud.model = silent
    status, headers, _ = ask(gateway())
    assert status == 502 and "X-AI-Gateway" not in headers
    assert kept(cloud)["spent_usd"] == pytest.approx(WORST) == pytest.approx(counted(cloud))


def test_a_requests_line_names_the_run_and_step_its_headers_name_and_none_when_they_name_none(cloud):
    d = gateway()
    assert ask(d, step="krav")[0] == 200
    assert d.handle("POST", f"/generate/{MODEL}", {"Authorization": "Bearer caller-token"},
                    given(json.dumps(BODY).encode()))[0] == 200
    assert {step: line["run"] for step, line in lines(cloud).items()} == {"krav": "brf-test/r1", "": ""}


def test_held_is_never_below_zero_and_spent_never_falls_when_a_request_gets_no_answer_or_its_hold_lapses(
        cloud, monkeypatch):
    """After every write to the counts: a request Google does not answer, a request whose handler stops after its hold,
    that hold's lapse, and each body the reader never sends, sent while Google does not answer and while the handler
    stops. Today's and this month's held is never below 0 and their spent never falls."""
    def silent(body):
        raise TimeoutError

    seen, handle, answer, clock = [], cloud.handle, cloud.model, Clock()

    def watched(method, url, body):
        out = handle(method, url, body)
        seen.append([(kept(cloud, doc).get("held_usd", 0.0), kept(cloud, doc).get("spent_usd", 0.0))
                     for doc in (TODAY, MONTH)])
        return out

    monkeypatch.setattr(cloud, "handle", watched)
    d = gateway(clock=clock)
    for model in (silent, stops):
        cloud.model = model
        for raw in UNLIKE_READER:
            assert d.handle("POST", f"/generate/{MODEL}", {"Authorization": "Bearer caller-token"},
                            given(raw))[0] == 400
    assert seen == []
    cloud.model = silent
    assert ask(d, step="silent")[0] == 502
    dead_hold(cloud, d)
    clock.at = NOON + LONGEST
    cloud.model = answer
    assert ask(d, step="after")[0] == 200
    assert {step: line.get("lapsed") for step, line in lines(cloud).items()} == {"silent": None, "dead": True,
                                                                                 "after": None}
    for doc in (0, 1):
        held, spent = [s[doc][0] for s in seen], [s[doc][1] for s in seen]
        assert min(held) >= 0 and held[-1] == 0 and spent == sorted(spent) and spent[-1] > 0


def test_a_price_that_starts_later_is_not_used_before_it_starts():
    """The table has a row for gemini-3.8-flash from a later date: before that date the earlier row counts."""
    rows = json.loads((ROOT / "ai_gateway" / "model_prices.json").read_text())["prices"]
    later = max(r["starts_on"] for r in rows if r["model"] == "gemini-3.8-flash")
    before = (datetime.fromisoformat(later) - timedelta(days=1)).date().isoformat()
    assert (serve.price(rows, "gemini-3.8-flash", before) or {})["starts_on"] < later
    assert (serve.price(rows, "gemini-3.8-flash", later) or {})["starts_on"] == later


def test_a_google_429_passes_through_unchanged_and_holds_nothing(cloud):
    """Vertex AI's own 429 reaches the caller as Google gave it, without the AI gateway's mark, and the hold is let
    go."""
    busy = {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED"}}
    cloud.model = lambda body: (429, busy)
    status, headers, got = ask(gateway())
    assert status == 429 and "X-AI-Gateway" not in headers and json.loads(got) == busy
    assert counted(cloud) == pytest.approx(0) and kept(cloud)["spent_usd"] == 0


def test_a_caller_needs_its_token_and_the_page_its_own_key(cloud):
    """The model route takes only AI_GATEWAY_TOKEN; the page and its controls take only the cookie that signing in with
    PAGE_KEY sets. The AI gateway does not start when the two are the same."""
    d = gateway()
    assert [ask(d, token="")[0], ask(d, token="owner-key")[0]] == [401, 401] and kept(cloud) == {}
    assert "AI gateway: Sign in" in shown(owner(d, "GET", "/", key="caller-token")[2])
    assert owner(d, "POST", "/pause", key="caller-token")[0] == 404 and ask(d)[0] == 200
    _, wrong, _ = d.handle("POST", "/login", {}, given(b"key=caller-token"))
    _, right, _ = d.handle("POST", "/login", {}, given(b"key=owner-key"))
    for form in (b"", b"other=owner-key", b"key=owner-key&" + bytes(serve.FORM)):
        assert d.handle("POST", "/login", {}, given(form))[:2] == (303, {"Location": "/"})
    assert "Set-Cookie" not in wrong and wrong["Location"] == right["Location"] == "/"
    assert right["Set-Cookie"].startswith("gateway=owner-key;")
    assert "HttpOnly" in right["Set-Cookie"] and "SameSite=Strict" in right["Set-Cookie"]
    with pytest.raises(SystemExit):
        serve.Gateway(settings() | {"AI_GATEWAY_TOKEN": "same", "PAGE_KEY": "same"})


def test_version_answers_anyone_the_commit_of_the_image_and_nothing_else(cloud):
    """ai_gateway/deploy.sh asks it after a deploy, with no token: it answers the commit the image was built of, which
    is public, and asks and counts nothing."""
    commit = "4f0c2e1" + "0" * 33
    d = serve.Gateway(settings() | {"AI_GATEWAY_COMMIT": commit}, Clock())
    assert d.handle("GET", "/version", {}, given(b"")) == (200, {"Content-Type": "text/plain; charset=utf-8"},
                                                          commit.encode())
    assert gateway().handle("GET", "/version", {}, given(b""))[2] == b""    # a local run, built of no commit
    assert d.handle("POST", "/version", {}, given(b""))[0] == 404
    assert kept(cloud) == {}


def test_name_answers_the_callers_token_alone_the_service_cloud_run_runs_it_as(cloud):
    """The server's deploy and a developer's machine ask it with the token they hold, so a 200 says both that this AI
    gateway takes the token and which one it is: each refuses the other's token. It asks and counts nothing."""
    d = serve.Gateway(settings() | {"K_SERVICE": "ai-gateway-dev"}, Clock())
    asked = d.handle("GET", "/name", {"Authorization": "Bearer caller-token"}, given(b""))
    assert asked == (200, {"Content-Type": "text/plain; charset=utf-8"}, b"ai-gateway-dev")
    assert [d.handle("GET", "/name", headers, given(b""))[0]
            for headers in ({}, {"Authorization": "Bearer other-token"})] == [401, 401]
    assert d.handle("POST", "/name", {"Authorization": "Bearer caller-token"}, given(b""))[0] == 404
    assert kept(cloud) == {}


def test_the_page_shows_the_counts_and_the_owner_pauses_resumes_and_raises_today_once(cloud):
    """The page shows today and the month in US dollars and the last quarter of an hour by step. Pause refuses requests
    and resume lets them through. Raising today's limit adds one step, once."""
    clock = Clock(NOON - timedelta(minutes=20))
    d = gateway(day=1.2, step=0.5, clock=clock)
    ask(d, step="old")
    clock.at = NOON + timedelta(days=1)
    assert [ask(d, step="frame")[0], ask(d, step="posts-1")[0]] == [200, 429]
    page = owner(d, "GET", "/")[2].decode()
    assert "AI gateway: Open" in page and "frame" in page and "posts-1" in page and "old" not in page and "$" in page
    assert owner(d, "POST", "/pause")[0] == 303 and "AI gateway: Paused" in owner(d, "GET", "/")[2].decode()
    assert ask(d)[0] == 429
    owner(d, "POST", "/resume")
    owner(d, "POST", "/raise")
    owner(d, "POST", "/raise")
    assert "raised once" in owner(d, "GET", "/")[2].decode()
    assert [ask(d)[0], ask(d)[0], ask(d)[0]] == [200, 200, 429]


def test_the_reader_stops_on_the_ai_gateways_own_refusal_and_tries_googles_429_again(cloud, monkeypatch):
    """The reader's Vertex, talking to this gateway: the AI gateway's refusal stops it with the AI gateway's words after
    one request, and Google's 429 that the AI gateway passes through is waited out and tried again."""
    d, slept = gateway(), []
    vertex, sent = reader(cloud, d, monkeypatch, slept.append)
    owner(d, "POST", "/pause")
    with pytest.raises(read.Stop) as stopped:
        vertex.post(BODY, "krav", MODEL)
    assert str(stopped.value).startswith("The owner has paused model requests.") and sent == ["krav"]
    owner(d, "POST", "/resume")
    busy = iter([(429, {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED"}})])
    answer = cloud.model
    cloud.model = lambda body: next(busy, None) or answer(body)
    assert vertex.post(BODY, "frame", MODEL)["usageMetadata"] == usage(100)
    assert sent == ["krav", "frame", "frame"] and len(slept) == 1


@pytest.mark.parametrize("how", ["countTokens", "generateContent"])
@pytest.mark.parametrize("code", [401, 403])
def test_googles_refusal_of_the_ai_gateways_account_stops_the_reader_as_the_providers_not_as_a_bad_request(
        cloud, monkeypatch, code, how):
    """Google refuses the AI gateway's account, and the AI gateway passes its answer on unchanged, as the live one does:
    the reader stops after one request with the reason provider, apart from a bad request of its own, and its message
    keeps Google's answer for the owner."""
    google_refuses(cloud, monkeypatch)[how] = code
    d, slept = gateway(), []
    vertex, sent = reader(cloud, d, monkeypatch, slept.append)
    with pytest.raises(read.Stop) as stopped:
        vertex.post(BODY, "krav", MODEL)
    assert stopped.value.reason == "provider" and sent == ["krav"] and slept == []
    assert REFUSAL[code]["error"]["message"] in str(stopped.value)


@pytest.mark.parametrize("own, reason", [("caller token", "request"), ("pause", "gateway"), ("day's limit", "gateway")])
def test_the_ai_gateways_own_refusal_is_never_filed_as_the_providers(cloud, monkeypatch, own, reason):
    """A caller token the AI gateway does not take (its own 401), the owner's pause and a reached limit are the AI
    gateway's refusals, not Google's: the reader names each by its own reason and never provider."""
    d = gateway(day=0.5 if own == "day's limit" else 10)
    vertex, sent = reader(cloud, d, monkeypatch, lambda s: None)
    if own == "caller token":
        monkeypatch.setenv("AI_GATEWAY_TOKEN", "not-the-callers")
    if own == "pause":
        owner(d, "POST", "/pause")
    with pytest.raises(read.Stop) as stopped:
        vertex.post(BODY, "krav", MODEL)
    assert stopped.value.reason == reason and sent == ["krav"]


def test_a_file_is_handed_over_once_and_not_again(cloud, monkeypatch, tmp_path):
    """Four requests side by side name two files the AI gateway does not have. Each is told which it lacks; the reader
    asks for each file whether the AI gateway has it, hands it over once, and asks again. Later requests hand nothing
    over."""
    files, d = tender(tmp_path, 100, 200), gateway(day=1000, month=1000)
    put = d.bucket.put
    monkeypatch.setattr(d.bucket, "put", lambda name, raw: PAUSE(0.05) or put(name, raw))    # so the four overlap
    vertex, sent = reader(cloud, d, monkeypatch, PAUSE, files)
    assert len(side_by_side_posts(vertex, naming(files), 4)) == 4
    assert sorted(s for s in sent if s.startswith("PUT")) == sorted(f"PUT /files/{s}" for s in files)
    assert {k: v for k, v in cloud.objects.items()} == {f"{BUCKET}/{s}": p.read_bytes() for s, p in files.items()}
    sent.clear()
    vertex.post(naming(files), "review-a", MODEL)
    assert sent == ["review-a"]


def test_bytes_that_do_not_hash_to_their_name_are_refused(cloud):
    """A file is kept only under the sha256 of its bytes: bytes handed over under another name are refused, and so are
    pieces that, joined, hash to another name. Nothing is kept from either."""
    one, other = b"one file", b"another file"
    d = gateway()
    status, _, said = file_route(d, "PUT", sha(one), other)
    assert status == 400 and sha(other) in said.decode() and cloud.objects == {}
    assert [file_route(d, "PUT", sha(raw), raw)[0] for raw in (one, other)] == [201, 201]
    swapped = json.dumps({"pieces": [sha(other), sha(one)]}).encode()
    assert file_route(d, "POST", sha(one + other), swapped)[0] == 400
    assert f"{BUCKET}/{sha(one + other)}" not in cloud.objects
    joined = json.dumps({"pieces": [sha(one), sha(other)]}).encode()
    assert file_route(d, "POST", sha(one + other), joined)[0] == 201
    assert cloud.objects[f"{BUCKET}/{sha(one + other)}"] == one + other


def test_a_name_that_is_not_a_sha256_is_refused_and_reaches_neither_the_bucket_nor_the_model(cloud, monkeypatch):
    """A file is named by the sha256 of its bytes, 64 lowercase hex digits. Any other name, also one with a slash or a
    query in it, is refused on each files route and in a request, and the AI gateway asks Cloud Storage nothing about
    it."""
    raw = b"a tender file"
    s, d, asked = sha(raw), gateway(), []
    assert file_route(d, "PUT", s, raw)[0] == 201
    call = d.bucket.call
    monkeypatch.setattr(d.bucket, "call", lambda *a, **k: asked.append(a[:2]) or call(*a, **k))
    names = [s.upper(), "g" * 64, s[:63], s + "0", f"../{s}", f"{s}/x", f"{s}%3Falt=media", f"{s}%2F..%2Fx"]
    pieces = json.dumps({"pieces": [s, s]}).encode()
    assert [file_route(d, m, n, raw if m == "PUT" else pieces)[0] for n in names for m in ("GET", "PUT", "POST")] == [
        404] * 3 * len(names)
    assert [file_route(d, "POST", s, json.dumps({"pieces": [n]}).encode())[0] for n in names] == [409] * len(names)
    named = [*names, f"{s}?alt=media", f"{s}&name=x"]
    assert [ask(d, body=naming({n: Path()}))[0] for n in named] == [400] * len(named)
    assert asked == [] and cloud.asked == [] and kept(cloud) == {}


def test_a_caller_without_the_token_can_neither_hand_over_nor_ask(cloud):
    """Without AI_GATEWAY_TOKEN, also with the page's key, a caller cannot ask whether the AI gateway has a file, hand
    one over, join pieces, or ask the model about a file it has."""
    raw = b"a tender file"
    d = gateway()
    assert file_route(d, "PUT", sha(raw), raw)[0] == 201
    for token in ("", "owner-key"):
        assert [file_route(d, "GET", sha(raw), token=token)[0], file_route(d, "PUT", sha(b"x"), b"x", token)[0],
                file_route(d, "POST", sha(raw + raw), json.dumps({"pieces": [sha(raw)] * 2}).encode(), token)[0],
                ask(d, token=token, body=naming({sha(raw): Path()}))[0]] == [401, 401, 401, 401]
    assert list(cloud.objects) == [f"{BUCKET}/{sha(raw)}"] and kept(cloud) == {} and cloud.asked == []


def test_a_request_reaches_vertex_ai_with_each_file_by_reference_and_no_file_bytes(cloud, monkeypatch, tmp_path):
    """Vertex AI gets each file, a PDF and a picture, as a Cloud Storage reference to the bucket with the file's own
    type, in the place the request names it, and none of its bytes."""
    files, types = tender(tmp_path, 3000, 4000), ("application/pdf", "image/webp")
    vertex, _ = reader(cloud, gateway(day=1000, month=1000), monkeypatch, PAUSE, files)
    vertex.post(naming(files, types), "krav", MODEL)
    [asked] = cloud.asked
    assert asked["contents"][0]["parts"] == BODY["contents"][0]["parts"] + [
        {"fileData": {"mimeType": t, "fileUri": f"gs://{BUCKET}/{s}"}} for s, t in zip(files, types, strict=True)]
    assert not any(base64.b64encode(p.read_bytes()).decode()[:100] in json.dumps(asked) for p in files.values())


def test_a_file_holds_the_input_window_then_counts_what_the_model_reads(monkeypatch, tmp_path):
    """An estimate can miss file tokens. Hold the full window and settle using the bytes the model read."""
    files = tender(tmp_path, 3000, 5000)
    inside = {"contents": [{"role": "user", "parts": BODY["contents"][0]["parts"] + [
        {"inline_data": {"mime_type": "application/pdf", "data": base64.b64encode(p.read_bytes()).decode()}}
        for p in files.values()]}], "generationConfig": BODY["generationConfig"]}
    c, held = Cloud(), []
    answer = c.model
    c.model = lambda b: held.append(kept(c)["held_usd"]) or answer(b)
    monkeypatch.setattr(urllib.request, "urlopen", c.urlopen)
    d = gateway(day=1e6, month=1e6)
    for s, p in files.items():
        file_route(d, "PUT", s, p.read_bytes())
    assert ask(d, body=naming(files))[0] == 200
    [line] = [kept(c, n) for n in c.docs if "/lines/" in n]
    tokens, usd = serve.cost(PRICE, answer(inside)[1]["usageMetadata"])
    assert held == [pytest.approx(((serve.CONTEXT - MOST) * PRICE["input"] + MOST * PRICE["output"]) / 1e6)]
    assert kept(c)["spent_usd"] == pytest.approx(usd) and tokens["input"] > 3000 * 4 // 3 // 4
    assert {k: line[k] for k in tokens} == tokens


def test_a_request_naming_a_missing_file_says_which_and_the_reader_hands_it_over_and_asks_again_once(
        cloud, monkeypatch, tmp_path):
    """The AI gateway names the files a request names and it lacks, asks the model nothing and counts nothing. The
    reader hands those over and asks again. When the bucket's 7-day rule has deleted every file, a reading continued
    later does the same. When a file is still missing after it was handed over, the reader asks again once and stops
    with the AI gateway's words."""
    files = tender(tmp_path, 100, 200, 300)
    a, b, c = files
    d = gateway(day=1000, month=1000)
    file_route(d, "PUT", a, files[a].read_bytes())
    status, headers, said = ask(d, body=naming(files))
    assert status == 409 and headers["X-AI-Gateway"] == "missing"
    assert b in said.decode() and c in said.decode() and a not in said.decode()
    assert kept(cloud) == {} and cloud.asked == []
    vertex, sent = reader(cloud, d, monkeypatch, PAUSE, files)
    vertex.post(naming(files), "frame", MODEL)
    assert sent == ["frame", f"GET /files/{a}", *[f"{m} /files/{x}" for x in (b, c) for m in ("GET", "PUT")], "frame"]
    handed = ["posts-1", *[f"{m} /files/{x}" for x in files for m in ("GET", "PUT")], "posts-1"]
    cloud.objects.clear()
    sent.clear()
    vertex.post(naming(files), "posts-1", MODEL)
    assert sent == handed
    monkeypatch.setattr(d.bucket, "put", lambda name, raw: None)        # a bucket that loses what it is handed
    cloud.objects.clear()
    sent.clear()
    with pytest.raises(read.Stop) as stopped:
        vertex.post(naming(files), "posts-1", MODEL)
    assert sent == handed and str(stopped.value).startswith("HTTP 409: The AI gateway does not have the files ")


def test_a_cut_of_chosen_pages_is_handed_over_like_any_other_file(cloud, monkeypatch, tmp_path):
    """A step that sees two of a PDF's three pages names the cut of them that the reader keeps in the run. The AI
    gateway lacks it and is handed its bytes, and Vertex AI gets it by reference; the whole PDF is never handed over."""
    plans = pdfium.PdfDocument.new()
    for _ in range(3):
        plans.new_page(595, 842)
    plans.save(tmp_path / "plans.pdf")
    intake = {"files": [{"id": "D1", "name": "plans.pdf", "kind": "pdf", "path": str(tmp_path / "plans.pdf"),
                         "pages": [{"p": n, "text": f"Plan {n}"} for n in (1, 2, 3)]}]}
    cloud.model = listing()
    reader(cloud, gateway(day=1e6, month=1e6), monkeypatch, PAUSE)
    run, seen = tmp_path / "runs" / "brf-test" / "r1", frozenset({("D1", 2), ("D1", 3)})
    read.Reader(run, intake, MODEL, "high").ask(1, "list-1", [], read.BATCH, tender=read.Choice(seen, seen))
    [kept_cut] = (run / "cuts").iterdir()
    name = sha(kept_cut.read_bytes())
    assert cloud.objects == {f"{BUCKET}/{name}": kept_cut.read_bytes()}
    assert [p for p in cloud.asked[0]["contents"][0]["parts"] if "fileData" in p] == [
        {"fileData": {"mimeType": "application/pdf", "fileUri": f"gs://{BUCKET}/{name}"}}]


def test_the_largest_tender_goes_in_requests_far_under_cloud_runs_limit(cloud, monkeypatch, tmp_path):
    """Cloud Run takes 32 MiB a request. The tender whose requests carried 71.3 MiB of base64 got HTTP 413. Its 53.5 MiB
    of files, one of them 20 MiB, now go in requests that each name every file and stay under 1 MiB; each file is
    handed over once, at most PIECE bytes a request, and the AI gateway joins the larger one from its pieces in
    order."""
    big = b"".join(bytes([k]) * 2 ** 20 for k in range(20))          # each MiB its own byte, so its pieces differ
    sizes = [len(big)] + [int(33.5 * 2 ** 20) // 30] * 30
    for i, n in enumerate(sizes):
        (tmp_path / f"D{i + 1}.pdf").write_bytes(big if i == 0 else bytes([i]) * n)
    intake = {"files": [{"id": f"D{i + 1}", "name": f"D{i + 1}.pdf", "kind": "pdf", "pages": [{"p": 1, "text": "sida"}],
                         "path": str(tmp_path / f"D{i + 1}.pdf")} for i in range(len(sizes))]}
    assert 4 * sum(sizes) / 3 >= 71.3 * 2 ** 20
    d, seen = gateway(day=1e6, month=1e6), []
    handle = d.handle

    def watched(method, path, headers, body):
        def read(most):
            raw = body(most)
            seen.append((method, path, len(raw or b"")))
            return raw
        return handle(method, path, headers, read)

    monkeypatch.setattr(d, "handle", watched)
    reader(cloud, d, monkeypatch, PAUSE)
    read.Reader(tmp_path / "runs" / "brf-test" / "r1", intake, MODEL, "high").ask(1, "list-1", [], read.BATCH)
    asked = [n for m, path, n in seen if path.startswith("/generate/")]
    assert len(asked) == 2 and max(asked) < 2 ** 20
    assert max(n for _, _, n in seen) <= read.PIECE <= 32 * 2 ** 20 // 2
    assert sum(m == "PUT" for m, _, _ in seen) == 30 + 2
    assert sum(m == "POST" and path.startswith("/files/") for m, path, _ in seen) == 1
    assert cloud.objects[f"{BUCKET}/{sha(big)}"] == big


LISTED = {"krav": [{"text": "Installera 14 laddboxar", "cat": "arbete", "refs": []}]}
ONE_PAGE = {"files": [{"id": "D1", "name": "Beskrivning.docx", "kind": "docx",
                       "pages": [{"p": 1, "text": "Arbetet omfattar 14 laddboxar."}]}]}


def listing(text: str = json.dumps(LISTED), finish: str = "STOP"):
    """A model whose every answer is text, ending with finish: a prompt with 200 of it cached, an answer of 100 tokens
    and a thinking of 60."""
    return lambda body: (200, {"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": finish}],
                               "usageMetadata": usage(100, cached=200, thinking=60), "modelVersion": MODEL})


def asking(cloud: Cloud, monkeypatch, run: Path, model) -> read.Reader:
    """A reader of a tender of one page into run, asking model through an AI gateway with room to spare."""
    cloud.model = model
    reader(cloud, gateway(day=1e6, month=1e6), monkeypatch, PAUSE)
    return read.Reader(run, ONE_PAGE, MODEL, "high")


def test_an_answer_in_two_segments_is_read_as_one(cloud, monkeypatch, tmp_path):
    """An answer longer than one of the model's segments of 65,536 tokens ends with CONTINUATION and a token. The reader
    sends the same request again with the token through the AI gateway, which passes it on, and the two segments'
    text joined is the step's answer. The answer may be 131,072 tokens long, both segments together."""
    run = tmp_path / "runs" / "brf-test" / "r1"
    assert asking(cloud, monkeypatch, run, fake.in_two(listing())).ask(1, "list-1", [], read.BATCH) == LISTED
    first, second = cloud.asked
    assert second.pop("continuationToken") and first == second
    assert first["generationConfig"]["maxOutputTokens"] == 131072
    record = json.loads((run / "calls" / "001-list-1.json").read_text())
    assert (record["finish"], record["segments"], record["answer"]) == ("STOP", 2, json.dumps(LISTED))


def test_the_record_of_an_answer_in_two_segments_counts_the_tokens_of_both(cloud, monkeypatch, tmp_path):
    """The second prompt includes the whole first segment. The step records both prompts, answers and thinking."""
    run = tmp_path / "runs" / "brf-test" / "r1"
    asking(cloud, monkeypatch, run, fake.in_two(listing())).ask(1, "list-1", [], read.BATCH)
    assert json.loads((run / "calls" / "001-list-1.json").read_text())["usage"] == {
        "prompt": 2 * PROMPT + 65536, "cached": 400, "output": 65536 + 80, "thoughts": 65536 - 50 + 30}


def test_the_ai_gateway_holds_and_counts_each_segment_of_an_answer(cloud, monkeypatch, tmp_path):
    """Each segment is a request of its own to the AI gateway. Before each it holds the worst case of the answer limit
    the request names, and after each it counts that segment's tokens, so today's spent is what both cost and nothing
    stays held."""
    reader = asking(cloud, monkeypatch, tmp_path / "runs" / "brf-test" / "r1", fake.in_two(listing()))
    held, model = [], cloud.model
    cloud.model = lambda body: held.append(kept(cloud)["held_usd"]) or model(body)
    reader.ask(1, "list-1", [], read.BATCH)
    assert held == pytest.approx([(n * PRICE["input"] + 65536 * PRICE["output"]) / 1e6
                                  for n in (PROMPT, serve.CONTEXT - 65536)])
    counts = [kept(cloud, n) for n in cloud.docs if "/lines/" in n]
    assert [(x["step"], x["status"], x["input"], x["cached"], x["answer"], x["thinking"]) for x in counts] == [
        ("list-1", 200, PROMPT - 200, 200, 50, 65536 - 50),
        ("list-1", 200, PROMPT + 65536 - 200, 200, 50, 30)]
    first = serve.cost(PRICE, usage(50, cached=200, thinking=65536 - 50))[1]
    second = serve.cost(PRICE, usage(50, prompt=PROMPT + 65536, cached=200, thinking=30))[1]
    assert kept(cloud)["spent_usd"] == pytest.approx(first + second) and kept(cloud)["held_usd"] == pytest.approx(0)


@pytest.mark.parametrize(("model", "why", "segments"), [
    (fake.in_two(listing(), again=True), "the answer joined from 2 segments is not JSON", 2),
    (listing(2 * json.dumps(LISTED)), "the answer is not JSON", 1)], ids=["two segments", "one segment"])
def test_an_answer_whose_text_is_not_json_twice_stops_the_reading_with_a_plain_reason(cloud, monkeypatch, tmp_path,
                                                                                      model, why, segments):
    """A model that gave each segment as a JSON answer of its own: the joined text is not JSON. The reader asks the
    same request once more, through the AI gateway, which counts each segment of both. When that answer is not JSON
    either, the reading stops with the reason incomplete, says that the answer joined from two segments is not JSON,
    and keeps the joined text beside the records. An answer of one segment that is not JSON says only that."""
    run = tmp_path / "runs" / "brf-test" / "r1"
    with pytest.raises(read.Stop) as stopped:
        asking(cloud, monkeypatch, run, model).ask(1, "list-1", [], read.BATCH)
    kept_at = run / "calls" / "001-list-1.incomplete.json"
    assert stopped.value.reason == "incomplete" and str(stopped.value) == (
        f"list-1: the answer is not complete (STOP, but {why}); its raw text is kept in {kept_at}")
    assert json.loads(kept_at.read_text())["answer"] == 2 * json.dumps(LISTED)
    assert len(cloud.asked) == 2 * segments
    assert len([n for n in cloud.docs if "/lines/" in n]) == 2 * segments


def test_an_answer_cut_at_the_answer_limit_in_its_second_segment_stops_the_reading_as_cut(cloud, monkeypatch,
                                                                                          tmp_path):
    """The second segment reaches the answer limit of 131,072 tokens and ends with MAX_TOKENS, with a token as Gemini
    gives it. The reader asks nothing more: the reading stops with the reason cut, as an answer cut in one segment did,
    and keeps the joined text."""
    run = tmp_path / "runs" / "brf-test" / "r1"
    with pytest.raises(read.Stop) as stopped:
        asking(cloud, monkeypatch, run, fake.in_two(listing(json.dumps(LISTED)[:-10], "MAX_TOKENS"))).ask(
            1, "list-1", [], read.BATCH)
    kept_at = run / "calls" / "001-list-1.incomplete.json"
    assert stopped.value.reason == "cut" and str(stopped.value) == (
        f"list-1: the answer is not complete (MAX_TOKENS); its raw text is kept in {kept_at}")
    assert json.loads(kept_at.read_text())["answer"] == json.dumps(LISTED)[:-10] and len(cloud.asked) == 2


def test_a_model_that_never_ends_its_answer_is_asked_no_more_once_the_answer_reaches_its_limit(cloud, monkeypatch,
                                                                                               tmp_path):
    """A model whose every segment ends with CONTINUATION, of 40,000 tokens each, as if it did not count the answer
    limit over the segments. The reader asks no more once the segments reach 131,072 tokens, here after the fourth, and
    the reading stops with the reason cut, so one step cannot go on asking until the day's limit refuses."""
    run = tmp_path / "runs" / "brf-test" / "r1"
    endless = (200, {"candidates": [{"content": {"parts": [{"text": "{"}]}, "finishReason": "CONTINUATION",
                                     "continuationToken": "again"}], "usageMetadata": usage(10_000, thinking=30_000)})
    with pytest.raises(read.Stop) as stopped:
        asking(cloud, monkeypatch, run, lambda body: endless).ask(1, "list-1", [], read.BATCH)
    assert len(cloud.asked) == 4 and stopped.value.reason == "cut"
    assert json.loads((run / "calls" / "001-list-1.incomplete.json").read_text())["usage"]["output"] == 160_000


def test_the_ai_gateway_does_not_start_without_its_settings_and_names_each_one_missing():
    with pytest.raises(SystemExit) as stopped:
        serve.Gateway({k: v for k, v in settings().items() if k not in ("GITHUB_TOKEN", "FILES_BUCKET")})
    assert str(stopped.value).removeprefix("the AI gateway needs ").split(", ") == ["GITHUB_TOKEN", "FILES_BUCKET"]


def test_the_ai_gateway_does_not_start_with_its_limits_in_kronor_and_none_in_us_dollars():
    """The settings of the code before this one: the limits in kronor, and SEK_PER_USD. Read as dollars they would be
    limits some ten times too high, so the AI gateway stops at its start and answers no request. Cloud Run then keeps
    the revision before, which reads them in kronor."""
    kronor = {k.removesuffix("_USD"): v for k, v in settings().items()} | {"SEK_PER_USD": "10"}
    with pytest.raises(SystemExit) as stopped:
        serve.Gateway(kronor)
    assert str(stopped.value) == "the AI gateway needs DAY_LIMIT_USD, MONTH_LIMIT_USD, DAY_STEP_USD"


KRONOR = 1e6 * WORST    # a figure of the code before: read as dollars, it passes every limit here
AFTER = NOON + timedelta(minutes=34, seconds=56)                       # 12:34:56 in Stockholm, when the code changed
CACHED, THOUGHT = PROMPT // 2, MOST // 2               # cached input and thinking of one line of the code before
OLD = ((PROMPT - CACHED) * PRICE["input"] + CACHED * PRICE["cached_input"] + MOST * PRICE["output"]) / 1e6  # its cost


def counted_in_kronor(d: serve.Gateway) -> None:
    """The store as the code before this one leaves it at AFTER: today's and the month's counts and each line in
    kronor, the line with its tokens; a request that lapsed holds only its worst case."""
    def line(at: str, **tokens) -> dict:
        return {"at": at, "model": MODEL, "run": "r", "step": "s", "input": 0, "cached": 0, "answer": 0, "thinking": 0,
                "status": 200, "kr": KRONOR} | tokens

    d.store.put("days/2026-12-12", {"spent": KRONOR, "held": 0.0})
    d.store.put("months/2026-12", {"spent": KRONOR, "held": 0.0})
    for n, fields in enumerate([
            line("2026-12-11T23:00:00+00:00", input=PROMPT, answer=MOST),         # today begins in Stockholm: WORST
            line("2026-12-12T11:30:00+00:00", input=PROMPT - CACHED, cached=CACHED, answer=MOST - THOUGHT,
                 thinking=THOUGHT),                                               # today, OLD, in the page's quarter
            line("2026-12-05T10:00:00+00:00", input=2 * PROMPT, answer=2 * MOST),
            line("2026-11-30T23:00:00+00:00", input=PROMPT, answer=MOST),         # 1 Dec begins in Stockholm
            line("2026-11-30T22:59:59+00:00", input=PROMPT, answer=MOST),         # 30 Nov there
            line("2026-12-11T21:06:00+00:00", status=0, lapsed=True)]):
        d.store.put(f"lines/old-{n}", fields)


def meters(raw: bytes) -> dict[str, float]:
    """What the page's meters show as spent, by their heading."""
    return {name: float(value) for name, value in
            re.findall(r"<h2>([^<]+)</h2><p class=big>.*?</p><meter [^>]*value=([^>]+)>", raw.decode())}


def test_after_the_change_today_and_the_month_count_what_the_lines_of_the_code_before_cost_by_their_tokens(cloud):
    """The code before counted in kronor. No figure of its counts or lines is read: today and the month start from
    what each of its lines cost by its tokens and the price list, in Stockholm's day and month, and count on in
    dollars. Its lapsed request, which holds only its worst case in kronor, counts nothing. The page's last quarter of
    an hour shows its line and no cost, as it has none in dollars, and nothing held."""
    d = gateway(day=5, month=6, clock=Clock(AFTER))
    counted_in_kronor(d)
    raw = owner(d, "GET", "/")[2]
    assert meters(raw) == pytest.approx({"Today": WORST + OLD, "This month": 4 * WORST + OLD})
    assert steps(raw) == {"s": ["1", "", "$0.00"]} and "held for" not in shown(raw)
    assert ask(d)[0] == 200                 # its worst case fits beside the month's 4 WORST + OLD
    assert meters(owner(d, "GET", "/")[2]) == pytest.approx({"Today": WORST + OLD + WORST / 4,
                                                             "This month": 4 * WORST + OLD + WORST / 4})
    status, headers, said = ask(d)
    assert (status, headers.get("X-AI-Gateway")) == (429, "refused") and said.decode().startswith(serve.WHY["month"])
    assert kept(cloud)["spent_usd"] == kept(cloud, MONTH)["spent_usd"] == pytest.approx(WORST / 4)
    assert kept(cloud)["spent"] == kept(cloud, MONTH)["spent"] == KRONOR


def test_on_the_day_of_the_change_the_phone_is_told_at_eighty_percent_by_what_both_codes_spent_today(cloud):
    """Today's notice at 80 % counts what the code before spent today, by its lines' tokens, beside what this code
    spends: this code's first answer, far below 80 % alone, tells day-80."""
    cloud.model = model(answer=900)                    # each answer costs a little over nine tenths of WORST
    d = gateway(day=3, clock=Clock(AFTER))
    counted_in_kronor(d)
    assert ask(d)[0] == 200 and cloud.told == notices("day-80")


def test_each_process_reads_the_lines_of_the_code_before_once_a_day_once_none_of_its_requests_is_under_way(
        cloud, monkeypatch):
    """With none of its requests under way the code before writes no more lines, so what they cost is read once a day
    in each process, not at each request, each try to hold or each look at the page. The next day starts at nothing
    of it, and its month stays."""
    reads, handle = [], cloud.handle

    def counting(method, url, body):
        if url.endswith(":runQuery") and b"2026-11-30T23:00:00+00:00" in (body or b""):   # the month's lines
            reads.append(url)
        return handle(method, url, body)

    monkeypatch.setattr(cloud, "handle", counting)
    clock = Clock(AFTER)
    d = gateway(day=5, month=6, clock=clock)
    counted_in_kronor(d)
    assert [owner(d, "GET", "/")[0], ask(d)[0], ask(d)[0], owner(d, "GET", "/")[0]] == [200, 200, 429, 200]
    assert len(reads) == 1
    clock.at = AFTER + timedelta(days=1)
    assert meters(owner(d, "GET", "/")[2]) == pytest.approx({"Today": 0.0, "This month": 4 * WORST + OLD + WORST / 4})
    assert ask(d)[0] == 429 and len(reads) == 2


def test_a_request_of_the_code_before_under_way_at_the_change_counts_once_its_line_is_written(cloud):
    """While a request of the code before is under way its line can still come, so its lines are read again until
    none is; then that line counts."""
    d = gateway(clock=Clock(AFTER))
    counted_in_kronor(d)
    start = (AFTER - timedelta(minutes=5)).isoformat(timespec="seconds")
    old = {"at": start, "model": MODEL, "run": "r", "step": "old", "input": 0, "cached": 0, "answer": 0, "thinking": 0,
           "kr": KRONOR}
    d.store.put("holds/old", old | {"day": "days/2026-12-12", "month": "months/2026-12"})
    assert meters(owner(d, "GET", "/")[2]) == pytest.approx({"Today": WORST + OLD, "This month": 4 * WORST + OLD})
    d.store.drop("holds/old")                                   # the code before is answered and writes its line
    d.store.put("lines/old", old | {"input": PROMPT, "answer": MOST, "status": 200})
    assert meters(owner(d, "GET", "/")[2]) == pytest.approx({"Today": 2 * WORST + OLD, "This month": 5 * WORST + OLD})


def test_a_hold_of_the_code_before_lapses_as_its_lines_count_and_fails_no_request(cloud):
    """A request under way when the code changed holds room in kronor. Once its hold lapses it goes, and its line counts
    as the lines of the code before do, by its tokens, of which a hold has none."""
    d = gateway()
    d.store.put("holds/old", {"at": (NOON - LONGEST).isoformat(), "model": MODEL, "run": "r", "step": "old",
                              "input": 0, "cached": 0, "answer": 0, "thinking": 0, "kr": KRONOR,
                              "day": "days/2026-12-12", "month": "months/2026-12"})
    assert ask(d)[0] == 200
    assert [n for n in cloud.docs if "/holds/" in n] == []
    assert lines(cloud)["old"]["lapsed"] is True and "usd" not in lines(cloud)["old"]
    assert kept(cloud)["spent_usd"] == pytest.approx(WORST / 4) == pytest.approx(counted(cloud))


def test_the_page_on_a_day_with_no_request_shows_nothing_spent(cloud):
    d = gateway()
    status, _, raw = owner(d, "GET", "/")
    page = shown(raw)
    assert status == 200 and "AI gateway: Open" in page and "No requests." in page
    assert f"Today $0.00 of {serve.dollars(d.day)}" in page
    assert f"This month $0.00 of {serve.dollars(d.month)}" in page


def test_the_page_while_a_request_is_under_way_shows_what_it_holds(cloud):
    d, reached, go = gateway(), threading.Event(), threading.Event()
    answer = cloud.model

    def under_way(body):
        reached.set()
        go.wait(5)
        return answer(body)

    cloud.model = under_way
    asking = threading.Thread(target=ask, args=(d,))
    asking.start()
    try:
        assert reached.wait(5)
        during = shown(owner(d, "GET", "/")[2])
    finally:
        go.set()
        asking.join()
    assert f"{serve.dollars(WORST)} held for requests not yet answered" in during
    assert "held for requests" not in shown(owner(d, "GET", "/")[2])


def test_the_page_shows_each_step_asked_or_refused_and_one_google_did_not_answer_at_its_worst_case(cloud):
    """A request Google did not answer may have been billed, so the page counts it at its worst case, as the meter
    does."""
    def silent(body):
        raise TimeoutError

    d = gateway()
    assert ask(d, step="frame")[0] == 200
    answer, cloud.model = cloud.model, silent
    assert ask(d, step="krav")[0] == 502
    cloud.model = answer
    owner(d, "POST", "/pause")
    assert ask(d, step="posts-1")[0] == 429
    assert steps(owner(d, "GET", "/")[2]) == {"frame": ["1", "", serve.dollars(WORST / 4)],
                                              "krav": ["1", "", serve.dollars(WORST)],
                                              "posts-1": ["0", "1", serve.dollars(0)]}


def test_an_access_token_from_the_metadata_server_is_not_used_once_it_has_expired(cloud, monkeypatch):
    d = gateway()
    assert ask(d)[0] == 200
    later = time.time() + cloud.lifetime
    monkeypatch.setattr(time, "time", lambda: later)
    assert ask(d)[0] == 200


def test_the_fake_cloud_refuses_what_google_refuses(cloud, monkeypatch):
    """The metadata server takes GET alone, with Metadata-Flavor: Google; Vertex AI, Firestore and Cloud Storage take
    only a bearer token the metadata server gave, until it expires. So a gateway that leaves either out fails here as
    it would at Google."""
    meta = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token"
    flavor = {"Metadata-Flavor": "Google"}
    assert serve.http("GET", meta)[0] == 403 and serve.http("get", meta, headers=flavor)[0] == 405
    status, _, got = serve.http("GET", meta, headers=flavor)
    token = json.loads(got)["access_token"]
    assert status == 200
    vertex = "https://aiplatform.eu.rep.googleapis.com/v1/projects/p/locations/eu/publishers/google/models/m"
    for method, url, found in [("GET", f"https://firestore.googleapis.com/v1/{TODAY}", 404),
                               ("GET", "https://storage.googleapis.com/storage/v1/b/b/o/x?fields=name", 404),
                               ("POST", f"{vertex}:countTokens", 200)]:
        body = b"{}" if method == "POST" else None
        for bearer in ({}, {"Authorization": "Bearer made-up"}, {"Authorization": token}):
            assert serve.http(method, url, body, bearer)[0] == 401, (url, bearer)
        assert serve.http(method, url, body, {"Authorization": f"Bearer {token}"})[0] == found, url
        later = time.time() + cloud.lifetime
        with monkeypatch.context() as m:
            m.setattr(time, "time", lambda later=later: later)
            assert serve.http(method, url, body, {"Authorization": f"Bearer {token}"})[0] == 401, url
    srv = fake.server(cloud, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        port = srv.server_address[1]
        assert [over_http(port, "GET", "/computeMetadata/v1/token")[0], over_http(port, "GET", f"/v1/{TODAY}")[0]] == [
            403, 401]
    finally:
        srv.shutdown()
        srv.server_close()


def unused_port() -> int:
    """A port of this machine that nothing listens on, so a connection to it is refused at once."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextlib.contextmanager
def program(cloud: Cloud, env: dict[str, str]):
    """ai_gateway/serve.py started as the program it is, with env and the cloud on this machine: the port it answers
    on, and its log once it has stopped. A request it sends elsewhere goes to a port of this machine that refuses it."""
    srv = fake.server(cloud, 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    here, away, port, log = f"http://127.0.0.1:{srv.server_address[1]}", f"http://127.0.0.1:{unused_port()}", \
        unused_port(), []
    env = {"PATH": os.environ["PATH"], "PORT": str(port), "FIRESTORE_HOST": here, "STORAGE_HOST": here,
           "VERTEX_HOST": here, "GITHUB_API": here, "TOKEN_URL": f"{here}/computeMetadata/v1/token",
           "http_proxy": away, "https_proxy": away, "no_proxy": "127.0.0.1", **env}
    proc = subprocess.Popen([sys.executable, "-I", str(ROOT / "ai_gateway" / "serve.py")], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    try:
        until = time.monotonic() + 15
        while True:
            with contextlib.suppress(OSError):
                socket.create_connection(("127.0.0.1", port), timeout=1).close()
                break
            assert proc.poll() is None, proc.communicate()[1]
            assert time.monotonic() < until
            PAUSE(0.05)
        yield port, log
    finally:
        proc.terminate()
        log.append(proc.communicate(timeout=10)[1])
        srv.shutdown()
        srv.server_close()


def over_http(port: int, method: str, path: str, body: bytes = b"", headers: dict | None = None):
    """(status, headers, body) of one request to the program on port."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    try:
        conn.request(method, path, body, headers or {})
        r = conn.getresponse()
        return r.status, r.headers, r.read()
    finally:
        conn.close()


def test_the_ai_gateway_as_a_program_answers_every_route_through_the_cloud_it_is_pointed_at(cloud, monkeypatch):
    """Each route once, over HTTP, as Cloud Run starts the AI gateway: the owner signs in, the caller hands over a file
    in two pieces, joins them and asks with the whole file, the phone is told at 80 % through the GitHub the settings
    name, and the owner pauses, resumes and raises. When Firestore fails, the caller gets 503 and the log says what
    failed."""
    cloud.model = model(answer=MOST, prompt=serve.CONTEXT - MOST)    # near the full media reservation
    rate = serve.price(json.loads((serve.HERE / "model_prices.json").read_text())["prices"], MODEL,
                       datetime.now(serve.ZONE).date().isoformat())
    assert rate
    limit = ((serve.CONTEXT - MOST) * rate.get("cache_write", rate["input"]) + MOST * rate["output"]) * 1.2 / 1e6
    a, b = b"%PDF-1.4 first half " * 50, b"second half %%EOF" * 50
    whole = sha(a + b)
    caller = {"Authorization": "Bearer caller-token"}
    with program(cloud, settings() | {"DAY_LIMIT_USD": str(limit), "MONTH_LIMIT_USD": "50"}) as (port, log):
        status, headers, page = over_http(port, "GET", "/")
        assert status == 200 and "AI gateway: Sign in" in shown(page)
        status, headers, _ = over_http(port, "POST", "/login", b"key=wrong")
        assert (status, headers["Location"], headers["Set-Cookie"]) == (303, "/", None)
        status, headers, _ = over_http(port, "POST", "/login", b"key=owner-key")
        assert status == 303 and headers["Set-Cookie"].startswith("gateway=owner-key;")
        signed_in = {"Cookie": "gateway=owner-key"}
        assert f"Today $0.00 of {serve.dollars(limit)}" in shown(over_http(port, "GET", "/", b"", signed_in)[2])
        assert [over_http(port, "PUT", f"/files/{sha(x)}", x, caller)[0] for x in (a, b)] == [201, 201]
        joined = json.dumps({"pieces": [sha(a), sha(b)]}).encode()
        assert over_http(port, "POST", f"/files/{whole}", joined, caller)[0] == 201
        assert over_http(port, "GET", f"/files/{whole}", b"", caller)[0] == 200
        asked = {"contents": [{"role": "user", "parts": [*BODY["contents"][0]["parts"], {"inline_data": {
            "mime_type": "application/pdf", "sha256": whole}}]}], "generationConfig": BODY["generationConfig"]}
        status, _, got = over_http(port, "POST", f"/generate/{MODEL}", json.dumps(asked).encode(),
                                   caller | {"X-Run": "brf-test/r1", "X-Step": "krav"})
        assert (status, json.loads(got)) == (200, cloud.model(asked)[1])
        assert cloud.asked[0]["contents"][0]["parts"][-1] == {"fileData": {"mimeType": "application/pdf",
                                                                            "fileUri": f"gs://{BUCKET}/{whole}"}}
        assert cloud.told == notices("day-80")
        assert over_http(port, "POST", "/pause", b"", signed_in)[0] == 303
        status, headers, _ = over_http(port, "POST", f"/generate/{MODEL}", json.dumps(BODY).encode(),
                                       caller | {"X-Run": "brf-test/r1", "X-Step": "posts-1"})
        assert (status, headers["X-AI-Gateway"]) == (429, "refused")
        assert [over_http(port, "POST", path, b"", signed_in)[0] for path in ("/resume", "/raise")] == [303, 303]
        page = shown(over_http(port, "GET", "/", b"", signed_in)[2])
        assert "AI gateway: Open" in page and "Today's limit is raised once." in page
        handle = cloud.handle
        monkeypatch.setattr(cloud, "handle", lambda m, u, body: (500, {"error": {"code": 500, "status": "INTERNAL"}})
                            if "/documents" in u else handle(m, u, body))
        status, _, said = over_http(port, "POST", f"/generate/{MODEL}", json.dumps(BODY).encode(),
                                    caller | {"X-Run": "brf-test/r1", "X-Step": "posts-2"})
        assert (status, said) == (503, b"The AI gateway cannot count this request now. Try again later.")
    assert f"POST /generate/{MODEL}: StoreError: Firestore answered 500" in log[0]


def test_a_request_the_reader_never_sends_is_refused_over_http_and_the_cloud_is_asked_nothing(cloud, monkeypatch):
    """Each body the reader never sends, to the AI gateway started as the program it is: 400 with one sentence that
    says what is wrong, and the AI gateway asks Firestore, Cloud Storage, Vertex AI and GitHub nothing, so nothing is
    held, counted or told. Then a request of the reader's shape is answered."""
    asked, refusal = [], cloud.refusal
    monkeypatch.setattr(cloud, "refusal", lambda method, url, headers: asked.append(url) or refusal(method, url,
                                                                                                    headers))
    caller = {"Authorization": "Bearer caller-token", "X-Run": "brf-test/r1", "X-Step": "krav"}
    with program(cloud, settings()) as (port, _):
        for raw in UNLIKE_READER:
            status, headers, said = over_http(port, "POST", f"/generate/{MODEL}", raw, caller)
            assert (status, headers["Content-Type"]) == (400, "text/plain; charset=utf-8"), raw[:100]
            assert said.endswith(b".") and b". " not in said, said
        assert asked == [] and cloud.docs == {} and cloud.asked == [] and cloud.told == []
        assert over_http(port, "POST", f"/generate/{MODEL}", json.dumps(BODY).encode(), caller)[0] == 200


def declared(port: int, method: str, path: str, length: str, headers: dict | None = None) -> int:
    """The status the program answers within a second to a request that declares a body of Content-Length length and
    sends none of it."""
    head = "".join(f"{k}: {v}\r\n" for k, v in ({"Content-Length": length} | (headers or {})).items())
    with socket.create_connection(("127.0.0.1", port), timeout=1) as s:
        s.sendall(f"{method} {path} HTTP/1.1\r\nHost: 127.0.0.1\r\n{head}\r\n".encode())
        return int(s.recv(100).split(b" ", 2)[1])


def test_the_token_is_checked_before_the_body_is_read_and_no_body_longer_than_its_route_takes_is_read(cloud):
    """A request that declares a body and sends none of it is answered at once, since the AI gateway reads no body
    before it needs it: 401 on a caller's route without the token, 413 with the token for a body longer than the route
    takes, 400 for a Content-Length that is not a length, and no sign-in for a form longer than a key. A file piece as
    large as the reader's is taken whole."""
    caller = {"Authorization": "Bearer caller-token"}
    piece = bytes(read.PIECE)
    d = gateway()
    assert [d.handle("POST", f"/generate/{MODEL}", caller, given(bytes(serve.ASKED + 1)))[0],
            d.handle("PUT", f"/files/{sha(b'')}", caller, given(bytes(read.PIECE + 1)))[0],
            d.handle("POST", f"/generate/{MODEL}", caller, given(bytes(serve.ASKED)))[0]] == [413, 413, 400]
    with program(cloud, settings()) as (port, _):
        assert [declared(port, "POST", f"/generate/{MODEL}", str(2 ** 20)),
                declared(port, "PUT", f"/files/{sha(b'')}", str(2 ** 20))] == [401, 401]
        assert [declared(port, "POST", f"/generate/{MODEL}", str(serve.ASKED + 1), caller),
                declared(port, "PUT", f"/files/{sha(b'')}", str(read.PIECE + 1), caller)] == [413, 413]
        assert [declared(port, "POST", f"/generate/{MODEL}", n) for n in ("-1", "abc", "1.5", "0x10")] == [400] * 4
        assert declared(port, "POST", "/login", str(2 ** 20)) == 303
        assert over_http(port, "PUT", f"/files/{sha(piece)}", piece, caller)[0] == 201
    assert list(cloud.objects) == [f"{BUCKET}/{sha(piece)}"] and cloud.docs == {}
